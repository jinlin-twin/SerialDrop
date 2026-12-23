import logging
import queue
import random
import socket
import threading
import time
from dataclasses import dataclass

from app import __version__
from app.constants import FrameFlags, MessageType
from app.models import IncomingPairRequest, PairState
from .frame import Frame
from .messages import json_payload, parse_json
from .parser import FrameParser


@dataclass
class Pending:
    frame: Frame
    sent_at: float
    retries: int = 0


class ProtocolEngine:
    """单线程协议收发引擎：支持类蓝牙配对、心跳保活、累计 ACK 滑动窗口与线程安全重传。"""

    def __init__(
        self,
        transport,
        device_name: str = "",
        chunk_size: int = 1024,
        window_size: int = 8,
        timeout: float = 1.5,
        max_retries: int = 10,
        pair_timeout: float = 30.0,
        keepalive_interval: float = 5.0,
        keepalive_timeout: float = 18.0,
        baudrate: int | None = None,
        bits_per_char: float = 10.0,
    ):
        self.transport = transport
        self.device_name = (device_name or socket.gethostname() or "Windows-PC").strip()
        self._local_chunk_size = int(chunk_size)
        self._local_window_size = int(window_size)
        self.chunk_size = self._local_chunk_size
        self.window_size = self._local_window_size
        self._base_timeout = float(timeout)
        self.timeout = float(timeout)
        self.max_retries = int(max_retries)
        self.pair_timeout = float(pair_timeout)
        self.keepalive_interval = float(keepalive_interval)
        self._base_keepalive_timeout = float(keepalive_timeout)
        self.keepalive_timeout = float(keepalive_timeout)
        self.baudrate = int(baudrate) if baudrate else None
        self.bits_per_char = float(bits_per_char)

        self.parser = FrameParser()
        self.inbox: queue.Queue[bytes] = queue.Queue()
        self.handlers = []
        self.pending: dict[tuple[int, int], Pending] = {}
        self._pending_lock = threading.Lock()
        self._state_lock = threading.RLock()

        self.running = False
        self._thread: threading.Thread | None = None
        self.last_rx = time.monotonic()

        self.pair_state = PairState.IDLE
        self.peer_name = ""
        self.session_id = 0
        self._incoming_req: IncomingPairRequest | None = None
        self._pair_started_at = 0.0
        self._pair_last_send = 0.0
        self._last_keepalive_sent = 0.0

        # 事件回调
        self.on_pair_state_changed = lambda state, info: None
        self.on_pair_request = lambda req: None
        self.on_pair_cancelled = lambda reason: None
        self.on_paired = lambda peer_name, chunk, window: None
        self.on_unpaired = lambda reason: None
        self.on_retry = lambda transfer_id: None
        self.on_ready = lambda: None

        transport.on_received = self.inbox.put
        self._recompute_timing()

    def _recompute_timing(self):
        """按波特率与窗口大小自适应重传/心跳超时：低波特率下一个窗口的发送时间可能长达数秒。"""
        if not self.baudrate:
            self.timeout = self._base_timeout
            self.keepalive_timeout = self._base_keepalive_timeout
            return
        frame_bytes = self.chunk_size + 32 + self.chunk_size // 254
        frame_time = frame_bytes * self.bits_per_char / self.baudrate
        self.timeout = max(self._base_timeout, self.window_size * frame_time * 1.6 + 0.8)
        self.keepalive_timeout = max(self._base_keepalive_timeout, self.timeout * 2 + 6)

    @property
    def ready(self) -> bool:
        return self.pair_state == PairState.PAIRED

    def add_handler(self, handler):
        self.handlers.append(handler)

    def clear_pending(self, transfer_id: int | None = None):
        with self._pending_lock:
            if transfer_id is None:
                self.pending.clear()
            else:
                for key in list(self.pending):
                    if key[0] == transfer_id:
                        del self.pending[key]

    def pending_count(self, transfer_id: int) -> int:
        with self._pending_lock:
            return sum(1 for k in self.pending if k[0] == transfer_id)

    def start(self):
        if self.running:
            return
        self.running = True
        self._reset_session_fields()
        self._set_pair_state(PairState.LISTENING)
        self._thread = threading.Thread(target=self._run, name="ProtocolEngine", daemon=True)
        self._thread.start()

    def stop(self):
        was_paired = self.pair_state == PairState.PAIRED
        if was_paired and self.transport.is_connected():
            try:
                self.send_control(MessageType.DISCONNECT, {"reason": "对端关闭串口或退出程序"}, self.session_id)
            except (ConnectionError, OSError):
                pass
        elif self.pair_state == PairState.REQUESTING and self.transport.is_connected():
            try:
                self.send_control(MessageType.PAIR_CANCEL, {"reason": "发起方关闭了串口"}, self.session_id)
            except (ConnectionError, OSError):
                pass

        self.running = False
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(2)
        self._thread = None
        self.clear_pending()
        self._reset_session_fields()
        self._set_pair_state(PairState.IDLE)

    def send(self, frame: Frame, track: bool = False):
        if track:
            with self._pending_lock:
                self.pending[(frame.transfer_id, frame.seq)] = Pending(frame, time.monotonic())
        try:
            self.transport.send(frame.encode())
        except Exception:
            if track:
                with self._pending_lock:
                    self.pending.pop((frame.transfer_id, frame.seq), None)
            raise

    def send_control(self, typ: MessageType, value: dict, transfer_id: int = 0, seq: int = 0, ack: int = 0):
        self.send(Frame(typ, transfer_id, seq, ack, json_payload(value)))

    def request_pair(self) -> int:
        if not self.transport.is_connected():
            raise ConnectionError("串口尚未打开，请先打开串口")
        with self._state_lock:
            if self.pair_state != PairState.LISTENING:
                raise RuntimeError(f"当前状态为「{self.pair_state.value}」，无法发起配对")
            self.session_id = random.randint(1, 0xFFFFFFFF)
            self._pair_started_at = time.monotonic()
            self._pair_last_send = 0.0
            self._set_pair_state(
                PairState.REQUESTING,
                {"session_id": self.session_id},
            )
            self._send_pair_req()
            return self.session_id

    def cancel_pair_request(self):
        with self._state_lock:
            if self.pair_state != PairState.REQUESTING:
                return
            sid = self.session_id
            if self.transport.is_connected():
                try:
                    self.send_control(MessageType.PAIR_CANCEL, {"reason": "对方取消了连接请求"}, sid)
                except (ConnectionError, OSError):
                    pass
            self._reset_session_fields()
            self._set_pair_state(PairState.LISTENING)

    def accept_pair(self, session_id: int):
        with self._state_lock:
            if self.pair_state != PairState.INCOMING or self.session_id != session_id or not self._incoming_req:
                return
            req = self._incoming_req
            chunk = min(self._local_chunk_size, req.max_payload)
            window = min(self._local_window_size, req.max_window, 16)
            self._enter_paired(req.peer_name, session_id, chunk, window)
            self._send_pair_accept_burst(session_id, chunk, window)

    def reject_pair(self, session_id: int, reason: str = "对方拒绝了连接请求"):
        with self._state_lock:
            if self.pair_state != PairState.INCOMING or self.session_id != session_id:
                return
            if self.transport.is_connected():
                try:
                    self.send_control(MessageType.PAIR_REJECT, {"reason": reason}, session_id)
                except (ConnectionError, OSError):
                    pass
            self._reset_session_fields()
            self._set_pair_state(PairState.LISTENING)

    def unpair(self, reason: str = "本端已断开配对"):
        with self._state_lock:
            was_paired = self.pair_state == PairState.PAIRED
            sid = self.session_id
            if was_paired and self.transport.is_connected():
                try:
                    self.send_control(MessageType.DISCONNECT, {"reason": reason}, sid)
                except (ConnectionError, OSError):
                    pass
            self.clear_pending()
            self._reset_session_fields()
            target_state = PairState.LISTENING if self.running else PairState.IDLE
            self._set_pair_state(target_state)
        if was_paired:
            self._safe_callback(self.on_unpaired, reason)

    def _send_pair_req(self):
        self.send_control(
            MessageType.PAIR_REQ,
            {
                "protocol": 1,
                "app_version": __version__,
                "device_name": self.device_name,
                "max_payload": self._local_chunk_size,
                "max_window": self._local_window_size,
            },
            transfer_id=self.session_id,
        )
        self._pair_last_send = time.monotonic()

    def _send_pair_accept_burst(self, session_id: int, chunk: int, window: int):
        payload = {
            "device_name": self.device_name,
            "chunk_size": chunk,
            "window_size": window,
        }
        for _ in range(2):
            try:
                self.send_control(MessageType.PAIR_ACCEPT, payload, transfer_id=session_id)
            except (ConnectionError, OSError):
                break

    def _enter_paired(self, peer_name: str, session_id: int, chunk: int, window: int):
        self.peer_name = peer_name
        self.session_id = session_id
        self.chunk_size = max(64, int(chunk))
        self.window_size = max(1, int(window))
        self._recompute_timing()
        self._incoming_req = None
        self.last_rx = time.monotonic()
        self._last_keepalive_sent = time.monotonic()
        self._set_pair_state(
            PairState.PAIRED,
            {"peer_name": self.peer_name, "chunk_size": self.chunk_size, "window_size": self.window_size},
        )
        self._safe_callback(self.on_paired, self.peer_name, self.chunk_size, self.window_size)
        self._safe_callback(self.on_ready)

    def _reset_session_fields(self):
        self.peer_name = ""
        self.session_id = 0
        self._incoming_req = None
        self.chunk_size = self._local_chunk_size
        self.window_size = self._local_window_size
        self._pair_started_at = 0.0
        self._pair_last_send = 0.0
        self._last_keepalive_sent = 0.0
        self._recompute_timing()

    def _set_pair_state(self, state: PairState, info: dict | None = None):
        self.pair_state = state
        self._safe_callback(self.on_pair_state_changed, state, info or {})

    @staticmethod
    def _safe_callback(fn, *args):
        try:
            fn(*args)
        except Exception:
            logging.exception("协议回调执行失败")

    def _run(self):
        while self.running:
            try:
                data = self.inbox.get(timeout=0.05)
            except queue.Empty:
                data = None

            if data:
                try:
                    frames = self.parser.feed(data)
                except Exception:
                    logging.exception("解析串口数据失败")
                    frames = []
                for frame in frames:
                    # 单个异常帧不得拖垮整个协议线程
                    try:
                        self._handle(frame)
                    except Exception:
                        logging.exception("处理协议帧失败: %s", frame.type)

            now = time.monotonic()
            for tick in (self._tick_pairing, self._tick_keepalive, self._tick_retransmissions):
                try:
                    tick(now)
                except Exception:
                    logging.exception("协议定时任务异常")

    def _tick_pairing(self, now: float):
        cancel_reason = None
        with self._state_lock:
            if self.pair_state == PairState.REQUESTING:
                if now - self._pair_started_at >= self.pair_timeout:
                    sid = self.session_id
                    if self.transport.is_connected():
                        try:
                            self.send_control(MessageType.PAIR_CANCEL, {"reason": "连接请求超时"}, sid)
                        except (ConnectionError, OSError):
                            pass
                    self._reset_session_fields()
                    self._set_pair_state(PairState.LISTENING)
                    cancel_reason = (
                        "连接请求超时，对方未响应。\n"
                        "请确认对方已打开串口、双方波特率等参数一致，并使用交叉串口线连接。"
                    )
                elif self.transport.is_connected() and now - self._pair_last_send >= 2.0:
                    try:
                        self._send_pair_req()
                    except (ConnectionError, OSError) as exc:
                        logging.warning("重发 PAIR_REQ 失败: %s", exc)
            elif self.pair_state == PairState.INCOMING:
                if now - self._pair_started_at >= self.pair_timeout:
                    self._reset_session_fields()
                    self._set_pair_state(PairState.LISTENING)
                    cancel_reason = "连接请求已超时关闭"
        if cancel_reason:
            self._safe_callback(self.on_pair_cancelled, cancel_reason)

    def _tick_keepalive(self, now: float):
        unpair_reason = None
        with self._state_lock:
            if self.pair_state != PairState.PAIRED:
                return
            if now - self.last_rx >= self.keepalive_timeout:
                self.clear_pending()
                self._reset_session_fields()
                self._set_pair_state(PairState.LISTENING)
                unpair_reason = "心跳超时，对端可能已断开或串口线路中断"
            elif self.transport.is_connected() and now - self._last_keepalive_sent >= self.keepalive_interval:
                try:
                    self.send(Frame(MessageType.KEEPALIVE, self.session_id))
                    self._last_keepalive_sent = now
                except (ConnectionError, OSError) as exc:
                    logging.warning("发送心跳失败: %s", exc)
        if unpair_reason:
            self._safe_callback(self.on_unpaired, unpair_reason)

    def _tick_retransmissions(self, now: float):
        expired: list[Frame] = []
        with self._pending_lock:
            for key, item in list(self.pending.items()):
                if now - item.sent_at >= self.timeout:
                    if item.retries >= self.max_retries:
                        del self.pending[key]
                        expired.append(item.frame)
                        continue
                    retrans = Frame(
                        item.frame.type,
                        item.frame.transfer_id,
                        item.frame.seq,
                        item.frame.ack,
                        item.frame.payload,
                        item.frame.flags | FrameFlags.RETRANSMIT,
                    )
                    try:
                        self.transport.send(retrans.encode())
                        item.sent_at = now
                        item.retries += 1
                        tid = item.frame.transfer_id
                    except (ConnectionError, OSError) as exc:
                        logging.warning("重传发送失败: %s", exc)
                        tid = None
                    if tid is not None:
                        self._safe_callback(self.on_retry, tid)

        for frame in expired:
            self._emit_error(frame, "重传次数已达上限，请检查串口连接质量")

    def _handle(self, frame: Frame):
        self.last_rx = time.monotonic()

        if frame.type == MessageType.PAIR_REQ:
            self._handle_pair_req(frame)
            return
        if frame.type == MessageType.PAIR_ACCEPT:
            self._handle_pair_accept(frame)
            return
        if frame.type == MessageType.PAIR_REJECT:
            self._handle_pair_reject(frame)
            return
        if frame.type == MessageType.PAIR_CANCEL:
            self._handle_pair_cancel(frame)
            return
        if frame.type == MessageType.DISCONNECT:
            self._handle_disconnect(frame)
            return
        if frame.type == MessageType.KEEPALIVE:
            if self.pair_state == PairState.PAIRED and self.transport.is_connected():
                try:
                    self.send(Frame(MessageType.KEEPALIVE_ACK, self.session_id))
                except (ConnectionError, OSError):
                    pass
            return
        if frame.type == MessageType.KEEPALIVE_ACK:
            return

        if self.pair_state != PairState.PAIRED:
            return

        if frame.type == MessageType.ACK:
            with self._pending_lock:
                for key in list(self.pending):
                    if key[0] == frame.transfer_id and key[1] <= frame.ack:
                        del self.pending[key]
        elif frame.type == MessageType.BOARD_ACK:
            with self._pending_lock:
                self.pending.pop((frame.transfer_id, frame.ack), None)

        for handler in list(self.handlers):
            try:
                handler(frame)
            except Exception:
                logging.exception("协议消息处理失败")

    def _handle_pair_req(self, frame: Frame):
        try:
            peer = parse_json(frame.payload)
        except ValueError:
            return
        sid = frame.transfer_id
        peer_name = str(peer.get("device_name") or "对端电脑")
        max_payload = int(peer.get("max_payload", 1024))
        max_window = int(peer.get("max_window", 8))

        req_to_emit = None
        with self._state_lock:
            if self.pair_state == PairState.PAIRED:
                if sid == self.session_id:
                    self._send_pair_accept_burst(sid, self.chunk_size, self.window_size)
                return

            if self.pair_state == PairState.REQUESTING:
                # 双方几乎同时点击发起连接：大 session_id 作为发起胜出方，小 session_id 自动接受，避免死锁
                if (sid, peer_name) > (self.session_id, self.device_name):
                    chunk = min(self._local_chunk_size, max_payload)
                    window = min(self._local_window_size, max_window, 16)
                    self._enter_paired(peer_name, sid, chunk, window)
                    self._send_pair_accept_burst(sid, chunk, window)
                return

            if self.pair_state == PairState.INCOMING:
                if sid == self.session_id:
                    return
                # 已有待处理的其他请求
                try:
                    self.send_control(MessageType.PAIR_REJECT, {"reason": "对方正在处理另一个连接请求"}, sid)
                except (ConnectionError, OSError):
                    pass
                return

            if self.pair_state == PairState.LISTENING:
                req_to_emit = IncomingPairRequest(
                    session_id=sid,
                    peer_name=peer_name,
                    max_payload=max_payload,
                    max_window=max_window,
                )
                self._incoming_req = req_to_emit
                self.session_id = sid
                self._pair_started_at = time.monotonic()
                self._set_pair_state(
                    PairState.INCOMING,
                    {"session_id": sid, "peer_name": peer_name},
                )

        if req_to_emit is not None:
            self._safe_callback(self.on_pair_request, req_to_emit)

    def _handle_pair_accept(self, frame: Frame):
        try:
            peer = parse_json(frame.payload)
        except ValueError:
            return
        with self._state_lock:
            if self.pair_state == PairState.REQUESTING and frame.transfer_id == self.session_id:
                peer_name = str(peer.get("device_name") or "对端电脑")
                chunk = int(peer.get("chunk_size", self._local_chunk_size))
                window = int(peer.get("window_size", self._local_window_size))
                self._enter_paired(peer_name, frame.transfer_id, chunk, window)
                return
            if self.pair_state == PairState.LISTENING and frame.transfer_id:
                # 本端已超时/取消，但对方刚好点了同意：通知对方断开，避免出现单边“已连接”
                try:
                    self.send_control(
                        MessageType.DISCONNECT,
                        {"reason": "连接请求已超时或已被取消，请重新发起连接"},
                        frame.transfer_id,
                    )
                except (ConnectionError, OSError):
                    pass

    def _handle_pair_reject(self, frame: Frame):
        try:
            data = parse_json(frame.payload)
        except ValueError:
            data = {}
        reason = str(data.get("reason") or "对方拒绝了连接请求")
        notify = False
        with self._state_lock:
            if self.pair_state == PairState.REQUESTING and frame.transfer_id == self.session_id:
                self._reset_session_fields()
                self._set_pair_state(PairState.LISTENING)
                notify = True
        if notify:
            self._safe_callback(self.on_pair_cancelled, reason)

    def _handle_pair_cancel(self, frame: Frame):
        try:
            data = parse_json(frame.payload)
        except ValueError:
            data = {}
        reason = str(data.get("reason") or "对方取消了连接请求")
        notify = False
        unpaired = False
        with self._state_lock:
            if self.pair_state == PairState.INCOMING and frame.transfer_id == self.session_id:
                self._reset_session_fields()
                self._set_pair_state(PairState.LISTENING)
                notify = True
            elif self.pair_state == PairState.PAIRED and frame.transfer_id == self.session_id:
                # 本端刚同意，但对方已超时取消：回退，避免单边连接
                self.clear_pending()
                self._reset_session_fields()
                self._set_pair_state(PairState.LISTENING)
                unpaired = True
        if notify:
            self._safe_callback(self.on_pair_cancelled, reason)
        if unpaired:
            self._safe_callback(self.on_unpaired, "对方的连接请求已超时或已取消，请重新发起连接")

    def _handle_disconnect(self, frame: Frame):
        try:
            data = parse_json(frame.payload)
        except ValueError:
            data = {}
        reason = str(data.get("reason") or "对端已断开连接")
        notify = False
        with self._state_lock:
            if self.pair_state == PairState.PAIRED and frame.transfer_id in (0, self.session_id):
                self.clear_pending()
                self._reset_session_fields()
                self._set_pair_state(PairState.LISTENING)
                notify = True
        if notify:
            self._safe_callback(self.on_unpaired, reason)

    def _emit_error(self, frame: Frame, text: str):
        logging.error("任务 %s seq %s: %s", frame.transfer_id, frame.seq, text)
        for handler in list(self.handlers):
            callback = getattr(handler, "on_protocol_error", None)
            if callback:
                try:
                    callback(frame.transfer_id, text)
                except Exception:
                    logging.exception("协议错误回调失败")
