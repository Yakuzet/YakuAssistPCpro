import json
import os
import sys
import threading
from dataclasses import dataclass, field, asdict, fields
from pathlib import Path

APP_NAME = "YakuAssistPCpro"
VERSION = "0.1.0"


def _data_dir() -> Path:
    env = os.environ.get("YAKUPC_HOME")
    if env:
        return Path(env)
    if not getattr(sys, "frozen", False):
        return Path(__file__).resolve().parent.parent / "data"
    portable = Path(sys.executable).parent / "data"
    if (portable / ".portable").exists():
        return portable
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME


DATA = _data_dir()
MODELS = DATA / "models"
LOGS = DATA / "logs"
for _d in (DATA, MODELS, LOGS):
    _d.mkdir(parents=True, exist_ok=True)


@dataclass
class Settings:
    setup_done: bool = False
    wake_phrase: str = "hey yaku"
    wake_alternatives: list = field(default_factory=list)
    assistant_name: str = "Yaku"
    llm_model: str = ""
    llm_keep_alive_min: int = 5
    llm_host: str = "http://127.0.0.1:11434"
    stt_model: str = ""
    stt_device: str = ""
    stt_compute: str = ""
    wake_model: str = ""
    wake_device: str = ""
    mic_device: str = ""
    mic_gain: float = 1.0
    end_silence_ms: int = 900
    brainstorm_silence_ms: int = 1800
    follow_up_sec: int = 8
    tts_voice: str = "tr_TR-dfki-medium"
    tts_rate: float = 1.0
    tts_volume: float = 0.9
    tts_enabled: bool = True
    chime: bool = True
    raise_during_talk: bool = True
    autostart: bool = False
    corner: str = "top-right"
    widget_scale: float = 1.0
    preferred_browser: str = ""
    language: str = "tr"
    muted: bool = False

    @classmethod
    def load(cls) -> "Settings":
        p = DATA / "settings.json"
        s = cls()
        if p.exists():
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                names = {f.name for f in fields(cls)}
                for k, v in raw.items():
                    if k in names:
                        setattr(s, k, v)
            except Exception:
                pass
        return s

    def save(self):
        p = DATA / "settings.json"
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(p)


class JsonStore:
    def __init__(self, name: str, default):
        self.path = DATA / name
        self.lock = threading.RLock()
        self.data = default
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                pass

    def save(self):
        with self.lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.path)
