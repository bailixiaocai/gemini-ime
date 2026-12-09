"""Background pure-Win32 context watcher (password detection, active app, caret rect)."""

import ctypes
import os
import threading
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable, Optional

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
GWL_STYLE = -16
ES_PASSWORD = 0x0020
EM_GETPASSWORDCHAR = 0x00D2
SMTO_ABORTIFHUNG = 0x0002


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]
user32.GetGUIThreadInfo.restype = wintypes.BOOL
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.ClientToScreen.restype = wintypes.BOOL
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
    wintypes.UINT,
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_size_t),
]
user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL


def get_foreground_process_name() -> str:
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return ""
    hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not hproc:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
    finally:
        kernel32.CloseHandle(hproc)
    return ""


@dataclass
class ContextState:
    process_name: str = ""
    is_password: bool = False
    is_ignored: bool = False
    caret_rect: Optional[tuple[int, int, int, int]] = None  # (left, top, right, bottom)
    fg_hwnd: int = 0


class ContextWatcher:
    """Polls active Win32 window, password style, and caret position in a safe worker thread."""

    def __init__(
        self,
        get_ignored_apps: Callable[[], set[str]],
        on_context_update: Optional[Callable[[ContextState], None]] = None,
        on_window_switched: Optional[Callable[[], None]] = None,
    ) -> None:
        self.get_ignored_apps = get_ignored_apps
        self.on_context_update = on_context_update
        self.on_window_switched = on_window_switched
        self.state = ContextState()
        self._lock = threading.Lock()
        self._wake_event = threading.Event()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._own_pid = os.getpid()
        self._last_click: Optional[tuple[int, int, int]] = None  # (hwnd, x, y)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def request_refresh(self) -> None:
        self._wake_event.set()

    def set_last_click_pos(self, x: int, y: int, fg_hwnd: Optional[int] = None) -> None:
        hwnd = fg_hwnd if fg_hwnd is not None else (user32.GetForegroundWindow() or 0)
        with self._lock:
            self._last_click = (int(hwnd), int(x), int(y))

    def get_snapshot(self) -> ContextState:
        with self._lock:
            return ContextState(
                process_name=self.state.process_name,
                is_password=self.state.is_password,
                is_ignored=self.state.is_ignored,
                caret_rect=self.state.caret_rect,
                fg_hwnd=self.state.fg_hwnd,
            )

    def _worker(self) -> None:
        last_hwnd = 0
        while not self._stop_event.is_set():
            try:
                hwnd = user32.GetForegroundWindow() or 0
                pid = wintypes.DWORD(0)
                if hwnd:
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))

                if pid.value != self._own_pid:
                    if last_hwnd and hwnd != last_hwnd:
                        with self._lock:
                            self._last_click = None
                        if self.on_window_switched:
                            try:
                                self.on_window_switched()
                            except Exception:
                                pass
                    last_hwnd = hwnd

                    proc_name = get_foreground_process_name()
                    ignored = proc_name in self.get_ignored_apps()
                    is_pwd = False
                    caret_rect = None

                    if not ignored:
                        is_pwd, caret_rect = self._inspect_focus(hwnd)

                    new_state = ContextState(
                        process_name=proc_name,
                        is_password=is_pwd,
                        is_ignored=ignored,
                        caret_rect=caret_rect,
                        fg_hwnd=hwnd,
                    )
                    with self._lock:
                        self.state = new_state
                    if self.on_context_update:
                        try:
                            self.on_context_update(new_state)
                        except Exception:
                            pass
            except Exception:
                pass

            self._wake_event.wait(timeout=0.16)
            self._wake_event.clear()

    def _inspect_focus(self, hwnd: int) -> tuple[bool, Optional[tuple[int, int, int, int]]]:
        is_pwd = False
        caret_rect: Optional[tuple[int, int, int, int]] = None
        if not hwnd:
            return is_pwd, caret_rect

        gti = GUITHREADINFO()
        gti.cbSize = ctypes.sizeof(GUITHREADINFO)
        has_gti = False
        try:
            tid = user32.GetWindowThreadProcessId(hwnd, None)
            if tid:
                has_gti = bool(user32.GetGUIThreadInfo(tid, ctypes.byref(gti)))
        except Exception:
            has_gti = False

        # Password field detection via Win32 Edit style & EM_GETPASSWORDCHAR
        focus_hwnd = gti.hwndFocus if has_gti and gti.hwndFocus else hwnd
        try:
            style = user32.GetWindowLongW(focus_hwnd, GWL_STYLE)
            if style & ES_PASSWORD:
                is_pwd = True
            else:
                pwd_char = ctypes.c_size_t(0)
                ok = user32.SendMessageTimeoutW(
                    focus_hwnd,
                    EM_GETPASSWORDCHAR,
                    0,
                    0,
                    SMTO_ABORTIFHUNG,
                    50,
                    ctypes.byref(pwd_char),
                )
                if ok and pwd_char.value != 0:
                    is_pwd = True
        except Exception:
            pass

        # Tier 1: Win32 GetGUIThreadInfo caret rect (Notepad, classic Win32 controls)
        if has_gti and gti.hwndCaret:
            try:
                rc = gti.rcCaret
                if rc.right > rc.left or rc.bottom > rc.top:
                    pt1 = wintypes.POINT(rc.left, rc.top)
                    pt2 = wintypes.POINT(rc.right, rc.bottom)
                    user32.ClientToScreen(gti.hwndCaret, ctypes.byref(pt1))
                    user32.ClientToScreen(gti.hwndCaret, ctypes.byref(pt2))
                    caret_rect = (pt1.x, pt1.y, max(pt2.x, pt1.x + 2), max(pt2.y, pt1.y + 18))
            except Exception:
                pass

        # Tier 2: Last left-click position inside the same foreground window (Chrome/Electron/WeChat)
        if caret_rect is None:
            with self._lock:
                lc = self._last_click
            if lc is not None and lc[0] == hwnd:
                cx, cy = lc[1], lc[2]
                caret_rect = (cx, cy, cx + 2, cy + 22)

        # Tier 3: Focused child control bounding rect if smaller than main window
        if caret_rect is None and has_gti and gti.hwndFocus and gti.hwndFocus != hwnd:
            try:
                fr = wintypes.RECT()
                wr = wintypes.RECT()
                if user32.GetWindowRect(gti.hwndFocus, ctypes.byref(fr)) and user32.GetWindowRect(
                    hwnd, ctypes.byref(wr)
                ):
                    fw = fr.right - fr.left
                    fh = fr.bottom - fr.top
                    ww = wr.right - wr.left
                    wh = wr.bottom - wr.top
                    if 0 < fw <= ww and 0 < fh <= wh and (fw < ww or fh < wh):
                        x = int(fr.left + 12)
                        y = int(min(fr.bottom, fr.top + 28))
                        caret_rect = (x, int(fr.top), x + 2, y)
            except Exception:
                pass

        # Tier 4: Foreground window safe fallback
        if caret_rect is None:
            try:
                wr = wintypes.RECT()
                if user32.GetWindowRect(hwnd, ctypes.byref(wr)) and wr.right > wr.left:
                    cx = int((wr.left + wr.right) // 2 - 140)
                    cy = int(min(wr.bottom - 90, wr.top + 140))
                    caret_rect = (cx, cy, cx + 2, cy + 20)
            except Exception:
                pass

        return is_pwd, caret_rect
