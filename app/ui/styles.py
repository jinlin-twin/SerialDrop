from pathlib import Path
import sys

from PyQt6.QtGui import QColor, QIcon, QPalette
from PyQt6.QtWidgets import QApplication


def asset_path(filename: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent.parent))
    candidate = base / "app" / "ui" / filename
    if candidate.exists():
        return candidate
    return Path(__file__).resolve().parent / filename


def app_icon() -> QIcon:
    p = asset_path("app_icon.png")
    if p.exists():
        return QIcon(str(p))
    ico = asset_path("app_icon.ico")
    return QIcon(str(ico)) if ico.exists() else QIcon()


_BASE_QSS = """
QMainWindow, QDialog, QMessageBox {
    background-color: #F1F5F9;
    color: #0F172A;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}

QScrollArea, QWidget#ScrollContent {
    background-color: #F1F5F9;
    border: none;
}

QLabel, QMessageBox QLabel {
    color: #1E293B;
}

QLabel#TitleLabel {
    font-size: 19px;
    font-weight: 700;
    color: #0F172A;
}

QLabel#SubTitleLabel {
    font-size: 12px;
    color: #64748B;
}

QLabel#CardTitle {
    font-size: 14px;
    font-weight: 700;
    color: #0F172A;
}

QLabel#CardSub {
    font-size: 12px;
    color: #64748B;
}

QLabel#StepArrow {
    color: #94A3B8;
    font-size: 13px;
    font-weight: 700;
}

QLabel#StepPill {
    background-color: #E2E8F0;
    color: #64748B;
    border: 1px solid #CBD5E1;
    border-radius: 13px;
    padding: 5px 14px;
    font-weight: 600;
    font-size: 12px;
}

QLabel#StepPillActive {
    background-color: #DBEAFE;
    color: #0369A1;
    border: 1px solid #7DD3FC;
    border-radius: 13px;
    padding: 5px 14px;
    font-weight: 700;
    font-size: 12px;
}

QLabel#StepPillDone {
    background-color: #DCFCE7;
    color: #15803D;
    border: 1px solid #86EFAC;
    border-radius: 13px;
    padding: 5px 14px;
    font-weight: 700;
    font-size: 12px;
}

QLabel#StatusBadgeIdle {
    background-color: #E2E8F0;
    color: #475569;
    border: 1px solid #CBD5E1;
    border-radius: 14px;
    padding: 5px 14px;
    font-weight: 600;
}

QLabel#StatusBadgeListen {
    background-color: #E0F2FE;
    color: #0369A1;
    border: 1px solid #7DD3FC;
    border-radius: 14px;
    padding: 5px 14px;
    font-weight: 600;
}

QLabel#StatusBadgeWait {
    background-color: #FEF3C7;
    color: #B45309;
    border: 1px solid #FCD34D;
    border-radius: 14px;
    padding: 5px 14px;
    font-weight: 600;
}

QLabel#StatusBadgePaired {
    background-color: #DCFCE7;
    color: #15803D;
    border: 1px solid #86EFAC;
    border-radius: 14px;
    padding: 5px 14px;
    font-weight: 700;
}

QLabel#DialogBadgeBlue {
    background-color: #DBEAFE;
    color: #0284C7;
    border-radius: 20px;
    font-size: 18px;
    font-weight: 700;
}

QLabel#DialogBadgeGreen {
    background-color: #DCFCE7;
    color: #15803D;
    border-radius: 20px;
    font-size: 18px;
    font-weight: 700;
}

QLabel#PercentLabel {
    font-size: 15px;
    font-weight: 700;
    color: #0284C7;
}

QFrame#Card {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
}

QFrame#SubtlePanel {
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
}

QFrame#DropZone {
    background-color: #F8FAFC;
    border: 2px dashed #93C5FD;
    border-radius: 10px;
}

QFrame#DropZone[dragOver="true"] {
    background-color: #EFF6FF;
    border: 2px dashed #0284C7;
}

QFrame#DropZone:disabled {
    background-color: #F8FAFC;
    border: 2px dashed #CBD5E1;
}

QFrame#PairBanner {
    background-color: #F0FDF4;
    border: 1px solid #BBF7D0;
    border-radius: 8px;
}

QLineEdit, QComboBox {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 4px 10px;
    min-height: 18px;
    color: #0F172A;
}

QComboBox {
    padding-right: 28px;
}

QLineEdit:hover, QComboBox:hover {
    border-color: #94A3B8;
}

QLineEdit:focus, QComboBox:focus {
    border: 1.5px solid #0284C7;
}

QLineEdit:disabled, QComboBox:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
    border: 1px solid #E2E8F0;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border: none;
    background: transparent;
}

QComboBox::down-arrow {
    image: url(__ARROW_URL__);
    width: 12px;
    height: 12px;
}

QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    padding: 4px;
    outline: 0px;
    selection-background-color: #E0F2FE;
    selection-color: #0369A1;
}

QComboBox QAbstractItemView::item {
    min-height: 28px;
    padding: 4px 10px;
    color: #0F172A;
    background-color: #FFFFFF;
    border-radius: 5px;
}

QComboBox QAbstractItemView::item:hover {
    background-color: #F0F9FF;
    color: #0369A1;
}

QComboBox QAbstractItemView::item:selected {
    background-color: #E0F2FE;
    color: #0369A1;
}

QPushButton {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 5px 13px;
    min-height: 18px;
    font-weight: 600;
    color: #1E293B;
}

QPushButton:hover {
    background-color: #F8FAFC;
    border-color: #94A3B8;
}

QPushButton:pressed {
    background-color: #E2E8F0;
}

QPushButton:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
    border-color: #E2E8F0;
}

QPushButton#PrimaryButton {
    background-color: #0284C7;
    border: 1px solid #0369A1;
    color: #FFFFFF;
}

QPushButton#PrimaryButton:hover {
    background-color: #0369A1;
}

QPushButton#PrimaryButton:pressed {
    background-color: #075985;
}

QPushButton#PrimaryButton:disabled {
    background-color: #BAE6FD;
    border-color: #BAE6FD;
    color: #F8FAFC;
}

QPushButton#SuccessButton {
    background-color: #16A34A;
    border: 1px solid #15803D;
    color: #FFFFFF;
}

QPushButton#SuccessButton:hover {
    background-color: #15803D;
}

QPushButton#SuccessButton:disabled {
    background-color: #BBF7D0;
    border-color: #BBF7D0;
    color: #F8FAFC;
}

QPushButton#DangerButton {
    background-color: #FFFFFF;
    border: 1px solid #FECACA;
    color: #DC2626;
}

QPushButton#DangerButton:hover {
    background-color: #FEF2F2;
    border-color: #DC2626;
}

QPushButton#DangerButton:disabled {
    background-color: #F8FAFC;
    border-color: #E2E8F0;
    color: #CBD5E1;
}

QPushButton#LinkButton {
    background-color: transparent;
    border: none;
    color: #0284C7;
    padding: 2px 4px;
    font-weight: 600;
}

QPushButton#LinkButton:hover {
    color: #0369A1;
}

QProgressBar {
    background-color: #E2E8F0;
    border: none;
    border-radius: 5px;
    height: 10px;
    text-align: center;
    color: transparent;
}

QProgressBar::chunk {
    background-color: #0284C7;
    border-radius: 5px;
}

QProgressBar[stateKind="done"]::chunk {
    background-color: #16A34A;
    border-radius: 5px;
}

QProgressBar[stateKind="error"]::chunk {
    background-color: #DC2626;
    border-radius: 5px;
}

QListWidget, QTableWidget, QPlainTextEdit {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    padding: 4px;
    color: #0F172A;
    gridline-color: #F1F5F9;
}

QListWidget::item, QTableWidget::item {
    color: #0F172A;
    padding: 4px 6px;
    border-radius: 4px;
}

QListWidget::item:selected, QTableWidget::item:selected {
    background-color: #E0F2FE;
    color: #0369A1;
}

QHeaderView::section {
    background-color: #F8FAFC;
    border: none;
    border-bottom: 1px solid #E2E8F0;
    padding: 6px 8px;
    font-weight: 600;
    color: #475569;
}

QTabWidget::pane {
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    background-color: #FFFFFF;
    top: -1px;
}

QTabBar::tab {
    background-color: #E2E8F0;
    color: #475569;
    padding: 7px 18px;
    margin-right: 4px;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #FFFFFF;
    color: #0284C7;
    border: 1px solid #E2E8F0;
    border-bottom: 1px solid #FFFFFF;
}

QCheckBox {
    spacing: 7px;
    color: #334155;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1.5px solid #94A3B8;
    border-radius: 4px;
    background-color: #FFFFFF;
}

QCheckBox::indicator:hover {
    border-color: #0284C7;
}

QCheckBox::indicator:checked {
    background-color: #0284C7;
    border-color: #0284C7;
    image: url(__CHECK_URL__);
}

QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px;
}

QScrollBar::handle:vertical {
    background: #CBD5E1;
    border-radius: 4px;
    min-height: 24px;
}

QScrollBar::handle:vertical:hover {
    background: #94A3B8;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    background: transparent;
    height: 8px;
    margin: 2px;
}

QScrollBar::handle:horizontal {
    background: #CBD5E1;
    border-radius: 4px;
    min-width: 24px;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}
"""

