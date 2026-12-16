import json
import logging
import os
import re
import subprocess
import threading
import time
import winreg
from pathlib import Path

import psutil

from ..textmatch import best_matches, name_score, norm
from . import winput

log = logging.getLogger("yakupc.apps")
NO_WINDOW = 0x08000000

JUNK = re.compile(r"(uninstall|unins\d*|kald[iı]r|readme|help|website|web site|manual|documentation|release notes|license|support|changelog|crash ?report|crash ?handler|bug ?report|updater|update$|setup|install|vc_?redist|directx|dotnet|redist|helper|benioku|yard[iı]m)", re.I)
EXE_JUNK = re.compile(r"(unins|uninstall|setup|install|update|updater|crash|report|helper|redist|vcredist|dxsetup|launcherpatcher|cef|elevate|service|notif|7z|unitycrash|ue4prereq|dotnet|vc_redist)", re.I)

BUILTIN = [
    ("Hesap Makinesi|Calculator", "calc.exe"),
    ("Not Defteri|Notepad", "notepad.exe"),
    ("Paint", "mspaint.exe"),
    ("Görev Yöneticisi|Task Manager", "taskmgr.exe"),
    ("Komut İstemi|Command Prompt|cmd", "cmd.exe"),
    ("PowerShell", "powershell.exe"),
    ("Terminal|Windows Terminal", "wt.exe"),
    ("Dosya Gezgini|File Explorer|Explorer|Bu bilgisayar", "explorer.exe"),
    ("Denetim Masası|Control Panel", "control.exe"),
    ("Ayarlar|Settings|Windows Ayarları", "ms-settings:"),
    ("Ekran Alıntısı Aracı|Snipping Tool", "ms-screenclip:"),
    ("Microsoft Store|Mağaza", "ms-windows-store:"),
    ("Kayıt Defteri Düzenleyicisi|Registry Editor|regedit", "regedit.exe"),
    ("Aygıt Yöneticisi|Device Manager", "devmgmt.msc"),
    ("Disk Yönetimi|Disk Management", "diskmgmt.msc"),
    ("Ses Ayarları|Sound Settings", "ms-settings:sound"),
    ("Bluetooth Ayarları|Bluetooth", "ms-settings:bluetooth"),
    ("Ekran Ayarları|Display Settings", "ms-settings:display"),
    ("Wi-Fi Ayarları|Ağ Ayarları|Network Settings", "ms-settings:network"),
    ("Windows Update|Güncellemeler", "ms-settings:windowsupdate"),
    ("Geri Dönüşüm Kutusu|Recycle Bin|Çöp Kutusu", "shell:RecycleBinFolder"),
]


class App:
    __slots__ = ("name", "target", "kind", "source", "extra")

    def __init__(self, name, target, kind, source, extra=None):
        self.name, self.target, self.kind, self.source, self.extra = name, target, kind, source, extra or {}

    def to_dict(self):
        return {"name": self.name, "target": self.target, "kind": self.kind, "source": self.source}


