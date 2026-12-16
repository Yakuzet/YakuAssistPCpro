import ctypes
import os
import re
import string
import subprocess
import uuid
import zipfile
from ctypes import wintypes
from pathlib import Path

from ..textmatch import name_score, norm, stems, synonyms_of

FOLDERID = {
    "desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "downloads": "374DE290-123F-4565-9164-39C4925E467B",
    "pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
    "music": "4BD8D571-6D19-48D3-BE97-422220080E43",
    "videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC",
    "profile": "5E6C858F-0E22-4760-9AFE-EA3317B67173",
}

KNOWN_WORDS = {
    "desktop": {"desktop", "masaustu", "masaustum", "masaustunde", "masaustundeki"},
    "documents": {"documents", "belgeler", "belgelerim", "dokumanlar", "dokumanlarim", "dokuman", "belge"},
    "downloads": {"downloads", "indirilenler", "indirmeler", "indirilen", "indirdiklerim"},
    "pictures": {"pictures", "resimler", "resimlerim", "fotograflar", "fotograflarim"},
    "music": {"music", "muzik", "muzikler", "muziklerim"},
    "videos": {"videos", "videolar", "videolarim"},
    "profile": {"home", "profile", "kullanici", "kullanici klasoru", "kullanici klasorum", "ev"},
    "users": {"users", "kullanicilar"},
    "appdata": {"appdata"},
    "program files": {"program files", "programfiles", "program dosyalari"},
}

TEXT_EXT = {".txt", ".md", ".log", ".json", ".csv", ".ini", ".cfg", ".py", ".js", ".html", ".xml", ".yaml", ".yml", ".bat", ".ps1", ".srt"}
SKIP_DIRS = {"$recycle.bin", "system volume information", "windows", "$windows.~bt", "$winreagent", "recovery", "node_modules", ".git"}


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]


def known_folder(key: str) -> Path:
    if key == "users":
        return Path(os.environ.get("SystemDrive", "C:") + "\\Users")
    if key == "appdata":
        return Path(os.environ.get("APPDATA", ""))
    if key == "program files":
        return Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    gid = uuid.UUID(FOLDERID[key])
    g = _GUID.from_buffer_copy(gid.bytes_le)
    p = ctypes.c_wchar_p()
    if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) == 0:
        val = p.value
        ctypes.windll.ole32.CoTaskMemFree(p)
        return Path(val)
    return Path.home() / key.capitalize()


def drives() -> list:
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    return [f"{c}:\\" for i, c in enumerate(string.ascii_uppercase) if mask & (1 << i)]


def root_of(segment: str):
    raw = segment.strip()
    if re.match(r"^[A-Za-z]:[\\/]", raw) and Path(raw).exists():
        return Path(raw)
    for alt in raw.split("|"):
        n = norm(alt)
        m = re.fullmatch(r"([a-z])(?: ?:)?(?: ?(?:surucusu|surucu|diski|disk|drive)(?:n?(?:deki|daki|den|dan|de|da|e|a)|ye|ya)?|'? ?(?:deki|daki|den|dan|de|da|ye|ya|ndeki|ndaki))?", n)
        if m and len(n) <= 20:
            d = m.group(1).upper() + ":\\"
            if Path(d).exists():
                return Path(d)
        for key, words in KNOWN_WORDS.items():
            if n in words:
                return known_folder(key)
        for pool in (set(stems(n)), synonyms_of(n)):
            best, best_len = None, 0
            for key, words in KNOWN_WORDS.items():
                hit = max((len(w) for w in pool & words), default=0)
                if hit > best_len:
                    best, best_len = key, hit
            if best:
                return known_folder(best)
    return None


def _children(folder: Path, want_files: bool):
    try:
        with os.scandir(folder) as it:
            for e in it:
                try:
                    is_dir = e.is_dir()
                except OSError:
                    continue
                if is_dir and e.name.lower() in SKIP_DIRS:
                    continue
                if is_dir or want_files:
                    yield e.name, Path(e.path), is_dir
    except OSError:
        return


def _step(folder: Path, segment: str, want_files: bool, depth: int = 2):
    found = []
    frontier = [(folder, 0)]
    seen = 0
    while frontier:
        cur, d = frontier.pop(0)
        for name, path, is_dir in _children(cur, want_files):
            seen += 1
            sc = name_score(segment, name)
            if not is_dir:
                sc -= 0.02
            if sc >= 0.62:
                found.append((sc - 0.08 * d, path))
            if is_dir and d + 1 < depth and seen < 4000:
                frontier.append((path, d + 1))
        if found and d == 0 and max(s for s, _ in found) >= 0.85:
            break
    found.sort(key=lambda t: -t[0])
    return found


