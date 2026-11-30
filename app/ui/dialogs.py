from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from app.models import IncomingFileOffer, IncomingPairRequest
from app.ui.styles import app_icon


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
        self.remaining = int(timeout_sec)
        self.setWindowTitle("收到串口连接请求")
        self.setWindowIcon(app_icon())
        self.setModal(True)
        self.setMinimumWidth(420)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(24, 22, 24, 20)

        head = QHBoxLayout()
        head.setSpacing(12)
        badge = QLabel("⇄")
        badge.setObjectName("DialogBadgeBlue")
        badge.setFixedSize(40, 40)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(badge)

        head_text = QVBoxLayout()
        head_text.setSpacing(2)
        title = QLabel("收到串口配对连接请求")
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: #0F172A;")
        sub = QLabel("另一台电脑正请求与本机建立一对一文件传输连接")
        sub.setStyleSheet("font-size: 12px; color: #64748B;")
        head_text.addWidget(title)
        head_text.addWidget(sub)
        head.addLayout(head_text, 1)
        layout.addLayout(head)

        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 14, 16, 14)
        card_layout.setSpacing(6)

        peer_lbl = QLabel(f"发起电脑：{req.peer_name}")
        peer_lbl.setStyleSheet("font-size: 14px; font-weight: 700; color: #0F172A;")
        card_layout.addWidget(peer_lbl)

        hint = QLabel("同意连接后，双方均可随时选择文件或文件夹发送给对方。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #475569; font-size: 12px;")
        card_layout.addWidget(hint)
        layout.addWidget(card)

        self.countdown_lbl = QLabel(f"将在 {self.remaining} 秒后自动超时拒绝")
        self.countdown_lbl.setStyleSheet("color: #64748B; font-size: 12px;")
        self.countdown_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.countdown_lbl)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        btns.addStretch()
        self.reject_btn = QPushButton("拒绝连接")
        self.reject_btn.setObjectName("DangerButton")
        self.accept_btn = QPushButton("同意连接")
        self.accept_btn.setObjectName("PrimaryButton")
        self.accept_btn.setMinimumWidth(110)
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
        self.countdown_lbl.setText(f"将在 {self.remaining} 秒后自动超时拒绝")

    def closeEvent(self, event):
        self._timer.stop()
        super().closeEvent(event)


class IncomingFileDialog(QDialog):
    """类蓝牙文件接收确认弹窗：展示文件/文件夹信息并支持选择保存位置与连传免确认。"""

    def __init__(self, offer: IncomingFileOffer, default_dir: str, timeout_sec: int = 60, parent=None):
        super().__init__(parent)
        self.offer = offer
        self.remaining = int(timeout_sec)
        self.setWindowTitle("收到文件传输请求")
        self.setWindowIcon(app_icon())
        self.setModal(True)
        self.setMinimumWidth(500)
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
        head.setSpacing(12)
        badge = QLabel("↓")
        badge.setObjectName("DialogBadgeGreen")
        badge.setFixedSize(40, 40)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(badge)

        head_text = QVBoxLayout()
        head_text.setSpacing(2)
        title = QLabel(f"「{offer.sender_name}」向您发送{kind_text}")
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: #0F172A;")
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
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 14, 16, 14)
        card_layout.setSpacing(6)

        name_lbl = QLabel(f"{kind_text}名称：{display_name}")
        name_lbl.setWordWrap(True)
        name_lbl.setStyleSheet("font-size: 14px; font-weight: 700; color: #0F172A;")
        size_note = "压缩传输大小" if is_folder else "文件大小"
        size_lbl = QLabel(f"{size_note}：{format_size(offer.size)}（{offer.size:,} 字节）")
        size_lbl.setStyleSheet("color: #475569;")
        hash_lbl = QLabel(f"校验指纹：{offer.sha256[:16]}…{offer.sha256[-8:]}")
        hash_lbl.setStyleSheet("color: #64748B; font-size: 12px;")

        card_layout.addWidget(name_lbl)
        card_layout.addWidget(size_lbl)
        card_layout.addWidget(hash_lbl)
        layout.addWidget(card)

        dir_label = QLabel("保存到本地目录：")
        dir_label.setStyleSheet("font-weight: 600; color: #0F172A;")
        layout.addWidget(dir_label)

        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)
        self.dir_edit = QLineEdit(str(default_dir))
        browse_btn = QPushButton("选择目录…")
        browse_btn.clicked.connect(self._browse_dir)
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(browse_btn)
        layout.addLayout(dir_row)

        self.session_auto_chk = QCheckBox("本次连接期间自动接收后续文件到此目录（多文件连传免重复确认）")
        self.set_default_chk = QCheckBox("同时将该目录设为长期默认保存位置")
        layout.addWidget(self.session_auto_chk)
        layout.addWidget(self.set_default_chk)

        self.countdown_lbl = QLabel(f"请在 {self.remaining} 秒内确认是否接收")
        self.countdown_lbl.setStyleSheet("color: #64748B; font-size: 12px;")
        layout.addWidget(self.countdown_lbl)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        btns.addStretch()
        self.reject_btn = QPushButton("拒绝接收")
        self.reject_btn.setObjectName("DangerButton")
        self.accept_btn = QPushButton("接受并保存")
        self.accept_btn.setObjectName("SuccessButton")
        self.accept_btn.setMinimumWidth(115)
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
        self.countdown_lbl.setText(f"请在 {self.remaining} 秒内确认是否接收")

    def closeEvent(self, event):
        self._timer.stop()
        super().closeEvent(event)
