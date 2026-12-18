import logging
import re
import time
import urllib.parse
from pathlib import Path

from ..textmatch import name_score, norm
from . import apps as appsmod
from . import audio_out, discord, files, gamestores, messaging, system, web, wins, winput, ytmusic

log = logging.getLogger("yakupc.tools")


def ok(msg, data=None, report=False, **kw):
    d = {"ok": True, "msg": msg, "report": report}
    if data is not None:
        d["data"] = data
    d.update(kw)
    return d


def fail(msg, data=None, **kw):
    d = {"ok": False, "msg": msg, "report": True}
    if data is not None:
        d["data"] = data
    d.update(kw)
    return d


TOOL_DOC = """
open_app {name, args?}: uygulama veya oyun aç. name'e alternatif ekle: "Hesap Makinesi|Calculator".
learn_app {name, path}: kullanıcı uygulamanın yerini söyleyince: path segment listesi ya da tam yol. Klasördeyse exe'yi bulur, açar ve hatırlar; ayrıca open_app çağırma.
forget_app {name}: öğrenilen uygulama yolunu unut.
open_folder {path}: klasör ya da dosya aç (dosya varsayılan programla açılır).
list_folder {path}: klasörün içindekileri ekranda listele.
show_file {path}: metin dosyasının içeriğini ekranda göster.
find_files {query}: dosya/klasör adına göre ara.
open_url {url, browser?}: siteyi aç. browser yalnızca kullanıcı belirtirse (firefox, chrome, edge, brave, opera).
web_search {query, browser?}: Google'da ara.
youtube {op, query?, title?, speed?, direction?, browser?}: op = open (query varsa arama sayfası), search, play (title: video adı, kanal/kişi adı ya da "ilk", "ikinci"; ekranda yoksa kendisi arayıp açar, YouTube kapalıysa da kendisi açar, öncesinde open çağırma), list (ekrandaki video adlarını oku), scroll (speed slow|normal|fast, direction down|up; kullanıcı "dur" diyene kadar sürer), stop_scroll, scroll_once, fullscreen, exit_fullscreen, theater (sinema modu), exit_theater (normal görünüm), pause, resume, next, previous, forward, back, mute, unmute, captions, faster, slower.
browser {op}: back, forward, refresh, new_tab, close_tab, scroll (direction, speed), stop_scroll, top, bottom.
game_install {name, store?}: oyun indir/kur. store = steam ya da epic, kullanıcı söylemediyse boş bırak (Epic kütüphanesinde varsa Epic, yoksa Steam). Birden fazla oyun dönerse seçenekleri sayıp hangisi diye sor.
steam_account {name?, confirmed?}: Steam hesabını değiştir (Steam kapanıp o hesapla açılır). name = kullanıcının söylediği hesap/takma ad; boşsa hesapları sayar ("hesabımı değiştir" gibi ad yoksa önce boş çağırıp hesapları say ve sor). confirmed'i ilk çağrıda asla gönderme; yalnızca araç açık oyun var deyip kullanıcı evet derse confirmed=true.
windows_search {query, enter?}: Windows aramasına yaz; enter=true ise ilk sonucu aç.
system_info {topic?}: işlemci, RAM, ekran kartı, diskler, pil, çalışma süresi, IP, ses seviyesi, en çok RAM kullananlar. Açık pencereler, açık uygulamalar ya da arka planda / tepside çalışan uygulamalar sorulursa system_info değil open_windows kullan.
volume {op, value?}: op = set (value 0-100 arası sayı; "sonuna kadar" = 100), up, down (value = kaç puan, varsayılan 10; "biraz aç/kıs" → up/down), mute, unmute.
audio_output {target}: sesin çıktığı cihazı değiştir. target = kullanıcının kelimesi aynen: "kulaklık", "hoparlör", "laptop", "harici", "monitör" ya da "JBL" gibi bir ad. Cihazı araç seçer; sen seçme, önce sorma. Araç seçenek dönerse onları sayıp hangisi diye sor, cevaptaki adla tekrar çağır. Hangi çıkışlar var sorusunda target="liste", şu an hangisi sorusunda target="şu an".
discord {op, channel?, server?, count?}: Discord. "voice chat", "voice", "ses kanalı", "sesli sohbet", "konuşma" Discord demektir (live_chat ile karıştırma, o yalnızca "canlı sohbet"). Ses: join (ses kanalına gir/katıl; channel = yalnızca kanal adı, "kanalı" kelimesi olmadan; server = kullanıcı sunucu adı söylediyse o ad: "oyun sunucusundaki lobi kanalı" → channel "lobi", server "oyun"; sunucu söylenmediyse sorma, server'sız hemen join çağır, araç gerekirse sorar), leave ("sesten/voice'tan/kanaldan/konuşmadan çık", "bağlantıyı kes"), mute ("mikrofonumu kapat", "beni sustur"), unmute ("mikrofonumu aç", "susturmayı kaldır"), deafen ("sağırlaştır", "kulaklığımı kapat"), undeafen ("sağırlaştırmayı kaldır", "kulaklığımı aç"), toggle_mute / toggle_deafen (yalnızca "aç ya da kapat" belirsizse), status (susturulmuş muyum, kanalda mıyım). Gezinme: servers (hangi sunucular var), open_server (server; sunucuya geç, kanallarını da döner), channels (açık sunucunun yazı ve ses kanalları), open_channel (yazı kanalına ya da kişinin özel mesajına git; ör. {"op":"open_channel","channel":"duyurular","server":"oyun ekibi"}), read (açık kanaldaki son mesajları oku; count = kaç mesaj, varsayılan 5; "mesajları oku", "ne yazmışlar", "son mesaj ne"), open_video (açık kanalda paylaşılan son videoyu aç). Discord'da yukarı/aşağı gitmek için scroll {app:"discord"}.
music {op, name?, shuffle?}: YouTube Music (görev çubuğundaki YouTube Music uygulaması da bununla açılır). op = playlist (name = kullanıcının söylediği playlist adı, düzeltmeden aynen; ad tuhaf ya da anlamsız görünse de sormadan hemen çağır ("yeniz playlistimi aç" → name "yeniz"); araç benzerlerini bulur, seçenek dönerse onları sayıp hangisi diye sor; shuffle=true "karışık çal" denirse), search (name = şarkı/sanatçı, arayıp çalar), pause, resume, next, previous. "YouTube Music'i aç" için open_app değil bu: op=search olmadan sadece açmak için op=open.
media {op}: play, pause, next, previous, stop (Spotify vb. medya tuşları).
window {op, app?}: close, minimize, maximize, restore (küçültülmüşü geri aç), focus (öne getir), show_desktop. app = kullanıcı bir uygulama/pencere adı söylediyse ("Edge penceresini küçült" → app "Edge"); söylemediyse boş bırak, öndeki pencere kullanılır.
open_windows {op, targets?, confirmed?}: op list = şu an açık pencereleri (görev çubuğundakileri) ekranda numaralı liste olarak gösterir ("hangi uygulamalar açık", "açık pencereleri göster"). op tray = arka planda / sistem tepsisinde çalışan uygulamaları gösterir ("arka planda ne çalışıyor", "tepside ne var"). Listeyi tek tek OKUMA, ekranda duruyor; yalnızca kaç tane olduğunu söyle. op close + targets = kapatılacaklar; listedeki adı, numarayı ("ikinciyi kapat" → ["2"]) ya da kullanıcının söylediği adı yaz. "Ayarlar ve diğerini kapat" gibi belirsiz sözlerde son listeye bakıp gerçek adları yaz (["Ayarlar","Node.js"]). Araç emin değilse sorar; kullanıcı evet derse open_windows {op:"close", confirmed:true}.
close_app {name}: adı verilen uygulamanın pencerelerini kapat.
power {op, confirmed?}: lock, sleep, shutdown, restart, cancel. shutdown/restart için önce sor, kullanıcı onaylayınca confirmed=true.
type_text {text, app?, enter?}: yazı yaz (mesaj değil, kutuya/alana yazı). app verilirse önce o pencere öne alınır ("Not Defteri'ne şunu yaz" → app "Not Defteri"); yoksa öndeki pencere. enter=true yalnızca kullanıcı "yaz ve ara/onayla/enter'a bas" derse.
wa_watch {op, to?, only_text?, sound?}: WhatsApp'ta belli bir kişiden/gruptan mesaj gelince sesli haber verme kuralı. op = add (varsayılan), remove, list. to = kişi/grup adı, kullanıcının söylediği gibi. only_text = true ise yalnızca yazılı mesajlarda haber verir, sadece link/fotoğraf gelirse susar ("sadece link atarsa haber verme ama yazı yazarsa haber ver" → only_text true). sound = kullanıcının adını söylediği bildirim sesi, aynen: zil, ding, pıt, melodi, kuş, gong ya da yok ("zil sesi çal" → sound "zil", "melodi çalsın" → "melodi"). Yalnızca hiçbir ses adı söylemeden "ses çal" derse "ding". Var olan kuralı değiştirirken yalnızca değişen alanı gönder. "Mama'dan mesaj gelince beni uyar" → wa_watch {to:"Mama"}; "kimleri izliyorsun" → {op:"list"}; "Mama'yı izlemeyi bırak" → {op:"remove", to:"Mama"}.
message {app, to, text, server?, confirmed?, op?}: birine/bir kanala/bir sohbete MESAJ yaz ve gönder. app = whatsapp, discord ya da claude. to = WhatsApp'ta kişi/grup adı; Discord'da yazı kanalı adı (# ve "kanalı" olmadan) ya da kişi adı, server = sunucu söylendiyse; Claude'da konuşmanın/sohbetin adı ("tatil planı konuşmasına X yaz" → to "tatil planı", text "X"; ad söylenmediyse boş). text = kullanıcının söylediği mesaj, kendi sözünle değiştirme, "ona ... de" içindeki asıl mesajı yaz. Uygulamayı ve sohbeti kendisi açar: "WhatsApp'ı aç, Mehmet'e selam yaz" → yalnızca message, open_app çağırma. İlk çağrı mesajı kutuya yazar ama GÖNDERMEZ. Sonra mesajı kullanıcıya aynen okuyup "göndereyim mi?" diye sor (ask=true). Evet derse message {confirmed:true}; değiştirmek isterse yeni text ile tekrar çağır; vazgeçerse message {op:"cancel"}. confirmed'i ilk çağrıda asla gönderme. WhatsApp'ı OKUMA: "WhatsApp'tan mesaj var mı / okunmamış mesajım var mı" → message {app:"whatsapp", op:"unread"}; "Ayşe en son ne zaman yazdı / notlar grubuna en son ne zaman mesaj gelmiş" → message {app:"whatsapp", op:"last", to:"Ayşe"}. Bunlar hiçbir şey yazmaz, onay istemez; sonucu olduğu gibi söyle, mesaj içeriği uydurma.
scroll {direction, speed?, app?, mode?, amount?}: öndeki ya da adı verilen pencerede kaydır ("aşağı in", "yavaşça aşağı git", "yukarı çık"); hiçbir şey açma, YouTube açma. direction down|up; speed slow ("yavaşça") | normal | fast; mode continuous (varsayılan, "dur" denene kadar sürer) ya da once ("biraz yukarı/aşağı git", "bir sayfa in" gibi kısa kaydırma; amount = tık sayısı, biraz=3). app = uygulama adı ("Discord'da biraz yukarı çık" → app "discord", mode once). YouTube içindeyken youtube scroll da olur.
stop_scroll {}: süren kaydırmayı durdur.
press_keys {keys}: tuş kombinasyonu bas, ör. "ctrl+s", "enter", "alt+tab".
remember {fact}: kullanıcı hakkında kalıcı bir bilgiyi hatırla.
forget {fact}: hatırlanan bilgiyi sil.
live_chat {on}: canlı sohbet modunu aç/kapat.
end_session {}: oturumu bitir ve dinlemeyi bırak; yalnızca kullanıcı vedalaşınca.
set_setting {key, value}: ayar değiştir. Anahtarlar: wake_phrase, assistant_name, llm_keep_alive_min, follow_up_sec, tts_enabled, tts_rate (0.6-1.6), tts_volume (0-1), chime, raise_during_talk, autostart, preferred_browser, end_silence_ms, brainstorm_silence_ms, corner (top-right, top-left, bottom-right, bottom-left), widget_scale (0.7-1.5).
persona {op, name?, prompt?}: op = list, select, create, edit, delete. Hazır kişilikler: İş arkadaşı, Resmi asistan, Neşeli dost, Kısa ve öz; bunlardan birine geçmek için select. create/edit için prompt kişiliği ikinci tekil şahısla anlatan birkaç cümle ("Sen ... birisin").
panel {op}: show, hide (sohbet/sonuç paneli).
open_settings {}: ayarlar penceresini aç.
tour {}: tanıtım turunu baştan başlat.
""".strip()


