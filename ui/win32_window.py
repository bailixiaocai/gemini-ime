"""Win32 non-activating overlay window helpers and DPI coordinate conversion for PyQt6."""

import ctypes
from ctypes import wintypes

from PyQt6.QtGui import QGuiApplication

GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080
WM_MOUSEACTIVATE = 0x0021
MA_NOACTIVATE = 3

HWND_TOPMOST = wintypes.HWND(-1)
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020

MONITOR_DEFAULTTONEAREST = 2
MDT_EFFECTIVE_DPI = 0


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


user32 = ctypes.windll.user32
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongW.restype = ctypes.c_long
user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL
user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
user32.GetMonitorInfoW.restype = wintypes.BOOL

try:
    _shcore = ctypes.windll.shcore
    _shcore.GetDpiForMonitor.argtypes = [
        wintypes.HMONITOR,
        ctypes.c_int,
        ctypes.POINTER(wintypes.UINT),
        ctypes.POINTER(wintypes.UINT),
    ]
    _shcore.GetDpiForMonitor.restype = ctypes.c_long
except Exception:
    _shcore = None


def apply_no_activate_style(hwnd: int) -> None:
    if not hwnd:
        return
    try:
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex_style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        ensure_topmost_no_activate(hwnd, frame_changed=True)
    except Exception:
        pass


def ensure_topmost_no_activate(hwnd: int, frame_changed: bool = False) -> None:
    """Keep overlay above system dialogs (e.g. Windows Run) without stealing input focus."""
    if not hwnd:
        return
    try:
        flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
        if frame_changed:
            flags |= SWP_FRAMECHANGED
        user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags)
    except Exception:
        pass


def physical_rect_to_logical(rect: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """Convert a Win32 physical screen rect (l, t, r, b) into Qt logical screen coordinates."""
    l, t, r, b = rect
    try:
        hmon = user32.MonitorFromPoint(wintypes.POINT(int(l), int(t)), MONITOR_DEFAULTTONEAREST)
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if hmon and user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            ml, mt = mi.rcMonitor.left, mi.rcMonitor.top
            mw = max(1, mi.rcMonitor.right - ml)
            mh = max(1, mi.rcMonitor.bottom - mt)

            scale_x = 1.0
            scale_y = 1.0
            if _shcore is not None:
                dx = wintypes.UINT(96)
                dy = wintypes.UINT(96)
                if _shcore.GetDpiForMonitor(hmon, MDT_EFFECTIVE_DPI, ctypes.byref(dx), ctypes.byref(dy)) == 0:
                    scale_x = max(0.5, dx.value / 96.0)
                    scale_y = max(0.5, dy.value / 96.0)

            screens = QGuiApplication.screens()
            matched_screen = None
            is_primary = bool(mi.dwFlags & 1)
            if is_primary:
                matched_screen = QGuiApplication.primaryScreen()
            if matched_screen is None and screens:
                # Match screen by native physical pixel dimensions & DPI ratio
                best_diff = 1e18
                for scr in screens:
                    sg = scr.geometry()
                    dpr = max(0.5, float(scr.devicePixelRatio()))
                    sw_phys = round(sg.width() * dpr)
                    sh_phys = round(sg.height() * dpr)
                    diff = abs(sw_phys - mw) + abs(sh_phys - mh) + abs(dpr - scale_x) * 100.0
                    if diff < best_diff:
                        best_diff = diff
                        matched_screen = scr
            if matched_screen is not None:
                sg = matched_screen.geometry()
                dpr = max(0.5, float(matched_screen.devicePixelRatio()))
                sx = scale_x if _shcore is not None else dpr
                sy = scale_y if _shcore is not None else dpr
                nl = int(round(sg.left() + (l - ml) / sx))
                nt = int(round(sg.top() + (t - mt) / sy))
                nr = int(round(sg.left() + (r - ml) / sx))
                nb = int(round(sg.top() + (b - mt) / sy))
                return (nl, nt, max(nr, nl + 2), max(nb, nt + 18))

            return (
                int(round(l / scale_x)),
                int(round(t / scale_y)),
                max(int(round(r / scale_x)), int(round(l / scale_x)) + 2),
                max(int(round(b / scale_y)), int(round(t / scale_y)) + 18),
            )
    except Exception:
        pass

    scr = QGuiApplication.primaryScreen()
    dpr = max(0.5, float(scr.devicePixelRatio())) if scr else 1.0
    if abs(dpr - 1.0) < 0.01:
        return rect
    nl = int(round(l / dpr))
    nt = int(round(t / dpr))
    nr = int(round(r / dpr))
    nb = int(round(b / dpr))
    return (nl, nt, max(nr, nl + 2), max(nb, nt + 18))


def handle_no_activate_native_event(event_type, message) -> tuple[bool, int] | None:
    if event_type == b"windows_generic_MSG":
        try:
            msg = ctypes.cast(int(message), ctypes.POINTER(wintypes.MSG)).contents
            if msg.message == WM_MOUSEACTIVATE:
                return True, MA_NOACTIVATE
        except Exception:
            pass
    return None