def _start_menu_dirs():
    return [Path(os.environ.get("ProgramData", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs",
            Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs"]


def _desktop_dirs():
    from .files import known_folder
    out = []
    try:
        out.append(known_folder("desktop"))
    except Exception:
        pass
    out.append(Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop")
    return out


def _scan_shortcuts(dirs, source):
    out = []
    for d in dirs:
        if not d.exists():
            continue
        for p in d.rglob("*"):
            if p.suffix.lower() not in (".lnk", ".url", ".appref-ms"):
                continue
            if JUNK.search(p.stem):
                continue
            out.append(App(p.stem, str(p), "file", source))
    return out


def _start_apps():
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                           capture_output=True, timeout=25, creationflags=NO_WINDOW)
        data = json.loads(r.stdout.decode("utf-8", "ignore") or "[]")
        if isinstance(data, dict):
            data = [data]
        out = []
        for a in data:
            name, aid = a.get("Name"), a.get("AppID")
            if not name or not aid or JUNK.search(name):
                continue
            if aid.lower().startswith(("http", "{")) and "\\" not in aid and "!" not in aid:
                continue
            out.append(App(name, aid, "aumid", "start"))
        return out
    except Exception as e:
        log.warning("Get-StartApps failed: %s", e)
        return []


def _vdf_paths(text):
    return re.findall(r'"path"\s+"([^"]+)"', text)


def _steam_games():
    out = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            steam = Path(winreg.QueryValueEx(k, "SteamPath")[0])
    except OSError:
        return out
    libs = {steam}
    lf = steam / "steamapps" / "libraryfolders.vdf"
    if lf.exists():
        for p in _vdf_paths(lf.read_text(encoding="utf-8", errors="ignore")):
            libs.add(Path(p.replace("\\\\", "\\")))
    for lib in libs:
        for acf in (lib / "steamapps").glob("appmanifest_*.acf"):
            try:
                t = acf.read_text(encoding="utf-8", errors="ignore")
                appid = re.search(r'"appid"\s+"(\d+)"', t).group(1)
                name = re.search(r'"name"\s+"([^"]+)"', t).group(1)
                if JUNK.search(name) or "steamworks" in name.lower() or "proton" in name.lower():
                    continue
                out.append(App(name, f"steam://rungameid/{appid}", "uri", "steam"))
            except Exception:
                continue
    exe = steam / "steam.exe"
    if exe.exists():
        out.append(App("Steam", str(exe), "file", "steam"))
    return out


def _epic_games():
    out = []
    d = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / r"Epic\EpicGamesLauncher\Data\Manifests"
    for item in d.glob("*.item") if d.exists() else []:
        try:
            j = json.loads(item.read_text(encoding="utf-8", errors="ignore"))
            ns, cid, an = j.get("CatalogNamespace"), j.get("CatalogItemId"), j.get("AppName")
            uri = f"com.epicgames.launcher://apps/{ns}%3A{cid}%3A{an}?action=launch&silent=true"
            out.append(App(j.get("DisplayName", an), uri, "uri", "epic"))
        except Exception:
            continue
    return out


def _app_paths():
    out = []
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths") as root:
                i = 0
                while True:
                    try:
                        sub = winreg.EnumKey(root, i)
                    except OSError:
                        break
                    i += 1
                    try:
                        with winreg.OpenKey(root, sub) as k:
                            path = winreg.QueryValueEx(k, "")[0].strip('"')
                        if path and Path(path).exists() and not EXE_JUNK.search(sub):
                            out.append(App(Path(sub).stem, path, "file", "apppaths"))
                    except OSError:
                        continue
        except OSError:
            continue
    return out


class AppIndex:
    def __init__(self, memory):
        self.memory = memory
        self.apps = []
        self.ready = threading.Event()
        self.lock = threading.Lock()

    def refresh_async(self):
        threading.Thread(target=self.refresh, daemon=True, name="app-index").start()

    def refresh(self):
        t0 = time.time()
        found = [App(alias.strip(), t, "builtin", "builtin", {"display": n.split("|")[0]}) for n, t in BUILTIN for alias in n.split("|")]
        for fn in (_steam_games, _epic_games, lambda: _scan_shortcuts(_desktop_dirs(), "desktop"),
                   lambda: _scan_shortcuts(_start_menu_dirs(), "startmenu"), _start_apps, _app_paths):
            try:
                found.extend(fn())
            except Exception as e:
                log.warning("index source failed: %s", e)
        seen, uniq = set(), []
        for a in found:
            key = (norm(a.name), a.target.lower() if a.kind == "builtin" else a.kind)
            if key in seen:
                continue
            seen.add(key)
            uniq.append(a)
        with self.lock:
            self.apps = uniq
        self.ready.set()
        log.info("indexed %d apps in %.1fs", len(uniq), time.time() - t0)

    def learned(self):
        return self.memory.data.setdefault("apps", {})

    def find(self, query: str, limit: int = 5):
        self.ready.wait(timeout=30)
        results = []
        for alias, info in self.learned().items():
            sc = max(name_score(q, alias) for q in query.split("|"))
            if sc >= 0.8:
                results.append((min(1.0, sc + 0.05), App(info.get("name", alias), info["target"], info.get("kind", "file"), "learned", info)))
        with self.lock:
            apps = list(self.apps)
        prio = {"learned": 0.05, "steam": 0.03, "epic": 0.03, "builtin": 0.02, "startmenu": 0.01, "start": 0.0, "desktop": 0.01, "apppaths": -0.02}
        for sc, a in best_matches(query, apps, key=lambda a: a.name, limit=limit * 3, threshold=0.7):
            results.append((sc + prio.get(a.source, 0), a))
        results.sort(key=lambda t: -t[0])
        out, seen = [], set()
        for sc, a in results:
            k = a.target.lower()
            if k in seen:
                continue
            seen.add(k)
            out.append((sc, a))
        return out[:limit]

    def names(self, limit=400):
        with self.lock:
            return [a.name for a in self.apps][:limit]

    def learn(self, alias: str, target: str, kind: str = "file", name: str = None):
        self.learned()[norm(alias)] = {"name": name or alias, "target": target, "kind": kind, "at": time.time()}
        self.memory.save()

    def forget(self, alias: str) -> bool:
        n = norm(alias)
        ok = self.learned().pop(n, None) is not None
        if ok:
            self.memory.save()
        return ok


def launch(app: App, args: str = ""):
    t = app.target
    if app.kind == "aumid":
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{t}"])
    elif app.kind in ("uri", "builtin") and (":" in t and not re.match(r"^[A-Za-z]:\\", t)):
        os.startfile(t)
    else:
        p = Path(t)
        if p.suffix.lower() == ".exe":
            subprocess.Popen([str(p)] + (args.split() if args else []), cwd=str(p.parent),
                             creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        else:
            os.startfile(t)


def best_exe(folder: Path, hint: str):
    cands = []
    base = folder.name
    for dirpath, dirnames, filenames in os.walk(folder):
        depth = len(Path(dirpath).relative_to(folder).parts)
        if depth > 3:
            dirnames[:] = []
            continue
        for f in filenames:
            if not f.lower().endswith(".exe"):
                continue
            p = Path(dirpath) / f
            stem = p.stem
            sc = max(name_score(hint, stem), name_score(base, stem) * 0.95)
            if EXE_JUNK.search(stem):
                sc -= 0.5
            if "launcher" in stem.lower():
                sc -= 0.05
            sc -= 0.07 * depth
            try:
                sc += min(p.stat().st_size / 50_000_000, 0.15)
            except OSError:
                pass
            cands.append((sc, p))
    cands.sort(key=lambda t: -t[0])
    return cands


def foreground_exe():
    try:
        h = winput.foreground()
        return psutil.Process(winput.window_pid(h)).exe(), winput.window_title(h)
    except Exception:
        return None, ""


def windows_search(query: str, enter: bool = False):
    winput.press("win")
    time.sleep(0.6)
    winput.type_text(query, delay=0.01)
    if enter:
        time.sleep(1.4)
        winput.press("enter")


def search_best_match_name(timeout: float = 2.5):
    try:
        import uiautomation as auto
        auto.SetGlobalSearchTimeout(1)
        t0 = time.time()
        while time.time() - t0 < timeout:
            fg = auto.GetForegroundControl()
            if fg:
                for c, d in auto.WalkControl(fg, maxDepth=12):
                    if c.ControlTypeName == "ListItemControl" and c.Name:
                        return c.Name
            time.sleep(0.25)
    except Exception as e:
        log.debug("search ui read failed: %s", e)
    return None