FLUENT_QSS = (
    _BASE_QSS.replace("__ARROW_URL__", asset_path("arrow_down.png").as_posix())
    .replace("__CHECK_URL__", asset_path("check_white.png").as_posix())
)


def apply_light_theme(app: QApplication):
    """锁定 Fusion 浅色主题与调色板，防止 Windows 深色模式导致下拉框等弹出层白底白字。"""
    app.setStyle("Fusion")
    palette = QPalette()

    role_colors = {
        QPalette.ColorRole.Window: QColor("#F1F5F9"),
        QPalette.ColorRole.WindowText: QColor("#0F172A"),
        QPalette.ColorRole.Base: QColor("#FFFFFF"),
        QPalette.ColorRole.AlternateBase: QColor("#F8FAFC"),
        QPalette.ColorRole.Text: QColor("#0F172A"),
        QPalette.ColorRole.PlaceholderText: QColor("#94A3B8"),
        QPalette.ColorRole.Button: QColor("#FFFFFF"),
        QPalette.ColorRole.ButtonText: QColor("#1E293B"),
        QPalette.ColorRole.Highlight: QColor("#0284C7"),
        QPalette.ColorRole.HighlightedText: QColor("#FFFFFF"),
        QPalette.ColorRole.ToolTipBase: QColor("#FFFFFF"),
        QPalette.ColorRole.ToolTipText: QColor("#0F172A"),
    }
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        for role, color in role_colors.items():
            palette.setColor(group, role, color)

    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor("#94A3B8"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#94A3B8"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#94A3B8"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base, QColor("#F1F5F9"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button, QColor("#F1F5F9"))

    app.setPalette(palette)
    app.setStyleSheet(FLUENT_QSS)
    icon = app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    app.setProperty("serialdrop_theme_applied", True)
