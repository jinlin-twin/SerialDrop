from datetime import datetime
from pathlib import Path
import logging
import subprocess
import sys

from PyQt6.QtCore import QObject, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices, QKeySequence, QPixmap, QShortcut
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app import APP_NAME, __version__
from app.models import AppState, IncomingFileOffer, IncomingPairRequest, PairState, TransferProgress, TransferRecord
from app.protocol.engine import ProtocolEngine
from app.settings import SettingsStore
from app.transfer.manager import FINAL_STATES, TransferManager
from app.transports.serial_transport import SerialTransport
from app.ui.dialogs import IncomingFileDialog, PairRequestDialog, format_size
from app.ui.styles import apply_light_theme, app_icon, asset_path


def format_speed(bps: float) -> str:
    if bps < 1024:
        return f"{bps:.0f} B/s"
    if bps < 1024 * 1024:
        return f"{bps / 1024:.1f} KB/s"
    return f"{bps / (1024 * 1024):.2f} MB/s"


def format_eta(seconds: float | None) -> str:
    if seconds is None:
        return ""
    sec = max(0, int(round(seconds)))
    if sec < 60:
        return f"{sec}s"
    minutes, rem = divmod(sec, 60)
    if minutes < 60:
        return f"{minutes}m {rem:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m"


class Bridge(QObject):
    status = pyqtSignal(str)
    error = pyqtSignal(str)
    link_lost = pyqtSignal(str)
    progress = pyqtSignal(object)
    pair_state = pyqtSignal(object, dict)
    pair_request = pyqtSignal(object)
    pair_cancelled = pyqtSignal(str)
    paired = pyqtSignal(str, int, int)
    unpaired = pyqtSignal(str)
    file_offer = pyqtSignal(object)
    offer_cancelled = pyqtSignal(int, str)
    record = pyqtSignal(object)


