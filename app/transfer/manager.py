from collections import deque
from dataclasses import replace
from datetime import datetime
from pathlib import Path
import hashlib
import logging
import os
import random
import shutil
import tempfile
import threading
import time
import zipfile

from app.constants import FrameFlags, MessageType
from app.models import AppState, IncomingFileOffer, TransferProgress, TransferRecord
from app.protocol.frame import Frame
from app.protocol.messages import parse_json
from .resume_store import ResumeInfo, ResumeStore
from .zip_worker import prepare

FINAL_STATES = (AppState.COMPLETED, AppState.CANCELLED, AppState.FAILED)


def safe_filename(name: str) -> str:
    """只接受纯文件名；禁止发送方利用路径分隔符或保留名进行目录穿越。"""
    if not isinstance(name, str) or "/" in name or "\\" in name or ":" in name:
        raise ValueError("文件名不得包含路径")
    clean = name.strip().rstrip(". ")
    invalid = '<>:"/\\|?*'
    reserved = {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *[f"COM{i}" for i in range(1, 10)],
        *[f"LPT{i}" for i in range(1, 10)],
    }
    if (
        not clean
        or any(c in clean for c in invalid)
        or clean.split(".")[0].upper() in reserved
        or len(clean.encode("utf-8")) > 240
    ):
        raise ValueError("文件名不安全或不符合 Windows 规则")
    return clean


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def unique_path(directory: Path, name: str) -> Path:
    target = directory / name
    if not target.exists():
        return target
    stem, suffix = (target.stem, target.suffix) if target.suffix and not target.is_dir() else (name, "")
    for i in range(1, 10000):
        candidate = directory / f"{stem} ({i}){suffix}"
        if not candidate.exists():
            return candidate
    raise OSError("无法生成不重复的文件名")


def extract_folder_zip(zip_path: Path) -> Path:
    """把发送方打包的文件夹 ZIP 还原为文件夹，返回最终文件夹路径。"""
    zip_path = Path(zip_path)
    dest_dir = zip_path.parent
    tmp = Path(tempfile.mkdtemp(prefix=".serialdrop_extract_", dir=dest_dir))
    try:
        with zipfile.ZipFile(zip_path) as zf:
            # zipfile.extractall 会剥离绝对路径与 “..”，防止目录穿越
            zf.extractall(tmp)
        children = list(tmp.iterdir())
        if len(children) == 1 and children[0].is_dir():
            target = unique_path(dest_dir, children[0].name)
            shutil.move(str(children[0]), str(target))
        else:
            target = unique_path(dest_dir, zip_path.stem)
            tmp.rename(target)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    zip_path.unlink(missing_ok=True)
    return target


