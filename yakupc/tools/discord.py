import logging
import os
import re
import threading
import time
from pathlib import Path

import psutil

from ..textmatch import name_score, norm
from . import uia, winput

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


def _switch(h, prefix, name, server=None, what="kanal"):
    try:
        return _switch_keys(h, prefix, name, server, what)
    except winput.NotFocused:
        return {"ok": False, "msg": "Discord penceresi önde kalmadı, güvenlik için durdum"}


def _switch_keys(h, prefix, name, server=None, what="kanal"):
    winput = _guarded(h)
    winput.press("esc")
    time.sleep(0.15)
    winput.press("ctrl+k")
    time.sleep(0.5)
    winput.type_text(prefix + name.strip(), delay=0.01)
    time.sleep(1.0)
    index = 0
    items = _switcher_items(h)
    if not items:
        winput.press("esc")
        return {"ok": False, "msg": f"Discord'da '{name}' adlı {what} bulamadım", "empty": True}
    if server:
        scored = [(name_score(server, it) + (0.3 if norm(server) in norm(it) else 0), i) for i, it in enumerate(items)]
        scored.sort(key=lambda x: -x[0])
        if scored[0][0] >= 0.5:
            index = scored[0][1]
    elif len(items) > 1:
        ch = norm(name)
        exact = [i for i, it in enumerate(items) if norm(it).startswith(ch)]
        if len(exact) > 1:
            winput.press("esc")
            return {"ok": False, "msg": f"bu adda birden fazla {what} var, hangi sunucudaki diye sor",
                    "options": [items[i] for i in exact[:5]]}
    for _ in range(index):
        winput.press("down")
        time.sleep(0.05)
    winput.press("enter")
    return {"ok": True, "msg": "", "item": items[index]}


class _guarded:
    def __init__(self, h):
        self.k = winput.Keys(h)

    def press(self, combo):
        self.k.press(combo)

    def type_text(self, text, delay=0.004):
        self.k.type(text, delay)


def join_voice(channel, server=None):
    channel = _strip(channel, "ses kanal|sesli kanal|kanal|odas|voice")
    server = _strip(server, "sunucu|server") or None
    h = ensure_open()
    if not h:
        return {"ok": False, "msg": "Discord açılamadı"}
    r = _switch(h, "!", channel, server, "ses kanalı")
    if not r["ok"]:
        return r
    return {"ok": True, "msg": f"Discord'da '{channel}' ses kanalına giriliyor"}


CHANNEL_RX = re.compile(r"^(?:(?:unread|okunmamış)[^,]*,\s*)?(.+?)\s*\((text|voice|announcement|forum|stage|metin|ses|duyuru)[^()]*\)$", re.I)


def _lists(h, want=None):
    out = {}
    for c in uia.walk(uia.root(h), deadline=6.0, depth=40):
        try:
            if c.ControlTypeName not in ("ListControl", "TreeControl"):
                continue
            n = (c.Name or "").strip()
        except Exception:
            continue
        if re.match(r"^(messages in|.*kanalındaki mesajlar|mesajlar)", n, re.I):
            out.setdefault("messages", c)
        elif re.match(r"^(channels|kanallar)$", n, re.I):
            out.setdefault("channels", c)
        elif c.ControlTypeName == "TreeControl":
            out.setdefault("servers", c)
        if want and want in out:
            break
    return out


def _server_name(raw):
    return re.split(r",\s*", raw or "", maxsplit=1)[0].strip()


def servers():
    h = window()
    if not h:
        return {"ok": False, "msg": "Discord açık değil"}
    tree = _lists(h, "servers").get("servers")
    if not tree:
        return {"ok": False, "msg": "sunucu listesini okuyamadım"}
    names = []
    for c in uia.find_all(tree, ("TreeItemControl",), deadline=3.0, depth=8):
        n = _server_name(c.Name)
        if n and not re.match(r"^(direct messages|doğrudan mesajlar|add a server|sunucu ekle|discover|keşfet)", n, re.I):
            names.append(n)
    return {"ok": True, "msg": f"{len(names)} sunucu", "data": {"servers": names}}


