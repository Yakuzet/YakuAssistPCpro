import re
import unicodedata
from difflib import SequenceMatcher

_FOLD = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"})

SUFFIXES = sorted({
    "lerindeki", "larındaki", "lerinde", "larında", "lerini", "larını", "lerine", "larına",
    "ndeki", "ndaki", "nteki", "ntaki", "deki", "daki", "teki", "taki",
    "inden", "ından", "undan", "ünden", "nden", "ndan", "den", "dan", "ten", "tan",
    "inde", "ında", "unda", "ünde", "nde", "nda", "de", "da", "te", "ta",
    "leri", "ları", "ler", "lar", "nin", "nın", "nun", "nün", "in", "ın", "un", "ün",
    "yi", "yı", "yu", "yü", "ni", "nı", "nu", "nü", "ye", "ya", "ne", "na",
    "si", "sı", "su", "sü", "i", "ı", "u", "ü", "e", "a", "y",
}, key=len, reverse=True)

SYNONYMS = [
    {"uygulamalar", "uygulama", "apps", "app", "applications", "application", "programlar", "program", "programs", "software"},
    {"oyunlar", "oyun", "games", "game"},
    {"belgeler", "belgelerim", "dokumanlar", "dokumanlarim", "dokuman", "documents", "document", "docs", "evraklar"},
    {"indirilenler", "indirmeler", "downloads", "download"},
    {"resimler", "resimlerim", "fotograflar", "fotolar", "pictures", "photos", "images", "img"},
    {"muzik", "muzikler", "muziklerim", "sarkilar", "music", "songs"},
    {"videolar", "videolarim", "videos", "video", "filmler", "movies"},
    {"masaustu", "desktop"},
    {"hikaye", "hikayeler", "hikayelerim", "oyku", "oykuler", "stories", "story"},
    {"projeler", "proje", "projects", "project"},
    {"yedek", "yedekler", "backup", "backups"},
    {"ayarlar", "settings", "config"},
    {"ders", "dersler", "school", "okul", "lessons"},
    {"is", "isler", "work"},
    {"notlar", "not", "notes"},
    {"araclar", "arac", "tools", "tool"},
    {"kullanicilar", "kullanici", "users", "user"},
    {"yazi tipleri", "fonts"},
    {"ekran goruntuleri", "screenshots"},
]


def lower_tr(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


def fold(s: str) -> str:
    s = lower_tr(s).translate(_FOLD)
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


def norm(s: str) -> str:
    s = fold(s)
    s = re.sub(r"[’'`´]", "'", s)
    s = re.sub(r"[^a-z0-9' ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def strip_apostrophe(word: str) -> str:
    return word.split("'")[0] if "'" in word else word


_FOLDED_SUFFIXES = sorted({fold(x) for x in SUFFIXES}, key=len, reverse=True)


def stems(word: str, min_len: int = 3) -> list:
    w = norm(word).replace(" ", "")
    if "'" in w:
        return [strip_apostrophe(w)]
    out = [w]
    frontier = [w]
    for _ in range(3):
        nxt = []
        for cur in frontier:
            for suf in _FOLDED_SUFFIXES:
                if cur.endswith(suf) and len(cur) - len(suf) >= min_len:
                    st = cur[: -len(suf)]
                    if st not in out:
                        out.append(st)
                        nxt.append(st)
        frontier = nxt
    return out


def synonyms_of(word: str) -> set:
    cands = set(stems(word))
    found = set(cands)
    for group in SYNONYMS:
        g = {norm(x).replace(" ", "") for x in group}
        if cands & g:
            found |= g
    return found


def ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def name_score(query: str, name: str) -> float:
    qn = norm(query)
    nn = norm(re.sub(r"\.[A-Za-z0-9]{1,5}$", "", name))
    if not qn or not nn:
        return 0.0
    if qn == nn:
        return 1.0
    qc, nc = qn.replace(" ", ""), nn.replace(" ", "")
    if qc == nc:
        return 0.99
    best = ratio(qc, nc)
    variants = {}
    for alt in query.split("|"):
        alt = alt.strip()
        if not alt:
            continue
        words = norm(alt).split()
        if not words:
            continue
        head = "".join(words[:-1])
        last = words[-1]
        own = stems(last)
        for st in synonyms_of(last):
            kind = "full" if st == own[0] else ("stem" if st in own else "syn")
            v = head + st
            if variants.get(v) != "full":
                variants[v] = kind
    nstems = set(stems(nc)) | {nc}
    nstems_long = set(stems(nc, min_len=4)) | {nc}
    for v, kind in variants.items():
        if not v:
            continue
        min_prefix = 3 if kind == "full" else 4
        if v in (nstems_long if kind == "syn" else nstems):
            best = max(best, 0.97)
        elif len(v) >= min_prefix and (nc.startswith(v) or v.startswith(nc)) and min(len(v), len(nc)) >= min_prefix:
            best = max(best, 0.85 + 0.1 * min(len(v), len(nc)) / max(len(v), len(nc)))
        elif len(v) >= 4 and v in nc:
            best = max(best, 0.8)
        else:
            best = max(best, ratio(v, nc) * 0.95)
    qt, nt = set(qn.split()), set(nn.split())
    if qt and nt:
        overlap = len(qt & nt) / len(qt)
        if overlap == 1.0:
            best = max(best, 0.9)
        else:
            best = max(best, overlap * 0.8)
    return min(best, 1.0)


def best_matches(query: str, names, key=lambda x: x, limit: int = 5, threshold: float = 0.6):
    scored = []
    for item in names:
        sc = name_score(query, key(item))
        if sc >= threshold:
            scored.append((sc, item))
    scored.sort(key=lambda t: -t[0])
    return scored[:limit]
