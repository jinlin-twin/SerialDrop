"""Custom high-craft PyQt6 widgets for SerialDrop."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPen,
)
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


def apply_card_shadow(widget: QWidget, blur: int = 16, y_offset: int = 2, alpha: int = 12):
    """Apply a delicate architectural paper-lift shadow to an elevated card."""
    shadow = QGraphicsDropShadowEffect(widget)
    shadow.setBlurRadius(blur)
    shadow.setOffset(0, y_offset)
    shadow.setColor(QColor(15, 23, 42, alpha))
    widget.setGraphicsEffect(shadow)

from app.models import PairState
from app.ui.icons import make_icon, render_file_type_badge, render_icon_pixmap


class NavItemWidget(QFrame):
    """Sleek sidebar navigation row with crisp vector icon, label, and live badge."""

    clicked = pyqtSignal()

    def __init__(self, icon_name: str, label: str, parent=None):
        super().__init__(parent)
        self._icon_name = icon_name
        self._active = False
        self.setObjectName("NavRow")
        self.setProperty("active", False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(38)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 10, 0)
        layout.setSpacing(10)

        self._accent_bar = QFrame()
        self._accent_bar.setFixedSize(3, 18)
        self._accent_bar.setStyleSheet("background-color: transparent; border-radius: 1px;")
        layout.addWidget(self._accent_bar)

        self._icon_lbl = QLabel()
        self._icon_lbl.setFixedSize(18, 18)
        self._icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._icon_lbl)

        self._text_lbl = QLabel(label)
        self._text_lbl.setObjectName("NavText")
        self._text_lbl.setProperty("active", False)
        layout.addWidget(self._text_lbl, 1)

        self._badge_lbl = QLabel("")
        self._badge_lbl.setObjectName("NavBadge")
        self._badge_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._badge_lbl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._badge_lbl.setVisible(False)
        layout.addWidget(self._badge_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

        self._refresh_visuals()

    def set_active(self, active: bool):
        if self._active == active:
            return
        self._active = active
        self.setProperty("active", active)
        self._text_lbl.setProperty("active", active)
        self._refresh_visuals()
        for w in (self, self._text_lbl):
            w.style().unpolish(w)
            w.style().polish(w)

    def set_badge(self, text: str, kind: str = "default"):
        if not text:
            self._badge_lbl.setVisible(False)
            return
        obj = {
            "cobalt": "NavBadgeCobalt",
            "alert": "NavBadgeAlert",
        }.get(kind, "NavBadge")
        if self._badge_lbl.objectName() != obj:
            self._badge_lbl.setObjectName(obj)
            self._badge_lbl.style().unpolish(self._badge_lbl)
            self._badge_lbl.style().polish(self._badge_lbl)
        self._badge_lbl.setText(text)
        self._badge_lbl.setVisible(True)

    def _refresh_visuals(self):
        color = "#2563EB" if self._active else "#64748B"
        self._icon_lbl.setPixmap(render_icon_pixmap(self._icon_name, size=17, color=color, stroke=1.95))
        bar_color = "#2563EB" if self._active else "transparent"
        self._accent_bar.setStyleSheet(f"background-color: {bar_color}; border-radius: 1px;")

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class LinkTelemetryCard(QWidget):
    """Hardware-inspired dark-slate telemetry strip visualizing the live RS-232 link."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state = PairState.IDLE
        self._local_name = "本机"
        self._peer_name = ""
        self._port_tag = "RS-232"
        self._link_detail = ""
        self.setFixedHeight(84)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_state(
        self,
        state: PairState,
        local_name: str = "",
        peer_name: str = "",
        port_tag: str = "RS-232",
        link_detail: str = "",
    ):
        self._state = state
        if local_name:
            self._local_name = local_name
        self._peer_name = peer_name
        self._port_tag = port_tag or "RS-232"
        self._link_detail = link_detail
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        w = float(self.width())
        h = float(self.height())
        rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)

        # Deep obsidian-slate gradient card
        bg = QLinearGradient(0, 0, w, h)
        if self._state == PairState.PAIRED:
            bg.setColorAt(0.0, QColor("#0C1A2A"))
            bg.setColorAt(1.0, QColor("#0F292E"))
            rim_color = QColor("#1E4E4A")
        elif self._state in (PairState.REQUESTING, PairState.INCOMING):
            bg.setColorAt(0.0, QColor("#181928"))
            bg.setColorAt(1.0, QColor("#292218"))
            rim_color = QColor("#574323")
        elif self._state == PairState.LISTENING:
            bg.setColorAt(0.0, QColor("#0F172A"))
            bg.setColorAt(1.0, QColor("#13254A"))
            rim_color = QColor("#233D6B")
        else:
            bg.setColorAt(0.0, QColor("#111827"))
            bg.setColorAt(1.0, QColor("#1E293B"))
            rim_color = QColor("#2A3649")

        p.setBrush(QBrush(bg))
        p.setPen(QPen(rim_color, 1.0))
        p.drawRoundedRect(rect, 11.0, 11.0)

        # Ultra-subtle micro-dot hardware oscilloscope grid texture
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 13))
        gx = 12.0
        while gx < w - 10.0:
            gy = 12.0
            while gy < h - 8.0:
                p.drawEllipse(QPointF(gx, gy), 0.75, 0.75)
                gy += 14.0
            gx += 14.0

        # Subtle top specular line
        p.setPen(QPen(QColor(255, 255, 255, 22), 1.0))
        p.drawLine(QPointF(12, 1.5), QPointF(w - 12, 1.5))

        # Status color & title
        if self._state == PairState.IDLE:
            dot_color = QColor("#64748B")
            glow_color = QColor(100, 116, 139, 55)
            status_text = "串口未开启"
        elif self._state == PairState.LISTENING:
            dot_color = QColor("#38BDF8")
            glow_color = QColor(56, 189, 248, 70)
            status_text = "串口待命监听"
        elif self._state == PairState.REQUESTING:
            dot_color = QColor("#FBBF24")
            glow_color = QColor(251, 191, 36, 75)
            status_text = "等待对端确认…"
        elif self._state == PairState.INCOMING:
            dot_color = QColor("#FBBF24")
            glow_color = QColor(251, 191, 36, 75)
            status_text = "收到连接请求…"
        else:
            dot_color = QColor("#34D399")
            glow_color = QColor(52, 211, 153, 85)
            status_text = "双机已建立直连"

        # Top row: status dot + title + right tag pill
        dot_cx, dot_cy = 18.0, 21.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow_color)
        p.drawEllipse(QPointF(dot_cx, dot_cy), 7.5, 7.5)
        p.setBrush(dot_color)
        p.drawEllipse(QPointF(dot_cx, dot_cy), 3.8, 3.8)

        title_font = QFont("Microsoft YaHei UI", 9)
        title_font.setBold(True)
        p.setFont(title_font)
        p.setPen(QColor("#F8FAFC"))
        p.drawText(QRectF(30, 10, w - 115, 22), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, status_text)

        # Right-aligned port/baud chip
        chip_font = QFont("Consolas", 8)
        chip_font.setBold(True)
        p.setFont(chip_font)
        fm_chip = QFontMetrics(chip_font)
        tag_text = fm_chip.elidedText(self._port_tag, Qt.TextElideMode.ElideRight, 96)
        tag_w = min(98.0, fm_chip.horizontalAdvance(tag_text) + 14.0)
        tag_rect = QRectF(w - tag_w - 11.0, 12.0, tag_w, 18.0)
        p.setBrush(QColor(255, 255, 255, 22))
        p.setPen(QPen(QColor(255, 255, 255, 32), 0.8))
        p.drawRoundedRect(tag_rect, 6.0, 6.0)
        p.setPen(QColor("#CBD5E1"))
        p.drawText(tag_rect, Qt.AlignmentFlag.AlignCenter, tag_text)

        # Bottom row: visual node-to-node link topology
        node_y = 54.0
        left_x = 13.0
        right_x = w - 13.0
        node_max_w = (w - 26.0) * 0.40

        node_font = QFont("Microsoft YaHei UI", 8)
        node_font.setBold(True)
        p.setFont(node_font)
        fm_node = QFontMetrics(node_font)

        left_label = fm_node.elidedText(self._local_name or "本机", Qt.TextElideMode.ElideRight, int(node_max_w) - 10)
        right_raw = self._peer_name if self._state == PairState.PAIRED and self._peer_name else "对端电脑"
        right_label = fm_node.elidedText(right_raw, Qt.TextElideMode.ElideRight, int(node_max_w) - 10)

        left_box_w = min(node_max_w, max(46.0, fm_node.horizontalAdvance(left_label) + 14.0))
        right_box_w = min(node_max_w, max(54.0, fm_node.horizontalAdvance(right_label) + 14.0))

        left_rect = QRectF(left_x, node_y - 12.0, left_box_w, 24.0)
        right_rect = QRectF(right_x - right_box_w, node_y - 12.0, right_box_w, 24.0)

        # Draw local node pill
        p.setBrush(QColor(255, 255, 255, 20))
        p.setPen(QPen(QColor("#38BDF8") if self._state != PairState.IDLE else QColor("#475569"), 1.0))
        p.drawRoundedRect(left_rect, 6.0, 6.0)
        p.setPen(QColor("#F1F5F9"))
        p.drawText(left_rect, Qt.AlignmentFlag.AlignCenter, left_label)

        # Draw peer node pill
        paired = self._state == PairState.PAIRED
        p.setBrush(QColor(52, 211, 153, 30) if paired else QColor(255, 255, 255, 10))
        p.setPen(QPen(QColor("#34D399") if paired else QColor("#334155"), 1.0))
        p.drawRoundedRect(right_rect, 6.0, 6.0)
        p.setPen(QColor("#ECFDF5") if paired else QColor("#64748B"))
        p.drawText(right_rect, Qt.AlignmentFlag.AlignCenter, right_label)

        # Draw connecting serial bridge line between nodes
        bx1 = left_rect.right() + 5.0
        bx2 = right_rect.left() - 5.0
        if bx2 > bx1 + 8.0:
            mid_x = (bx1 + bx2) / 2.0
            if paired:
                beam = QLinearGradient(bx1, node_y, bx2, node_y)
                beam.setColorAt(0.0, QColor("#38BDF8"))
                beam.setColorAt(0.5, QColor("#34D399"))
                beam.setColorAt(1.0, QColor("#10B981"))
                p.setPen(QPen(QBrush(beam), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(bx1, node_y), QPointF(bx2, node_y))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(52, 211, 153, 75))
                p.drawEllipse(QPointF(mid_x, node_y), 6.0, 6.0)
                p.setBrush(QColor("#34D399"))
                p.drawEllipse(QPointF(mid_x, node_y), 2.8, 2.8)
            elif self._state in (PairState.REQUESTING, PairState.INCOMING):
                pen = QPen(QColor("#FBBF24"), 1.8, Qt.PenStyle.DashLine, Qt.PenCapStyle.RoundCap)
                pen.setDashPattern([3.0, 3.0])
                p.setPen(pen)
                p.drawLine(QPointF(bx1, node_y), QPointF(bx2, node_y))
            elif self._state == PairState.LISTENING:
                pen = QPen(QColor("#38BDF8"), 1.6, Qt.PenStyle.DotLine, Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawLine(QPointF(bx1, node_y), QPointF(mid_x, node_y))
                pen2 = QPen(QColor("#334155"), 1.4, Qt.PenStyle.DotLine, Qt.PenCapStyle.RoundCap)
                p.setPen(pen2)
                p.drawLine(QPointF(mid_x, node_y), QPointF(bx2, node_y))
            else:
                pen = QPen(QColor("#334155"), 1.4, Qt.PenStyle.DashLine, Qt.PenCapStyle.RoundCap)
                pen.setDashPattern([2.5, 3.5])
                p.setPen(pen)
                p.drawLine(QPointF(bx1, node_y), QPointF(bx2, node_y))

        p.end()


class QueueItemWidget(QFrame):
    """Rich visual file/folder card inside the send queue list."""

    removeRequested = pyqtSignal(object)

    def __init__(self, path: Path, size_text: str, is_dir: bool, parent=None):
        super().__init__(parent)
        self.path = path
        self.setObjectName("QueueItemCard")
        self.setFixedHeight(54)

        row = QHBoxLayout(self)
        row.setContentsMargins(10, 7, 10, 7)
        row.setSpacing(10)

        icon_lbl = QLabel()
        icon_lbl.setFixedSize(34, 34)
        icon_lbl.setPixmap(render_file_type_badge(is_dir, size=34))
        row.addWidget(icon_lbl)

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(1)

        name_lbl = QLabel(path.name)
        name_lbl.setStyleSheet("color: #0F172A; font-size: 13px; font-weight: 600;")
        name_lbl.setToolTip(str(path))
        info.addWidget(name_lbl)

        parent_text = str(path.parent)
        if len(parent_text) > 54:
            parent_text = parent_text[:22] + " … " + parent_text[-28:]
        path_lbl = QLabel(parent_text)
        path_lbl.setStyleSheet("color: #94A3B8; font-size: 11.5px;")
        path_lbl.setToolTip(str(path))
        info.addWidget(path_lbl)
        row.addLayout(info, 1)

        size_lbl = QLabel(size_text)
        size_lbl.setObjectName("SizePill")
        size_lbl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        row.addWidget(size_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

        rm_btn = QPushButton()
        rm_btn.setObjectName("QueueRemoveBtn")
        rm_btn.setIcon(make_icon("close", size=13, color="#94A3B8", stroke=2.1))
        rm_btn.setIconSize(QSize(13, 13))
        rm_btn.setToolTip("从待发送列表移除")
        rm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        rm_btn.clicked.connect(lambda: self.removeRequested.emit(self.path))
        row.addWidget(rm_btn)