def _segments(path):
    if isinstance(path, list):
        return [str(p) for p in path if str(p).strip()]
    if isinstance(path, str):
        if re.match(r"^[A-Za-z]:[\\/]", path):
            return [path]
        return [p for p in re.split(r"[\\/>]+", path) if p.strip()]
    return []


def _ambiguous(scored):
    if len(scored) < 2:
        return False
    (s1, p1), (s2, p2) = scored[0], scored[1]
    return s1 - s2 < 0.02 and norm(p1.name) != norm(p2.name)


class Tools:
    def __init__(self, ctx):
        self.ctx = ctx
        self._opened = {}

    def run(self, tool: str, args: dict) -> dict:
        fn = getattr(self, "t_" + tool, None)
        if not fn:
            return fail(f"bilinmeyen araç: {tool}")
        kwargs = {k: v for k, v in (args or {}).items() if v is not None}
        try:
            try:
                return fn(**kwargs)
            except Exception as e:
                if "not connected to server" not in str(e).lower() and "-2147220995" not in str(e):
                    raise
                log.warning("%s: stale UI element, retrying once", tool)
                time.sleep(0.8)
                return fn(**kwargs)
        except TypeError as e:
            log.exception("bad args for %s", tool)
            return fail(f"{tool} için argümanlar hatalı: {e}")
        except Exception as e:
            log.exception("tool %s failed", tool)
            return fail(str(e) or e.__class__.__name__)

    def t_open_app(self, name, args="", **_):
        idx = self.ctx.apps
        matches = idx.find(name, limit=5)
        good = [(s, a) for s, a in matches if s >= 0.84]
        if good:
            if len(good) > 1 and good[0][0] - good[1][0] < 0.02 and norm(good[0][1].name) != norm(good[1][1].name) \
                    and good[0][1].source != "learned":
                names = [a.extra.get("display", a.name) for _, a in good[:3]]
                return fail("birden fazla eşleşme var, hangisi olduğunu sor", {"candidates": names})
            sc, a = good[0]
            appsmod.launch(a, args)
            return ok(f"{a.extra.get('display', a.name)} açıldı", {"source": a.source})
        site = web.known_site(name)
        if site:
            return self.t_open_url(site)
        query = name.split("|")[0]
        appsmod.windows_search(query)
        best = appsmod.search_best_match_name()
        if best and max(name_score(q, best) for q in name.split("|")) >= 0.75:
            winput.press("enter")
            time.sleep(4)
            exe, title = appsmod.foreground_exe()
            if exe and not re.search(r"(explorer|applicationframehost|searchhost|searchapp)\.exe$", exe, re.I):
                idx.learn(query, exe, "file", best)
            return ok(f"Windows aramasıyla '{best}' açıldı")
        winput.press("esc")
        near = [a.extra.get("display", a.name) for s, a in matches[:3]]
        return fail("uygulama bulunamadı; kullanıcıya nerede olduğunu sor", {"benzer": near, "windows_search_best": best})

    def t_learn_app(self, name, path, **_):
        segs = _segments(path)
        scored = files.resolve_scored(segs, want_files=True)
        if not scored:
            return fail("söylenen konum bulunamadı", {"path": segs})
        target = scored[0][1]
        if target.is_file() and target.suffix.lower() in (".exe", ".lnk", ".url", ".bat", ".cmd"):
            exe = target
        else:
            folder = target if target.is_dir() else target.parent
            sub = files.resolve_scored([str(folder), name.split("|")[0]], want_files=False)
            if sub and sub[0][0] >= 0.85:
                folder = sub[0][1]
            cands = appsmod.best_exe(folder, name.split("|")[0])
            if not cands or cands[0][0] < 0.2:
                listing, _, _ = files.listing(folder, 40)
                return fail(f"{folder} içinde çalıştırılabilir dosya bulamadım", {"folder": str(folder), "items": [i["name"] for i in listing]})
            exe = cands[0][1]
        app = appsmod.App(name.split("|")[0], str(exe), "file", "learned")
        appsmod.launch(app)
        self.ctx.apps.learn(name.split("|")[0], str(exe), "file", name.split("|")[0])
        return ok(f"{exe} bulundu, açıldı ve hatırlandı")

    def t_forget_app(self, name, **_):
        return ok("unutuldu") if self.ctx.apps.forget(name.split("|")[0]) else fail("bu isimde öğrenilmiş uygulama yok")

    def _resolve_one(self, path, want_files=True):
        segs = _segments(path)
        scored = files.resolve_scored(segs, want_files=want_files)
        if not scored:
            return None, fail("bulunamadı", {"path": segs})
        if _ambiguous(scored):
            return None, fail("birden fazla eşleşme var, hangisi olduğunu sor", {"candidates": [str(p) for _, p in scored[:4]]})
        return scored[0][1], None

    def t_open_folder(self, path, **_):
        p, err = self._resolve_one(path)
        if err:
            return err
        key = str(p).lower()
        now = time.time()
        if now - self._opened.get(key, 0) < 8:
            return ok(f"{p} zaten açıldı")
        self._opened[key] = now
        files.open_path(p)
        return ok(f"{p} açıldı")

    def t_list_folder(self, path, **_):
        p, err = self._resolve_one(path)
        if err:
            return err
        if p.is_file():
            return self.t_show_file(str(p))
        items, nd, nf = files.listing(p)
        self.ctx.ui.panel({"kind": "listing", "title": p.name or str(p), "path": str(p), "items": items, "dirs": nd, "files": nf})
        return ok("listelendi ve ekranda gösterildi", {"path": str(p), "folders": nd, "files": nf,
                                                       "first_items": [i["name"] + ("/" if i["dir"] else "") for i in items[:30]]}, report=True)

    def t_show_file(self, path, **_):
        p, err = self._resolve_one(path)
        if err:
            return err
        if p.is_dir():
            return self.t_list_folder(str(p))
        text = files.read_text(p)
        self.ctx.ui.panel({"kind": "text", "title": p.name, "path": str(p), "text": text})
        return ok("içerik ekranda gösterildi", {"path": str(p), "chars": len(text), "start": text[:1200]}, report=True)

    def t_find_files(self, query, **_):
        hits = files.find(query.split("|")[0])
        if not hits:
            return fail("hiçbir şey bulunamadı")
        items = [{"name": Path(h).name, "dir": Path(h).is_dir(), "path": h} for h in hits]
        self.ctx.ui.panel({"kind": "listing", "title": f"Arama: {query.split('|')[0]}", "path": "", "items": items, "dirs": 0, "files": len(items)})
        return ok("bulunanlar ekranda", {"results": hits}, report=True)

    def t_open_url(self, url, browser=None, **_):
        u = url.strip()
        if not re.match(r"^[a-z]+://", u):
            if "." not in u:
                u = f"www.{norm(u).replace(' ', '')}.com"
            u = "https://" + u
        if "youtube.com" in u and not browser:
            used = self.ctx.youtube.open(browser=None)
            return ok(f"YouTube açıldı ({used})")
        used = web.open_url(u, browser or self.ctx.settings.preferred_browser or None)
        return ok(f"{u} açıldı ({used})")

    def t_web_search(self, query, browser=None, **_):
        u = "https://www.google.com/search?q=" + urllib.parse.quote_plus(query)
        used = web.open_url(u, browser or self.ctx.settings.preferred_browser or None)
        return ok(f"arandı ({used})")

    def t_youtube(self, op, query=None, title=None, speed="normal", direction="down", browser=None, **_):
        yt = self.ctx.youtube
        if op == "open":
            used = yt.open(query, browser)
            return ok(f"YouTube açıldı ({used})")
        if op == "search":
            used = yt.open(query or title or "", browser)
            return ok(f"YouTube'da '{query or title}' arandı")
        if op == "play":
            name = yt.play(title or query or "ilk", browser)
            return ok(f"'{name}' başlatıldı")
        if op == "list":
            titles = yt.visible_titles()
            if not titles:
                return fail("ekranda video adı okuyamadım")
            self.ctx.ui.panel({"kind": "list", "title": "Ekrandaki videolar", "items": titles})
            return ok("ekrandaki videolar", {"titles": titles}, report=True)
        if op == "scroll":
            yt.scroll(direction, speed, continuous=True)
            self.ctx.hint_listen("scroll")
            return ok("kaydırılıyor, kullanıcı 'dur' diyene kadar")
        if op == "scroll_once":
            yt.scroll(direction, speed, continuous=False)
            return ok("kaydırıldı")
        if op == "stop_scroll":
            yt.stop_scroll()
            return ok("durduruldu")
        from .youtube import KEYS
        if op in KEYS:
            note = yt.key(op)
            return ok(note or f"{op} yapıldı")
        return fail(f"bilinmeyen youtube işlemi: {op}")

    def t_browser(self, op, direction="down", speed="normal", **_):
        wins = web.browser_windows()
        if not wins:
            return fail("açık tarayıcı yok")
        h = self.ctx.youtube.window() or wins[0][0]
        keys = {"back": "alt+left", "forward": "alt+right", "refresh": "f5", "new_tab": "ctrl+t", "close_tab": "ctrl+w",
                "top": "home", "bottom": "end"}
        if op in keys:
            self.ctx.youtube.stop_scroll()
            winput.focus(h)
            winput.press(keys[op])
            return ok(f"{op} yapıldı")
        if op == "scroll":
            self.ctx.youtube.scroller.start(h, direction, speed)
            self.ctx.hint_listen("scroll")
            return ok("kaydırılıyor")
        if op == "stop_scroll":
            self.ctx.youtube.stop_scroll()
            return ok("durduruldu")
        return fail(f"bilinmeyen tarayıcı işlemi: {op}")

    def t_windows_search(self, query, enter=False, **_):
        appsmod.windows_search(query, enter=bool(enter))
        return ok("Windows aramasına yazıldı" + (" ve açıldı" if enter else ""))

    def t_system_info(self, topic="all", **_):
        return ok("bilgiler", system.info(topic), report=True)

    def t_volume(self, op, value=None, **_):
        if op == "set":
            v = system.set_volume(int(value))
        elif op == "up":
            v = system.change_volume(int(value or 10))
        elif op == "down":
            v = system.change_volume(-int(value or 10))
        elif op == "mute":
            system.mute(True)
            return ok("ses kapatıldı")
        elif op == "unmute":
            system.mute(False)
            return ok("ses açıldı")
        else:
            return fail("bilinmeyen ses işlemi")
        return ok(f"ses seviyesi %{v}")

    def t_media(self, op, **_):
        system.media(op)
        return ok(f"medya: {op}")

    def t_window(self, op, app=None, **_):
        if op == "show_desktop":
            system.show_desktop()
            return ok("masaüstü gösterildi")
        title = system.window_op(op, app or None)
        if title is None:
            return fail(f"'{app}' adlı açık bir pencere bulamadım")
        return ok(f"{op}: {title}")

    def _show_list(self, title, items, kind):
        self._win_list = {"kind": kind, "items": items, "at": time.time()}
        self.ctx.ui.panel({"kind": "list", "title": title, "items": [wins.label(i) for i in items]})

    def t_open_windows(self, op="list", targets=None, confirmed=False, **_):
        if op == "list":
            items = wins.open_windows()
            if not items:
                return ok("sonucu kullanıcıya söyle", {"sonuç": "şu an açık pencere yok"}, report=True)
            self._show_list("Açık pencereler", items, "windows")
            return ok("listeyi ekranda gösterdim. Adları tek tek okuma; kaç pencere olduğunu söyle ve hangisini kapatayım diye sor",
                      {"sayı": len(items), "pencereler": [f"{k}. {wins.label(i)}" for k, i in enumerate(items, 1)]}, report=True)
        if op == "tray":
            items = wins.tray_apps()
            if not items:
                return ok("sonucu kullanıcıya söyle", {"sonuç": "tepside çalışan bir uygulama bulamadım"}, report=True)
            self._show_list("Arka planda / tepside çalışanlar", items, "tray")
            return ok("listeyi ekranda gösterdim. Adları tek tek okuma; kaç uygulama olduğunu söyle",
                      {"sayı": len(items), "uygulamalar": [f"{k}. {i['name']}" for k, i in enumerate(items, 1)]}, report=True)
        if op != "close":
            return fail("op list, tray ya da close olmalı")
        plan = getattr(self, "_close_plan", None)
        if confirmed and plan and time.time() - plan["at"] < 180:
            if not self._confirmed("close_windows", confirmed):
                self._ask_confirm("close_windows")
                return fail("kapatmadan önce kullanıcıya hangilerini kapatacağını söyleyip onay al", need_confirm=True)
            self._close_plan = None
            done = [i["name"] for i in plan["items"] if wins.close(i)]
            return ok("kapattım: " + ", ".join(done)) if done else fail("hiçbirini kapatamadım")
        if isinstance(targets, str):
            targets = [t for t in re.split(r",| ve ", targets) if t.strip()]
        if not targets:
            return fail("hangisini kapatayım, diye sor")
        windows = wins.open_windows()
        live = {i["hwnd"] for i in windows}
        last = getattr(self, "_win_list", None)
        pool = windows
        if last is not None and time.time() - last["at"] < 600:
            if last["kind"] == "tray":
                pool = [i for i in last["items"] if wins.alive(i)]
            elif all(i["hwnd"] in live for i in last["items"]):
                pool = last["items"]
        sure, unsure, missing = wins.match(targets, pool)
        if missing and pool is not windows:
            s2, u2, missing = wins.match(missing, windows)
            sure, unsure = sure + s2, unsure + u2
        if missing:
            s3, u3, missing = wins.match(missing, wins.tray_apps(windows))
            unsure += [(i["name"], [i]) for i in s3] + u3
        uniq = []
        for i in sure:
            if i not in uniq:
                uniq.append(i)
        sure = uniq
        if not unsure and not missing and sure and all(i.get("hwnd") for i in sure):
            self._close_plan = None
            done = [i["name"] for i in sure if wins.close(i)]
            return ok("kapattım: " + ", ".join(done)) if done else fail("kapatamadım")
        guess = list(sure)
        for _, c in unsure:
            if c and c[0] not in guess:
                guess.append(c[0])
        if not guess:
            return fail("şunları açık pencerelerde bulamadım: " + ", ".join(missing) + ". Açık pencereleri göstermeyi teklif et")
        self._close_plan = {"items": guess, "at": time.time()}
        self._ask_confirm("close_windows")
        note = {"kapatılacak": [wins.label(i) + ("" if i.get("hwnd") else " (arka plan uygulaması, tamamen kapanır)") for i in guess]}
        if missing:
            note["bulunamayan"] = missing
        alts = [wins.label(x) for _, c in unsure for x in c[1:]]
        if alts:
            note["diğer olasılıklar"] = alts
        return fail("emin değilim. Kapatacaklarını adlarıyla söyle ve kapatayım mı diye sor; evet derse open_windows {op:\"close\", confirmed:true}",
                    note, need_confirm=True)

    def t_close_app(self, name, **_):
        closed = system.close_app(name.split("|")[0])
        return ok(f"kapatıldı: {', '.join(closed)}") if closed else fail("açık penceresi bulunamadı")

    def t_audio_output(self, target=None, op=None, **_):
        t = norm(str(target or ""))
        if op == "list" or t in ("liste", "list", "hepsi", "cikislar"):
            outs = [o.as_dict() for o in audio_out.outputs() if o.kind != "virtual"]
            return ok("ses çıkışları", {"outputs": outs}, report=True)
        if op == "current" or t in ("su an", "suan", "simdiki", "current", "hangisi"):
            o = audio_out.current()
            if not o:
                return fail("varsayılan çıkış bulunamadı")
            return ok(f"şu an ses {o.spoken} üzerinden çıkıyor", {"device": o.as_dict()}, report=True)
        if not target:
            return fail("hangi çıkış olduğunu sor")
        r = audio_out.switch(str(target))
        data = {k: r[k] for k in ("options", "device") if k in r}
        if r["ok"]:
            return ok(r["msg"], data or None)
        return fail(r["msg"], data or None, need_choice=bool(r.get("ask")))

    def _store_result(self, r):
        data = {k: r[k] for k in ("options",) if k in r}
        if r.get("ok"):
            return ok(r["msg"], data or None, report=bool(r.get("already")))
        return fail(r["msg"], data or None, need_confirm=bool(r.get("need_confirm")))

    def t_game_install(self, name, store=None, **_):
        st = norm(str(store or ""))
        if "epic" in st:
            return self._store_result(gamestores.epic_install(name))
        if "steam" in st or not gamestores.epic_owned():
            return self._store_result(gamestores.steam_install(name))
        owned = [(o["app"], o["title"]) for o in gamestores.epic_owned()]
        hit, _ = gamestores._best(name, owned, threshold=0.75)
        if hit or not gamestores.steam_dir():
            return self._store_result(gamestores.epic_install(name))
        return self._store_result(gamestores.steam_install(name))

    def t_steam_account(self, name=None, confirmed=False, **_):
        if not name:
            accs = gamestores.steam_accounts()
            if not accs:
                return fail("Steam'de kayıtlı hesap yok")
            cur = next((a["persona"] for a in accs if a["current"]), None)
            return ok("Steam hesapları", {"accounts": [a["persona"] for a in accs], "current": cur}, report=True)
        r = gamestores.steam_switch(str(name), self._confirmed("steam", confirmed))
        if r.get("need_confirm"):
            self._ask_confirm("steam")
        return self._store_result(r)

    def _confirmed(self, key, confirmed):
        pend = getattr(self, "_pending_confirm", {})
        self._pending_confirm = pend
        p = pend.pop(key, None)
        turn = getattr(self, "turn", 0)
        asked = getattr(self, "asked", None)
        tool_asked = p is not None and time.time() - p[0] < 120 and turn > p[1]
        model_asked = asked is not None and time.time() - asked[0] < 120 and asked[1] == turn - 1
        return bool(confirmed) and (tool_asked or model_asked)

    def _ask_confirm(self, key):
        pend = getattr(self, "_pending_confirm", {})
        pend[key] = (time.time(), getattr(self, "turn", 0))
        self._pending_confirm = pend

    def t_discord(self, op, channel=None, server=None, count=5, **_):
        if op == "servers":
            r = discord.servers()
            return ok(r["msg"], r["data"], report=True) if r["ok"] else fail(r["msg"])
        if op == "open_server":
            if not server:
                return fail("hangi sunucu diye sor")
            r = discord.open_server(str(server))
            return ok(r["msg"], r.get("data"), report=True) if r["ok"] else self._store_result(r)
        if op == "channels":
            r = discord.channels()
            return ok(r["msg"], r["data"], report=True) if r["ok"] else fail(r["msg"])
        if op == "open_channel":
            if not channel:
                return fail("hangi kanal diye sor")
            r = discord.open_text(str(channel), server)
            return ok(r["msg"]) if r["ok"] else self._store_result(r)
        if op == "read":
            r = discord.read(count)
            return ok(r["msg"], r["data"], report=True) if r["ok"] else fail(r["msg"])
        if op == "open_video":
            return self._store_result(discord.open_video())
        if op == "join":
            if not channel:
                return fail("hangi ses kanalı olduğunu sor")
            return self._store_result(discord.join_voice(str(channel), server))
        if op == "leave":
            return self._store_result(discord.leave_voice())
        if op == "status":
            r = discord.status()
            return ok(r["msg"], r["data"], report=True) if r["ok"] else fail(r["msg"])
        audio = {"mute": ("mute", True), "unmute": ("mute", False), "toggle_mute": ("mute", None),
                 "deafen": ("deafen", True), "undeafen": ("deafen", False), "toggle_deafen": ("deafen", None)}
        if op in audio:
            return self._store_result(discord.set_audio(*audio[op]))
        return fail(f"bilinmeyen discord işlemi: {op}")

    def t_music(self, op, name=None, shuffle=False, **_):
        if op == "open":
            h, how = ytmusic.open_app()
            return ok("YouTube Music açıldı") if h else fail("YouTube Music açılamadı")
        if op == "playlist":
            name = re.sub(r"\s*(adlı |isimli )?(playlist|çalma listesi|liste)\w*$", "", str(name or "").strip(), flags=re.I).strip()
            if not name:
                return fail("hangi playlist olduğunu sor")
            return self._store_result(ytmusic.play_playlist(str(name), bool(shuffle)))
        if op == "search":
            if not name:
                return fail("ne çalayım diye sor")
            return self._store_result(ytmusic.play_search(str(name)))
        if op in ("pause", "resume", "next", "previous"):
            ytmusic.control(op)
            return ok("tamam")
        return fail(f"bilinmeyen müzik işlemi: {op}")

    def t_power(self, op, confirmed=False, **_):
        if op in ("shutdown", "restart") and not self._confirmed(op, confirmed):
            self._ask_confirm(op)
            return fail("bu işlem için önce kullanıcıdan onay al", need_confirm=True)
        if op == "lock":
            system.lock()
        else:
            system.power(op)
        return ok({"shutdown": "15 saniye içinde kapanacak", "restart": "15 saniye içinde yeniden başlayacak",
                   "cancel": "iptal edildi", "sleep": "uyku", "lock": "kilitlendi"}.get(op, op))

    def t_type_text(self, text, app=None, enter=False, **_):
        if app:
            wins = system.find_windows(app)
            if not wins:
                return fail(f"'{app}' penceresi açık değil")
            h = wins[0][0]
            if not winput.focus(h):
                return fail(f"'{app}' penceresini öne alamadım, hiçbir şey yazmadım")
            time.sleep(0.3)
        else:
            h = winput.foreground()
        keys = winput.Keys(h)
        try:
            keys.type(str(text))
            if enter:
                keys.press("enter")
        except winput.NotFocused:
            return fail("yazarken pencere değişti, güvenlik için durdum")
        return ok("yazıldı" + (" ve Enter'a basıldı" if enter else ""))

    def t_scroll(self, direction="down", speed="normal", app=None, mode="continuous", amount=None, **_):
        if app:
            wins = system.find_windows(app)
            if not wins:
                return fail(f"'{app}' penceresi açık değil")
            h = wins[0][0]
        else:
            h = winput.foreground()
        direction = "up" if str(direction).lower() in ("up", "yukarı", "yukari") else "down"
        sc = self.ctx.youtube.scroller
        if mode == "once":
            n = int(amount or {"slow": 2, "normal": 4, "fast": 8}.get(speed, 4))
            sc.once(h, direction, max(1, min(n, 30)))
            return ok("kaydırıldı")
        sc.start(h, direction, speed)
        self.ctx.hint_listen("scroll")
        return ok("kaydırılıyor, 'dur' deyince durur")

    def t_stop_scroll(self, **_):
        return ok("durduruldu" if self.ctx.youtube.stop_scroll() else "zaten durmuştu")

    def t_wa_watch(self, op="add", to=None, only_text=None, sound=None, announce=None, **_):
        w = getattr(self.ctx, "watcher", None)
        if w is None:
            return fail("bildirim izleyicisi hazır değil")
        if op == "list":
            if not w.rules:
                return ok("sonucu kullanıcıya söyle", {"sonuç": "şu an kimseyi izlemiyorum"}, report=True)
            return ok("sonucu kullanıcıya söyle", {"sonuç": "izlediklerim: " + "; ".join(w.describe(r) for r in w.rules)}, report=True)
        if not to:
            return fail("kimin mesajları, diye sor")
        if op == "remove":
            n = w.remove(to)
            return ok(f"{to} artık izlenmiyor") if n else fail(f"{to} zaten izlenmiyordu")
        from .wawatch import SOUNDS
        old = next((r for r in w.rules if w._rule_for(to) is r), None)
        r = w.add(to, only_text=bool(only_text) if only_text is not None else bool(old and old.get("only_text")),
                  sound=sound if sound is not None else (old or {}).get("sound"),
                  announce=True if announce is None else bool(announce))
        return ok("ayar kaydedildi, kullanıcıya kısaca söyle", {"kural": w.describe(r), "sesler": list(SOUNDS)})

    def t_message(self, app=None, to=None, text=None, server=None, confirmed=False, op="draft", **_):
        if op in ("unread", "last"):
            if (app or "whatsapp").lower() not in ("whatsapp", "wp", "wa"):
                return fail("bunu şimdilik yalnızca WhatsApp için yapabiliyorum")
            if op == "last" and not to:
                return fail("kimin son mesajı, diye sor")
            opener = lambda n: self.t_open_app(n)
            r = messaging.wa_unread(opener) if op == "unread" else messaging.wa_last(to, opener)
            return ok("sonucu kullanıcıya söyle", {"sonuç": r["msg"]}, report=True) if r.get("ok") else fail(r["msg"], {k: v for k, v in r.items() if k == "options"})
        pending = getattr(self, "_draft", None)
        if op == "cancel":
            self._draft = None
            self._pending_confirm = {k: v for k, v in getattr(self, "_pending_confirm", {}).items() if k != "message"}
            return ok(messaging.cancel(pending)["msg"]) if pending else ok("bekleyen mesaj yok")
        if confirmed and pending and (not text or messaging._flat(text) == pending["text"]):
            if not self._confirmed("message", confirmed):
                self._ask_confirm("message")
                return fail("göndermeden önce mesajı kullanıcıya okuyup onay al", need_confirm=True)
            if time.time() - pending.get("at", 0) > 300:
                self._draft = None
                return fail("bekleyen mesaj çok eskidi, göndermedim; yeniden yazmamı isteyip istemediğini sor")
            r = messaging.send(pending)
            if r["ok"]:
                self._draft = None
            return ok(r["msg"]) if r["ok"] else fail(r["msg"])
        if not text:
            return fail("ne yazayım diye sor")
        r = messaging.draft(app or (pending or {}).get("app"), to, text, server, opener=lambda n: self.t_open_app(n))
        if not r["ok"]:
            return self._store_result(r)
        d = r["draft"]
        d["at"] = time.time()
        self._draft = d
        self._ask_confirm("message")
        return fail(r["msg"], {"mesaj": d["text"], "nereye": f"{messaging.APPS[d['app']]} / {d['title']}"}, need_confirm=True)

    def t_press_keys(self, keys, **_):
        winput.press(keys.replace(" ", "").lower())
        return ok("basıldı")

    def t_remember(self, fact, **_):
        facts = self.ctx.memory.data.setdefault("facts", [])
        if fact not in facts:
            facts.append(fact)
            self.ctx.memory.save()
        return ok("hatırlandı")

    def t_forget(self, fact, **_):
        facts = self.ctx.memory.data.setdefault("facts", [])
        best = max(facts, key=lambda f: name_score(fact, f), default=None)
        if best and name_score(fact, best) > 0.5:
            facts.remove(best)
            self.ctx.memory.save()
            return ok(f"unutuldu: {best}")
        return fail("böyle bir bilgi yok")

    def t_live_chat(self, on=True, **_):
        self.ctx.set_live(bool(on))
        return ok("canlı sohbet " + ("açık" if on else "kapalı"))

    def t_end_session(self, **_):
        self.ctx.request_end()
        return ok("oturum kapanıyor")

    SETTING_TYPES = {
        "wake_phrase": str, "assistant_name": str, "llm_keep_alive_min": int, "follow_up_sec": int,
        "tts_enabled": bool, "tts_rate": float, "tts_volume": float, "chime": bool, "raise_during_talk": bool,
        "autostart": bool, "preferred_browser": str, "end_silence_ms": int, "brainstorm_silence_ms": int,
        "corner": str, "widget_scale": float,
    }

    def t_set_setting(self, key, value, **_):
        if key not in self.SETTING_TYPES:
            return fail(f"bu ayar değiştirilemez: {key}")
        typ = self.SETTING_TYPES[key]
        if typ is bool:
            v = value if isinstance(value, bool) else norm(str(value)) in ("true", "1", "evet", "acik", "on", "ac")
        else:
            v = typ(value)
        if key == "corner" and v not in ("top-right", "top-left", "bottom-right", "bottom-left"):
            return fail("köşe top-right, top-left, bottom-right ya da bottom-left olmalı")
        if key == "wake_phrase" and len(norm(v)) < 3:
            return fail("uyanma sözcüğü çok kısa")
        self.ctx.apply_setting(key, v)
        return ok(f"{key} = {v}")

    def t_persona(self, op, name=None, prompt=None, **_):
        ps = self.ctx.personas
        if op == "list":
            return ok("kişilikler", {"personas": ps.summary()}, report=True)
        if op == "select":
            p = ps.select(name)
            self.ctx.ui.settings_changed()
            return ok(f"aktif kişilik: {p['name']}")
        if op in ("create", "edit"):
            if not prompt:
                return fail("kişilik tarifi (prompt) gerekli")
            p = ps.upsert(name or "Yeni kişilik", prompt)
            self.ctx.ui.settings_changed()
            return ok(f"kişilik kaydedildi ve seçildi: {p['name']}")
        if op == "delete":
            ps.delete(name)
            self.ctx.ui.settings_changed()
            return ok("silindi")
        return fail("bilinmeyen kişilik işlemi")

    def t_panel(self, op="show", **_):
        self.ctx.ui.panel_visible(op != "hide")
        return ok("panel " + op)

    def t_open_settings(self, **_):
        self.ctx.ui.open_settings()
        return ok("ayarlar açıldı")

    def t_tour(self, **_):
        self.ctx.ui.start_tour()
        return ok("tur başlıyor")
