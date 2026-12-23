from pathlib import Path
import os
import shutil
import tempfile
import threading

from PyQt6.QtCore import QObject, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from app import GITHUB_REPO_URL
from app.models import IncomingFileOffer, IncomingPairRequest
from app.ui.icons import make_icon, render_dialog_badge, render_file_type_badge
from app.ui.styles import app_icon
from app.updater import (
    UpdateCheckResult,
    UpdateStatus,
    download_update_file,
    stage_update_package,
    write_updater_script,
)


def format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    if size < 1024 * 1024 * 1024:
        return f"{size / (1024 * 1024):.2f} MB"
    return f"{size / (1024 * 1024 * 1024):.2f} GB"


class PairRequestDialog(QDialog):
    """类蓝牙连接确认弹窗：收到对端连接请求时弹出，直接确认是否同意连接。"""

    def __init__(self, req: IncomingPairRequest, timeout_sec: int = 30, parent=None):
        super().__init__(parent)
        self.req = req
        self._total_sec = max(1, int(timeout_sec))
        self.remaining = self._total_sec
        self.setWindowTitle("收到串口连接请求")
        self.setWindowIcon(app_icon())
        self.setModal(True)
        self.setMinimumWidth(440)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

        layout = QVBoxLayout(self)
        layout.setSpacing(15)
        layout.setContentsMargins(24, 22, 24, 20)

        head = QHBoxLayout()
        head.setSpacing(13)
        badge = QLabel()
        badge.setFixedSize(46, 46)
        badge.setPixmap(render_dialog_badge("pair", size=46))
        head.addWidget(badge)

        head_text = QVBoxLayout()
        head_text.setSpacing(2)
        title = QLabel("收到串口配对请求")
        title.setStyleSheet("font-size: 16.5px; font-weight: 700; color: #0F172A;")
        sub = QLabel("另一台电脑请求与本机建立一对一文件传输与留言连接")
        sub.setStyleSheet("font-size: 12px; color: #64748B;")
        head_text.addWidget(title)
        head_text.addWidget(sub)
        head.addLayout(head_text, 1)
        layout.addLayout(head)

        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 14, 16, 14)
        card_layout.setSpacing(8)

        peer_row = QHBoxLayout()
        peer_row.setSpacing(8)
        peer_k = QLabel("发起设备")
        peer_k.setStyleSheet("color: #64748B; font-size: 12px; font-weight: 600;")
        peer_v = QLabel(req.peer_name)
        peer_v.setStyleSheet("font-size: 15px; font-weight: 700; color: #0F172A;")
        tag = QLabel("RS-232 直连")
        tag.setStyleSheet(
            "background-color: #EFF6FF; color: #1D4ED8; border: 1px solid #BFDBFE; "
            "border-radius: 9px; padding: 2px 9px; font-size: 11px; font-weight: 700;"
        )
        peer_row.addWidget(peer_k)
        peer_row.addWidget(peer_v)
        peer_row.addStretch()
        peer_row.addWidget(tag)
        card_layout.addLayout(peer_row)

        hint = QLabel("同意连接后，双方均可随时双向收发文件、文件夹与公共留言板文本。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #475569; font-size: 12.5px;")
        card_layout.addWidget(hint)
        layout.addWidget(card)

        cd_box = QVBoxLayout()
        cd_box.setSpacing(5)
        self.countdown_bar = QProgressBar()
        self.countdown_bar.setObjectName("CountdownBar")
        self.countdown_bar.setFixedHeight(4)
        self.countdown_bar.setRange(0, self._total_sec)
        self.countdown_bar.setValue(self.remaining)
        self.countdown_lbl = QLabel(f"将在 {self.remaining} 秒后自动超时拒绝")
        self.countdown_lbl.setStyleSheet("color: #64748B; font-size: 12px;")
        self.countdown_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cd_box.addWidget(self.countdown_bar)
        cd_box.addWidget(self.countdown_lbl)
        layout.addLayout(cd_box)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        btns.addStretch()
        self.reject_btn = QPushButton("拒绝连接")
        self.reject_btn.setObjectName("DangerButton")
        self.reject_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.accept_btn = QPushButton("同意连接")
        self.accept_btn.setObjectName("PrimaryButton")
        self.accept_btn.setIcon(make_icon("check", size=14, color="#FFFFFF", stroke=2.2))
        self.accept_btn.setIconSize(QSize(14, 14))
        self.accept_btn.setMinimumWidth(116)
        self.accept_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.accept_btn.setDefault(True)

        self.reject_btn.clicked.connect(self.reject)
        self.accept_btn.clicked.connect(self.accept)
        btns.addWidget(self.reject_btn)
        btns.addWidget(self.accept_btn)
        layout.addLayout(btns)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start(1000)

    def _on_tick(self):
        self.remaining -= 1
        if self.remaining <= 0:
            self._timer.stop()
            self.reject()
            return
        self.countdown_bar.setValue(self.remaining)
        self.countdown_lbl.setText(f"将在 {self.remaining} 秒后自动超时拒绝")

    def closeEvent(self, event):
        self._timer.stop()
        super().closeEvent(event)


