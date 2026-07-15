from abc import ABC, abstractmethod
from typing import Callable
class TransportBase(ABC):
    def __init__(self):
        self.on_received: Callable[[bytes],None]=lambda data: None
        self.on_connected: Callable[[],None]=lambda: None
        self.on_disconnected: Callable[[],None]=lambda: None
        self.on_error: Callable[[str],None]=lambda text: None
        self.on_status: Callable[[str],None]=lambda text: None
    @abstractmethod
    def connect(self): ...
    @abstractmethod
    def disconnect(self): ...
    @abstractmethod
    def send(self,data: bytes): ...
    @abstractmethod
    def is_connected(self)->bool: ...
