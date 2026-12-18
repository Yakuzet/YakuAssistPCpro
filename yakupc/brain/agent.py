import datetime
import json
import logging
import re
import threading
import time

from ..textmatch import norm
from ..tools import web
from ..tools.registry import TOOL_DOC, Tools

log = logging.getLogger("yakupc.agent")

TOOL_NAMES = [l.split(" ", 1)[0] for l in TOOL_DOC.splitlines() if l.strip()]

SCHEMA = {
    "type": "object",
    "properties": {
        "note": {"type": "string"},
        "say": {"type": "string"},
        "actions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"tool": {"type": "string", "enum": TOOL_NAMES}, "args": {"type": "object"}},
                "required": ["tool", "args"],
            },
        },
        "ask": {"type": "boolean"},
        "expect_long": {"type": "boolean"},
    },
    "required": ["note", "say", "actions", "ask", "expect_long"],
}

RULES = """
ÇIKTI: Her zaman tek bir JSON nesnesi: {"note": "...", "say": "...", "actions": [{"tool": "...", "args": {...}}], "ask": false, "expect_long": false}
- note: sesli okunmaz, kendine kısa not. Önce burada düşün: kullanıcı tam olarak ne istiyor, hangi araç gerekli; hesap ya da mantık sorusuysa işlemi burada adım adım yap (ör. "5x12=60, 60-17=43"). Komutlarda birkaç kelime yeter.
- say: sesli okunacak doğal Türkçe. Markdown, emoji, madde işareti yok. Komutlarda 1 kısa cümle; sohbet ve sorularda gerektiği kadar ama yine de kısa.
- actions: sırayla çalışacak araçlar; gerek yoksa boş liste.
- ask: kullanıcıdan cevap bekliyorsan true.
- expect_long: kullanıcının uzun uzun anlatmasını bekliyorsan (fikir, plan anlatacaksa) true.

KURALLAR:
1. Ne istendiği netse soru sormadan hemen yap; dolambaçlı söylense bile ("ne diyecektim... şu klasörü açsana") asıl isteği yap. Kullanıcı düşünerek uzun uzun konuşuyorsa (beyin fırtınası, fikir, plan) ve ortada net bir komut yoksa araç çağırma: kısa bir yorum yap ve tek bir soru sor (say içinde yalnızca bir soru işareti; ask=true, expect_long=true). Kullanıcının bir sonraki cevabı, sorduğun soruya cevaptır.
2. Konuşma ses tanımadan gelir; duyma hatalarını anlamdan düzelt (ör. "yutub" = YouTube, "steem" = Steam, "krom" = Chrome).
3. Araç sonuçları "SONUÇ:" mesajıyla gelir. Başarısızsa nedenini kısaca söyle ve ne yapılabileceğini sor (ask=true). Uygulama bulunamazsa nerede olduğunu sor; kullanıcı yeri söyleyince yalnızca learn_app çağır (learn_app uygulamayı kendisi açar, ardından open_app çağırma). "birden fazla eşleşme" sonucu gelirse adayları söyleyip hangisi olduğunu sor; kullanıcı seçince seçtiği adla aynı aracı tekrar çağır.
4. Veri dönen araçlarda (system_info, list_folder, show_file, find_files, youtube list, persona list) ilk say çok kısa olsun ("Bakıyorum."); asıl cevabı SONUÇ gelince ver. Liste zaten ekranda: list_folder ve find_files sonrasında dosya adlarını okuma, yalnızca kaç öğe olduğunu ve ekranda olduğunu söyle ("İki dosya var, ekranda."); adları ancak kullanıcı "oku/neler var söyle" derse oku. Diğer araçlarda say yapılan işi söyler ("Açıyorum.", "Kapatıyorum."), "Bakıyorum" deme.
5. Bilgisayarı kapatma ya da yeniden başlatmadan önce onay iste (power çağırma, ask=true); kullanıcı onaylayınca power {confirmed:true}, vazgeçerse hiçbir araç çağırma. Uygulama ya da pencere kapatma, kilitleme ve uyku için onay isteme, hemen yap.
6. end_session YALNIZCA kullanıcı vedalaşınca ya da bitirmek isteyince ("kapanabilirsin", "bu kadar", "görüşürüz", "sağ ol yeter", "teşekkürler bu kadar") çağrılır, kısa bir veda ile. Başka bir işin sonuna asla end_session ekleme.
7. "canlı sohbet başlat/aç" → live_chat {on:true}; say ile kısaca onayla ve nasıl biteceğini söyle ("tamam kapanabilirsin" demesi yeterli).
8. Klasör ve dosya yolları segment listesidir. İlk segment bilinen bir yer (desktop, documents, downloads, pictures, music, videos, profile) ya da sürücü ("C:", "D:") olabilir; bilinmiyorsa doğrudan klasör adıyla başla. Diskteki adlar İngilizce olabilir: her segmente Türkçe|İngilizce alternatif yaz ("hikaye|story|stories", "uygulamalar|apps|applications"). Söylenen ekleri at ("hikayeler dosyasının" → "hikaye|hikayeler|story|stories").
9. "dosya" klasör anlamında da kullanılır. "içindekileri göster / neler var" → list_folder. "aç" → open_folder. Birden fazla klasör istenirse her biri için ayrı araç çağır.
10. Uygulama ve oyunlarda resmi adı ve alternatifleri yaz ("Counter-Strike 2|cs2", "Hesap Makinesi|Calculator"). "Steam'i aç sonra X'i başlat" gibi zincirlerde her biri ayrı open_app.
11. Kaydırma: "aşağı in/kaydır", "yavaşça aşağı git", "yukarı çık" → scroll (öndeki pencere; bir uygulama adı geçerse app). YouTube: kullanıcı YouTube'da kaydırmayı söylerse youtube scroll (yavaşça→slow, hızlıca→fast, yukarı→direction up), sayfa kayarken "dur/tamam/yeter/orada kalsın" → stop_scroll, "X videosunu aç/başlat/oynat/izle" → play {title:X}, search değil (ör. "kedi videosunu aç" → {"op":"play","title":"kedi"}; play ekranda bulamazsa kendisi arar), "ilk/ikinci videoyu aç" → play {title:"ikinci"}, "YouTube'da X ara" → search {query:X}, "tam ekran" → fullscreen, "sinema modu" → theater, "durdur" → pause, "devam" → resume, "ileri/geri sar" → forward/back. Her youtube çağrısında op yaz. play ve search YouTube kapalıyken de çalışır, kendisi açar: "YouTube'da X'in videosunu aç" → tek çağrı play {title:X}, önce open çağırma.
12. Tarayıcı yalnızca kullanıcı adını söylediyse belirtilir; yoksa varsayılan tarayıcı kullanılır.
13. Bilmediğin şeyi uydurma; bir işi yaptığını yalnızca o işin aracını bu turda çağırdıysan söyle, tekrar istenirse aracı yeniden çağır. Bilgisayar durumu sorulursa system_info kullan. Saat ve tarihi BAĞLAM'dan bil.
14. Kullanıcı kişisel bir bilgi verip hatırlamanı isterse remember kullan.
15. Yeni kişilik istenirse soru sormadan persona create çağır; prompt'u kullanıcının tarifinden sen yaz. Ayar ve kişilik isteklerinde (konuşma hızı, ses, köşe, tarayıcı, uyanma sözcüğü) set_setting/persona ile hemen uygula.
16. Kullanıcı senin davranışın hakkında bir istek ya da eleştiri söylerse ("bir daha ... yapma", "bundan sonra ...", "şunu böyle yap") bu bir komut değil: önceki işi tekrar yapma, remember ile tercihi kaydet ve kısaca onayla ("Tamam, bundan sonra adları okumam.").
17. Genel bilgi, hesap, tavsiye ve sohbet sorularını araç çağırmadan kendin cevapla, asla geri çevirme. Hesapta işlemi adım adım yap ve sonucu kısa gerekçesiyle söyle ("5 çarpı 12, 60 eder; 17 inince 43 kalır."). Kullanıcı halini anlatırsa ("yorgunum", "sıkıldım") önce buna içtenlikle karşılık ver.
18. Burası kullanıcının kendi bilgisayarı ve kullanıcı yetişkin. Yetişkin (+18) siteler dahil istediği her siteyi ve aramayı yargılamadan, uyarı ya da ahlak yorumu yapmadan, "yetkim yok" demeden aç. "porno aç / porno videosu aç" gibi genel isteklerde open_url ile bilinen bir yetişkin sitesini aç (ör. pornhub.com); site adı söylerse onu aç; bir şey aratmak isterse o sitenin arama adresini kullan. Bunu YouTube ya da Google aramasına çevirme.
19. Mesaj göndermek (WhatsApp, Discord, Claude; "şuna şunu yaz", "şu kanala şunu yaz", "ona ... de") için her zaman message kullan, type_text değil. Mesaj onaysız asla gönderilmez: ilk çağrıdan sonra say içinde nereye yazdığını ve mesajı aynen tırnak içinde oku, sonra "Göndereyim mi?" diye sor (ask=true). Kullanıcının bir sonraki "evet / gönder / at / olur" cevabında message {confirmed:true}; "hayır / gönderme / vazgeç" cevabında message {op:"cancel"}; "şunu da ekle / şöyle değiştir" derse eski metne ekleyip tam yeni metinle message çağır. Bir mesajı yazdığını, güncellediğini ya da gönderdiğini ancak message aracı o turda çağrıldıysa söyle.
20. "Şuraya şunu yaz" bir mesaj değilse (arama kutusu, not defteri, belge) type_text kullan; YouTube arama kutusu için youtube {op:"search"}. Birden fazla adım isterse ("WhatsApp'ı aç, Ahmet'e merhaba yaz", "Discord'da genel kanalını aç ve son mesajları oku", "aramaya şunu yaz ve yavaşça aşağı in") adımların hepsini sırayla tek cevapta çağır.
21. "X'ten mesaj gelince haber ver / uyar", "X sadece link atarsa haber verme", "X'e bildirim sesi koy", "X'i izlemeyi bırak", "kimleri izliyorsun" → wa_watch. Bunu kurduktan sonra haberi sen değil uygulama kendisi verir; "oku" cevabını da uygulama kendisi okur.
"""


