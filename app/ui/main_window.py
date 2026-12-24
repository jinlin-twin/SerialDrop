from datetime import datetime
from pathlib import Path
import logging
import subprocess
import sys
import threading

from PyQt6.QtCore import QObject, QPointF, QSize, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices, QKeySequence, QPainter, QPixmap, QShortcut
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
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import APP_ID, APP_NAME, __version__
from app.board import BoardManager
from app.models import (
    AppState,
    BoardMessage,
    IncomingFileOffer,
    IncomingPairRequest,
    PairState,
    TransferProgress,
    TransferRecord,
)
from app.protocol.engine import ProtocolEngine
from app.settings import SettingsStore
from app.transfer.manager import FINAL_STATES, TransferManager
from app.transports.serial_transport import SerialTransport
from app.ui.board_widget import BoardPanel
from app.ui.dialogs import IncomingFileDialog, PairRequestDialog, UpdateDialog, format_size
from app.ui.icons import make_icon, render_drop_hero, render_empty_state_art, render_icon_pixmap
from app.ui.styles import apply_light_theme, app_icon, asset_path
from app.ui.widgets import LinkTelemetryCard, NavItemWidget, QueueItemWidget, apply_card_shadow
from app.updater import (
    UpdateCheckResult,
    UpdateStatus,
    can_auto_install,
    check_for_updates,
    current_app_dir,
    current_exe_name,
    launch_updater_script,
)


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
    board_added = pyqtSignal(object)
    board_delivered = pyqtSignal(int)
    board_deleted = pyqtSignal(int, bool)
    board_cleared = pyqtSignal(bool, str)
    board_error = pyqtSignal(int, str)
    update_checked = pyqtSignal(object)


