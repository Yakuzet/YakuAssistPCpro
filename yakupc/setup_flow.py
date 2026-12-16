import inspect
import logging
import os
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .config import DATA, MODELS

log = logging.getLogger("yakupc.setup")

NO_WINDOW = 0x08000000
OLLAMA_URL = "https://ollama.com/download/OllamaSetup.exe"

CONSENT_TEXT = (
    "Yapay zekâ modelini çalıştırmak için Ollama gerekiyor ve bu bilgisayarda bulunamadı.\n\n"
    "Kurulum, resmi Ollama Windows yükleyicisini (OllamaSetup.exe, yaklaşık 1 GB) ollama.com adresinden "
    "indirip yalnızca senin kullanıcı hesabına sessizce kuracak. Yönetici izni istemez; Ollama daha sonra "
    "Windows'un 'Uygulamalar' bölümünden kaldırılabilir.\n\n"
    "Ollama'yı indirip kurmama izin veriyor musun?"
)


class Cancelled(Exception):
    pass


@dataclass
class Step:
    key: str
    title: str
    done: bool = False
    state: str = "pending"
    detail: str = ""
    error: str = ""

    def __getitem__(self, name):
        return getattr(self, name)

    def get(self, name, default=None):
        return getattr(self, name, default)


TITLES = [
    ("hardware", "Donanım algılanıyor"),
    ("ollama", "Ollama kurulumu"),
    ("server", "Ollama sunucusu başlatılıyor"),
    ("llm", "Dil modeli indiriliyor"),
    ("voice", "Türkçe ses indiriliyor"),
    ("whisper", "Konuşma tanıma modeli indiriliyor"),
    ("settings", "Ayarlar kaydediliyor"),
]


def _ollama_models_dir() -> Path:
    env = os.environ.get("OLLAMA_MODELS")
    return Path(env) if env else Path.home() / ".ollama" / "models"


def _manifest_path(name: str) -> Path:
    model, _, tag = name.partition(":")
    tag = tag or "latest"
    parts = model.split("/")
    if len(parts) == 1:
        parts = ["registry.ollama.ai", "library", parts[0]]
    elif len(parts) == 2:
        parts = ["registry.ollama.ai"] + parts
    return _ollama_models_dir().joinpath("manifests", *parts, tag)


