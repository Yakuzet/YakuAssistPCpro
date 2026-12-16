import logging
import os
import subprocess
import threading
import time
import urllib.parse
import winreg
from pathlib import Path

import psutil

from ..textmatch import name_score, norm
from . import winput

log = logging.getLogger("yakupc.web")

BROWSER_EXES = {
    "firefox": "firefox.exe", "chrome": "chrome.exe", "edge": "msedge.exe", "brave": "brave.exe",
    "opera": "opera.exe", "operagx": "opera.exe", "vivaldi": "vivaldi.exe", "zen": "zen.exe", "librewolf": "librewolf.exe",
}
ALIASES = {
    "firefox": "firefox", "mozilla": "firefox", "chrome": "chrome", "krom": "chrome", "google chrome": "chrome",
    "edge": "edge", "microsoft edge": "edge", "ec": "edge", "brave": "brave", "breyv": "brave", "opera": "opera",
    "opera gx": "operagx", "vivaldi": "vivaldi", "zen": "zen", "librewolf": "librewolf",
}
PROGID = {"firefox": "firefox", "chromehtml": "chrome", "msedgehtm": "edge", "bravehtml": "brave",
          "opera": "opera", "vivaldi": "vivaldi", "zen": "zen", "librewolf": "librewolf"}
SITES = {
    "github": "github.com", "eksi sozluk": "eksisozluk.com", "eksi": "eksisozluk.com", "reddit": "reddit.com",
    "twitter": "x.com", "x": "x.com", "instagram": "instagram.com", "facebook": "facebook.com", "linkedin": "linkedin.com",
    "gmail": "mail.google.com", "google drive": "drive.google.com", "drive": "drive.google.com", "google": "google.com",
    "chatgpt": "chatgpt.com", "claude": "claude.ai", "vikipedi": "tr.wikipedia.org", "wikipedia": "tr.wikipedia.org",
    "netflix": "netflix.com", "twitch": "twitch.tv", "amazon": "amazon.com.tr", "trendyol": "trendyol.com",
    "hepsiburada": "hepsiburada.com", "sahibinden": "sahibinden.com", "stack overflow": "stackoverflow.com",
    "whatsapp web": "web.whatsapp.com", "google haritalar": "maps.google.com", "haritalar": "maps.google.com",
    "ceviri": "translate.google.com", "google ceviri": "translate.google.com", "youtube": "youtube.com",
}


def known_site(name: str):
    best, url = 0.0, None
    for q in str(name).split("|"):
        q = norm(q).replace("'", " ").strip()
        q = q.removesuffix(" sitesi").removesuffix(" com").strip()
        for k, u in SITES.items():
            s = 1.0 if q == k else name_score(q, k) if len(k) > 3 else 0.0
            if s > best:
                best, url = s, u
    return url if best >= 0.88 else None


def installed_browsers() -> dict:
    out = {}
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Clients\StartMenuInternet") as root:
                i = 0
                while True:
                    try:
                        sub = winreg.EnumKey(root, i)
                    except OSError:
                        break
                    i += 1
                    try:
                        with winreg.OpenKey(root, sub + r"\shell\open\command") as k:
                            cmd = winreg.QueryValueEx(k, "")[0]
                        exe = cmd.split('"')[1] if cmd.startswith('"') else cmd[: cmd.lower().find(".exe") + 4]
                        stem = Path(exe).stem.lower()
                        key = next((b for b, e in BROWSER_EXES.items() if e[:-4] == stem), stem)
                        out.setdefault(key, exe)
                    except OSError:
                        continue
        except OSError:
            continue
    return out


def default_browser() -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice") as k:
            prog = winreg.QueryValueEx(k, "ProgId")[0].lower()
        for pre, name in PROGID.items():
            if prog.startswith(pre):
                return name
    except OSError:
        pass
    return "edge"


def browser_key(spoken: str):
    if not spoken:
        return None
    n = norm(spoken)
    for word in sorted(ALIASES, key=len, reverse=True):
        if word in n:
            return ALIASES[word]
    best = max(ALIASES, key=lambda w: name_score(n, w))
    return ALIASES[best] if name_score(n, best) > 0.75 else None


def browser_windows(key: str = None):
    exes = {BROWSER_EXES[key]} if key else set(BROWSER_EXES.values())
    out = []
    for h in winput.top_windows():
        try:
            pname = psutil.Process(winput.window_pid(h)).name().lower()
        except Exception:
            continue
        if pname in exes and winput.window_class(h) in ("MozillaWindowClass", "Chrome_WidgetWin_1"):
            l, t, r, b = winput.window_rect(h)
            if r - l > 300 and b - t > 200:
                out.append((h, pname, winput.window_title(h)))
    return out


def open_url(url: str, browser: str = None, new_window: bool = False):
    key = browser_key(browser) if browser else None
    if not key:
        os.startfile(url)
        return default_browser()
    exe = installed_browsers().get(key)
    if not exe:
        raise RuntimeError(f"{browser} yüklü görünmüyor")
    args = [exe]
    if new_window:
        args.append("--new-window")
    subprocess.Popen(args + [url])
    return key


def navigate(hwnd, url: str):
    winput.focus(hwnd)
    winput.press("ctrl+l")
    time.sleep(0.15)
    winput.type_text(url, delay=0.002)
    time.sleep(0.05)
    winput.press("enter")


def wait_window(pred, timeout=12.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        for w in browser_windows():
            if pred(w):
                return w
        time.sleep(0.3)
    return None


class Scroller:
    def __init__(self):
        self.stop_evt = threading.Event()
        self.thread = None
        self.saved_cursor = None

    @property
    def active(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, hwnd, direction="down", speed="normal", seconds=90):
        self.stop()
        self.stop_evt = threading.Event()
        winput.focus(hwnd)
        l, t, r, b = winput.window_rect(hwnd)
        self.saved_cursor = winput.cursor()
        winput.move((l + r) // 2, t + (b - t) * 2 // 3)
        step, delay = {"slow": (40, 0.09), "normal": (120, 0.12), "fast": (240, 0.08)}.get(speed, (120, 0.12))
        sign = -1 if direction == "down" else 1
        evt = self.stop_evt

        def run():
            t0 = time.time()
            while not evt.is_set() and time.time() - t0 < seconds:
                winput.wheel(sign * step)
                evt.wait(delay)

        self.thread = threading.Thread(target=run, daemon=True, name="scroller")
        self.thread.start()

    def stop(self):
        was = self.active
        self.stop_evt.set()
        if self.thread:
            self.thread.join(timeout=1)
        self.thread = None
        return was

    def once(self, hwnd, direction="down", amount=5):
        winput.focus(hwnd)
        l, t, r, b = winput.window_rect(hwnd)
        old = winput.cursor()
        winput.move((l + r) // 2, t + (b - t) * 2 // 3)
        for _ in range(amount):
            winput.wheel((-1 if direction == "down" else 1) * 120)
            time.sleep(0.03)
        winput.move(*old)


def youtube_search_url(q: str) -> str:
    return "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(q)
