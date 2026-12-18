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
WA_HEADER = re.compile(r"^(chats|messages|contacts|groups|sohbetler|mesajlar|kişiler|gruplar|archived|arşivlenmiş)$", re.I)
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
        if title and not WA_HEADER.match(title):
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


def _wa_search(h):
    import re as _re
    box = _re.compile(WA_BOX, _re.I)
    found = uia.find_all(uia.root(h), ("EditControl",), None, deadline=4.0, depth=50, limit=6)
    for c in found:
        if _re.match(WA_SEARCH, (c.Name or "").strip(), _re.I):
            return c
    for c in found:
        if not box.match((c.Name or "").strip()) and "html-input" in (c.ClassName or ""):
            return c
    return None


def _wa_chat(to, opener=None):
    h = _wa_open(opener)
    if not h:
        return None, {"ok": False, "msg": "WhatsApp açılamadı"}
    search = _wa_search(h)
    if not search:
        return None, {"ok": False, "msg": "WhatsApp'ta arama kutusunu bulamadım"}
    keys = winput.Keys(h)
    uia.focus(search)
    time.sleep(0.2)
    keys.press("ctrl+a")
    keys.type(to, delay=0.01)
    rows, t0 = [], time.time()
    time.sleep(1.2)
    while time.time() - t0 < 4:
        rows = _wa_rows(h)
        if rows:
            break
        time.sleep(0.5)
    hit, options = _pick(to, rows)
    if not hit:
        keys.press("esc")
        if options:
            return None, {"ok": False, "msg": f"WhatsApp'ta '{to}' tam çıkmadı; benzerleri say, hangisi diye sor", "options": options}
        return None, {"ok": False, "msg": f"WhatsApp'ta '{to}' adlı kişi ya da grup bulamadım"}
    _, title, row = hit
    pos = next(i for i, (t, _) in enumerate(rows) if norm(t) == norm(title))
    uia.focus(search)
    time.sleep(0.2)
    keys.tap("down", pos + 1, delay=0.08)
    time.sleep(0.2)
    keys.press("enter")
    box = _wa_box(h, title, 4.0)
    if not box:
        uia.click(row)
        box = _wa_box(h, title, 3.0)
    if not box:
        return None, {"ok": False, "msg": f"{title} sohbetini açamadım"}
    return (h, box, title), None


def _wa_box(h, title, timeout):
    t0 = time.time()
    while time.time() - t0 < timeout:
        for c in uia.find_all(uia.root(h), ("EditControl",), WA_BOX, deadline=2.5, depth=60):
            if norm(title) in norm(c.Name or ""):
                return c
        time.sleep(0.4)
    return None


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
                winput.Keys(h).press("ctrl+k")
            time.sleep(0.8)
            winput.Keys(h).type(to, delay=0.01)
            time.sleep(1.5)
            winput.Keys(h).press("enter")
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
    try:
        return _draft(app, to, text, server, opener)
    except winput.NotFocused:
        return {"ok": False, "msg": "uygulama penceresi önde kalmadı, güvenlik için yazmayı durdurdum; tekrar deneyeyim mi diye sor"}


def _draft(app, to, text, server=None, opener=None):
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
    keys = winput.Keys(h)
    uia.focus(box)
    time.sleep(0.2)
    if not _focus_on_box(h, key):
        return {"ok": False, "msg": f"{APPS[key]} mesaj kutusuna odaklanamadım, hiçbir şey yazmadım"}
    keys.press("ctrl+a")
    keys.press("delete")
    keys.type(text, delay=0.006)
    time.sleep(0.3)
    return {"ok": True, "msg": f"{APPS[key]}'ta {title} için mesaj yazıldı ama GÖNDERİLMEDİ. Mesajı kullanıcıya aynen oku ve göndereyim mi diye sor",
            "draft": {"app": key, "hwnd": h, "title": title, "text": text}, "need_confirm": True}


def _focus_on_box(h, key):
    if winput.foreground() != h and not winput.focus(h):
        return False
    try:
        import uiautomation as auto
        with uia.lock:
            c = auto.GetFocusedControl()
            return c is not None and c.ProcessId == winput.window_pid(h) and c.ControlTypeName == "EditControl" \
                and re.match(BOX[key], (c.Name or "").strip(), re.I) is not None
    except Exception:
        return False


def _box_text(h, key):
    box = uia.find(uia.root(h), ("EditControl",), BOX[key], deadline=3.0)
    return box, (uia.value(box) if box else None)


def send(d):
    try:
        return _send(d)
    except winput.NotFocused:
        return {"ok": False, "msg": "pencere önde kalmadı, göndermedim"}


