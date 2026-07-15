import queue, threading, time
from .base import TransportBase
class SerialTransport(TransportBase):
    def __init__(self,port: str,baudrate=115200,write_chunk_size=20,write_interval_ms=5):
        super().__init__(); self.port=port; self.baudrate=baudrate; self._serial=None
        self.write_chunk_size=max(1,int(write_chunk_size)); self.write_interval=max(0,write_interval_ms)/1000
        self._stop=threading.Event(); self._writes=queue.Queue(); self._thread=None
    @staticmethod
    def list_ports():
        from serial.tools import list_ports
        return [(p.device,p.description) for p in list_ports.comports()]
    def connect(self):
        if self.is_connected(): return
        try:
            import serial
            self._serial=serial.Serial(self.port,self.baudrate,timeout=.05,write_timeout=2,
                bytesize=8,parity="N",stopbits=1,rtscts=False,dsrdtr=False)
            self._stop.clear(); self._thread=threading.Thread(target=self._run,daemon=True); self._thread.start()
            self.on_connected()
        except Exception as exc: self.on_error(f"串口连接失败：{exc}")
    def _run(self):
        try:
            while not self._stop.is_set():
                waiting=self._serial.in_waiting
                data=self._serial.read(waiting or 1)
                if data: self.on_received(data)
                try:
                    while True:self._write_paced(self._writes.get_nowait())
                except queue.Empty: pass
        except Exception as exc:
            if not self._stop.is_set(): self.on_error(f"串口通信中断：{exc}")
        finally:
            if not self._stop.is_set(): self.on_disconnected()
    def _write_paced(self,data):
        """HC-08 没有硬件流控，按 BLE 常见 20 字节粒度喂入可避免 UART 缓冲溢出。"""
        for pos in range(0,len(data),self.write_chunk_size):
            if self._stop.is_set():return
            self._serial.write(data[pos:pos+self.write_chunk_size])
            if self.write_interval:time.sleep(self.write_interval)
    def send(self,data):
        if not self.is_connected(): raise ConnectionError("串口未连接")
        self._writes.put(bytes(data))
    def disconnect(self):
        self._stop.set()
        if self._serial:
            try: self._serial.close()
            except Exception as exc: self.on_error(f"关闭串口失败：{exc}")
        if self._thread and self._thread is not threading.current_thread(): self._thread.join(2)
        self._serial=None; self.on_disconnected()
    def is_connected(self): return bool(self._serial and self._serial.is_open)
