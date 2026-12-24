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
/* ==================== Base Canvas & Typography ==================== */
QMainWindow, QDialog, QMessageBox {
    background-color: #FAFAFB;
    color: #111827;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}

QWidget#MainStage, QWidget#StagePage {
    background-color: #FAFAFB;
}

QScrollArea, QWidget#ScrollContent {
    background-color: transparent;
    border: none;
}

QLabel, QMessageBox QLabel {
    color: #1E293B;
}

QToolTip {
    background-color: #0F172A;
    color: #F8FAFC;
    border: 1px solid #1E293B;
    border-radius: 6px;
    padding: 5px 9px;
    font-size: 12px;
}

/* ==================== Context Menus (QMenu) ==================== */
QMenu {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    border-radius: 10px;
    padding: 5px;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 12.5px;
}

QMenu::item {
    background-color: transparent;
    color: #1E293B;
    padding: 6px 26px 6px 12px;
    border-radius: 6px;
    margin: 1px 0px;
}

QMenu::item:selected {
    background-color: #EFF6FF;
    color: #1D4ED8;
}

QMenu::item:disabled {
    color: #94A3B8;
    background-color: transparent;
}

QMenu::separator {
    height: 1px;
    background-color: #EEF2F7;
    margin: 4px 8px;
}

/* ==================== Sidebar & Top Bar ==================== */
QFrame#Sidebar {
    background-color: #F3F4F6;
    border: none;
    border-right: 1px solid #E5E7EB;
}

QFrame#TopBar {
    background-color: #FFFFFF;
    border: none;
    border-bottom: 1px solid #E5E7EB;
}

QLabel#BrandTitle {
    font-size: 15px;
    font-weight: 700;
    color: #111827;
}

QLabel#BrandSub {
    font-size: 11px;
    color: #6B7280;
}

QLabel#VersionChip {
    background-color: #EEF2FF;
    color: #1D4ED8;
    border: 1px solid #DBEAFE;
    border-radius: 9px;
    padding: 0px 7px;
    font-family: "Consolas", "Segoe UI", sans-serif;
    font-size: 11px;
    font-weight: 700;
}

QLabel#SectionLabel {
    font-size: 11px;
    font-weight: 700;
    color: #9CA3AF;
    letter-spacing: 0.8px;
    padding-left: 4px;
}

QLabel#PageTitle {
    font-size: 17px;
    font-weight: 700;
    color: #0F172A;
}

QLabel#PageSub {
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

QLabel#FieldLabel {
    font-size: 12px;
    font-weight: 600;
    color: #475569;
}

QLabel#SidebarTip {
    font-size: 11px;
    color: #94A3B8;
}

/* ==================== Sidebar Navigation ==================== */
QFrame#NavRow {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 10px;
}

QFrame#NavRow:hover {
    background-color: #E8EAEE;
}

QFrame#NavRow[active="true"] {
    background-color: #FFFFFF;
    border: 1px solid #E2E6EC;
}

QLabel#NavText {
    color: #4B5563;
    font-size: 13px;
    font-weight: 600;
}

QLabel#NavText[active="true"] {
    color: #111827;
    font-weight: 700;
}

QLabel#NavBadge {
    background-color: #E2E8F0;
    color: #475569;
    border-radius: 9px;
    padding: 0px 6px;
    min-height: 18px;
    max-height: 18px;
    min-width: 10px;
    font-size: 11px;
    font-weight: 700;
}

QLabel#NavBadgeCobalt {
    background-color: #DBEAFE;
    color: #1D4ED8;
    border-radius: 9px;
    padding: 0px 7px;
    min-height: 18px;
    max-height: 18px;
    font-size: 11px;
    font-weight: 700;
}

QLabel#NavBadgeAlert {
    background-color: #E11D48;
    color: #FFFFFF;
    border-radius: 9px;
    padding: 0px 6px;
    min-height: 18px;
    max-height: 18px;
    min-width: 10px;
    font-size: 11px;
    font-weight: 700;
}

/* ==================== Cards & Surfaces ==================== */
QFrame#Card {
    background-color: #FFFFFF;
    border: 1px solid #E5E7EB;
    border-radius: 14px;
}

QFrame#CardHeader {
    background-color: transparent;
    border: none;
    border-bottom: 1px solid #F1F3F5;
}

QFrame#SerialCard {
    background-color: #FFFFFF;
    border: 1px solid #E5E7EB;
    border-radius: 14px;
}

QFrame#SubtlePanel {
    background-color: #F7F8FA;
    border: 1px solid #E5E7EB;
    border-radius: 11px;
}

