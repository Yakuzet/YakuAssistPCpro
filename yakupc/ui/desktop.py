import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)

HWND_TOP, HWND_BOTTOM, HWND_TOPMOST, HWND_NOTOPMOST = 0, 1, -1, -2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x1, 0x2, 0x10, 0x40
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW, WS_EX_NOACTIVATE, WS_EX_TOPMOST = 0x80, 0x40000, 0x08000000, 0x8
EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_MINIMIZEEND = 0x0003, 0x0017
WINEVENT_OUTOFCONTEXT = 0
GW_HWNDPREV = 3

WinEventProc = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG,
                                  wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
user32.SetWinEventHook.restype = wintypes.HANDLE
user32.SetWinEventHook.argtypes = [wintypes.UINT, wintypes.UINT, wintypes.HMODULE, WinEventProc,
                                   wintypes.DWORD, wintypes.DWORD, wintypes.UINT]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]

DESKTOP_CLASSES = {"Progman", "WorkerW"}


def _cls(hwnd):
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, buf, 64)
    return buf.value


def is_desktop(hwnd) -> bool:
    return bool(hwnd) and _cls(hwnd) in DESKTOP_CLASSES


def make_tool(hwnd, no_activate=True):
    ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    ex = (ex | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
    if no_activate:
        ex |= WS_EX_NOACTIVATE
    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex)


def _pos(hwnd, after):
    user32.SetWindowPos(hwnd, ctypes.c_void_p(after) if isinstance(after, int) else after, 0, 0, 0, 0,
                        SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)


def above_desktop(hwnd):
    _pos(hwnd, HWND_NOTOPMOST)
    shell = user32.GetShellWindow()
    prev = user32.GetWindow(shell, GW_HWNDPREV) if shell else 0
    if prev and prev != hwnd:
        user32.SetWindowPos(hwnd, prev, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
    elif not prev:
        _pos(hwnd, HWND_BOTTOM)


def to_top(hwnd, topmost=False):
    _pos(hwnd, HWND_TOPMOST if topmost else HWND_TOP)


def clear_topmost(hwnd):
    _pos(hwnd, HWND_NOTOPMOST)


class DesktopPin:
    def __init__(self, get_hwnds, is_raised):
        self.get_hwnds = get_hwnds
        self.is_raised = is_raised
        self._proc = WinEventProc(self._on_event)
        self.hook = user32.SetWinEventHook(EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND, None, self._proc, 0, 0,
                                           WINEVENT_OUTOFCONTEXT)
        self.desktop_front = False

    def _on_event(self, hook, event, hwnd, id_obj, id_child, thread, ms):
        try:
            self.update(hwnd)
        except Exception:
            pass

    def update(self, fg=None):
        fg = fg or user32.GetForegroundWindow()
        mine = set(self.get_hwnds())
        if fg in mine:
            return
        if self.is_raised():
            return
        if is_desktop(fg):
            self.desktop_front = True
            for h in mine:
                to_top(h)
        else:
            self.desktop_front = False
            for h in mine:
                above_desktop(h)

    def close(self):
        if self.hook:
            user32.UnhookWinEvent(self.hook)
            self.hook = None