def default_roots() -> list:
    out = []
    for k in ("documents", "desktop", "downloads", "profile", "pictures", "music", "videos"):
        try:
            out.append(known_folder(k))
        except Exception:
            pass
    return out


def resolve(segments, want_files: bool = True, limit: int = 5) -> list:
    return [p for _, p in resolve_scored(segments, want_files, limit)]


def resolve_scored(segments, want_files: bool = True, limit: int = 5) -> list:
    if isinstance(segments, str):
        segments = [s for s in re.split(r"[\\/>]+", segments) if s.strip()]
    segments = [s for s in segments if s and s.strip()]
    if not segments:
        return []
    first = root_of(segments[0])
    if first is not None:
        current = [(1.0, first)]
        rest = segments[1:]
    else:
        current = [(0.95, r) for r in default_roots()]
        rest = segments
    if not rest:
        return current[:1]
    for i, seg in enumerate(rest):
        last = i == len(rest) - 1
        nxt = []
        for base_score, folder in current[:4]:
            for sc, p in _step(folder, seg, want_files and last, depth=2 if first is None and i == 0 else 2):
                nxt.append((base_score * sc, p))
        if not nxt:
            return []
        dedup = {}
        for sc, p in nxt:
            if p not in dedup or dedup[p] < sc:
                dedup[p] = sc
        current = sorted(((s, p) for p, s in dedup.items()), key=lambda t: -t[0])
    best = current[0][0]
    return [(s, p) for s, p in current if s >= best - 0.12][:limit]


def open_path(path: Path):
    if path.is_dir():
        subprocess.Popen(["explorer.exe", str(path)])
    else:
        os.startfile(str(path))


def reveal(path: Path):
    subprocess.Popen(["explorer.exe", "/select,", str(path)])


def listing(path: Path, limit: int = 300):
    dirs, files = [], []
    try:
        with os.scandir(path) as it:
            for e in it:
                if e.name.startswith(("$", "~$")) or e.name.lower() in ("desktop.ini", "thumbs.db"):
                    continue
                try:
                    if e.is_dir():
                        dirs.append({"name": e.name, "dir": True, "path": e.path})
                    else:
                        st = e.stat()
                        files.append({"name": e.name, "dir": False, "path": e.path, "size": st.st_size, "mtime": st.st_mtime})
                except OSError:
                    continue
    except OSError as ex:
        raise RuntimeError(str(ex))
    dirs.sort(key=lambda x: norm(x["name"]))
    files.sort(key=lambda x: norm(x["name"]))
    return (dirs + files)[:limit], len(dirs), len(files)


def read_text(path: Path, max_chars: int = 20000) -> str:
    ext = path.suffix.lower()
    if ext == ".docx":
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "ignore")
        xml = re.sub(r"</w:p>", "\n", xml)
        text = re.sub(r"<[^>]+>", "", xml)
        import html
        return html.unescape(text)[:max_chars]
    if ext in TEXT_EXT or path.stat().st_size < 200_000:
        raw = path.read_bytes()[: max_chars * 4]
        for enc in ("utf-8", "utf-16", "cp1254"):
            try:
                txt = raw.decode(enc)
                if "\x00" in txt and enc == "utf-8":
                    continue
                return txt[:max_chars]
            except UnicodeDecodeError:
                continue
    raise RuntimeError("Bu dosya türünü metin olarak gösteremiyorum")


def search_index(term: str, limit: int = 15) -> list:
    try:
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        conn = win32com.client.Dispatch("ADODB.Connection")
        conn.Open("Provider=Search.CollatorDSO;Extended Properties='Application=Windows';")
        safe = term.replace("'", "''")
        rs, _ = conn.Execute(
            f"SELECT TOP {limit} System.ItemPathDisplay FROM SYSTEMINDEX WHERE System.FileName LIKE '%{safe}%'")
        out = []
        while not rs.EOF:
            out.append(rs.Fields.Item("System.ItemPathDisplay").Value)
            rs.MoveNext()
        conn.Close()
        return [p for p in out if p]
    except Exception:
        return []


def find(term: str, limit: int = 15) -> list:
    hits = search_index(term, limit)
    if hits:
        return hits
    res = []
    for root in default_roots():
        for dirpath, dirnames, filenames in os.walk(root):
            depth = Path(dirpath).relative_to(root).parts
            if len(depth) > 3:
                dirnames[:] = []
                continue
            dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith(".")]
            for n in dirnames + filenames:
                if name_score(term, n) >= 0.8:
                    res.append(str(Path(dirpath) / n))
                    if len(res) >= limit:
                        return res
    return res
