from PySide6.QtGui import QColor, QFont

BG = QColor(12, 14, 20, 232)
BG_SOLID = "#0c0e14"
CARD = "#141824"
CARD2 = "#1a1f2e"
BORDER = "#262c3d"
TEXT = "#e8ecf4"
MUTED = "#8a93a8"
DIM = "#5b6378"
ACCENT = "#5cc8ff"
ACCENT2 = "#9b7bff"
OK = "#4ade80"
WARN = "#fbbf24"
ERR = "#f87171"

STATE_COLORS = {
    "sleep": (QColor(92, 120, 170), QColor(60, 70, 110)),
    "wake": (QColor(92, 200, 255), QColor(120, 110, 255)),
    "listen": (QColor(92, 200, 255), QColor(120, 110, 255)),
    "hearing": (QColor(110, 230, 255), QColor(90, 140, 255)),
    "transcribing": (QColor(120, 180, 255), QColor(155, 123, 255)),
    "thinking": (QColor(155, 123, 255), QColor(236, 72, 153)),
    "speaking": (QColor(92, 200, 255), QColor(74, 222, 128)),
    "error": (QColor(248, 113, 113), QColor(150, 40, 60)),
    "muted": (QColor(90, 95, 110), QColor(50, 55, 66)),
    "loading": (QColor(251, 191, 36), QColor(155, 123, 255)),
    "model": (QColor(251, 191, 36), QColor(155, 123, 255)),
}

STATE_TEXT = {
    "sleep": "“{wake}” de",
    "wake": "Dinliyorum…",
    "listen": "Dinliyorum…",
    "hearing": "Duyuyorum…",
    "transcribing": "Anlıyorum…",
    "thinking": "Düşünüyorum…",
    "model": "Model yükleniyor…",
    "speaking": "Konuşuyorum",
    "error": "Mikrofon sorunu",
    "muted": "Mikrofon kapalı",
    "loading": "Hazırlanıyor…",
}


def font(size=10, weight=QFont.Normal):
    f = QFont("Segoe UI Variable Text")
    if not f.exactMatch():
        f = QFont("Segoe UI")
    f.setPointSizeF(size)
    f.setWeight(weight if isinstance(weight, QFont.Weight) else QFont.Weight(int(weight)))
    return f


STYLE = f"""
* {{ font-family: 'Segoe UI Variable Text', 'Segoe UI'; color: {TEXT}; }}
QWidget#root {{ background: {BG_SOLID}; }}
QLabel {{ background: transparent; }}
QLabel[muted="true"] {{ color: {MUTED}; }}
QLabel[h1="true"] {{ font-size: 20px; font-weight: 600; }}
QLabel[h2="true"] {{ font-size: 15px; font-weight: 600; }}
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {CARD2}; border: 1px solid {BORDER}; border-radius: 10px; padding: 8px 10px;
    selection-background-color: {ACCENT2};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {{ border: 1px solid {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{ background: {CARD2}; border: 1px solid {BORDER}; selection-background-color: {ACCENT2}; }}
QPushButton {{
    background: {CARD2}; border: 1px solid {BORDER}; border-radius: 10px; padding: 8px 16px; font-weight: 500;
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton[primary="true"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT2}); color: #0b0d12; border: none; font-weight: 600;
}}
QPushButton[primary="true"]:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7dd6ff, stop:1 #b19bff); }}
QPushButton[flat="true"] {{ background: transparent; border: none; padding: 6px; }}
QPushButton[flat="true"]:hover {{ background: {CARD2}; }}
QPushButton:disabled {{ color: {DIM}; border-color: {CARD2}; }}
QCheckBox {{ spacing: 10px; }}
QCheckBox::indicator {{ width: 38px; height: 20px; border-radius: 10px; background: {BORDER}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; }}
QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT2}); border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}
QListWidget, QTreeWidget, QTableWidget {{
    background: {CARD}; border: 1px solid {BORDER}; border-radius: 12px; padding: 4px; outline: none;
}}
QListWidget::item, QTreeWidget::item {{ padding: 7px 8px; border-radius: 8px; }}
QListWidget::item:selected, QTreeWidget::item:selected {{ background: {CARD2}; color: {TEXT}; }}
QListWidget::item:hover, QTreeWidget::item:hover {{ background: {CARD2}; }}
QHeaderView::section {{ background: {CARD}; color: {MUTED}; border: none; padding: 6px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar:horizontal {{ height: 0; }}
QProgressBar {{ background: {CARD2}; border: none; border-radius: 4px; height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ border-radius: 4px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT2}); }}
QToolTip {{ background: {CARD2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px; border-radius: 6px; }}
QMenu {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 8px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {CARD2}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 8px; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; padding: 10px 14px; border: none; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QTabWidget::pane {{ border: none; }}
"""