QFrame#AdvPanel {
    background-color: #F9FAFB;
    border: 1px solid #E5E7EB;
    border-radius: 10px;
}

QFrame#GuidanceStrip {
    background-color: #FFFFFF;
    border: 1px solid #E5E7EB;
    border-radius: 12px;
}

QFrame#GuidanceStrip[connected="true"] {
    background-color: #ECFDF5;
    border: 1px solid #A7F3D0;
}

/* ==================== Step Pills & Status Chips ==================== */
QLabel#StepArrow {
    color: #CBD5E1;
    font-size: 14px;
    font-weight: 700;
}

QLabel#StepPill {
    background-color: #F1F5F9;
    color: #64748B;
    border: 1px solid #E2E8F0;
    border-radius: 11px;
    padding: 3px 11px;
    font-weight: 600;
    font-size: 12px;
}

QLabel#StepPillActive {
    background-color: #EFF6FF;
    color: #1D4ED8;
    border: 1px solid #BFDBFE;
    border-radius: 11px;
    padding: 3px 11px;
    font-weight: 700;
    font-size: 12px;
}

QLabel#StepPillDone {
    background-color: #ECFDF5;
    color: #047857;
    border: 1px solid #A7F3D0;
    border-radius: 11px;
    padding: 3px 11px;
    font-weight: 700;
    font-size: 12px;
}

QLabel#MetricChip {
    background-color: #FFFFFF;
    color: #065F46;
    border: 1px solid #A7F3D0;
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 11.5px;
    font-weight: 600;
}

QLabel#StateChipIdle {
    background-color: #F1F5F9;
    color: #64748B;
    border-radius: 10px;
    padding: 2px 10px;
    font-size: 11.5px;
    font-weight: 700;
}

QLabel#StateChipSend {
    background-color: #DBEAFE;
    color: #1D4ED8;
    border-radius: 10px;
    padding: 2px 10px;
    font-size: 11.5px;
    font-weight: 700;
}

QLabel#StateChipRecv {
    background-color: #D1FAE5;
    color: #047857;
    border-radius: 10px;
    padding: 2px 10px;
    font-size: 11.5px;
    font-weight: 700;
}

QLabel#StateChipError {
    background-color: #FFE4E6;
    color: #BE123C;
    border-radius: 10px;
    padding: 2px 10px;
    font-size: 11.5px;
    font-weight: 700;
}

QLabel#CountChip {
    background-color: #F1F5F9;
    color: #475569;
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 11.5px;
    font-weight: 700;
}

QLabel#EphemeralChip {
    background-color: #EEF2FF;
    color: #4338CA;
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 11.5px;
    font-weight: 600;
}

QLabel#PercentLabel {
    font-family: "Segoe UI", "Consolas", sans-serif;
    font-size: 19px;
    font-weight: 700;
    color: #1D4ED8;
}

/* ==================== Drop Zone & Queue Items ==================== */
QFrame#DropZone {
    background-color: #FAFBFD;
    border: 1.5px dashed #D1D5DB;
    border-radius: 12px;
}

QFrame#DropZone[paired="true"] {
    background-color: #F9FBFF;
    border: 1.5px dashed #93C5FD;
}

QFrame#DropZone[dragOver="true"] {
    background-color: #EFF6FF;
    border: 2px dashed #2563EB;
}

QListWidget#QueueList {
    background-color: transparent;
    border: none;
    outline: 0px;
    padding: 2px 0px;
}

QListWidget#QueueList::item {
    background-color: transparent;
    border: none;
    padding: 3px 0px;
}

QListWidget#QueueList::item:selected {
    background-color: transparent;
}

QFrame#QueueItemCard {
    background-color: #FFFFFF;
    border: 1px solid #E4E9F2;
    border-radius: 10px;
}

QFrame#QueueItemCard:hover {
    border-color: #BFDBFE;
    background-color: #FAFCFF;
}

QLabel#SizePill {
    background-color: #F1F5F9;
    color: #475569;
    border-radius: 8px;
    padding: 2px 8px;
    font-size: 11.5px;
    font-weight: 600;
}

QPushButton#QueueRemoveBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 0px;
    min-height: 24px;
    min-width: 24px;
    max-height: 24px;
    max-width: 24px;
}

QPushButton#QueueRemoveBtn:hover {
    background-color: #FFF1F2;
    border-color: #FECDD3;
}

/* ==================== Public Message Board ==================== */
QScrollArea#BoardScroll {
    background-color: #F5F6F8;
    border: 1px solid #E5E7EB;
    border-radius: 14px;
}

QWidget#BoardListContainer {
    background-color: #F5F6F8;
    border: none;
}

