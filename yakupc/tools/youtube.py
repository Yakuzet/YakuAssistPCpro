import logging
import re
import threading
import time

from ..textmatch import name_score, norm, ratio
from . import web, winput

log = logging.getLogger("yakupc.youtube")

KEYS = {
    "fullscreen": "f", "exit_fullscreen": "esc", "theater": "t", "exit_theater": "t", "pause": "k", "resume": "k", "toggle": "k",
    "mute": "m", "unmute": "m", "next": "shift+n", "previous": "shift+p", "forward": "l", "back": "j",
    "captions": "c", "faster": "shift+.", "slower": "shift+,", "miniplayer": "i",
}
NOISE = re.compile(r"\b(\d+[\.,]?\d*\s*(b|bin|mn|milyon|k|m)?\s*(görüntüleme|izlenme|views?)|\d+\s*(saniye|dakika|saat|gün|hafta|ay|yıl)\s*önce|\d+\s*(seconds?|minutes?|hours?|days?|weeks?|months?|years?)\s*ago)\b", re.I)

DURATION = re.compile(r"(\s*,?\s*\d+\s*(hours?|minutes?|seconds?|saat|dakika|saniye))+\s*$", re.I)

_uia_lock = threading.Lock()


def _is_yt(title):
    t = title.lower()
    return "youtube" in t and "youtube music" not in t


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
                if h == self.hwnd and _is_yt(title):
                    return h
        for h, _, title in wins:
            if _is_yt(title):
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
            w = web.wait_window(lambda w: _is_yt(w[2]), timeout=15)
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
        already = self._already(h, op)
        if already:
            return already
        self._ensure_page_focus(h)
        winput.press(KEYS[op])
        return None

    def _already(self, h, op):
        if op == "fullscreen" and winput.is_fullscreen(h):
            return "zaten tam ekran"
        if op == "exit_fullscreen" and not winput.is_fullscreen(h):
            return "zaten tam ekran değil"
        if op in ("pause", "resume", "theater", "exit_theater"):
            st = self.player_state(h)
            if op == "pause" and st.get("playing") is False:
                return "zaten duraklatılmış"
            if op == "resume" and st.get("playing") is True:
                return "zaten oynatılıyor"
            if op == "theater" and st.get("theater") is True:
                return "zaten sinema modunda"
            if op == "exit_theater" and st.get("theater") is False:
                return "zaten normal görünümde"
        return None

    def player_state(self, h):
        import uiautomation as auto
        st = {}
        seek = None
        try:
            with _uia_lock:
                root = auto.ControlFromHandle(h)
                t0 = time.time()
                for c, depth in auto.WalkControl(root, includeTop=False, maxDepth=40):
                    if time.time() - t0 > 3:
                        break
                    t = c.ControlTypeName
                    if t == "ButtonControl":
                        n = (c.Name or "").strip()
                        if n.endswith("(k)"):
                            st["playing"] = not re.match(r"(play|oynat)", n, re.I)
                    elif t == "SliderControl" and seek is None:
                        n = (c.Name or "").lower()
                        if "seek" in n or "arama" in n or "ilerleme" in n:
                            seek = c.BoundingRectangle
            if seek is not None and not winput.is_fullscreen(h):
                import win32gui
                wl, wt, wr, wb = win32gui.GetWindowRect(h)
                mid = (wl + wr) / 2
                tops = [r.top for _, _, r in self._videos(h, visible_only=False) if r.left > mid and r.height() > 20]
                if tops:
                    st["theater"] = min(tops) > seek.bottom
        except Exception as e:
            log.debug("player state failed: %s", e)
        return st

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

    def _videos(self, h, visible_only=True):
        try:
            import win32gui
            wl, wt, wr, wb = win32gui.GetWindowRect(h)
        except Exception:
            wl = wt = wr = wb = None
        out = []
        for name, c, r in self._links(h, max_items=400, deadline=5.0):
            href = _href(c)
            if "/watch" not in href and "/shorts/" not in href:
                continue
            if visible_only and wl is not None and not (r.top >= wt + 60 and r.bottom <= wb and r.left >= wl and r.right <= wr):
                continue
            out.append((name, c, r))
        return out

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
        n = DURATION.sub("", n)
        return re.sub(r"\s+", " ", n).strip()

    def visible_titles(self, limit=12):
        h = self.require()
        seen, titles = set(), []
        for name, c, r in self._videos(h):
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

    def play(self, title, browser=None):
        h = self.window(browser)
        if not h and _ordinal(norm(title)) is None:
            self.open(title, browser)
            h = self.require()
            best = self._wait_match(h, title, 12)
        else:
            h = h or self.require()
            self.scroller.stop()
            best = self._match(h, title)
            if not best:
                web.navigate(h, web.youtube_search_url(title))
                best = self._wait_match(h, title, 8)
        if not best:
            raise RuntimeError(f"\"{title}\" adlı videoyu sayfada bulamadım")
        sc, name, ctrl, rect = best
        if not self._invoke(ctrl):
            winput.focus(h)
            old = winput.cursor()
            winput.click(rect.xcenter(), rect.ycenter())
            time.sleep(0.05)
            winput.move(*old)
        return self._clean(name)

    def _wait_match(self, h, title, timeout):
        time.sleep(1.5)
        end = time.time() + timeout
        ready = 0
        while True:
            best = self._match(h, title, relaxed=True)
            if best:
                return best
            first = self._match(h, "ilk")
            ready += bool(first)
            if ready >= 2 or time.time() > end:
                return first
            time.sleep(0.8)

    @staticmethod
    def _invoke(ctrl):
        with _uia_lock:
            try:
                ctrl.GetLegacyIAccessiblePattern().DoDefaultAction()
                return True
            except Exception:
                pass
            try:
                ctrl.GetInvokePattern().Invoke()
                return True
            except Exception:
                return False

    def _match(self, h, title, relaxed=False):
        q = norm(title)
        ordinal = _ordinal(q)
        if ordinal is not None:
            vis = _dedupe(self._videos(h, visible_only=True), self._clean)
            vis.sort(key=lambda x: (round(x[2].top / 40), x[2].left))
            if 0 <= ordinal < len(vis):
                n, c, r = vis[ordinal]
                return (1.0, n, c, r)
            return None
        best = None
        for name, c, r in _dedupe(self._videos(h, visible_only=False), self._clean):
            clean = norm(self._clean(name))
            if not clean:
                continue
            sc = name_score(title, clean[: max(len(q) + 25, 40)])
            if q and q in clean:
                sc = max(sc, 0.9 + 0.1 * len(q) / max(len(clean), 1))
            words = [w for w in q.split() if len(w) > 2]
            if words:
                hit = sum(1 for w in words if w in clean) / len(words)
                if hit >= 0.6:
                    sc = max(sc, 0.5 + 0.45 * hit)
            if best is None or sc > best[0]:
                best = (sc, name, c, r)
        if best and best[0] >= (0.55 if relaxed else 0.66):
            return best
        return None


def _dedupe(items, clean):
    seen, out = set(), []
    for name, c, r in items:
        k = norm(clean(name))
        if len(k) < 4 or k in seen:
            continue
        seen.add(k)
        out.append((name, c, r))
    return out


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