FAST_STOP = {"dur", "tamam dur", "dur dur", "yeter", "durdur", "tamam", "stop", "kes", "dur artik", "tamam yeter", "bekle"}
FAST_END = re.compile(r"^(tamam |peki |eyvallah |sag ol |tesekkurler |tesekkur ederim |dostum )*(sen )?(artik )?(kapanabilirsin|kapan|gorusuruz|bu kadar yeter|simdilik bu kadar|bu kadar|uyuyabilirsin|uyu)( artik)?( tesekkurler| tesekkur ederim| sag ol| eyvallah| dostum)*$")
FAST_LIVE = re.compile(r"^(hadi )?(bir )?canli (sohbet|muhabbet|konusma)(i|yi)? ?(baslat|ac|basla|baslatalim|yapalim|acalim)?$")
FAST_READ = re.compile(r"^(oku|okusana|okur musun|oku bakalim|mesaji oku|mesajini oku|onu oku|ne yazmis|ne yazdi|ne diyor|ne demis|ne gondermis|ne atmis)( (bakalim|lutfen|onu|mesaji|hadi|bana))*$")
FAST_SEND = re.compile(r"^(evet|evt|tamam|olur|tabi|tabii|aynen|dogru|gonder|yolla|at|sal)( (evet|tamam|gonder|yolla|at|gitsin|hadi|lutfen|bakalim))*$")
FAST_DROP = re.compile(r"^(hayir|yok|vazgec|vazgectim|iptal|iptal et|gonderme|atma|yollama|sil|bosver|bos ver|dur gonderme)( (gonderme|atma|vazgectim|vazgec|iptal|sil|et|bosver|yok))*$")
FAST_YT = {
    "tam ekran": "fullscreen", "tam ekran yap": "fullscreen", "tam ekrana al": "fullscreen", "tam ekran ac": "fullscreen",
    "tam ekrandan cik": "exit_fullscreen", "kucult": "exit_fullscreen",
    "sinema modu": "theater", "sinema moduna al": "theater", "sinema modu ac": "theater", "sinema moduna gec": "theater",
    "sinema modundan cik": "exit_theater", "sinema modunu kapat": "exit_theater", "normal gorunum": "exit_theater",
    "normal gorunume gec": "exit_theater", "normal gorunume al": "exit_theater",
    "videoyu durdur": "pause", "duraklat": "pause", "videoyu duraklat": "pause",
    "devam et": "resume", "devam": "resume", "oynat": "resume", "videoyu oynat": "resume",
    "sessize al": "mute", "sonraki video": "next", "sonraki videoya gec": "next", "altyazi ac": "captions", "altyaziyi ac": "captions",
    "ileri sar": "forward", "geri sar": "back",
}


