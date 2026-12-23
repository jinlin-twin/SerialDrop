from dataclasses import replace
from datetime import datetime
import json
import logging
import random
import threading

from app.constants import FrameFlags, MAX_BOARD_TEXT_BYTES, MessageType
from app.models import BoardMessage
from app.protocol.frame import Frame
from app.protocol.messages import parse_json


class BoardManager:
    """双机公共留言板管理器（纯内存，每次重启自动清空，独立于文件传输通道）。"""

    def __init__(self, device_name: str = ""):
        self.device_name = (device_name or "PC").strip()
        self.engine = None
        self.messages: list[BoardMessage] = []

        self._lock = threading.RLock()
        self._seen_msg_ids: set[int] = set()
        self._seen_ops: set[int] = set()
        self._incoming_chunks: dict[int, tuple[int, dict[int, bytes]]] = {}
        self._outgoing_chunks: dict[int, set[int]] = {}
        self._outgoing_ops: dict[int, str] = {}

        # 事件回调
        self.on_message_added = lambda msg: None
        self.on_message_delivered = lambda msg_id: None
        self.on_message_deleted = lambda msg_id, is_local: None
        self.on_board_cleared = lambda is_local, by: None
        self.on_board_error = lambda msg_id, reason: None

    def attach_engine(self, engine):
        self.detach_engine()
        self.engine = engine
        if engine is not None:
            engine.add_handler(self)

    def detach_engine(self):
        if self.engine is not None:
            try:
                self.engine.handlers.remove(self)
            except ValueError:
                pass
        with self._lock:
            self._incoming_chunks.clear()
            self._outgoing_chunks.clear()
            self._outgoing_ops.clear()
        self.engine = None

    def __call__(self, frame: Frame):
        self.handle_frame(frame)

    def post_text(self, text: str) -> BoardMessage:
        engine = self.engine
        if not engine or not engine.ready:
            raise RuntimeError("双方尚未配对连接，无法发送留言")
        clean_text = text.strip()
        if not clean_text:
            raise ValueError("留言内容不能为空")

        raw_text_bytes = text.encode("utf-8")
        if len(raw_text_bytes) > MAX_BOARD_TEXT_BYTES:
            raise ValueError("单条留言超过 64 KB，建议使用文件传输")

        msg_id = random.randint(1, 0xFFFFFFFF)
        ts = datetime.now().strftime("%H:%M:%S")
        sender = (engine.device_name or self.device_name or "本机").strip()
        payload_bytes = json.dumps(
            {"id": msg_id, "sender": sender, "ts": ts, "text": text},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")

        chunk_size = max(256, min(int(engine.chunk_size), 2048))
        chunks = [payload_bytes[i : i + chunk_size] for i in range(0, len(payload_bytes), chunk_size)]
        total = len(chunks)

        msg = BoardMessage(
            msg_id=msg_id,
            sender=sender,
            text=text,
            timestamp=ts,
            is_local=True,
            delivered=False,
            failed=False,
        )

        with self._lock:
            self._seen_msg_ids.add(msg_id)
            self.messages.append(msg)
            self._outgoing_chunks[msg_id] = set(range(total))

        self._safe_emit(self.on_message_added, replace(msg))

        try:
            for idx, chunk in enumerate(chunks):
                engine.send(
                    Frame(
                        MessageType.BOARD_POST,
                        transfer_id=msg_id,
                        seq=idx,
                        ack=total,
                        payload=chunk,
                        flags=FrameFlags.ACK_REQUIRED,
                    ),
                    track=True,
                )
        except Exception as exc:
            with self._lock:
                self._outgoing_chunks.pop(msg_id, None)
                msg.failed = True
            self._safe_emit(self.on_board_error, msg_id, f"发送留言失败：{exc}")
            raise

        return replace(msg)

    def delete_message(self, msg_id: int) -> bool:
        removed = False
        with self._lock:
            for i, m in enumerate(self.messages):
                if m.msg_id == msg_id:
                    self.messages.pop(i)
                    removed = True
                    break
            self._outgoing_chunks.pop(msg_id, None)
            self._incoming_chunks.pop(msg_id, None)
            self._seen_msg_ids.add(msg_id)

        if self.engine:
            self.engine.clear_pending(msg_id)

        if removed:
            self._safe_emit(self.on_message_deleted, msg_id, True)

        if self.engine and self.engine.ready and removed:
            op_id = random.randint(1, 0xFFFFFFFF)
            sender = (self.engine.device_name or self.device_name or "本机").strip()
            body = json.dumps(
                {"id": msg_id, "by": sender},
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
            with self._lock:
                self._outgoing_ops[op_id] = "delete"
            try:
                self.engine.send(
                    Frame(
                        MessageType.BOARD_DELETE,
                        transfer_id=op_id,
                        seq=0,
                        ack=1,
                        payload=body,
                        flags=FrameFlags.ACK_REQUIRED,
                    ),
                    track=True,
                )
            except (ConnectionError, OSError) as exc:
                logging.warning("同步删除留言失败: %s", exc)

        return removed

    def clear_board(self):
        with self._lock:
            old_msg_ids = list(self._outgoing_chunks.keys())
            self.messages.clear()
            self._incoming_chunks.clear()
            self._outgoing_chunks.clear()
            sender = ((self.engine.device_name if self.engine else "") or self.device_name or "本机").strip()

        if self.engine:
            for mid in old_msg_ids:
                self.engine.clear_pending(mid)

        self._safe_emit(self.on_board_cleared, True, sender)

        if self.engine and self.engine.ready:
            op_id = random.randint(1, 0xFFFFFFFF)
            body = json.dumps(
                {"by": sender},
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
            with self._lock:
                self._outgoing_ops[op_id] = "clear"
            try:
                self.engine.send(
                    Frame(
                        MessageType.BOARD_CLEAR,
                        transfer_id=op_id,
                        seq=0,
                        ack=1,
                        payload=body,
                        flags=FrameFlags.ACK_REQUIRED,
                    ),
                    track=True,
                )
            except (ConnectionError, OSError) as exc:
                logging.warning("同步清空留言板失败: %s", exc)

    def handle_frame(self, frame: Frame):
        if frame.type == MessageType.BOARD_POST:
            self._handle_post(frame)
        elif frame.type == MessageType.BOARD_DELETE:
            self._handle_delete(frame)
        elif frame.type == MessageType.BOARD_CLEAR:
            self._handle_clear(frame)
        elif frame.type == MessageType.BOARD_ACK:
            self._handle_ack(frame)

    def _send_board_ack(self, transfer_id: int, seq: int):
        engine = self.engine
        if not engine or not engine.transport.is_connected():
            return
        try:
            engine.send(Frame(MessageType.BOARD_ACK, transfer_id=transfer_id, seq=0, ack=seq))
        except (ConnectionError, OSError):
            pass

    def _handle_post(self, frame: Frame):
        msg_id = frame.transfer_id
        seq = frame.seq
        total = max(1, frame.ack)

        self._send_board_ack(msg_id, seq)

        assembled: bytes | None = None
        with self._lock:
            if msg_id in self._seen_msg_ids:
                return
            entry = self._incoming_chunks.get(msg_id)
            if entry is None:
                chunks: dict[int, bytes] = {}
                self._incoming_chunks[msg_id] = (total, chunks)
            else:
                total, chunks = entry
            chunks[seq] = frame.payload
            if len(chunks) >= total:
                if all(i in chunks for i in range(total)):
                    assembled = b"".join(chunks[i] for i in range(total))
                self._incoming_chunks.pop(msg_id, None)

        if assembled is None:
            return

        try:
            data = parse_json(assembled)
            sender = str(data.get("sender") or (self.engine.peer_name if self.engine else "") or "对方电脑")
            ts = str(data.get("ts") or datetime.now().strftime("%H:%M:%S"))
            text = str(data.get("text", ""))
        except Exception as exc:
            logging.warning("解析留言消息失败 msg_id=%s: %s", msg_id, exc)
            return

        msg = BoardMessage(
            msg_id=msg_id,
            sender=sender,
            text=text,
            timestamp=ts,
            is_local=False,
            delivered=True,
            failed=False,
        )
        with self._lock:
            if msg_id in self._seen_msg_ids:
                return
            self._seen_msg_ids.add(msg_id)
            self.messages.append(msg)

        self._safe_emit(self.on_message_added, replace(msg))

    def _handle_delete(self, frame: Frame):
        op_id = frame.transfer_id
        self._send_board_ack(op_id, frame.seq)

        try:
            data = parse_json(frame.payload)
            target_id = int(data["id"])
        except Exception as exc:
            logging.warning("解析删除留言指令失败: %s", exc)
            return

        removed = False
        with self._lock:
            if op_id in self._seen_ops:
                return
            self._seen_ops.add(op_id)
            self._seen_msg_ids.add(target_id)
            self._incoming_chunks.pop(target_id, None)
            self._outgoing_chunks.pop(target_id, None)
            for i, m in enumerate(self.messages):
                if m.msg_id == target_id:
                    self.messages.pop(i)
                    removed = True
                    break

        if removed:
            self._safe_emit(self.on_message_deleted, target_id, False)

    def _handle_clear(self, frame: Frame):
        op_id = frame.transfer_id
        self._send_board_ack(op_id, frame.seq)

        try:
            data = parse_json(frame.payload)
            by = str(data.get("by") or "对方")
        except Exception:
            by = "对方"

        with self._lock:
            if op_id in self._seen_ops:
                return
            self._seen_ops.add(op_id)
            old_msg_ids = list(self._outgoing_chunks.keys())
            self.messages.clear()
            self._incoming_chunks.clear()
            self._outgoing_chunks.clear()

        if self.engine:
            for mid in old_msg_ids:
                self.engine.clear_pending(mid)

        self._safe_emit(self.on_board_cleared, False, by)

    def _handle_ack(self, frame: Frame):
        tid = frame.transfer_id
        delivered_id: int | None = None
        with self._lock:
            if tid in self._outgoing_ops:
                self._outgoing_ops.pop(tid, None)
                return
            remaining = self._outgoing_chunks.get(tid)
            if remaining is None:
                return
            remaining.discard(frame.ack)
            if not remaining:
                self._outgoing_chunks.pop(tid, None)
                for m in self.messages:
                    if m.msg_id == tid:
                        m.delivered = True
                        m.failed = False
                        delivered_id = tid
                        break

        if delivered_id is not None:
            self._safe_emit(self.on_message_delivered, delivered_id)

    def on_protocol_error(self, transfer_id: int, text: str):
        failed_msg = False
        with self._lock:
            if transfer_id in self._outgoing_ops:
                self._outgoing_ops.pop(transfer_id, None)
                return
            if transfer_id in self._outgoing_chunks:
                self._outgoing_chunks.pop(transfer_id, None)
                for m in self.messages:
                    if m.msg_id == transfer_id:
                        m.failed = True
                        m.delivered = False
                        failed_msg = True
                        break
        if failed_msg:
            self._safe_emit(self.on_board_error, transfer_id, text)

    @staticmethod
    def _safe_emit(fn, *args):
        try:
            fn(*args)
        except Exception:
            logging.exception("留言板回调执行失败")
