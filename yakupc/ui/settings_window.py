from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSlider, QSpinBox,
                               QStackedWidget, QVBoxLayout, QWidget)

from ..config import VERSION
from . import theme


def _label(text, kind=None):
    l = QLabel(text)
    if kind:
        l.setProperty(kind, True)
    l.setWordWrap(True)
    return l


class Section(QWidget):
    def __init__(self, title, subtitle=""):
        super().__init__()
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(28, 22, 28, 22)
        self.lay.setSpacing(14)
        self.lay.addWidget(_label(title, "h1"))
        if subtitle:
            self.lay.addWidget(_label(subtitle, "muted"))
        self.form = QFormLayout()
        self.form.setLabelAlignment(Qt.AlignLeft)
        self.form.setHorizontalSpacing(24)
        self.form.setVerticalSpacing(14)
        self.lay.addLayout(self.form)

    def row(self, label, widget, hint=None):
        if hint:
            box = QVBoxLayout()
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(4)
            box.addWidget(widget)
            h = _label(hint, "muted")
            h.setStyleSheet(f"color: {theme.DIM}; font-size: 11px;")
            box.addWidget(h)
            w = QWidget()
            w.setLayout(box)
            self.form.addRow(label, w)
        else:
            self.form.addRow(label, widget)


class SettingsWindow(QWidget):
    helper_text = Signal(str)
    helper_mic = Signal()
    changed = Signal(str)
    run_setup = Signal()
    start_tour = Signal()

    def __init__(self, ctx):
        super().__init__(None, Qt.Window)
        self.ctx = ctx
        self.s = ctx.settings
        self.setObjectName("root")
        self.setWindowTitle("YakuAssistPCpro · Ayarlar")
        self.resize(1080, 700)
        self.setStyleSheet(theme.STYLE)
        self._loading = False

        self.nav = QListWidget()
        self.nav.setFixedWidth(200)
        self.nav.setStyleSheet(f"QListWidget {{ background: {theme.BG_SOLID}; border: none; padding: 16px 8px; }}"
                               f"QListWidget::item {{ padding: 10px 12px; border-radius: 10px; color: {theme.MUTED}; }}"
                               f"QListWidget::item:selected {{ background: {theme.CARD2}; color: {theme.TEXT}; }}")
        self.pages = QStackedWidget()
        self.sections = {}
        for key, title, builder in (
            ("general", "Genel", self._general), ("voice", "Ses ve dinleme", self._voice), ("ai", "Yapay zekâ", self._ai),
            ("persona", "Kişilik", self._persona), ("memory", "Öğrendikleri", self._memory), ("about", "Hakkında", self._about),
        ):
            QListWidgetItem(title, self.nav)
            page = builder()
            page.lay.addStretch(1)
            self.sections[key] = self.pages.count()
            self.pages.addWidget(page)
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.nav.setCurrentRow(0)

        helper = QFrame()
        helper.setFixedWidth(320)
        helper.setStyleSheet(f"QFrame {{ background: {theme.CARD}; border-left: 1px solid {theme.BORDER}; }}")
        hl = QVBoxLayout(helper)
        hl.setContentsMargins(18, 22, 18, 18)
        hl.setSpacing(10)
        t = _label("Yardımcı", "h2")
        hl.addWidget(t)
        hl.addWidget(_label("Ayarları benimle konuşarak da değiştirebilirsin. Örnek: “kişiliğini biraz daha esprili yap”, "
                            "“uyanma sözcüğünü hey asistan yap”, “modeli 10 dakika sonra kapat”.", "muted"))
        self.helper_log = QListWidget()
        self.helper_log.setWordWrap(True)
        self.helper_log.setStyleSheet(f"QListWidget {{ background: transparent; border: none; }} QListWidget::item {{ padding: 6px 2px; }}")
        hl.addWidget(self.helper_log, 1)
        self.helper_input = QLineEdit()
        self.helper_input.setPlaceholderText("Ne değiştireyim?")
        self.helper_input.returnPressed.connect(self._helper_send)
        mic = QPushButton("")
        mic.setStyleSheet("font-family: 'Segoe Fluent Icons','Segoe MDL2 Assets';")
        mic.setFixedSize(40, 38)
        mic.clicked.connect(self.helper_mic.emit)
        row = QHBoxLayout()
        row.addWidget(self.helper_input, 1)
        row.addWidget(mic)
        hl.addLayout(row)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.nav)
        lay.addWidget(self.pages, 1)
        lay.addWidget(helper)
        self.load()

    def _general(self):
        p = Section("Genel", "Asistanın adı, uyanma sözcüğü ve masaüstündeki yeri.")
        self.w_wake = QLineEdit()
        self.w_wake.editingFinished.connect(lambda: self._set("wake_phrase", self.w_wake.text().strip().lower() or "hey yaku"))
        p.row("Uyanma sözcüğü", self.w_wake, "Herhangi bir ifade olabilir; iki kelimeli ifadeler daha az yanlış uyanır.")
        self.w_alts = QLineEdit()
        self.w_alts.setPlaceholderText("virgülle ayır: hey yaku, hey yakup")
        self.w_alts.editingFinished.connect(lambda: self._set("wake_alternatives", [x.strip() for x in self.w_alts.text().split(",") if x.strip()]))
        p.row("Benzer söylenişler", self.w_alts, "Seni bazen yanlış duyuyorsa bu söylenişleri de uyanma sayar.")
        self.w_name = QLineEdit()
        self.w_name.editingFinished.connect(lambda: self._set("assistant_name", self.w_name.text().strip() or "Yaku"))
        p.row("Asistanın adı", self.w_name)
        self.w_corner = QComboBox()
        for k, v in (("top-right", "Sağ üst"), ("top-left", "Sol üst"), ("bottom-right", "Sağ alt"), ("bottom-left", "Sol alt")):
            self.w_corner.addItem(v, k)
        self.w_corner.currentIndexChanged.connect(lambda: self._set("corner", self.w_corner.currentData()))
        p.row("Masaüstündeki yeri", self.w_corner)
        self.w_scale = QSlider(Qt.Horizontal)
        self.w_scale.setRange(70, 150)
        self.w_scale.sliderReleased.connect(lambda: self._set("widget_scale", self.w_scale.value() / 100))
        p.row("Boyut", self.w_scale)
        self.w_raise = QCheckBox("Konuşurken öne çıkar (tam ekran oyunlarda çıkmaz)")
        self.w_raise.toggled.connect(lambda v: self._set("raise_during_talk", v))
        p.row("", self.w_raise)
        self.w_autostart = QCheckBox("Windows açılınca başlat")
        self.w_autostart.toggled.connect(lambda v: self._set("autostart", v))
        p.row("", self.w_autostart)
        self.w_browser = QComboBox()
        self.w_browser.addItem("Varsayılan tarayıcı", "")
        try:
            from ..tools.web import installed_browsers
            for b in installed_browsers():
                if b != "iexplore":
                    self.w_browser.addItem(b.capitalize(), b)
        except Exception:
            pass
        self.w_browser.currentIndexChanged.connect(lambda: self._set("preferred_browser", self.w_browser.currentData()))
        p.row("Tarayıcı", self.w_browser)
        return p

    def _voice(self):
        p = Section("Ses ve dinleme", "Mikrofon, sesli yanıt ve ne kadar süre dinleyeceği.")
        self.w_mic = QComboBox()
        self.w_mic.addItem("Varsayılan mikrofon", "")
        try:
            import sounddevice as sd
            seen = set()
            default_api = sd.default.hostapi if hasattr(sd.default, "hostapi") else 0
            for d in sd.query_devices():
                if d["max_input_channels"] > 0 and d["hostapi"] == 0 and d["name"] not in seen:
                    seen.add(d["name"])
                    self.w_mic.addItem(d["name"], d["name"])
        except Exception:
            pass
        self.w_mic.currentIndexChanged.connect(lambda: self._set("mic_device", self.w_mic.currentData()))
        p.row("Mikrofon", self.w_mic)
        self.w_gain = QSlider(Qt.Horizontal)
        self.w_gain.setRange(50, 300)
        self.w_gain.sliderReleased.connect(lambda: self._set("mic_gain", self.w_gain.value() / 100))
        p.row("Mikrofon kazancı", self.w_gain)
        self.w_tts = QCheckBox("Cevapları sesli oku")
        self.w_tts.toggled.connect(lambda v: self._set("tts_enabled", v))
        p.row("", self.w_tts)
        self.w_rate = QSlider(Qt.Horizontal)
        self.w_rate.setRange(60, 160)
        self.w_rate.sliderReleased.connect(lambda: self._set("tts_rate", self.w_rate.value() / 100))
        p.row("Konuşma hızı", self.w_rate)
        self.w_vol = QSlider(Qt.Horizontal)
        self.w_vol.setRange(10, 100)
        self.w_vol.sliderReleased.connect(lambda: self._set("tts_volume", self.w_vol.value() / 100))
        p.row("Ses yüksekliği", self.w_vol)
        self.w_chime = QCheckBox("Uyanınca kısa bir ses çal")
        self.w_chime.toggled.connect(lambda v: self._set("chime", v))
        p.row("", self.w_chime)
        self.w_follow = QSpinBox()
        self.w_follow.setRange(0, 60)
        self.w_follow.setSuffix(" sn")
        self.w_follow.valueChanged.connect(lambda v: self._set("follow_up_sec", v))
        p.row("Cevaptan sonra dinleme", self.w_follow, "Bu sürede uyanma sözcüğü söylemeden devam edebilirsin.")
        self.w_silence = QSpinBox()
        self.w_silence.setRange(400, 3000)
        self.w_silence.setSingleStep(100)
        self.w_silence.setSuffix(" ms")
        self.w_silence.valueChanged.connect(lambda v: self._set("end_silence_ms", v))
        p.row("Cümle sonu sessizliği", self.w_silence, "Konuşman bitti saymadan önce beklenen sessizlik.")
        self.w_brain = QSpinBox()
        self.w_brain.setRange(800, 5000)
        self.w_brain.setSingleStep(100)
        self.w_brain.setSuffix(" ms")
        self.w_brain.valueChanged.connect(lambda v: self._set("brainstorm_silence_ms", v))
        p.row("Uzun anlatım sessizliği", self.w_brain, "Fikir anlatırken düşünmek için verilen ara.")
        return p

    def _ai(self):
        p = Section("Yapay zekâ", "Bilgisayarında yerel çalışan dil modeli. Hiçbir konuşma dışarı gönderilmez.")
        self.w_model = QComboBox()
        self.w_model.setEditable(False)
        self.w_model.currentIndexChanged.connect(lambda: self.w_model.currentData() and self._set("llm_model", self.w_model.currentData()))
        p.row("Dil modeli", self.w_model, "Ollama ile yüklü modeller.")
        self.w_keep = QSpinBox()
        self.w_keep.setRange(1, 120)
        self.w_keep.setSuffix(" dk")
        self.w_keep.valueChanged.connect(lambda v: self._set("llm_keep_alive_min", v))
        p.row("Bellekte tutma süresi", self.w_keep, "Bu süre kullanılmazsa model ekran kartı belleğinden atılır; sonraki ilk cevap birkaç saniye gecikir.")
        self.w_hw = _label("", "muted")
        p.row("Donanım", self.w_hw)
        b = QPushButton("Kurulumu yeniden çalıştır")
        b.clicked.connect(self.run_setup.emit)
        p.row("", b)
        return p

    def _persona(self):
        p = Section("Kişilik", "Asistanın nasıl konuşacağı. Hazır kişiliklerden birini seç ya da kendin yaz.")
        self.w_plist = QListWidget()
        self.w_plist.setFixedHeight(170)
        self.w_plist.currentRowChanged.connect(self._persona_pick)
        p.lay.addWidget(self.w_plist)
        self.w_pname = QLineEdit()
        self.w_pname.setPlaceholderText("Kişilik adı")
        self.w_ptext = QPlainTextEdit()
        self.w_ptext.setPlaceholderText("Nasıl biri olsun? Örnek: “Sen sakin, az konuşan ama çok yardımsever birisin…”")
        self.w_ptext.setFixedHeight(150)
        p.lay.addWidget(self.w_pname)
        p.lay.addWidget(self.w_ptext)
        row = QHBoxLayout()
        use = QPushButton("Kaydet ve kullan")
        use.setProperty("primary", True)
        use.clicked.connect(self._persona_save)
        new = QPushButton("Yeni kişilik")
        new.clicked.connect(self._persona_new)
        dele = QPushButton("Sil / sıfırla")
        dele.clicked.connect(self._persona_delete)
        row.addWidget(use)
        row.addWidget(new)
        row.addStretch(1)
        row.addWidget(dele)
        p.lay.addLayout(row)
        return p

    def _memory(self):
        p = Section("Öğrendikleri", "Senin öğrettiğin uygulama yerleri ve hatırladığı bilgiler. Silmek için seçip Sil'e bas.")
        p.lay.addWidget(_label("Uygulamalar", "h2"))
        self.w_apps = QListWidget()
        self.w_apps.setFixedHeight(180)
        p.lay.addWidget(self.w_apps)
        b1 = QPushButton("Seçili uygulamayı unut")
        b1.clicked.connect(self._forget_app)
        p.lay.addWidget(b1, 0, Qt.AlignLeft)
        p.lay.addWidget(_label("Hatırladığı bilgiler", "h2"))
        self.w_facts = QListWidget()
        self.w_facts.setFixedHeight(160)
        p.lay.addWidget(self.w_facts)
        b2 = QPushButton("Seçili bilgiyi sil")
        b2.clicked.connect(self._forget_fact)
        p.lay.addWidget(b2, 0, Qt.AlignLeft)
        return p

    def _about(self):
        p = Section("YakuAssistPCpro", f"Sürüm {VERSION}. Tamamen yerel çalışan Türkçe masaüstü asistanı.")
        p.lay.addWidget(_label("Ses tanıma: Whisper · Dil modeli: Ollama · Ses: Piper · Ses algılama: Silero VAD", "muted"))
        b = QPushButton("Tanıtım turunu başlat")
        b.clicked.connect(self.start_tour.emit)
        p.lay.addWidget(b, 0, Qt.AlignLeft)
        return p

    def show_section(self, key):
        if key in self.sections:
            self.nav.setCurrentRow(self.sections[key])

    def load(self):
        self._loading = True
        s = self.s
        self.w_wake.setText(s.wake_phrase)
        self.w_alts.setText(", ".join(s.wake_alternatives or []))
        self.w_name.setText(s.assistant_name)
        self.w_corner.setCurrentIndex(max(0, self.w_corner.findData(s.corner)))
        self.w_scale.setValue(int(s.widget_scale * 100))
        self.w_raise.setChecked(s.raise_during_talk)
        self.w_autostart.setChecked(s.autostart)
        self.w_browser.setCurrentIndex(max(0, self.w_browser.findData(s.preferred_browser)))
        self.w_mic.setCurrentIndex(max(0, self.w_mic.findData(s.mic_device)))
        self.w_gain.setValue(int(s.mic_gain * 100))
        self.w_tts.setChecked(s.tts_enabled)
        self.w_rate.setValue(int(s.tts_rate * 100))
        self.w_vol.setValue(int(s.tts_volume * 100))
        self.w_chime.setChecked(s.chime)
        self.w_follow.setValue(s.follow_up_sec)
        self.w_silence.setValue(s.end_silence_ms)
        self.w_brain.setValue(s.brainstorm_silence_ms)
        self.w_keep.setValue(s.llm_keep_alive_min)
        self.w_model.clear()
        models = self.ctx.llm.models() or ([s.llm_model] if s.llm_model else [])
        for m in models:
            self.w_model.addItem(m, m)
        self.w_model.setCurrentIndex(max(0, self.w_model.findData(s.llm_model)))
        self.w_hw.setText(getattr(self.ctx, "hardware_summary", "") or "")
        self._load_personas()
        self._load_memory()
        self._loading = False

    def _load_personas(self):
        self.w_plist.blockSignals(True)
        self.w_plist.clear()
        self._pkeys = []
        for item in self.ctx.personas.summary():
            it = QListWidgetItem(("●  " if item["active"] else "    ") + item["name"])
            self.w_plist.addItem(it)
            self._pkeys.append(item["key"])
        self.w_plist.blockSignals(False)
        act = self.ctx.personas.active_key
        if act in self._pkeys:
            self.w_plist.setCurrentRow(self._pkeys.index(act))
            self._persona_pick(self._pkeys.index(act))

    def _load_memory(self):
        self.w_apps.clear()
        for alias, info in self.ctx.memory.data.get("apps", {}).items():
            it = QListWidgetItem(f"{info.get('name', alias)}  →  {info.get('target')}")
            it.setData(Qt.UserRole, alias)
            self.w_apps.addItem(it)
        self.w_facts.clear()
        for f in self.ctx.memory.data.get("facts", []):
            self.w_facts.addItem(f)

    def _set(self, key, value):
        if self._loading:
            return
        if getattr(self.s, key) == value:
            return
        setattr(self.s, key, value)
        self.s.save()
        self.changed.emit(key)

    def _persona_pick(self, row):
        if row < 0 or row >= len(self._pkeys):
            return
        item = self.ctx.personas.items[self._pkeys[row]]
        self.w_pname.setText(item["name"])
        self.w_ptext.setPlainText(item["prompt"])

    def _persona_save(self):
        name = self.w_pname.text().strip() or "Yeni kişilik"
        text = self.w_ptext.toPlainText().strip()
        if not text:
            return
        self.ctx.personas.upsert(name, text)
        self._load_personas()

    def _persona_new(self):
        self.w_plist.clearSelection()
        self.w_pname.setText("")
        self.w_ptext.setPlainText("")
        self.w_pname.setFocus()

    def _persona_delete(self):
        row = self.w_plist.currentRow()
        if row < 0:
            return
        self.ctx.personas.delete(self._pkeys[row])
        self._load_personas()

    def _forget_app(self):
        it = self.w_apps.currentItem()
        if it:
            self.ctx.apps.forget(it.data(Qt.UserRole))
            self._load_memory()

    def _forget_fact(self):
        it = self.w_facts.currentItem()
        if it:
            facts = self.ctx.memory.data.get("facts", [])
            if it.text() in facts:
                facts.remove(it.text())
                self.ctx.memory.save()
            self._load_memory()

    def _helper_send(self):
        t = self.helper_input.text().strip()
        if t:
            self.helper_input.clear()
            self.helper_text.emit(t)

    def helper_user(self, text):
        it = QListWidgetItem("Sen: " + text)
        it.setForeground(Qt.gray)
        self.helper_log.addItem(it)
        self.helper_log.scrollToBottom()

    def helper_reply(self, text):
        self.helper_log.addItem(QListWidgetItem(text))
        self.helper_log.scrollToBottom()