class IncomingFileDialog(QDialog):
    """类蓝牙文件接收确认弹窗：展示文件/文件夹信息并支持选择保存位置与连传免确认。"""

    def __init__(self, offer: IncomingFileOffer, default_dir: str, timeout_sec: int = 60, parent=None):
        super().__init__(parent)
        self.offer = offer
        self._total_sec = max(1, int(timeout_sec))
        self.remaining = self._total_sec
        self.setWindowTitle("收到文件传输请求")
        self.setWindowIcon(app_icon())
        self.setModal(True)
        self.setMinimumWidth(520)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(24, 22, 24, 20)

        is_folder = offer.is_dir_zip
        display_name = (
            offer.name[:-4] if is_folder and offer.name.lower().endswith(".zip") else offer.name
        )
        kind_text = "文件夹" if is_folder else "文件"

        head = QHBoxLayout()
        head.setSpacing(13)
        badge = QLabel()
        badge.setFixedSize(46, 46)
        badge.setPixmap(render_dialog_badge("receive", size=46))
        head.addWidget(badge)

        head_text = QVBoxLayout()
        head_text.setSpacing(2)
        title = QLabel(f"「{offer.sender_name}」向您发送{kind_text}")
        title.setStyleSheet("font-size: 16.5px; font-weight: 700; color: #0F172A;")
        sub = QLabel(
            "接收并完成 SHA-256 校验后将自动解压还原为文件夹"
            if is_folder
            else "接收完成后将自动进行全文件 SHA-256 完整性校验"
        )
        sub.setStyleSheet("font-size: 12px; color: #64748B;")
        head_text.addWidget(title)
        head_text.addWidget(sub)
        head.addLayout(head_text, 1)
        layout.addLayout(head)

        card = QFrame()
        card.setObjectName("Card")
        card_row = QHBoxLayout(card)
        card_row.setContentsMargins(15, 14, 15, 14)
        card_row.setSpacing(12)

        type_ic = QLabel()
        type_ic.setFixedSize(40, 40)
        type_ic.setPixmap(render_file_type_badge(is_folder, size=40))
        card_row.addWidget(type_ic, 0, Qt.AlignmentFlag.AlignTop)

        meta_col = QVBoxLayout()
        meta_col.setSpacing(6)

        name_lbl = QLabel(display_name)
        name_lbl.setWordWrap(True)
        name_lbl.setStyleSheet("font-size: 14.5px; font-weight: 700; color: #0F172A;")
        meta_col.addWidget(name_lbl)

        chips = QHBoxLayout()
        chips.setSpacing(6)
        size_note = "压缩包" if is_folder else "大小"
        size_chip = QLabel(f"{size_note} {format_size(offer.size)}")
        size_chip.setObjectName("SizePill")
        bytes_chip = QLabel(f"{offer.size:,} 字节")
        bytes_chip.setStyleSheet("color: #64748B; font-size: 11.5px;")
        chips.addWidget(size_chip)
        chips.addWidget(bytes_chip)
        chips.addStretch()
        meta_col.addLayout(chips)

        hash_lbl = QLabel(f"SHA-256：{offer.sha256[:16]}…{offer.sha256[-8:]}")
        hash_lbl.setStyleSheet("color: #94A3B8; font-size: 11.5px; font-family: 'Consolas', monospace;")
        meta_col.addWidget(hash_lbl)
        card_row.addLayout(meta_col, 1)
        layout.addWidget(card)

        dir_block = QVBoxLayout()
        dir_block.setSpacing(6)
        dir_label = QLabel("保存到本地目录")
        dir_label.setStyleSheet("font-weight: 700; font-size: 12.5px; color: #334155;")
        dir_block.addWidget(dir_label)

        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)
        self.dir_edit = QLineEdit(str(default_dir))
        browse_btn = QPushButton("选择目录…")
        browse_btn.setIcon(make_icon("folder_open", size=14, color="#334155", stroke=1.9))
        browse_btn.setIconSize(QSize(14, 14))
        browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        browse_btn.clicked.connect(self._browse_dir)
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(browse_btn)
        dir_block.addLayout(dir_row)
        layout.addLayout(dir_block)

        chk_box = QVBoxLayout()
        chk_box.setSpacing(7)
        self.session_auto_chk = QCheckBox("本次连接期间自动接收后续文件到此目录（多文件连传免重复确认）")
        self.set_default_chk = QCheckBox("同时将该目录设为长期默认保存位置")
        chk_box.addWidget(self.session_auto_chk)
        chk_box.addWidget(self.set_default_chk)
        layout.addLayout(chk_box)

        cd_box = QVBoxLayout()
        cd_box.setSpacing(5)
        self.countdown_bar = QProgressBar()
        self.countdown_bar.setObjectName("CountdownBarGreen")
        self.countdown_bar.setFixedHeight(4)
        self.countdown_bar.setRange(0, self._total_sec)
        self.countdown_bar.setValue(self.remaining)
        self.countdown_lbl = QLabel(f"请在 {self.remaining} 秒内确认是否接收")
        self.countdown_lbl.setStyleSheet("color: #64748B; font-size: 12px;")
        cd_box.addWidget(self.countdown_bar)
        cd_box.addWidget(self.countdown_lbl)
        layout.addLayout(cd_box)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        btns.addStretch()
        self.reject_btn = QPushButton("拒绝接收")
        self.reject_btn.setObjectName("DangerButton")
        self.reject_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.accept_btn = QPushButton("接受并保存")
        self.accept_btn.setObjectName("SuccessButton")
        self.accept_btn.setIcon(make_icon("download", size=14, color="#FFFFFF", stroke=2.1))
        self.accept_btn.setIconSize(QSize(14, 14))
        self.accept_btn.setMinimumWidth(122)
        self.accept_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.accept_btn.setDefault(True)

        self.reject_btn.clicked.connect(self.reject)
        self.accept_btn.clicked.connect(self.accept)
        btns.addWidget(self.reject_btn)
        btns.addWidget(self.accept_btn)
        layout.addLayout(btns)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start(1000)

    @property
    def selected_dir(self) -> str:
        text = self.dir_edit.text().strip()
        return text or str(Path.home() / "Documents" / "SerialDrop_Receive")

    @property
    def save_as_default(self) -> bool:
        return self.set_default_chk.isChecked()

    @property
    def accept_all_in_session(self) -> bool:
        return self.session_auto_chk.isChecked()

    def _browse_dir(self):
        chosen = QFileDialog.getExistingDirectory(self, "选择文件保存目录", self.selected_dir)
        if chosen:
            self.dir_edit.setText(chosen)

    def _on_tick(self):
        self.remaining -= 1
        if self.remaining <= 0:
            self._timer.stop()
            self.reject()
            return
        self.countdown_bar.setValue(self.remaining)
        self.countdown_lbl.setText(f"请在 {self.remaining} 秒内确认是否接收")

    def closeEvent(self, event):
        self._timer.stop()
        super().closeEvent(event)


