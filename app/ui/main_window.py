from pathlib import Path
from PySide6.QtCore import QObject,Signal,Qt,QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QGroupBox,QComboBox,QPushButton,QLabel,QLineEdit,QFileDialog,QProgressBar,QPlainTextEdit,QStackedWidget,QMessageBox)
from app.constants import DEFAULT_CHARACTERISTIC_UUID
from app import __version__
from app.settings import SettingsStore
from app.transports.serial_transport import SerialTransport
from app.transports.ble_transport import BleTransport
from app.protocol.engine import ProtocolEngine
from app.transfer.manager import TransferManager

class Bridge(QObject):
    status=Signal(str); progress=Signal(object); error=Signal(str); devices=Signal(list)

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle(f"HC-08 双电脑文件传输工具 {__version__}"); self.resize(780,650); self.setAcceptDrops(True)
        self.settings=SettingsStore(); self.transport=self.engine=self.manager=None; self.selected=None; self.bridge=Bridge(); self._completion_seen=set()
        self.bridge.status.connect(self._status); self.bridge.progress.connect(self._progress); self.bridge.error.connect(self._error); self.bridge.devices.connect(self._show_devices)
        self._build(); self._refresh_ports()
    def _build(self):
        root=QWidget(); layout=QVBoxLayout(root); self.setCentralWidget(root)
        head=QHBoxLayout(); head.addWidget(QLabel("<h2>HC-08 文件传输</h2>")); self.status=QLabel("未连接"); head.addStretch(); head.addWidget(self.status); layout.addLayout(head)
        box=QGroupBox("连接"); form=QFormLayout(box); self.mode=QComboBox(); self.mode.addItems(["串口模式","BLE 模式"]); self.mode.currentIndexChanged.connect(lambda i:self.stack.setCurrentIndex(i)); form.addRow("工作模式",self.mode)
        self.stack=QStackedWidget(); serial=QWidget(); row=QHBoxLayout(serial); self.port=QComboBox(); self.baud=QComboBox(); self.baud.addItems(["9600","19200","38400","57600","115200"]); self.baud.setCurrentText("115200"); refresh=QPushButton("刷新"); refresh.clicked.connect(self._refresh_ports); row.addWidget(self.port); row.addWidget(self.baud); row.addWidget(refresh); self.stack.addWidget(serial)
        ble=QWidget(); row=QHBoxLayout(ble); self.scan=QPushButton("扫描"); self.scan.clicked.connect(self._scan); self.devices=QComboBox(); self.uuid=QLineEdit(DEFAULT_CHARACTERISTIC_UUID); row.addWidget(self.scan); row.addWidget(self.devices,1); row.addWidget(self.uuid,1); self.stack.addWidget(ble); form.addRow(self.stack)
        self.performance=QComboBox(); self.performance.addItem("均衡（推荐）",("balanced",256,2,5)); self.performance.addItem("可靠（弱信号）",("reliable",128,1,8)); self.performance.addItem("高速（链路稳定）",("fast",512,2,4)); form.addRow("传输性能",self.performance)
        saved=self.settings.data.get("performance","balanced")
        for i in range(self.performance.count()):
            if self.performance.itemData(i)[0]==saved:self.performance.setCurrentIndex(i);break
        self.connect_btn=QPushButton("连接"); self.connect_btn.clicked.connect(self._toggle_connection); form.addRow(self.connect_btn); layout.addWidget(box)
        transfer=QGroupBox("发送文件或文件夹（也可拖入窗口）"); v=QVBoxLayout(transfer); choose=QHBoxLayout(); f=QPushButton("选择文件"); d=QPushButton("选择文件夹"); f.clicked.connect(self._choose_file); d.clicked.connect(self._choose_dir); choose.addWidget(f);choose.addWidget(d);choose.addStretch();v.addLayout(choose)
        self.file_label=QLabel("尚未选择"); self.bar=QProgressBar(); self.detail=QLabel("0 B / 0 B"); actions=QHBoxLayout(); self.send=QPushButton("开始发送"); self.cancel=QPushButton("取消"); self.send.clicked.connect(self._send); self.cancel.clicked.connect(lambda:self.manager and self.manager.cancel()); actions.addWidget(self.send);actions.addWidget(self.cancel);actions.addStretch(); v.addWidget(self.file_label);v.addWidget(self.bar);v.addWidget(self.detail);v.addLayout(actions);layout.addWidget(transfer)
        receive=QHBoxLayout(); self.receive=QLineEdit(self.settings.data["receive_dir"]); change=QPushButton("更改接收目录"); change.clicked.connect(self._receive_dir); open_folder=QPushButton("打开接收文件夹"); open_folder.clicked.connect(self._open_receive_dir); receive.addWidget(QLabel("接收目录"));receive.addWidget(self.receive,1);receive.addWidget(change);receive.addWidget(open_folder);layout.addLayout(receive)
        layout.addWidget(QLabel("提示：链路未加密，请勿传输敏感或机密文件。收到的文件不会自动执行。"))
        self.log=QPlainTextEdit(); self.log.setReadOnly(True);layout.addWidget(self.log,1)
    def _refresh_ports(self): self.port.clear(); self.port.addItems([p[0] for p in SerialTransport.list_ports()])
    def _scan(self):
        import threading; self.scan.setEnabled(False); self._status("正在扫描 BLE…")
        def work():
            try:self.bridge.devices.emit(BleTransport.scan())
            except Exception as exc:self.bridge.error.emit(f"BLE 扫描失败：{exc}")
        threading.Thread(target=work,daemon=True).start()
    def _show_devices(self,items):
        self.devices.clear()
        for name,address,rssi in items:self.devices.addItem(f"{name} | {address} | {rssi} dBm",address)
        self.scan.setEnabled(True); self._status(f"扫描完成：{len(items)} 个设备")
    def _toggle_connection(self):
        if self.transport and self.transport.is_connected(): self._disconnect(); return
        try:
            profile,chunk_size,window_size,ble_interval=self.performance.currentData()
            self.settings.data["performance"]=profile; self.settings.save()
            if self.mode.currentIndex()==0:
                if not self.port.currentText():raise ValueError("未找到可用串口")
                self.transport=SerialTransport(self.port.currentText(),int(self.baud.currentText()),write_chunk_size=20,write_interval_ms=ble_interval)
            else:
                address=self.devices.currentData()
                if not address:raise ValueError("请先扫描并选择 BLE 设备")
                self.transport=BleTransport(address,self.uuid.text(),interval_ms=ble_interval)
            self.transport.on_connected=self._link_connected
            self.transport.on_disconnected=lambda:self.bridge.status.emit("连接已断开")
            self.transport.on_error=self.bridge.error.emit
            self.transport.on_status=self.bridge.status.emit
            self.engine=ProtocolEngine(self.transport,chunk_size=chunk_size,window_size=window_size); self.engine.on_ready=lambda:self.bridge.status.emit(f"协议已就绪（{chunk_size} 字节 / 窗口 {window_size}）")
            self.manager=TransferManager(self.engine,self.receive.text()); self.manager.progress_callback=self.bridge.progress.emit; self.manager.message_callback=self.bridge.error.emit
            self.engine.start(); self.transport.connect(); self.connect_btn.setText("断开")
        except Exception as exc:self._error(str(exc))
    def _link_connected(self):
        self.bridge.status.emit("底层已连接，正在握手…")
        if self.engine:
            try:self.engine.send_hello()
            except (ConnectionError,OSError) as exc:self.bridge.error.emit(f"发送握手数据失败：{exc}")
    def _disconnect(self):
        if self.engine:self.engine.stop()
        if self.transport:self.transport.disconnect()
        self.connect_btn.setText("连接");self._status("未连接")
    def _choose_file(self):
        path,_=QFileDialog.getOpenFileName(self,"选择文件")
        if path:self._select(path)
    def _choose_dir(self):
        path=QFileDialog.getExistingDirectory(self,"选择文件夹")
        if path:self._select(path)
    def _select(self,path):self.selected=path;self.file_label.setText(path)
    def _receive_dir(self):
        path=QFileDialog.getExistingDirectory(self,"接收目录",self.receive.text())
        if path:self.receive.setText(path);self.settings.data["receive_dir"]=path;self.settings.save()
    def _open_receive_dir(self):
        path=Path(self.receive.text()).expanduser(); path.mkdir(parents=True,exist_ok=True)
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.resolve()))):self._error(f"无法打开接收文件夹：{path}")
    def _send(self):
        if not self.manager or not self.engine.ready:return self._error("连接尚未完成协议握手")
        if not self.selected:return self._error("请先选择文件或文件夹")
        self.manager.send_path(self.selected)
    def _progress(self,p):
        self.status.setText(p.state.value);self.bar.setValue(round(p.percent));self.detail.setText(f"{p.transferred} / {p.size} 字节  |  {p.speed/1024:.1f} KB/s  |  重试 {p.retries}"+(f"  |  {p.error}" if p.error else ""))
        key=(p.transfer_id,p.state.value)
        if p.state.value=="已完成" and key not in self._completion_seen:
            self._completion_seen.add(key)
            if p.direction=="接收":QMessageBox.information(self,"接收完成",f"文件已接收并通过 SHA-256 校验：\n{p.name}\n\n保存目录：{self.receive.text()}")
            else:QMessageBox.information(self,"发送完成",f"文件已发送完成，对端校验成功：\n{p.name}")
    def _status(self,text):self.status.setText(text);self.log.appendPlainText(text)
    def _error(self,text):self.log.appendPlainText("错误："+text); QMessageBox.warning(self,"HC-08",text)
    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls():event.acceptProposedAction()
    def dropEvent(self,event):
        urls=event.mimeData().urls()
        if urls:self._select(urls[0].toLocalFile())
    def closeEvent(self,event):self._disconnect();self.settings.save();event.accept()
