import logging
import os
import re
import sys
import threading
from pathlib import Path

import numpy as np

from ..config import MODELS
from ..textmatch import name_score, norm

log = logging.getLogger("yakupc.stt")

HALLUCINATIONS = [
    "altyazi", "abone ol", "izlediginiz icin tesekkur", "m k", "mk", "begenmeyi unutmayin",
    "bir sonraki videoda", "devam edecek", "alkis", "subtitles",
    "thank you for watching", "amara org",
]


def _add_cuda_dll_paths():
    if sys.platform != "win32":
        return
    roots = [Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"]
    if getattr(sys, "frozen", False):
        roots.append(Path(sys._MEIPASS) / "nvidia")
    for root in roots:
        if root.exists():
            for bin_dir in root.glob("*/bin"):
                try:
                    os.add_dll_directory(str(bin_dir))
                except OSError:
                    pass
                os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")


_add_cuda_dll_paths()


class Transcriber:
    _cache = {}
    _cache_lock = threading.Lock()

    def __init__(self, model: str, device: str, compute: str):
        self.model_name, self.device, self.compute = model, device, compute
        self.lock = threading.Lock()
        self.model = None

    @classmethod
    def get(cls, model, device, compute):
        key = (model, device, compute)
        with cls._cache_lock:
            if key not in cls._cache:
                cls._cache[key] = cls(model, device, compute)
            return cls._cache[key]

    def load(self):
        if self.model is not None:
            return
        from faster_whisper import WhisperModel
        from ..downloads import whisper_path
        root = MODELS / "whisper"
        root.mkdir(parents=True, exist_ok=True)

        def source(name):
            local = whisper_path(name)
            return str(local) if local else name

        try:
            self.model = WhisperModel(source(self.model_name), device=self.device, compute_type=self.compute,
                                      download_root=str(root))
            self.transcribe(np.zeros(16000, dtype=np.float32), prompt="")
        except Exception as e:
            if self.device != "cuda":
                raise
            log.warning("cuda whisper failed (%s), falling back to cpu", e)
            self.device, self.compute = "cpu", "int8"
            if self.model_name in ("large-v3", "large-v3-turbo", "medium"):
                self.model_name = "small"
            self.model = WhisperModel(source(self.model_name), device="cpu", compute_type="int8", download_root=str(root))

    @staticmethod
    def _echoes(text, prompt):
        words = norm(text).split()
        return bool(words) and set(words) <= set(norm(prompt).split())

    def transcribe(self, audio: np.ndarray, prompt: str = "", language: str = "tr", fast: bool = False) -> str:
        self.load()
        with self.lock:
            segments, info = self.model.transcribe(
                audio, language=language, beam_size=1 if fast else 5, best_of=1,
                temperature=0.0, condition_on_previous_text=False, vad_filter=False,
                initial_prompt=prompt or None, without_timestamps=True,
                no_speech_threshold=0.6, log_prob_threshold=-1.0,
            )
            parts = []
            for s in segments:
                if s.no_speech_prob > 0.7 and s.avg_logprob < -0.8:
                    continue
                parts.append(s.text)
        text = " ".join(p.strip() for p in parts).strip()
        if prompt and self._echoes(text, prompt):
            plain = self.transcribe(audio, prompt="", language=language, fast=True)
            if not plain or name_score(plain, text) < 0.5:
                return ""
        n = norm(text)
        if not n or any(h == n or (h in n and len(n) < len(h) + 6) for h in HALLUCINATIONS):
            return ""
        if re.fullmatch(r"[\W_]*", text):
            return ""
        return text
