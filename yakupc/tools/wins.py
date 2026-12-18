import ctypes
import os
import re
from ctypes import wintypes

import psutil

from ..textmatch import name_score, norm
from . import winput

user32 = ctypes.windll.user32
dwm = ctypes.windll.dwmapi
WM_CLOSE = 0x0010
GW_OWNER = 4
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = 0x80, 0x40000
DWMWA_CLOAKED = 14
SKIP_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "CEF-OSC-WIDGET", "Windows.UI.Core.CoreWindow"}
SKIP_EXE = {"explorer", "python", "pythonw", "textinputhost", "shellexperiencehost", "searchhost", "startmenuexperiencehost",
            "systemsettingsbroker", "runtimebroker", "dwm", "ctfmon", "sihost", "taskhostw", "applicationframehost", "svchost",
            "lockapp", "widgets", "widgetservice", "securityhealthsystray", "rundll32", "conhost", "dllhost"}
TERMINALS = {"windowsterminal", "cmd", "powershell", "pwsh", "conhost", "openconsole", "wezterm-gui", "alacritty"}
KNOWN_FOLDERS = {
    "{6D809377-6AF0-444B-8957-A3773F02200E}": os.environ.get("ProgramW6432", r"C:\Program Files"),
    "{7C5A40EF-A0FB-4BFC-874A-C0F2E0B9FA8E}": os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
    "{F38BF404-1D43-42F2-9305-67DE0B28FC23}": os.environ.get("WINDIR", r"C:\Windows"),
    "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}": os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32"),
}

_desc_cache = {}


def describe(exe):
    if not exe:
        return ""
    key = os.path.normcase(exe)
    if key in _desc_cache:
        return _desc_cache[key]
    name = ""
    try:
        import win32api
        langs = win32api.GetFileVersionInfo(exe, r"\VarFileInfo\Translation")
        for lang, cp in langs or []:
            for field in ("FileDescription", "ProductName"):
                v = win32api.GetFileVersionInfo(exe, rf"\StringFileInfo\{lang:04x}{cp:04x}\{field}")
                if v and v.strip():
                    name = v.strip()
                    break
            if name:
                break
    except Exception:
        pass
    if not name or len(name) > 40:
        name = os.path.splitext(os.path.basename(exe))[0]
    _desc_cache[key] = name
    return name