QFrame#BoardCardLocal {
    background-color: #F0F5FF;
    border: 1px solid #D6E4FF;
    border-radius: 12px;
}

QFrame#BoardCardRemote {
    background-color: #FFFFFF;
    border: 1px solid #E5E7EB;
    border-radius: 12px;
}

QLabel#BoardAvatarLocal {
    background-color: #2563EB;
    color: #FFFFFF;
    border-radius: 11px;
    font-size: 11px;
    font-weight: 700;
}

QLabel#BoardAvatarRemote {
    background-color: #059669;
    color: #FFFFFF;
    border-radius: 11px;
    font-size: 11px;
    font-weight: 700;
}

QLabel#BoardSenderLocal {
    color: #1E40AF;
    font-weight: 700;
    font-size: 12.5px;
}

QLabel#BoardSenderRemote {
    color: #065F46;
    font-weight: 700;
    font-size: 12.5px;
}

QPushButton#BoardActionBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 2px 8px;
    min-height: 20px;
    font-size: 12px;
    font-weight: 600;
    color: #475569;
}

QPushButton#BoardActionBtn:hover {
    background-color: rgba(255, 255, 255, 0.9);
    border-color: #CBD5E1;
    color: #1D4ED8;
}

QPushButton#BoardDeleteBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 2px 8px;
    min-height: 20px;
    font-size: 12px;
    font-weight: 600;
    color: #94A3B8;
}

QPushButton#BoardDeleteBtn:hover {
    background-color: #FFF1F2;
    border-color: #FECDD3;
    color: #E11D48;
}

QFrame#ComposerCard {
    background-color: #FFFFFF;
    border: 1px solid #DCE3EE;
    border-radius: 14px;
}

QPlainTextEdit#ComposerEdit {
    background-color: transparent;
    border: none;
    padding: 4px 2px;
    color: #0F172A;
    font-size: 13px;
}

/* ==================== Dark Console Log Viewer ==================== */
QFrame#ConsoleCard {
    background-color: #0F172A;
    border: 1px solid #1E293B;
    border-radius: 14px;
}

QFrame#ConsoleHeader {
    background-color: #162033;
    border: none;
    border-bottom: 1px solid #1E293B;
    border-top-left-radius: 13px;
    border-top-right-radius: 13px;
}

QPlainTextEdit#LogConsole {
    background-color: #0F172A;
    border: none;
    border-bottom-left-radius: 13px;
    border-bottom-right-radius: 13px;
    padding: 10px 14px;
    color: #E2E8F0;
    font-family: "Cascadia Mono", "Consolas", "Microsoft YaHei UI", monospace;
    font-size: 12.5px;
    selection-background-color: #1D4ED8;
    selection-color: #FFFFFF;
}

QPushButton#ConsoleBtn {
    background-color: transparent;
    border: 1px solid #334155;
    border-radius: 7px;
    padding: 3px 10px;
    min-height: 18px;
    font-size: 12px;
    font-weight: 600;
    color: #CBD5E1;
}

QPushButton#ConsoleBtn:hover {
    background-color: #1E293B;
    border-color: #475569;
    color: #FFFFFF;
}

/* ==================== Inputs & ComboBoxes (Dark-Mode-Proof) ==================== */
QLineEdit, QComboBox {
    background-color: #FFFFFF;
    border: 1px solid #D5DDE9;
    border-radius: 8px;
    padding: 5px 10px;
    min-height: 20px;
    color: #0F172A;
}

QLineEdit#DeviceNameEdit {
    background-color: #F4F7FC;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    padding: 4px 10px;
    min-height: 18px;
    font-weight: 600;
    color: #1E293B;
}

QLineEdit#DeviceNameEdit:hover {
    background-color: #FFFFFF;
    border-color: #CBD5E1;
}

QLineEdit#DeviceNameEdit:focus {
    background-color: #FFFFFF;
    border: 1.5px solid #2563EB;
}

QComboBox {
    padding-right: 28px;
}

QLineEdit:hover, QComboBox:hover {
    border-color: #94A3B8;
}

QLineEdit:focus, QComboBox:focus {
    border: 1.5px solid #2563EB;
}

QLineEdit:disabled, QComboBox:disabled {
    background-color: #F1F5F9;
    color: #64748B;
    border: 1px solid #E2E8F0;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 26px;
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
    border-radius: 10px;
    padding: 4px;
    outline: 0px;
    show-decoration-selected: 1;
    selection-background-color: #EFF6FF;
    selection-color: #1D4ED8;
}

