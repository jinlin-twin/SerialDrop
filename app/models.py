from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
import time


class PairState(str, Enum):
    IDLE = "未打开串口"
    LISTENING = "串口待命监听"
    REQUESTING = "等待对方确认"
    INCOMING = "收到连接请求"
    PAIRED = "已配对连接"


class AppState(str, Enum):
    DISCONNECTED = "未连接"
    LINK_CONNECTED = "底层已连接"
    READY = "协议已就绪"
    PREPARING = "正在准备文件"
    OFFERING = "等待对方确认接收"
    WAITING_ACCEPT = "等待接收确认"
    SENDING = "正在发送"
    RECEIVING = "正在接收"
    VERIFYING = "正在校验"
    PAUSED_RECONNECT = "等待重连"
    COMPLETED = "已完成"
    CANCELLED = "已取消"
    FAILED = "失败"


@dataclass(frozen=True)
class IncomingPairRequest:
    session_id: int
    peer_name: str
    max_payload: int
    max_window: int


@dataclass(frozen=True)
class IncomingFileOffer:
    transfer_id: int
    name: str
    size: int
    sha256: str
    chunk_size: int
    sender_name: str
    is_dir_zip: bool = False


@dataclass
class TransferProgress:
    transfer_id: int
    name: str
    size: int
    direction: str
    state: AppState
    transferred: int = 0
    retries: int = 0
    error: str = ""
    saved_path: str = ""
    started_at: float = field(default_factory=time.monotonic)
    base_bytes: int = 0

    def restart_clock(self, base_bytes: int = 0):
        """数据真正开始流动时重置计时，避免把等待确认时间和续传前已有字节计入速度。"""
        self.started_at = time.monotonic()
        self.base_bytes = max(0, int(base_bytes))

    @property
    def percent(self) -> float:
        return 100.0 if self.size == 0 else min(100.0, self.transferred * 100.0 / self.size)

    @property
    def speed(self) -> float:
        done = max(0, self.transferred - self.base_bytes)
        return done / max(time.monotonic() - self.started_at, 0.001)

    @property
    def eta(self) -> float | None:
        spd = self.speed
        if spd <= 0:
            return None
        return max(0.0, (self.size - self.transferred) / spd)


@dataclass(frozen=True)
class TransferRecord:
    timestamp: str
    direction: str
    name: str
    size: int
    status: str
    saved_path: str = ""
    error: str = ""


@dataclass(frozen=True)
class PreparedFile:
    path: Path
    display_name: str
    size: int
    sha256: str
    temporary: bool = False
    is_dir_zip: bool = False


@dataclass
class BoardMessage:
    msg_id: int
    sender: str
    text: str
    timestamp: str
    is_local: bool
    delivered: bool = True
    failed: bool = False
