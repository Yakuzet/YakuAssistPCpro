import logging
import os
import re
import threading
import time

import numpy as np

from ..config import JsonStore
from ..textmatch import name_score, norm
from . import messaging, uia, winput

log = logging.getLogger("yakupc.wawatch")

URL = re.compile(r"(https?://\S+|www\.\S+|\b\S+\.(com|net|org|io|tr|be|gg|ly|me|tv)(/\S*)?\b)", re.I)
MEDIA = re.compile(r"^(photo|video|gif|sticker|audio|voice message|document|contact|location|poll|"
                   r"fotoğraf|video|çıkartma|ses|sesli mesaj|belge|kişi|konum|anket)\b", re.I)
SKIP = re.compile(r"^(\d+\s*(unread|okunmamış).*|muted|pinned|sessize alındı|sabitlendi|typing…?|yazıyor…?)$", re.I)

SOUNDS = {
    "zil": [(988, 0.10), (1319, 0.10), (988, 0.10), (1319, 0.16)],
    "ding": [(1175, 0.28)],
    "pıt": [(740, 0.05), (1480, 0.06)],
    "melodi": [(523, 0.09), (659, 0.09), (784, 0.09), (1047, 0.18)],
    "kuş": [(2093, 0.05), (2637, 0.05), (2093, 0.05), (2637, 0.08)],
    "gong": [(392, 0.45)],
}


def tone(kind):
    sr = 22050
    parts = []
    for f, d in SOUNDS.get(kind, SOUNDS["ding"]):
        t = np.linspace(0, d, int(sr * d), endpoint=False)
        decay = np.exp(-t * (3.0 if d > 0.2 else 9.0))
        env = np.minimum(1, t / 0.005) * decay
        parts.append((np.sin(2 * np.pi * f * t) * 0.6 + np.sin(4 * np.pi * f * t) * 0.2 + np.sin(6 * np.pi * f * t) * 0.05) * env)
        parts.append(np.zeros(int(sr * 0.015)))
    return (np.concatenate(parts) * 0.35).astype(np.float32), sr


def play(kind):
    import sounddevice as sd
    from ..audio import devices
    audio, sr = tone(kind)
    try:
        devices.ensure_current()
        sd.play(audio, sr)
        sd.wait()
    except Exception as e:
        log.warning("sound failed: %s", e)


def sound_key(s):
    if not s:
        return None
    n = norm(s)
    if n in ("yok", "sessiz", "kapali", "none", "hic"):
        return None
    for k in SOUNDS:
        if norm(k) == n or norm(k) in n:
            return k
    return "ding"


def from_suffix(name):
    w = name.strip()
    low = w.lower()
    vowels = [c for c in low if c in "aeıioöuü"]
    back = not vowels or vowels[-1] in "aıou"
    hard = low[-1:] in "çfhkpsşt" if low else False
    return f"{w}'{'t' if hard else 'd'}{'a' if back else 'e'}n"


def is_text(preview):
    p = (preview or "").strip()
    m = re.match(r"^([^:/]{1,40}):\s+", p)
    if m and not re.search(r"https?$", m.group(1), re.I):
        p = p[m.end():]
    if MEDIA.match(p):
        return False
    rest = URL.sub(" ", p)
    return len(re.findall(r"[^\W\d_]", rest)) >= 2


def preview_of(title, when, texts):
    out = []
    seen_title = False
    for t in texts:
        if not t:
            continue
        if not seen_title and t == title:
            seen_title = True
            continue
        if t == when or SKIP.match(t) or messaging.WA_TIME.match(t):
            continue
        if t not in out:
            out.append(t)
    return " ".join(out).strip()


