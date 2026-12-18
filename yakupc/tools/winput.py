import ctypes
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x1, 0x2, 0x4
MOUSEEVENTF_WHEEL, MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP, MOUSEEVENTF_MOVE, MOUSEEVENTF_ABSOLUTE = 0x800, 0x2, 0x4, 0x1, 0x8000
ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)

VK = {
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "lwin": 0x5B,
    "enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B, "tab": 0x09, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "f5": 0x74, "f11": 0x7A, "f4": 0x73,
    "volume_up": 0xAF, "volume_down": 0xAE, "volume_mute": 0xAD, "media_play": 0xB3,
    "media_next": 0xB0, "media_prev": 0xB1, "media_stop": 0xB2, ".": 0xBE, ",": 0xBC,
}
EXTENDED = {0x26, 0x28, 0x25, 0x27, 0x24, 0x23, 0x21, 0x22, 0x2E, 0x5B, 0xAF, 0xAE, 0xAD, 0xB3, 0xB0, 0xB1, 0xB2}


def _send(*inputs):
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def _key(vk, up=False):
    flags = (KEYEVENTF_KEYUP if up else 0) | (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED else 0)
    return INPUT(INPUT_KEYBOARD, _U(ki=KEYBDINPUT(vk, 0, flags, 0, 0)))


def _vk(name: str) -> int:
    n = name.lower()
    if n in VK:
        return VK[n]
    if len(n) == 1:
        r = user32.VkKeyScanW(ord(n))
        if r != -1:
            return r & 0xFF
    raise ValueError(f"unknown key {name}")


def press(combo: str):
    keys = [_vk(k) for k in combo.split("+")]
    _send(*[_key(k) for k in keys])
    time.sleep(0.02)
    _send(*[_key(k, True) for k in reversed(keys)])


def tap(name: str, times: int = 1, delay: float = 0.03):
    for _ in range(times):
        press(name)
        time.sleep(delay)


def type_text(text: str, delay: float = 0.004):
    for ch in text:
        code = ord(ch)
        if ch == "\n":
            press("enter")
            continue
        _send(INPUT(INPUT_KEYBOARD, _U(ki=KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, 0))),
              INPUT(INPUT_KEYBOARD, _U(ki=KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0))))
        if delay:
            time.sleep(delay)


def wheel(delta: int):
    _send(INPUT(INPUT_MOUSE, _U(mi=MOUSEINPUT(0, 0, ctypes.c_uint32(delta).value, MOUSEEVENTF_WHEEL, 0, 0))))


def move(x: int, y: int):
    user32.SetCursorPos(int(x), int(y))


def click(x: int = None, y: int = None):
    if x is not None:
        move(x, y)
        time.sleep(0.03)
    _send(INPUT(INPUT_MOUSE, _U(mi=MOUSEINPUT(0, 0, 0, MOUSEEVENTF_LEFTDOWN, 0, 0))))
    _send(INPUT(INPUT_MOUSE, _U(mi=MOUSEINPUT(0, 0, 0, MOUSEEVENTF_LEFTUP, 0, 0))))


def cursor():
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def foreground():
    return user32.GetForegroundWindow()


def window_rect(hwnd):
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def window_title(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def window_class(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def window_pid(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def focus(hwnd) -> bool:
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    if user32.GetForegroundWindow() == hwnd:
        return True
    fg = user32.GetForegroundWindow()
    me = kernel32.GetCurrentThreadId()
    other = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    attached = bool(other and other != me and user32.AttachThreadInput(other, me, True))
    try:
        user32.SetForegroundWindow(hwnd)
        user32.BringWindowToTop(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(other, me, False)
    if user32.GetForegroundWindow() != hwnd:
        user32.keybd_event(0x87, 0, 0, 0)
        user32.keybd_event(0x87, 0, 2, 0)
        user32.SetForegroundWindow(hwnd)
    time.sleep(0.12)
    return user32.GetForegroundWindow() == hwnd


def top_windows():
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if user32.IsWindowVisible(h) and user32.GetWindowTextLengthW(h) > 0:
            out.append(h)
        return True

    user32.EnumWindows(cb, 0)
    return out


def is_fullscreen(hwnd) -> bool:
    if not hwnd:
        return False
    cls = window_class(hwnd)
    if cls in ("Progman", "WorkerW", "Shell_TrayWnd"):
        return False
    l, t, r, b = window_rect(hwnd)
    mon = user32.MonitorFromWindow(hwnd, 2)

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    m = mi.rcMonitor
    return l <= m.left and t <= m.top and r >= m.right and b >= m.bottom


class NotFocused(Exception):
    pass


class Keys:
    def __init__(self, hwnd):
        self.hwnd = hwnd

    def check(self):
        if user32.GetForegroundWindow() != self.hwnd and not focus(self.hwnd):
            raise NotFocused()

    def press(self, combo):
        self.check()
        press(combo)

    def tap(self, name, times=1, delay=0.03):
        for _ in range(times):
            self.check()
            press(name)
            time.sleep(delay)

    def type(self, text, delay=0.004):
        for chunk in [text[i:i + 8] for i in range(0, len(text), 8)]:
            self.check()
            type_text(chunk, delay=delay)