QComboBox QAbstractItemView::item {
    min-height: 29px;
    padding: 4px 10px;
    color: #0F172A;
    background-color: #FFFFFF;
    border: none;
    border-radius: 6px;
}

QComboBox QAbstractItemView::item:hover {
    background-color: #F1F5F9;
    color: #0F172A;
    border: none;
}

QComboBox QAbstractItemView::item:selected {
    background-color: #EFF6FF;
    color: #1D4ED8;
    border: none;
}

/* ==================== Buttons ==================== */
QPushButton {
    background-color: #FFFFFF;
    border: 1px solid #D5DDE9;
    border-radius: 8px;
    padding: 6px 14px;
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
    background-color: #F4F6FA;
    color: #94A3B8;
    border-color: #E4E9F2;
}

QPushButton#PrimaryButton {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2B62F0, stop:1 #1D4ED8);
    border: 1px solid #1E40AF;
    color: #FFFFFF;
}

QPushButton#PrimaryButton:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2558DF, stop:1 #1E40AF);
    border-color: #1E3A8A;
}

QPushButton#PrimaryButton:pressed {
    background-color: #1E3A8A;
}

QPushButton#PrimaryButton:disabled {
    background-color: #E5E7EB;
    border-color: #DDE1E7;
    color: #9CA3AF;
}

QPushButton#SoftPrimaryButton {
    background-color: #EFF6FF;
    border: 1px solid #BFDBFE;
    color: #1D4ED8;
}

QPushButton#SoftPrimaryButton:hover {
    background-color: #DBEAFE;
    border-color: #93C5FD;
}

QPushButton#SoftPrimaryButton:disabled {
    background-color: #F4F6FA;
    border-color: #E2E8F0;
    color: #94A3B8;
}

QPushButton#SuccessButton {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #10B981, stop:1 #059669);
    border: 1px solid #047857;
    color: #FFFFFF;
}

QPushButton#SuccessButton:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #059669, stop:1 #047857);
    border-color: #065F46;
}

QPushButton#SuccessButton:pressed {
    background-color: #065F46;
}

QPushButton#SuccessButton:disabled {
    background-color: #E5E7EB;
    border-color: #DDE1E7;
    color: #9CA3AF;
}

QPushButton#DangerButton {
    background-color: #FFFFFF;
    border: 1px solid #FECDD3;
    color: #E11D48;
}

QPushButton#DangerButton:hover {
    background-color: #FFF1F2;
    border-color: #FB7185;
}

QPushButton#DangerButton:disabled {
    background-color: #F8FAFC;
    border-color: #E4E9F2;
    color: #CBD5E1;
}

QPushButton#GhostButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 5px 10px;
    color: #475569;
    font-weight: 600;
}

QPushButton#GhostButton:hover {
    background-color: #F1F5F9;
    color: #0F172A;
}

QPushButton#GhostButton:disabled {
    color: #CBD5E1;
}

QPushButton#IconButton {
    background-color: #F8FAFC;
    border: 1px solid #D5DDE9;
    border-radius: 8px;
    padding: 0px;
    min-width: 32px;
    max-width: 32px;
    min-height: 30px;
    max-height: 30px;
}

QPushButton#IconButton:hover {
    background-color: #EFF6FF;
    border-color: #93C5FD;
}

QPushButton#IconButton:disabled {
    background-color: #F1F5F9;
    border-color: #E2E8F0;
}

QPushButton#UpdatePill {
    background-color: #F4F7FC;
    border: 1px solid #E2E8F0;
    border-radius: 15px;
    padding: 4px 12px;
    min-height: 20px;
    font-size: 12px;
    font-weight: 600;
    color: #475569;
}

QPushButton#UpdatePill:hover {
    background-color: #EFF6FF;
    border-color: #BFDBFE;
    color: #1D4ED8;
}

QPushButton#UpdatePillHot {
    background-color: #EFF6FF;
    border: 1px solid #93C5FD;
    border-radius: 15px;
    padding: 4px 12px;
    min-height: 20px;
    font-size: 12px;
    font-weight: 700;
    color: #1D4ED8;
}

QPushButton#UpdatePillHot:hover {
    background-color: #DBEAFE;
    border-color: #2563EB;
}

QPushButton#LinkButton {
    background-color: transparent;
    border: none;
    color: #2563EB;
    padding: 2px 4px;
    font-size: 12px;
    font-weight: 600;
}

QPushButton#LinkButton:hover {
    color: #1D4ED8;
}

/* ==================== Progress Bars ==================== */
QProgressBar {
    background-color: #E8EEF6;
    border: none;
    border-radius: 4px;
    min-height: 8px;
    max-height: 8px;
    text-align: center;
    color: transparent;
}

