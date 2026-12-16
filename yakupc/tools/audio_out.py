import re
import threading
import warnings
from dataclasses import dataclass

from ..textmatch import fold, name_score

FF_KEY = "{1DA5D803-D492-4EDD-8C23-E0C0FFEE7F0E} 0"
ENUM_KEY = "{A45C254E-DF1C-4EFD-8020-67D146A850E0} 24"
IFACE_KEY = "{B3F8FA53-0004-438E-9003-51A46E139BFC} 6"

FF_SPEAKERS, FF_LINE, FF_HEADPHONES, FF_HEADSET, FF_HANDSET, FF_SPDIF, FF_DISPLAY = 1, 2, 3, 5, 6, 8, 9

KIND_TEXT = {
    "headphones": "kulaklık",
    "builtin": "bilgisayarın hoparlörü",
    "external": "harici hoparlör",
    "display": "monitör/TV hoparlörü",
    "virtual": "sanal cihaz",
}

WORDS = [
    ("headphones", r"kulakl|headphone|headset|earbud|buds|airpods|kulaklig"),
    ("builtin", r"laptop|dizustu|dahili|bilgisayarin hoparlor|kendi hoparlor|ic hoparlor|notebook|built ?in|internal"),
    ("external", r"harici|disaridaki|dis hoparlor|bluetooth hoparlor|external|baglanan hoparlor|takili hoparlor"),
    ("display", r"monitor|ekran|televizyon|\btv\b|hdmi|displayport"),
    ("speakers", r"hoparlor|speaker|hoporlor"),
]

_com = threading.local()


def _co_init():
    if getattr(_com, "ready", False):
        return
    try:
        import comtypes
        comtypes.CoInitialize()
    except OSError:
        pass
    _com.ready = True


@dataclass
class Output:
    id: str
    name: str
    short: str
    kind: str
    default: bool = False

    @property
    def spoken(self):
        if self.kind == "builtin":
            return ("laptop hoparlörü" if _is_laptop() else "bilgisayar hoparlörü") + f" ({self.short})"
        return self.short

    def as_dict(self):
        return {"name": self.spoken, "full_name": self.name, "kind": KIND_TEXT.get(self.kind, self.kind), "default": self.default}


def _short(name):
    m = re.match(r"^(.*?)\s*\((.+)\)\s*$", name or "")
    if not m:
        return name
    first, inner = m.group(1).strip(), m.group(2).strip()
    generic = fold(first) in ("speakers", "headphones", "headset", "hoparlor", "kulaklik", "digital audio", "output")
    return inner if generic else first


def _is_laptop():
    try:
        import psutil
        return psutil.sensors_battery() is not None
    except Exception:
        return False


def _classify(name, ff, enum, iface):
    enum = (enum or "").upper()
    blob = fold(f"{name} {iface}")
    if enum in ("ROOT", "SWD") or re.search(r"virtual|cable|steam streaming|oculus|mixed reality|broadcast|sonar|voicemeeter", blob):
        return "virtual"
    if ff in (FF_HEADPHONES, FF_HEADSET, FF_HANDSET) or re.search(r"headphone|headset|buds|airpods|kulaklik", blob):
        return "headphones"
    if ff == FF_DISPLAY or re.search(r"hdmi|displayport|nvidia high definition|amd high definition|intel.*display", blob):
        return "display"
    if enum in ("BTHENUM", "USB", "BTHHFENUM") or "bluetooth" in blob:
        return "external"
    if ff in (FF_LINE, FF_SPDIF):
        return "external"
    return "builtin"


def outputs():
    _co_init()
    from pycaw.constants import DEVICE_STATE, EDataFlow
    from pycaw.pycaw import AudioUtilities
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        devs = AudioUtilities.GetAllDevices(EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value)
        try:
            default_id = AudioUtilities.GetSpeakers().id
        except Exception:
            default_id = None
    res = []
    for d in devs:
        p = d.properties
        name = d.FriendlyName or ""
        kind = _classify(name, p.get(FF_KEY), p.get(ENUM_KEY), p.get(IFACE_KEY))
        res.append(Output(d.id, name, _short(name), kind, d.id == default_id))
    return res


def current():
    for o in outputs():
        if o.default:
            return o
    return None


def set_default(o: Output):
    _co_init()
    from pycaw.constants import ERole
    from pycaw.pycaw import AudioUtilities
    AudioUtilities.SetDefaultDevice(o.id, [ERole.eConsole, ERole.eMultimedia, ERole.eCommunications])


def _intent(target):
    t = fold(target or "")
    for kind, rx in WORDS:
        if re.search(rx, t):
            return kind
    return None


def _by_name(target, outs):
    scored = []
    for o in outs:
        s = max(name_score(target, o.short), name_score(target, o.name))
        if s >= 0.7:
            scored.append((s, o))
    scored.sort(key=lambda x: -x[0])
    if not scored:
        return []
    best = scored[0][0]
    return [o for s, o in scored if best - s < 0.05]


def _narrow(target, found):
    if len(found) < 2 or not target:
        return found
    scored = sorted(((max(name_score(target, o.short), name_score(target, o.name)), o) for o in found), key=lambda x: -x[0])
    if scored[0][0] >= 0.4 and scored[0][0] - scored[1][0] >= 0.15:
        return [scored[0][1]]
    return found


def pick(target, outs=None):
    found, how = _pick(target, outs if outs is not None else outputs())
    if how != "ask":
        found = _narrow(target, found)
    return found, how


def _pick(target, outs):
    real = [o for o in outs if o.kind != "virtual"]
    named = _by_name(target, outs) if target else []
    if len(named) == 1:
        return named, "name"
    kind = _intent(target)
    if kind == "speakers":
        builtin = [o for o in real if o.kind == "builtin"]
        external = [o for o in real if o.kind == "external"]
        if external and builtin:
            return builtin + external, "ask"
        if external:
            return external, "kind"
        if builtin:
            return builtin, "kind"
        return [o for o in real if o.kind == "display"], "kind"
    if kind:
        found = [o for o in real if o.kind == kind]
        if kind == "builtin" and not found and not _is_laptop():
            found = [o for o in real if o.kind in ("external", "display")]
        return found, "kind"
    if named:
        return named, "name"
    return [], "none"


def switch(target):
    outs = outputs()
    found, how = pick(target, outs)
    options = [o.as_dict() for o in outs if o.kind != "virtual"]
    if not found:
        return {"ok": False, "msg": f"'{target}' için açık bir ses çıkışı bulamadım", "options": options}
    if len(found) > 1:
        return {"ok": False, "ask": True, "msg": "birden fazla uygun çıkış var, hangisi olsun diye sor",
                "options": [o.as_dict() for o in found]}
    o = found[0]
    if o.default:
        return {"ok": True, "msg": f"ses zaten {o.spoken} üzerinden çıkıyor", "device": o.as_dict()}
    set_default(o)
    o.default = True
    return {"ok": True, "msg": f"ses çıkışı {o.spoken} oldu", "device": o.as_dict()}
