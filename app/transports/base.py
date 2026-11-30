from abc import ABC, abstractmethod
from typing import Callable


class TransportBase(ABC):
    def __init__(self):
        self.on_received: Callable[[bytes], None] = lambda data: None
        self.on_connected: Callable[[], None] = lambda: None
        self.on_disconnected: Callable[[], None] = lambda: None
        self.on_error: Callable[[str], None] = lambda text: None
        self.on_status: Callable[[str], None] = lambda text: None
        # 链路意外中断（如 USB 转串口线被拔出），由上层负责关闭并提示用户
        self.on_link_lost: Callable[[str], None] = lambda reason: None

    @abstractmethod
    def connect(self): ...

    @abstractmethod
    def disconnect(self): ...

    @abstractmethod
    def send(self, data: bytes): ...

    @abstractmethod
    def is_connected(self) -> bool: ...
