import datetime
import os

from PySide6.QtCore import QFileInfo, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFileIconProvider, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QPlainTextEdit,
                               QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from . import desktop, theme


def _size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


class Bubble(QLabel):
    def __init__(self, text, mine):
        super().__init__(text)
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.setFont(theme.font(10))
        self.setMaximumWidth(330)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Minimum)
        if mine:
            self.setStyleSheet(f"background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #2a4a6b, stop:1 #3b3170); border-radius: 14px; padding: 9px 12px;")
        else:
            self.setStyleSheet(f"background: {theme.CARD2}; border: 1px solid {theme.BORDER}; border-radius: 14px; padding: 9px 12px;")


class ChatPanel(QWidget):
    send_text = Signal(str)
    mic = Signal()
    toggle_live = Signal()

    def __init__(self, settings):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool)
        self.keep_on_top = lambda: False
        self.s = settings
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("YakuAssistPCpro sohbet")
        self.resize(460, 640)
        self._drag = None
        self.icons = QFileIconProvider()
        self.current_assistant = None

        title = QLabel(settings.assistant_name)
        title.setFont(theme.font(12, 700))
        self.sub = QLabel("Sohbet")
        self.sub.setStyleSheet(f"color: {theme.MUTED};")
        self.btn_live = QPushButton("Canlı sohbet")
        self.btn_live.setCheckable(True)
        self.btn_live.setCursor(Qt.PointingHandCursor)
        self.btn_live.clicked.connect(self.toggle_live.emit)
        self._style_live(False)
        close = QPushButton("")
        close.setProperty("flat", True)
        close.setStyleSheet("font-family: 'Segoe Fluent Icons','Segoe MDL2 Assets'; font-size: 12px;")
        close.setFixedSize(32, 32)
        close.clicked.connect(self.hide)
        head = QHBoxLayout()
        tv = QVBoxLayout()
        tv.setSpacing(0)
        tv.addWidget(title)
        tv.addWidget(self.sub)
        head.addLayout(tv)
        head.addStretch(1)
        head.addWidget(self.btn_live)
        head.addWidget(close)

        self.result_title = QLabel()
        self.result_title.setFont(theme.font(10.5, 600))
        self.result_path = QLabel()
        self.result_path.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px;")
        self.result_path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.result_close = QPushButton("")
        self.result_close.setProperty("flat", True)
        self.result_close.setStyleSheet("font-family: 'Segoe Fluent Icons','Segoe MDL2 Assets'; font-size: 10px;")
        self.result_close.setFixedSize(26, 26)
        self.result_close.clicked.connect(lambda: self.result_box.hide())
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Ad", "Boyut", "Değiştirilme"])
        self.tree.setRootIsDecorated(False)
        self.tree.setColumnWidth(0, 230)
        self.tree.setColumnWidth(1, 70)
        self.tree.itemDoubleClicked.connect(self._open_item)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setFont(theme.font(10))
        self.list = QListWidget()
        self.stack = QStackedWidget()
        for w in (self.tree, self.text, self.list):
            self.stack.addWidget(w)
        self.result_box = QFrame()
        rb = QVBoxLayout(self.result_box)
        rb.setContentsMargins(0, 0, 0, 0)
        rh = QHBoxLayout()
        rv = QVBoxLayout()
        rv.setSpacing(0)
        rv.addWidget(self.result_title)
        rv.addWidget(self.result_path)
        rh.addLayout(rv, 1)
        rh.addWidget(self.result_close)
        rb.addLayout(rh)
        rb.addWidget(self.stack, 1)
        self.result_box.hide()

        self.chat_w = QWidget()
        self.chat_l = QVBoxLayout(self.chat_w)
        self.chat_l.setContentsMargins(2, 2, 6, 2)
        self.chat_l.setSpacing(8)
        self.chat_l.addStretch(1)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.chat_w)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; } QScrollArea > QWidget > QWidget { background: transparent; }")
        self.hint = QLabel(f"Yaz ya da “{settings.wake_phrase.title()}” de. Örnek: “dokümanlarımdaki hikayeler klasöründe neler var?”")
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet(f"color: {theme.DIM}; font-size: 12px; padding: 4px;")

        self.input = QLineEdit()
        self.input.setPlaceholderText("Mesaj yaz…")
        self.input.returnPressed.connect(self._send)
        mic = QPushButton("")
        mic.setToolTip("Konuşmaya başla")
        mic.setStyleSheet("font-family: 'Segoe Fluent Icons','Segoe MDL2 Assets';")
        mic.setFixedSize(40, 38)
        mic.clicked.connect(self.mic.emit)
        send = QPushButton("")
        send.setProperty("primary", True)
        send.setStyleSheet("font-family: 'Segoe Fluent Icons','Segoe MDL2 Assets';")
        send.setFixedSize(44, 38)
        send.clicked.connect(self._send)
        row = QHBoxLayout()
        row.addWidget(self.input, 1)
        row.addWidget(mic)
        row.addWidget(send)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(10)
        lay.addLayout(head)
        lay.addWidget(self.result_box, 3)
        lay.addWidget(self.scroll, 2)
        lay.addWidget(self.hint)
        lay.addLayout(row)

    def _style_live(self, on):
        if on:
            self.btn_live.setStyleSheet(f"QPushButton {{ background: {theme.OK}; color: #0b0d12; border: none; border-radius: 10px; padding: 6px 12px; font-weight: 600; }}")
            self.btn_live.setText("Canlı sohbet açık")
        else:
            self.btn_live.setStyleSheet(f"QPushButton {{ background: {theme.CARD2}; border: 1px solid {theme.BORDER}; border-radius: 10px; padding: 6px 12px; }}"
                                        f"QPushButton:hover {{ border-color: {theme.OK}; }}")
            self.btn_live.setText("Canlı sohbet")

    def set_live(self, on):
        self.btn_live.setChecked(on)
        self._style_live(on)
        self.sub.setText("Canlı sohbet: uyanma sözcüğü gerekmez" if on else "Sohbet")

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 20, 20)
        p.fillPath(path, QColor(12, 14, 20, 245))
        p.setPen(QPen(QColor(255, 255, 255, 28), 1))
        p.drawPath(path)
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() < 60:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        self._drag = None

    def present(self, anchor=None, activate=False):
        if not self.isVisible() and anchor is not None:
            scr = QGuiApplication.primaryScreen().availableGeometry()
            x = min(anchor.right() - self.width(), scr.right() - self.width() - 8)
            y = anchor.bottom() + 10 if anchor.top() < scr.center().y() else anchor.top() - self.height() - 10
            y = max(scr.top() + 8, min(y, scr.bottom() - self.height() - 8))
            self.move(max(scr.left() + 8, x), y)
        self.show()
        hwnd = int(self.winId())
        desktop.to_top(hwnd, topmost=True)
        if not self.keep_on_top():
            desktop.clear_topmost(hwnd)
        if activate:
            self.activateWindow()
            self.input.setFocus()

    def _send(self):
        t = self.input.text().strip()
        if t:
            self.input.clear()
            self.send_text.emit(t)

    def _scroll_end(self):
        QTimer.singleShot(30, lambda: self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum()))

    def _add(self, text, mine):
        b = Bubble(text, mine)
        row = QHBoxLayout()
        if mine:
            row.addStretch(1)
            row.addWidget(b)
        else:
            row.addWidget(b)
            row.addStretch(1)
        self.chat_l.addLayout(row)
        while self.chat_l.count() > 80:
            item = self.chat_l.takeAt(1)
            if item.layout():
                while item.layout().count():
                    w = item.layout().takeAt(0).widget()
                    if w:
                        w.deleteLater()
        self.hint.hide()
        self._scroll_end()
        return b

    def add_user(self, text):
        self.current_assistant = None
        self._add(text, True)

    def assistant(self, text, final):
        if not text:
            return
        if self.current_assistant is None:
            self.current_assistant = self._add(text, False)
        else:
            self.current_assistant.setText(text)
            self._scroll_end()
        if final:
            self.current_assistant = None

    def note(self, text):
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color: {theme.DIM}; font-size: 11px; padding-left: 4px;")
        self.chat_l.addWidget(lbl)
        self._scroll_end()

    def show_result(self, payload):
        kind = payload.get("kind")
        self.result_title.setText(payload.get("title", ""))
        self.result_path.setText(payload.get("path", ""))
        if kind == "listing":
            self.tree.clear()
            for it in payload.get("items", []):
                row = QTreeWidgetItem([it["name"], "" if it.get("dir") else _size(it.get("size", 0)),
                                       datetime.datetime.fromtimestamp(it["mtime"]).strftime("%d.%m.%Y %H:%M") if it.get("mtime") else ""])
                row.setIcon(0, self.icons.icon(QFileInfo(it["path"])))
                row.setData(0, Qt.UserRole, it["path"])
                self.tree.addTopLevelItem(row)
            d, f = payload.get("dirs", 0), payload.get("files", 0)
            if payload.get("path"):
                self.result_path.setText(f"{payload['path']}  ·  {d} klasör, {f} dosya")
            self.stack.setCurrentWidget(self.tree)
        elif kind == "text":
            self.text.setPlainText(payload.get("text", ""))
            self.stack.setCurrentWidget(self.text)
        elif kind == "list":
            self.list.clear()
            for i, t in enumerate(payload.get("items", []), 1):
                self.list.addItem(f"{i}. {t}")
            self.stack.setCurrentWidget(self.list)
        self.result_box.show()

    def _open_item(self, item, _col):
        path = item.data(0, Qt.UserRole)
        if path:
            os.startfile(path)