QProgressBar::chunk {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2563EB, stop:1 #0EA5E9);
    border-radius: 4px;
}

QProgressBar[stateKind="done"]::chunk {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #059669, stop:1 #10B981);
    border-radius: 4px;
}

QProgressBar[stateKind="error"]::chunk {
    background-color: #E11D48;
    border-radius: 4px;
}

QProgressBar#CountdownBar {
    background-color: #E2E8F0;
    border: none;
    border-radius: 2px;
    min-height: 4px;
    max-height: 4px;
    color: transparent;
}

QProgressBar#CountdownBar::chunk {
    background-color: #2563EB;
    border-radius: 2px;
}

QProgressBar#CountdownBarGreen {
    background-color: #E2E8F0;
    border: none;
    border-radius: 2px;
    min-height: 4px;
    max-height: 4px;
    color: transparent;
}

QProgressBar#CountdownBarGreen::chunk {
    background-color: #059669;
    border-radius: 2px;
}

/* ==================== Tables & Text Editors ==================== */
QTableWidget {
    background-color: #FFFFFF;
    border: none;
    color: #0F172A;
    alternate-background-color: #FAFBFD;
    selection-background-color: #EFF6FF;
    selection-color: #1E40AF;
    outline: 0px;
}

QTableWidget::item {
    color: #0F172A;
    padding: 6px 10px;
    border-bottom: 1px solid #F1F5F9;
}

QTableWidget::item:selected {
    background-color: #EFF6FF;
    color: #1E40AF;
}

QHeaderView::section {
    background-color: #F8FAFC;
    border: none;
    border-bottom: 1px solid #E4E9F2;
    padding: 8px 10px;
    font-size: 12px;
    font-weight: 700;
    color: #64748B;
}

QPlainTextEdit {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    padding: 8px 10px;
    color: #0F172A;
}

QPlainTextEdit#ReleaseNotesBox {
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    padding: 8px 10px;
    color: #334155;
    font-size: 12.5px;
}

/* ==================== CheckBox ==================== */
QCheckBox {
    spacing: 8px;
    color: #334155;
    font-weight: 500;
}

QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border: 1.5px solid #94A3B8;
    border-radius: 5px;
    background-color: #FFFFFF;
}

QCheckBox::indicator:hover {
    border-color: #2563EB;
}

QCheckBox::indicator:checked {
    background-color: #2563EB;
    border-color: #2563EB;
    image: url(__CHECK_URL__);
}

/* ==================== ScrollBars ==================== */
QScrollBar:vertical {
    background: transparent;
    width: 7px;
    margin: 3px 1px;
}

QScrollBar::handle:vertical {
    background: #CBD5E1;
    border-radius: 3px;
    min-height: 26px;
}

QScrollBar::handle:vertical:hover {
    background: #94A3B8;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    background: transparent;
    height: 7px;
    margin: 1px 3px;
}

QScrollBar::handle:horizontal {
    background: #CBD5E1;
    border-radius: 3px;
    min-width: 26px;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}

QPlainTextEdit#LogConsole QScrollBar::handle:vertical {
    background: #334155;
}

QPlainTextEdit#LogConsole QScrollBar::handle:vertical:hover {
    background: #475569;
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
        QPalette.ColorRole.Window: QColor("#F7F9FC"),
        QPalette.ColorRole.WindowText: QColor("#0F172A"),
        QPalette.ColorRole.Base: QColor("#FFFFFF"),
        QPalette.ColorRole.AlternateBase: QColor("#FAFBFD"),
        QPalette.ColorRole.Text: QColor("#0F172A"),
        QPalette.ColorRole.PlaceholderText: QColor("#94A3B8"),
        QPalette.ColorRole.Button: QColor("#FFFFFF"),
        QPalette.ColorRole.ButtonText: QColor("#1E293B"),
        QPalette.ColorRole.Highlight: QColor("#2563EB"),
        QPalette.ColorRole.HighlightedText: QColor("#FFFFFF"),
        QPalette.ColorRole.ToolTipBase: QColor("#0F172A"),
        QPalette.ColorRole.ToolTipText: QColor("#F8FAFC"),
    }
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        for role, color in role_colors.items():
            palette.setColor(group, role, color)

    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor("#94A3B8"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#64748B"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#94A3B8"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base, QColor("#F1F5F9"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button, QColor("#F4F6FA"))

    app.setPalette(palette)
    app.setStyleSheet(FLUENT_QSS)
    icon = app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    app.setProperty("serialdrop_theme_applied", True)
