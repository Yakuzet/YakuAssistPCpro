import threading

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from . import desktop, theme


class TourBubble(QWidget):
    next_clicked = Signal()
    skip_clicked = Signal()

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedWidth(380)
        self.step = QLabel()
        self.step.setStyleSheet(f"color: {theme.ACCENT}; font-size: 11px; font-weight: 600; letter-spacing: 1px;")
        self.title = QLabel()
        self.title.setFont(theme.font(13, 700))
        self.title.setWordWrap(True)
        self.text = QLabel()
        self.text.setFont(theme.font(10.5))
        self.text.setWordWrap(True)
        self.text.setStyleSheet(f"color: {theme.TEXT};")
        self.bar = QProgressBar()
        self.bar.setFixedHeight(4)
        self.bar.setTextVisible(False)
        skip = QPushButton("Turu geç")
        skip.setProperty("flat", True)
        skip.setStyleSheet(f"color: {theme.MUTED};")
        skip.clicked.connect(self.skip_clicked.emit)
        self.nxt = QPushButton("İleri")
        self.nxt.setProperty("primary", True)
        self.nxt.clicked.connect(self.next_clicked.emit)
        row = QHBoxLayout()
        row.addWidget(skip)
        row.addStretch(1)
        row.addWidget(self.nxt)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(8)
        lay.addWidget(self.step)
        lay.addWidget(self.title)
        lay.addWidget(self.text)
        lay.addSpacing(4)
        lay.addWidget(self.bar)
        lay.addLayout(row)
        self.setStyleSheet(theme.STYLE)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 18, 18)
        p.fillPath(path, QColor(16, 19, 28, 250))
        p.setPen(QPen(QColor(92, 200, 255, 120), 1.3))
        p.drawPath(path)
        p.end()

    def place_near(self, rect):
        self.adjustSize()
        scr = QGuiApplication.primaryScreen().availableGeometry()
        if rect is None:
            self.move(scr.center().x() - self.width() // 2, scr.center().y() - self.height() // 2)
            return
        x = rect.left() - self.width() - 16
        y = rect.top()
        if x < scr.left() + 8:
            x = min(rect.right() + 16, scr.right() - self.width() - 8)
        if x + self.width() > scr.right() - 8:
            x = max(scr.left() + 8, rect.center().x() - self.width() // 2)
            y = rect.bottom() + 14
        y = max(scr.top() + 8, min(y, scr.bottom() - self.height() - 8))
        self.move(int(x), int(y))


class Tour(QObject):
    finished = Signal()
    _heard = Signal()

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.bubble = TourBubble()
        self.bubble.next_clicked.connect(self.advance)
        self.bubble.skip_clicked.connect(self.stop)
        self.i = -1
        self.waiting_wake = False
        self.timer = QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self._poll)
        self._auto_at = None
        self._heard.connect(self._on_heard)
        self.steps = self._build()

    def _build(self):
        a = self.app
        s = a.settings
        wake = s.wake_phrase.title()
        name = s.assistant_name
        return [
            dict(title=f"Merhaba, ben {name}", target="widget",
                 text=f"Bilgisayarında tamamen yerel çalışan sesli asistanınım. Konuşmaların hiçbir yere gönderilmez. Sana kısaca neler yapabildiğimi göstereyim."),
            dict(title="Masaüstündeki yerim", target="widget",
                 text="Masaüstünün sağ üst köşesinde dururum. Diğer pencerelerin üstüne çıkmam ama masaüstüne döndüğünde beni hep görürsün. Sen benimle konuşurken kısa bir süre öne gelirim."),
            dict(title="Beni çağırmak", target="widget", wait_wake=True,
                 text=f"Beni çağırmak için “{wake}” demen yeterli. Tek nefeste de söyleyebilirsin, mesela “{wake}, YouTube'u aç”. Hadi şimdi bir dene: “{wake}” de."),
            dict(title="Dosya ve klasörler", target="panel", action=self._demo_files,
                 text="Dosyalarını da yönetirim. Windows'un İngilizce olsa bile Türkçe söyleyebilirsin. Mesela belgelerinde neler olduğunu böyle gösteririm. “Hikayeler klasörünü aç” dersen doğrudan dosya gezgininde açarım."),
            dict(title="Bilgisayarın hakkında", target="panel", action=self._demo_system, text=""),
            dict(title="Uygulamalar ve oyunlar", target="widget", action=self._demo_apps, text=""),
            dict(title="YouTube", target="widget",
                 text="YouTube'u sesinle gezebilirsin: “YouTube'u aç”, “yavaşça aşağı kaydır”, “dur”, “şu videoyu başlat”, “tam ekran yap” ya da “sinema moduna al”. İstersen tarayıcı da seçebilirsin: “Chrome'da YouTube'u aç”."),
            dict(title="Canlı sohbet", target="panel", action=lambda: a.show_panel(),
                 text="Uzun uzun konuşmak istersen “canlı sohbet başlat” de; o sırada uyanma sözcüğü gerekmez. Fikirlerini anlatırsan aradan ne istediğini çıkarır, emin olmadığımda sorarım. Bitirmek için “tamam kapanabilirsin” demen yeterli."),
            dict(title="Kişilik ve ayarlar", target="settings", action=lambda: a.open_settings("persona"),
                 text="Varsayılan olarak bir iş arkadaşı gibi konuşurum. Ayarlardan başka bir kişilik seçebilir ya da kendininkini yazabilirsin. Sağdaki yardımcıya söyleyerek de ayarları değiştirebilirsin."),
            dict(title="Hazırız", target="widget", action=lambda: a.close_settings(),
                 text=f"Hepsi bu kadar. İstediğin zaman “{wake}” de. Bu turu tekrar görmek istersen “tanıtım turunu başlat” demen yeterli."),
        ]

    def start(self):
        self.steps = self._build()
        self.i = -1
        self.app.tour_active = True
        self.timer.start()
        self.advance()

    def stop(self):
        self.timer.stop()
        self.app.speaker.stop()
        self.bubble.hide()
        self.waiting_wake = False
        self.app.tour_active = False
        self.finished.emit()

    def advance(self):
        self.app.speaker.stop()
        self.waiting_wake = False
        self.i += 1
        if self.i >= len(self.steps):
            self.stop()
            return
        st = self.steps[self.i]
        if st.get("action"):
            try:
                res = st["action"]()
                if isinstance(res, str):
                    st["text"] = res
            except Exception as e:
                st["text"] = st["text"] or f"Bu adımı gösteremedim: {e}"
        self.bubble.step.setText(f"TANITIM  ·  {self.i + 1}/{len(self.steps)}")
        self.bubble.title.setText(st["title"])
        self.bubble.text.setText(st["text"])
        self.bubble.bar.setValue(int((self.i + 1) * 100 / len(self.steps)))
        self.bubble.nxt.setText("Bitir" if self.i == len(self.steps) - 1 else "İleri")
        self.bubble.place_near(self.app.target_rect(st.get("target")))
        self.bubble.show()
        desktop.to_top(int(self.bubble.winId()), topmost=True)
        self.app.speaker.say(st["text"])
        self.waiting_wake = bool(st.get("wait_wake"))
        self._auto_at = None
        self._wake_deadline = None

    def notify_wake(self):
        if self.waiting_wake:
            self._heard.emit()

    def _on_heard(self):
        self.waiting_wake = False
        self.app.speaker.stop()
        self.app.speaker.say("Harika, seni duydum! Şimdilik turdayız, devam edelim.")
        self.bubble.text.setText("Harika, seni duydum!")
        self._auto_at = None

    def _poll(self):
        import time
        if self.app.speaker.busy():
            self._auto_at = None
            return
        now = time.time()
        st = self.steps[self.i] if 0 <= self.i < len(self.steps) else None
        if st is None:
            return
        if self.waiting_wake:
            if self._wake_deadline is None:
                self._wake_deadline = now + 12
            elif now > self._wake_deadline:
                self.waiting_wake = False
                self.app.speaker.say("Sorun değil, sonra denersin.")
            return
        if self._auto_at is None:
            self._auto_at = now + 1.6
        elif now >= self._auto_at:
            self.advance()

    def _demo_files(self):
        r = self.app.agent.tools.run("list_folder", {"path": ["documents"]})
        self.app.show_panel()
        return None

    def _demo_system(self):
        from ..tools import system
        d = system.info("basic")
        parts = [f"Bilgisayarınla ilgili soruları da cevaplarım. Mesela şu an RAM'in yüzde {int(d['ram']['usage_pct'])} dolu"]
        if d.get("gpu"):
            parts.append(f"ekran kartın {d['gpu']['name']}")
        free = sum(x["free_gb"] for x in d.get("disks", []))
        parts.append(f"disklerinde toplam {free} gigabayt boş yer var")
        return ", ".join(parts) + ". “Ekran kartım ne?”, “bilgisayarı en çok ne yoruyor?” gibi sorular sorabilirsin."

    def _demo_apps(self):
        n = len(self.app.apps.apps)
        games = sum(1 for x in self.app.apps.apps if x.source in ("steam", "epic"))
        g = f", bunların {games} tanesi oyun" if games else ""
        return (f"Bilgisayarında {n} uygulama buldum{g}. “Steam'i aç”, “hesap makinesini aç” demen yeterli. "
                "Bulamazsam Windows aramasına bakarım, orada da yoksa nerede olduğunu sorarım. "
                "Sen “C'deki apps klasöründe” dersen exe'yi bulup açarım ve bir daha hiç sormam.")
