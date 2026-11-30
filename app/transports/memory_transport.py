import random
import threading
import time

from .base import TransportBase


class MemoryTransport(TransportBase):
    """内存双端模拟传输通道，用于端到端自动化测试或无硬件联调。"""

    def __init__(self, name: str = "mem", drop_rate: float = 0.0, corrupt_once: bool = False):
        super().__init__()
        self.name = name
        self.drop_rate = float(drop_rate)
        self.corrupt_once = corrupt_once
        self._corrupted_done = False
        self._connected = False
        self._peer: MemoryTransport | None = None
        self._lock = threading.Lock()
        self.drop_next_data_frames = 0

    def bind_peer(self, peer: "MemoryTransport"):
        self._peer = peer

    def connect(self):
        self._connected = True
        self.on_connected()

    def disconnect(self):
        was = self._connected
        self._connected = False
        if was:
            self.on_disconnected()

    def is_connected(self) -> bool:
        return self._connected

    def send(self, data: bytes):
        if not self._connected:
            raise ConnectionError("模拟链路未连接")
        peer = self._peer
        if peer is None or not peer.is_connected():
            return

        payload = bytes(data)
        with self._lock:
            if self.drop_next_data_frames > 0 and len(payload) > 40:
                self.drop_next_data_frames -= 1
                return
            if self.corrupt_once and not self._corrupted_done and len(payload) > 10:
                self._corrupted_done = True
                mid = len(payload) // 2
                payload = payload[:mid] + bytes([payload[mid] ^ 0xFF or 1]) + payload[mid + 1 :]
            elif self.drop_rate > 0 and random.random() < self.drop_rate:
                return

        def deliver():
            time.sleep(0.001)
            if peer.is_connected():
                peer.on_received(payload)

        threading.Thread(target=deliver, daemon=True).start()


def create_memory_link(drop_rate: float = 0.0, corrupt_once: bool = False) -> tuple[MemoryTransport, MemoryTransport]:
    a = MemoryTransport("A", drop_rate=drop_rate, corrupt_once=corrupt_once)
    b = MemoryTransport("B", drop_rate=drop_rate, corrupt_once=False)
    a.bind_peer(b)
    b.bind_peer(a)
    return a, b