def open_server(server):
    server = _strip(server, "sunucu|server")
    h = ensure_open()
    if not h:
        return {"ok": False, "msg": "Discord açılamadı"}
    tree = _lists(h, "servers").get("servers")
    items = [(c, _server_name(c.Name)) for c in uia.find_all(tree, ("TreeItemControl",), deadline=3.0, depth=8)] if tree else []
    scored = sorted(((max(name_score(server, n), 0.96 if norm(server) in norm(n) else 0), n, c) for c, n in items if n),
                    key=lambda x: -x[0])
    if not scored or scored[0][0] < 0.6:
        return {"ok": False, "msg": f"'{server}' adlı sunucuyu bulamadım", "options": [n for _, n, _ in scored[:5]]}
    close = [x[1] for x in scored[1:] if scored[0][0] - x[0] < 0.03]
    if close:
        return {"ok": False, "msg": "birden fazla benzer sunucu var, hangisi diye sor", "options": [scored[0][1]] + close[:4]}
    winput.focus(h)
    uia.invoke(scored[0][2])
    time.sleep(1.0)
    return {"ok": True, "msg": f"{scored[0][1]} sunucusu açıldı", **channels()}


def channels():
    h = window()
    if not h:
        return {"ok": False, "msg": "Discord açık değil"}
    lst = _lists(h, "channels").get("channels")
    if not lst:
        return {"ok": False, "msg": "kanal listesini okuyamadım"}
    text, voice = [], []
    for c in uia.find_all(lst, ("HyperlinkControl", "ButtonControl"), deadline=3.0, depth=8):
        m = CHANNEL_RX.match((c.Name or "").strip())
        if not m:
            continue
        kind = m.group(2).lower()
        (voice if kind in ("voice", "stage", "ses") else text).append(m.group(1))
    return {"ok": True, "msg": "kanallar", "data": {"text": text, "voice": voice}}


def _message_box(h):
    return uia.find(uia.root(h), ("EditControl",), r"^(message |mesaj|.*mesaj gönder)", deadline=4.0)


def open_text(name, server=None):
    name = _strip(name, "metin kanal|yazı kanal|kanal|chat").lstrip("#@ ")
    server = _strip(server, "sunucu|server") or None
    h = ensure_open()
    if not h:
        return {"ok": False, "msg": "Discord açılamadı"}
    r = _switch(h, "#", name, server, "yazı kanalı")
    if not r["ok"] and r.get("empty") and not server:
        r = _switch(h, "@", name, None, "kişi")
    if not r["ok"]:
        return r
    time.sleep(1.0)
    return {"ok": True, "msg": f"Discord'da {r['item'] or name} açıldı", "hwnd": h}


def _clean(text):
    return re.sub(r"\s+", " ", text or "").strip()


def read(count=5):
    h = window()
    if not h:
        return {"ok": False, "msg": "Discord açık değil"}
    lst = _lists(h, "messages").get("messages")
    if not lst:
        return {"ok": False, "msg": "açık bir sohbet kanalı görünmüyor"}
    items = [c for c in lst.GetChildren() if c.ControlTypeName == "ListItemControl" and (c.AutomationId or "").startswith("chat-messages")]
    count = max(1, min(int(count or 5), 15))
    msgs = [_clean(c.Name)[:400] for c in items[-count:] if _clean(c.Name)]
    channel = re.sub(r"^(messages in|mesajlar)\s*", "", _clean(lst.Name), flags=re.I)
    return {"ok": True, "msg": f"{channel} kanalındaki son {len(msgs)} mesaj; kullanıcıya kim ne yazmış kısaca oku",
            "data": {"channel": channel, "messages": msgs}}


VIDEO_RX = re.compile(r"(youtube\.com/(watch|shorts|live)|youtu\.be/|twitch\.tv/|clips\.twitch|tiktok\.com/|streamable\.com/|"
                      r"medal\.tv/|instagram\.com/(reel|p)/|(twitter|x)\.com/[^/]+/status/|vimeo\.com/|kick\.com/|"
                      r"\.(mp4|webm|mov|mkv)(\?|$))", re.I)


def open_video():
    h = window()
    if not h:
        return {"ok": False, "msg": "Discord açık değil"}
    lst = _lists(h, "messages").get("messages")
    if not lst:
        return {"ok": False, "msg": "açık bir sohbet kanalı görünmüyor"}
    items = [c for c in lst.GetChildren() if c.ControlTypeName == "ListItemControl"]
    for item in reversed(items):
        for link in uia.find_all(item, ("HyperlinkControl",), deadline=1.5, depth=12):
            url = uia.href(link)
            if VIDEO_RX.search(url):
                from . import web
                web.open_url(url, None)
                return {"ok": True, "msg": "kanaldaki son video açıldı", "url": url}
    return {"ok": False, "msg": "bu kanalda ekranda görünen mesajlarda video bulamadım; biraz yukarı kaydırıp tekrar deneyebilirim"}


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
        if not winput.focus(h):
            return {"ok": False, "msg": "Discord penceresini öne alamadım, kısayola basmadım"}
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