def _dir_size(path: Path) -> int:
    total = 0
    for p in path.rglob("*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            pass
    return total


class SetupFlow:
    consent_text = CONSENT_TEXT

    def __init__(self, settings, detect: bool = True):
        self.settings = settings
        self.steps = [Step(k, t) for k, t in TITLES]
        self._by_key = {s.key: s for s in self.steps}
        self.plan = None
        self.chosen_llm = ""
        self._cancel = threading.Event()
        self._thread = None
        self._llm = None
        self._cb = {}
        if detect:
            self.detect()

    def step(self, key: str) -> Step:
        return self._by_key[key]

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def all_done(self) -> bool:
        return all(s.done for s in self.steps)

    def requires_consent(self, step_key: str) -> bool:
        return step_key == "ollama" and not self.step("ollama").done

    def consent_text_for(self, step_key: str) -> str:
        return self.consent_text if step_key == "ollama" else ""

    def cancel(self):
        self._cancel.set()

    def llm(self):
        if self._llm is None:
            from .brain.llm import Llm
            self._llm = Llm(self.settings)
        return self._llm

    def detect(self):
        from .brain.llm import ollama_exe
        from .downloads import voice_path, whisper_cached
        hw = self.step("hardware")
        if self.plan is None:
            from .hardware import plan
            self.plan = plan()
        hw.detail = self.plan.summary
        self._mark(hw, True)
        self._mark(self.step("ollama"), ollama_exe() is not None)
        srv = self.step("server")
        self._mark(srv, self.step("ollama").done and self.llm().alive())
        installed = self._installed_llm()
        lm = self.step("llm")
        if installed:
            self.chosen_llm = installed
            lm.detail = installed
        self._mark(lm, bool(installed))
        onnx = voice_path(self.settings.tts_voice)
        self._mark(self.step("voice"), onnx.exists() and Path(str(onnx) + ".json").exists())
        self._mark(self.step("whisper"), all(whisper_cached(m) for m in self._whisper_models()))
        st = self.step("settings")
        self._mark(st, bool(self.settings.setup_done) and all(s.done for s in self.steps if s.key != "settings"))
        return self.steps

    def _mark(self, step: Step, done: bool):
        step.done = bool(done)
        step.state = "done" if done else "pending"

    def _llm_candidates(self) -> list:
        out = []
        for n in [self.settings.llm_model, self.plan.llm, *self.plan.llm_fallbacks]:
            if n and n not in out:
                out.append(n)
        return out

    def _has_llm(self, name: str) -> bool:
        llm = self.llm()
        if llm.alive():
            if llm.has_model(name):
                return True
        return _manifest_path(name).exists()

    def _installed_llm(self) -> str:
        for n in self._llm_candidates():
            if self._has_llm(n):
                return n
        return ""

    def _resolved(self) -> dict:
        s, p = self.settings, self.plan
        return {
            "stt_model": s.stt_model or p.stt_model,
            "stt_device": s.stt_device or p.stt_device,
            "stt_compute": s.stt_compute or p.stt_compute,
            "wake_model": s.wake_model or p.wake_model,
            "wake_device": s.wake_device or p.wake_device,
        }

    def _whisper_models(self) -> list:
        r = self._resolved()
        return list(dict.fromkeys([r["stt_model"], r["wake_model"]]))

    def run_all(self, on_step=None, on_progress=None, on_done=None, on_error=None, consent=None):
        if self.running:
            return self._thread
        self._cancel.clear()
        self._cb = {"step": on_step, "progress": on_progress, "done": on_done, "error": on_error, "consent": consent}
        self._thread = threading.Thread(target=self._run, daemon=True, name="setup-flow")
        self._thread.start()
        return self._thread

    def _emit(self, name, *args):
        fn = self._cb.get(name)
        if fn is None:
            return None
        try:
            return fn(*args)
        except Exception as e:
            log.warning("setup callback %s failed: %s", name, e)
            return None

    def _progress(self, key: str, fraction, text: str = ""):
        if self._cancel.is_set():
            raise Cancelled()
        f = 0.0 if fraction is None else max(0.0, min(1.0, float(fraction)))
        self._emit("progress", key, f, text)

    def _check(self):
        if self._cancel.is_set():
            raise Cancelled()

    def _run(self):
        current = None
        try:
            if self.plan is None:
                self.detect()
            order = [
                ("hardware", self._do_hardware),
                ("ollama", self._do_ollama),
                ("server", self._do_server),
                ("llm", self._do_llm),
                ("voice", self._do_voice),
                ("whisper", self._do_whisper),
                ("settings", self._do_settings),
            ]
            for key, fn in order:
                self._check()
                step = self.step(key)
                current = step
                if step.done and key not in ("settings",):
                    step.state = "skipped"
                    self._emit("step", step)
                    continue
                step.state = "running"
                step.error = ""
                self._emit("step", step)
                fn(step)
                step.done = True
                step.state = "done"
                self._progress(key, 1.0, step.detail)
                self._emit("step", step)
            current = None
            self._emit("done")
        except Cancelled:
            if current is not None:
                current.state = "pending"
                current.error = "İptal edildi"
                self._emit("step", current)
            self._emit("error", current.key if current else "", "Kurulum iptal edildi.")
        except Exception as e:
            log.exception("setup step failed")
            msg = str(e) or e.__class__.__name__
            if current is not None:
                current.state = "error"
                current.error = msg
                self._emit("step", current)
            self._emit("error", current.key if current else "", msg)

    def _do_hardware(self, step: Step):
        from .hardware import plan
        self._progress("hardware", 0.1, "Ekran kartı ve bellek kontrol ediliyor")
        self.plan = plan()
        step.detail = self.plan.summary

    def _ask_consent(self, key: str) -> bool:
        fn = self._cb.get("consent")
        if fn is None:
            return False
        text = self.consent_text_for(key)
        try:
            params = [p for p in inspect.signature(fn).parameters.values()
                      if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD, p.VAR_POSITIONAL)]
            nargs = 2 if any(p.kind == p.VAR_POSITIONAL for p in params) else len(params)
        except (TypeError, ValueError):
            nargs = 2
        try:
            if nargs >= 2:
                return bool(fn(key, text))
            if nargs == 1:
                return bool(fn(key))
            return bool(fn())
        except Exception as e:
            log.warning("consent callback failed: %s", e)
            return False

    def _do_ollama(self, step: Step):
        from .brain.llm import ollama_exe
        from .downloads import fetch
        if ollama_exe():
            return
        if not self._ask_consent("ollama"):
            raise RuntimeError("Ollama kurulumuna izin verilmedi. Asistan Ollama olmadan çalışamaz.")
        self._check()
        dest = DATA / "downloads" / "OllamaSetup.exe"
        self._progress("ollama", 0.0, "Ollama yükleyicisi indiriliyor")
        fetch(OLLAMA_URL, dest, lambda f: self._progress("ollama", f * 0.8, f"Ollama indiriliyor %{int(f * 100)}"))
        self._progress("ollama", 0.8, "Ollama kuruluyor")
        proc = subprocess.Popen([str(dest), "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES"],
                                creationflags=NO_WINDOW)
        t0 = time.time()
        while proc.poll() is None:
            el = time.time() - t0
            self._emit("progress", "ollama", min(0.98, 0.8 + el / 600), "Ollama kuruluyor")
            time.sleep(0.5)
        if proc.returncode != 0:
            raise RuntimeError(f"Ollama kurulumu başarısız oldu (kod {proc.returncode}).")
        t0 = time.time()
        while not ollama_exe() and time.time() - t0 < 30:
            time.sleep(0.5)
        if not ollama_exe():
            raise RuntimeError("Ollama kuruldu ama çalıştırılabilir dosyası bulunamadı.")
        try:
            dest.unlink(missing_ok=True)
        except OSError:
            pass
        step.detail = "Ollama kuruldu"

    def _do_server(self, step: Step):
        self._progress("server", 0.2, "Ollama sunucusu başlatılıyor")
        if not self.llm().ensure_server(wait=60):
            raise RuntimeError("Ollama sunucusu başlatılamadı.")
        step.detail = "Sunucu çalışıyor"

    def _do_llm(self, step: Step):
        llm = self.llm()
        last = None
        for name in self._llm_candidates():
            self._check()
            if self._has_llm(name):
                self.chosen_llm = name
                step.detail = name
                return
            state = {"f": 0.0}

            def cb(frac, status, name=name, state=state):
                if frac is not None:
                    state["f"] = frac
                txt = f"{name}: %{int(state['f'] * 100)}" if frac is not None else f"{name}: {status}"
                self._progress("llm", state["f"], txt)

            try:
                self._progress("llm", 0.0, f"{name} indiriliyor")
                llm.pull(name, cb)
                self.chosen_llm = name
                step.detail = name
                return
            except Cancelled:
                raise
            except Exception as e:
                log.warning("pull %s failed: %s", name, e)
                last = e
        raise RuntimeError(f"Dil modeli indirilemedi: {last}")

    def _do_voice(self, step: Step):
        from .downloads import ensure_voice
        voice = self.settings.tts_voice
        self._progress("voice", 0.0, f"{voice} indiriliyor")
        ensure_voice(voice, lambda f: self._progress("voice", f, f"{voice}: %{int(f * 100)}"))
        step.detail = voice

    def _whisper_total(self, model: str):
        try:
            from faster_whisper.utils import _MODELS
            from huggingface_hub import HfApi
            repo = _MODELS.get(model, model)
            info = HfApi().model_info(repo, files_metadata=True)
            want = ("config.json", "preprocessor_config.json", "model.bin", "tokenizer.json")
            total = sum((f.size or 0) for f in info.siblings
                        if f.rfilename in want or f.rfilename.startswith("vocabulary"))
            return repo, total
        except Exception:
            return None, 0

    def _do_whisper(self, step: Step):
        from .downloads import ensure_whisper, whisper_cached
        models = [m for m in self._whisper_models() if not whisper_cached(m)]
        root = MODELS / "whisper"
        root.mkdir(parents=True, exist_ok=True)
        for i, model in enumerate(models):
            self._check()
            base = i / len(models)
            span = 1 / len(models)
            repo, total = self._whisper_total(model)
            folder = root / ("models--" + repo.replace("/", "--")) if repo else None
            start = _dir_size(folder) if folder and folder.exists() else 0
            stop = threading.Event()

            def watch(model=model, folder=folder, start=start, total=total, base=base, span=span):
                while not stop.wait(0.7):
                    if not folder or not total or not folder.exists():
                        continue
                    got = max(0, _dir_size(folder) - start)
                    f = min(0.99, got / total)
                    self._emit("progress", "whisper", base + f * span,
                               f"{model}: {got / 1e6:.0f} / {total / 1e6:.0f} MB")

            t = threading.Thread(target=watch, daemon=True, name="whisper-watch")
            t.start()
            try:
                self._progress("whisper", base, f"{model} indiriliyor")
                ensure_whisper(model, lambda f, model=model, base=base, span=span:
                               self._progress("whisper", base + f * span, f"{model}: %{int(f * 100)}"))
            finally:
                stop.set()
                t.join(timeout=2)
        step.detail = ", ".join(self._whisper_models())

    def _do_settings(self, step: Step):
        s = self.settings
        r = self._resolved()
        s.llm_model = self.chosen_llm or s.llm_model or self.plan.llm
        for k, v in r.items():
            setattr(s, k, v)
        s.setup_done = True
        s.save()
        step.detail = "Kurulum tamamlandı"
