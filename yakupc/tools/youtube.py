import logging
import re
import threading
import time

from ..textmatch import name_score, norm, ratio
from . import web, winput

log = logging.getLogger("yakupc.youtube")

KEYS = {
    "fullscreen": "f", "exit_fullscreen": "esc", "theater": "t", "pause": "k", "resume": "k", "toggle": "k",
    "mute": "m", "unmute": "m", "next": "shift+n", "previous": "shift+p", "forward": "l", "back": "j",
    "captions": "c", "faster": "shift+.", "slower": "shift+,", "miniplayer": "i",
}
NOISE = re.compile(r"\b(\d+[\.,]?\d*\s*(b|bin|mn|milyon|k|m)?\s*(görüntüleme|izlenme|views?)|\d+\s*(saniye|dakika|saat|gün|hafta|ay|yıl)\s*önce|\d+\s*(seconds?|minutes?|hours?|days?|weeks?|months?|years?)\s*ago)\b", re.I)

_uia_lock = threading.Lock()


class YouTube:
    def __init__(self, settings):
        self.s = settings
        self.scroller = web.Scroller()
        self.hwnd = None
        self.last_list = []

    def window(self, browser=None):
        key = web.browser_key(browser) if browser else None
        wins = web.browser_windows(key)
        if self.hwnd and any(h == self.hwnd for h, _, _ in wins):
            for h, _, title in wins:
                if h == self.hwnd and "youtube" in title.lower():
                    return h
        for h, _, title in wins:
            if "youtube" in title.lower():
                self.hwnd = h
                return h
        return None

    def require(self):
        h = self.window()
        if not h:
            raise RuntimeError("Açık bir YouTube penceresi bulamadım. Önce YouTube'u açmamı söyleyebilirsin.")
        return h

    def open(self, query=None, browser=None):
        url = web.youtube_search_url(query) if query else "https://www.youtube.com/"
        key = web.browser_key(browser) if browser else (web.browser_key(self.s.preferred_browser) if self.s.preferred_browser else None)
        h = self.window(browser)
        if h:
            web.navigate(h, url)
            used = "mevcut pencere"
        else:
            used = web.open_url(url, key, new_window=False)
            w = web.wait_window(lambda w: "youtube" in w[2].lower(), timeout=15)
            if w:
                self.hwnd = w[0]
                winput.focus(w[0])
        return used

    def _ensure_page_focus(self, h):
        winput.focus(h)
        try:
            import uiautomation as auto
            fc = auto.GetFocusedControl()
            if fc and fc.ControlTypeName in ("EditControl", "ComboBoxControl"):
                winput.press("esc")
                time.sleep(0.05)
                winput.press("esc")
                time.sleep(0.05)
                winput.press("f6")
                time.sleep(0.1)
        except Exception:
            pass

    def key(self, op):
        h = self.require()
        self.scroller.stop()
        self._ensure_page_focus(h)
        combo = KEYS[op]
        winput.press(combo)

    def scroll(self, direction="down", speed="normal", continuous=True):
        h = self.window() or self._any_browser()
        if not h:
            raise RuntimeError("Kaydırılacak tarayıcı penceresi yok")
        if continuous:
            self.scroller.start(h, direction, speed)
        else:
            self.scroller.once(h, direction)

    def stop_scroll(self):
        was = self.scroller.stop()
        if self.scroller.saved_cursor:
            winput.move(*self.scroller.saved_cursor)
            self.scroller.saved_cursor = None
        return was

    def _any_browser(self):
        w = web.browser_windows()
        return w[0][0] if w else None

    def _links(self, h, max_items=120, deadline=4.0):
        import uiautomation as auto
        out = []
        with _uia_lock:
            auto.SetGlobalSearchTimeout(1)
            root = auto.ControlFromHandle(h)
            if not root:
                return out
            t0 = time.time()
            for c, depth in auto.WalkControl(root, includeTop=False, maxDepth=40):
                if time.time() - t0 > deadline:
                    break
                try:
                    if c.ControlTypeName != "HyperlinkControl":
                        continue
                    name = c.Name or ""
                    if len(name) < 4:
                        continue
                    r = c.BoundingRectangle
                    if r.width() <= 0 or r.height() <= 0:
                        continue
                    out.append((name, c, r))
                    if len(out) >= max_items:
                        break
                except Exception:
                    continue
        return out

    @staticmethod
    def _clean(name):
        n = NOISE.sub(" ", name)
        return re.sub(r"\s+", " ", n).strip()

    def visible_titles(self, limit=12):
        h = self.require()
        seen, titles = set(), []
        for name, c, r in self._links(h):
            t = self._clean(name)
            k = norm(t)
            if len(k) < 8 or k in seen or k.startswith(("youtube", "ana sayfa", "home", "shorts", "abonelik")):
                continue
            seen.add(k)
            titles.append(t)
            if len(titles) >= limit:
                break
        self.last_list = titles
        return titles

    def play(self, title):
        h = self.require()
        self.scroller.stop()
        best = self._match(h, title)
        if not best:
            web.navigate(h, web.youtube_search_url(title))
            time.sleep(2.5)
            best = self._match(h, title, relaxed=True)
        if not best:
            raise RuntimeError(f"\"{title}\" adlı videoyu sayfada bulamadım")
        sc, name, ctrl, rect = best
        winput.focus(h)
        cx, cy = rect.xcenter(), rect.ycenter()
        old = winput.cursor()
        winput.click(cx, cy)
        time.sleep(0.05)
        winput.move(*old)
        return self._clean(name)

    def _match(self, h, title, relaxed=False):
        q = norm(title)
        best = None
        ordinal = _ordinal(q)
        links = self._links(h)
        if ordinal is not None:
            titles = []
            for name, c, r in links:
                if "/watch" in _href(c) or (len(self._clean(name)) > 12 and not relaxed):
                    titles.append((name, c, r))
            if 0 <= ordinal < len(titles):
                n, c, r = titles[ordinal]
                return (1.0, n, c, r)
        for name, c, r in links:
            clean = norm(self._clean(name))
            if not clean:
                continue
            sc = name_score(title, clean[: max(len(q) + 25, 40)])
            if q and q in clean:
                sc = max(sc, 0.9 + 0.1 * len(q) / max(len(clean), 1))
            words = [w for w in q.split() if len(w) > 2]
            if words:
                hit = sum(1 for w in words if w in clean) / len(words)
                sc = max(sc, 0.5 + 0.45 * hit if hit >= 0.6 else sc)
            if best is None or sc > best[0]:
                best = (sc, name, c, r)
        if best and best[0] >= (0.55 if relaxed else 0.66):
            return best
        if relaxed:
            for name, c, r in links:
                if "/watch" in _href(c):
                    return (0.5, name, c, r)
        return None


def _href(c):
    try:
        return c.GetLegacyIAccessiblePattern().Value or ""
    except Exception:
        return ""


ORD = {"ilk": 0, "birinci": 0, "ikinci": 1, "ucuncu": 2, "dorduncu": 3, "besinci": 4, "altinci": 5,
       "first": 0, "second": 1, "third": 2}


def _ordinal(q):
    words = q.split()
    if len(words) <= 3:
        for w in words:
            if w in ORD:
                return ORD[w]
        m = re.fullmatch(r"(\d+)\s*(nci|inci|uncu|nc|\.)?.*", q)
        if m and len(words) <= 2:
            return int(m.group(1)) - 1
    return None
