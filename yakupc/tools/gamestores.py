import base64
import json
import logging
import os
import re
import subprocess
import time
import urllib.parse
import winreg
from pathlib import Path

import psutil

from ..textmatch import name_score, norm

log = logging.getLogger("yakupc.stores")

STEAM_KEY = r"Software\Valve\Steam"
EPIC_DATA = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / r"Epic\EpicGamesLauncher\Data"


def steam_dir():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STEAM_KEY) as k:
            return Path(winreg.QueryValueEx(k, "SteamPath")[0])
    except OSError:
        return None


def _steam_reg(name, default=None):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STEAM_KEY) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return default


def steam_running():
    return any((p.info["name"] or "").lower() == "steam.exe" for p in psutil.process_iter(["name"]))


def steam_game_running():
    try:
        return int(_steam_reg("RunningAppID", 0) or 0) != 0
    except (TypeError, ValueError):
        return False


def _vdf_blocks(text):
    out = []
    for m in re.finditer(r'"(\d{17})"\s*\{([^{}]*)\}', text):
        fields = dict(re.findall(r'"(\w+)"\s+"([^"]*)"', m.group(2)))
        out.append((m.group(1), fields, m.span(2)))
    return out


def steam_accounts():
    d = steam_dir()
    if not d:
        return []
    f = d / "config" / "loginusers.vdf"
    if not f.exists():
        return []
    current = (_steam_reg("AutoLoginUser", "") or "").lower()
    res = []
    for sid, fields, _ in _vdf_blocks(f.read_text(encoding="utf-8", errors="ignore")):
        acc = fields.get("AccountName", "")
        res.append({"steamid": sid, "account": acc, "persona": fields.get("PersonaName", acc),
                    "remembered": fields.get("RememberPassword", "0") == "1",
                    "current": acc.lower() == current})
    return res


def _pick_account(name, accounts):
    scored = []
    for a in accounts:
        s = max(name_score(name, a["persona"]), name_score(name, a["account"]))
        scored.append((s, a))
    scored.sort(key=lambda x: -x[0])
    if not scored or scored[0][0] < 0.6:
        return None, [a for _, a in scored]
    if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.05:
        return None, [a for s, a in scored if scored[0][0] - s < 0.05]
    return scored[0][1], []


def _set_login_user(account):
    d = steam_dir()
    f = d / "config" / "loginusers.vdf"
    text = f.read_text(encoding="utf-8", errors="ignore")
    blocks = _vdf_blocks(text)
    now = str(int(time.time()))
    for sid, fields, (a, b) in reversed(blocks):
        body = text[a:b]
        target = fields.get("AccountName", "").lower() == account.lower()
        updates = {"MostRecent": "1" if target else "0", "AutoLogin": "1" if target else "0"}
        if target:
            updates["AllowAutoLogin"] = "1"
            updates["Timestamp"] = now
        for key, val in updates.items():
            if re.search(rf'"{key}"\s+"[^"]*"', body, re.I):
                body = re.sub(rf'("{key}"\s+)"[^"]*"', rf'\g<1>"{val}"', body, flags=re.I)
            elif key in ("MostRecent", "AutoLogin") or target:
                indent = re.search(r'\n(\s*)"', body)
                pad = indent.group(1) if indent else "\t\t"
                body = body.rstrip() + f'\n{pad}"{key}"\t\t"{val}"\n' + pad[:-1]
        text = text[:a] + body + text[b:]
    bak = f.with_suffix(".vdf.yakupc.bak")
    if not bak.exists():
        bak.write_bytes(f.read_bytes())
    f.write_text(text, encoding="utf-8")
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STEAM_KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "AutoLoginUser", 0, winreg.REG_SZ, account)
        winreg.SetValueEx(k, "RememberPassword", 0, winreg.REG_DWORD, 1)