class _UpdateBridge(QObject):
    progress = pyqtSignal(int, int)
    stage = pyqtSignal(str)
    ready = pyqtSignal(str)
    failed = pyqtSignal(str)


class UpdateDialog(QDialog):
    """GitHub 检查更新结果弹窗：支持一键应用内下载并原地自动替换旧版重启。"""

    retryRequested = pyqtSignal()
    installReady = pyqtSignal(str)

    def __init__(
        self,
        result: UpdateCheckResult,
        allow_auto_install: bool = False,
        app_dir: Path | None = None,
        exe_name: str = "SerialDrop.exe",
        is_busy_transfer: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.result = result
        self.allow_auto_install = bool(allow_auto_install)
        self.app_dir = Path(app_dir) if app_dir else Path.cwd()
        self.exe_name = exe_name
        self.is_busy_transfer = bool(is_busy_transfer)
        self._downloading = False
        self._cancel_event: threading.Event | None = None
        self._work_dir: Path | None = None
        self._bridge = _UpdateBridge(self)
        self._bridge.progress.connect(self._on_dl_progress)
        self._bridge.stage.connect(self._on_dl_stage)
        self._bridge.ready.connect(self._on_dl_ready)
        self._bridge.failed.connect(self._on_dl_failed)

        self.setWindowTitle("检查更新")
        self.setWindowIcon(app_icon())
        self.setModal(True)
        self.setMinimumWidth(510)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(24, 22, 24, 20)

        source_map = {
            "release": "GitHub Release",
            "tag": "GitHub Tag",
            "main": "GitHub main 分支",
        }
        src_label = source_map.get(result.source, "GitHub 仓库")
        target_url = result.page_url or GITHUB_REPO_URL

        head = QHBoxLayout()
        head.setSpacing(13)
        badge = QLabel()
        badge.setFixedSize(46, 46)

        head_text = QVBoxLayout()
        head_text.setSpacing(2)
        title = QLabel()
        title.setStyleSheet("font-size: 16.5px; font-weight: 700; color: #0F172A;")
        sub = QLabel()
        sub.setStyleSheet("font-size: 12px; color: #64748B;")

        if result.status == UpdateStatus.UPDATE_AVAILABLE:
            badge.setPixmap(render_dialog_badge("update", size=46))
            title.setText(f"发现新版本 v{result.latest_version}")
            sub.setText(f"检测来源：{src_label}")
        elif result.status == UpdateStatus.UP_TO_DATE:
            badge.setPixmap(render_dialog_badge("ok", size=46))
            title.setText("当前已是最新版本")
            sub.setText(f"检测来源：{src_label}")
        elif result.status == UpdateStatus.AHEAD_OF_REMOTE:
            badge.setPixmap(render_dialog_badge("info", size=46))
            title.setText("本地版本高于远端版本")
            sub.setText(f"检测来源：{src_label}")
        else:
            badge.setPixmap(render_dialog_badge("warn", size=46))
            title.setText("无法完成更新检查")
            sub.setText("请检查网络连接或稍后重试")

        head_text.addWidget(title)
        head_text.addWidget(sub)
        head.addWidget(badge)
        head.addLayout(head_text, 1)
        layout.addLayout(head)

        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 14, 16, 14)
        card_layout.setSpacing(8)

        if result.status == UpdateStatus.ERROR:
            err_lbl = QLabel(result.error or "未知网络错误")
            err_lbl.setWordWrap(True)
            err_lbl.setStyleSheet("color: #334155; font-size: 13px;")
            card_layout.addWidget(err_lbl)
        else:
            ver_row = QHBoxLayout()
            ver_row.setSpacing(8)
            cur_chip = QLabel(f"当前 v{result.current_version}")
            cur_chip.setObjectName("CountChip")
            ver_row.addWidget(cur_chip)

            if result.latest_version:
                arr = QLabel("→")
                arr.setStyleSheet("color: #94A3B8; font-weight: 700;")
                ver_row.addWidget(arr)
                new_chip = QLabel(f"最新 v{result.latest_version}")
                if result.status == UpdateStatus.UPDATE_AVAILABLE:
                    new_chip.setStyleSheet(
                        "background-color: #DBEAFE; color: #1D4ED8; border-radius: 9px; "
                        "padding: 2px 10px; font-size: 12px; font-weight: 700;"
                    )
                else:
                    new_chip.setObjectName("CountChip")
                ver_row.addWidget(new_chip)

            ver_row.addStretch()
            if result.published_at:
                pub_lbl = QLabel(f"发布于 {result.published_at}")
                pub_lbl.setStyleSheet("color: #94A3B8; font-size: 11.5px;")
                ver_row.addWidget(pub_lbl)
            card_layout.addLayout(ver_row)

            if result.status == UpdateStatus.UPDATE_AVAILABLE:
                if self.allow_auto_install:
                    tip_text = f"点击「一键下载并更新」将自动替换当前目录（{self.app_dir}）中的旧版程序并重启，用户配置不会丢失。"
                elif result.download_url:
                    tip_text = "当前为源码运行模式，可点击前往浏览器下载最新安装包（或使用 git pull 更新源码）。"
                else:
                    tip_text = "该版本暂未上传安装包附件，可前往 GitHub 仓库页面查看或获取源码。"
                tip = QLabel(tip_text)
                tip.setWordWrap(True)
                tip.setStyleSheet("color: #475569; font-size: 12.5px;")
                card_layout.addWidget(tip)
            elif result.status == UpdateStatus.AHEAD_OF_REMOTE:
                tip = QLabel("您当前运行的本地版本尚未推送或发布到 GitHub 仓库。")
                tip.setWordWrap(True)
                tip.setStyleSheet("color: #475569; font-size: 12.5px;")
                card_layout.addWidget(tip)
            elif result.status == UpdateStatus.UP_TO_DATE:
                tip = QLabel("您正在使用最新发布的版本，无需更新。")
                tip.setStyleSheet("color: #475569; font-size: 12.5px;")
                card_layout.addWidget(tip)

        layout.addWidget(card)

        if result.status == UpdateStatus.UPDATE_AVAILABLE and result.release_notes:
            notes_lbl = QLabel("更新日志")
            notes_lbl.setStyleSheet("font-weight: 700; font-size: 12.5px; color: #334155;")
            layout.addWidget(notes_lbl)

            notes_box = QPlainTextEdit()
            notes_box.setObjectName("ReleaseNotesBox")
            notes_box.setReadOnly(True)
            notes_box.setFixedHeight(124)
            notes_box.setPlainText(result.release_notes)
            layout.addWidget(notes_box)

        # 应用内下载进度区（仅点击「一键下载并更新」后展开）
        self.dl_panel = QFrame()
        self.dl_panel.setObjectName("SubtlePanel")
        dl_layout = QVBoxLayout(self.dl_panel)
        dl_layout.setContentsMargins(14, 11, 14, 11)
        dl_layout.setSpacing(7)
        self.dl_status_lbl = QLabel("准备下载更新包…")
        self.dl_status_lbl.setWordWrap(True)
        self.dl_status_lbl.setStyleSheet("color: #334155; font-size: 12px; font-weight: 600;")
        self.dl_bar = QProgressBar()
        self.dl_bar.setFixedHeight(8)
        self.dl_bar.setRange(0, 100)
        self.dl_bar.setValue(0)
        dl_layout.addWidget(self.dl_status_lbl)
        dl_layout.addWidget(self.dl_bar)
        self.dl_panel.setVisible(False)
        layout.addWidget(self.dl_panel)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        btns.addStretch()

        self.later_btn = None
        self.page_btn = None
        self.install_btn = None
        self.cancel_dl_btn = None

        if result.status == UpdateStatus.UPDATE_AVAILABLE:
            self.later_btn = QPushButton("稍后提醒")
            self.later_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.later_btn.clicked.connect(self.reject)
            self.page_btn = QPushButton("前往发布页面")
            self.page_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.page_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(target_url)))
            btns.addWidget(self.later_btn)
            btns.addWidget(self.page_btn)

            if self.allow_auto_install:
                self.cancel_dl_btn = QPushButton("取消下载")
                self.cancel_dl_btn.setObjectName("DangerButton")
                self.cancel_dl_btn.setVisible(False)
                self.cancel_dl_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                self.cancel_dl_btn.clicked.connect(self._cancel_download)
                btns.addWidget(self.cancel_dl_btn)

                self.install_btn = QPushButton("一键下载并更新")
                self.install_btn.setObjectName("PrimaryButton")
                self.install_btn.setIcon(make_icon("download", size=14, color="#FFFFFF", stroke=2.1))
                self.install_btn.setIconSize(QSize(14, 14))
                self.install_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                self.install_btn.setDefault(True)
                self.install_btn.clicked.connect(self._start_auto_update)
                btns.addWidget(self.install_btn)
            elif result.download_url:
                dl_btn = QPushButton(f"浏览器下载 {result.asset_name}" if result.asset_name else "浏览器下载")
                dl_btn.setObjectName("PrimaryButton")
                dl_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                dl_btn.setDefault(True)
                dl_btn.clicked.connect(lambda: (QDesktopServices.openUrl(QUrl(result.download_url)), self.accept()))
                btns.addWidget(dl_btn)
            else:
                self.page_btn.setObjectName("PrimaryButton")
                self.page_btn.setDefault(True)
        elif result.status == UpdateStatus.ERROR:
            open_btn = QPushButton("手动打开 GitHub")
            open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(target_url)))
            retry_btn = QPushButton("重试检查")
            retry_btn.setObjectName("PrimaryButton")
            retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            retry_btn.clicked.connect(self._on_retry)
            close_btn = QPushButton("关闭")
            close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            close_btn.clicked.connect(self.reject)
            btns.addWidget(open_btn)
            btns.addWidget(close_btn)
            btns.addWidget(retry_btn)
        else:
            open_btn = QPushButton("访问 GitHub 仓库")
            open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(target_url)))
            ok_btn = QPushButton("知道了")
            ok_btn.setObjectName("PrimaryButton")
            ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            ok_btn.setDefault(True)
            ok_btn.clicked.connect(self.accept)
            btns.addWidget(open_btn)
            btns.addWidget(ok_btn)

        layout.addLayout(btns)

    def _start_auto_update(self):
        if self._downloading:
            return
        if self.is_busy_transfer:
            ans = QMessageBox.question(
                self,
                "确认中断当前传输",
                "当前有文件正在传输，下载完成后更新重启将中断传输（保留断点），是否继续？",
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

        self._downloading = True
        self._cancel_event = threading.Event()
        self.dl_panel.setVisible(True)
        self.dl_bar.setRange(0, 100)
        self.dl_bar.setValue(0)
        self.dl_status_lbl.setStyleSheet("color: #334155; font-size: 12px; font-weight: 600;")
        self.dl_status_lbl.setText(f"正在连接并下载 {self.result.asset_name or '更新包'}…")

        if self.later_btn:
            self.later_btn.setVisible(False)
        if self.page_btn:
            self.page_btn.setEnabled(False)
        if self.install_btn:
            self.install_btn.setEnabled(False)
            self.install_btn.setText("正在下载…")
        if self.cancel_dl_btn:
            self.cancel_dl_btn.setVisible(True)
            self.cancel_dl_btn.setEnabled(True)

        work_dir = Path(tempfile.mkdtemp(prefix="serialdrop_update_"))
        self._work_dir = work_dir
        filename = self.result.asset_name or Path(self.result.download_url.split("?", 1)[0]).name or "update.zip"
        dest_file = work_dir / filename
        stage_dir = work_dir / "extracted"
        script_path = work_dir / "apply_update.ps1"
        cancel_ev = self._cancel_event
        url = self.result.download_url
        app_dir = self.app_dir
        old_exe = self.exe_name

        def worker():
            try:
                download_update_file(
                    url=url,
                    dest_path=dest_file,
                    on_progress=lambda d, t: self._bridge.progress.emit(d, t),
                    cancel_event=cancel_ev,
                )
                self._bridge.stage.emit("下载完成，正在解压并校验更新包…")
                new_app_dir, new_exe_name = stage_update_package(dest_file, stage_dir, expected_exe_name=old_exe)
                self._bridge.stage.emit("校验通过，正在准备替换旧版本并重启…")
                write_updater_script(
                    old_pid=os.getpid(),
                    app_dir=app_dir,
                    new_app_dir=new_app_dir,
                    old_exe_name=old_exe,
                    new_exe_name=new_exe_name,
                    cleanup_paths=[work_dir],
                    script_path=script_path,
                    relaunch=True,
                )
                self._bridge.ready.emit(str(script_path))
            except Exception as exc:
                self._bridge.failed.emit(str(exc))

        threading.Thread(target=worker, name="UpdateDownload", daemon=True).start()

    def _cancel_download(self):
        if self._cancel_event:
            self._cancel_event.set()
        if self.cancel_dl_btn:
            self.cancel_dl_btn.setEnabled(False)
        self.dl_status_lbl.setText("正在取消下载…")

    def _on_dl_progress(self, downloaded: int, total: int):
        if total > 0:
            pct = min(100, round(downloaded * 100 / total))
            self.dl_bar.setRange(0, 100)
            self.dl_bar.setValue(pct)
            self.dl_status_lbl.setText(f"正在下载更新包：{format_size(downloaded)} / {format_size(total)}（{pct}%）")
        else:
            self.dl_bar.setRange(0, 0)
            self.dl_status_lbl.setText(f"正在下载更新包：{format_size(downloaded)}")

    def _on_dl_stage(self, text: str):
        self.dl_bar.setRange(0, 0)
        self.dl_status_lbl.setText(text)

    def _on_dl_ready(self, script_path: str):
        self._downloading = False
        self.dl_bar.setRange(0, 100)
        self.dl_bar.setValue(100)
        self.dl_status_lbl.setText("准备就绪，软件即将自动关闭并完成更新重启…")
        self.accept()
        self.installReady.emit(script_path)

    def _on_dl_failed(self, reason: str):
        self._downloading = False
        if self._work_dir and self._work_dir.exists():
            shutil.rmtree(self._work_dir, ignore_errors=True)
            self._work_dir = None
        self.dl_bar.setRange(0, 100)
        self.dl_bar.setValue(0)
        self.dl_status_lbl.setStyleSheet("color: #E11D48; font-size: 12px; font-weight: 600;")
        self.dl_status_lbl.setText(f"更新失败：{reason}")
        if self.later_btn:
            self.later_btn.setVisible(True)
        if self.page_btn:
            self.page_btn.setEnabled(True)
        if self.cancel_dl_btn:
            self.cancel_dl_btn.setVisible(False)
        if self.install_btn:
            self.install_btn.setEnabled(True)
            self.install_btn.setText("重试下载更新")

    def _on_retry(self):
        self.accept()
        self.retryRequested.emit()

    def closeEvent(self, event):
        if self._downloading and self._cancel_event:
            self._cancel_event.set()
        super().closeEvent(event)