def _send(d):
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
    if not _focus_on_box(h, key):
        return {"ok": False, "msg": "mesaj kutusuna odaklanamadım, göndermedim"}
    keys = winput.Keys(h)
    keys.press("end")
    keys.press("enter")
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
            time.sleep(0.15)
            if _focus_on_box(h, key):
                keys = winput.Keys(h)
                keys.press("ctrl+a")
                keys.press("delete")
    except Exception:
        log.exception("cancel failed")
    return {"ok": True, "msg": "mesaj silindi, gönderilmedi"}


WA_TIME = re.compile(r"^(\d{1,2}:\d{2}( ?[ap]m)?|yesterday|dün|monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
                     r"pazartesi|salı|çarşamba|perşembe|cuma|cumartesi|pazar|\d{1,2}[./]\d{1,2}[./]\d{2,4})$", re.I)
WA_UNREAD = re.compile(r"(\d+)\s*(unread|okunmamış)", re.I)
DAYS = {"yesterday": "dün", "monday": "pazartesi", "tuesday": "salı", "wednesday": "çarşamba", "thursday": "perşembe",
        "friday": "cuma", "saturday": "cumartesi", "sunday": "pazar"}


def when_tr(t):
    t = (t or "").strip()
    low = t.lower()
    if re.match(r"^\d{1,2}:\d{2}", low):
        return f"bugün saat {t}"
    if low in ("dün", "yesterday"):
        return "dün"
    if low in DAYS:
        return f"geçen {DAYS[low]}"
    if re.match(r"^\d", low):
        return f"{t} tarihinde"
    return t


def _wa_peek(opener=None):
    import win32con
    import win32gui
    h = _wa_window() or _wa_open(opener)
    if not h:
        return None
    if not win32gui.IsWindowVisible(h) or win32gui.IsIconic(h):
        win32gui.ShowWindow(h, win32con.SW_SHOWNOACTIVATE)
        time.sleep(1.0)
    t0 = time.time()
    while time.time() - t0 < 20:
        grid = uia.find(uia.root(h), ("DataGridControl",), r"^(chat list|sohbet listesi|search results)", deadline=2.0, depth=50)
        if grid and uia.find(grid, ("DataItemControl",), None, deadline=1.0, depth=8):
            time.sleep(1.5)
            break
        time.sleep(0.8)
    return h


def _wa_set_search(h, text):
    box = _wa_search(h)
    if not box:
        return False
    try:
        box.GetValuePattern().SetValue(text)
    except Exception:
        return False
    time.sleep(1.4 if text else 1.0)
    return True


def _wa_entries(h):
    out, seen = [], set()
    for title, row in _wa_rows(h):
        if norm(title) in seen:
            continue
        seen.add(norm(title))
        texts = [(c.Name or "").strip() for c in uia.find_all(row, ("TextControl", "GroupControl", "ButtonControl", "ImageControl"),
                                                              None, deadline=1.0, depth=12)]
        when = next((t for t in texts if WA_TIME.match(t)), "")
        m = WA_UNREAD.search(" ".join(texts + [row.Name or ""]))
        out.append({"name": title, "when": when, "unread": int(m.group(1)) if m else 0})
    return out


def wa_unread(opener=None):
    h = _wa_peek(opener)
    if not h:
        return {"ok": False, "msg": "WhatsApp açılamadı"}
    _wa_set_search(h, "")
    got = [e for e in _wa_entries(h) if e["unread"]]
    if not got:
        return {"ok": True, "msg": "WhatsApp'ta okunmamış mesaj yok", "unread": []}
    parts = [f"{e['name']} ({e['unread']} mesaj, {when_tr(e['when'])})" for e in got[:8]]
    return {"ok": True, "msg": "okunmamış mesajlar: " + "; ".join(parts) + ". Mesajların içeriğini okumadım",
            "unread": got}


def wa_last(to, opener=None):
    h = _wa_peek(opener)
    if not h:
        return {"ok": False, "msg": "WhatsApp açılamadı"}
    if not _wa_set_search(h, to):
        return {"ok": False, "msg": "WhatsApp'ta arama kutusunu bulamadım"}
    try:
        rows = _wa_rows(h)
        hit, options = _pick(to, rows)
        if not hit:
            if options:
                return {"ok": False, "msg": f"'{to}' için birden fazla sohbet var, hangisi diye sor", "options": options}
            return {"ok": False, "msg": f"WhatsApp'ta '{to}' adında bir sohbet bulamadım"}
        title = hit[1]
        e = next((x for x in _wa_entries(h) if norm(x["name"]) == norm(title)), None)
    finally:
        _wa_set_search(h, "")
    if not e or not e["when"]:
        return {"ok": False, "msg": f"{title} sohbetinin son mesaj zamanını göremedim"}
    extra = f", {e['unread']} okunmamış mesaj var" if e["unread"] else ""
    return {"ok": True, "msg": f"{title} sohbetindeki son mesaj {when_tr(e['when'])}{extra}. Son mesajı kimin yazdığını ve içeriğini okumadım",
            "name": title, "when": e["when"], "unread": e["unread"]}
