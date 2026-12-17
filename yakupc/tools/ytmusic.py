import logging
import os
import re
import shlex
import subprocess
import threading
import time
from pathlib import Path

from ..textmatch import name_score, norm
from . import web, winput

log = logging.getLogger("yakupc.ytmusic")

HOME = "https://music.youtube.com/"
SURE = 0.9
_lock = threading.Lock()


def _shortcut_dirs():
    appdata = Path(os.environ.get("APPDATA", ""))
    progdata = Path(os.environ.get("ProgramData", r"C:\ProgramData"))
    return [appdata / r"Microsoft\Windows\Start Menu\Programs",
            appdata / r"Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar",
            progdata / r"Microsoft\Windows\Start Menu\Programs",
            Path.home() / "Desktop"]


def find_shortcut():
    try:
        import win32com.client
        shell = win32com.client.Dispatch("WScript.Shell")
    except Exception:
        return None
    for d in _shortcut_dirs():
        if not d.exists():
            continue
        for lnk in d.rglob("*.lnk"):
            if "music" not in lnk.stem.lower():
                continue
            try:
                sc = shell.CreateShortcut(str(lnk))
            except Exception:
                continue
            args = sc.Arguments or ""
            if "music.youtube.com" in args or "--app-id" in args:
                return sc.TargetPath, args
    return None


def _launch(url):
    sc = find_shortcut()
    if sc:
        target, args = sc
        if "music.youtube.com" in args:
            parts = shlex.split(args, posix=False)
            parts = [url if "music.youtube.com" in p else p.strip('"') for p in parts]
            subprocess.Popen([target] + parts)
            return "uygulama"
        subprocess.Popen([target] + shlex.split(args, posix=False))
        return "uygulama"
    web.open_url(url, None, new_window=True)
    return "tarayıcı"


def window():
    for h in winput.top_windows():
        t = winput.window_title(h)
        if "youtube music" in t.lower():
            return h
    return None


def open_app(url=HOME):
    h = window()
    if h:
        winput.focus(h)
        return h, "zaten açık"
    how = _launch(url)
    for _ in range(60):
        time.sleep(0.25)
        h = window()
        if h:
            winput.focus(h)
            time.sleep(1.5)
            return h, how
    return None, how


def _controls(h, types=("HyperlinkControl",), deadline=4.0):
    import uiautomation as auto
    out = []
    with _lock:
        auto.SetGlobalSearchTimeout(1)
        root = auto.ControlFromHandle(h)
        t0 = time.time()
        for c, _ in auto.WalkControl(root, includeTop=False, maxDepth=45):
            if time.time() - t0 > deadline:
                break
            try:
                if c.ControlTypeName in types:
                    out.append(c)
            except Exception:
                continue
    return out


def _href(c):
    try:
        return c.GetLegacyIAccessiblePattern().Value or ""
    except Exception:
        return ""


def _invoke(c):
    with _lock:
        for fn in (lambda: c.GetLegacyIAccessiblePattern().DoDefaultAction(), lambda: c.GetInvokePattern().Invoke()):
            try:
                fn()
                return True
            except Exception:
                continue
    try:
        r = c.BoundingRectangle
        old = winput.cursor()
        winput.click(r.xcenter(), r.ycenter())
        winput.move(*old)
        return True
    except Exception:
        return False


def playlists(h):
    seen, out = set(), []
    for c in _controls(h):
        href = _href(c)
        if "list=" not in href:
            continue
        name = (c.Name or "").strip()
        k = norm(name)
        if len(k) < 2 or k in seen:
            continue
        seen.add(k)
        out.append((name, c, href))
    return out


def _best(name, items):
    scored = sorted(((max(name_score(name, n), 0.95 if norm(name) == norm(n) else 0), n, c, href) for n, c, href in items),
                    key=lambda x: -x[0])
    if not scored or scored[0][0] < 0.62:
        return None, []
    close = [x for x in scored[1:] if scored[0][0] - x[0] < 0.03]
    if close:
        return None, [scored[0][1]] + [x[1] for x in close[:4]]
    if scored[0][0] < SURE:
        return None, [x[1] for x in scored[:4] if x[0] >= 0.62]
    return scored[0], []