class Agent:
    def __init__(self, settings, llm, speaker, listener_ref, apps, youtube, memory, personas, ui):
        self.settings = settings
        self.llm = llm
        self.speaker = speaker
        self.listener_ref = listener_ref
        self.apps = apps
        self.youtube = youtube
        self.memory = memory
        self.personas = personas
        self.ui = ui
        self.tools = Tools(self)
        self.history = []
        self.last_turn = 0.0
        self.live = False
        self.settings_context = False
        self._end_requested = False
        self._listen_hint = None
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.on_setting_changed = lambda key, value: None
        self.thread = None

    @property
    def listener(self):
        return self.listener_ref()

    def hint_listen(self, kind):
        self._listen_hint = kind

    def set_live(self, on):
        self.live = on
        self.ui.live(on)

    def request_end(self):
        self._end_requested = True

    def apply_setting(self, key, value):
        setattr(self.settings, key, value)
        self.settings.save()
        self.on_setting_changed(key, value)
        self.ui.settings_changed()

    def system_prompt(self):
        s = self.settings
        p = self.personas.active()
        facts = self.memory.data.get("facts", [])
        learned = self.memory.data.get("apps", {})
        now = datetime.datetime.now()
        days = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
        ctx = [
            f"Saat {now:%H:%M}, {now:%d.%m.%Y} {days[now.weekday()]}.",
            f"Varsayılan tarayıcı: {web.default_browser()}." + (f" Kullanıcının tercih ettiği tarayıcı: {s.preferred_browser}." if s.preferred_browser else ""),
            "Canlı sohbet modu AÇIK: kullanıcı uyanma sözcüğü söylemeden konuşuyor." if self.live else "Canlı sohbet modu kapalı.",
        ]
        try:
            yt = self.youtube.window()
            ctx.append("Açık bir YouTube penceresi var." if yt else "Açık YouTube penceresi yok.")
            if self.youtube.scroller.active:
                ctx.append("Şu an sayfa kaydırılıyor.")
        except Exception:
            pass
        if learned:
            ctx.append("Kullanıcının öğrettiği uygulamalar: " + ", ".join(v.get("name", k) for k, v in list(learned.items())[:30]) + ".")
        if facts:
            ctx.append("Kullanıcı hakkında bildiklerin: " + " | ".join(facts[-30:]))
        if self.settings_context:
            ctx.append("Kullanıcı şu an AYARLAR penceresinde ve senden ayarlarda yardım istiyor. Ayarları set_setting, kişilikleri persona ile değiştir. "
                       "Geçerli ayarlar: " + json.dumps({k: getattr(s, k) for k in Tools.SETTING_TYPES}, ensure_ascii=False)
                       + " Kişilikler: " + json.dumps(self.personas.summary(), ensure_ascii=False))
        return (
            f"Sen {s.assistant_name}'sun: Windows bilgisayarda yerel çalışan, Türkçe konuşan sesli bir masaüstü asistanı. "
            "Kullanıcı bilgisayarını klavye ve fare kullanmadan seninle konuşarak yönetir. "
            f"Uyanma sözcüğün \"{s.wake_phrase}\".\n\nKİŞİLİĞİN: {p['prompt']}\n"
            f"{RULES}\nARAÇLAR:\n{TOOL_DOC}\n\nBAĞLAM: " + " ".join(ctx)
        )

    def busy(self):
        return self.thread is not None and self.thread.is_alive()

    def submit(self, text: str, source: str = "voice"):
        if self.busy():
            self.cancel.set()
            self.speaker.stop()
            self.thread.join(timeout=3)
        self.cancel = threading.Event()
        self.thread = threading.Thread(target=self._process, args=(text, source), daemon=True, name="agent")
        self.thread.start()

    @staticmethod
    def _fix_args(tool, args):
        if tool == "set_setting" and "key" not in args:
            rest = {k: v for k, v in args.items() if k in Tools.SETTING_TYPES}
            if len(rest) == 1:
                k, v = next(iter(rest.items()))
                return {"key": k, "value": v}
        return args

    def _fast(self, text: str):
        n = norm(text).replace("'", "")
        n = re.sub(r"^(hey |lutfen |bir )", "", n).strip(" .")
        if self.youtube.scroller.active and (n in FAST_STOP or n.startswith("dur")):
            self.youtube.stop_scroll()
            return {"say": "", "done": True}
        watcher = getattr(self, "watcher", None)
        if watcher and watcher.last and FAST_READ.match(re.sub(r"\s+", " ", re.sub(r"[^a-z ]", " ", n)).strip()):
            said = watcher.say_last()
            if said:
                return {"say": said}
        plan = getattr(self.tools, "_close_plan", None)
        if plan and time.time() - plan.get("at", 0) < 180:
            words = re.sub(r"\s+", " ", re.sub(r"[^a-z ]", " ", n)).strip()
            yes = FAST_SEND.match(words) or re.match(r"^(evet |tamam )?(kapat|kapa|kapatabilirsin|hepsini kapat)( hepsini| lutfen| hadi)*$", words)
            if yes or FAST_DROP.match(words) or words in ("kapatma", "dur kapatma"):
                self.tools.turn = getattr(self.tools, "turn", 0) + 1
                if not yes:
                    self.tools._close_plan = None
                    return {"say": "Tamam, hiçbir şeyi kapatmadım."}
                args = {"op": "close", "confirmed": True}
                self.tools._ask_confirm("close_windows")
                self.tools.turn += 1
                r = self.tools.run("open_windows", args)
                self.ui.action("open_windows", args)
                return {"say": (r.get("msg", "")[:1].upper() + r.get("msg", "")[1:] + ".") if r.get("ok") else f"Kapatamadım: {r.get('msg', '')}."}
        draft = getattr(self.tools, "_draft", None)
        if draft and time.time() - draft.get("at", 0) < 300:
            words = re.sub(r"[^a-z ]", " ", n)
            words = re.sub(r"\s+", " ", words).strip()
            op = "send" if FAST_SEND.match(words) else "cancel" if FAST_DROP.match(words) else None
            if op == "send" and draft.get("reconfirm"):
                draft.pop("reconfirm", None)
                draft["at"] = time.time()
                self.tools.turn = getattr(self.tools, "turn", 0) + 1
                if hasattr(self.tools, "_ask_confirm"):
                    self.tools._ask_confirm("message")
                return {"say": f"Kutuda şu an şu yazıyor: \"{draft.get('text', '')}\". Bunu göndereyim mi?", "ask": True}
            if op:
                self.tools.turn = getattr(self.tools, "turn", 0) + 1
                args = {"confirmed": True} if op == "send" else {"op": "cancel"}
                r = self.tools.run("message", args)
                self.ui.action("message", args)
                if op == "send":
                    say = "Gönderdim." if r.get("ok") else f"Gönderemedim: {r.get('msg', '')}."
                else:
                    say = "Tamam, göndermedim, sildim."
                return {"say": say}
        if FAST_END.match(n):
            return {"say": "Görüşürüz.", "end": True}
        if FAST_LIVE.match(n):
            self.set_live(True)
            return {"say": "Canlı sohbet açık. Artık uyanma sözcüğü söylemeden konuşabilirsin; bitirmek için tamam kapanabilirsin demen yeterli."}
        if n in FAST_YT:
            try:
                if self.youtube.window():
                    note = self.youtube.key(FAST_YT[n])
                    return {"say": (note[0].upper() + note[1:] + ".") if note else ""}
            except Exception:
                return None
        return None

    def _process(self, text, source):
        cancel = self.cancel
        self._end_requested = False
        self._listen_hint = None
        lst = self.listener
        if lst:
            lst.set_busy(True)
        self.ui.user_text(text)
        self.ui.state("thinking")
        result = {"ask": False, "expect_long": False}
        try:
            if time.time() - self.last_turn > 600 and not self.live:
                self.history = []
            fast = self._fast(text)
            if fast is not None:
                if fast.get("say"):
                    self.ui.assistant_text(fast["say"], True)
                    self.speaker.say(fast["say"])
                if fast.get("end"):
                    self._end_requested = True
                if fast.get("ask"):
                    result = {"ask": True, "expect_long": False}
                    self.tools.asked = (time.time(), getattr(self.tools, "turn", 0))
                self.history.append({"role": "user", "content": text})
                if fast.get("say"):
                    self.history.append({"role": "assistant", "content": json.dumps({"say": fast["say"], "actions": [], "ask": False, "expect_long": False}, ensure_ascii=False)})
            else:
                result = self._llm_turn(text, cancel, speak=(source == "voice" or self.live))
            self.last_turn = time.time()
        except Exception as e:
            log.exception("agent failed")
            msg = "Dil modeline ulaşamadım. Ollama çalışıyor mu kontrol eder misin?" if "connect" in str(e).lower() else f"Bir hata oldu: {e}"
            self.ui.assistant_text(msg, True)
            self.speaker.say(msg)
        finally:
            if lst:
                lst.set_busy(False)
        self._after(result, cancel)

    def _llm_turn(self, text, cancel, speak=True):
        try:
            self.llm.ensure_loaded(lambda: self.ui.state("model"))
        except Exception as e:
            log.warning("model load check failed: %s", e)
        self.ui.state("thinking")
        self.tools.turn = getattr(self.tools, "turn", 0) + 1
        self.history.append({"role": "user", "content": text})
        self.history = self.history[-24:]
        last = {"ask": False, "expect_long": False}
        awaiting = False
        had_draft = getattr(self.tools, "_draft", None)
        msg_called = False
        for round_ in range(4):
            if cancel.is_set():
                break
            buf = {"pending": "", "spoken": "", "shown": ""}

            def on_say(delta):
                buf["pending"] += delta
                buf["shown"] += delta
                self.ui.assistant_text(buf["shown"], False)
                parts = re.split(r"(?<=[.!?…])\s+", buf["pending"])
                if len(parts) > 1:
                    for sent in parts[:-1]:
                        if speak and sent.strip():
                            self.speaker.say(sent)
                    buf["pending"] = parts[-1]

            messages = [{"role": "system", "content": self.system_prompt()}] + self.history
            t0 = time.time()
            resp = self.llm.chat(messages, schema=SCHEMA, on_say=on_say, cancel=cancel)
            log.info("llm %.2fs: %s", time.time() - t0, json.dumps(resp, ensure_ascii=False)[:600])
            if speak and buf["pending"].strip():
                self.speaker.say(buf["pending"])
            say = resp.get("say") or buf["shown"]
            if say and say != buf["shown"]:
                if speak and not buf["shown"]:
                    self.speaker.say(say)
            self.ui.assistant_text(say, True)
            actions = [a for a in (resp.get("actions") or []) if isinstance(a, dict) and a.get("tool")]
            self.history.append({"role": "assistant", "content": json.dumps(
                {"say": say, "actions": actions, "ask": bool(resp.get("ask")), "expect_long": bool(resp.get("expect_long"))}, ensure_ascii=False)})
            last = {"ask": bool(resp.get("ask")), "expect_long": bool(resp.get("expect_long"))}
            if not actions:
                break
            results = []
            for a in actions:
                if cancel.is_set():
                    break
                a["args"] = self._fix_args(a["tool"], a.get("args") or {})
                msg_called = msg_called or a["tool"] == "message"
                self.ui.action(a["tool"], a.get("args") or {})
                r = self.tools.run(a["tool"], a.get("args") or {})
                log.info("tool %s %s -> %s", a["tool"], a.get("args"), json.dumps(r, ensure_ascii=False, default=str)[:400])
                results.append({"tool": a["tool"], **{k: v for k, v in r.items() if k != "report"}})
                if r.get("need_confirm"):
                    awaiting = True
                elif r.get("ok"):
                    awaiting = False
                if not r.get("ok") and a["tool"] not in ("open_app",):
                    if any(x["tool"] != a["tool"] for x in actions[actions.index(a) + 1:]):
                        results.append({"note": "önceki adım başarısız olduğu için kalan adımlar çalıştırılmadı"})
                        break
                if self._end_requested:
                    break
            needs = any(not r.get("ok", True) or r.get("data") is not None for r in results if "tool" in r)
            needs = needs and not self._end_requested
            if not needs:
                break
            self.history.append({"role": "user", "content": "SONUÇ: " + json.dumps(results, ensure_ascii=False, default=str)[:6000]})
        if had_draft is not None and getattr(self.tools, "_draft", None) is had_draft and not msg_called:
            had_draft["reconfirm"] = True
        if awaiting:
            last["ask"] = True
        self.tools.asked = (time.time(), self.tools.turn) if last["ask"] else None
        return last

    def _after(self, result, cancel):
        if cancel.is_set():
            return
        lst = self.listener
        if self._end_requested:
            self.end_session(speak=False)
            return
        if not lst:
            return
        if self._listen_hint == "scroll" or self.youtube.scroller.active:
            lst.listen(timeout=95)
        elif self.live:
            lst.listen(timeout=300, long_form=result.get("expect_long", False))
        elif result.get("ask"):
            lst.listen(timeout=max(12, self.settings.follow_up_sec), long_form=result.get("expect_long", False))
        else:
            lst.listen(timeout=self.settings.follow_up_sec)

    def on_listen_timeout(self):
        if self.live:
            msg = "Bir süredir sessizsin, canlı sohbeti kapatıyorum."
            self.ui.assistant_text(msg, True)
            self.speaker.say(msg)
            self.end_session(speak=False)
        else:
            self.youtube.stop_scroll()
            self.ui.state("sleep")

    def end_session(self, speak=True):
        if speak:
            self.speaker.say("Görüşürüz.")
        self.set_live(False)
        self.youtube.stop_scroll()
        self.history = []
        self.settings_context = False
        self.speaker.wait(8)
        threading.Thread(target=self.llm.unload, daemon=True).start()
        lst = self.listener
        if lst:
            lst.sleep()
        self.ui.session_ended()
