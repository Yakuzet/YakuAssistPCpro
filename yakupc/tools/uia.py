import re
import threading
import time

from . import winput

lock = threading.RLock()


def _auto():
    import uiautomation as auto
    auto.SetGlobalSearchTimeout(1)
    return auto


def root(h):
    return _auto().ControlFromHandle(h)


def walk(scope, deadline=4.0, depth=45):
    auto = _auto()
    t0 = time.time()
    with lock:
        for c, _ in auto.WalkControl(scope, includeTop=False, maxDepth=depth):
            if time.time() - t0 > deadline:
                return
            yield c


def find_all(scope, types, pattern=None, deadline=4.0, depth=45, limit=None):
    rx = re.compile(pattern, re.I) if pattern else None
    out = []
    for c in walk(scope, deadline, depth):
        try:
            if c.ControlTypeName in types and (rx is None or rx.search((c.Name or "").strip())):
                out.append(c)
                if limit and len(out) >= limit:
                    break
        except Exception:
            continue
    return out


def find(scope, types, pattern=None, deadline=4.0, depth=45):
    found = find_all(scope, types, pattern, deadline, depth, limit=1)
    return found[0] if found else None


def wait_find(scope_fn, types, pattern=None, timeout=5.0, deadline=2.5):
    t0 = time.time()
    while time.time() - t0 < timeout:
        c = find(scope_fn(), types, pattern, deadline)
        if c:
            return c
        time.sleep(0.4)
    return None


def href(c):
    try:
        return c.GetLegacyIAccessiblePattern().Value or ""
    except Exception:
        return ""


def value(c):
    for fn in (lambda: c.GetValuePattern().Value, lambda: c.GetLegacyIAccessiblePattern().Value):
        try:
            v = fn()
            if v is not None:
                return v
        except Exception:
            continue
    return None


def click(c):
    r = c.BoundingRectangle
    if r.width() <= 0 or r.height() <= 0:
        return False
    old = winput.cursor()
    winput.click(r.xcenter(), r.ycenter())
    winput.move(*old)
    return True


def invoke(c):
    with lock:
        for fn in (lambda: c.GetInvokePattern().Invoke(), lambda: c.GetLegacyIAccessiblePattern().DoDefaultAction(),
                   lambda: c.GetSelectionItemPattern().Select()):
            try:
                fn()
                return True
            except Exception:
                continue
    try:
        return click(c)
    except Exception:
        return False


def focus(c):
    with lock:
        try:
            c.SetFocus()
            return True
        except Exception:
            pass
    try:
        return click(c)
    except Exception:
        return False
