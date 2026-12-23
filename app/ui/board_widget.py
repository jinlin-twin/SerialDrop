from PyQt6.QtCore import QEvent, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.constants import MAX_BOARD_TEXT_BYTES
from app.models import BoardMessage
from app.ui.icons import make_icon, render_empty_state_art


class BoardMessageCard(QWidget):
    """单条留言卡片：左右轻微错落区分本机/对端，支持一键复制、划词选择与单条删除。"""

    deleteRequested = pyqtSignal(int)

    def __init__(self, msg: BoardMessage, parent=None):
        super().__init__(parent)
        self.msg = msg
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        outer = QHBoxLayout(self)
        if msg.is_local:
            outer.setContentsMargins(42, 0, 0, 0)
        else:
            outer.setContentsMargins(0, 0, 42, 0)
        outer.setSpacing(0)

        bubble = QFrame(self)
        bubble.setObjectName("BoardCardLocal" if msg.is_local else "BoardCardRemote")
        bubble.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        layout = QVBoxLayout(bubble)
        layout.setContentsMargins(14, 11, 14, 12)
        layout.setSpacing(7)

        head = QHBoxLayout()
        head.setSpacing(8)

        avatar = QLabel("本" if msg.is_local else "对", bubble)
        avatar.setObjectName("BoardAvatarLocal" if msg.is_local else "BoardAvatarRemote")
        avatar.setFixedSize(22, 22)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(avatar)

        prefix = "本机" if msg.is_local else "对方"
        sender_lbl = QLabel(f"{prefix} · {msg.sender}", bubble)
        sender_lbl.setObjectName("BoardSenderLocal" if msg.is_local else "BoardSenderRemote")
        head.addWidget(sender_lbl)

        time_lbl = QLabel(msg.timestamp, bubble)
        time_lbl.setStyleSheet("color: #94A3B8; font-size: 11.5px;")
        head.addWidget(time_lbl)

        self.state_lbl = QLabel("", bubble)
        self.state_lbl.setStyleSheet("font-size: 11px; color: #64748B;")
        head.addWidget(self.state_lbl)

        head.addStretch()

        self.copy_btn = QPushButton("复制", bubble)
        self.copy_btn.setObjectName("BoardActionBtn")
        self.copy_btn.setIcon(make_icon("copy", size=13, color="#64748B", stroke=1.9))
        self.copy_btn.setIconSize(QSize(13, 13))
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.clicked.connect(self._copy_text)
        head.addWidget(self.copy_btn)

        self.del_btn = QPushButton("删除", bubble)
        self.del_btn.setObjectName("BoardDeleteBtn")
        self.del_btn.setIcon(make_icon("trash", size=13, color="#94A3B8", stroke=1.9))
        self.del_btn.setIconSize(QSize(13, 13))
        self.del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.del_btn.clicked.connect(lambda: self.deleteRequested.emit(self.msg.msg_id))
        head.addWidget(self.del_btn)

        layout.addLayout(head)

        body_lbl = QLabel(msg.text, bubble)
        body_lbl.setWordWrap(True)
        body_lbl.setTextFormat(Qt.TextFormat.PlainText)
        body_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        body_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        body_lbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        body_lbl.customContextMenuRequested.connect(lambda pos, lbl=body_lbl: self._show_body_menu(lbl, pos))
        body_lbl.setStyleSheet("color: #0F172A; font-size: 13.5px; padding: 1px 0 0 30px;")
        layout.addWidget(body_lbl)

        outer.addWidget(bubble)
        self._refresh_state()

    def _show_body_menu(self, lbl: QLabel, pos):
        menu = QMenu(lbl)
        menu.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        selected = lbl.selectedText()
        act_copy_sel = menu.addAction("复制选中文本")
        act_copy_sel.setEnabled(bool(selected))
        act_copy_all = menu.addAction("复制整条留言")
        menu.addSeparator()
        act_sel_all = menu.addAction("全选内容")
        chosen = menu.exec(lbl.mapToGlobal(pos))
        if chosen is act_copy_sel and selected:
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(selected)
        elif chosen is act_copy_all:
            self._copy_text()
        elif chosen is act_sel_all:
            lbl.setSelection(0, len(lbl.text()))

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        if self.layout() is None:
            return super().heightForWidth(width)
        return self.layout().totalHeightForWidth(width)

    def sizeHint(self):
        hint = super().sizeHint()
        if self.layout() is not None and self.width() > 0:
            h = self.layout().totalHeightForWidth(self.width())
            if h > hint.height():
                hint.setHeight(h)
        return hint

    def _refresh_state(self):
        if not self.msg.is_local:
            self.state_lbl.setVisible(False)
            return
        self.state_lbl.setVisible(True)
        if self.msg.failed:
            self.state_lbl.setText("发送失败")
            self.state_lbl.setStyleSheet(
                "font-size: 11px; color: #BE123C; background-color: #FFE4E6; border-radius: 7px; padding: 1px 7px; font-weight: 700;"
            )
        elif self.msg.delivered:
            self.state_lbl.setText("✓ 已送达")
            self.state_lbl.setStyleSheet(
                "font-size: 11px; color: #047857; background-color: #D1FAE5; border-radius: 7px; padding: 1px 7px; font-weight: 700;"
            )
        else:
            self.state_lbl.setText("发送中…")
            self.state_lbl.setStyleSheet(
                "font-size: 11px; color: #1D4ED8; background-color: #DBEAFE; border-radius: 7px; padding: 1px 7px; font-weight: 600;"
            )

    def mark_delivered(self):
        self.msg.delivered = True
        self.msg.failed = False
        self._refresh_state()

    def mark_failed(self, reason: str = ""):
        self.msg.failed = True
        self.msg.delivered = False
        self._refresh_state()
        if reason:
            self.state_lbl.setToolTip(reason)

    def _copy_text(self):
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.msg.text)
        self.copy_btn.setText("已复制")
        self.copy_btn.setIcon(make_icon("check", size=13, color="#059669", stroke=2.2))
        QTimer.singleShot(1200, self._reset_copy_btn)

    def _reset_copy_btn(self):
        self.copy_btn.setText("复制")
        self.copy_btn.setIcon(make_icon("copy", size=13, color="#64748B", stroke=1.9))


