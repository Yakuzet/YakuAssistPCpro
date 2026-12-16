import logging
import queue
import re
import threading
import time

import numpy as np
import sounddevice as sd

from . import devices

from ..downloads import ensure_voice, voice_path

log = logging.getLogger("yakupc.tts")

_SENT = re.compile(r"(?<=[.!?…:;])\s+|\n+")


def clean(text: str) -> str:
    t = re.sub(r"[*_`#>\[\]]", "", text)
    t = re.sub(r"%\s?(\d+)", r"yüzde \1", t)
    t = re.sub(r"(\d+)\s?%", r"yüzde \1", t)
    t = re.sub(r"(\d+)[.,](\d+)\s?GB", r"\1 virgül \2 gigabayt", t)
    t = re.sub(r"\bGB\b", "gigabayt", t)
    t = re.sub(r"\bMB\b", "megabayt", t)
    t = re.sub(r"\bRAM\b", "ram", t)
    t = re.sub(r"\bCPU\b", "işlemci", t)
    t = re.sub(r"\bGPU\b", "ekran kartı", t)
    t = re.sub(r"https?://\S+", "bağlantı", t)
    t = re.sub(r"[\U0001F300-\U0001FAFF☀-➿]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def split_sentences(text: str) -> list:
    return [s.strip() for s in _SENT.split(text) if s and s.strip()]


class Speaker:
    def __init__(self, settings, on_state=None, on_level=None):
        self.s = settings
        self.on_state = on_state or (lambda speaking: None)
        self.on_level = on_level
        self.q = queue.Queue()
        self.voice = None
        self.voice_name = None
        self.gen = 0
        self.speaking = False
        self.lock = threading.Lock()
        threading.Thread(target=self._loop, daemon=True, name="tts").start()

    def load(self):
        name = self.s.tts_voice
        if self.voice is not None and self.voice_name == name:
            return
        from piper_tts import PiperVoice
        path = voice_path(name)
        if not path.exists():
            path = ensure_voice(name)
        self.voice = PiperVoice.load(str(path))
        self.voice_name = name

    def say(self, text: str, gen=None):
        if not text or not self.s.tts_enabled:
            return
        g = self.gen if gen is None else gen
        for s in split_sentences(clean(text)):
            self.q.put((g, s))

    def stop(self):
        with self.lock:
            self.gen += 1
        try:
            while True:
                self.q.get_nowait()
        except queue.Empty:
            pass

    def busy(self):
        return self.speaking or not self.q.empty()

    def wait(self, timeout=30):
        t0 = time.time()
        while self.busy() and time.time() - t0 < timeout:
            time.sleep(0.05)

    def _synth(self, text):
        from piper_tts import SynthesisConfig
        cfg = SynthesisConfig(length_scale=1.0 / max(0.5, self.s.tts_rate), volume=self.s.tts_volume)
        parts, sr = [], 22050
        for ch in self.voice.synthesize(text, syn_config=cfg):
            sr = ch.sample_rate
            parts.append(ch.audio_float_array.astype(np.float32))
        if not parts:
            return None, sr
        return np.concatenate(parts), sr

    def _loop(self):
        while True:
            g, text = self.q.get()
            if g != self.gen:
                continue
            try:
                self.load()
                audio, sr = self._synth(text)
            except Exception as e:
                log.exception("tts failed: %s", e)
                continue
            if audio is None or g != self.gen:
                continue
            if not self.speaking:
                self.speaking = True
                self.on_state(True)
            self._play(audio, sr, g)
            if self.q.empty():
                time.sleep(0.15)
                if self.q.empty():
                    self.speaking = False
                    self.on_state(False)

    def _play(self, audio, sr, g):
        pad = np.zeros(int(sr * 0.08), dtype=np.float32)
        audio = np.concatenate([audio, pad])
        block = int(sr * 0.04)
        devices.ensure_current()
        try:
            with sd.OutputStream(samplerate=sr, channels=1, dtype="float32") as out:
                for i in range(0, len(audio), block):
                    if g != self.gen:
                        break
                    chunk = audio[i:i + block]
                    if self.on_level:
                        self.on_level(float(np.sqrt(np.mean(chunk ** 2))) * 3)
                    out.write(chunk)
        except Exception as e:
            log.error("playback failed: %s", e)
        if self.on_level:
            self.on_level(0.0)


def chime(kind="wake", volume=0.25):
    sr = 22050
    if kind == "wake":
        freqs, dur = [(660, 0.07), (990, 0.11)], 0
    elif kind == "end":
        freqs = [(880, 0.07), (587, 0.12)]
    else:
        freqs = [(520, 0.09)]
    parts = []
    for f, d in freqs:
        t = np.linspace(0, d, int(sr * d), endpoint=False)
        env = np.minimum(1, np.minimum(t / 0.01, (d - t) / 0.03))
        parts.append((np.sin(2 * np.pi * f * t) * 0.6 + np.sin(4 * np.pi * f * t) * 0.15) * env)
    audio = (np.concatenate(parts) * volume).astype(np.float32)
    try:
        devices.ensure_current()
        sd.play(audio, sr)
    except Exception:
        pass
