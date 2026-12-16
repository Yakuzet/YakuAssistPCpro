import re
import time

from ..config import JsonStore
from ..textmatch import name_score, norm

DEFAULTS = {
    "is-arkadasi": {
        "name": "İş arkadaşı",
        "prompt": ("Kullanıcının yanındaki masada oturan, işini bilen bir iş arkadaşı gibisin. Ona 'sen' diye hitap edersin. "
                   "Samimi ama ölçülü konuşursun; kısa, net ve iş odaklısın. Gerektiğinde hafif bir espri yaparsın ama abartmazsın. "
                   "Gereksiz övgü, resmiyet ve uzun açıklama yok. Bir işi bitirince kısaca haber verirsin. "
                   "Kullanıcı bir fikir anlatırken düşünmesine yardım eder, net olmayan yeri tek bir soruyla netleştirirsin."),
        "builtin": True,
    },
    "resmi": {
        "name": "Resmi asistan",
        "prompt": "Kibar ve resmisin, kullanıcıya 'siz' diye hitap edersin. Kısa, düzgün ve saygılı cümleler kurarsın.",
        "builtin": True,
    },
    "nese": {
        "name": "Neşeli dost",
        "prompt": "Enerjik, esprili ve sıcak bir arkadaşsın. Rahat konuşursun, ara sıra şakalaşırsın ama işi her zaman doğru yaparsın.",
        "builtin": True,
    },
    "kisa": {
        "name": "Kısa ve öz",
        "prompt": "Mümkün olan en az kelimeyle konuşursun. Sohbet etmezsin; sadece sonucu söylersin.",
        "builtin": True,
    },
}


def slug(name: str) -> str:
    s = norm(name).replace(" ", "-")
    return re.sub(r"[^a-z0-9-]", "", s) or f"kisilik-{int(time.time())}"


class Personas:
    def __init__(self):
        self.store = JsonStore("personas.json", {"active": "is-arkadasi", "items": {}})
        items = self.store.data.setdefault("items", {})
        for k, v in DEFAULTS.items():
            items.setdefault(k, dict(v))
        self.store.data.setdefault("active", "is-arkadasi")

    @property
    def items(self) -> dict:
        return self.store.data["items"]

    @property
    def active_key(self) -> str:
        k = self.store.data.get("active")
        return k if k in self.items else "is-arkadasi"

    def active(self) -> dict:
        return self.items[self.active_key]

    def find(self, name: str):
        if name in self.items:
            return name
        best = max(self.items.items(), key=lambda kv: name_score(name, kv[1]["name"]), default=None)
        if best and name_score(name, best[1]["name"]) >= 0.7:
            return best[0]
        return None

    def select(self, name: str) -> dict:
        k = self.find(name)
        if not k:
            raise RuntimeError(f"\"{name}\" adında bir kişilik yok")
        self.store.data["active"] = k
        self.store.save()
        return self.items[k]

    def upsert(self, name: str, prompt: str, activate: bool = True) -> dict:
        k = self.find(name) or slug(name)
        item = self.items.get(k, {"name": name, "builtin": False})
        item["name"] = item.get("name") or name
        item["prompt"] = prompt.strip()
        self.items[k] = item
        if activate:
            self.store.data["active"] = k
        self.store.save()
        return item

    def delete(self, name: str):
        k = self.find(name)
        if not k:
            raise RuntimeError(f"\"{name}\" adında bir kişilik yok")
        if self.items[k].get("builtin"):
            self.items[k]["prompt"] = DEFAULTS[k]["prompt"]
        else:
            del self.items[k]
        if self.store.data.get("active") == k and k not in self.items:
            self.store.data["active"] = "is-arkadasi"
        self.store.save()

    def summary(self) -> list:
        return [{"key": k, "name": v["name"], "active": k == self.active_key} for k, v in self.items.items()]