class BoardPanel(QWidget):
    """公共留言板面板：支持双机实时文本互传、独立于文件通道、单条删除/清空、纯内存不落盘。"""

    postRequested = pyqtSignal(str)
    deleteRequested = pyqtSignal(int)
    clearRequested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("StagePage")
        self._cards: dict[int, BoardMessageCard] = {}
        self._paired = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        # 顶部信息与操作条
        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        self.meta_lbl = QLabel("共 0 条留言")
        self.meta_lbl.setObjectName("CountChip")
        self.meta_lbl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        ephemeral_chip = QLabel("仅内存保存 · 重启软件自动清空")
        ephemeral_chip.setObjectName("EphemeralChip")
        ephemeral_chip.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        self.clear_btn = QPushButton("清空留言板")
        self.clear_btn.setObjectName("DangerButton")
        self.clear_btn.setIcon(make_icon("trash", size=14, color="#E11D48", stroke=1.9))
        self.clear_btn.setIconSize(QSize(14, 14))
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.setEnabled(False)
        self.clear_btn.clicked.connect(self._on_clear_click)

        top_row.addWidget(self.meta_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        top_row.addWidget(ephemeral_chip, 0, Qt.AlignmentFlag.AlignVCenter)
        top_row.addStretch()
        top_row.addWidget(self.clear_btn)
        layout.addLayout(top_row)

        # 中部留言列表滚动区
        self.scroll = QScrollArea()
        self.scroll.setObjectName("BoardScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.list_container = QWidget()
        self.list_container.setObjectName("BoardListContainer")
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(14, 14, 14, 14)
        self.list_layout.setSpacing(10)
        self.list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.list_layout.setSizeConstraint(QVBoxLayout.SizeConstraint.SetMinAndMaxSize)

        self.empty_panel = QFrame()
        self.empty_panel.setStyleSheet("background: transparent; border: none;")
        empty_layout = QVBoxLayout(self.empty_panel)
        empty_layout.setContentsMargins(24, 52, 24, 48)
        empty_layout.setSpacing(8)

        empty_art = QLabel()
        empty_art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_art.setPixmap(render_empty_state_art("board", size=64))
        empty_title = QLabel("暂无留言")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_title.setStyleSheet("color: #334155; font-size: 15px; font-weight: 700;")
        empty_sub = QLabel("双机配对后可实时传递文本、链接、命令或备注，且不影响文件传输")
        empty_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_sub.setStyleSheet("color: #94A3B8; font-size: 12px;")
        empty_layout.addWidget(empty_art)
        empty_layout.addWidget(empty_title)
        empty_layout.addWidget(empty_sub)

        self.list_layout.addWidget(self.empty_panel)
        self.scroll.setWidget(self.list_container)
        layout.addWidget(self.scroll, 1)

        # 底部一体化输入区
        composer = QFrame()
        composer.setObjectName("ComposerCard")
        comp_layout = QVBoxLayout(composer)
        comp_layout.setContentsMargins(14, 10, 14, 10)
        comp_layout.setSpacing(8)

        self.input_edit = QPlainTextEdit()
        self.input_edit.setObjectName("ComposerEdit")
        self.input_edit.setFixedHeight(66)
        self.input_edit.setPlaceholderText("输入要发送给对方的文本、命令或链接（Ctrl+Enter 快捷发送，Enter 换行）…")
        self.input_edit.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.input_edit.customContextMenuRequested.connect(self._show_input_menu)
        self.input_edit.textChanged.connect(self._update_composer_state)
        self.input_edit.installEventFilter(self)
        comp_layout.addWidget(self.input_edit)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet("background-color: #EEF2F7;")
        comp_layout.addWidget(sep)

        foot = QHBoxLayout()
        foot.setSpacing(10)
        self.input_hint_lbl = QLabel("请先打开串口并完成双机配对后发送留言")
        self.input_hint_lbl.setStyleSheet("color: #64748B; font-size: 12px;")
        self.size_lbl = QLabel("0 B / 64 KB")
        self.size_lbl.setStyleSheet("color: #94A3B8; font-size: 12px;")

        self.send_btn = QPushButton("发送留言")
        self.send_btn.setObjectName("PrimaryButton")
        self.send_btn.setIcon(make_icon("send", size=14, color="#FFFFFF", stroke=2.0))
        self.send_btn.setIconSize(QSize(14, 14))
        self.send_btn.setMinimumWidth(108)
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.send_btn.clicked.connect(self._emit_post)

        foot.addWidget(self.input_hint_lbl, 1)
        foot.addWidget(self.size_lbl)
        foot.addWidget(self.send_btn)
        comp_layout.addLayout(foot)

        layout.addWidget(composer)
        self._update_composer_state()

    def eventFilter(self, obj, event):
        if obj is self.input_edit and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
                event.modifiers() & Qt.KeyboardModifier.ControlModifier
            ):
                if self.send_btn.isEnabled():
                    self._emit_post()
                return True
        return super().eventFilter(obj, event)

    def set_paired(self, paired: bool):
        self._paired = bool(paired)
        self._update_composer_state()

    def add_message(self, msg: BoardMessage):
        if msg.msg_id in self._cards:
            return
        card = BoardMessageCard(msg, parent=self.list_container)
        card.deleteRequested.connect(self.deleteRequested.emit)
        self._cards[msg.msg_id] = card
        self.list_layout.addWidget(card)
        self.empty_panel.setVisible(False)
        self._update_meta()
        QTimer.singleShot(20, self._scroll_to_bottom)

    def mark_delivered(self, msg_id: int):
        card = self._cards.get(msg_id)
        if card:
            card.mark_delivered()

    def mark_failed(self, msg_id: int, reason: str = ""):
        card = self._cards.get(msg_id)
        if card:
            card.mark_failed(reason)

    def remove_message(self, msg_id: int):
        card = self._cards.pop(msg_id, None)
        if card is not None:
            self.list_layout.removeWidget(card)
            card.deleteLater()
        self.empty_panel.setVisible(not self._cards)
        self._update_meta()

    def clear_messages(self):
        for card in self._cards.values():
            self.list_layout.removeWidget(card)
            card.deleteLater()
        self._cards.clear()
        self.empty_panel.setVisible(True)
        self._update_meta()

    def message_count(self) -> int:
        return len(self._cards)

    def _update_meta(self):
        count = len(self._cards)
        self.meta_lbl.setText(f"共 {count} 条留言")
        self.clear_btn.setEnabled(count > 0)

    def _update_composer_state(self):
        text = self.input_edit.toPlainText()
        byte_len = len(text.encode("utf-8"))
        over_limit = byte_len > MAX_BOARD_TEXT_BYTES
        self.size_lbl.setText(f"{byte_len} B / 64 KB" if byte_len < 1024 else f"{byte_len / 1024:.1f} KB / 64 KB")
        self.size_lbl.setStyleSheet(
            "color: #E11D48; font-size: 12px; font-weight: 700;" if over_limit else "color: #94A3B8; font-size: 12px;"
        )
        if not self._paired:
            self.input_hint_lbl.setText("完成左侧串口配对后即可互发文本留言（已有留言仍可复制或删除）")
            self.send_btn.setEnabled(False)
        elif over_limit:
            self.input_hint_lbl.setText("单条留言超过 64 KB，建议使用文件传输通道")
            self.send_btn.setEnabled(False)
        else:
            self.input_hint_lbl.setText("独立消息通道 · 可与文件传输同时进行 · Ctrl+Enter 发送")
            self.send_btn.setEnabled(bool(text.strip()))
        self.send_btn.setIcon(
            make_icon("send", size=14, color="#FFFFFF" if self.send_btn.isEnabled() else "#94A3B8", stroke=2.0)
        )

    def _show_input_menu(self, pos):
        ed = self.input_edit
        menu = QMenu(ed)
        menu.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        has_sel = ed.textCursor().hasSelection()
        has_text = bool(ed.toPlainText())
        act_undo = menu.addAction("撤销")
        act_undo.setEnabled(ed.document().isUndoAvailable())
        act_redo = menu.addAction("重做")
        act_redo.setEnabled(ed.document().isRedoAvailable())
        menu.addSeparator()
        act_cut = menu.addAction("剪切")
        act_cut.setEnabled(has_sel)
        act_copy = menu.addAction("复制")
        act_copy.setEnabled(has_sel)
        act_paste = menu.addAction("粘贴")
        act_paste.setEnabled(ed.canPaste())
        menu.addSeparator()
        act_sel_all = menu.addAction("全选")
        act_sel_all.setEnabled(has_text)
        act_clear = menu.addAction("清空输入")
        act_clear.setEnabled(has_text)

        chosen = menu.exec(ed.mapToGlobal(pos))
        if chosen is act_undo:
            ed.undo()
        elif chosen is act_redo:
            ed.redo()
        elif chosen is act_cut:
            ed.cut()
        elif chosen is act_copy:
            ed.copy()
        elif chosen is act_paste:
            ed.paste()
        elif chosen is act_sel_all:
            ed.selectAll()
        elif chosen is act_clear:
            ed.clear()

    def _emit_post(self):
        text = self.input_edit.toPlainText()
        if not text.strip():
            return
        self.postRequested.emit(text)
        self.input_edit.clear()

    def _on_clear_click(self):
        if not self._cards:
            return
        tip = "将清空本机与对方电脑上的全部留言，是否继续？" if self._paired else "将清空本机当前留言记录，是否继续？"
        ans = QMessageBox.question(self, "清空公共留言板", tip)
        if ans == QMessageBox.StandardButton.Yes:
            self.clearRequested.emit()

    def _scroll_to_bottom(self):
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