class DropZoneFrame(QFrame):
    pathsDropped = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setProperty("dragOver", False)
        self.setAcceptDrops(True)
        self._active = False

    def set_drop_enabled(self, enabled: bool):
        self._active = enabled
        self.setEnabled(enabled)
        if not enabled:
            self._set_drag_over(False)

    def _set_drag_over(self, over: bool):
        if self.property("dragOver") != over:
            self.setProperty("dragOver", over)
            self.style().unpolish(self)
            self.style().polish(self)

    def dragEnterEvent(self, event):
        if self._active and event.mimeData().hasUrls():
            self._set_drag_over(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._set_drag_over(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._set_drag_over(False)
        if not self._active:
            event.ignore()
            return
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile() and u.toLocalFile()]
        if paths:
            self.pathsDropped.emit(paths)
            event.acceptProposedAction()


class MainWindow(QMainWindow):
    PERFORMANCE_PROFILES = [
        ("标准 1 KB / 窗口 8（推荐）", "rs232_standard", 1024, 8, 0, 0),
        ("高速 2 KB / 窗口 12", "rs232_fast", 2048, 12, 0, 0),
        ("稳健 512 B / 窗口 4", "rs232_safe", 512, 4, 0, 0),
        ("保守 256 B / 窗口 2（老旧线）", "rs232_legacy", 256, 2, 64, 2),
    ]

    def __init__(self):
        super().__init__()
        app = QApplication.instance()
        if isinstance(app, QApplication) and not app.property("serialdrop_theme_applied"):
            apply_light_theme(app)

        self.setWindowTitle(f"{APP_NAME} v{__version__}")
        self.setWindowIcon(app_icon())
        self.resize(940, 775)
        self.setMinimumSize(840, 600)

        self.settings = SettingsStore()
        self.transport: SerialTransport | None = None
        self.engine: ProtocolEngine | None = None
        self.manager: TransferManager | None = None

        self.pending_paths: list[Path] = []
        self._completion_seen: set[tuple[int, str]] = set()
        self._active_pair_dialog: PairRequestDialog | None = None
        self._active_offer_dialog: IncomingFileDialog | None = None

        self.bridge = Bridge()
        self._connect_bridge()
        self._build_ui()
        self._apply_combo_palettes()
        self._load_settings()
        self._refresh_ports()
        self._update_ui_state(PairState.IDLE)

    def _connect_bridge(self):
        self.bridge.status.connect(self._append_log)
        self.bridge.error.connect(self._on_error)
        self.bridge.link_lost.connect(self._on_link_lost)
        self.bridge.progress.connect(self._on_progress)
        self.bridge.pair_state.connect(self._on_pair_state)
        self.bridge.pair_request.connect(self._on_pair_request)
        self.bridge.pair_cancelled.connect(self._on_pair_cancelled)
        self.bridge.paired.connect(self._on_paired)
        self.bridge.unpaired.connect(self._on_unpaired)
        self.bridge.file_offer.connect(self._on_file_offer)
        self.bridge.offer_cancelled.connect(self._on_offer_cancelled)
        self.bridge.record.connect(self._on_record)

    def _build_ui(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        root = QWidget()
        root.setObjectName("ScrollContent")
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(18, 12, 18, 12)
        main_layout.setSpacing(10)
        scroll.setWidget(root)
        self.setCentralWidget(scroll)

        # 1. 顶部品牌栏
        header = QHBoxLayout()
        header.setSpacing(12)

        logo_lbl = QLabel()
        icon_file = asset_path("app_icon.png")
        if icon_file.exists():
            pix = QPixmap(str(icon_file)).scaled(
                38, 38, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            logo_lbl.setPixmap(pix)
            header.addWidget(logo_lbl)

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title_lbl = QLabel(f"{APP_NAME}  v{__version__}")
        title_lbl.setObjectName("TitleLabel")
        sub_lbl = QLabel("双机 USB 转 RS-232 直连互传 · 请使用交叉串口线 (TX-RX 交叉，GND 共地)")
        sub_lbl.setObjectName("SubTitleLabel")
        title_box.addWidget(title_lbl)
        title_box.addWidget(sub_lbl)
        header.addLayout(title_box)
        header.addStretch()

        name_lbl = QLabel("本机名称：")
        name_lbl.setStyleSheet("color: #475569; font-weight: 600;")
        header.addWidget(name_lbl)
        self.device_name_edit = QLineEdit()
        self.device_name_edit.setFixedWidth(155)
        self.device_name_edit.setPlaceholderText("输入本机显示名称")
        self.device_name_edit.editingFinished.connect(self._save_device_name)
        header.addWidget(self.device_name_edit)

        self.status_badge = QLabel("● 未打开串口")
        self.status_badge.setObjectName("StatusBadgeIdle")
        header.addWidget(self.status_badge)
        main_layout.addLayout(header)

        # 2. 三步向导状态条
        steps_row = QHBoxLayout()
        steps_row.setSpacing(8)
        self.step1_pill = QLabel("① 打开串口待命")
        self.step2_pill = QLabel("② 发起或同意配对")
        self.step3_pill = QLabel("③ 选择文件互传")
        for pill in (self.step1_pill, self.step2_pill, self.step3_pill):
            pill.setObjectName("StepPill")
        arr1 = QLabel("›")
        arr1.setObjectName("StepArrow")
        arr2 = QLabel("›")
        arr2.setObjectName("StepArrow")
        steps_row.addWidget(self.step1_pill)
        steps_row.addWidget(arr1)
        steps_row.addWidget(self.step2_pill)
        steps_row.addWidget(arr2)
        steps_row.addWidget(self.step3_pill)
        steps_row.addStretch()
        main_layout.addLayout(steps_row)

        # 3. 卡片 1：串口与配对连接
        conn_card = QFrame()
        conn_card.setObjectName("Card")
        conn_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        conn_layout = QVBoxLayout(conn_card)
        conn_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        conn_layout.setContentsMargins(15, 10, 15, 10)
        conn_layout.setSpacing(7)

        c1_head = QHBoxLayout()
        c1_title = QLabel("串口配置与配对")
        c1_title.setObjectName("CardTitle")
        c1_sub = QLabel("两台电脑请选择相同的波特率与串口参数")
        c1_sub.setObjectName("CardSub")
        c1_head.addWidget(c1_title)
        c1_head.addSpacing(8)
        c1_head.addWidget(c1_sub)
        c1_head.addStretch()
        self.adv_toggle_btn = QPushButton("高级串口参数 ▸")
        self.adv_toggle_btn.setObjectName("LinkButton")
        self.adv_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.adv_toggle_btn.clicked.connect(self._toggle_advanced)
        c1_head.addWidget(self.adv_toggle_btn)
        conn_layout.addLayout(c1_head)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)

        grid.addWidget(QLabel("串口号："), 0, 0)
        port_row = QHBoxLayout()
        port_row.setSpacing(6)
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(145)
        self.port_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.clicked.connect(self._refresh_ports)
        port_row.addWidget(self.port_combo, 1)
        port_row.addWidget(self.refresh_btn)
        grid.addLayout(port_row, 0, 1)

        grid.addWidget(QLabel("波特率："), 0, 2)
        self.baud_combo = QComboBox()
        self.baud_combo.addItems(
            ["9600", "19200", "38400", "57600", "115200", "230400", "460800", "921600", "1000000", "1500000"]
        )
        self.baud_combo.setMinimumWidth(105)
        grid.addWidget(self.baud_combo, 0, 3)

        grid.addWidget(QLabel("传输档位："), 0, 4)
        self.perf_combo = QComboBox()
        self.perf_combo.setMinimumWidth(185)
        self.perf_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        for label, key, *_ in self.PERFORMANCE_PROFILES:
            self.perf_combo.addItem(label, key)
        grid.addWidget(self.perf_combo, 0, 5)
        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(5, 2)
        conn_layout.addLayout(grid)

        self.adv_widget = QWidget()
        adv_row = QHBoxLayout(self.adv_widget)
        adv_row.setContentsMargins(0, 2, 0, 2)
        adv_row.setSpacing(10)

        self.bytesize_combo = QComboBox()
        for b in (8, 7, 6, 5):
            self.bytesize_combo.addItem(f"{b} 位", b)
        self.parity_combo = QComboBox()
        self.parity_combo.addItem("无校验 (N)", "N")
        self.parity_combo.addItem("奇校验 (O)", "O")
        self.parity_combo.addItem("偶校验 (E)", "E")
        self.stopbits_combo = QComboBox()
        self.stopbits_combo.addItem("1 位", 1)
        self.stopbits_combo.addItem("1.5 位", 1.5)
        self.stopbits_combo.addItem("2 位", 2)
        self.flow_combo = QComboBox()
        self.flow_combo.addItem("无流控", "none")
        self.flow_combo.addItem("硬件流控 (RTS/CTS)", "rtscts")
        self.flow_combo.addItem("软件流控 (XON/XOFF)", "xonxoff")

        adv_row.addWidget(QLabel("数据位："))
        adv_row.addWidget(self.bytesize_combo)
        adv_row.addWidget(QLabel("校验位："))
        adv_row.addWidget(self.parity_combo)
        adv_row.addWidget(QLabel("停止位："))
        adv_row.addWidget(self.stopbits_combo)
        adv_row.addWidget(QLabel("流控："))
        adv_row.addWidget(self.flow_combo, 1)
        self.adv_widget.setVisible(False)
        conn_layout.addWidget(self.adv_widget)

        action_row = QHBoxLayout()
        action_row.setSpacing(10)
        self.open_port_btn = QPushButton("打开串口（开启监听）")
        self.open_port_btn.setObjectName("PrimaryButton")
        self.open_port_btn.clicked.connect(self._toggle_port)

        self.pair_btn = QPushButton("发起连接请求")
        self.pair_btn.setObjectName("SuccessButton")
        self.pair_btn.clicked.connect(self._on_pair_btn)

        self.conn_hint_lbl = QLabel("先在两台电脑分别打开串口，随后任一方点击「发起连接请求」即可")
        self.conn_hint_lbl.setObjectName("CardSub")

        action_row.addWidget(self.open_port_btn)
        action_row.addWidget(self.pair_btn)
        action_row.addSpacing(4)
        action_row.addWidget(self.conn_hint_lbl, 1)
        conn_layout.addLayout(action_row)

        self.pair_banner = QFrame()
        self.pair_banner.setObjectName("PairBanner")
        banner_layout = QHBoxLayout(self.pair_banner)
        banner_layout.setContentsMargins(12, 7, 12, 7)
        self.pair_banner_lbl = QLabel("")
        self.pair_banner_lbl.setStyleSheet("color: #15803D; font-weight: 600;")
        banner_layout.addWidget(self.pair_banner_lbl)
        self.pair_banner.setVisible(False)
        conn_layout.addWidget(self.pair_banner)

        main_layout.addWidget(conn_card)

        # 4. 卡片 2：文件互传工作台
        xfer_card = QFrame()
        xfer_card.setObjectName("Card")
        xfer_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        xfer_layout = QVBoxLayout(xfer_card)
        xfer_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        xfer_layout.setContentsMargins(15, 10, 15, 10)
        xfer_layout.setSpacing(8)

        c2_head = QHBoxLayout()
        c2_title = QLabel("文件收发工作台")
        c2_title.setObjectName("CardTitle")
        self.queue_summary_lbl = QLabel("待发送列表为空")
        self.queue_summary_lbl.setObjectName("CardSub")
        c2_head.addWidget(c2_title)
        c2_head.addStretch()
        c2_head.addWidget(self.queue_summary_lbl)
        xfer_layout.addLayout(c2_head)

        self.drop_zone = DropZoneFrame()
        self.drop_zone.pathsDropped.connect(self._add_paths)
        dz_layout = QVBoxLayout(self.drop_zone)
        dz_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        dz_layout.setContentsMargins(12, 8, 12, 8)
        dz_layout.setSpacing(6)

        self.drop_hint_lbl = QLabel("将文件或文件夹拖放到此处，或通过下方按钮添加（支持批量连传）")
        self.drop_hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop_hint_lbl.setStyleSheet("color: #475569; font-weight: 600;")
        dz_layout.addWidget(self.drop_hint_lbl)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.choose_files_btn = QPushButton("添加文件…")
        self.choose_dir_btn = QPushButton("添加文件夹…")
        self.remove_selected_btn = QPushButton("移除选中")
        self.clear_list_btn = QPushButton("清空列表")
        self.send_btn = QPushButton("开始发送")
        self.send_btn.setObjectName("PrimaryButton")
        self.send_btn.setMinimumWidth(110)

        self.choose_files_btn.clicked.connect(self._choose_files)
        self.choose_dir_btn.clicked.connect(self._choose_dir)
        self.remove_selected_btn.clicked.connect(self._remove_selected_queue_items)
        self.clear_list_btn.clicked.connect(self._clear_queue)
        self.send_btn.clicked.connect(self._start_send)

        btn_row.addWidget(self.choose_files_btn)
        btn_row.addWidget(self.choose_dir_btn)
        btn_row.addWidget(self.remove_selected_btn)
        btn_row.addWidget(self.clear_list_btn)
        btn_row.addStretch()
        btn_row.addWidget(self.send_btn)
        dz_layout.addLayout(btn_row)

        self.queue_list = QListWidget()
        self.queue_list.setMinimumHeight(54)
        self.queue_list.setMaximumHeight(64)
        self.queue_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.queue_list.itemSelectionChanged.connect(self._update_queue_buttons)
        QShortcut(QKeySequence(Qt.Key.Key_Delete), self.queue_list, activated=self._remove_selected_queue_items)
        dz_layout.addWidget(self.queue_list)

        xfer_layout.addWidget(self.drop_zone)

        # 实时传输状态面板
        prog_panel = QFrame()
        prog_panel.setObjectName("SubtlePanel")
        prog_layout = QVBoxLayout(prog_panel)
        prog_layout.setContentsMargins(12, 8, 12, 8)
        prog_layout.setSpacing(5)

        prog_top = QHBoxLayout()
        prog_top.setSpacing(8)
        self.transfer_title_lbl = QLabel("当前无进行中的传输任务")
        self.transfer_title_lbl.setStyleSheet("font-weight: 600; color: #334155;")
        self.percent_lbl = QLabel("0%")
        self.percent_lbl.setObjectName("PercentLabel")
        self.cancel_btn = QPushButton("取消传输")
        self.cancel_btn.setObjectName("DangerButton")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_transfer)

        prog_top.addWidget(self.transfer_title_lbl, 1)
        prog_top.addWidget(self.percent_lbl)
        prog_top.addSpacing(4)
        prog_top.addWidget(self.cancel_btn)
        prog_layout.addLayout(prog_top)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setProperty("stateKind", "active")
        prog_layout.addWidget(self.progress_bar)

        self.progress_detail_lbl = QLabel("支持断点续传、文件夹自动打包还原及 SHA-256 完整性校验")
        self.progress_detail_lbl.setStyleSheet("color: #64748B; font-size: 12px;")
        prog_layout.addWidget(self.progress_detail_lbl)

        xfer_layout.addWidget(prog_panel)
        main_layout.addWidget(xfer_card)

        # 5. 卡片 3：接收保存设置与历史记录
        bottom_card = QFrame()
        bottom_card.setObjectName("Card")
        bottom_layout = QVBoxLayout(bottom_card)
        bottom_layout.setContentsMargins(15, 10, 15, 10)
        bottom_layout.setSpacing(8)

        recv_row = QHBoxLayout()
        recv_row.setSpacing(8)
        recv_lbl = QLabel("默认保存目录：")
        recv_lbl.setStyleSheet("font-weight: 600;")
        recv_row.addWidget(recv_lbl)
        self.receive_edit = QLineEdit()
        self.receive_edit.setReadOnly(True)
        change_dir_btn = QPushButton("更改目录…")
        change_dir_btn.clicked.connect(self._choose_receive_dir)
        open_dir_btn = QPushButton("打开目录")
        open_dir_btn.clicked.connect(self._open_receive_dir)
        self.auto_accept_chk = QCheckBox("总是自动接收（不弹确认框）")
        self.auto_accept_chk.toggled.connect(self._on_auto_accept_toggled)

        recv_row.addWidget(self.receive_edit, 1)
        recv_row.addWidget(change_dir_btn)
        recv_row.addWidget(open_dir_btn)
        recv_row.addWidget(self.auto_accept_chk)
        bottom_layout.addLayout(recv_row)

        tabs_bar_row = QHBoxLayout()
        self.tabs = QTabWidget()

        rec_page = QWidget()
        rec_layout = QVBoxLayout(rec_page)
        rec_layout.setContentsMargins(6, 6, 6, 6)
        rec_layout.setSpacing(6)

        self.record_table = QTableWidget(0, 6)
        self.record_table.setMinimumHeight(115)
        self.record_table.setHorizontalHeaderLabels(["时间", "方向", "名称", "大小", "状态", "保存位置 / 说明"])
        self.record_table.verticalHeader().setVisible(False)
        self.record_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.record_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.record_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.record_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.record_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.record_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.record_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.record_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.record_table.setAlternatingRowColors(True)
        self.record_table.cellDoubleClicked.connect(self._on_record_double_click)
        rec_layout.addWidget(self.record_table, 1)

        rec_foot = QHBoxLayout()
        rec_hint = QLabel("双击任意记录可在资源管理器中定位已保存的文件或文件夹")
        rec_hint.setObjectName("CardSub")
        self.clear_records_btn = QPushButton("清空记录")
        self.clear_records_btn.setObjectName("LinkButton")
        self.clear_records_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_records_btn.clicked.connect(lambda: self.record_table.setRowCount(0))
        rec_foot.addWidget(rec_hint)
        rec_foot.addStretch()
        rec_foot.addWidget(self.clear_records_btn)
        rec_layout.addLayout(rec_foot)

        self.log_edit = QPlainTextEdit()
        self.log_edit.setMinimumHeight(115)
        self.log_edit.setReadOnly(True)

        self.tabs.addTab(rec_page, "传输记录")
        self.tabs.addTab(self.log_edit, "通信日志")
        tabs_bar_row.addWidget(self.tabs)
        bottom_layout.addLayout(tabs_bar_row, 1)

        main_layout.addWidget(bottom_card, 1)
        self._update_queue_buttons()

    def _apply_combo_palettes(self):
        pal = QApplication.palette()
        for combo in self.findChildren(QComboBox):
            combo.view().setPalette(pal)

    def _load_settings(self):
        d = self.settings.data
        self.device_name_edit.setText(str(d.get("device_name", "Windows-PC")))
        baud_str = str(d.get("baudrate", 115200))
        if self.baud_combo.findText(baud_str) < 0:
            self.baud_combo.addItem(baud_str)
        self.baud_combo.setCurrentText(baud_str)
        self.receive_edit.setText(str(d.get("receive_dir")))
        self.auto_accept_chk.setChecked(bool(d.get("auto_accept", False)))

        self._select_combo_by_data(self.perf_combo, d.get("performance", "rs232_standard"))
        self._select_combo_by_data(self.bytesize_combo, int(d.get("bytesize", 8)))
        self._select_combo_by_data(self.parity_combo, d.get("parity", "N"))
        self._select_combo_by_data(self.stopbits_combo, d.get("stopbits", 1))
        self._select_combo_by_data(self.flow_combo, d.get("flow_control", "none"))

    @staticmethod
    def _select_combo_by_data(combo: QComboBox, target):
        for i in range(combo.count()):
            if combo.itemData(i) == target:
                combo.setCurrentIndex(i)
                return

    def _save_device_name(self):
        name = self.device_name_edit.text().strip() or "Windows-PC"
        self.device_name_edit.setText(name)
        self.settings.data["device_name"] = name
        self.settings.save()
        if self.engine:
            self.engine.device_name = name

    def _toggle_advanced(self):
        vis = not self.adv_widget.isVisible()
        self.adv_widget.setVisible(vis)
        self.adv_toggle_btn.setText("高级串口参数 ▾" if vis else "高级串口参数 ▸")

    def _refresh_ports(self):
        saved_port = self.port_combo.currentData() or self.settings.data.get("port", "")
        self.port_combo.clear()
        ports = SerialTransport.list_ports()
        for dev, desc, _ in ports:
            label = desc if dev in desc else f"{dev} - {desc}"
            self.port_combo.addItem(label, dev)
        if saved_port:
            self._select_combo_by_data(self.port_combo, saved_port)
        if ports:
            self._append_log(f"检测到 {len(ports)} 个串口设备")
        else:
            self._append_log("未检测到可用串口，请插入 USB 转 RS-232 转换线后点击刷新")

    def _get_selected_profile(self):
        key = self.perf_combo.currentData()
        for _, p_key, chunk, window, w_chunk, w_ms in self.PERFORMANCE_PROFILES:
            if p_key == key:
                return p_key, chunk, window, w_chunk, w_ms
        return "rs232_standard", 1024, 8, 0, 0

    def _toggle_port(self):
        if self.transport and self.transport.is_connected():
            self._close_port()
            return
        self._open_port()

    def _open_port(self):
        port = self.port_combo.currentData()
        if not port:
            QMessageBox.warning(self, APP_NAME, "未选择可用串口，请先连接 USB 转 RS-232 线并点击刷新。")
            return
        try:
            baudrate = int(self.baud_combo.currentText().strip())
            if baudrate <= 0:
                raise ValueError
        except ValueError:
            QMessageBox.warning(self, APP_NAME, "请选择有效的波特率（如 115200）。")
            return

        self._save_device_name()
        p_key, chunk_size, window_size, write_chunk, write_ms = self._get_selected_profile()
        bytesize = int(self.bytesize_combo.currentData())
        parity = str(self.parity_combo.currentData())
        stopbits = self.stopbits_combo.currentData()
        flow_control = str(self.flow_combo.currentData())
        device_name = self.device_name_edit.text().strip()
        bits_per_char = 1.0 + bytesize + float(stopbits) + (0.0 if parity == "N" else 1.0)

        self.settings.data.update(
            {
                "port": port,
                "baudrate": baudrate,
                "bytesize": bytesize,
                "parity": parity,
                "stopbits": stopbits,
                "flow_control": flow_control,
                "performance": p_key,
            }
        )
        self.settings.save()

        self.transport = SerialTransport(
            port=port,
            baudrate=baudrate,
            bytesize=bytesize,
            parity=parity,
            stopbits=stopbits,
            flow_control=flow_control,
            write_chunk_size=write_chunk,
            write_interval_ms=write_ms,
        )
        self.transport.on_connected = lambda: self.bridge.status.emit(
            f"串口 {port} 已打开（{baudrate} bps，{bytesize}{parity}{stopbits}），进入待命监听"
        )
        self.transport.on_disconnected = lambda: self.bridge.status.emit(f"串口 {port} 已关闭")
        self.transport.on_error = self.bridge.error.emit
        self.transport.on_link_lost = self.bridge.link_lost.emit

        self.engine = ProtocolEngine(
            self.transport,
            device_name=device_name,
            chunk_size=chunk_size,
            window_size=window_size,
            baudrate=baudrate,
            bits_per_char=bits_per_char,
        )
        self.engine.on_pair_state_changed = lambda st, info: self.bridge.pair_state.emit(st, info)
        self.engine.on_pair_request = lambda req: self.bridge.pair_request.emit(req)
        self.engine.on_pair_cancelled = lambda reason: self.bridge.pair_cancelled.emit(reason)
        self.engine.on_paired = lambda name, c, w: self.bridge.paired.emit(name, c, w)
        self.engine.on_unpaired = lambda reason: self.bridge.unpaired.emit(reason)

        self.manager = TransferManager(
            self.engine,
            receive_dir=self.receive_edit.text(),
            device_name=device_name,
            auto_accept=self.auto_accept_chk.isChecked(),
        )
        self.manager.progress_callback = self.bridge.progress.emit
        self.manager.message_callback = self.bridge.status.emit
        self.manager.on_file_offer = self.bridge.file_offer.emit
        self.manager.on_offer_cancelled = self.bridge.offer_cancelled.emit
        self.manager.on_record = self.bridge.record.emit

        self.engine.start()
        self.transport.connect()
        if not self.transport.is_connected():
            self._close_port()

    def _close_port(self):
        if self._active_pair_dialog:
            self._active_pair_dialog.reject()
            self._active_pair_dialog = None
        if self._active_offer_dialog:
            self._active_offer_dialog.reject()
            self._active_offer_dialog = None
        if self.manager:
            self.manager.handle_unpaired("串口已关闭")
        if self.engine:
            self.engine.stop()
        if self.transport:
            self.transport.disconnect()
        self.manager = None
        self.engine = None
        self.transport = None
        self.cancel_btn.setEnabled(False)
        self._update_ui_state(PairState.IDLE)

    def _on_link_lost(self, reason: str):
        self._append_log(f"串口异常断开：{reason}")
        self._close_port()
        self._refresh_ports()
        QMessageBox.warning(self, APP_NAME, reason)

    def _on_pair_btn(self):
        if not self.engine or not self.transport or not self.transport.is_connected():
            return
        st = self.engine.pair_state
        if st == PairState.LISTENING:
            try:
                self.engine.request_pair()
                self._append_log("已发起连接请求，等待对方点击同意…")
            except Exception as exc:
                self._on_error(str(exc))
        elif st == PairState.REQUESTING:
            self.engine.cancel_pair_request()
            self._append_log("已取消连接请求")
        elif st == PairState.PAIRED:
            if self.manager and self.manager.is_busy():
                ans = QMessageBox.question(
                    self,
                    "确认断开",
                    "当前有文件正在传输，断开配对将中断传输并保留接收断点，是否继续？",
                )
                if ans != QMessageBox.StandardButton.Yes:
                    return
            self.engine.unpair("用户主动断开配对")

    def _on_pair_state(self, state: PairState, info: dict):
        self._update_ui_state(state, info)

    def _on_pair_request(self, req: IncomingPairRequest):
        self._append_log(f"收到来自「{req.peer_name}」的连接请求")
        if self._active_pair_dialog:
            self._active_pair_dialog.reject()
        self.activateWindow()
        self.raise_()
        dlg = PairRequestDialog(req, timeout_sec=30, parent=self)
        self._active_pair_dialog = dlg
        accepted = dlg.exec() == PairRequestDialog.DialogCode.Accepted
        self._active_pair_dialog = None
        if self.engine and self.engine.pair_state == PairState.INCOMING and self.engine.session_id == req.session_id:
            if accepted:
                self.engine.accept_pair(req.session_id)
            else:
                self.engine.reject_pair(req.session_id, "对方拒绝了连接请求")
                self._append_log(f"已拒绝来自「{req.peer_name}」的连接请求")

    def _on_pair_cancelled(self, reason: str):
        if self._active_pair_dialog:
            self._active_pair_dialog.reject()
            self._active_pair_dialog = None
        self._append_log(f"配对未建立：{reason}")
        QMessageBox.information(self, "连接提示", reason)

    def _on_paired(self, peer_name: str, chunk: int, window: int):
        self._append_log(f"配对成功！已连接「{peer_name}」（分片 {chunk} B / 窗口 {window}）")

    def _on_unpaired(self, reason: str):
        if self._active_offer_dialog:
            self._active_offer_dialog.reject()
            self._active_offer_dialog = None
        self.cancel_btn.setEnabled(False)
        self._append_log(f"配对已断开：{reason}")

    def _on_file_offer(self, offer: IncomingFileOffer):
        self._append_log(f"收到「{offer.sender_name}」发送请求：{offer.name}（{format_size(offer.size)}）")
        if self._active_offer_dialog:
            self._active_offer_dialog.reject()
        self.activateWindow()
        self.raise_()
        dlg = IncomingFileDialog(offer, self.receive_edit.text(), timeout_sec=60, parent=self)
        self._active_offer_dialog = dlg
        accepted = dlg.exec() == IncomingFileDialog.DialogCode.Accepted
        self._active_offer_dialog = None

        if not self.manager:
            return
        if accepted:
            save_dir = dlg.selected_dir
            if dlg.save_as_default:
                self.receive_edit.setText(save_dir)
                self.settings.data["receive_dir"] = save_dir
                self.settings.save()
                self.manager.set_receive_dir(save_dir)
            if dlg.accept_all_in_session:
                self.manager.set_session_auto_accept(save_dir)
                self._append_log(f"已开启本次连接自动接收至：{save_dir}")
            self.manager.accept_incoming_offer(offer.transfer_id, save_dir)
            self._append_log(f"已同意接收 {offer.name}，保存至：{save_dir}")
        else:
            self.manager.reject_incoming_offer(offer.transfer_id, "对方拒绝接收文件")
            self._append_log(f"已拒绝接收 {offer.name}")

    def _on_offer_cancelled(self, transfer_id: int, reason: str):
        if self._active_offer_dialog and self._active_offer_dialog.offer.transfer_id == transfer_id:
            self._active_offer_dialog.reject()
            self._active_offer_dialog = None
        self._append_log(f"接收请求已取消：{reason}")

    def _update_ui_state(self, state: PairState, info: dict | None = None):
        info = info or {}
        port_open = state != PairState.IDLE
        paired = state == PairState.PAIRED

        for w in (
            self.port_combo,
            self.refresh_btn,
            self.baud_combo,
            self.perf_combo,
            self.bytesize_combo,
            self.parity_combo,
            self.stopbits_combo,
            self.flow_combo,
        ):
            w.setEnabled(not port_open)

        self.open_port_btn.setText("关闭串口" if port_open else "打开串口（开启监听）")
        self.open_port_btn.setObjectName("DangerButton" if port_open else "PrimaryButton")
        self._repolish(self.open_port_btn)

        self.pair_btn.setEnabled(port_open and state != PairState.INCOMING)
        self.pair_banner.setVisible(False)

        if state == PairState.IDLE:
            self.status_badge.setText("● 未打开串口")
            self.status_badge.setObjectName("StatusBadgeIdle")
            self.pair_btn.setText("发起连接请求")
            self.pair_btn.setObjectName("SuccessButton")
            self.conn_hint_lbl.setText("先在两台电脑分别打开串口，随后任一方点击「发起连接请求」即可")
            self.step1_pill.setObjectName("StepPillActive")
            self.step2_pill.setObjectName("StepPill")
            self.step3_pill.setObjectName("StepPill")
        elif state == PairState.LISTENING:
            self.status_badge.setText("● 串口待命监听中")
            self.status_badge.setObjectName("StatusBadgeListen")
            self.pair_btn.setText("发起连接请求")
            self.pair_btn.setObjectName("SuccessButton")
            self.conn_hint_lbl.setText("串口已就绪：可点击「发起连接请求」，或等待另一台电脑发来连接请求")
            self.step1_pill.setObjectName("StepPillDone")
            self.step2_pill.setObjectName("StepPillActive")
            self.step3_pill.setObjectName("StepPill")
        elif state == PairState.REQUESTING:
            self.status_badge.setText("● 等待对方确认连接…")
            self.status_badge.setObjectName("StatusBadgeWait")
            self.pair_btn.setText("取消连接请求")
            self.pair_btn.setObjectName("DangerButton")
            self.conn_hint_lbl.setText("正在呼叫对端电脑，请在对方弹出的对话框中点击「同意连接」…")
            self.step1_pill.setObjectName("StepPillDone")
            self.step2_pill.setObjectName("StepPillActive")
            self.step3_pill.setObjectName("StepPill")
        elif state == PairState.INCOMING:
            self.status_badge.setText("● 收到连接请求…")
            self.status_badge.setObjectName("StatusBadgeWait")
            self.conn_hint_lbl.setText("收到对端连接请求，请在弹窗中确认是否同意连接")
            self.step1_pill.setObjectName("StepPillDone")
            self.step2_pill.setObjectName("StepPillActive")
            self.step3_pill.setObjectName("StepPill")
        elif state == PairState.PAIRED:
            peer_name = info.get("peer_name") or (self.engine.peer_name if self.engine else "对端电脑")
            chunk = info.get("chunk_size") or (self.engine.chunk_size if self.engine else 1024)
            window = info.get("window_size") or (self.engine.window_size if self.engine else 8)
            self.status_badge.setText(f"● 已配对：{peer_name}")
            self.status_badge.setObjectName("StatusBadgePaired")
            self.pair_btn.setText("断开配对")
            self.pair_btn.setObjectName("DangerButton")
            self.conn_hint_lbl.setText("连接已建立，现在可以双向选择或拖放文件进行传输")
            self.pair_banner_lbl.setText(
                f"✓ 已与「{peer_name}」建立可靠连接  ·  协商分片 {chunk} B  ·  滑动窗口 {window}  ·  实时心跳在线"
            )
            self.pair_banner.setVisible(True)
            self.step1_pill.setObjectName("StepPillDone")
            self.step2_pill.setObjectName("StepPillDone")
            self.step3_pill.setObjectName("StepPillActive")

        for w in (self.status_badge, self.pair_btn, self.step1_pill, self.step2_pill, self.step3_pill):
            self._repolish(w)

        self.drop_zone.set_drop_enabled(paired)
        self.drop_hint_lbl.setText(
            "将文件或文件夹拖放到此处，或点击下方按钮添加（支持多文件连续发送）"
            if paired
            else "完成上方串口打开与双机配对后，即可在此拖放或选择文件互传"
        )
        self._update_queue_buttons()
        if not paired:
            self.cancel_btn.setEnabled(False)

    @staticmethod
    def _repolish(widget):
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _choose_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "选择一个或多个要发送的文件")
        if files:
            self._add_paths(files)

    def _choose_dir(self):
        folder = QFileDialog.getExistingDirectory(self, "选择要发送的文件夹")
        if folder:
            self._add_paths([folder])

    def _add_paths(self, paths: list[str]):
        existing = set(self.pending_paths)
        added = 0
        for raw in paths:
            p = Path(raw)
            if p.exists() and p not in existing:
                self.pending_paths.append(p)
                existing.add(p)
                tag = "文件夹" if p.is_dir() else format_size(p.stat().st_size)
                item = QListWidgetItem(f"[{tag}]  {p.name}    —    {p}")
                item.setData(Qt.ItemDataRole.UserRole, str(p))
                self.queue_list.addItem(item)
                added += 1
        if added:
            self._append_log(f"已加入待发送列表：{added} 项")
        self._update_queue_buttons()

    def _remove_selected_queue_items(self):
        selected = self.queue_list.selectedItems()
        if not selected:
            return
        to_remove = {Path(it.data(Qt.ItemDataRole.UserRole)) for it in selected}
        self.pending_paths = [p for p in self.pending_paths if p not in to_remove]
        for it in selected:
            self.queue_list.takeItem(self.queue_list.row(it))
        self._update_queue_buttons()

    def _clear_queue(self):
        self.pending_paths.clear()
        self.queue_list.clear()
        self._update_queue_buttons()

    def _update_queue_buttons(self):
        count = len(self.pending_paths)
        has_sel = bool(self.queue_list.selectedItems())
        paired = bool(self.engine and self.engine.ready)
        self.remove_selected_btn.setEnabled(has_sel)
        self.clear_list_btn.setEnabled(count > 0)
        self.send_btn.setEnabled(paired and count > 0)
        self.send_btn.setText(f"开始发送 ({count})" if count > 0 else "开始发送")

        if count == 0:
            self.queue_summary_lbl.setText("待发送列表为空")
        else:
            file_bytes = sum(p.stat().st_size for p in self.pending_paths if p.is_file())
            folders = sum(1 for p in self.pending_paths if p.is_dir())
            extra = f"（含 {folders} 个文件夹）" if folders else f"（共 {format_size(file_bytes)}）"
            self.queue_summary_lbl.setText(f"待发送 {count} 项{extra}")

    def _start_send(self):
        if not self.manager or not self.engine or not self.engine.ready:
            QMessageBox.warning(self, APP_NAME, "双方尚未配对连接，请先发起并完成配对。")
            return
        if not self.pending_paths:
            QMessageBox.information(self, APP_NAME, "请先添加要发送的文件或文件夹。")
            return
        to_send = list(self.pending_paths)
        self._clear_queue()
        try:
            started_now = self.manager.enqueue_paths(to_send)
            if not started_now:
                self._append_log(f"已追加 {len(to_send)} 项到发送队列，将在当前任务结束后自动发送")
        except Exception as exc:
            self._on_error(str(exc))

    def _cancel_transfer(self):
        if self.manager:
            self.manager.cancel("用户主动取消传输")

    def _set_bar_kind(self, kind: str):
        if self.progress_bar.property("stateKind") != kind:
            self.progress_bar.setProperty("stateKind", kind)
            self._repolish(self.progress_bar)

    def _on_progress(self, p: TransferProgress):
        pct = round(p.percent)
        self.progress_bar.setValue(pct)
        self.percent_lbl.setText(f"{pct}%")

        active = p.state not in FINAL_STATES
        self.cancel_btn.setEnabled(active and bool(self.engine and self.engine.ready))

        if p.state == AppState.COMPLETED:
            self._set_bar_kind("done")
            self.percent_lbl.setStyleSheet("font-size: 15px; font-weight: 700; color: #15803D;")
        elif p.state in (AppState.FAILED, AppState.CANCELLED):
            self._set_bar_kind("error")
            self.percent_lbl.setStyleSheet("font-size: 15px; font-weight: 700; color: #DC2626;")
        else:
            self._set_bar_kind("active")
            self.percent_lbl.setStyleSheet("font-size: 15px; font-weight: 700; color: #0284C7;")

        arrow = "↑ 发送" if p.direction == "发送" else "↓ 接收"
        self.transfer_title_lbl.setText(f"{arrow}  {p.name}  —  {p.state.value}")

        parts = [f"{format_size(p.transferred)} / {format_size(p.size)}"]
        if p.state in (AppState.SENDING, AppState.RECEIVING):
            parts.append(f"速率 {format_speed(p.speed)}")
            eta_str = format_eta(p.eta)
            if eta_str:
                parts.append(f"预计剩余 {eta_str}")
        if p.retries > 0:
            parts.append(f"重传 {p.retries}")
        if self.manager and self.manager.queued_count() > 0:
            parts.append(f"队列待发 {self.manager.queued_count()} 项")
        if p.error:
            parts.append(p.error)
        self.progress_detail_lbl.setText("  ·  ".join(parts))

        key = (p.transfer_id, p.state.value)
        if p.state == AppState.COMPLETED and key not in self._completion_seen:
            self._completion_seen.add(key)
            if p.direction == "接收":
                self._append_log(f"接收完成并通过 SHA-256 校验：{p.name} -> {p.saved_path}")
                # 若未开启自动接收，且后续无排队静默接收，弹窗告知保存路径
                if self.manager and not self.manager.auto_accept and self.manager.session_auto_dir is None:
                    QMessageBox.information(
                        self,
                        "接收完成",
                        f"已接收并通过 SHA-256 完整性校验：\n{Path(p.saved_path).name}\n\n保存位置：\n{p.saved_path}",
                    )
            else:
                self._append_log(f"发送完成，对方已校验通过：{p.name}")

    def _on_record(self, rec: TransferRecord):
        row = self.record_table.rowCount()
        self.record_table.insertRow(row)

        dir_text = "↑ 发送" if rec.direction == "发送" else "↓ 接收"
        dir_item = QTableWidgetItem(dir_text)
        dir_item.setForeground(QColor("#0284C7" if rec.direction == "发送" else "#0F766E"))

        status_item = QTableWidgetItem(rec.status)
        if rec.status == AppState.COMPLETED.value:
            status_item.setForeground(QColor("#15803D"))
        elif rec.status == AppState.FAILED.value:
            status_item.setForeground(QColor("#DC2626"))
        else:
            status_item.setForeground(QColor("#64748B"))

        self.record_table.setItem(row, 0, QTableWidgetItem(rec.timestamp))
        self.record_table.setItem(row, 1, dir_item)
        self.record_table.setItem(row, 2, QTableWidgetItem(rec.name))
        self.record_table.setItem(row, 3, QTableWidgetItem(format_size(rec.size)))
        self.record_table.setItem(row, 4, status_item)

        note = rec.saved_path if not rec.error else (f"{rec.error} ({rec.saved_path})" if rec.saved_path else rec.error)
        loc_item = QTableWidgetItem(note)
        loc_item.setData(Qt.ItemDataRole.UserRole, rec.saved_path)
        self.record_table.setItem(row, 5, loc_item)
        self.record_table.scrollToBottom()

    def _on_record_double_click(self, row: int, _col: int):
        item = self.record_table.item(row, 5)
        if not item:
            return
        path_str = item.data(Qt.ItemDataRole.UserRole)
        if not path_str:
            return
        p = Path(path_str)
        if sys.platform.startswith("win") and p.exists():
            subprocess.Popen(["explorer", "/select,", str(p)])
        elif p.parent.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.parent)))

    def _choose_receive_dir(self):
        chosen = QFileDialog.getExistingDirectory(self, "选择默认保存目录", self.receive_edit.text())
        if chosen:
            self.receive_edit.setText(chosen)
            self.settings.data["receive_dir"] = chosen
            self.settings.save()
            if self.manager:
                self.manager.set_receive_dir(chosen)

    def _open_receive_dir(self):
        path = Path(self.receive_edit.text()).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.resolve())))

    def _on_auto_accept_toggled(self, checked: bool):
        self.settings.data["auto_accept"] = checked
        self.settings.save()
        if self.manager:
            self.manager.auto_accept = checked

    def _append_log(self, text: str):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_edit.appendPlainText(f"[{ts}] {text}")
        logging.info(text)

    def _on_error(self, text: str):
        self._append_log(f"错误：{text}")
        QMessageBox.warning(self, APP_NAME, text)

    def closeEvent(self, event):
        self._save_device_name()
        self._close_port()
        self.settings.save()
        event.accept()
