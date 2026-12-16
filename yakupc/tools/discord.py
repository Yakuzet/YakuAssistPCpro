import logging
import os
import re
import threading
import time
from pathlib import Path

import psutil

from ..textmatch import name_score, norm
from . import winput

log = logging.getLogger("yakupc.discord")

_lock = threading.Lock()
VARIANTS = ("discord.exe", "discordptb.exe", "discordcanary.exe")


def _pids():
    return {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() in VARIANTS}


def window():
    pids = _pids()
    if not pids:
        return None
    best = None
    for h in winput.top_windows():
        try:
            if winput.window_pid(h) in pids and winput.window_class(h) == "Chrome_WidgetWin_1":
                t = winput.window_title(h)
                if t and "discord" in t.lower():
                    return h
                best = best or h
        except Exception:
            continue
    return best


def _update_exe():
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Discord" / "Update.exe"
    return base if base.exists() else None


def ensure_open(timeout=25):
    h = window()
    if h:
        winput.focus(h)
        return h
    up = _update_exe()
    if up:
        os.startfile(str(up), arguments="--processStart Discord.exe")
    else:
        os.startfile("discord://")
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(0.5)
        h = window()
        if h:
            time.sleep(3.0)
            winput.focus(h)
            return h
    return None


def _switcher_items(h):
    import uiautomation as auto
    out = []
    with _lock:
        auto.SetGlobalSearchTimeout(1)
        root = auto.ControlFromHandle(h)
        t0 = time.time()
        for c, _ in auto.WalkControl(root, includeTop=False, maxDepth=40):
            if time.time() - t0 > 3:
                break
            try:
                if c.ControlTypeName == "ListItemControl":
                    p = c.GetParentControl()
                    if p and p.ControlTypeName == "ListControl" and re.search(r"switcher|geçiş|hızlı|quick", (p.Name or "") + (p.AutomationId or ""), re.I):
                        out.append(c.Name or "")
            except Exception:
                continue
    return out


def join_voice(channel, server=None):
    h = ensure_open()
    if not h:
        return {"ok": False, "msg": "Discord açılamadı"}
    winput.focus(h)
    winput.press("esc")
    time.sleep(0.15)
    winput.press("ctrl+k")
    time.sleep(0.5)
    winput.type_text("!" + channel.strip(), delay=0.01)
    time.sleep(1.0)
    index = 0
    items = _switcher_items(h)
    if server and items:
        scored = [(name_score(server, it) + (0.3 if norm(server) in norm(it) else 0), i) for i, it in enumerate(items)]
        scored.sort(key=lambda x: -x[0])
        if scored[0][0] >= 0.5:
            index = scored[0][1]
    elif len(items) > 1:
        ch = norm(channel)
        exact = [i for i, it in enumerate(items) if norm(it).startswith(ch)]
        if len(exact) > 1 and not server:
            winput.press("esc")
            return {"ok": False, "msg": "bu adda birden fazla ses kanalı var, hangi sunucudaki diye sor",
                    "options": [items[i] for i in exact[:5]]}
    for _ in range(index):
        winput.press("down")
        time.sleep(0.05)
    winput.press("enter")
    return {"ok": True, "msg": f"Discord'da '{channel}' ses kanalına giriliyor"}


def _find_button(h, pattern):
    import uiautomation as auto
    with _lock:
        root = auto.ControlFromHandle(h)
        t0 = time.time()
        for c, _ in auto.WalkControl(root, includeTop=False, maxDepth=40):
            if time.time() - t0 > 3:
                break
            try:
                if c.ControlTypeName == "ButtonControl" and re.search(pattern, c.Name or "", re.I):
                    return c
            except Exception:
                continue
    return None


def leave_voice():
    h = window()
    if not h:
        return {"ok": False, "msg": "Discord açık değil"}
    b = _find_button(h, r"^(disconnect|bağlantıyı kes|bağlantıyı kopar)")
    if not b:
        return {"ok": True, "msg": "şu an bir ses kanalında görünmüyorsun"}
    try:
        b.GetInvokePattern().Invoke()
    except Exception:
        r = b.BoundingRectangle
        old = winput.cursor()
        winput.click(r.xcenter(), r.ycenter())
        winput.move(*old)
    return {"ok": True, "msg": "ses kanalından çıkıldı"}


def toggle(op):
    h = window()
    if not h:
        return {"ok": False, "msg": "Discord açık değil"}
    winput.focus(h)
    winput.press({"mute": "ctrl+shift+m", "deafen": "ctrl+shift+d"}[op])
    return {"ok": True, "msg": {"mute": "mikrofon açıldı/kapandı", "deafen": "kulaklık sesi açıldı/kapandı"}[op]}
