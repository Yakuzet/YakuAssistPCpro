import ctypes
import datetime
import os
import platform
import re
import shutil
import socket
import subprocess
import time
import winreg

import psutil

from ..textmatch import name_score, norm
from . import winput

NO_WINDOW = 0x08000000


def _cpu_name():
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
    except OSError:
        return platform.processor()


def _os_name():
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as k:
            name = winreg.QueryValueEx(k, "ProductName")[0]
            build = int(winreg.QueryValueEx(k, "CurrentBuild")[0])
            disp = winreg.QueryValueEx(k, "DisplayVersion")[0]
        if build >= 22000:
            name = name.replace("Windows 10", "Windows 11")
        return f"{name} {disp} (build {build})"
    except OSError:
        return platform.platform()


def _gpu():
    smi = shutil.which("nvidia-smi")
    if not smi:
        return None
    try:
        r = subprocess.run([smi, "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=4, creationflags=NO_WINDOW)
        n, u, mu, mt, t = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
        return {"name": n, "usage_pct": int(u), "vram_used_gb": round(int(mu) / 1024, 1), "vram_total_gb": round(int(mt) / 1024, 1), "temp_c": int(t)}
    except Exception:
        return None


def info(topic: str = "all") -> dict:
    vm = psutil.virtual_memory()
    d = {
        "time": datetime.datetime.now().strftime("%d.%m.%Y %H:%M"),
        "os": _os_name(),
        "computer_name": socket.gethostname(),
        "cpu": {"name": _cpu_name(), "usage_pct": psutil.cpu_percent(interval=0.4), "cores": psutil.cpu_count(logical=False), "threads": psutil.cpu_count()},
        "ram": {"used_gb": round(vm.used / 1024 ** 3, 1), "total_gb": round(vm.total / 1024 ** 3, 1), "usage_pct": vm.percent},
        "uptime": str(datetime.timedelta(seconds=int(time.time() - psutil.boot_time()))),
    }
    g = _gpu()
    if g:
        d["gpu"] = g
    disks = []
    for p in psutil.disk_partitions(all=False):
        if "cdrom" in p.opts:
            continue
        try:
            u = psutil.disk_usage(p.mountpoint)
            disks.append({"drive": p.mountpoint, "free_gb": round(u.free / 1024 ** 3), "total_gb": round(u.total / 1024 ** 3), "usage_pct": u.percent})
        except OSError:
            continue
    d["disks"] = disks
    b = psutil.sensors_battery()
    if b:
        d["battery"] = {"pct": b.percent, "plugged": b.power_plugged}
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        d["local_ip"] = s.getsockname()[0]
        s.close()
    except Exception:
        pass
    if topic in ("processes", "all"):
        procs = []
        for p in psutil.process_iter(["name", "memory_info"]):
            try:
                procs.append((p.info["memory_info"].rss, p.info["name"]))
            except Exception:
                continue
        agg = {}
        for rss, n in procs:
            agg[n] = agg.get(n, 0) + rss
        d["top_memory"] = [{"name": n, "mb": int(v / 1024 ** 2)} for n, v in sorted(agg.items(), key=lambda t: -t[1])[:6]]
    try:
        d["volume_pct"] = get_volume()
    except Exception:
        pass
    return d


def _endpoint():
    from pycaw.pycaw import AudioUtilities
    return AudioUtilities.GetSpeakers().EndpointVolume


def get_volume() -> int:
    return round(_endpoint().GetMasterVolumeLevelScalar() * 100)


def set_volume(pct: int):
    ep = _endpoint()
    ep.SetMute(0, None)
    ep.SetMasterVolumeLevelScalar(max(0, min(100, pct)) / 100, None)
    return get_volume()


def change_volume(delta: int):
    return set_volume(get_volume() + delta)


def mute(on: bool = True):
    _endpoint().SetMute(1 if on else 0, None)


def media(op: str):
    winput.press({"play": "media_play", "pause": "media_play", "next": "media_next", "previous": "media_prev", "stop": "media_stop"}[op])


def lock():
    ctypes.windll.user32.LockWorkStation()


def show_desktop():
    import win32com.client
    win32com.client.Dispatch("Shell.Application").MinimizeAll()


def power(op: str):
    if op == "shutdown":
        subprocess.Popen(["shutdown", "/s", "/t", "15"], creationflags=NO_WINDOW)
    elif op == "restart":
        subprocess.Popen(["shutdown", "/r", "/t", "15"], creationflags=NO_WINDOW)
    elif op == "cancel":
        subprocess.Popen(["shutdown", "/a"], creationflags=NO_WINDOW)
    elif op == "sleep":
        ctypes.windll.powrprof.SetSuspendState(0, 1, 0)


WM_CLOSE = 0x0010


def close_app(name: str) -> list:
    closed = []
    for h in winput.top_windows():
        try:
            p = psutil.Process(winput.window_pid(h))
            pname = p.name()
        except Exception:
            continue
        title = winput.window_title(h)
        stem = os.path.splitext(pname)[0]
        if max(name_score(name, stem), name_score(name, title) * 0.9) >= 0.8:
            if pname.lower() in ("explorer.exe",) and "explorer" not in name.lower() and "gezgin" not in name.lower():
                continue
            ctypes.windll.user32.PostMessageW(h, WM_CLOSE, 0, 0)
            closed.append(title or stem)
    return closed


WINDOW_ALIASES = {"edge": "msedge", "krom": "chrome", "gezgin": "explorer", "dosya gezgini": "explorer",
                  "klasor": "explorer", "dosyalar": "explorer"}


def find_windows(app: str) -> list:
    q = norm(app.split("|")[0])
    q = WINDOW_ALIASES.get(q, q)
    own = os.getpid()
    out = []
    for h in winput.top_windows():
        try:
            pid = winput.window_pid(h)
            if pid == own:
                continue
            stem = norm(os.path.splitext(psutil.Process(pid).name())[0])
        except Exception:
            continue
        title = winput.window_title(h)
        if not title or winput.window_class(h) in ("Progman", "WorkerW", "Shell_TrayWnd", "CEF-OSC-WIDGET"):
            continue
        t = norm(title)
        score = max(name_score(q, stem), name_score(q, title) * 0.9)
        if len(q) >= 3 and (q in stem or re.search(rf"\b{re.escape(q)}\b", t)):
            score = max(score, 0.95)
        if score >= 0.8:
            out.append((h, title))
    return out


def window_op(op: str, app: str = None):
    if app:
        wins = find_windows(app)
        if not wins:
            return None
        targets = wins if op == "minimize" else wins[:1]
    else:
        h = winput.foreground()
        targets = [(h, winput.window_title(h))]
    u = ctypes.windll.user32
    for h, _ in targets:
        if op == "close":
            u.PostMessageW(h, WM_CLOSE, 0, 0)
        elif op == "minimize":
            u.ShowWindow(h, 6)
        elif op == "maximize":
            u.ShowWindow(h, 3)
            winput.focus(h)
        elif op in ("restore", "focus"):
            if u.IsIconic(h):
                u.ShowWindow(h, 9)
            winput.focus(h)
        elif op == "switch":
            if app:
                if u.IsIconic(h):
                    u.ShowWindow(h, 9)
                winput.focus(h)
            else:
                winput.press("alt+tab")
    return ", ".join(t for _, t in targets)