class Watcher:
    def __init__(self, announce):
        self.store = JsonStore("wa_watch.json", {"rules": []})
        self.announce = announce
        self.state = {}
        self.primed = False
        self.last = None
        self.interval = 6.0
        self._stop = threading.Event()
        self._thread = None
        self._started_wa = False

    @property
    def rules(self):
        return self.store.data.setdefault("rules", [])

    def add(self, name, only_text=False, sound=None, announce=True):
        name = name.strip()
        with self.store.lock:
            self.rules[:] = [r for r in self.rules if norm(r["name"]) != norm(name)]
            self.rules.append({"name": name, "only_text": bool(only_text), "sound": sound_key(sound) if sound else None,
                               "announce": bool(announce)})
            self.store.save()
        self.state.pop(norm(name), None)
        self.ensure_running()
        return self.rules[-1]

    def remove(self, name):
        with self.store.lock:
            before = len(self.rules)
            scored = [(name_score(name, r["name"]), r) for r in self.rules]
            keep = [r for s, r in scored if s < 0.85 and norm(r["name"]) != norm(name)]
            self.rules[:] = keep
            self.store.save()
            return before - len(keep)

    def describe(self, r):
        bits = [r["name"]]
        if r.get("only_text"):
            bits.append("yalnızca yazılı mesajlar")
        bits.append(f"ses: {r['sound']}" if r.get("sound") else "sessiz, yalnızca söyler")
        return ", ".join(bits)

    def ensure_running(self):
        if self.rules and not (self._thread and self._thread.is_alive()):
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True, name="wawatch")
            self._thread.start()

    def stop(self):
        self._stop.set()

    def _rule_for(self, title):
        best, score = None, 0.0
        for r in self.rules:
            s = 1.0 if norm(r["name"]) == norm(title) else name_score(r["name"], title)
            if s > score:
                best, score = r, s
        return best if score >= 0.85 else None

    def _window(self):
        import win32con
        import win32gui
        h = messaging._wa_window()
        if not h:
            if self._started_wa:
                return None
            self._started_wa = True
            fg = winput.foreground()
            try:
                os.startfile("whatsapp:")
            except Exception:
                return None
            t0 = time.time()
            while time.time() - t0 < 25 and not h:
                time.sleep(0.5)
                h = messaging._wa_window()
            if not h:
                return None
            time.sleep(2.0)
            win32gui.ShowWindow(h, win32con.SW_SHOWMINNOACTIVE)
            if fg:
                winput.focus(fg)
            return h
        if not win32gui.IsWindowVisible(h):
            win32gui.ShowWindow(h, win32con.SW_SHOWMINNOACTIVE)
            time.sleep(1.5)
        return h

    def snapshot(self, h):
        grid = uia.find(uia.root(h), ("DataGridControl",), r"^(chat list|sohbet listesi)", deadline=3.0, depth=50)
        if not grid:
            return None
        out = {}
        for row in uia.find_all(grid, ("DataItemControl",), None, deadline=3.0, depth=8, limit=40):
            full = row.Name or ""
            texts = [(c.Name or "").strip() for c in uia.find_all(row, ("TextControl", "GroupControl", "ButtonControl", "ImageControl"),
                                                                  None, deadline=1.0, depth=12)]
            title = next((t for t in texts if t and full.startswith(t)), "")
            if not title or messaging.WA_HEADER.match(title) or norm(title) in out:
                continue
            when = next((t for t in texts if messaging.WA_TIME.match(t)), "")
            m = messaging.WA_UNREAD.search(" ".join(texts + [full]))
            out[norm(title)] = {"name": title, "when": when, "unread": int(m.group(1)) if m else 0,
                                "preview": preview_of(title, when, texts)}
        return out

    def check(self, snap):
        events = []
        for key, e in snap.items():
            rule = self._rule_for(e["name"])
            if not rule:
                continue
            prev = self.state.get(key)
            self.state[key] = e
            if not self.primed or not e["unread"]:
                continue
            new = prev is None or e["unread"] > prev["unread"] or (e["preview"] != prev["preview"] and e["unread"] >= prev["unread"])
            if not new:
                continue
            text = is_text(e["preview"])
            if rule.get("only_text") and not text:
                log.info("watch: link/media from watched chat skipped")
                continue
            events.append({"name": e["name"], "rule": rule, "preview": e["preview"], "text": text,
                           "unread": e["unread"], "at": time.time()})
        self.primed = True
        return events

    def _loop(self):
        log.info("wa watcher started (%d rules)", len(self.rules))
        while not self._stop.is_set() and self.rules:
            try:
                h = self._window()
                snap = self.snapshot(h) if h else None
                if snap:
                    for ev in self.check(snap):
                        self.last = ev
                        self.announce(ev)
            except Exception as e:
                log.warning("watch poll failed: %s", e)
            self._stop.wait(self.interval)
        log.info("wa watcher stopped")

    def say_last(self):
        ev = self.last
        if not ev or time.time() - ev["at"] > 900:
            return None
        p = ev["preview"].strip()
        if not p:
            return f"{from_suffix(ev['name'])} gelen mesajı göremedim, WhatsApp'tan bakman gerekecek."
        if not ev["text"]:
            return f"{ev['name']} bir bağlantı ya da dosya göndermiş: {p}"
        return f"{ev['name']} şunu yazmış: {p}"
