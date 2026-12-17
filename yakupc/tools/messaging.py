import logging
import os
import re
import time

import psutil

from ..textmatch import name_score, norm
from . import discord, uia, winput

log = logging.getLogger("yakupc.messaging")

APPS = {"whatsapp": "WhatsApp", "discord": "Discord", "claude": "Claude"}
ALIASES = {"wp": "whatsapp", "whatsap": "whatsapp", "watsap": "whatsapp", "vatsap": "whatsapp", "wa": "whatsapp",
           "dc": "discord", "diskord": "discord", "klod": "claude", "clod": "claude"}

WA_SEARCH = r"^(search or start a new chat|search|ara|arayın|aratın|sohbet ara|.*yeni sohbet başlat)"
WA_BOX = r"^(type a message|bir mesaj yazın|mesaj yazın|mesaj yaz|message)"
CLAUDE_BOX = r"^(prompt|write your prompt|reply|talk to claude|claude.*yaz|istem|yanıtla|mesaj)"
CLAUDE_SEARCH = r"^(search|search chats|ara|sohbetlerde ara)$"
BOX = {"whatsapp": WA_BOX, "discord": r"^(message |mesaj|.*mesaj gönder)", "claude": CLAUDE_BOX}


def app_key(app):
    k = norm(str(app or "")).replace(" ", "")
    k = ALIASES.get(k, k)
    for key in APPS:
        if key in k:
            return key
    return None


def _flat(text):
    return re.sub(r"\s*\n\s*", " ", str(text or "")).strip()


def _wa_window():
    import win32gui
    import win32process
    pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower().startswith("whatsapp")}
    found = []

    def cb(h, _):
        try:
            if win32process.GetWindowThreadProcessId(h)[1] in pids and win32gui.GetClassName(h) == "WinUIDesktopWin32WindowClass":
                found.append(h)
        except Exception:
            pass

    if pids:
        win32gui.EnumWindows(cb, None)
    return found[0] if found else None


def _show(h):
    import win32con
    import win32gui
    if not win32gui.IsWindowVisible(h) or win32gui.IsIconic(h):
        win32gui.ShowWindow(h, win32con.SW_RESTORE)
        time.sleep(0.6)
    winput.focus(h)
    time.sleep(0.3)


def _wa_open(opener=None):
    h = _wa_window()
    if not h:
        if opener:
            opener("WhatsApp")
        else:
            os.startfile("whatsapp:")
        t0 = time.time()
        while time.time() - t0 < 25 and not h:
            time.sleep(0.5)
            h = _wa_window()
        if not h:
            return None
        time.sleep(3.0)
    _show(h)
    return h


def _wa_rows(h):
    rows = []
    for c in uia.find_all(uia.root(h), ("DataItemControl",), deadline=4.0, depth=50, limit=30):
        full = c.Name or ""
        title = ""
        for t in uia.find_all(c, ("TextControl",), deadline=1.0, depth=12, limit=4):
            n = (t.Name or "").strip()
            if n and full.startswith(n):
                title = n
                break
        if title:
            rows.append((title, c))
    return rows


def _pick(name, rows):
    seen, scored = set(), []
    for title, c in rows:
        s = max(name_score(name, title), 0.97 if norm(name) == norm(title) else 0, 0.9 if norm(name) in norm(title) else 0)
        if norm(title) in seen:
            continue
        seen.add(norm(title))
        scored.append((s, title, c))
    scored.sort(key=lambda x: -x[0])
    if not scored or scored[0][0] < 0.62:
        return None, [t for _, t, _ in scored[:4]]
    close = [t for s, t, _ in scored[1:] if scored[0][0] - s < 0.03]
    if close:
        return None, [scored[0][1]] + close[:4]
    return scored[0], []


def _wa_chat(to, opener=None):
    h = _wa_open(opener)
    if not h:
        return None, {"ok": False, "msg": "WhatsApp açılamadı"}
    search = uia.find(uia.root(h), ("EditControl",), WA_SEARCH, deadline=4.0)
    if not search:
        return None, {"ok": False, "msg": "WhatsApp'ta arama kutusunu bulamadım"}
    uia.focus(search)
    time.sleep(0.2)
    winput.press("ctrl+a")
    winput.type_text(to, delay=0.01)
    rows, t0 = [], time.time()
    time.sleep(1.2)
    while time.time() - t0 < 4:
        rows = _wa_rows(h)
        if rows:
            break
        time.sleep(0.5)
    hit, options = _pick(to, rows)
    if not hit:
        winput.press("esc")
        if options:
            return None, {"ok": False, "msg": f"WhatsApp'ta '{to}' tam çıkmadı; benzerleri say, hangisi diye sor", "options": options}
        return None, {"ok": False, "msg": f"WhatsApp'ta '{to}' adlı kişi ya da grup bulamadım"}
    _, title, row = hit
    uia.invoke(row)
    box = uia.wait_find(lambda: uia.root(h), ("EditControl",), WA_BOX, timeout=4.0)
    if not box:
        uia.click(row)
        box = uia.wait_find(lambda: uia.root(h), ("EditControl",), WA_BOX, timeout=3.0)
    if not box:
        return None, {"ok": False, "msg": f"{title} sohbetini açamadım"}
    return (h, box, title), None


