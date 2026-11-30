import logging
import queue
import re
import threading
import time

from .base import TransportBase


def _port_sort_key(item: tuple[str, str, str]) -> tuple[int, str]:
    match = re.search(r"(\d+)$", item[0].upper())
    return (int(match.group(1)) if match else 999999, item[0].upper())


def describe_serial_error(exc: Exception) -> str:
    name = type(exc).__name__
    if "Timeout" in name:
        return (
            "串口写入超时：数据无法发出。\n"
            "若启用了硬件流控 (RTS/CTS)，请确认线缆支持该信号，或改为「无流控」。"
        )
    return f"串口连接已中断（USB 转串口线可能被拔出或驱动异常）：{exc}"


class SerialTransport(TransportBase):
    """USB 转 RS-232 串口传输层：支持完整串口参数、硬件/软件流控与高速直写。"""

    def __init__(
        self,
        port: str,
        baudrate: int = 115200,
        bytesize: int = 8,
        parity: str = "N",
        stopbits: float = 1,
        flow_control: str = "none",
        write_chunk_size: int = 0,
        write_interval_ms: int = 0,
    ):
        super().__init__()
        self.port = port
        self.baudrate = int(baudrate)
        self.bytesize = int(bytesize)
        self.parity = parity
        self.stopbits = stopbits
        self.flow_control = flow_control
        self.write_chunk_size = max(0, int(write_chunk_size))
        self.write_interval = max(0, int(write_interval_ms)) / 1000.0

        self._serial = None
        self._stop = threading.Event()
        self._writes: queue.Queue[bytes] = queue.Queue()
        self._thread: threading.Thread | None = None

    @staticmethod
    def list_ports() -> list[tuple[str, str, str]]:
        from serial.tools import list_ports

        ports = [(p.device, p.description or p.device, p.hwid or "") for p in list_ports.comports()]
        ports.sort(key=_port_sort_key)
        return ports

    def connect(self):
        if self.is_connected():
            return
        try:
            import serial

            self._serial = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                bytesize=self.bytesize,
                parity=self.parity,
                stopbits=self.stopbits,
                timeout=0.01,
                write_timeout=5,
                rtscts=self.flow_control == "rtscts",
                xonxoff=self.flow_control == "xonxoff",
                dsrdtr=False,
            )
            try:
                self._serial.reset_input_buffer()
                self._serial.reset_output_buffer()
            except Exception:
                pass
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name=f"Serial-{self.port}", daemon=True)
            self._thread.start()
            self.on_connected()
        except Exception as exc:
            self._serial = None
            text = str(exc)
            if "PermissionError" in text or "拒绝访问" in text or "Access is denied" in text:
                text = f"{self.port} 被占用：请关闭其他正在使用该串口的程序（如串口助手）后重试。"
            self.on_error(f"打开串口 {self.port} 失败：{text}")

    def _run(self):
        lost_reason = ""
        try:
            while not self._stop.is_set():
                ser = self._serial
                if ser is None or not ser.is_open:
                    lost_reason = "串口已被系统关闭"
                    break

                waiting = ser.in_waiting
                if waiting > 0:
                    data = ser.read(waiting)
                    if data:
                        self.on_received(data)
                elif self._writes.empty():
                    # 无待发数据时短阻塞读，降低空转 CPU 占用并兼顾低延迟
                    data = ser.read(1)
                    if data:
                        extra = ser.in_waiting
                        if extra > 0:
                            data += ser.read(extra)
                        self.on_received(data)

                # 排空发送队列；每发完一帧检查一次接收缓冲，避免读写互相饿死
                while not self._stop.is_set():
                    try:
                        payload = self._writes.get_nowait()
                    except queue.Empty:
                        break
                    self._write_payload(ser, payload)
                    avail = ser.in_waiting
                    if avail > 0:
                        rx = ser.read(avail)
                        if rx:
                            self.on_received(rx)
        except Exception as exc:
            if not self._stop.is_set():
                lost_reason = describe_serial_error(exc)
                logging.exception("串口线程异常")
        finally:
            if not self._stop.is_set():
                # 意外中断：主动释放串口句柄，并通知上层回到未连接状态
                self._stop.set()
                ser = self._serial
                self._serial = None
                if ser is not None:
                    try:
                        ser.close()
                    except Exception:
                        pass
                self.on_link_lost(lost_reason or "串口连接已中断")

    def _write_payload(self, ser, data: bytes):
        if self.write_chunk_size <= 0:
            ser.write(data)
            return
        for pos in range(0, len(data), self.write_chunk_size):
            if self._stop.is_set():
                return
            ser.write(data[pos : pos + self.write_chunk_size])
            if self.write_interval > 0:
                time.sleep(self.write_interval)

    def send(self, data: bytes):
        if not self.is_connected():
            raise ConnectionError("串口未连接")
        self._writes.put(bytes(data))

    def disconnect(self):
        was_open = self.is_connected()
        if was_open and not self._stop.is_set():
            # 先把排队中的帧（如 DISCONNECT）写出去，再关闭，避免对端只能等心跳超时
            deadline = time.monotonic() + 1.0
            while not self._writes.empty() and time.monotonic() < deadline:
                time.sleep(0.01)
        self._stop.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(2)
        self._thread = None
        ser = self._serial
        self._serial = None
        if ser is not None:
            try:
                ser.close()
            except Exception as exc:
                logging.warning("关闭串口失败: %s", exc)
        while not self._writes.empty():
            try:
                self._writes.get_nowait()
            except queue.Empty:
                break
        if was_open:
            self.on_disconnected()

    def is_connected(self) -> bool:
        ser = self._serial
        return bool(ser is not None and ser.is_open)
