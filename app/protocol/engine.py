import json, logging, queue, random, threading, time
from dataclasses import dataclass
from app import __version__
from app.constants import MessageType,FrameFlags
from .frame import Frame
from .parser import FrameParser
from .messages import json_payload,parse_json

@dataclass
class Pending:
    frame:Frame; sent_at:float; retries:int=0

class ProtocolEngine:
    """单线程协议引擎；累计 ACK 推进窗口，超时后只重发未确认帧。"""
    def __init__(self,transport,chunk_size=256,window_size=2,timeout=1.5,max_retries=10):
        self.transport=transport; self.chunk_size=chunk_size; self.window_size=window_size
        self.timeout=timeout; self.max_retries=max_retries; self.parser=FrameParser()
        self.inbox=queue.Queue(); self.handlers=[]; self.pending={}; self.running=False
        self.ready=False; self.last_rx=time.monotonic(); self._thread=None
        self.on_ready=lambda:None; self._hello_sent_at=0.0; self._hello_retries=0
        transport.on_received=self.inbox.put
    def add_handler(self,handler): self.handlers.append(handler)
    def start(self):
        if self.running:return
        self.running=True; self._thread=threading.Thread(target=self._run,daemon=True); self._thread.start()
        if self.transport.is_connected(): self.send_hello()
    def stop(self):
        self.running=False
        if self._thread and self._thread is not threading.current_thread(): self._thread.join(2)
    def send(self,frame,track=False):
        self.transport.send(frame.encode())
        if track:self.pending[(frame.transfer_id,frame.seq)]=Pending(frame,time.monotonic())
    def send_control(self,typ,value,transfer_id=0,seq=0,ack=0): self.send(Frame(typ,transfer_id,seq,ack,json_payload(value)))
    def send_hello(self):
        if not self.transport.is_connected(): return
        self.send_control(MessageType.HELLO,{"protocol":1,"app_version":__version__,"max_payload":self.chunk_size,"max_window":self.window_size,"capabilities":["resume","sha256","folder_zip"]})
        self._hello_sent_at=time.monotonic(); self._hello_retries+=1
    def _run(self):
        while self.running:
            try: data=self.inbox.get(timeout=.05)
            except queue.Empty: data=None
            if data:
                for frame in self.parser.feed(data): self._handle(frame)
            now=time.monotonic()
            # BLE 建链是异步的；连接完成后发送 HELLO，并按说明书每 3 秒重试。
            if not self.ready and self.transport.is_connected() and (not self._hello_sent_at or now-self._hello_sent_at>=3):
                if self._hello_retries<3:
                    try:self.send_hello()
                    except (ConnectionError,OSError) as exc:logging.warning("发送 HELLO 失败: %s",exc)
            for key,item in list(self.pending.items()):
                if now-item.sent_at>=self.timeout:
                    if item.retries>=self.max_retries:
                        del self.pending[key]; self._emit_error(item.frame,"重传次数已达上限"); continue
                    retrans=Frame(item.frame.type,item.frame.transfer_id,item.frame.seq,item.frame.ack,item.frame.payload,item.frame.flags|FrameFlags.RETRANSMIT)
                    self.transport.send(retrans.encode()); item.sent_at=now; item.retries+=1
    def _handle(self,frame):
        self.last_rx=time.monotonic()
        if frame.type==MessageType.HELLO:
            peer=parse_json(frame.payload); self.chunk_size=min(self.chunk_size,int(peer.get("max_payload",512))); self.window_size=min(self.window_size,int(peer.get("max_window",8)),32)
            self.send_control(MessageType.HELLO_ACK,{"chunk_size":self.chunk_size,"window_size":self.window_size}); self._mark_ready()
        elif frame.type==MessageType.HELLO_ACK:
            peer=parse_json(frame.payload); self.chunk_size=int(peer["chunk_size"]); self.window_size=int(peer["window_size"]); self._mark_ready()
        elif frame.type==MessageType.ACK:
            for key in list(self.pending):
                if key[0]==frame.transfer_id and key[1]<=frame.ack: del self.pending[key]
        for handler in list(self.handlers):
            try: handler(frame)
            except Exception: logging.exception("协议消息处理失败")
    def _mark_ready(self):
        if self.ready:return
        self.ready=True
        try:self.on_ready()
        except Exception:logging.exception("协议就绪回调失败")
    def _emit_error(self,frame,text):
        logging.error("任务 %s seq %s: %s",frame.transfer_id,frame.seq,text)
        for handler in list(self.handlers):
            callback=getattr(handler,"on_protocol_error",None)
            if callback: callback(frame.transfer_id,text)