def _shutdown_steam(timeout=25):
    exe = steam_dir() / "steam.exe"
    if steam_running():
        subprocess.Popen([str(exe), "-shutdown"], creationflags=0x08000000)
        t0 = time.time()
        while steam_running() and time.time() - t0 < timeout:
            time.sleep(0.5)
        if steam_running():
            for p in psutil.process_iter(["name"]):
                if (p.info["name"] or "").lower() in ("steam.exe", "steamwebhelper.exe"):
                    try:
                        p.kill()
                    except psutil.Error:
                        pass
            time.sleep(1.0)


def steam_switch(name, confirmed=False):
    if not steam_dir():
        return {"ok": False, "msg": "Steam kurulu değil"}
    accounts = steam_accounts()
    if not accounts:
        return {"ok": False, "msg": "Steam'de kayıtlı hesap bulamadım"}
    if not name:
        return {"ok": False, "msg": "hangi hesap olduğunu sor", "options": [a["persona"] for a in accounts]}
    acc, options = _pick_account(name, accounts)
    if not acc:
        return {"ok": False, "msg": "hesabı tam çıkaramadım, hangisi diye sor", "options": [a["persona"] for a in options]}
    if acc["current"] and steam_running():
        return {"ok": True, "msg": f"Steam zaten {acc['persona']} hesabında"}
    if steam_game_running() and not confirmed:
        return {"ok": False, "need_confirm": True, "msg": "Steam'de açık bir oyun var; hesap değişince kapanacak. Önce kullanıcıya sor."}
    _set_login_user(acc["account"])
    _shutdown_steam()
    os.startfile(str(steam_dir() / "steam.exe"))
    msg = f"Steam {acc['persona']} hesabıyla yeniden açılıyor"
    if not acc["remembered"]:
        msg += "; bu hesabın şifresi kayıtlı olmayabilir, giriş ekranı çıkarsa şifreyi kullanıcı girmeli"
    return {"ok": True, "msg": msg}


def steam_installed():
    d = steam_dir()
    out = {}
    if not d:
        return out
    libs = {d}
    lf = d / "steamapps" / "libraryfolders.vdf"
    if lf.exists():
        for p in re.findall(r'"path"\s+"([^"]+)"', lf.read_text(encoding="utf-8", errors="ignore")):
            libs.add(Path(p.replace("\\\\", "\\")))
    for lib in libs:
        for acf in (lib / "steamapps").glob("appmanifest_*.acf"):
            try:
                t = acf.read_text(encoding="utf-8", errors="ignore")
                out[re.search(r'"appid"\s+"(\d+)"', t).group(1)] = re.search(r'"name"\s+"([^"]+)"', t).group(1)
            except Exception:
                continue
    return out


def steam_store_search(term):
    import httpx
    url = "https://store.steampowered.com/api/storesearch/"
    r = httpx.get(url, params={"term": term, "cc": "tr", "l": "turkish"}, timeout=8)
    r.raise_for_status()
    return [(str(i["id"]), i["name"]) for i in r.json().get("items", [])]


EXTRA = re.compile(r"\b(soundtrack|ost|artbook|demo|dlc|season pass|redkit|dedicated server|sdk|playtest)\b", re.I)


ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10"}
ALIASES = {"gta": "grand theft auto", "cs": "counter strike", "csgo": "counter strike global offensive",
           "rdr": "red dead redemption", "cod": "call of duty", "lol": "league of legends", "pubg": "pubg battlegrounds",
           "gow": "god of war", "ac": "assassins creed", "nfs": "need for speed"}


def _prep(text):
    words = re.sub(r"[^\w\s]", " ", norm(text)).split()
    out = []
    for w in words:
        w = ALIASES.get(w, w)
        out.append(ROMAN.get(w, w))
    return " ".join(out)


def _score(query, title):
    q, t = _prep(query), _prep(title)
    if q == t:
        return 1.0
    s = max(name_score(query, title), name_score(q, t))
    qw = q.split()
    if qw and all(w in t.split() for w in qw):
        s = max(s, 0.8 + 0.2 * len(q) / max(len(t), 1))
    return s