class TransferManager:
    """文件收发管理器：交互式接收确认、自定义保存目录、多文件队列、断点续传与 SHA-256 校验。"""

    def __init__(self, engine, receive_dir, device_name: str = "", auto_accept: bool = False):
        self.engine = engine
        self.receive_dir = Path(receive_dir)
        self.device_name = device_name or getattr(engine, "device_name", "") or "PC"
        self.auto_accept = bool(auto_accept)
        # 本次连接期间自动接收后续文件的目录（断开连接后自动失效）
        self.session_auto_dir: Path | None = None

        self.current: TransferProgress | None = None
        self.progress_callback = lambda p: None
        self.message_callback = lambda s: None
        self.on_file_offer = lambda offer: None
        self.on_offer_cancelled = lambda tid, reason: None
        self.on_record = lambda record: None

        self._receiver = None
        self._sender = None
        self._pending_offer: tuple[IncomingFileOffer, dict] | None = None
        self._queue: deque[Path] = deque()
        self._lock = threading.RLock()
        self._record_emitted: set[int] = set()
        self._busy_notified: set[int] = set()

        engine.add_handler(self.handle_frame)
        prev_retry = engine.on_retry
        prev_unpaired = engine.on_unpaired

        def _wrapped_retry(tid: int):
            self._handle_retry(tid)
            if prev_retry:
                prev_retry(tid)

        def _wrapped_unpaired(reason: str):
            self.handle_unpaired(reason)
            if prev_unpaired:
                prev_unpaired(reason)

        engine.on_retry = _wrapped_retry
        engine.on_unpaired = _wrapped_unpaired

    # ------------------------------------------------------------------ 公共接口
    def set_receive_dir(self, path: Path | str):
        self.receive_dir = Path(path)

    def set_session_auto_accept(self, save_dir: Path | str | None):
        self.session_auto_dir = Path(save_dir) if save_dir else None

    def is_busy(self) -> bool:
        return self._is_busy()

    def queued_count(self) -> int:
        return len(self._queue)

    def _is_busy(self) -> bool:
        return bool(self.current and self.current.state not in FINAL_STATES)

    def send_path(self, path: Path | str):
        with self._lock:
            if not self.engine.ready:
                raise RuntimeError("双方尚未配对连接")
            if self._is_busy():
                raise RuntimeError("已有活动传输任务")
            self._queue.clear()
            self._start_send(Path(path))

    def enqueue_paths(self, paths: list[Path | str]) -> bool:
        """加入发送队列；返回 True 表示立即开始发送，False 表示排队等待当前任务结束。"""
        if not paths:
            return False
        with self._lock:
            if not self.engine.ready:
                raise RuntimeError("双方尚未配对连接")
            for p in paths:
                self._queue.append(Path(p))
            return self._kick_queue()

    def _kick_queue(self) -> bool:
        with self._lock:
            if self._is_busy() or not self._queue or not self.engine.ready:
                return False
            self._start_send(self._queue.popleft())
            return True

    # ------------------------------------------------------------------ 发送端
    def _start_send(self, path: Path):
        tid = random.randint(1, 0xFFFFFFFF)
        # 同步设置 PREPARING 状态，防止并发 kick 重复启动
        prog = TransferProgress(tid, path.name, 0, "发送", AppState.PREPARING)
        self.current = prog
        self._notify()
        threading.Thread(target=self._prepare_and_offer, args=(prog, path), name="SendPrepare", daemon=True).start()

    def _prepare_and_offer(self, prog: TransferProgress, path: Path):
        try:
            prepared = prepare(path)
        except Exception as exc:
            if self.current is prog and prog.state == AppState.PREPARING:
                self._fail(f"准备文件失败：{exc}")
            return

        with self._lock:
            still_wanted = self.current is prog and prog.state == AppState.PREPARING
            if not still_wanted or not self.engine.ready:
                # 准备期间已被取消或连接已断开：丢弃快照，不再发出请求
                if prepared.temporary:
                    prepared.path.unlink(missing_ok=True)
                if still_wanted:
                    self._fail("配对连接已断开")
                return
            prog.name = prepared.display_name
            prog.size = prepared.size
            prog.state = AppState.OFFERING
            offer = {
                "name": prepared.display_name,
                "size": prepared.size,
                "mtime": int(prepared.path.stat().st_mtime),
                "sha256": prepared.sha256,
                "chunk_size": self.engine.chunk_size,
                "sender_name": self.engine.device_name or self.device_name,
                "is_dir_zip": prepared.is_dir_zip,
            }
            self._sender = {
                "transfer_id": prog.transfer_id,
                "file": prepared,
                "offer": offer,
                "accepted": threading.Event(),
                "result": threading.Event(),
                "cancel": False,
                "sent_path": str(path),
            }
        self._notify()
        threading.Thread(
            target=self._offer_loop, args=(prog.transfer_id,), name=f"Offer-{prog.transfer_id}", daemon=True
        ).start()

    def _offer_loop(self, transfer_id: int):
        """FILE_OFFER 属于可靠控制消息；等待接收方确认期间定期重发（最长约 60 秒）。"""
        for attempt in range(1, 21):
            sender = self._sender
            if not sender or sender["transfer_id"] != transfer_id:
                return
            if sender["cancel"] or sender["accepted"].is_set() or not self.engine.ready:
                return
            try:
                self.engine.send_control(MessageType.FILE_OFFER, sender["offer"], transfer_id)
            except (ConnectionError, OSError) as exc:
                self.message_callback(f"发送文件请求失败（第 {attempt} 次）：{exc}")
            if sender["accepted"].wait(3.0):
                return
        with self._lock:
            sender = self._sender
            if (
                sender
                and sender["transfer_id"] == transfer_id
                and not sender["cancel"]
                and self.current
                and self.current.transfer_id == transfer_id
                and self.current.state == AppState.OFFERING
            ):
                try:
                    self.engine.send_control(MessageType.CANCEL, {"reason": "等待接收确认超时"}, transfer_id)
                except (ConnectionError, OSError):
                    pass
                self._queue.clear()
                self._fail("对方未在 60 秒内确认接收")

    def _start_sender(self, frame: Frame):
        sender = self._sender
        if not sender or not self.current or frame.transfer_id != sender["transfer_id"]:
            return
        sender["accepted"].set()
        if self.current.state != AppState.OFFERING:
            return
        try:
            reply = parse_json(frame.payload)
            resume_seq = int(reply.get("resume_seq", 0))
            chunk_size = int(reply.get("chunk_size", self.engine.chunk_size))
        except Exception:
            resume_seq = 0
            chunk_size = self.engine.chunk_size
        self.current.state = AppState.SENDING
        threading.Thread(
            target=self._send_loop,
            args=(sender, resume_seq, chunk_size),
            name=f"SendLoop-{sender['transfer_id']}",
            daemon=True,
        ).start()

    def _send_loop(self, sender: dict, resume_seq: int, chunk_size: int):
        transfer_id = sender["transfer_id"]
        item = sender["file"]
        prog = self.current
        resume_bytes = min(resume_seq * chunk_size, item.size)
        prog.transferred = resume_bytes
        prog.restart_clock(resume_bytes)
        self._notify()
        try:
            with item.path.open("rb") as stream:
                stream.seek(resume_seq * chunk_size)
                seq = resume_seq
                while True:
                    if sender["cancel"] or not self.engine.ready:
                        return
                    data = stream.read(chunk_size)
                    if not data:
                        break
                    while self.engine.pending_count(transfer_id) >= self.engine.window_size:
                        if sender["cancel"] or not self.engine.ready:
                            return
                        time.sleep(0.01)
                    if sender["cancel"] or not self.engine.ready:
                        return
                    self.engine.send(
                        Frame(MessageType.DATA, transfer_id, seq, 0, data, FrameFlags.ACK_REQUIRED),
                        track=True,
                    )
                    seq += 1

                while self.engine.pending_count(transfer_id) > 0:
                    if sender["cancel"] or not self.engine.ready:
                        return
                    time.sleep(0.02)

            if not sender["cancel"] and self.engine.ready:
                self._finish_offer(sender, item.sha256)
        except Exception as exc:
            if not sender["cancel"]:
                self._queue.clear()
                self._fail(f"发送失败：{exc}")

    def _finish_offer(self, sender: dict, sha256: str):
        """重复发送 FINISH 直到收到 RESULT，防止最后一个控制帧丢失导致挂起。"""
        transfer_id = sender["transfer_id"]
        if self.current and self.current.transfer_id == transfer_id:
            self.current.state = AppState.VERIFYING
            self._notify()
        for _ in range(10):
            if sender["cancel"] or sender["result"].is_set() or not self.engine.ready:
                return
            try:
                self.engine.send_control(MessageType.FINISH, {"sha256": sha256}, transfer_id)
            except (ConnectionError, OSError):
                return
            if sender["result"].wait(max(1.5, self.engine.timeout)):
                return
        if self.current and self.current.transfer_id == transfer_id and not sender["cancel"]:
            self._queue.clear()
            self._fail("对方未返回文件校验结果")

    def _sender_ack(self, frame: Frame):
        sender = self._sender
        if not sender or not self.current or frame.transfer_id != sender["transfer_id"]:
            return
        chunk = int(sender["offer"].get("chunk_size", self.engine.chunk_size))
        self.current.transferred = min((frame.ack + 1) * chunk, self.current.size)
        self._notify()

    def _finish_sender(self, frame: Frame):
        sender = self._sender
        if not sender or not self.current or frame.transfer_id != sender["transfer_id"]:
            return
        if sender["result"].is_set():
            return
        sender["result"].set()
        try:
            result = parse_json(frame.payload)
        except ValueError:
            result = {"success": False, "reason": "校验响应格式无效"}

        self._cleanup_sender_temp()
        self._sender = None
        success = bool(result.get("success"))
        prog = self.current
        prog.state = AppState.COMPLETED if success else AppState.FAILED
        prog.error = "" if success else str(result.get("reason") or "对方校验失败")
        if success:
            prog.transferred = prog.size
            prog.saved_path = sender.get("sent_path", "")
        self._notify()
        self._finish_task(prog)

    # ------------------------------------------------------------------ 接收端
    def handle_frame(self, frame: Frame):
        if frame.type == MessageType.FILE_OFFER:
            self._handle_file_offer(frame)
        elif frame.type == MessageType.FILE_ACCEPT:
            self._start_sender(frame)
        elif frame.type == MessageType.DATA:
            self._receive_data(frame)
        elif frame.type == MessageType.ACK:
            self._sender_ack(frame)
        elif frame.type == MessageType.FINISH:
            self._finish_receive(frame)
        elif frame.type == MessageType.RESULT:
            self._finish_sender(frame)
        elif frame.type in (MessageType.CANCEL, MessageType.FILE_REJECT, MessageType.ERROR, MessageType.BUSY):
            try:
                reason = parse_json(frame.payload).get("reason", "对方取消或拒绝")
            except ValueError:
                reason = "对方取消或拒绝"
            self._handle_remote_abort(frame.transfer_id, frame.type, reason)

    def _handle_file_offer(self, frame: Frame):
        with self._lock:
            # 1) 对方因 FILE_ACCEPT 丢失而重发同一请求
            r = self._receiver
            if (
                r
                and r["transfer_id"] == frame.transfer_id
                and self.current
                and self.current.transfer_id == frame.transfer_id
                and self.current.state in (AppState.RECEIVING, AppState.VERIFYING)
            ):
                info = r["info"]
                self.engine.send_control(
                    MessageType.FILE_ACCEPT,
                    {"resume_seq": info.next_seq, "chunk_size": r["offer"]["chunk_size"], "window_size": self.engine.window_size},
                    frame.transfer_id,
                )
                return

            # 2) 弹窗等待用户确认期间的重发，直接忽略
            if self._pending_offer and self._pending_offer[0].transfer_id == frame.transfer_id:
                return

            # 3) 双方同时发起发送：transfer_id 大的一方优先，小的一方让步并把文件放回队首
            sender = self._sender
            if (
                sender
                and self.current
                and self.current.direction == "发送"
                and self.current.state == AppState.OFFERING
                and not sender["accepted"].is_set()
            ):
                if frame.transfer_id > sender["transfer_id"]:
                    sender["cancel"] = True
                    sender["accepted"].set()
                    sender["result"].set()
                    self._cleanup_sender_temp()
                    self._queue.appendleft(Path(sender["sent_path"]))
                    self._sender = None
                    self.current = None
                    self.message_callback("对方同时发起了发送，已让对方先发，本端文件将在之后自动发送")
                else:
                    self._send_busy(frame.transfer_id)
                    return

            # 4) 正在处理其他任务
            if self._is_busy():
                self._send_busy(frame.transfer_id)
                return

            try:
                offer = parse_json(frame.payload)
                incoming = IncomingFileOffer(
                    transfer_id=frame.transfer_id,
                    name=safe_filename(offer["name"]),
                    size=int(offer["size"]),
                    sha256=str(offer["sha256"]),
                    chunk_size=int(offer.get("chunk_size", self.engine.chunk_size)),
                    sender_name=str(offer.get("sender_name") or self.engine.peer_name or "对方电脑"),
                    is_dir_zip=bool(offer.get("is_dir_zip", False)),
                )
            except Exception as exc:
                try:
                    self.engine.send_control(MessageType.FILE_REJECT, {"reason": f"文件信息无效：{exc}"}, frame.transfer_id)
                except (ConnectionError, OSError):
                    pass
                return

            auto_dir = self.session_auto_dir or (self.receive_dir if self.auto_accept else None)
            if auto_dir is not None:
                self.message_callback(f"自动接收：{incoming.name}（保存到 {auto_dir}）")
                self._begin_receive(incoming, offer, auto_dir)
                return

            self._pending_offer = (incoming, offer)
            self.current = TransferProgress(
                transfer_id=frame.transfer_id,
                name=incoming.name,
                size=incoming.size,
                direction="接收",
                state=AppState.WAITING_ACCEPT,
            )
        self._notify()
        try:
            self.on_file_offer(incoming)
        except Exception:
            logging.exception("触发文件接收询问回调失败")

    def _send_busy(self, transfer_id: int):
        try:
            self.engine.send_control(MessageType.BUSY, {"reason": "对方正在处理另一个传输任务"}, transfer_id)
        except (ConnectionError, OSError):
            pass

    def accept_incoming_offer(self, transfer_id: int, save_dir: Path | str | None = None):
        with self._lock:
            if not self._pending_offer or self._pending_offer[0].transfer_id != transfer_id:
                return
            incoming, offer = self._pending_offer
            self._pending_offer = None
            self._begin_receive(incoming, offer, Path(save_dir) if save_dir else self.receive_dir)

    def reject_incoming_offer(self, transfer_id: int, reason: str = "对方拒绝接收该文件"):
        with self._lock:
            if not self._pending_offer or self._pending_offer[0].transfer_id != transfer_id:
                return
            self._pending_offer = None
            try:
                self.engine.send_control(MessageType.FILE_REJECT, {"reason": reason}, transfer_id)
            except (ConnectionError, OSError):
                pass
            if self.current and self.current.transfer_id == transfer_id:
                self.current.state = AppState.CANCELLED
                self.current.error = "已拒绝接收"
                self._notify()
                self._finish_task(self.current)

    def _begin_receive(self, incoming: IncomingFileOffer, offer: dict, save_dir: Path):
        try:
            save_dir = Path(save_dir)
            save_dir.mkdir(parents=True, exist_ok=True)
            target = unique_path(save_dir, incoming.name)
            part = Path(str(target) + ".part")
            store = ResumeStore(part)
            info = store.load(offer)
            if info is None:
                if part.exists():
                    part.write_bytes(b"")
                info = ResumeInfo(incoming.name, incoming.size, incoming.sha256, incoming.chunk_size)
                store.save(info)

            stream = part.open("ab")
            self._receiver = {
                "transfer_id": incoming.transfer_id,
                "offer": offer,
                "is_dir_zip": incoming.is_dir_zip,
                "target": target,
                "part": part,
                "store": store,
                "info": info,
                "stream": stream,
                "buffer": {},
                "last_save": time.monotonic(),
            }
            prog = TransferProgress(
                transfer_id=incoming.transfer_id,
                name=incoming.name,
                size=incoming.size,
                direction="接收",
                state=AppState.RECEIVING,
                transferred=info.received_bytes,
                saved_path=str(target),
            )
            prog.restart_clock(info.received_bytes)
            self.current = prog
            self._notify()
            self.engine.send_control(
                MessageType.FILE_ACCEPT,
                {"resume_seq": info.next_seq, "chunk_size": incoming.chunk_size, "window_size": self.engine.window_size},
                incoming.transfer_id,
            )
        except Exception as exc:
            try:
                self.engine.send_control(MessageType.FILE_REJECT, {"reason": f"对方无法创建接收文件：{exc}"}, incoming.transfer_id)
            except (ConnectionError, OSError):
                pass
            if not self.current or self.current.transfer_id != incoming.transfer_id:
                self.current = TransferProgress(incoming.transfer_id, incoming.name, incoming.size, "接收", AppState.RECEIVING)
            self._fail(f"准备接收文件失败：{exc}")

    def _receive_data(self, frame: Frame):
        r = self._receiver
        if not r or frame.transfer_id != r["transfer_id"] or "result" in r:
            return
        info: ResumeInfo = r["info"]
        if frame.seq < info.next_seq:
            try:
                self.engine.send(Frame(MessageType.ACK, frame.transfer_id, ack=info.next_seq - 1))
            except (ConnectionError, OSError):
                pass
            return

        # 限制乱序缓存大小，防止异常对端撑爆内存
        if frame.seq - info.next_seq < 256:
            r["buffer"][frame.seq] = frame.payload
        while info.next_seq in r["buffer"]:
            data = r["buffer"].pop(info.next_seq)
            r["stream"].write(data)
            info.next_seq += 1
            info.received_bytes += len(data)

        if self.current and self.current.transfer_id == r["transfer_id"]:
            self.current.transferred = info.received_bytes
            self._notify()

        if info.next_seq > 0:
            try:
                self.engine.send(Frame(MessageType.ACK, frame.transfer_id, ack=info.next_seq - 1))
            except (ConnectionError, OSError):
                pass

        if info.received_bytes % 262144 < info.chunk_size or time.monotonic() - r["last_save"] > 2.0:
            r["stream"].flush()
            r["store"].save(info)
            r["last_save"] = time.monotonic()

    def _finish_receive(self, frame: Frame):
        r = self._receiver
        if not r or frame.transfer_id != r["transfer_id"]:
            return
        if "result" in r:
            self._send_result_burst(r["result"], frame.transfer_id)
            return

        r["stream"].flush()
        os.fsync(r["stream"].fileno())
        r["stream"].close()
        r["store"].save(r["info"])

        prog = self.current
        prog.state = AppState.VERIFYING
        self._notify()

        actual_size = r["part"].stat().st_size
        digest = file_sha256(r["part"])
        expected_hash = r["offer"]["sha256"]
        expected_size = int(r["offer"]["size"])
        success = digest == expected_hash and actual_size == expected_size
        if success:
            os.replace(r["part"], r["target"])
            r["store"].clear()
        else:
            logging.error(
                "完整性校验失败 task=%s size=%s/%s sha256=%s/%s",
                frame.transfer_id, actual_size, expected_size, digest, expected_hash,
            )
            r["store"].save(r["info"])

        result = {
            "success": success,
            "reason": "" if success else "SHA-256 完整性校验失败",
            "actual_size": actual_size,
            "expected_size": expected_size,
            "actual_sha256": digest,
        }
        r["result"] = result
        # 先回复结果，让发送方尽快结束；解压等耗时操作随后进行
        self._send_result_burst(result, frame.transfer_id)

        if success:
            saved = r["target"]
            if r.get("is_dir_zip"):
                try:
                    saved = extract_folder_zip(r["target"])
                except Exception as exc:
                    logging.exception("文件夹解压失败")
                    self.message_callback(f"文件夹解压失败，已保留压缩包：{exc}")
            prog.saved_path = str(saved)
            prog.state = AppState.COMPLETED
        else:
            prog.state = AppState.FAILED
            prog.error = "SHA-256 校验失败"
        self._notify()
        self._finish_task(prog)

    def _send_result_burst(self, result: dict, transfer_id: int):
        def send():
            for index in range(3):
                try:
                    self.engine.send_control(MessageType.RESULT, result, transfer_id)
                except (ConnectionError, OSError):
                    return
                if index < 2:
                    time.sleep(0.1)

        threading.Thread(target=send, daemon=True).start()

    # ------------------------------------------------------------------ 取消 / 异常
    def _handle_remote_abort(self, transfer_id: int, msg_type: MessageType, reason: str):
        with self._lock:
            if self._pending_offer and self._pending_offer[0].transfer_id == transfer_id:
                self._pending_offer = None
                if self.current and self.current.transfer_id == transfer_id:
                    self.current.state = AppState.CANCELLED
                    self.current.error = reason
                    self._notify()
                    self._finish_task(self.current)
                try:
                    self.on_offer_cancelled(transfer_id, reason)
                except Exception:
                    logging.exception("关闭接收弹窗回调失败")
                return

            sender = self._sender
            if sender and sender["transfer_id"] == transfer_id:
                if msg_type == MessageType.BUSY and not sender["accepted"].is_set():
                    # 对方暂时忙碌：保持请求，等待对方空闲后由重发机制继续
                    if transfer_id not in self._busy_notified:
                        self._busy_notified.add(transfer_id)
                        self.message_callback("对方正忙，等待对方完成当前任务后自动继续…")
                    return
                sender["cancel"] = True
                sender["accepted"].set()
                sender["result"].set()
                self.engine.clear_pending(transfer_id)
                self._queue.clear()
                self._cleanup_sender_temp()
                self._sender = None
                if self.current and self.current.transfer_id == transfer_id:
                    self.current.state = AppState.CANCELLED if msg_type == MessageType.CANCEL else AppState.FAILED
                    self.current.error = reason
                    self._notify()
                    self._finish_task(self.current)
                self.message_callback(reason)
                return

            r = self._receiver
            if r and r["transfer_id"] == transfer_id and "result" not in r:
                self._close_receiver_preserve_resume()
                if self.current and self.current.transfer_id == transfer_id:
                    self.current.state = AppState.CANCELLED if msg_type == MessageType.CANCEL else AppState.FAILED
                    self.current.error = reason
                    self._notify()
                    self._finish_task(self.current)
                self.message_callback(reason)

    def cancel(self, reason: str = "用户取消"):
        with self._lock:
            self._queue.clear()

            if self._pending_offer:
                self.reject_incoming_offer(self._pending_offer[0].transfer_id, reason)
                return

            if not self.current or self.current.state in FINAL_STATES:
                return

            tid = self.current.transfer_id
            sender = self._sender
            if sender and sender["transfer_id"] == tid:
                sender["cancel"] = True
                sender["accepted"].set()
                sender["result"].set()
                self.engine.clear_pending(tid)
                self._cleanup_sender_temp()
                self._sender = None

            if self._receiver and self._receiver["transfer_id"] == tid:
                self._close_receiver_preserve_resume()

            if self.engine.ready and self.current.state != AppState.PREPARING:
                try:
                    self.engine.send_control(MessageType.CANCEL, {"reason": "对方取消了传输"}, tid)
                except (ConnectionError, OSError):
                    pass

            self.current.state = AppState.CANCELLED
            self.current.error = reason
            self._notify()
            self._finish_task(self.current)

    def handle_unpaired(self, reason: str):
        with self._lock:
            self._queue.clear()
            self.session_auto_dir = None

            if self._pending_offer:
                tid = self._pending_offer[0].transfer_id
                self._pending_offer = None
                try:
                    self.on_offer_cancelled(tid, reason)
                except Exception:
                    pass

            sender = self._sender
            if sender:
                sender["cancel"] = True
                sender["accepted"].set()
                sender["result"].set()
                self.engine.clear_pending(sender["transfer_id"])
                self._cleanup_sender_temp()
                self._sender = None

            if self._receiver:
                self._close_receiver_preserve_resume()

            if self._is_busy() and self.current:
                self.current.state = AppState.FAILED
                self.current.error = f"连接已断开（{reason}）"
                self._notify()
                self._finish_task(self.current)

    def on_protocol_error(self, transfer_id: int, text: str):
        with self._lock:
            sender = self._sender
            if sender and sender["transfer_id"] == transfer_id:
                sender["cancel"] = True
                sender["accepted"].set()
                sender["result"].set()
                self.engine.clear_pending(transfer_id)
                self._queue.clear()
                try:
                    self.engine.send_control(MessageType.CANCEL, {"reason": text}, transfer_id)
                except (ConnectionError, OSError):
                    pass
                self._fail(text)

    def _handle_retry(self, transfer_id: int):
        if self.current and self.current.transfer_id == transfer_id:
            self.current.retries += 1
            self._notify()

    def _close_receiver_preserve_resume(self):
        r = self._receiver
        self._receiver = None
        if not r:
            return
        try:
            if not r["stream"].closed:
                r["stream"].flush()
                r["stream"].close()
            if "result" not in r:
                r["store"].save(r["info"])
        except Exception:
            logging.exception("保存接收断点失败")

    def _fail(self, text: str):
        self._cleanup_sender_temp()
        self._sender = None
        prog = self.current
        if prog and prog.state not in FINAL_STATES:
            prog.state = AppState.FAILED
            prog.error = text
            self._notify()
            self._finish_task(prog)
        self.message_callback(text)

    def _cleanup_sender_temp(self):
        sender = self._sender
        if not sender:
            return
        item = sender.get("file")
        if item and item.temporary:
            try:
                item.path.unlink(missing_ok=True)
            except OSError:
                logging.warning("无法清理发送快照: %s", item.path)

    def _finish_task(self, progress: TransferProgress):
        """任务进入终态：记录历史；发送失败则清空队列；随后尝试启动队列中的下一项。"""
        if progress.transfer_id not in self._record_emitted:
            self._record_emitted.add(progress.transfer_id)
            rec = TransferRecord(
                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                direction=progress.direction,
                name=progress.name,
                size=progress.size,
                status=progress.state.value,
                saved_path=progress.saved_path,
                error=progress.error,
            )
            try:
                self.on_record(rec)
            except Exception:
                logging.exception("传输记录回调失败")
        if progress.direction == "发送" and progress.state != AppState.COMPLETED:
            self._queue.clear()
        self._kick_queue()

    def _notify(self):
        prog = self.current
        if prog:
            # 传递快照，避免 UI 线程读取时被工作线程并发修改
            self.progress_callback(replace(prog))
