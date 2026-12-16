import collections
import logging
import queue
import threading
import time

import numpy as np
import sounddevice as sd

from . import devices

from . import wake as wakemod
from .vad import StreamingVad

log = logging.getLogger("yakupc.listener")

SR = 16000
FRAME = 512
FRAME_MS = FRAME * 1000 / SR


class Listener:
    def __init__(self, settings, cmd_stt, wake_stt, on_utterance, on_state, on_level=None, prompt_words=None):
        self.s = settings
        self.cmd_stt = cmd_stt
        self.wake_stt = wake_stt
        self.on_utterance = on_utterance
        self.on_state = on_state
        self.on_level = on_level
        self.prompt_words = prompt_words or (lambda: "")
        self.q = queue.Queue()
        self.vad = StreamingVad()
        self.mode = "sleep"
        self.deadline = None
        self.timeout = None
        self.long_form = False
        self.paused = False
        self.busy = False
        self.stream = None
        self.thread = None
        self.running = False
        self.lock = threading.RLock()
        self._last_level = 0.0
        self.error = None

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._loop, name="listener", daemon=True)
        self.thread.start()
        self._open_and_register()

    def _device(self):
        name = self.s.mic_device
        if not name:
            return None
        for i, d in enumerate(sd.query_devices()):
            if d["max_input_channels"] > 0 and d["name"] == name:
                return i
        return None

    def _open_stream(self):
        try:
            self.stream = sd.InputStream(samplerate=SR, channels=1, dtype="float32", blocksize=FRAME,
                                         device=self._device(), callback=self._cb)
            self.stream.start()
            self.error = None
        except Exception as e:
            self.error = str(e)
            log.error("mic open failed: %s", e)
            self.on_state("error")

    def _open_and_register(self):
        devices.register_input(self)
        self._open_stream()

    def restart_stream(self):
        try:
            if self.stream:
                self.stream.close()
        except Exception:
            pass
        self._open_stream()

    def stop(self):
        self.running = False
        devices.unregister_input(self)
        try:
            if self.stream:
                self.stream.close()
        except Exception:
            pass

    def _cb(self, indata, frames, t, status):
        self.q.put(indata[:, 0].copy())

    def sleep(self):
        with self.lock:
            self.mode = "sleep"
            self.deadline = None
            self.long_form = False
        self.on_state("sleep")

    def listen(self, timeout=None, long_form=False):
        with self.lock:
            self.mode = "listen"
            self.timeout = timeout
            self.deadline = time.monotonic() + timeout if timeout else None
            self.long_form = long_form
        self.on_state("listen")

    def _rearm(self):
        if self.mode == "listen" and self.timeout and not self.paused and not self.busy:
            self.deadline = time.monotonic() + self.timeout

    def set_paused(self, paused: bool):
        with self.lock:
            self.paused = paused
            if paused:
                self._drain = True
            else:
                self._rearm()

    def set_busy(self, busy: bool):
        with self.lock:
            self.busy = busy
            if not busy:
                self._rearm()

    def _loop(self):
        pre = collections.deque(maxlen=int(400 / FRAME_MS))
        seg = []
        in_speech = False
        silence = 0.0
        speech_ms = 0.0
        hot = False
        self._drain = False
        while self.running:
            try:
                frame = self.q.get(timeout=0.2)
            except queue.Empty:
                self._check_deadline(in_speech)
                continue
            if self.s.mic_gain != 1.0:
                frame = np.clip(frame * self.s.mic_gain, -1, 1)
            rms = float(np.sqrt(np.mean(frame ** 2)))
            if self.on_level and abs(rms - self._last_level) > 0.002:
                self._last_level = rms
                self.on_level(rms)
            with self.lock:
                paused = self.paused or self.busy or self.s.muted
                drain = self._drain
                self._drain = False
            if paused or drain:
                if seg or drain:
                    seg, in_speech, silence, speech_ms, hot = [], False, 0.0, 0.0, False
                    self.vad.reset()
                    pre.clear()
                continue
            p = self.vad(frame)
            speaking = p > (0.35 if in_speech else 0.55)
            if not in_speech:
                pre.append(frame)
                if speaking:
                    in_speech = True
                    seg = list(pre)
                    silence = 0.0
                    speech_ms = FRAME_MS
                    hot = self.mode == "listen"
                    if hot:
                        self.on_state("hearing")
                else:
                    self._check_deadline(False)
                continue
            seg.append(frame)
            if speaking:
                silence = 0.0
                speech_ms += FRAME_MS
            else:
                silence += FRAME_MS
            total_ms = len(seg) * FRAME_MS
            if not hot:
                if silence >= 450 or total_ms > 9000:
                    if speech_ms < 250:
                        seg, in_speech = [], False
                        pre.clear()
                        continue
                    audio = np.concatenate(seg)
                    head = audio[: SR * 7]
                    text = self._safe(self.wake_stt, head, self._wake_prompt(), fast=True)
                    hit = wakemod.match(text, self.s.wake_phrase, self.s.wake_alternatives) if text else None
                    log.info("wake check: %r -> %s", text, hit)
                    if not hit:
                        if total_ms > 9000 and silence < 450:
                            seg = seg[-int(1500 / FRAME_MS):]
                            continue
                        seg, in_speech = [], False
                        pre.clear()
                        continue
                    if hit.rest and len(hit.rest) >= 2:
                        hot = True
                        self.on_state("hearing")
                        continue
                    seg, in_speech = [], False
                    pre.clear()
                    self.on_state("wake")
                    self.listen(timeout=7)
                    continue
                continue
            limit = self.s.brainstorm_silence_ms if self.long_form else self.s.end_silence_ms
            if silence >= limit or total_ms > 120000:
                audio = np.concatenate(seg)
                seg, in_speech, hot = [], False, False
                pre.clear()
                if speech_ms < 200:
                    self.on_state("listen" if self.mode == "listen" else "sleep")
                    continue
                self.on_state("transcribing")
                text = self._safe(self.cmd_stt, audio, self._cmd_prompt())
                hit = wakemod.match(text, self.s.wake_phrase, self.s.wake_alternatives) if text else None
                if hit and len(text.split()) - len(hit.rest.split()) <= 3:
                    text = hit.rest
                log.info("utterance: %r", text)
                if text:
                    with self.lock:
                        self.busy = True
                        self.deadline = None
                    self.on_utterance(text)
                else:
                    if self.mode == "listen":
                        self.on_state("listen")
                    else:
                        self.on_state("sleep")

    def _check_deadline(self, in_speech):
        with self.lock:
            if self.mode == "listen" and self.deadline and not in_speech and not self.busy and not self.paused:
                if time.monotonic() > self.deadline:
                    self.mode = "sleep"
                    self.deadline = None
                    expired = True
                else:
                    expired = False
            else:
                expired = False
        if expired:
            self.on_state("timeout")

    def _wake_prompt(self):
        return self.s.wake_phrase.title() + "."

    def _cmd_prompt(self):
        extra = self.prompt_words()
        return f"{self.s.wake_phrase.title()}, {extra}".strip(", ")

    def _safe(self, stt, audio, prompt, fast=False):
        try:
            return stt.transcribe(audio, prompt=prompt, fast=fast)
        except Exception as e:
            log.exception("stt failed: %s", e)
            return ""
