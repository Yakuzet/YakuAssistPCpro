import logging
import logging.handlers
import sys
import threading
import time
import weakref

from PySide6.QtCore import QObject, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap, QRadialGradient
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import hardware
from .audio import tts as ttsmod
from .audio.listener import Listener
from .audio.stt import Transcriber
from .brain.agent import Agent
from .brain.llm import Llm
from .brain.persona import Personas
from .config import APP_NAME, LOGS, JsonStore, Settings
from .tools.apps import AppIndex
from .tools.youtube import YouTube
from .ui import theme
from .ui.panel import ChatPanel
from .ui.tour import Tour
from .ui.widget import DesktopWidget

log = logging.getLogger("yakupc")

COMMON_WORDS = "YouTube, Steam, Discord, Spotify, Chrome, Firefox, Edge, Counter-Strike, Valorant, Windows, indirilenler, belgeler, masaüstü"


def setup_logging():
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    h = logging.handlers.RotatingFileHandler(LOGS / "yakupc.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(h)
    if sys.stderr:
        s = logging.StreamHandler()
        s.setFormatter(logging.Formatter("%(asctime)s %(name)s: %(message)s"))
        root.addHandler(s)
    for noisy in ("httpx", "httpcore", "faster_whisper", "comtypes"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


class Bridge(QObject):
    sig_state = Signal(str)
    sig_level = Signal(float)
    sig_user = Signal(str)
    sig_assistant = Signal(str, bool)
    sig_panel = Signal(dict)
    sig_panel_visible = Signal(bool)
    sig_action = Signal(str, dict)
    sig_live = Signal(bool)
    sig_settings_changed = Signal()
    sig_session_ended = Signal()
    sig_open_settings = Signal()
    sig_tour = Signal()
    sig_listener_state = Signal(str)
    sig_utterance = Signal(str)
    sig_speaking = Signal(bool)
    sig_ready = Signal()
    sig_boot_status = Signal(str)

    def state(self, s): self.sig_state.emit(s)
    def user_text(self, t): self.sig_user.emit(t)
    def assistant_text(self, t, final): self.sig_assistant.emit(t, final)
    def panel(self, payload): self.sig_panel.emit(payload)
    def panel_visible(self, v): self.sig_panel_visible.emit(v)
    def action(self, tool, args): self.sig_action.emit(tool, args)
    def live(self, on): self.sig_live.emit(on)
    def settings_changed(self): self.sig_settings_changed.emit()
    def session_ended(self): self.sig_session_ended.emit()
    def open_settings(self): self.sig_open_settings.emit()
    def start_tour(self): self.sig_tour.emit()


def orb_icon(size=64):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    g = QRadialGradient(size * 0.38, size * 0.35, size * 0.7)
    g.setColorAt(0, QColor(200, 240, 255))
    g.setColorAt(0.45, QColor(92, 200, 255))
    g.setColorAt(1, QColor(110, 90, 230))
    p.setBrush(g)
    p.setPen(Qt.NoPen)
    p.drawEllipse(4, 4, size - 8, size - 8)
    p.end()
    return QIcon(pm)


class App(QObject):
    def __init__(self, qapp):
        super().__init__()
        self.qapp = qapp
        self.settings = Settings.load()
        self.memory = JsonStore("memory.json", {"apps": {}, "facts": [], "tour_done": False})
        self.personas = Personas()
        self.ui = Bridge()
        self.llm = Llm(self.settings)
        self.speaker = ttsmod.Speaker(self.settings, on_state=lambda sp: self.ui.sig_speaking.emit(sp),
                                      on_level=lambda v: self.ui.sig_level.emit(v / 9))
        self.apps = AppIndex(self.memory)
        self.youtube = YouTube(self.settings)
        self.listener = None
        self.agent = Agent(self.settings, self.llm, self.speaker, lambda: self.listener, self.apps, self.youtube,
                           self.memory, self.personas, self.ui)
        self.agent.on_setting_changed = lambda k, v: self.ui.sig_settings_changed.emit()
        from .tools.wawatch import Watcher
        self.watcher = Watcher(self._wa_notice)
        self.agent.watcher = self.watcher
        self.tour_active = False
        self.listen_mode = "sleep"
        self.settings_window = None
        self.hardware_summary = ""
        self.helper_pending = False

        self.widget = DesktopWidget(self.settings)
        self.panel = ChatPanel(self.settings)
        self.widget.companions.append(self.panel)
        self.panel.keep_on_top = lambda: self.widget.raised_for_talk
        self.tour = Tour(self)
        self._wire()
        self._tray()
        self.widget.show()
        self.apps.refresh_async()
        threading.Thread(target=self._boot, daemon=True, name="boot").start()

    def _wire(self):
        u, w, p = self.ui, self.widget, self.panel
        u.sig_state.connect(self._on_agent_state)
        u.sig_level.connect(w.set_level)
        u.sig_user.connect(self._on_user)
        u.sig_assistant.connect(self._on_assistant)
        u.sig_panel.connect(self._on_panel)
        u.sig_panel_visible.connect(lambda v: self.show_panel() if v else p.hide())
        u.sig_live.connect(self._on_live)
        u.sig_settings_changed.connect(self._on_settings_changed)
        u.sig_session_ended.connect(self._on_session_ended)
        u.sig_open_settings.connect(lambda: self.open_settings())
        u.sig_tour.connect(self.start_tour)
        u.sig_listener_state.connect(self._on_listener_state)
        u.sig_utterance.connect(self._on_utterance)
        u.sig_speaking.connect(self._on_speaking)
        u.sig_ready.connect(self._on_ready)
        u.sig_boot_status.connect(lambda t: (w.set_state("loading"), w.show_reply(t)))
        w.activate.connect(self.manual_listen)
        w.open_panel.connect(lambda: self.show_panel(activate=True))
        w.open_settings.connect(lambda: self.open_settings())
        w.toggle_mute.connect(self.toggle_mute)
        w.start_tour.connect(self.start_tour)
        w.quit.connect(self.quit)
        w.toggle_live.connect(self.toggle_live)
        p.send_text.connect(lambda t: self.agent.submit(t, "text"))
        p.mic.connect(self.manual_listen)
        p.toggle_live.connect(self.toggle_live)
        self.tour.finished.connect(self._tour_done)

    def _tray(self):
        self.tray = QSystemTrayIcon(orb_icon(), self.qapp)
        self.tray.setToolTip(APP_NAME)
        m = QMenu()
        m.addAction("Dinlemeye başla", self.manual_listen)
        m.addAction("Sohbet paneli", lambda: self.show_panel(activate=True))
        m.addAction("Ayarlar", lambda: self.open_settings())
        m.addAction("Mikrofonu kapat / aç", self.toggle_mute)
        m.addAction("Tanıtım turu", self.start_tour)
        m.addSeparator()
        m.addAction("Çıkış", self.quit)
        self.tray_menu = m
        self.tray.setContextMenu(m)
        self.tray.activated.connect(lambda r: self.show_panel(activate=True) if r == QSystemTrayIcon.Trigger else None)
        self.tray.show()

    def _ensure_plan(self):
        s = self.settings
        plan = hardware.plan()
        self.hardware_summary = plan.summary
        changed = False
        for key, val in (("stt_model", plan.stt_model), ("stt_device", plan.stt_device), ("stt_compute", plan.stt_compute),
                         ("wake_model", plan.wake_model), ("wake_device", plan.wake_device)):
            if not getattr(s, key):
                setattr(s, key, val)
                changed = True
        if not s.llm_model:
            models = self.llm.models()
            for cand in [plan.llm] + plan.llm_fallbacks:
                if cand in models:
                    s.llm_model = cand
                    changed = True
                    break
        if changed:
            s.save()
        return plan

    def _boot(self):
        try:
            self.ui.sig_boot_status.emit("Yapay zekâ hazırlanıyor…")
            self.llm.ensure_server()
            self._ensure_plan()
            self.ui.sig_boot_status.emit("Konuşma tanıma yükleniyor…")
            s = self.settings
            cmd = Transcriber.get(s.stt_model, s.stt_device, s.stt_compute)
            cmd.load()
            if s.wake_model == cmd.model_name and s.wake_device == cmd.device:
                wake = cmd
            else:
                wake = Transcriber.get(s.wake_model, s.wake_device, "int8" if s.wake_device == "cpu" else s.stt_compute)
                wake.load()
            self.ui.sig_boot_status.emit("Ses hazırlanıyor…")
            self.speaker.load()
            self.listener = Listener(
                s, cmd, wake,
                on_utterance=lambda t: self.ui.sig_utterance.emit(t),
                on_state=lambda st: self.ui.sig_listener_state.emit(st),
                on_level=lambda v: self.ui.sig_level.emit(v),
                prompt_words=self._prompt_words,
            )
            self.listener.start()
            self.ui.sig_ready.emit()
            self.watcher.ensure_running()
        except Exception as e:
            log.exception("boot failed")
            self.ui.sig_boot_status.emit(f"Başlatılamadı: {e}")
            self.ui.sig_state.emit("error")

    def _prompt_words(self):
        learned = [v.get("name", k) for k, v in self.memory.data.get("apps", {}).items()][:12]
        return ", ".join(learned + [COMMON_WORDS])[:300]

    def _on_ready(self):
        if self.listener and self.listener.error:
            self.widget.set_state("error")
            self.widget.show_reply("Mikrofon açılamadı: " + self.listener.error)
            return
        self.widget.set_state("sleep")
        self.widget.show_reply("")
        self.widget.show_user("")
        if not self.memory.data.get("tour_done"):
            QTimer.singleShot(800, self.start_tour)

    def _on_listener_state(self, st):
        if st == "wake":
            if self.settings.chime:
                ttsmod.chime("wake")
            self.llm.warm()
            self.tour.notify_wake()
            self._raise(True)
            self.widget.set_state("listen")
            return
        if st == "timeout":
            self.listen_mode = "sleep"
            if self.agent.busy():
                return
            threading.Thread(target=self.agent.on_listen_timeout, daemon=True).start()
            if not self.agent.live:
                self._raise(False)
                self.widget.set_state("sleep")
                self.widget.idle_later()
            return
        if st == "listen":
            self.listen_mode = "listen"
            if not self.speaker.busy() and not self.agent.busy():
                self.widget.set_state("listen")
            return
        if st == "sleep":
            self.listen_mode = "sleep"
            if not self.speaker.busy() and not self.agent.busy():
                self.widget.set_state("sleep")
                self._raise(False)
                self.widget.idle_later()
            return
        if st == "hearing":
            self.llm.warm()
            self._raise(True)
        self.widget.set_state(st)

    def _on_utterance(self, text):
        self.agent.submit(text, "voice")

    def _on_speaking(self, speaking):
        if self.listener:
            self.listener.set_paused(speaking)
        if speaking:
            self.widget.set_state("speaking")
        elif not self.agent.busy():
            self.widget.set_state("listen" if self.listen_mode == "listen" else "sleep")
            if self.listen_mode != "listen":
                self._raise(False)

    def _on_agent_state(self, st):
        self.widget.set_state(st)

    def _on_user(self, text):
        self.widget.show_user(text)
        self.panel.add_user(text)
        if self.settings_window and self.settings_window.isVisible() and self.agent.settings_context:
            self.settings_window.helper_user(text)

    def _on_assistant(self, text, final):
        self.widget.show_reply(text)
        self.panel.assistant(text, final)
        if final and self.settings_window and self.settings_window.isVisible() and self.agent.settings_context:
            self.settings_window.helper_reply(text)
            self.settings_window.load()

    def _on_panel(self, payload):
        self.panel.show_result(payload)
        self.show_panel()

    def _on_live(self, on):
        self.widget.set_live(on)
        self.panel.set_live(on)
        if on:
            self._raise(True)

    def _on_session_ended(self):
        self.widget.set_state("sleep")
        self._raise(False)
        self.widget.idle_later(8000)
        self.panel.note("Oturum kapandı · model bellekten atıldı")
        if self.settings.chime:
            ttsmod.chime("end")

    def _on_settings_changed(self):
        s = self.settings
        self.widget.place()
        self.widget.set_state(self.widget.state)
        if self.settings_window:
            self.settings_window.load()

    def _settings_key_changed(self, key):
        if key in ("corner", "widget_scale"):
            self.widget.place()
        if key == "mic_device" and self.listener:
            self.listener.restart_stream()
        if key == "muted":
            self.widget.btn_mute.setChecked(self.settings.muted)
        if key == "autostart":
            try:
                from . import autostart
                autostart.enable(self.settings.autostart)
            except Exception as e:
                log.warning("autostart change failed: %s", e)
        if key == "llm_model":
            self.llm.loaded = False
        self.widget.set_state(self.widget.state)

    def _raise(self, on):
        if on and not self.settings.raise_during_talk:
            return
        self.widget.raise_for_talk(on)

    def manual_listen(self):
        if not self.listener:
            return
        if self.listener.mode == "listen" or self.listener.busy:
            self.cancel_listen()
            return
        if self.settings.muted:
            self.toggle_mute()
        if self.settings.chime:
            ttsmod.chime("wake")
        self.llm.warm()
        self._raise(True)
        self.listener.listen(timeout=8)

    def cancel_listen(self):
        self.speaker.stop()
        if self.agent.live:
            self.agent.set_live(False)
        self.listener.sleep()
        self._raise(False)
        self.widget.idle_later(8000)
        if self.settings.chime:
            ttsmod.chime("end")

    def toggle_mute(self):
        self.settings.muted = not self.settings.muted
        self.settings.save()
        self.widget.btn_mute.setChecked(self.settings.muted)
        self.widget.set_state("sleep" if not self.settings.muted else "muted")

    def toggle_live(self):
        if self.agent.live:
            threading.Thread(target=self.agent.end_session, daemon=True).start()
            return
        self.agent.set_live(True)
        self.llm.warm()
        msg = "Canlı sohbet açık. Uyanma sözcüğü olmadan konuşabilirsin; bitirmek için tamam kapanabilirsin de."
        self.panel.assistant(msg, True)
        self.speaker.say(msg)
        if self.listener:
            self.listener.listen(timeout=300)

    def show_panel(self, activate=False):
        self.panel.present(self.widget.geometry(), activate=activate)

    def open_settings(self, section=None):
        if self.settings_window is None:
            from .ui.settings_window import SettingsWindow
            self.settings_window = SettingsWindow(self)
            sw = self.settings_window
            sw.changed.connect(self._settings_key_changed)
            sw.helper_text.connect(self._helper_text)
            sw.helper_mic.connect(self._helper_mic)
            sw.start_tour.connect(self.start_tour)
            sw.run_setup.connect(self.run_setup)
            sw.destroyed.connect(lambda: setattr(self, "settings_window", None))
        else:
            self.settings_window.load()
        if section:
            self.settings_window.show_section(section)
        self.settings_window.show()
        self.settings_window.raise_()
        self.settings_window.activateWindow()

    def close_settings(self):
        if self.settings_window:
            self.settings_window.hide()
        self.agent.settings_context = False

    def _helper_text(self, text):
        self.agent.settings_context = True
        self.agent.submit(text, "text")

    def _helper_mic(self):
        self.agent.settings_context = True
        self.manual_listen()

    def run_setup(self):
        try:
            from .ui.setup_wizard import SetupWizard
        except ImportError:
            self.panel.note("Kurulum sihirbazı bu sürümde yok")
            return
        self.wizard = SetupWizard(self.settings, rerun=True)
        self.wizard.show()

    def start_tour(self):
        if self.tour_active:
            return
        self.tour.start()

    def _tour_done(self):
        self.memory.data["tour_done"] = True
        self.memory.save()
        self.close_settings()

    def target_rect(self, name):
        if name == "widget":
            return self.widget.geometry()
        if name == "panel" and self.panel.isVisible():
            return self.panel.geometry()
        if name == "settings" and self.settings_window and self.settings_window.isVisible():
            g = self.settings_window.geometry()
            return QRect(g.right() - 330, g.top() + 60, 320, 200)
        return self.widget.geometry()

    def _wa_notice(self, ev):
        from .tools import wawatch
        rule = ev["rule"]
        if rule.get("sound"):
            wawatch.play(rule["sound"])
        if not rule.get("announce", True):
            return
        msg = f"{wawatch.from_suffix(ev['name'])} mesaj geldi."
        log.info("watch notice for a watched chat")
        self.ui.assistant_text(msg, True)
        self.speaker.say(msg)
        self.speaker.wait(15)
        lst = self.listener
        if lst and lst.mode != "listen" and not self.agent.busy():
            lst.listen(timeout=8)

    def quit(self):
        try:
            self.watcher.stop()
            self.speaker.stop()
            if self.listener:
                self.listener.stop()
            self.llm.unload()
            self.llm.stop_server()
        except Exception:
            pass
        self.tray.hide()
        self.qapp.quit()


def single_instance(qapp):
    sock = QLocalSocket()
    sock.connectToServer(APP_NAME)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(300)
        return None
    QLocalServer.removeServer(APP_NAME)
    server = QLocalServer()
    server.listen(APP_NAME)
    return server


def main():
    setup_logging()
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    qapp = QApplication(sys.argv)
    qapp.setApplicationName(APP_NAME)
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setStyleSheet(theme.STYLE)
    qapp.setWindowIcon(orb_icon())
    server = single_instance(qapp)
    if server is None:
        return 0
    settings = Settings.load()
    if not settings.setup_done:
        try:
            from .ui.setup_wizard import SetupWizard
        except ImportError:
            SetupWizard = None
        if SetupWizard is not None:
            holder = {}

            def done():
                holder["app"] = App(qapp)
                server.newConnection.connect(lambda: _on_second(server, holder["app"]))

            wiz = SetupWizard(settings, on_done=done)
            wiz.show()
            return qapp.exec()
    app = App(qapp)
    server.newConnection.connect(lambda: _on_second(server, app))
    return qapp.exec()


def _on_second(server, app):
    c = server.nextPendingConnection()
    if c:
        c.close()
    app.show_panel(activate=True)
