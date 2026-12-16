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
            if time.time() - t0 > 5:
                break
            try:
                if c.ControlTypeName == "ListItemControl":
                    p = c.GetParentControl()
                    if p and p.ControlTypeName == "ListControl" and re.search(r"switcher|geçiş|hızlı|quick", (p.Name or "") + (p.AutomationId or ""), re.I):
                        out.append(c.Name or "")
            except Exception:
                continue
    return out


def _strip(name, words):
    return re.sub(rf"\s+({words})\w*$", "", str(name or "").strip(), flags=re.I).strip()


def join_voice(channel, server=None):
    channel = _strip(channel, "ses kanal|sesli kanal|kanal|odas|voice")
    server = _strip(server, "sunucu|server") or None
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


PANEL = re.compile(r"^(user status and settings|kullanıcı durumu ve ayarları|kullanici durumu ve ayarlari)", re.I)
BUTTONS = {
    "mute": re.compile(r"^(mute|unmute|sustur|susturmayı kaldır|sesi kapat|sesi aç|mikrofonu kapat|mikrofonu aç)$", re.I),
    "deafen": re.compile(r"^(deafen|undeafen|sağırlaştır|sağırlaştırmayı kaldır|hoparlörü kapat|hoparlörü aç)$", re.I),
    "disconnect": re.compile(r"^(disconnect|bağlantıyı kes|bağlantıyı kopar)$", re.I),
}
HOTKEYS = {"mute": "ctrl+shift+m", "deafen": "ctrl+shift+d"}


def _panel_buttons(h, deadline=8.0):
    import uiautomation as auto
    found = {}
    with _lock:
        auto.SetGlobalSearchTimeout(1)
        root = auto.ControlFromHandle(h)
        t0 = time.time()
        panel = None
        for c, _ in auto.WalkControl(root, includeTop=False, maxDepth=40):
            if time.time() - t0 > deadline:
                break
            try:
                if c.ControlTypeName == "GroupControl" and PANEL.search(c.Name or ""):
                    panel = c
                    break
            except Exception:
                continue
        scope = panel or root
        for c, _ in auto.WalkControl(scope, includeTop=False, maxDepth=25):
            if time.time() - t0 > deadline:
                break
            try:
                if c.ControlTypeName != "ButtonControl":
                    continue
                for key, pat in BUTTONS.items():
                    if key not in found and pat.search((c.Name or "").strip()):
                        found[key] = c
                if len(found) == len(BUTTONS):
                    break
            except Exception:
                continue
    return found


def _state(btn):
    try:
        return btn.GetTogglePattern().ToggleState == 1
    except Exception:
        return None


def _press(btn):
    with _lock:
        for how in ("toggle", "invoke"):
            try:
                if how == "toggle":
                    btn.GetTogglePattern().Toggle()
                else:
                    btn.GetInvokePattern().Invoke()
                return True
            except Exception:
                continue
    r = btn.BoundingRectangle
    old = winput.cursor()
    winput.click(r.xcenter(), r.ycenter())
    winput.move(*old)
    return True


def status():
    h = window()
    if not h:
        return {"ok": False, "msg": "Discord açık değil"}
    b = _panel_buttons(h)
    return {"ok": True, "msg": "Discord durumu", "data": {
        "in_voice": "disconnect" in b, "muted": _state(b["mute"]) if "mute" in b else None,
        "deafened": _state(b["deafen"]) if "deafen" in b else None}}


def leave_voice():
    h = window()
    if not h:
        return {"ok": False, "msg": "Discord açık değil"}
    b = _panel_buttons(h).get("disconnect")
    if not b:
        return {"ok": True, "msg": "şu an bir ses kanalında değilsin"}
    _press(b)
    return {"ok": True, "msg": "ses kanalından çıkıldı"}


def set_audio(kind, on=None):
    h = window()
    if not h:
        return {"ok": False, "msg": "Discord açık değil"}
    names = {"mute": ("mikrofon kapatıldı", "mikrofon açıldı", "mikrofon zaten kapalı", "mikrofon zaten açık"),
             "deafen": ("sağırlaştırıldı", "sağırlaştırma kaldırıldı", "zaten sağırlaştırılmış", "zaten sağırlaştırılmamış")}[kind]
    btn = _panel_buttons(h).get(kind)
    cur = _state(btn) if btn else None
    if btn is None or cur is None:
        winput.focus(h)
        winput.press(HOTKEYS[kind])
        if on is None:
            return {"ok": True, "msg": f"{names[0]}/{names[1]} (kısayol)"}
        return {"ok": True, "msg": f"durumu okuyamadım, kısayolla değiştirdim; {names[0] if on else names[1]} olmalı"}
    target = (not cur) if on is None else bool(on)
    if cur == target:
        return {"ok": True, "msg": names[2] if target else names[3]}
    _press(btn)
    time.sleep(0.3)
    after = _state(btn)
    if after is not None and after != target:
        return {"ok": False, "msg": "Discord düğmesine bastım ama durum değişmedi"}
    return {"ok": True, "msg": names[0] if target else names[1]}