def _claude_window():
    for h in winput.top_windows():
        try:
            if winput.window_class(h) == "Chrome_WidgetWin_1" and \
                    psutil.Process(winput.window_pid(h)).name().lower() == "claude.exe":
                return h
        except Exception:
            continue
    return None


def _claude_chat(to, opener=None):
    h = _claude_window()
    if not h:
        if not opener:
            return None, {"ok": False, "msg": "Claude açık değil"}
        opener("Claude")
        t0 = time.time()
        while time.time() - t0 < 20 and not h:
            time.sleep(0.5)
            h = _claude_window()
        if not h:
            return None, {"ok": False, "msg": "Claude açılamadı"}
        time.sleep(2.0)
    _show(h)
    title = "açık sohbet"
    if to:
        cands = uia.find_all(uia.root(h), ("HyperlinkControl", "ButtonControl", "ListItemControl"), deadline=4.0, depth=45)
        rows = [((c.Name or "").strip(), c) for c in cands if 2 < len((c.Name or "").strip()) < 120]
        hit, _ = _pick(to, rows)
        if hit and hit[0] >= 0.8:
            uia.invoke(hit[2])
            title = hit[1]
        else:
            btn = uia.find(uia.root(h), ("ButtonControl",), CLAUDE_SEARCH, deadline=3.0)
            if btn:
                uia.invoke(btn)
            else:
                winput.press("ctrl+k")
            time.sleep(0.8)
            winput.type_text(to, delay=0.01)
            time.sleep(1.5)
            winput.press("enter")
            title = to
        time.sleep(1.5)
    box = uia.wait_find(lambda: uia.root(h), ("EditControl",), CLAUDE_BOX, timeout=5.0)
    if not box:
        return None, {"ok": False, "msg": "Claude'da yazı kutusunu bulamadım"}
    return (h, box, title), None


def _discord_chat(to, server=None):
    if not to:
        h = discord.window()
        if not h:
            return None, {"ok": False, "msg": "Discord açık değil"}
        _show(h)
        title = "açık kanal"
    else:
        r = discord.open_text(to, server)
        if not r["ok"]:
            return None, r
        h = r["hwnd"]
        title = to
    box = uia.wait_find(lambda: uia.root(h), ("EditControl",), BOX["discord"], timeout=4.0)
    if not box:
        return None, {"ok": False, "msg": "Discord'da mesaj kutusunu bulamadım"}
    return (h, box, title), None


def draft(app, to, text, server=None, opener=None):
    key = app_key(app)
    if not key:
        return {"ok": False, "msg": "hangi uygulamadan yazayım diye sor (WhatsApp, Discord, Claude)"}
    text = _flat(text)
    if not text:
        return {"ok": False, "msg": "ne yazayım diye sor"}
    to = str(to or "").strip()
    if key == "whatsapp":
        if not to:
            return {"ok": False, "msg": "WhatsApp'ta kime yazayım diye sor"}
        got, err = _wa_chat(to, opener)
    elif key == "discord":
        got, err = _discord_chat(to, server)
    else:
        got, err = _claude_chat(to, opener)
    if err:
        return err
    h, box, title = got
    uia.focus(box)
    time.sleep(0.2)
    winput.press("ctrl+a")
    winput.press("delete")
    winput.type_text(text, delay=0.006)
    time.sleep(0.3)
    return {"ok": True, "msg": f"{APPS[key]}'ta {title} için mesaj yazıldı ama GÖNDERİLMEDİ. Mesajı kullanıcıya aynen oku ve göndereyim mi diye sor",
            "draft": {"app": key, "hwnd": h, "title": title, "text": text}, "need_confirm": True}


def _box_text(h, key):
    box = uia.find(uia.root(h), ("EditControl",), BOX[key], deadline=3.0)
    return box, (uia.value(box) if box else None)


def send(d):
    h, key = d["hwnd"], d["app"]
    import win32gui
    if not win32gui.IsWindow(h):
        return {"ok": False, "msg": "mesajın yazıldığı pencere kapanmış, gönderemedim"}
    _show(h)
    if winput.foreground() != h:
        return {"ok": False, "msg": f"{APPS[key]} penceresini öne alamadım, gönderemedim"}
    box, val = _box_text(h, key)
    if not box:
        return {"ok": False, "msg": "mesaj kutusunu bulamadım, gönderemedim"}
    if val is not None and val.strip() and norm(d["text"][:12]) not in norm(val):
        return {"ok": False, "msg": "mesaj kutusundaki yazı değişmiş, göndermedim; ne yapayım diye sor"}
    uia.focus(box)
    time.sleep(0.15)
    winput.press("end")
    winput.press("enter")
    time.sleep(0.8)
    _, after = _box_text(h, key)
    if after is not None and norm(d["text"][:12]) in norm(after):
        return {"ok": False, "msg": "Enter'a bastım ama mesaj kutuda duruyor, gönderilmemiş olabilir"}
    return {"ok": True, "msg": f"{d['title']} için mesaj gönderildi"}


def cancel(d):
    h, key = d["hwnd"], d["app"]
    try:
        _show(h)
        box, _ = _box_text(h, key)
        if box:
            uia.focus(box)
            winput.press("ctrl+a")
            winput.press("delete")
    except Exception:
        log.exception("cancel failed")
    return {"ok": True, "msg": "mesaj silindi, gönderilmedi"}
