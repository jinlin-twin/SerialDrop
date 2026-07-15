from pathlib import Path
import hashlib,logging,math,os,random,threading,time
from app.constants import MessageType,FrameFlags
from app.models import AppState,TransferProgress
from app.protocol.frame import Frame
from app.protocol.messages import json_payload,parse_json
from .resume_store import ResumeInfo,ResumeStore
from .zip_worker import prepare

def safe_filename(name):
    # 协议只接受纯文件名；不允许发送方借助任一平台的路径语义指定目录。
    if not isinstance(name,str) or "/" in name or "\\" in name or ":" in name:
        raise ValueError("文件名不得包含路径")
    clean=name.strip().rstrip(". ")
    invalid='<>:"/\\|?*'; reserved={"CON","PRN","AUX","NUL",*[f"COM{i}" for i in range(1,10)],*[f"LPT{i}" for i in range(1,10)]}
    if not clean or any(c in clean for c in invalid) or clean.split('.')[0].upper() in reserved or len(clean.encode())>240: raise ValueError("文件名不安全或不符合 Windows 规则")
    return clean

def file_sha256(path):
    digest=hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda:stream.read(1024*1024),b""):digest.update(block)
    return digest.hexdigest()

class TransferManager:
    def __init__(self,engine,receive_dir,auto_accept=True):
        self.engine=engine; self.receive_dir=Path(receive_dir); self.auto_accept=auto_accept
        self.current=None; self.progress_callback=lambda p:None; self.message_callback=lambda s:None
        self._receiver=None; self._sender=None; engine.add_handler(self.handle_frame)
    def send_path(self,path):
        if self.current and self.current.state not in (AppState.COMPLETED,AppState.CANCELLED,AppState.FAILED): raise RuntimeError("已有活动任务")
        threading.Thread(target=self._prepare_and_offer,args=(Path(path),),daemon=True).start()
    def _prepare_and_offer(self,path):
        try:
            prepared=prepare(path); tid=random.randint(1,0xffffffff)
            self.current=TransferProgress(tid,prepared.display_name,prepared.size,"发送",AppState.OFFERING); self._notify()
            offer={"name":prepared.display_name,"size":prepared.size,"mtime":int(prepared.path.stat().st_mtime),"sha256":prepared.sha256,"chunk_size":self.engine.chunk_size}
            self._sender={"file":prepared,"offer":offer,"accepted":threading.Event(),"result":threading.Event(),"cancel":False}
            threading.Thread(target=self._offer_loop,args=(tid,),daemon=True).start()
        except Exception as exc:self._fail(f"准备文件失败：{exc}")
    def _offer_loop(self,transfer_id):
        """FILE_OFFER 属于可靠控制消息；未收到接受时需要幂等重发。"""
        for attempt in range(1,6):
            if not self._sender or self._sender["accepted"].is_set():return
            try:self.engine.send_control(MessageType.FILE_OFFER,self._sender["offer"],transfer_id)
            except (ConnectionError,OSError) as exc:
                self.message_callback(f"发送文件请求失败（第 {attempt} 次）：{exc}")
            if self._sender["accepted"].wait(2):return
        if self.current and self.current.transfer_id==transfer_id and self.current.state==AppState.OFFERING:self._fail("对端未确认文件接收请求，请检查连接后重试")
    def handle_frame(self,frame):
        if frame.type==MessageType.FILE_OFFER:self._accept_offer(frame)
        elif frame.type==MessageType.FILE_ACCEPT:self._start_sender(frame)
        elif frame.type==MessageType.DATA:self._receive_data(frame)
        elif frame.type==MessageType.ACK:self._sender_ack(frame)
        elif frame.type==MessageType.FINISH:self._finish_receive(frame)
        elif frame.type==MessageType.RESULT:self._finish_sender(frame)
        elif frame.type in (MessageType.CANCEL,MessageType.FILE_REJECT,MessageType.ERROR):self._fail(parse_json(frame.payload).get("reason","对端取消或拒绝"))
    def _accept_offer(self,frame):
        # 对端可能因 FILE_ACCEPT 丢失而重发同一请求。不得回 BUSY，直接重发当前断点。
        if self._receiver and self.current and self.current.transfer_id==frame.transfer_id and self.current.state in (AppState.RECEIVING,AppState.VERIFYING):
            info=self._receiver["info"]
            self.engine.send_control(MessageType.FILE_ACCEPT,{"resume_seq":info.next_seq,"chunk_size":self._receiver["offer"]["chunk_size"],"window_size":self.engine.window_size},frame.transfer_id)
            return
        if self.current and self.current.state not in (AppState.COMPLETED,AppState.CANCELLED,AppState.FAILED):
            self.engine.send_control(MessageType.BUSY,{"reason":"busy"},frame.transfer_id); return
        try:
            offer=parse_json(frame.payload); name=safe_filename(offer["name"]); self.receive_dir.mkdir(parents=True,exist_ok=True)
            target=self._unique_target(name); part=Path(str(target)+".part"); store=ResumeStore(part); info=store.load(offer)
            if info is None:
                # 参数或哈希不匹配时不可追加旧断点，否则会污染新文件。
                if part.exists(): part.write_bytes(b"")
                info=ResumeInfo(name,offer["size"],offer["sha256"],offer["chunk_size"]); store.save(info)
            stream=part.open("ab"); self._receiver={"offer":offer,"target":target,"part":part,"store":store,"info":info,"stream":stream,"buffer":{},"last_save":time.monotonic()}
            self.current=TransferProgress(frame.transfer_id,name,offer["size"],"接收",AppState.RECEIVING,info.received_bytes); self._notify()
            self.engine.send_control(MessageType.FILE_ACCEPT,{"resume_seq":info.next_seq,"chunk_size":offer["chunk_size"],"window_size":self.engine.window_size},frame.transfer_id)
        except Exception as exc:
            self.engine.send_control(MessageType.FILE_REJECT,{"reason":str(exc)},frame.transfer_id)
    def _unique_target(self,name):
        target=self.receive_dir/name
        if not target.exists(): return target
        for i in range(1,10000):
            candidate=target.with_name(f"{target.stem} ({i}){target.suffix}")
            if not candidate.exists(): return candidate
        raise OSError("无法生成不重复的文件名")
    def _start_sender(self,frame):
        if not self._sender or not self.current or frame.transfer_id!=self.current.transfer_id:return
        self._sender["accepted"].set()
        if self.current.state==AppState.SENDING:return
        reply=parse_json(frame.payload); threading.Thread(target=self._send_loop,args=(int(reply.get("resume_seq",0)),),daemon=True).start()
    def _send_loop(self,resume_seq):
        item=self._sender["file"]; self.current.state=AppState.SENDING; chunk=self.engine.chunk_size
        try:
            with item.path.open("rb") as stream:
                stream.seek(resume_seq*chunk); seq=resume_seq
                while data:=stream.read(chunk):
                    while len([k for k in self.engine.pending if k[0]==self.current.transfer_id])>=self.engine.window_size: time.sleep(.01)
                    self.engine.send(Frame(MessageType.DATA,self.current.transfer_id,seq,0,data,FrameFlags.ACK_REQUIRED),track=True)
                    seq+=1
                while any(k[0]==self.current.transfer_id for k in self.engine.pending): time.sleep(.02)
            self._finish_offer(item.sha256,self.current.transfer_id)
        except Exception as exc:self._fail(f"发送失败：{exc}")
    def _finish_offer(self,sha256,transfer_id):
        """重复发送 FINISH，直到收到 RESULT，避免最后一个控制帧丢失造成假卡住。"""
        for _ in range(8):
            if self._sender["result"].is_set():return
            self.engine.send_control(MessageType.FINISH,{"sha256":sha256},transfer_id)
            if self._sender["result"].wait(2):return
        if self.current and self.current.transfer_id==transfer_id:self._fail("对端未返回文件校验结果")
    def _sender_ack(self,frame):
        """发送进度必须以接收端累计确认数为准，不能以写入串口数冒充完成。"""
        if not self.current or self.current.direction!="发送" or frame.transfer_id!=self.current.transfer_id:return
        self.current.transferred=min((frame.ack+1)*self.engine.chunk_size,self.current.size); self._notify()
    def _receive_data(self,frame):
        r=self._receiver
        if not r:return
        info=r["info"]
        if frame.seq<info.next_seq: self.engine.send(Frame(MessageType.ACK,frame.transfer_id,ack=info.next_seq-1)); return
        r["buffer"][frame.seq]=frame.payload
        while info.next_seq in r["buffer"]:
            data=r["buffer"].pop(info.next_seq); r["stream"].write(data); info.next_seq+=1; info.received_bytes+=len(data)
        self.current.transferred=info.received_bytes; self._notify()
        # 尚未收到 seq=0 时不能用 ack=0 回应，否则发送端会误判首块已确认。
        # 窗口模式下后续帧可以先缓存，等缺失帧补齐后再发送累计 ACK。
        if info.next_seq>0:self.engine.send(Frame(MessageType.ACK,frame.transfer_id,ack=info.next_seq-1))
        if info.received_bytes%262144<self.engine.chunk_size or time.monotonic()-r["last_save"]>2: r["stream"].flush(); r["store"].save(info); r["last_save"]=time.monotonic()
    def _finish_receive(self,frame):
        r=self._receiver
        if not r:return
        if "result" in r:
            self._send_result_burst(r["result"],frame.transfer_id);return
        r["stream"].flush(); os.fsync(r["stream"].fileno()); r["stream"].close(); self.current.state=AppState.VERIFYING; self._notify()
        actual_size=r["part"].stat().st_size;digest=file_sha256(r["part"]);expected_hash=r["offer"]["sha256"];expected_size=r["offer"]["size"]
        success=digest==expected_hash and actual_size==expected_size
        if not success:logging.error("完整性校验失败 task=%s size=%s/%s sha256=%s/%s",frame.transfer_id,actual_size,expected_size,digest,expected_hash)
        if success: os.replace(r["part"],r["target"]); r["store"].clear(); self.current.state=AppState.COMPLETED
        else: self.current.state=AppState.FAILED; self.current.error="SHA-256 校验失败"; r["store"].save(r["info"])
        result={"success":success,"reason":"" if success else "sha256_mismatch","actual_size":actual_size,"expected_size":expected_size,"actual_sha256":digest};r["result"]=result
        self._notify(); self._send_result_burst(result,frame.transfer_id)
    def _send_result_burst(self,result,transfer_id):
        """RESULT 很小且具备幂等性，连续确认三次可抵抗无响应 BLE 写入偶发丢失。"""
        def send():
            for index in range(3):
                try:self.engine.send_control(MessageType.RESULT,result,transfer_id)
                except (ConnectionError,OSError):return
                if index<2:time.sleep(.15)
        threading.Thread(target=send,daemon=True).start()
    def _finish_sender(self,frame):
        if not self._sender or not self.current or frame.transfer_id!=self.current.transfer_id:return
        self._sender["result"].set()
        result=parse_json(frame.payload); self.current.state=AppState.COMPLETED if result.get("success") else AppState.FAILED; self.current.error=result.get("reason",""); self._notify()
        self._cleanup_sender_temp()
    def cancel(self):
        if not self.current:return
        self.engine.send_control(MessageType.CANCEL,{"reason":"用户取消"},self.current.transfer_id); self.current.state=AppState.CANCELLED; self._notify();self._cleanup_sender_temp()
    def _fail(self,text):
        if self.current:self.current.state=AppState.FAILED; self.current.error=text; self._notify()
        self._cleanup_sender_temp()
        self.message_callback(text)
    def _cleanup_sender_temp(self):
        if not self._sender:return
        item=self._sender.get("file")
        if item and item.temporary:
            try:item.path.unlink(missing_ok=True)
            except OSError:logging.warning("无法清理发送快照: %s",item.path)
    def _notify(self): self.progress_callback(self.current)