def _cloaked(h):
    v = wintypes.DWORD()
    try:
        dwm.DwmGetWindowAttribute(wintypes.HWND(h), DWMWA_CLOAKED, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:
        return False
    return bool(v.value)


def _taskbar_window(h):
    if not user32.IsWindowVisible(h) or user32.GetWindowTextLengthW(h) == 0:
        return False
    if user32.GetWindow(h, GW_OWNER):
        return False
    ex = user32.GetWindowLongW(h, GWL_EXSTYLE)
    if ex & WS_EX_TOOLWINDOW and not ex & WS_EX_APPWINDOW:
        return False
    if winput.window_class(h) in SKIP_CLASSES:
        return False
    return not _cloaked(h)


def open_windows():
    own = os.getpid()
    out = []
    for h in winput.top_windows():
        try:
            if not _taskbar_window(h):
                continue
            pid = winput.window_pid(h)
            if pid == own:
                continue
            p = psutil.Process(pid)
            exe = p.exe()
            stem = os.path.splitext(os.path.basename(exe))[0].lower()
        except Exception:
            continue
        title = winput.window_title(h).strip()
        if stem == "applicationframehost":
            name = title
        elif stem in TERMINALS:
            name = f"Terminal ({title})" if title else "Terminal"
        else:
            name = describe(exe)
        if stem == "explorer":
            name = f"Dosya Gezgini ({title})"
        out.append({"hwnd": h, "pid": pid, "exe": exe, "stem": stem, "name": name, "title": title})
    return out


def _resolve(path):
    for g, v in KNOWN_FOLDERS.items():
        if path.upper().startswith(g):
            path = v + path[len(g):]
    return os.path.normcase(os.path.expandvars(path))


def tray_apps(windows=None):
    import winreg
    paths = set()
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\NotifyIconSettings")
        for i in range(winreg.QueryInfoKey(k)[0]):
            try:
                sk = winreg.OpenKey(k, winreg.EnumKey(k, i))
                paths.add(_resolve(winreg.QueryValueEx(sk, "ExecutablePath")[0]))
            except OSError:
                continue
    except OSError:
        return []
    with_window = {os.path.normcase(w["exe"]) for w in (windows if windows is not None else open_windows())}
    names = {os.path.basename(x) for x in paths}
    own = os.getpid()
    seen, seen_names, out = set(), set(), []
    for p in psutil.process_iter(["pid", "name"]):
        try:
            if p.info["pid"] == own or (p.info["name"] or "").lower() not in names:
                continue
            exe = p.exe()
            if not exe:
                continue
            key = os.path.normcase(exe)
            stem = os.path.splitext(os.path.basename(exe))[0].lower()
            if key not in paths or key in seen or key in with_window or stem in SKIP_EXE:
                continue
            seen.add(key)
            name = describe(exe)
            if " " not in name and "." in name:
                name = name.split(".")[0]
            if norm(name) in seen_names:
                continue
            seen_names.add(norm(name))
            out.append({"pid": p.info["pid"], "exe": exe, "stem": stem, "name": name})
        except Exception:
            continue
    out.sort(key=lambda x: norm(x["name"]))
    return out


def label(w):
    t = w.get("title") or ""
    n = w["name"]
    if t and norm(t) != norm(n) and norm(t) not in norm(n) and w.get("stem") not in TERMINALS and w.get("stem") != "explorer":
        return f"{n} — {t[:60]}"
    return n


def score(q, item):
    qn = norm(q)
    best = max(name_score(q, item["name"]), name_score(q, item.get("stem", "")),
               name_score(q, item.get("title", "")) * 0.92)
    words = set(norm(item["name"]).split()) | {item.get("stem", "")} | set(norm(item.get("title", "")).split())
    if qn in words or (len(qn) >= 4 and qn in norm(item["name"] + " " + item.get("title", "") + " " + item.get("stem", ""))):
        best = max(best, 0.95)
    return best


NUM_WORDS = {"bir": 1, "birinci": 1, "ilk": 1, "iki": 2, "ikinci": 2, "uc": 3, "ucuncu": 3, "dort": 4, "dorduncu": 4,
             "bes": 5, "besinci": 5, "alti": 6, "altinci": 6, "yedi": 7, "yedinci": 7, "sekiz": 8, "sekizinci": 8,
             "dokuz": 9, "dokuzuncu": 9, "on": 10, "onuncu": 10}


def index_of(q):
    n = norm(str(q)).strip(". ")
    m = re.match(r"^(\d+)(\.|inci|nci|uncu|ncu)?( (sirada|siradaki|numara|numarali))?$", n)
    if m:
        return int(m.group(1))
    n = re.sub(r" (sirada|siradaki|numara|numarali|olan|olani)$", "", n)
    if n in NUM_WORDS:
        return NUM_WORDS[n]
    return NUM_WORDS.get(re.sub(r"(yi|yu|yı|i|u)$", "", n))


def match(targets, items):
    sure, unsure, missing = [], [], []
    for q in targets:
        i = index_of(q)
        if i and 1 <= i <= len(items):
            sure.append(items[i - 1])
            continue
        scored = sorted(((score(q, it), k) for k, it in enumerate(items)), key=lambda x: -x[0])
        if not scored or scored[0][0] < 0.6:
            missing.append(str(q))
            continue
        top = scored[0][0]
        group = [items[k] for s, k in scored if top - s < 0.02]
        same = len({it.get("stem") for it in group}) == 1
        if top >= 0.85 and (len(group) == 1 or same):
            sure.extend(group)
        else:
            unsure.append((str(q), [items[k] for s, k in scored[:3] if s >= 0.6]))
    return sure, unsure, missing


def close(item):
    if item.get("hwnd"):
        return bool(user32.PostMessageW(item["hwnd"], WM_CLOSE, 0, 0))
    try:
        p = psutil.Process(item["pid"])
        if os.path.normcase(p.exe()) != os.path.normcase(item["exe"]):
            return False
        p.terminate()
        return True
    except Exception:
        return False


def alive(item):
    try:
        return psutil.Process(item["pid"]).is_running()
    except Exception:
        return False