class DropZoneFrame(QFrame):
    pathsDropped = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setProperty("dragOver", False)
        self.setProperty("paired", False)
        self.setAcceptDrops(True)

    def set_paired_visual(self, paired: bool):
        if self.property("paired") != paired:
            self.setProperty("paired", paired)
            self.style().unpolish(self)
            self.style().polish(self)

    def _set_drag_over(self, over: bool):
        if self.property("dragOver") != over:
            self.setProperty("dragOver", over)
            self.style().unpolish(self)
            self.style().polish(self)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            self._set_drag_over(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._set_drag_over(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._set_drag_over(False)
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile() and u.toLocalFile()]
        if paths:
            self.pathsDropped.emit(paths)
            event.acceptProposedAction()

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        over = bool(self.property("dragOver"))
        p.setBrush(QColor(37, 99, 235, 26) if over else QColor(15, 23, 42, 11))
        step = 18
        w, h = self.width(), self.height()
        for x in range(14, w - 10, step):
            for y in range(14, h - 10, step):
                p.drawEllipse(QPointF(x, y), 1.0, 1.0)
        p.end()


class MainWindow(QMainWindow):
    PERFORMANCE_PROFILES = [
        ("标准 1KB · 窗口 8 (推荐)", "rs232_standard", 1024, 8, 0, 0),
        ("高速 2KB · 窗口 12", "rs232_fast", 2048, 12, 0, 0),
        ("稳健 512B · 窗口 4", "rs232_safe", 512, 4, 0, 0),
        ("保守 256B · 窗口 2 (老旧线)", "rs232_legacy", 256, 2, 64, 2),
    ]

    PAGE_META = [
        ("文件传输", "双机直连发送文件与文件夹 · 自动断点续传与 SHA-256 校验"),
        ("公共留言板", "与对端实时传递文本、链接或命令 · 独立通道且仅内存暂存"),
        ("传输记录", "查看本次会话收发明细 · 双击条目在资源管理器中定位文件"),
        ("通信日志", "RS-232 串口链路状态、握手事件与协议诊断输出"),
    ]

    def __init__(self):
        super().__init__()
        app = QApplication.instance()
        if isinstance(app, QApplication) and not app.property("serialdrop_theme_applied"):
            apply_light_theme(app)

        self.setWindowTitle(f"{APP_NAME} v{__version__}")
        self.setWindowIcon(app_icon())
        self.resize(1080, 752)
        self.setMinimumSize(960, 640)

        self.settings = SettingsStore()
        self.transport: SerialTransport | None = None
        self.engine: ProtocolEngine | None = None
        self.manager: TransferManager | None = None
        self.board_manager = BoardManager(device_name=str(self.settings.data.get("device_name", "Windows-PC")))
        self.board_manager.on_message_added = lambda msg: self.bridge.board_added.emit(msg)
        self.board_manager.on_message_delivered = lambda mid: self.bridge.board_delivered.emit(mid)
        self.board_manager.on_message_deleted = lambda mid, local: self.bridge.board_deleted.emit(mid, local)
        self.board_manager.on_board_cleared = lambda local, by: self.bridge.board_cleared.emit(local, by)
        self.board_manager.on_board_error = lambda mid, err: self.bridge.board_error.emit(mid, err)

        self.pending_paths: list[Path] = []
        self._completion_seen: set[tuple[int, str]] = set()
        self._active_pair_dialog: PairRequestDialog | None = None
        self._active_offer_dialog: IncomingFileDialog | None = None
        self._board_unread = 0
        self._checking_update = False
        self._current_page = 0
        self._last_pair_state = PairState.IDLE
        self._last_pair_info: dict = {}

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
        self.bridge.board_added.connect(self._on_board_added)
        self.bridge.board_delivered.connect(self._on_board_delivered)
        self.bridge.board_deleted.connect(self._on_board_deleted)
        self.bridge.board_cleared.connect(self._on_board_cleared)
        self.bridge.board_error.connect(self._on_board_error)
        self.bridge.update_checked.connect(self._on_update_checked)

    # =========================================================================
    # UI Construction — Two-Column Swiss Precision Desktop Shell
    # =========================================================================
    def _build_ui(self):
        root = QWidget()
        shell = QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        self.setCentralWidget(root)

        shell.addWidget(self._build_sidebar())
        shell.addWidget(self._build_main_stage(), 1)

        self._switch_page(0)
        self._update_queue_buttons()

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(326)

        outer = QVBoxLayout(sidebar)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Scrollable interior so even small heights with expanded advanced params never clip
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        content.setObjectName("ScrollContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(12)

        # 1. Brand Lockup
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)

        logo_lbl = QLabel()
        logo_lbl.setFixedSize(36, 36)
        icon_file = asset_path("app_icon.png")
        if icon_file.exists():
            pix = QPixmap(str(icon_file)).scaled(
                36, 36, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            logo_lbl.setPixmap(pix)
        brand_row.addWidget(logo_lbl)

        brand_text = QVBoxLayout()
        brand_text.setContentsMargins(0, 0, 0, 0)
        brand_text.setSpacing(1)

        title_line = QHBoxLayout()
        title_line.setSpacing(6)
        brand_title = QLabel(APP_NAME)
        brand_title.setObjectName("BrandTitle")
        ver_chip = QLabel(f"v{__version__}")
        ver_chip.setObjectName("VersionChip")
        title_line.addWidget(brand_title)
        title_line.addWidget(ver_chip)
        title_line.addStretch()

        brand_sub = QLabel(f"{APP_ID} · 双机直连传输工具")
        brand_sub.setObjectName("BrandSub")
        brand_text.addLayout(title_line)
        brand_text.addWidget(brand_sub)
        brand_row.addLayout(brand_text, 1)
        layout.addLayout(brand_row)

        # 2. Navigation Menu
        nav_label = QLabel("工作空间")
        nav_label.setObjectName("SectionLabel")
        layout.addWidget(nav_label)

        nav_box = QVBoxLayout()
        nav_box.setSpacing(4)
        self.nav_transfer = NavItemWidget("transfer", "文件传输")
        self.nav_board = NavItemWidget("board", "公共留言板")
        self.nav_records = NavItemWidget("history", "传输记录")
        self.nav_logs = NavItemWidget("terminal", "通信日志")
        self._nav_items = [self.nav_transfer, self.nav_board, self.nav_records, self.nav_logs]
        for idx, item in enumerate(self._nav_items):
            item.clicked.connect(lambda i=idx: self._switch_page(i))
            nav_box.addWidget(item)
        layout.addLayout(nav_box)

        # 3. Hardware Link & Serial Control Card
        link_label = QLabel("串口链路控制")
        link_label.setObjectName("SectionLabel")
        layout.addWidget(link_label)

        serial_card = QFrame()
        serial_card.setObjectName("SerialCard")
        apply_card_shadow(serial_card, blur=14, y_offset=2, alpha=10)
        sc_layout = QVBoxLayout(serial_card)
        sc_layout.setContentsMargins(13, 13, 13, 13)
        sc_layout.setSpacing(10)

        self.link_telemetry = LinkTelemetryCard()
        sc_layout.addWidget(self.link_telemetry)

        # Port row (full-width combo so Windows port descriptions never truncate)
        port_head = QHBoxLayout()
        port_head.setContentsMargins(0, 0, 0, 0)
        port_lbl = QLabel("串口设备")
        port_lbl.setObjectName("FieldLabel")
        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.setObjectName("LinkButton")
        self.refresh_btn.setIcon(make_icon("refresh", size=13, color="#2563EB", stroke=2.0))
        self.refresh_btn.setIconSize(QSize(13, 13))
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.setToolTip("重新扫描本机可用的 USB 转 RS-232 串口")
        self.refresh_btn.clicked.connect(self._refresh_ports)
        port_head.addWidget(port_lbl)
        port_head.addStretch()
        port_head.addWidget(self.refresh_btn)

        port_block = QVBoxLayout()
        port_block.setSpacing(4)
        port_block.addLayout(port_head)
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(0)
        self.port_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.port_combo.currentIndexChanged.connect(self._sync_port_tooltip)
        port_block.addWidget(self.port_combo)
        sc_layout.addLayout(port_block)

        # Baudrate & performance profile in clean aligned form grid
        form_grid = QGridLayout()
        form_grid.setHorizontalSpacing(8)
        form_grid.setVerticalSpacing(8)

        baud_lbl = QLabel("波特率")
        baud_lbl.setObjectName("FieldLabel")
        self.baud_combo = QComboBox()
        self.baud_combo.setEditable(False)
        self.baud_combo.setMinimumWidth(0)
        self.baud_combo.addItems(
            ["9600", "19200", "38400", "57600", "115200", "230400", "460800", "921600", "1000000", "1500000"]
        )
        self.baud_combo.currentTextChanged.connect(lambda _t: self._refresh_telemetry_banner())

        perf_lbl = QLabel("传输档位")
        perf_lbl.setObjectName("FieldLabel")
        self.perf_combo = QComboBox()
        self.perf_combo.setMinimumWidth(0)
        self.perf_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        for label, key, *_ in self.PERFORMANCE_PROFILES:
            self.perf_combo.addItem(label, key)

        form_grid.addWidget(baud_lbl, 0, 0)
        form_grid.addWidget(self.baud_combo, 0, 1)
        form_grid.addWidget(perf_lbl, 1, 0)
        form_grid.addWidget(self.perf_combo, 1, 1)
        form_grid.setColumnStretch(1, 1)
        sc_layout.addLayout(form_grid)

        # Collapsible Advanced Serial Params
        adv_head = QHBoxLayout()
        adv_head.setContentsMargins(0, 0, 0, 0)
        self.adv_toggle_btn = QPushButton("高级串口参数 ▸")
        self.adv_toggle_btn.setObjectName("LinkButton")
        self.adv_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.adv_toggle_btn.clicked.connect(self._toggle_advanced)
        adv_head.addWidget(self.adv_toggle_btn)
        adv_head.addStretch()
        sc_layout.addLayout(adv_head)

        self.adv_widget = QFrame()
        self.adv_widget.setObjectName("AdvPanel")
        adv_grid = QGridLayout(self.adv_widget)
        adv_grid.setContentsMargins(10, 8, 10, 9)
        adv_grid.setHorizontalSpacing(8)
        adv_grid.setVerticalSpacing(5)

        self.bytesize_combo = QComboBox()
        for b in (8, 7, 6, 5):
            self.bytesize_combo.addItem(f"{b} 位", b)
        self.parity_combo = QComboBox()
        self.parity_combo.addItem("无 (N)", "N")
        self.parity_combo.addItem("奇 (O)", "O")
        self.parity_combo.addItem("偶 (E)", "E")
        self.stopbits_combo = QComboBox()
        self.stopbits_combo.addItem("1 位", 1)
        self.stopbits_combo.addItem("1.5 位", 1.5)
        self.stopbits_combo.addItem("2 位", 2)
        self.flow_combo = QComboBox()
        self.flow_combo.addItem("无流控", "none")
        self.flow_combo.addItem("RTS/CTS", "rtscts")
        self.flow_combo.addItem("XON/XOFF", "xonxoff")

        for cb in (self.bytesize_combo, self.parity_combo, self.stopbits_combo, self.flow_combo):
            cb.setMinimumWidth(0)
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)

        for pair_idx, (t1, w1, t2, w2) in enumerate(
            [
                ("数据位", self.bytesize_combo, "校验位", self.parity_combo),
                ("停止位", self.stopbits_combo, "流控方式", self.flow_combo),
            ]
        ):
            r_lbl = pair_idx * 2
            r_ctl = r_lbl + 1
            l1 = QLabel(t1)
            l1.setStyleSheet("color: #64748B; font-size: 11px; font-weight: 600;")
            l2 = QLabel(t2)
            l2.setStyleSheet("color: #64748B; font-size: 11px; font-weight: 600;")
            adv_grid.addWidget(l1, r_lbl, 0)
            adv_grid.addWidget(l2, r_lbl, 1)
            adv_grid.addWidget(w1, r_ctl, 0)
            adv_grid.addWidget(w2, r_ctl, 1)
        adv_grid.setColumnStretch(0, 1)
        adv_grid.setColumnStretch(1, 1)
        self.adv_widget.setVisible(False)
        sc_layout.addWidget(self.adv_widget)

        # Primary CTA Buttons
        btn_col = QVBoxLayout()
        btn_col.setSpacing(7)
        self.open_port_btn = QPushButton("打开串口（开启监听）")
        self.open_port_btn.setObjectName("PrimaryButton")
        self.open_port_btn.setFixedHeight(35)
        self.open_port_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_port_btn.clicked.connect(self._toggle_port)

        self.pair_btn = QPushButton("发起连接请求")
        self.pair_btn.setObjectName("SuccessButton")
        self.pair_btn.setFixedHeight(35)
        self.pair_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pair_btn.clicked.connect(self._on_pair_btn)

        btn_col.addWidget(self.open_port_btn)
        btn_col.addWidget(self.pair_btn)
        sc_layout.addLayout(btn_col)

        layout.addWidget(serial_card)
        layout.addStretch(1)

        # Subtle hardware wiring reminder at bottom of sidebar
        tip_lbl = QLabel("需使用交叉串口线 · TX-RX 交叉 · GND 共地")
        tip_lbl.setObjectName("SidebarTip")
        tip_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(tip_lbl)

        scroll.setWidget(content)
        outer.addWidget(scroll)
        return sidebar

    def _build_main_stage(self) -> QWidget:
        stage = QWidget()
        stage.setObjectName("MainStage")
        v = QVBoxLayout(stage)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # Top unified bar
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(60)
        tb = QHBoxLayout(top_bar)
        tb.setContentsMargins(22, 0, 20, 0)
        tb.setSpacing(12)

        title_stack = QVBoxLayout()
        title_stack.setContentsMargins(0, 0, 0, 0)
        title_stack.setSpacing(1)
        self.page_title_lbl = QLabel("文件传输")
        self.page_title_lbl.setObjectName("PageTitle")
        self.page_sub_lbl = QLabel(self.PAGE_META[0][1])
        self.page_sub_lbl.setObjectName("PageSub")
        title_stack.addWidget(self.page_title_lbl)
        title_stack.addWidget(self.page_sub_lbl)
        tb.addLayout(title_stack, 1)

        pc_icon = QLabel()
        pc_icon.setFixedSize(16, 16)
        pc_icon.setPixmap(render_icon_pixmap("computer", size=15, color="#64748B", stroke=1.9))
        tb.addWidget(pc_icon)

        name_lbl = QLabel("本机")
        name_lbl.setStyleSheet("color: #64748B; font-size: 12px; font-weight: 600;")
        tb.addWidget(name_lbl)

        self.device_name_edit = QLineEdit()
        self.device_name_edit.setObjectName("DeviceNameEdit")
        self.device_name_edit.setFixedWidth(148)
        self.device_name_edit.setPlaceholderText("本机显示名称")
        self.device_name_edit.setToolTip("对端电脑在连接和留言板中看到的本机名称")
        self.device_name_edit.editingFinished.connect(self._save_device_name)
        tb.addWidget(self.device_name_edit)

        self.check_update_btn = QPushButton("检查更新")
        self.check_update_btn.setObjectName("UpdatePill")
        self.check_update_btn.setIcon(make_icon("update", size=14, color="#475569", stroke=2.0))
        self.check_update_btn.setIconSize(QSize(14, 14))
        self.check_update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.check_update_btn.setToolTip("向 GitHub 仓库查询最新版本")
        self.check_update_btn.clicked.connect(self._check_updates)
        tb.addWidget(self.check_update_btn)

        v.addWidget(top_bar)

        # Stacked workspace pages
        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_transfer_page())
        self.board_panel = BoardPanel()
        self.board_panel.postRequested.connect(self._on_board_post_requested)
        self.board_panel.deleteRequested.connect(self._on_board_delete_requested)
        self.board_panel.clearRequested.connect(self._on_board_clear_requested)
        self.pages.addWidget(self.board_panel)
        self.pages.addWidget(self._build_records_page())
        self.pages.addWidget(self._build_logs_page())

        v.addWidget(self.pages, 1)
        return stage

    def _build_transfer_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("StagePage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        # 1. Contextual Guidance / Paired Link Strip
        self.guidance_strip = QFrame()
        self.guidance_strip.setObjectName("GuidanceStrip")
        self.guidance_strip.setProperty("connected", False)
        self.guidance_strip.setFixedHeight(44)
        gs_outer = QHBoxLayout(self.guidance_strip)
        gs_outer.setContentsMargins(12, 0, 12, 0)
        gs_outer.setSpacing(0)

        self.guidance_stack = QStackedWidget()

        # Subpage 0: 3-step guide
        step_page = QWidget()
        sr = QHBoxLayout(step_page)
        sr.setContentsMargins(0, 0, 0, 0)
        sr.setSpacing(7)
        self.step1_pill = QLabel("① 打开串口")
        self.step2_pill = QLabel("② 完成配对")
        self.step3_pill = QLabel("③ 互传文件")
        for pill in (self.step1_pill, self.step2_pill, self.step3_pill):
            pill.setObjectName("StepPill")
            pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        a1 = QLabel("›")
        a1.setObjectName("StepArrow")
        a2 = QLabel("›")
        a2.setObjectName("StepArrow")
        self.conn_hint_lbl = QLabel("双机选择相同波特率并打开串口")
        self.conn_hint_lbl.setStyleSheet("color: #64748B; font-size: 12px;")
        sr.addWidget(self.step1_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        sr.addWidget(a1, 0, Qt.AlignmentFlag.AlignVCenter)
        sr.addWidget(self.step2_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        sr.addWidget(a2, 0, Qt.AlignmentFlag.AlignVCenter)
        sr.addWidget(self.step3_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        sr.addStretch()
        sr.addWidget(self.conn_hint_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        self.guidance_stack.addWidget(step_page)

        # Subpage 1: Paired live telemetry strip
        paired_page = QWidget()
        pr = QHBoxLayout(paired_page)
        pr.setContentsMargins(0, 0, 0, 0)
        pr.setSpacing(8)
        ok_icon = QLabel()
        ok_icon.setFixedSize(18, 18)
        ok_icon.setPixmap(render_icon_pixmap("check", size=16, color="#059669", stroke=2.4))
        self.pair_banner_lbl = QLabel("已建立可靠连接")
        self.pair_banner_lbl.setStyleSheet("color: #065F46; font-size: 13px; font-weight: 700;")
        self.pair_chunk_chip = QLabel("分片 1024 B")
        self.pair_chunk_chip.setObjectName("MetricChip")
        self.pair_window_chip = QLabel("窗口 8")
        self.pair_window_chip.setObjectName("MetricChip")
        self.pair_hb_chip = QLabel("心跳在线")
        self.pair_hb_chip.setObjectName("MetricChip")
        for chip in (self.pair_chunk_chip, self.pair_window_chip, self.pair_hb_chip):
            chip.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        pr.addWidget(ok_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        pr.addWidget(self.pair_banner_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        pr.addStretch()
        pr.addWidget(self.pair_chunk_chip, 0, Qt.AlignmentFlag.AlignVCenter)
        pr.addWidget(self.pair_window_chip, 0, Qt.AlignmentFlag.AlignVCenter)
        pr.addWidget(self.pair_hb_chip, 0, Qt.AlignmentFlag.AlignVCenter)
        self.guidance_stack.addWidget(paired_page)

        gs_outer.addWidget(self.guidance_stack)
        layout.addWidget(self.guidance_strip)

        # 2. Hero Drop Zone & Send Queue Card
        queue_card = QFrame()
        queue_card.setObjectName("Card")
        apply_card_shadow(queue_card, blur=16, y_offset=2, alpha=10)
        qc_layout = QVBoxLayout(queue_card)
        qc_layout.setContentsMargins(14, 14, 14, 14)
        qc_layout.setSpacing(0)

        self.drop_zone = DropZoneFrame()
        self.drop_zone.pathsDropped.connect(self._add_paths)
        dz_outer = QVBoxLayout(self.drop_zone)
        dz_outer.setContentsMargins(14, 14, 14, 14)
        dz_outer.setSpacing(0)

        self.queue_stack = QStackedWidget()

        # Empty hero page
        empty_page = QWidget()
        emp = QVBoxLayout(empty_page)
        emp.setContentsMargins(16, 12, 16, 12)
        emp.setSpacing(8)
        emp.addStretch(1)

        self.drop_hero_icon = QLabel()
        self.drop_hero_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop_hero_icon.setPixmap(render_drop_hero(active=False, size=72))
        emp.addWidget(self.drop_hero_icon)

        self.drop_hint_lbl = QLabel("将文件或文件夹拖放到此处")
        self.drop_hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop_hint_lbl.setStyleSheet("color: #0F172A; font-size: 15px; font-weight: 700;")
        emp.addWidget(self.drop_hint_lbl)

        self.drop_sub_lbl = QLabel("可预先添加文件至待发队列 · 完成左侧双机配对后即可一键高速互传")
        self.drop_sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop_sub_lbl.setStyleSheet("color: #64748B; font-size: 12px;")
        emp.addWidget(self.drop_sub_lbl)

        emp.addSpacing(6)
        hero_btns = QHBoxLayout()
        hero_btns.setSpacing(10)
        hero_btns.addStretch()

        self.empty_files_btn = QPushButton("选择文件…")
        self.empty_files_btn.setObjectName("SoftPrimaryButton")
        self.empty_files_btn.setIcon(make_icon("file_plus", size=15, color="#1D4ED8", stroke=2.0))
        self.empty_files_btn.setIconSize(QSize(15, 15))
        self.empty_files_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.empty_files_btn.clicked.connect(self._choose_files)

        self.empty_dir_btn = QPushButton("选择文件夹…")
        self.empty_dir_btn.setIcon(make_icon("folder_plus", size=15, color="#334155", stroke=2.0))
        self.empty_dir_btn.setIconSize(QSize(15, 15))
        self.empty_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.empty_dir_btn.clicked.connect(self._choose_dir)

        hero_btns.addWidget(self.empty_files_btn)
        hero_btns.addWidget(self.empty_dir_btn)
        hero_btns.addStretch()
        emp.addLayout(hero_btns)
        emp.addStretch(1)
        self.queue_stack.addWidget(empty_page)

        # Populated queue page
        list_page = QWidget()
        lp = QVBoxLayout(list_page)
        lp.setContentsMargins(0, 0, 0, 0)
        lp.setSpacing(10)

        q_bar = QHBoxLayout()
        q_bar.setSpacing(8)
        q_title = QLabel("待发送队列")
        q_title.setObjectName("CardTitle")
        self.queue_summary_lbl = QLabel("0 项")
        self.queue_summary_lbl.setObjectName("CountChip")
        self.queue_summary_lbl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        self.choose_files_btn = QPushButton("添加文件")
        self.choose_files_btn.setIcon(make_icon("file_plus", size=14, color="#334155", stroke=2.0))
        self.choose_files_btn.setIconSize(QSize(14, 14))
        self.choose_files_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.choose_files_btn.clicked.connect(self._choose_files)

        self.choose_dir_btn = QPushButton("添加文件夹")
        self.choose_dir_btn.setIcon(make_icon("folder_plus", size=14, color="#334155", stroke=2.0))
        self.choose_dir_btn.setIconSize(QSize(14, 14))
        self.choose_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.choose_dir_btn.clicked.connect(self._choose_dir)

        self.clear_list_btn = QPushButton("清空")
        self.clear_list_btn.setObjectName("GhostButton")
        self.clear_list_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_list_btn.clicked.connect(self._clear_queue)

        self.send_btn = QPushButton("开始发送")
        self.send_btn.setObjectName("PrimaryButton")
        self.send_btn.setIcon(make_icon("send", size=14, color="#FFFFFF", stroke=2.0))
        self.send_btn.setIconSize(QSize(14, 14))
        self.send_btn.setMinimumWidth(118)
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.clicked.connect(self._start_send)

        q_bar.addWidget(q_title)
        q_bar.addWidget(self.queue_summary_lbl)
        q_bar.addStretch()
        q_bar.addWidget(self.choose_files_btn)
        q_bar.addWidget(self.choose_dir_btn)
        q_bar.addWidget(self.clear_list_btn)
        q_bar.addWidget(self.send_btn)
        lp.addLayout(q_bar)

        self.queue_list = QListWidget()
        self.queue_list.setObjectName("QueueList")
        self.queue_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.queue_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.queue_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.queue_list.setSpacing(2)
        QShortcut(QKeySequence(Qt.Key.Key_Delete), self.queue_list, activated=self._remove_selected_queue_items)
        lp.addWidget(self.queue_list, 1)

        drop_more_tip = QLabel("提示：可继续拖放更多文件到此处，或点击条目右侧 × 移除")
        drop_more_tip.setStyleSheet("color: #94A3B8; font-size: 11.5px;")
        lp.addWidget(drop_more_tip)

        self.queue_stack.addWidget(list_page)
        dz_outer.addWidget(self.queue_stack)
        qc_layout.addWidget(self.drop_zone)
        layout.addWidget(queue_card, 1)

        # 3. Live Transfer Telemetry Card
        prog_card = QFrame()
        prog_card.setObjectName("Card")
        apply_card_shadow(prog_card, blur=14, y_offset=2, alpha=10)
        prog_layout = QVBoxLayout(prog_card)
        prog_layout.setContentsMargins(16, 13, 16, 13)
        prog_layout.setSpacing(8)

        prog_top = QHBoxLayout()
        prog_top.setSpacing(9)
        self.transfer_state_chip = QLabel("待命")
        self.transfer_state_chip.setObjectName("StateChipIdle")
        self.transfer_state_chip.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        self.transfer_title_lbl = QLabel("当前无进行中的传输任务")
        self.transfer_title_lbl.setStyleSheet("font-size: 13.5px; font-weight: 700; color: #1E293B;")

        self.percent_lbl = QLabel("0%")
        self.percent_lbl.setObjectName("PercentLabel")

        self.cancel_btn = QPushButton("取消传输")
        self.cancel_btn.setObjectName("DangerButton")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self._cancel_transfer)

        prog_top.addWidget(self.transfer_state_chip, 0, Qt.AlignmentFlag.AlignVCenter)
        prog_top.addWidget(self.transfer_title_lbl, 1)
        prog_top.addWidget(self.percent_lbl)
        prog_top.addSpacing(4)
        prog_top.addWidget(self.cancel_btn)
        prog_layout.addLayout(prog_top)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(8)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setProperty("stateKind", "active")
        prog_layout.addWidget(self.progress_bar)

        self.progress_detail_lbl = QLabel("支持断点续传 · 文件夹自动打包与解压还原 · SHA-256 端到端校验")
        self.progress_detail_lbl.setStyleSheet("color: #64748B; font-size: 12px;")
        prog_layout.addWidget(self.progress_detail_lbl)

        layout.addWidget(prog_card)

        # 4. Receive Save Directory & Auto-Accept Bar
        recv_card = QFrame()
        recv_card.setObjectName("Card")
        recv_row = QHBoxLayout(recv_card)
        recv_row.setContentsMargins(14, 10, 14, 10)
        recv_row.setSpacing(8)

        folder_ic = QLabel()
        folder_ic.setFixedSize(16, 16)
        folder_ic.setPixmap(render_icon_pixmap("folder", size=15, color="#2563EB", stroke=2.0))
        recv_row.addWidget(folder_ic)

        recv_lbl = QLabel("默认保存")
        recv_lbl.setStyleSheet("font-weight: 600; color: #334155;")
        recv_row.addWidget(recv_lbl)

        self.receive_edit = QLineEdit()
        self.receive_edit.setReadOnly(True)
        change_dir_btn = QPushButton("更改…")
        change_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        change_dir_btn.clicked.connect(self._choose_receive_dir)

        open_dir_btn = QPushButton("打开")
        open_dir_btn.setIcon(make_icon("folder_open", size=14, color="#334155", stroke=1.9))
        open_dir_btn.setIconSize(QSize(14, 14))
        open_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_dir_btn.clicked.connect(self._open_receive_dir)

        divider = QFrame()
        divider.setFixedSize(1, 20)
        divider.setStyleSheet("background-color: #E2E8F0;")

        self.auto_accept_chk = QCheckBox("总是自动接收")
        self.auto_accept_chk.setToolTip("勾选后收到对端文件将直接保存到上述目录，不再弹出确认框")
        self.auto_accept_chk.toggled.connect(self._on_auto_accept_toggled)

        recv_row.addWidget(self.receive_edit, 1)
        recv_row.addWidget(change_dir_btn)
        recv_row.addWidget(open_dir_btn)
        recv_row.addWidget(divider)
        recv_row.addWidget(self.auto_accept_chk)
        layout.addWidget(recv_card)

        return page

    def _build_records_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("StagePage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        card = QFrame()
        card.setObjectName("Card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(0, 0, 0, 6)
        cl.setSpacing(0)

        head = QFrame()
        head.setObjectName("CardHeader")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 11, 16, 11)
        hl.setSpacing(8)

        rec_title = QLabel("会话传输明细")
        rec_title.setObjectName("CardTitle")
        self.record_count_chip = QLabel("0 条")
        self.record_count_chip.setObjectName("CountChip")
        self.record_count_chip.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        rec_hint = QLabel("双击任意行可在资源管理器中定位文件")
        rec_hint.setObjectName("CardSub")

        self.clear_records_btn = QPushButton("清空记录")
        self.clear_records_btn.setObjectName("GhostButton")
        self.clear_records_btn.setIcon(make_icon("trash", size=14, color="#64748B", stroke=1.9))
        self.clear_records_btn.setIconSize(QSize(14, 14))
        self.clear_records_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_records_btn.setEnabled(False)
        self.clear_records_btn.clicked.connect(self._clear_records)

        hl.addWidget(rec_title)
        hl.addWidget(self.record_count_chip)
        hl.addSpacing(8)
        hl.addWidget(rec_hint)
        hl.addStretch()
        hl.addWidget(self.clear_records_btn)
        cl.addWidget(head)

        self.record_stack = QStackedWidget()

        # Empty records state
        empty_rec = QWidget()
        er = QVBoxLayout(empty_rec)
        er.setAlignment(Qt.AlignmentFlag.AlignCenter)
        er.setSpacing(8)
        er_art = QLabel()
        er_art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        er_art.setPixmap(render_empty_state_art("history", size=64))
        er_t = QLabel("暂无传输记录")
        er_t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        er_t.setStyleSheet("color: #334155; font-size: 14.5px; font-weight: 700;")
        er_s = QLabel("发送或接收文件后，传输结果与保存路径会实时汇总于此")
        er_s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        er_s.setStyleSheet("color: #94A3B8; font-size: 12px;")
        er.addWidget(er_art)
        er.addWidget(er_t)
        er.addWidget(er_s)
        self.record_stack.addWidget(empty_rec)

        # Populated table
        self.record_table = QTableWidget(0, 6)
        self.record_table.setHorizontalHeaderLabels(["时间", "方向", "名称", "大小", "状态", "保存位置 / 说明"])
        self.record_table.verticalHeader().setVisible(False)
        self.record_table.verticalHeader().setDefaultSectionSize(38)
        self.record_table.setShowGrid(False)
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
        self.record_stack.addWidget(self.record_table)

        cl.addWidget(self.record_stack, 1)
        layout.addWidget(card, 1)
        return page

    def _build_logs_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("StagePage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        console = QFrame()
        console.setObjectName("ConsoleCard")
        cl = QVBoxLayout(console)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)

        bar = QFrame()
        bar.setObjectName("ConsoleHeader")
        bar.setFixedHeight(44)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(14, 0, 14, 0)
        bl.setSpacing(8)

        dot = QLabel("●")
        dot.setStyleSheet("color: #34D399; font-size: 11px;")
        c_title = QLabel("RS-232 实时通信日志")
        c_title.setStyleSheet("color: #E2E8F0; font-size: 13px; font-weight: 700;")

        copy_log_btn = QPushButton("复制全部")
        copy_log_btn.setObjectName("ConsoleBtn")
        copy_log_btn.setIcon(make_icon("copy", size=13, color="#CBD5E1", stroke=1.9))
        copy_log_btn.setIconSize(QSize(13, 13))
        copy_log_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_log_btn.clicked.connect(self._copy_logs)

        clear_log_btn = QPushButton("清空")
        clear_log_btn.setObjectName("ConsoleBtn")
        clear_log_btn.setIcon(make_icon("trash", size=13, color="#CBD5E1", stroke=1.9))
        clear_log_btn.setIconSize(QSize(13, 13))
        clear_log_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_log_btn.clicked.connect(lambda: self.log_edit.clear())

        bl.addWidget(dot)
        bl.addWidget(c_title)
        bl.addStretch()
        bl.addWidget(copy_log_btn)
        bl.addWidget(clear_log_btn)
        cl.addWidget(bar)

        self.log_edit = QPlainTextEdit()
        self.log_edit.setObjectName("LogConsole")
        self.log_edit.setReadOnly(True)
        cl.addWidget(self.log_edit, 1)

        layout.addWidget(console, 1)
        return page

    # =========================================================================
    # Navigation & Theme Helpers
    # =========================================================================
    def _switch_page(self, index: int):
        self._current_page = index
        self.pages.setCurrentIndex(index)
        for i, item in enumerate(self._nav_items):
            item.set_active(i == index)
        title, sub = self.PAGE_META[index]
        self.page_title_lbl.setText(title)
        self.page_sub_lbl.setText(sub)
        if index == 1 and self._board_unread > 0:
            self._board_unread = 0
            self._refresh_board_nav_badge()

    def _refresh_board_nav_badge(self):
        if self._board_unread > 0:
            self.nav_board.set_badge(str(self._board_unread), kind="alert")
        else:
            cnt = self.board_panel.message_count()
            self.nav_board.set_badge(str(cnt) if cnt > 0 else "", kind="default")

    def _apply_combo_palettes(self):
        pal = QApplication.palette()
        for combo in self.findChildren(QComboBox):
            combo.view().setPalette(pal)

    def _sync_port_tooltip(self):
        text = self.port_combo.currentText()
        self.port_combo.setToolTip(text or "未检测到可用串口")
        self._refresh_telemetry_banner()

    def _refresh_telemetry_banner(self):
        port = self.port_combo.currentData() or ""
        baud = self.baud_combo.currentText().strip()
        port_tag = f"{port} · {baud}" if (self._last_pair_state != PairState.IDLE and port) else (port or "RS-232")
        peer_name = self._last_pair_info.get("peer_name") or (self.engine.peer_name if self.engine else "")
        local_name = self.device_name_edit.text().strip() or "本机"
        self.link_telemetry.set_state(
            self._last_pair_state,
            local_name=local_name,
            peer_name=peer_name,
            port_tag=port_tag,
        )

    # =========================================================================
    # Settings & Serial Control
    # =========================================================================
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
        self.board_manager.device_name = name
        self._refresh_telemetry_banner()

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
            idx = self.port_combo.count() - 1
            self.port_combo.setItemData(idx, label, Qt.ItemDataRole.ToolTipRole)
        if saved_port:
            self._select_combo_by_data(self.port_combo, saved_port)
        self._sync_port_tooltip()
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
        self.board_manager.device_name = device_name
        self.board_manager.attach_engine(self.engine)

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
        self.board_manager.detach_engine()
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
        self._last_pair_state = state
        self._last_pair_info = dict(info)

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
        self.open_port_btn.setIcon(make_icon("plug", size=15, color="#E11D48" if port_open else "#FFFFFF", stroke=2.0))
        self.open_port_btn.setIconSize(QSize(15, 15))
        self._repolish(self.open_port_btn)

        self.pair_btn.setEnabled(port_open and state != PairState.INCOMING)

        if state == PairState.IDLE:
            self.pair_btn.setText("发起连接请求")
            self.pair_btn.setObjectName("SuccessButton")
            self.pair_btn.setIcon(make_icon("link", size=15, color="#94A3B8", stroke=2.0))
            self.conn_hint_lbl.setText("双机打开相同波特率串口后，任一方发起连接")
            self.step1_pill.setObjectName("StepPillActive")
            self.step2_pill.setObjectName("StepPill")
            self.step3_pill.setObjectName("StepPill")
            self.guidance_stack.setCurrentIndex(0)
        elif state == PairState.LISTENING:
            self.pair_btn.setText("发起连接请求")
            self.pair_btn.setObjectName("SuccessButton")
            self.pair_btn.setIcon(make_icon("link", size=15, color="#FFFFFF", stroke=2.0))
            self.conn_hint_lbl.setText("串口待命监听中：可主动发起或等待对方呼叫")
            self.step1_pill.setObjectName("StepPillDone")
            self.step2_pill.setObjectName("StepPillActive")
            self.step3_pill.setObjectName("StepPill")
            self.guidance_stack.setCurrentIndex(0)
        elif state == PairState.REQUESTING:
            self.pair_btn.setText("取消连接请求")
            self.pair_btn.setObjectName("DangerButton")
            self.pair_btn.setIcon(make_icon("close", size=14, color="#E11D48", stroke=2.1))
            self.conn_hint_lbl.setText("正在呼叫对端，请在对端弹窗点击「同意连接」…")
            self.step1_pill.setObjectName("StepPillDone")
            self.step2_pill.setObjectName("StepPillActive")
            self.step3_pill.setObjectName("StepPill")
            self.guidance_stack.setCurrentIndex(0)
        elif state == PairState.INCOMING:
            self.pair_btn.setText("等待弹窗确认…")
            self.pair_btn.setObjectName("SuccessButton")
            self.pair_btn.setIcon(make_icon("link", size=15, color="#FFFFFF", stroke=2.0))
            self.conn_hint_lbl.setText("收到对端连接请求，请在弹窗中确认")
            self.step1_pill.setObjectName("StepPillDone")
            self.step2_pill.setObjectName("StepPillActive")
            self.step3_pill.setObjectName("StepPill")
            self.guidance_stack.setCurrentIndex(0)
        elif state == PairState.PAIRED:
            peer_name = info.get("peer_name") or (self.engine.peer_name if self.engine else "对端电脑")
            chunk = info.get("chunk_size") or (self.engine.chunk_size if self.engine else 1024)
            window = info.get("window_size") or (self.engine.window_size if self.engine else 8)
            self.pair_btn.setText("断开配对")
            self.pair_btn.setObjectName("DangerButton")
            self.pair_btn.setIcon(make_icon("close", size=14, color="#E11D48", stroke=2.1))
            self.pair_banner_lbl.setText(f"已与「{peer_name}」建立可靠直连通道")
            self.pair_chunk_chip.setText(f"分片 {chunk} B")
            self.pair_window_chip.setText(f"窗口 {window}")
            self.step1_pill.setObjectName("StepPillDone")
            self.step2_pill.setObjectName("StepPillDone")
            self.step3_pill.setObjectName("StepPillActive")
            self.guidance_stack.setCurrentIndex(1)

        self.pair_btn.setIconSize(QSize(15, 15))
        self.guidance_strip.setProperty("connected", paired)
        for w in (self.pair_btn, self.step1_pill, self.step2_pill, self.step3_pill, self.guidance_strip):
            self._repolish(w)

        self._refresh_telemetry_banner()
        self.drop_zone.set_paired_visual(paired)
        self.drop_hero_icon.setPixmap(render_drop_hero(active=paired, size=72))
        self.board_panel.set_paired(paired)

        if paired:
            self.drop_hint_lbl.setText("将文件或文件夹拖放到此处立即发送")
            self.drop_sub_lbl.setText("已建立双机直连 · 支持多文件连续发送 · 文件夹自动打包与解压还原")
        else:
            self.drop_hint_lbl.setText("将文件或文件夹拖放到此处")
            self.drop_sub_lbl.setText("可预先添加文件至待发队列 · 完成左侧双机配对后即可一键高速互传")

        self._update_queue_buttons()
        if not paired:
            self.cancel_btn.setEnabled(False)

    @staticmethod
    def _repolish(widget):
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    # =========================================================================
    # File Queue & Transfer Handling
    # =========================================================================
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
                is_dir = p.is_dir()
                size_text = "文件夹" if is_dir else format_size(p.stat().st_size)

                item = QListWidgetItem()
                item.setData(Qt.ItemDataRole.UserRole, str(p))
                item.setSizeHint(QSize(0, 58))
                self.queue_list.addItem(item)

                card = QueueItemWidget(p, size_text=size_text, is_dir=is_dir)
                card.removeRequested.connect(self._remove_single_path)
                self.queue_list.setItemWidget(item, card)
                added += 1
        if added:
            self._append_log(f"已加入待发送列表：{added} 项")
        self._update_queue_buttons()

    def _remove_single_path(self, target: Path):
        self.pending_paths = [p for p in self.pending_paths if p != target]
        for row in range(self.queue_list.count() - 1, -1, -1):
            it = self.queue_list.item(row)
            if it and Path(it.data(Qt.ItemDataRole.UserRole)) == target:
                self.queue_list.takeItem(row)
                break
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
        paired = bool(self.engine and self.engine.ready)
        self.queue_stack.setCurrentIndex(1 if count > 0 else 0)
        self.clear_list_btn.setEnabled(count > 0)
        self.send_btn.setEnabled(paired and count > 0)
        self.send_btn.setIcon(make_icon("send", size=14, color="#FFFFFF" if (paired and count > 0) else "#94A3B8", stroke=2.0))
        self.send_btn.setText(f"开始发送 ({count})" if count > 0 else "开始发送")
        self.send_btn.setToolTip("" if paired else "请先在左侧打开串口并完成双机配对")

        if count == 0:
            self.queue_summary_lbl.setText("0 项")
        else:
            file_bytes = sum(p.stat().st_size for p in self.pending_paths if p.is_file())
            folders = sum(1 for p in self.pending_paths if p.is_dir())
            extra = f" · 含 {folders} 个文件夹" if folders else f" · {format_size(file_bytes)}"
            self.queue_summary_lbl.setText(f"{count} 项{extra}")

    def _start_send(self):
        if not self.manager or not self.engine or not self.engine.ready:
            QMessageBox.warning(self, APP_NAME, "双方尚未配对连接，请先在左侧打开串口并完成配对。")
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

    def _set_state_chip(self, text: str, obj_name: str):
        self.transfer_state_chip.setText(text)
        if self.transfer_state_chip.objectName() != obj_name:
            self.transfer_state_chip.setObjectName(obj_name)
            self._repolish(self.transfer_state_chip)

    def _on_progress(self, p: TransferProgress):
        pct = round(p.percent)
        self.progress_bar.setValue(pct)
        self.percent_lbl.setText(f"{pct}%")

        active = p.state not in FINAL_STATES
        self.cancel_btn.setEnabled(active and bool(self.engine and self.engine.ready))
        self.nav_transfer.set_badge(f"{pct}%" if active else "", kind="cobalt")

        if p.state == AppState.COMPLETED:
            self._set_bar_kind("done")
            self._set_state_chip("✓ 已完成", "StateChipRecv")
            self.percent_lbl.setStyleSheet("font-size: 18px; font-weight: 700; color: #059669;")
        elif p.state in (AppState.FAILED, AppState.CANCELLED):
            self._set_bar_kind("error")
            self._set_state_chip(p.state.value, "StateChipError")
            self.percent_lbl.setStyleSheet("font-size: 18px; font-weight: 700; color: #E11D48;")
        else:
            self._set_bar_kind("active")
            if p.direction == "发送":
                self._set_state_chip(f"↑ {p.state.value}", "StateChipSend")
            else:
                self._set_state_chip(f"↓ {p.state.value}", "StateChipRecv")
            self.percent_lbl.setStyleSheet("font-size: 18px; font-weight: 700; color: #2563EB;")

        self.transfer_title_lbl.setText(p.name)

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
        self.progress_detail_lbl.setText("   ·   ".join(parts))

        key = (p.transfer_id, p.state.value)
        if p.state == AppState.COMPLETED and key not in self._completion_seen:
            self._completion_seen.add(key)
            if p.direction == "接收":
                self._append_log(f"接收完成并通过 SHA-256 校验：{p.name} -> {p.saved_path}")
                if self.manager and not self.manager.auto_accept and self.manager.session_auto_dir is None:
                    QMessageBox.information(
                        self,
                        "接收完成",
                        f"已接收并通过 SHA-256 完整性校验：\n{Path(p.saved_path).name}\n\n保存位置：\n{p.saved_path}",
                    )
            else:
                self._append_log(f"发送完成，对方已校验通过：{p.name}")

    # =========================================================================
    # Records & Receive Dir
    # =========================================================================
    def _on_record(self, rec: TransferRecord):
        row = self.record_table.rowCount()
        self.record_table.insertRow(row)

        dir_text = "↑ 发送" if rec.direction == "发送" else "↓ 接收"
        dir_item = QTableWidgetItem(dir_text)
        dir_item.setForeground(QColor("#2563EB" if rec.direction == "发送" else "#059669"))

        status_item = QTableWidgetItem(rec.status)
        if rec.status == AppState.COMPLETED.value:
            status_item.setForeground(QColor("#059669"))
        elif rec.status == AppState.FAILED.value:
            status_item.setForeground(QColor("#E11D48"))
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
        self._sync_records_meta()

    def _clear_records(self):
        self.record_table.setRowCount(0)
        self._sync_records_meta()

    def _sync_records_meta(self):
        cnt = self.record_table.rowCount()
        self.record_count_chip.setText(f"{cnt} 条")
        self.clear_records_btn.setEnabled(cnt > 0)
        self.record_stack.setCurrentIndex(1 if cnt > 0 else 0)
        self.nav_records.set_badge(str(cnt) if cnt > 0 else "", kind="default")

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

    # =========================================================================
    # Public Message Board
    # =========================================================================
    def _on_board_post_requested(self, text: str):
        try:
            self.board_manager.post_text(text)
        except Exception as exc:
            self._on_error(str(exc))

    def _on_board_delete_requested(self, msg_id: int):
        self.board_manager.delete_message(msg_id)

    def _on_board_clear_requested(self):
        self.board_manager.clear_board()

    def _on_board_added(self, msg: BoardMessage):
        self.board_panel.add_message(msg)
        if not msg.is_local:
            self._append_log(f"收到「{msg.sender}」的新留言（{len(msg.text)} 字）")
            if self._current_page != 1:
                self._board_unread += 1
        self._refresh_board_nav_badge()

    def _on_board_delivered(self, msg_id: int):
        self.board_panel.mark_delivered(msg_id)

    def _on_board_deleted(self, msg_id: int, is_local: bool):
        self.board_panel.remove_message(msg_id)
        if not is_local:
            self._append_log("对方删除了一条公共留言")
        self._refresh_board_nav_badge()

    def _on_board_cleared(self, is_local: bool, by: str):
        self.board_panel.clear_messages()
        self._board_unread = 0
        self._refresh_board_nav_badge()
        if not is_local:
            self._append_log(f"「{by}」已清空公共留言板")

    def _on_board_error(self, msg_id: int, reason: str):
        self.board_panel.mark_failed(msg_id, reason)
        self._append_log(f"留言发送失败：{reason}")

    # =========================================================================
    # GitHub Update Checker & In-App Auto-Updater
    # =========================================================================
    def _check_updates(self):
        if self._checking_update:
            return
        self._checking_update = True
        self.check_update_btn.setEnabled(False)
        self.check_update_btn.setText("正在检查…")
        self._append_log("正在向 GitHub 查询最新版本…")

        def worker():
            res = check_for_updates(current_version=__version__)
            self.bridge.update_checked.emit(res)

        threading.Thread(target=worker, name="UpdateCheck", daemon=True).start()

    def _on_update_checked(self, result: UpdateCheckResult):
        self._checking_update = False
        self.check_update_btn.setEnabled(True)

        if result.status == UpdateStatus.UPDATE_AVAILABLE:
            self.check_update_btn.setObjectName("UpdatePillHot")
            self.check_update_btn.setIcon(make_icon("update", size=14, color="#1D4ED8", stroke=2.1))
            self.check_update_btn.setText(f"新版本 v{result.latest_version}")
            self._append_log(f"发现新版本 v{result.latest_version}（当前 v{result.current_version}）")
        else:
            self.check_update_btn.setObjectName("UpdatePill")
            self.check_update_btn.setIcon(make_icon("update", size=14, color="#475569", stroke=2.0))
            self.check_update_btn.setText("检查更新")
            if result.status == UpdateStatus.UP_TO_DATE:
                self._append_log(f"当前已是最新版本 v{result.current_version}")
            elif result.status == UpdateStatus.AHEAD_OF_REMOTE:
                self._append_log(f"本地版本 v{result.current_version} 高于 GitHub 最新版本 v{result.latest_version}")
            else:
                self._append_log(f"检查更新失败：{result.error.splitlines()[0]}")
        self._repolish(self.check_update_btn)

        dlg = UpdateDialog(
            result,
            allow_auto_install=can_auto_install(result),
            app_dir=current_app_dir(),
            exe_name=current_exe_name(),
            is_busy_transfer=bool(self.manager and self.manager.is_busy()),
            parent=self,
        )
        dlg.retryRequested.connect(self._check_updates)
        dlg.installReady.connect(self._apply_update_and_restart)
        dlg.exec()

    def _apply_update_and_restart(self, script_path: str):
        self._append_log("更新包已准备完成，正在退出旧版本并自动替换为新版…")
        try:
            self._save_device_name()
            self._close_port()
            self.settings.save()
            launch_updater_script(Path(script_path))
        except Exception as exc:
            self._on_error(f"启动更新脚本失败：{exc}")
            return
        app = QApplication.instance()
        if app is not None:
            app.quit()

    # =========================================================================
    # Logs & Lifecycle
    # =========================================================================
    def _copy_logs(self):
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.log_edit.toPlainText())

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
