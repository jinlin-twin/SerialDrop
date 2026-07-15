from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
import time

class AppState(str, Enum):
    DISCONNECTED="未连接"; LINK_CONNECTED="底层已连接"; READY="协议已就绪"
    PREPARING="正在准备文件"; OFFERING="等待对方接受"; SENDING="正在发送"
    RECEIVING="正在接收"; VERIFYING="正在校验"; PAUSED_RECONNECT="等待重连"
    COMPLETED="已完成"; CANCELLED="已取消"; FAILED="失败"

@dataclass
class TransferProgress:
    transfer_id: int; name: str; size: int; direction: str
    state: AppState; transferred: int=0; retries: int=0; error: str=""
    started_at: float=field(default_factory=time.monotonic)
    @property
    def percent(self): return 100.0 if self.size == 0 else self.transferred*100/self.size
    @property
    def speed(self): return self.transferred/max(time.monotonic()-self.started_at, .001)
    @property
    def eta(self): return (self.size-self.transferred)/self.speed if self.speed else None

@dataclass(frozen=True)
class PreparedFile:
    path: Path; display_name: str; size: int; sha256: str; temporary: bool=False
