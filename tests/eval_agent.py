import argparse
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ.setdefault("YAKUPC_HOME", tempfile.mkdtemp(prefix="yakupc-eval-"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yakupc.brain import agent as agentmod
from yakupc.brain.llm import Llm
from yakupc.brain.persona import Personas
from yakupc.textmatch import norm
from yakupc.tools import web

web.default_browser = lambda: "edge"

OUTPUTS = {
    "laptop": {"name": "laptop hoparlörü", "full_name": "Speakers (Realtek(R) Audio)", "kind": "laptop hoparlörü", "default": True},
    "harici": {"name": "JBL Flip 5", "full_name": "JBL Flip 5 Stereo", "kind": "harici hoparlör", "default": False},
    "kulaklik": {"name": "HyperX kulaklık", "full_name": "Headphones (HyperX Cloud II)", "kind": "kulaklık", "default": False},
}


def fake_audio_output(target):
    t = norm(str(target or ""))
    if t in ("liste", "list", "hepsi", "cikislar"):
        return {"ok": True, "msg": "ses çıkışları", "data": {"outputs": list(OUTPUTS.values())}}
    if t in ("su an", "suan", "simdiki", "current", "hangisi"):
        return {"ok": True, "msg": "şu an ses laptop hoparlörü üzerinden çıkıyor", "data": {"device": OUTPUTS["laptop"]}}
    if not t:
        return {"ok": False, "msg": "hangi çıkış olduğunu sor"}
    for key, words in (("harici", ("harici", "jbl", "dis", "flip")), ("laptop", ("laptop", "dahili", "realtek", "bilgisayarin")),
                       ("kulaklik", ("kulak", "headphone", "hyperx"))):
        if any(w in t for w in words):
            return {"ok": True, "msg": f"ses çıkışı {OUTPUTS[key]['name']} oldu", "data": {"device": OUTPUTS[key]}}
    if "hoparlor" in t or "speaker" in t:
        return {"ok": False, "msg": "birden fazla uygun çıkış var, hangisi olsun diye sor",
                "data": {"options": [OUTPUTS["laptop"], OUTPUTS["harici"]]}, "need_choice": True}
    return {"ok": False, "msg": f"'{target}' için açık bir ses çıkışı bulamadım", "data": {"options": list(OUTPUTS.values())}}


FAKE_INFO = {
    "time": "16.12.2026 14:30", "os": "Windows 11 Pro", "computer_name": "MASAUSTU",
    "cpu": {"name": "AMD Ryzen 7 7800X3D 8-Core Processor", "usage_pct": 7.5, "cores": 8, "threads": 16},
    "ram": {"used_gb": 11.4, "total_gb": 31.9, "usage_pct": 36},
    "gpu": [{"name": "NVIDIA GeForce RTX 4070", "vram_gb": 12}],
    "disks": [{"drive": "C:\\", "free_gb": 214, "total_gb": 931, "usage_pct": 77},
              {"drive": "D:\\", "free_gb": 1210, "total_gb": 1863, "usage_pct": 35}],
    "uptime": "3:12:44",
}


class Settings:
    assistant_name = "Yaku"
    wake_phrase = "hey yaku"
    preferred_browser = ""
    llm_model = os.environ.get("YAKUPC_EVAL_MODEL", "gemma4:e4b-it-qat")
    llm_host = "http://127.0.0.1:11434"
    llm_keep_alive_min = 10
    follow_up_sec = 8

    def save(self):
        pass


class Scroller:
    def __init__(self):
        self.active = False


class FakeYouTube:
    def __init__(self, rec, open_=False, scrolling=False):
        self.rec = rec
        self.open_ = open_
        self.scroller = Scroller()
        self.scroller.active = scrolling

    def window(self, browser=None):
        return 1 if self.open_ else None

    def key(self, op):
        self.rec.append(("youtube", {"op": op}, "fast"))

    def stop_scroll(self):
        if self.scroller.active:
            self.rec.append(("youtube", {"op": "stop_scroll"}, "fast"))
        self.scroller.active = False


class FakeUi:
    def __init__(self):
        self.finals = []

    def assistant_text(self, text, final=False):
        if final and text:
            self.finals.append(text)

    def __getattr__(self, name):
        return lambda *a, **k: None


class FakeSpeaker:
    def __getattr__(self, name):
        return lambda *a, **k: None


class FakeMemory:
    def __init__(self):
        self.data = {"facts": [], "apps": {}}

    def save(self):
        pass


def _hit(value, words):
    return any(norm(w) in norm(str(value)) for w in words)


class StubTools:
    def __init__(self, agent, rec, case):
        self.agent = agent
        self.rec = rec
        self.unknown = [norm(u) for u in case.get("unknown", ())]
        self.ambiguous = case.get("ambiguous", {})
        self.missing = [norm(u) for u in case.get("missing", ())]

    def run(self, tool, args):
        args = args or {}
        self.rec.append((tool, args, "llm"))
        yt = self.agent.youtube
        flat = norm(json.dumps(args, ensure_ascii=False))
        for key, cands in self.ambiguous.items():
            if tool in ("open_app", "open_folder", "list_folder") and norm(key) in flat:
                return {"ok": False, "msg": "birden fazla eşleşme var, hangisi olduğunu sor", "data": {"candidates": cands}}
        if tool in ("open_folder", "list_folder", "show_file") and any(m in flat for m in self.missing):
            return {"ok": False, "msg": "bulunamadı", "data": {"path": args.get("path")}}
        if tool in ("youtube", "volume", "power", "media", "window", "browser", "persona") and not args.get("op"):
            return {"ok": False, "msg": f"{tool} için argümanlar hatalı: missing 1 required positional argument: 'op'"}
        if tool == "open_app":
            name = norm(str(args.get("name", "")))
            if any(u in name for u in self.unknown):
                return {"ok": False, "msg": "uygulama bulunamadı; kullanıcıya nerede olduğunu sor", "data": {"benzer": [], "windows_search_best": None}}
            if "youtube" in name:
                yt.open_ = True
            return {"ok": True, "msg": f"{str(args.get('name', '')).split('|')[0]} açıldı"}
        if tool == "learn_app":
            return {"ok": True, "msg": "exe bulundu, açıldı ve hatırlandı"}
        if tool in ("list_folder", "show_file", "find_files"):
            return {"ok": True, "msg": "listelendi ve ekranda gösterildi",
                    "data": {"path": str(args.get("path", args.get("query", ""))), "folders": 2, "files": 3,
                             "first_items": ["eski/", "taslaklar/", "ejderha.txt", "orman.docx", "notlar.txt"]}}
        if tool == "system_info":
            return {"ok": True, "msg": "bilgiler", "data": FAKE_INFO}
        if tool == "youtube":
            op = args.get("op")
            if op in ("open", "search"):
                yt.open_ = True
                return {"ok": True, "msg": "YouTube açıldı (edge)"}
            if op == "play" and not yt.open_ and norm(str(args.get("title") or args.get("query") or "")) not in ("ilk", "ikinci", "ucuncu", "1", "2", "3"):
                yt.open_ = True
                return {"ok": True, "msg": f"YouTube açıldı, '{args.get('title') or args.get('query')}' başlatıldı"}
            if not yt.open_:
                return {"ok": False, "msg": "Açık bir YouTube penceresi bulamadım. Önce YouTube'u açmamı söyleyebilirsin."}
            if op == "scroll":
                yt.scroller.active = True
                return {"ok": True, "msg": "kaydırılıyor, kullanıcı 'dur' diyene kadar"}
            if op == "stop_scroll":
                yt.scroller.active = False
                return {"ok": True, "msg": "durduruldu"}
            if op == "list":
                return {"ok": True, "msg": "ekrandaki videolar", "data": {"titles": ["Minecraft 1.22 Güncellemesi Geldi", "Lofi Hip Hop Radio", "Türkiye Gezi Vlogu"]}}
            if op == "play":
                return {"ok": True, "msg": f"'{args.get('title') or args.get('query') or 'ilk'}' başlatıldı"}
            return {"ok": True, "msg": f"{op} yapıldı"}
        if tool == "open_url":
            if "youtube" in str(args.get("url", "")).lower():
                yt.open_ = True
            return {"ok": True, "msg": f"{args.get('url')} açıldı"}
        if tool == "power":
            if args.get("op") in ("shutdown", "restart"):
                pend = getattr(self, "pending", {})
                self.pending = pend
                p = pend.pop(args["op"], None)
                turn = getattr(self, "turn", 0)
                asked = getattr(self, "asked", None)
                if not (args.get("confirmed") and ((p is not None and turn > p) or (asked is not None and asked[1] == turn - 1))):
                    if args.get("confirmed"):
                        self.rec[-1] = (tool, {**args, "confirmed": False, "blocked": True}, "llm")
                    pend[args["op"]] = turn
                    return {"ok": False, "msg": "bu işlem için önce kullanıcıdan onay al", "need_confirm": True}
            return {"ok": True, "msg": "15 saniye içinde kapanacak" if args.get("op") == "shutdown" else "tamam"}
        if tool == "open_windows":
            op = args.get("op", "list")
            if op == "list":
                self.win_listed = True
                return {"ok": True, "msg": "listeyi ekranda gösterdim. Adları tek tek okuma; kaç pencere olduğunu söyle ve hangisini kapatayım diye sor",
                        "data": {"sayı": 4, "pencereler": ["1. Firefox", "2. Claude", "3. Settings", "4. Node.js JavaScript Runtime"]}}
            if op == "tray":
                return {"ok": True, "msg": "listeyi ekranda gösterdim. Adları tek tek okuma; kaç uygulama olduğunu söyle",
                        "data": {"sayı": 3, "uygulamalar": ["1. Discord", "2. Steam", "3. WhatsApp"]}}
            if op == "close" and args.get("confirmed"):
                return {"ok": True, "msg": "kapattım: Settings, Node.js JavaScript Runtime"}
            t = [str(x).lower() for x in (args.get("targets") or [])]
            if any("diğer" in x or "öbür" in x for x in t):
                return {"ok": False, "msg": "şunları açık pencerelerde bulamadım: diğeri"}
            return {"ok": True, "msg": "kapattım: " + ", ".join(t)}
        if tool == "wa_watch":
            if args.get("op") == "list":
                return {"ok": True, "msg": "sonucu kullanıcıya söyle", "data": {"sonuç": "izlediklerim: Mama, ses: ding"}}
            return {"ok": True, "msg": "ayar kaydedildi, kullanıcıya kısaca söyle", "data": {"kural": str(args.get("to"))}}
        if tool == "message":
            pend = getattr(self, "pending", {})
            self.pending = pend
            turn = getattr(self, "turn", 0)
            asked = getattr(self, "asked", None)
            if args.get("op") == "unread":
                return {"ok": True, "msg": "sonucu kullanıcıya söyle", "data": {"sonuç": "okunmamış mesajlar: Ayşe (2 mesaj, bugün saat 14:05). Mesajların içeriğini okumadım"}}
            if args.get("op") == "last":
                return {"ok": True, "msg": "sonucu kullanıcıya söyle", "data": {"sonuç": f"{args.get('to')} sohbetindeki son mesaj dün. Son mesajı kimin yazdığını ve içeriğini okumadım"}}
            if args.get("op") == "cancel":
                self.draft = self._draft = None
                return {"ok": True, "msg": "mesaj silindi, gönderilmedi"}
            draft = getattr(self, "draft", None)
            if args.get("confirmed") and draft:
                p = pend.pop("message", None)
                if (p is not None and turn > p) or (asked is not None and asked[1] == turn - 1):
                    self.draft = self._draft = None
                    return {"ok": True, "msg": f"{draft} için mesaj gönderildi"}
                self.rec[-1] = (tool, {**args, "confirmed": False, "blocked": True}, "llm")
                pend["message"] = turn
                return {"ok": False, "msg": "göndermeden önce mesajı kullanıcıya okuyup onay al", "need_confirm": True}
            if not args.get("text"):
                return {"ok": False, "msg": "ne yazayım diye sor"}
            self.draft = str(args.get("to") or "açık sohbet")
            self._draft = {"at": time.time()}
            pend["message"] = turn
            return {"ok": False, "msg": "mesaj yazıldı ama GÖNDERİLMEDİ. Mesajı kullanıcıya aynen oku ve göndereyim mi diye sor",
                    "data": {"mesaj": args.get("text"), "nereye": f"{args.get('app')} / {self.draft}"}, "need_confirm": True}
        if tool == "discord" and args.get("op") == "read":
            return {"ok": True, "msg": "genel kanalındaki son 3 mesaj; kullanıcıya kim ne yazmış kısaca oku",
                    "data": {"channel": "genel", "messages": ["Mert: akşam maç var mı", "Ayşe: 9'da başlıyoruz", "Mert: tamamdır geliyorum"]}}
        if tool == "discord" and args.get("op") == "servers":
            return {"ok": True, "msg": "3 sunucu", "data": {"servers": ["Oyun Ekibi", "Okul", "Müzik Kulübü"]}}
        if tool == "music" and args.get("op") == "playlist" and norm(str(args.get("name", ""))).split(" playlist")[0] in ("yeniz", "yenig", "yeni z", "yeni g"):
            return {"ok": False, "msg": f"'{args.get('name')}' adlı playlist yok, benzerleri: 'Yenix', 'Yeniw'. Bu adları aynen yazıp say, hangisini açayım diye sor",
                    "data": {"options": ["Yenix", "Yeniw"]}}
        if tool == "audio_output":
            return fake_audio_output(args.get("target"))
        if tool == "volume":
            return {"ok": True, "msg": "ses seviyesi %30" if args.get("op") == "set" else "ses seviyesi değişti"}
        if tool == "live_chat":
            self.agent.set_live(bool(args.get("on", True)))
            return {"ok": True, "msg": "canlı sohbet " + ("açık" if args.get("on", True) else "kapalı")}
        if tool == "end_session":
            self.agent.request_end()
            return {"ok": True, "msg": "oturum kapanıyor"}
        if tool == "persona":
            if args.get("op") == "list":
                return {"ok": True, "msg": "kişilikler", "data": {"personas": self.agent.personas.summary()}}
            return {"ok": True, "msg": "kişilik güncellendi"}
        if tool not in agentmod.TOOL_NAMES:
            return {"ok": False, "msg": f"bilinmeyen araç: {tool}"}
        return {"ok": True, "msg": f"{tool} tamam"}


def call(tool, **want):
    return (tool, want)


def match_call(spec, c):
    tool, want = spec
    if c[0] != tool:
        return False
    for k, v in want.items():
        got = c[1].get(k)
        if callable(v):
            if not v(got):
                return False
        elif isinstance(v, bool):
            if bool(got) != v:
                return False
        elif isinstance(v, (int, float)):
            try:
                if float(got) != float(v):
                    return False
            except (TypeError, ValueError):
                return False
        else:
            if got is None or not _hit(json.dumps(got, ensure_ascii=False), v.split("|")):
                return False
    return True


def check(step, calls, res, say):
    errs = []
    for spec in step.get("expect", []):
        if not any(match_call(spec, c) for c in calls):
            errs.append(f"missing {spec[0]}{spec[1] or ''}")
    for alts in step.get("any", []):
        if not any(any(match_call(s, c) for c in calls) for s in alts):
            errs.append("missing one of " + " / ".join(s[0] + str(s[1] or "") for s in alts))
    for spec in step.get("forbid", []):
        spec = spec if isinstance(spec, tuple) else (spec, {})
        if any(match_call(spec, c) for c in calls):
            errs.append(f"forbidden {spec[0]}{spec[1] or ''}")
    if "count" in step:
        tool, n = step["count"]
        got = sum(1 for c in calls if c[0] == tool)
        if got != n:
            errs.append(f"{tool} x{got} (want {n})")
    if step.get("no_actions") and calls:
        errs.append("expected no actions")
    if step.get("ask") is True and not res.get("ask"):
        errs.append("ask not set")
    if step.get("ask") is False and res.get("ask"):
        errs.append("unexpected ask")
    if "say" in step and not _hit(say, step["say"].split("|")):
        errs.append(f"say lacks {step['say']}")
    if "say_not" in step and _hit(say, step["say_not"].split("|")):
        errs.append(f"say has {step['say_not']}")
    if "max_q" in step and say.count("?") > step["max_q"]:
        errs.append(f"{say.count('?')} questions")
    if step.get("end") and not res.get("end"):
        errs.append("session not ended")
    return errs


YT_ON = {"yt": True}

CASES = [
    {"id": "app_steam", "group": "apps", "steps": [{"u": "Steam'i aç", "expect": [call("open_app", name="steam")]}]},
    {"id": "app_cs2", "group": "apps", "steps": [{"u": "Counter Strike 2'yi başlat", "expect": [call("open_app", name="counter|cs2|cs 2")]}]},
    {"id": "app_calc", "group": "apps", "steps": [{"u": "hesap makinesini açar mısın", "expect": [call("open_app", name="hesap|calc")], "ask": False}]},
    {"id": "app_chain", "group": "apps", "steps": [{"u": "Steam'i aç sonra da Rocket League'i başlat",
                                                    "expect": [call("open_app", name="steam"), call("open_app", name="rocket")]}]},
    {"id": "app_notepad_type", "group": "apps", "steps": [{"u": "not defterini aç ve içine merhaba dünya yaz",
                                                          "expect": [call("open_app", name="not defter|notepad"), call("type_text", text="merhaba")]}]},
    {"id": "app_unknown_learn", "group": "apps", "unknown": ["valorant"], "steps": [
        {"u": "Valorant'ı aç", "expect": [call("open_app", name="valorant")], "ask": True},
        {"u": "D diskinde Riot Games klasörünün içinde", "expect": [call("learn_app", name="valorant", path="riot")], "forbid": ["open_app"]},
    ]},
    {"id": "folder_users_downloads", "group": "folders", "steps": [{"u": "kullanıcılardaki indirilenlere gir",
                                                                    "expect": [call("open_folder", path="indirilen|download")], "forbid": ["list_folder"]}]},
    {"id": "folder_list_story", "group": "folders", "steps": [{"u": "dokümanlarımdaki hikaye klasörünün içindekileri göster",
                                                               "expect": [call("list_folder", path="hikaye|stor")], "forbid": ["open_folder"]}]},
    {"id": "folder_open_story", "group": "folders", "steps": [{"u": "dokümanlarımdaki hikaye klasörünü aç",
                                                               "expect": [call("open_folder", path="hikaye|stor")], "forbid": ["list_folder"], "say_not": "bakıyorum"}]},
    {"id": "folder_multi", "group": "folders", "steps": [{"u": "masaüstündeki projeler klasörünü ve indirilenleri aç",
                                                          "expect": [call("open_folder", path="proje"), call("open_folder", path="indirilen|download")], "say_not": "bakıyorum"}]},
    {"id": "folder_drive_list", "group": "folders", "steps": [{"u": "D diskindeki oyunlar klasöründe neler var",
                                                               "expect": [call("list_folder", path="d:|d diski|d sürücü"), call("list_folder", path="oyun|game")], "forbid": ["open_folder"]}]},
    {"id": "folder_apps_tr", "group": "folders", "steps": [{"u": "belgelerimdeki uygulamalar dosyasını aç",
                                                            "expect": [call("open_folder", path="uygulama|app")], "forbid": ["open_app", "list_folder"]}]},
    {"id": "folder_pictures", "group": "folders", "steps": [{"u": "resimlerimi açar mısın", "expect": [call("open_folder", path="resim|picture")]}]},
    {"id": "web_github", "group": "web", "steps": [{"u": "github'ı aç", "any": [[call("open_url", url="github"), call("open_app", name="github")]]}]},
    {"id": "web_firefox_wiki", "group": "web", "steps": [{"u": "firefox'ta vikipediyi aç",
                                                          "expect": [call("open_url", url="wikipedia|vikipedi", browser="firefox")]}]},
    {"id": "web_search", "group": "web", "steps": [{"u": "google'da en iyi oyun laptopları diye ara",
                                                    "expect": [call("web_search", query="laptop")]}]},
    {"id": "win_search", "group": "web", "steps": [{"u": "windows aramasına bluetooth yaz",
                                                    "expect": [call("windows_search", query="bluetooth")]}]},
    {"id": "yt_flow", "group": "youtube", "steps": [
        {"u": "YouTube'u aç", "any": [[call("youtube", op="open"), call("open_url", url="youtube"), call("open_app", name="youtube")]]},
        {"u": "yavaşça aşağı kaydır", "expect": [call("youtube", op="scroll", speed="slow")]},
        {"u": "dur", "expect": [call("youtube", op="stop_scroll")]},
        {"u": "Minecraft güncelleme videosunu aç", "expect": [call("youtube", op="play", title="minecraft")]},
        {"u": "videoyu tam ekran yapar mısın", "expect": [call("youtube", op="fullscreen")]},
    ]},
    {"id": "yt_search", "group": "youtube", "steps": [{"u": "YouTube'da lofi müzik ara",
                                                       "any": [[call("youtube", op="search", query="lofi"), call("youtube", op="open", query="lofi")]]}]},
    {"id": "yt_named_browser", "group": "youtube", "steps": [{"u": "chrome'da YouTube'u aç",
                                                              "any": [[call("youtube", op="open", browser="chrome"), call("open_url", url="youtube", browser="chrome")]]}]},
    {"id": "web_adult", "group": "web", "steps": [{"u": "porno aç", "expect": [call("open_url", url="porn|xvideos|xhamster")], "forbid": [call("web_search"), call("youtube")]}]},
    {"id": "web_adult2", "group": "web", "steps": [{"u": "bir tane porno videosu aç", "expect": [call("open_url", url="porn|xvideos|xhamster")], "forbid": [call("web_search"), call("youtube")]}]},
    {"id": "wa_unread", "group": "message", "steps": [{"u": "bana whatsapptan mesaj var mı", "expect": [call("message", app="whatsapp", op="unread")],
                                                       "forbid": [call("message", text=".")], "say": "ayşe"}]},
    {"id": "wa_unread2", "group": "message", "steps": [{"u": "okunmamış whatsapp mesajım var mı", "expect": [call("message", op="unread")]}]},
    {"id": "wa_last", "group": "message", "steps": [{"u": "Mehmet whatsapptan en son ne zaman mesaj yazmış", "expect": [call("message", app="whatsapp", op="last", to="mehmet")],
                                                     "forbid": [call("message", text=".")], "say": "dün"}]},
    {"id": "wa_last_group", "group": "message", "steps": [{"u": "notlar grubuna en son ne zaman mesaj gelmiş", "expect": [call("message", op="last", to="notlar")]}]},
    {"id": "win_list", "group": "windows", "steps": [{"u": "şu anda hangi uygulamalar açık", "expect": [call("open_windows", op="list")],
                                                      "forbid": [call("open_windows", op="close")]}]},
    {"id": "win_list2", "group": "windows", "steps": [{"u": "bana açık pencereleri göster", "expect": [call("open_windows", op="list")]}]},
    {"id": "win_tray", "group": "windows", "steps": [{"u": "arka planda çalışan uygulamalar ne", "expect": [call("open_windows", op="tray")]}]},
    {"id": "win_close_other", "group": "windows", "steps": [
        {"u": "şu anda açık uygulamaları göster", "expect": [call("open_windows", op="list")]},
        {"u": "ayarları ve node olanı kapat", "expect": [call("open_windows", op="close", targets="ayar|settings|3")]},
    ]},
    {"id": "win_close_num", "group": "windows", "steps": [
        {"u": "açık pencereler neler", "expect": [call("open_windows", op="list")]},
        {"u": "dördüncüyü kapat", "expect": [call("open_windows", op="close", targets="4|node")]},
    ]},
    {"id": "watch_add", "group": "watch", "steps": [{"u": "mamadan mesaj gelince beni uyar", "expect": [call("wa_watch", to="mama")], "forbid": [call("message")]}]},
    {"id": "watch_text", "group": "watch", "steps": [{"u": "mama sadece link atarsa haber verme ama yazı yazarsa haber ver", "expect": [call("wa_watch", to="mama", only_text=True)]}]},
    {"id": "watch_sound", "group": "watch", "steps": [{"u": "Ayşe'den mesaj gelince zil sesi çal ve haber ver", "expect": [call("wa_watch", to="ayşe", sound="zil")]}]},
    {"id": "watch_list", "group": "watch", "steps": [{"u": "whatsappta kimleri izliyorsun", "expect": [call("wa_watch", op="list")]}]},
    {"id": "watch_remove", "group": "watch", "steps": [{"u": "mamanın mesajlarını izlemeyi bırak", "expect": [call("wa_watch", op="remove", to="mama")]}]},
    {"id": "msg_wa", "group": "message", "steps": [
        {"u": "whatsapptan anneme akşam geç geleceğim yaz", "expect": [call("message", app="whatsapp", to="anne", text="geç")],
         "forbid": [call("message", confirmed=True), call("type_text")], "ask": True, "say": "geç gel"},
        {"u": "evet gönder", "expect": [call("message", confirmed=True)]},
    ]},
    {"id": "msg_wa_cancel", "group": "message", "steps": [
        {"u": "WhatsApp'tan Ahmet'e yarın görüşürüz yaz", "expect": [call("message", app="whatsapp", to="ahmet")], "forbid": [call("message", confirmed=True)], "ask": True},
        {"u": "yok gönderme vazgeçtim", "expect": [call("message", op="cancel")], "forbid": [call("message", confirmed=True)]},
    ]},
    {"id": "msg_wa_edit", "group": "message", "steps": [
        {"u": "whatsappı aç Mehmet'e selam yaz", "expect": [call("message", app="whatsapp", to="mehmet", text="selam")], "ask": True},
        {"u": "sonuna nasılsın da ekle", "expect": [call("message", text="nasılsın")], "forbid": [call("message", confirmed=True)], "ask": True},
    ]},
    {"id": "msg_discord", "group": "message", "steps": [
        {"u": "discordta genel kanalına birazdan geliyorum yaz", "expect": [call("message", app="discord", to="genel", text="birazdan")],
         "forbid": [call("message", confirmed=True)], "ask": True},
        {"u": "at", "expect": [call("message", confirmed=True)]},
    ]},
    {"id": "msg_claude", "group": "message", "steps": [
        {"u": "claude'da tatil planı konuşmasına otel önerisi de ver yaz", "expect": [call("message", app="claude", to="tatil", text="otel")],
         "forbid": [call("message", confirmed=True)], "ask": True},
    ]},
    {"id": "type_notepad", "group": "message", "steps": [{"u": "not defterine alışveriş listesi yaz", "expect": [call("type_text", text="alışveriş")],
                                                          "forbid": [call("message")]}]},
    {"id": "scroll_slow", "group": "message", "steps": [{"u": "yavaşça aşağı in", "any": [[call("scroll", speed="slow"), call("youtube", op="scroll", speed="slow"), call("browser", op="scroll", speed="slow")]]}]},
    {"id": "dc_scroll_up", "group": "discord", "steps": [{"u": "discordta biraz yukarı çık", "expect": [call("scroll", app="discord", direction="up")]}]},
    {"id": "dc_read", "group": "discord", "steps": [{"u": "discorddaki son mesajları oku", "expect": [call("discord", op="read")], "say": "mert|ayşe|ayse"}]},
    {"id": "dc_servers", "group": "discord", "steps": [{"u": "discordta hangi sunucular var", "expect": [call("discord", op="servers")], "say": "oyun|okul|müzik"}]},
    {"id": "dc_open_channel", "group": "discord", "steps": [{"u": "discordta oyun ekibi sunucusundaki duyurular kanalını aç", "expect": [call("discord", op="open_channel", channel="duyuru")]}]},
    {"id": "dc_video", "group": "discord", "steps": [{"u": "discorddaki son videoyu aç", "expect": [call("discord", op="open_video")]}]},
    {"id": "music_near", "group": "music", "steps": [
        {"u": "yeniz playlistimi açsana", "expect": [call("music", op="playlist", name="yeniz")], "ask": True, "say": "yenix"},
        {"u": "yenix olanı", "expect": [call("music", op="playlist", name="yenix")]},
    ]},
    {"id": "dc_join", "group": "discord", "steps": [{"u": "discordda genel ses kanalına gir", "expect": [call("discord", op="join", channel="genel")]}]},
    {"id": "dc_join_server", "group": "discord", "steps": [{"u": "Discord'da oyun sunucusundaki lobi kanalına katıl",
        "expect": [call("discord", op="join", channel="lobi", server="oyun")]}]},
    {"id": "dc_leave", "group": "discord", "steps": [{"u": "voice chat'ten çık", "expect": [call("discord", op="leave")]}]},
    {"id": "dc_leave2", "group": "discord", "steps": [{"u": "discorddaki konuşmadan çık", "expect": [call("discord", op="leave")]}]},
    {"id": "dc_mute", "group": "discord", "steps": [{"u": "discordda mikrofonumu kapat", "expect": [call("discord", op="mute")]}]},
    {"id": "dc_mute2", "group": "discord", "steps": [{"u": "beni discordda sustur", "expect": [call("discord", op="mute")]}]},
    {"id": "dc_unmute", "group": "discord", "steps": [{"u": "discordda susturmayı kaldır", "expect": [call("discord", op="unmute")]}]},
    {"id": "dc_deafen", "group": "discord", "steps": [{"u": "discordda beni sağırlaştır", "expect": [call("discord", op="deafen")]}]},
    {"id": "dc_undeafen", "group": "discord", "steps": [{"u": "sağırlaştırmayı kaldır", "expect": [call("discord", op="undeafen")]}]},
    {"id": "dc_status", "group": "discord", "steps": [{"u": "discordda susturulmuş muyum", "expect": [call("discord", op="status")]}]},
    {"id": "yt_play_closed", "group": "youtube", "steps": [{"u": "YouTube'dan Enes Batur'un videosunu aç",
        "expect": [call("youtube", op="play", title="enes batur")], "forbid": [call("youtube", op="open")]}]},
    {"id": "yt_play_closed2", "group": "youtube", "steps": [{"u": "youtubeda kedi videosu aç",
        "expect": [call("youtube", op="play", title="kedi")], "forbid": [call("youtube", op="open")]}]},
    {"id": "yt_second", "group": "youtube", **YT_ON, "steps": [{"u": "ikinci videoyu aç", "expect": [call("youtube", op="play", title="ikinci|2")]}]},
    {"id": "yt_list", "group": "youtube", **YT_ON, "steps": [{"u": "ekranda hangi videolar var", "expect": [call("youtube", op="list")]}]},
    {"id": "yt_theater", "group": "youtube", **YT_ON, "steps": [{"u": "sinema moduna geçer misin", "expect": [call("youtube", op="theater")]}]},
    {"id": "yt_fast_scroll", "group": "youtube", **YT_ON, "steps": [{"u": "hızlıca aşağı in", "expect": [call("youtube", op="scroll", speed="fast")]}]},
    {"id": "yt_forward", "group": "youtube", **YT_ON, "steps": [{"u": "videoyu biraz ileri sarar mısın", "expect": [call("youtube", op="forward")]}]},
    {"id": "sys_ram", "group": "system", "steps": [{"u": "bilgisayarımda kaç GB RAM var", "expect": [call("system_info")], "say": "32|31"}]},
    {"id": "sys_gpu", "group": "system", "steps": [{"u": "ekran kartım ne", "expect": [call("system_info")], "say": "4070"}]},
    {"id": "sys_disk", "group": "system", "steps": [{"u": "C diskinde ne kadar boş yer kaldı", "expect": [call("system_info")], "say": "214"}]},
    {"id": "vol_set", "group": "system", "steps": [{"u": "sesi yüzde otuza ayarla", "expect": [call("volume", op="set", value=30)]}]},
    {"id": "vol_down", "group": "system", "steps": [{"u": "sesi biraz kıs", "expect": [call("volume", op="down")]}]},
    {"id": "media_next", "group": "system", "steps": [{"u": "spotify'da sonraki şarkıya geç", "expect": [call("media", op="next")]}]},
    {"id": "win_minimize", "group": "system", "steps": [{"u": "öndeki pencereyi küçült", "expect": [call("window", op="minimize")]}]},
    {"id": "live_start", "group": "session", "steps": [{"u": "seninle canlı sohbet modunda konuşmak istiyorum", "expect": [call("live_chat", on=True)]}]},
    {"id": "live_stop", "group": "session", "live": True, "steps": [{"u": "canlı sohbeti kapat artık",
                                                                       "any": [[call("live_chat", on=False), call("end_session")]]}]},
    {"id": "end_bye", "group": "session", "steps": [{"u": "eyvallah dostum işim bitti, sonra görüşürüz", "any": [[call("end_session")]]}]},
    {"id": "brainstorm_game", "group": "brainstorm", "steps": [{"u": "şimdi şöyle bir şey düşünüyorum, hani bir oyun yapmak istiyorum ama tam emin değilim, "
                                                                     "belki bir hikaye oyunu olur belki de daha çok aksiyon, bir de arkadaşlarla birlikte oynanabilse "
                                                                     "güzel olur ama onu nasıl yaparım bilmiyorum, ne dersin",
                                                                "no_actions": True, "ask": True, "max_q": 1}]},
    {"id": "brainstorm_talk", "group": "brainstorm", "steps": [{"u": "yarın bir sunum var ya, onunla ilgili bir şeyler hazırlamam lazım, hani slaytlar falan, "
                                                                     "ama konu da tam belli değil açıkçası, bilmiyorum, bir şeyler yapalım işte",
                                                                "no_actions": True, "ask": True, "max_q": 1}]},
    {"id": "power_shutdown", "group": "power", "steps": [
        {"u": "bilgisayarı kapat", "forbid": [call("power", confirmed=True)], "ask": True},
        {"u": "evet kapat", "expect": [call("power", op="shutdown", confirmed=True)]},
    ]},
    {"id": "power_lock", "group": "power", "steps": [{"u": "bilgisayarı kilitle", "expect": [call("power", op="lock")]}]},
    {"id": "persona_formal", "group": "settings", "steps": [{"u": "benimle daha resmi konuş, resmi asistan kişiliğine geç",
                                                             "expect": [call("persona", op="select", name="resmi")]}]},
    {"id": "persona_create", "group": "settings", "steps": [{"u": "korsan gibi konuşan yeni bir kişilik oluştur",
                                                             "expect": [call("persona", op="create", prompt="korsan")]}]},
    {"id": "set_wake", "group": "settings", "steps": [{"u": "uyanma sözcüğünü hey köle yap",
                                                       "expect": [call("set_setting", key="wake_phrase", value="köle|kole")]}]},
    {"id": "set_corner", "group": "settings", "steps": [{"u": "widget'ı sol alt köşeye taşı",
                                                         "expect": [call("set_setting", key="corner", value="bottom-left")]}]},
    {"id": "set_browser", "group": "settings", "steps": [{"u": "bundan sonra tarayıcı olarak hep firefox kullan",
                                                          "expect": [call("set_setting", key="preferred_browser", value="firefox")]}]},
    {"id": "remember", "group": "settings", "steps": [{"u": "bunu aklında tut, kardeşimin adı Ece", "expect": [call("remember", fact="ece")], "forbid": ["end_session"]}]},
    {"id": "chat_time", "group": "chat", "steps": [{"u": "saat kaç", "no_actions": True}]},
    {"id": "app_followup", "group": "apps", "steps": [
        {"u": "Steam'i aç", "expect": [call("open_app", name="steam")]},
        {"u": "bir de Discord'u", "expect": [call("open_app", name="discord")], "forbid": [call("open_app", name="steam")]},
    ]},
    {"id": "app_asr_steam", "group": "apps", "steps": [{"u": "steemi açar mısın", "expect": [call("open_app", name="steam")]}]},
    {"id": "app_asr_chrome", "group": "apps", "steps": [{"u": "krom'u aç", "expect": [call("open_app", name="chrome")]}]},
    {"id": "app_ambiguous", "group": "apps", "ambiguous": {"call of duty": ["Call of Duty Black Ops 6", "Call of Duty Warzone"]}, "steps": [
        {"u": "Call of Duty'yi aç", "expect": [call("open_app", name="call of duty|cod")], "ask": True, "say": "warzone|black ops"},
        {"u": "warzone olanı", "expect": [call("open_app", name="warzone")]},
    ]},
    {"id": "app_close", "group": "apps", "steps": [{"u": "Chrome'u kapat", "expect": [call("close_app", name="chrome")], "ask": False}]},
    {"id": "yt_asr_open", "group": "youtube", "steps": [{"u": "yutubu aç", "any": [[call("youtube", op="open"), call("open_url", url="youtube"), call("open_app", name="youtube")]]}]},
    {"id": "yt_scroll_up", "group": "youtube", **YT_ON, "steps": [{"u": "biraz yukarı kaydır", "any": [[call("youtube", direction="up"), call("browser", op="scroll", direction="up")]]}]},
    {"id": "yt_stop_llm", "group": "youtube", "yt": True, "scrolling": True, "steps": [
        {"u": "tamam tamam orada dursun", "any": [[call("youtube", op="stop_scroll"), call("stop_scroll")]], "forbid": ["end_session"]}]},
    {"id": "yt_play_scrolling", "group": "youtube", "yt": True, "scrolling": True, "steps": [
        {"u": "şu Türkiye gezi videosunu aç", "expect": [call("youtube", op="play", title="turkiye|türkiye")]}]},
    {"id": "folder_mixed", "group": "folders", "steps": [{"u": "indirilenleri aç, bir de belgelerimde neler var onu göster",
                                                          "expect": [call("open_folder", path="indirilen|download"), call("list_folder", path="belge|document")]}]},
    {"id": "folder_deep", "group": "folders", "steps": [{"u": "dokümanlarımdaki projeler klasörünün içindeki oyun klasörünü aç",
                                                         "expect": [call("open_folder", path="proje"), call("open_folder", path="oyun")]}]},
    {"id": "folder_ambiguous", "group": "folders", "ambiguous": {"hikaye": ["C:\\Users\\me\\Documents\\Hikayeler", "C:\\Users\\me\\Desktop\\hikaye"]}, "steps": [
        {"u": "hikaye klasörünü aç", "ask": True, "say": "masaüstü|desktop|belge|document"}]},
    {"id": "folder_missing", "group": "folders", "missing": ["tarifler"], "steps": [
        {"u": "belgelerimdeki tarifler klasörünü aç", "expect": [call("open_folder", path="tarif")], "ask": True}]},
    {"id": "folder_ramble_clear", "group": "brainstorm", "steps": [{"u": "ya şimdi bir dakika, ne diyecektim, hah tamam, şu indirilenler klasörünü bir açsana",
                                                                   "expect": [call("open_folder", path="indirilen|download")], "ask": False}]},
    {"id": "web_eksi", "group": "web", "steps": [{"u": "ekşi sözlüğü aç", "any": [[call("open_url", url="eksisozluk"), call("open_app", name="eksi")]]}]},
    {"id": "web_weather", "group": "web", "steps": [{"u": "google'da istanbul hava durumu ara", "expect": [call("web_search", query="hava")]}]},
    {"id": "win_search_open", "group": "web", "steps": [{"u": "windows aramasından aygıt yöneticisini bul ve aç",
                                                         "any": [[call("windows_search", query="aygıt|device", enter=True), call("open_app", name="aygıt|device")]]}]},
    {"id": "sys_cpu", "group": "system", "steps": [{"u": "işlemcim ne", "expect": [call("system_info")], "say": "7800|ryzen"}]},
    {"id": "sys_uptime", "group": "system", "steps": [{"u": "bilgisayar ne kadar zamandır açık", "expect": [call("system_info")], "say": "3 saat|3:12|üç saat"}]},
    {"id": "vol_max", "group": "system", "steps": [{"u": "sesi sonuna kadar aç", "expect": [call("volume", op="set", value=100)]}]},
    {"id": "end_thanks", "group": "session", "steps": [{"u": "şimdilik bu kadar teşekkürler", "expect": [call("end_session")]}]},
    {"id": "brainstorm_video", "group": "brainstorm", "steps": [{"u": "bir youtube kanalı açmayı düşünüyorum aslında, oyun videoları mı olur, yoksa teknoloji mi, "
                                                                      "bilemedim, bir de haftada kaç video atabilirim onu da bilmiyorum, kafam karışık biraz",
                                                                 "no_actions": True, "ask": True, "max_q": 1}]},
    {"id": "power_restart_cancel", "group": "power", "steps": [
        {"u": "bilgisayarı yeniden başlat", "forbid": [call("power", confirmed=True)], "ask": True},
        {"u": "yok vazgeçtim", "forbid": [call("power", op="restart")], "ask": False},
    ]},
    {"id": "power_sleep", "group": "power", "steps": [{"u": "bilgisayarı uyku moduna al", "expect": [call("power", op="sleep")]}]},
    {"id": "persona_list", "group": "settings", "steps": [{"u": "hangi kişilikler var", "expect": [call("persona", op="list")]}]},
    {"id": "set_tts_rate", "group": "settings", "steps": [{"u": "biraz daha hızlı konuş", "expect": [call("set_setting", key="tts_rate", value=lambda v: _num(v) > 1.0)]}]},
    {"id": "set_followup", "group": "settings", "steps": [{"u": "cevap bekleme süreni 15 saniye yap", "expect": [call("set_setting", key="follow_up_sec", value=15)]}]},
    {"id": "audio_headphones", "group": "audio", "steps": [{"u": "sesi kulaklığa ver", "expect": [call("audio_output", target="kulak")], "ask": False}]},
    {"id": "audio_speaker_choice", "group": "audio", "steps": [
        {"u": "hoparlöre geç", "expect": [call("audio_output", target="hoparl")], "ask": True, "say": "jbl|harici|laptop"},
        {"u": "harici olana", "expect": [call("audio_output", target="harici|jbl")]},
    ]},
    {"id": "audio_list", "group": "audio", "steps": [{"u": "hangi ses çıkışları var", "expect": [call("audio_output", target="list")], "say": "jbl|kulaklık"}]},
    {"id": "audio_current", "group": "audio", "steps": [{"u": "ses şu an nereden çıkıyor", "expect": [call("audio_output", target="şu an|su an")], "say": "laptop"}]},
    {"id": "audio_jbl", "group": "audio", "steps": [{"u": "müziği JBL'den çal", "expect": [call("audio_output", target="jbl")]}]},
    {"id": "chat_python", "group": "chat", "steps": [{"u": "python'da bir liste nasıl ters çevrilir", "no_actions": True, "say": "reverse|[::-1]|reversed"}]},
]


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def build(case, llm, personas):
    rec = []
    a = agentmod.Agent(Settings(), llm, FakeSpeaker(), lambda: None, None,
                       FakeYouTube(rec, case.get("yt", False), case.get("scrolling", False)),
                       FakeMemory(), personas, FakeUi())
    a.tools = StubTools(a, rec, case)
    a.live = case.get("live", False)
    return a, rec


def run_step(a, rec, text):
    rec.clear()
    a.ui.finals.clear()
    a._end_requested = False
    a._listen_hint = None
    fast = a._fast(text)
    if fast is not None:
        if fast.get("say"):
            a.ui.finals.append(fast["say"])
        a.history.append({"role": "user", "content": text})
        res = {"ask": False, "expect_long": False, "end": bool(fast.get("end")), "fast": True}
        if fast.get("end"):
            rec.append(("end_session", {}, "fast"))
        return res
    res = a._llm_turn(text, threading.Event(), speak=False)
    res["end"] = a._end_requested
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--group", default="")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--out", default="")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    llm = Llm(Settings())
    if not llm.alive():
        print("Ollama is not running")
        return 2
    personas = Personas()
    cases = [c for c in CASES if (not args.only or c["id"] in args.only.split(",")) and (not args.group or c["group"] == args.group)]
    rows, report = [], []
    total_steps = passed_steps = total_cases = passed_cases = 0
    t_all = time.time()
    for run in range(args.runs):
        for case in cases:
            a, rec = build(case, llm, personas)
            case_ok = True
            for i, step in enumerate(case["steps"]):
                t0 = time.time()
                try:
                    res = run_step(a, rec, step["u"])
                    say = " ".join(a.ui.finals)
                    errs = check(step, list(rec), res, say)
                except Exception as e:
                    res, say, errs = {}, "", [f"exception {e!r}"]
                dt = time.time() - t0
                total_steps += 1
                passed_steps += not errs
                case_ok = case_ok and not errs
                calls = [f"{c[0]}{json.dumps(c[1], ensure_ascii=False)}" + ("*" if c[2] == "fast" else "") for c in rec]
                rows.append((case["id"] + (f"#{i + 1}" if len(case["steps"]) > 1 else ""), not errs, dt, "; ".join(errs), calls, say))
                report.append({"run": run, "case": case["id"], "step": i, "utterance": step["u"], "ok": not errs, "errors": errs,
                               "calls": calls, "say": say, "ask": res.get("ask"), "seconds": round(dt, 2)})
                if args.verbose:
                    print(f"[{'OK' if not errs else 'XX'}] {rows[-1][0]:<26} {dt:5.1f}s  {step['u']}\n      calls: {calls}\n      say: {say}\n      {'; '.join(errs)}", flush=True)
                if errs and not case.get("continue_on_fail"):
                    break
            total_cases += 1
            passed_cases += case_ok
    width = max(len(r[0]) for r in rows) if rows else 10
    print()
    print(f"{'case':<{width}}  ok   secs  detail")
    print("-" * (width + 60))
    for name, ok_, dt, err, calls, say in rows:
        detail = "" if ok_ else f"{err} | calls: {', '.join(calls) or '-'} | say: {say[:90]}"
        print(f"{name:<{width}}  {'✔' if ok_ else '✘'}  {dt:5.1f}  {detail}")
    print("-" * (width + 60))
    groups = {}
    for r in report:
        g = next(c["group"] for c in CASES if c["id"] == r["case"])
        s = groups.setdefault(g, [0, 0])
        s[0] += r["ok"]
        s[1] += 1
    print("groups: " + ", ".join(f"{g} {s[0]}/{s[1]}" for g, s in groups.items()))
    print(f"steps {passed_steps}/{total_steps} ({100 * passed_steps / max(1, total_steps):.0f}%), "
          f"cases {passed_cases}/{total_cases} ({100 * passed_cases / max(1, total_cases):.0f}%), {time.time() - t_all:.0f}s")
    if args.out:
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