def _press_play(h, shuffle=False, timeout=6.0):
    want = r"^(karıştır|shuffle)" if shuffle else r"^(oynat|play|tümünü oynat|play all)\b"
    import win32gui
    t0 = time.time()
    while time.time() - t0 < timeout:
        wl, wt, wr, wb = win32gui.GetWindowRect(h)
        limit = wt + (wb - wt) * 0.75
        for c in _controls(h, ("ButtonControl",), deadline=2.5):
            n = (c.Name or "").strip().lower()
            if re.match(want, n) and "(k)" not in n:
                r = c.BoundingRectangle
                if r.width() > 0 and r.height() > 0 and r.top < limit:
                    return _invoke(c)
        time.sleep(0.6)
    return False


def _library(h):
    items, last, t0 = [], -1, time.time()
    while time.time() - t0 < 8:
        items = playlists(h)
        if items and len(items) == last:
            break
        last = len(items)
        time.sleep(0.8)
    return items


def _show_library(h):
    for c in _controls(h, ("HyperlinkControl", "ListItemControl", "TabItemControl"), deadline=3.0):
        href = _href(c)
        if href.rstrip("/").endswith("/library") or re.match(r"^(kitaplık|library)$", (c.Name or "").strip(), re.I):
            if _invoke(c):
                return
    winput.focus(h)
    winput.press("esc")
    time.sleep(0.1)
    winput.press("ctrl+l")
    time.sleep(0.2)
    winput.type_text(HOME + "library/playlists", delay=0.002)
    winput.press("enter")


def play_playlist(name, shuffle=False):
    h, how = open_app(HOME + "library/playlists")
    if not h:
        return {"ok": False, "msg": "YouTube Music penceresi açılamadı"}
    items = _library(h)
    if not items:
        _show_library(h)
        time.sleep(2.0)
        items = _library(h)
    hit, options = _best(name, items)
    if not hit and not options:
        _search(h, name)
        found = playlists(h)
        hit, options = _best(name, found)
        if not hit and not options:
            return {"ok": False, "msg": f"'{name}' adlı playlisti ne kitaplığında ne aramada bulabildim; aramayı ekranda bıraktım"}
    if not hit:
        exact = any(norm(o) == norm(name) for o in options)
        msg = ("bu adda birden fazla playlist var: " if exact else f"'{name}' adlı playlist yok, benzerleri: ") + \
            ", ".join(f"'{o}'" for o in options) + ". Bu adları aynen yazıp say, hangisini açayım diye sor"
        return {"ok": False, "msg": msg, "options": options}
    score, title, ctrl, href = hit
    _invoke(ctrl)
    time.sleep(2.0)
    played = _press_play(h, shuffle)
    if not played:
        return {"ok": True, "msg": f"{title} açıldı ama oynat düğmesine basamadım", "title": title}
    return {"ok": True, "msg": f"{title} {'karışık ' if shuffle else ''}çalıyor", "title": title}


def _search(h, text):
    winput.focus(h)
    winput.press("esc")
    time.sleep(0.1)
    winput.press("/")
    time.sleep(0.4)
    winput.press("ctrl+a")
    winput.type_text(text, delay=0.003)
    time.sleep(0.1)
    winput.press("enter")
    time.sleep(2.5)
    return True


def play_search(text):
    h, how = open_app()
    if not h:
        return {"ok": False, "msg": "YouTube Music penceresi açılamadı"}
    _search(h, text)
    ok = _press_play(h, timeout=5)
    return {"ok": True, "msg": f"YouTube Music'te '{text}' arandı" + (" ve çalıyor" if ok else "")}


def control(op):
    from . import system
    system.media({"resume": "play", "pause": "pause"}.get(op, op))