def _best(name, items, threshold=0.55):
    if not EXTRA.search(name):
        items = [(i, n) for i, n in items if not EXTRA.search(n)]
    scored = sorted(((_score(name, n), i, n) for i, n in items), key=lambda x: -x[0])
    if not scored or scored[0][0] < threshold:
        return None, [n for _, _, n in scored[:5]]
    close = [] if scored[0][0] >= 1.0 else [x for x in scored if scored[0][0] - x[0] < 0.03 and norm(x[2]) != norm(scored[0][2])]
    if close:
        return None, [scored[0][2]] + [n for _, _, n in close[:4]]
    return (scored[0][1], scored[0][2]), []


def steam_install(name):
    if not steam_dir():
        return {"ok": False, "msg": "Steam kurulu değil"}
    installed = steam_installed()
    hit, _ = _best(name, list(installed.items()), threshold=0.78)
    if hit:
        return {"ok": True, "msg": f"{hit[1]} zaten kurulu", "already": True}
    try:
        items = steam_store_search(name)
    except Exception as e:
        return {"ok": False, "msg": f"Steam mağazasına ulaşamadım: {e}"}
    hit, options = _best(name, items)
    if not hit:
        if options:
            return {"ok": False, "msg": "birden fazla oyun çıktı ya da emin değilim, hangisi diye sor", "options": options}
        return {"ok": False, "msg": f"Steam'de '{name}' adlı oyun bulamadım"}
    appid, title = hit
    os.startfile(f"steam://install/{appid}")
    return {"ok": True, "msg": f"Steam'de {title} için kurulum penceresi açıldı; kullanıcı Yükle'ye basıp konumu onaylamalı",
            "appid": appid, "title": title}


def epic_owned():
    f = EPIC_DATA / "Catalog" / "catcache.bin"
    if not f.exists():
        return []
    try:
        data = json.loads(base64.b64decode(f.read_bytes()))
    except Exception:
        return []
    out = []
    for it in data:
        if (it.get("mainGameItem") or {}).get("id"):
            continue
        cats = {c.get("path") for c in it.get("categories", [])}
        if not ({"games", "applications"} & cats):
            continue
        rel = (it.get("releaseInfo") or [{}])[0]
        app = rel.get("appId")
        if not app or "Windows" not in (rel.get("platform") or ["Windows"]):
            continue
        out.append({"title": it.get("title", app), "app": app, "ns": it.get("namespace"), "id": it.get("id")})
    return out


def epic_installed():
    d = EPIC_DATA / "Manifests"
    out = {}
    for item in d.glob("*.item") if d.exists() else []:
        try:
            j = json.loads(item.read_text(encoding="utf-8", errors="ignore"))
            out[j.get("AppName")] = j.get("DisplayName")
        except Exception:
            continue
    return out


def epic_install(name):
    owned = epic_owned()
    installed = epic_installed()
    hit, _ = _best(name, list(installed.items()), threshold=0.78)
    if hit:
        return {"ok": True, "msg": f"{hit[1]} zaten kurulu", "already": True}
    if owned:
        hit, options = _best(name, [(o["app"], o["title"]) for o in owned])
        if hit:
            o = next(x for x in owned if x["app"] == hit[0])
            uri = f"com.epicgames.launcher://apps/{o['ns']}%3A{o['id']}%3A{o['app']}?action=install"
            os.startfile(uri)
            return {"ok": True, "msg": f"Epic'te {o['title']} için kurulum başlatıldı; kullanıcı konumu onaylamalı"}
        if options:
            return {"ok": False, "msg": "kütüphanede birden fazla benzer oyun var, hangisi diye sor", "options": options}
    q = urllib.parse.quote(name)
    os.startfile(f"https://store.epicgames.com/tr/browse?q={q}&sortBy=relevancy&sortDir=DESC")
    return {"ok": True, "msg": f"'{name}' Epic kütüphanesinde yok; Epic mağazasında arama açıldı"}
