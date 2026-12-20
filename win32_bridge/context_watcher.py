"""Background pure-Win32 context watcher (password detection, elevation check, active app, caret rect)."""

import ctypes
import os
import threading
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable, Optional

user32 = ctypes.windll.user32
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TOKEN_INTEGRITY_LEVEL = 25
SECURITY_MANDATORY_MEDIUM_RID = 0x2000
SECURITY_MANDATORY_HIGH_RID = 0x3000
ERROR_ACCESS_DENIED = 5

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


class SID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("Sid", ctypes.c_void_p),
        ("Attributes", wintypes.DWORD),
    ]


class TOKEN_MANDATORY_LABEL(ctypes.Structure):
    _fields_ = [
        ("Label", SID_AND_ATTRIBUTES),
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
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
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

kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.GetLastError.restype = wintypes.DWORD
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

advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
advapi32.OpenProcessToken.restype = wintypes.BOOL
advapi32.GetTokenInformation.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
]
advapi32.GetTokenInformation.restype = wintypes.BOOL
advapi32.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
advapi32.GetSidSubAuthority.argtypes = [ctypes.c_void_p, wintypes.DWORD]
advapi32.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)


def _read_token_integrity_rid(hproc: int) -> Optional[int]:
    """Read Windows Mandatory Integrity Level RID for a process handle, or None on failure."""
    htok = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(hproc, TOKEN_QUERY, ctypes.byref(htok)):
        return None
    try:
        needed = wintypes.DWORD(0)
        advapi32.GetTokenInformation(htok, TOKEN_INTEGRITY_LEVEL, None, 0, ctypes.byref(needed))
        if needed.value == 0:
            return None
        buf = ctypes.create_string_buffer(needed.value)
        if not advapi32.GetTokenInformation(htok, TOKEN_INTEGRITY_LEVEL, buf, needed.value, ctypes.byref(needed)):
            return None
        tml = ctypes.cast(buf, ctypes.POINTER(TOKEN_MANDATORY_LABEL)).contents
        sid = tml.Label.Sid
        if not sid:
            return None
        count_ptr = advapi32.GetSidSubAuthorityCount(sid)
        if not count_ptr or count_ptr.contents.value == 0:
            return None
        sub_ptr = advapi32.GetSidSubAuthority(sid, count_ptr.contents.value - 1)
        if not sub_ptr:
            return None
        return int(sub_ptr.contents.value)
    except Exception:
        return None
    finally:
        kernel32.CloseHandle(htok)


def get_own_integrity_rid() -> int:
    rid = _read_token_integrity_rid(kernel32.GetCurrentProcess())
    return rid if rid is not None else SECURITY_MANDATORY_MEDIUM_RID


def is_pid_higher_privilege(pid: int, own_rid: int) -> bool:
    """Return True if target PID runs at a higher integrity level than own_rid (UIPI blocks SendInput)."""
    if not pid or own_rid >= SECURITY_MANDATORY_HIGH_RID:
        return False
    ctypes.set_last_error(0)
    hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not hproc:
        return ctypes.get_last_error() == ERROR_ACCESS_DENIED
    try:
        ctypes.set_last_error(0)
        target_rid = _read_token_integrity_rid(hproc)
        if target_rid is None:
            return ctypes.get_last_error() == ERROR_ACCESS_DENIED
        return target_rid > own_rid
    finally:
        kernel32.CloseHandle(hproc)


def is_win32_edit_class(class_name: str) -> bool:
    """Return True only for Win32 Edit/RichEdit controls where ES_PASSWORD (0x0020) is valid."""
    cls = (class_name or "").strip().lower()
    if not cls:
        return False
    return (
        cls == "edit"
        or cls.startswith("richedit")
        or ".edit." in cls
        or cls in ("tpasswordedit", "tmedit")
    )


def get_window_class_name(hwnd: int) -> str:
    if not hwnd:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(128)
        n = user32.GetClassNameW(hwnd, buf, len(buf))
        return buf.value[:n] if n > 0 else ""
    except Exception:
        return ""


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
    is_elevated: bool = False
    caret_rect: Optional[tuple[int, int, int, int]] = None  # (left, top, right, bottom)
    caret_is_physical: bool = False
    fg_hwnd: int = 0


class ContextWatcher:
    """Polls active Win32 window, password style, elevation level, and caret position in a safe worker thread."""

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
        self._own_integrity_rid = get_own_integrity_rid()
        self._elevated_pid_cache: dict[int, bool] = {}
        self._last_click: Optional[tuple[int, int, int]] = None  # (hwnd, logical_x, logical_y)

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
                is_elevated=self.state.is_elevated,
                caret_rect=self.state.caret_rect,
                caret_is_physical=self.state.caret_is_physical,
                fg_hwnd=self.state.fg_hwnd,
            )

    def _check_pid_elevated(self, pid: int) -> bool:
        if not pid:
            return False
        cached = self._elevated_pid_cache.get(pid)
        if cached is not None:
            return cached
        res = is_pid_higher_privilege(pid, self._own_integrity_rid)
        if len(self._elevated_pid_cache) >= 128:
            self._elevated_pid_cache.clear()
        self._elevated_pid_cache[pid] = res
        return res

    def _worker(self) -> None:
        last_hwnd = 0
        while not self._stop_event.is_set():
            try:
                hwnd = user32.GetForegroundWindow() or 0
                pid = wintypes.DWORD(0)
                if hwnd:
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))

                if hwnd and pid.value != self._own_pid:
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
                    elevated = self._check_pid_elevated(pid.value)
                    is_pwd = False
                    caret_rect = None
                    caret_is_physical = False

                    if not ignored and not elevated:
                        is_pwd, caret_rect, caret_is_physical = self._inspect_focus(hwnd)

                    new_state = ContextState(
                        process_name=proc_name,
                        is_password=is_pwd,
                        is_ignored=ignored,
                        is_elevated=elevated,
                        caret_rect=caret_rect,
                        caret_is_physical=caret_is_physical,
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

    def _inspect_focus(self, hwnd: int) -> tuple[bool, Optional[tuple[int, int, int, int]], bool]:
        is_pwd = False
        caret_rect: Optional[tuple[int, int, int, int]] = None
        caret_is_physical = False
        if not hwnd:
            return is_pwd, caret_rect, caret_is_physical

        gti = GUITHREADINFO()
        gti.cbSize = ctypes.sizeof(GUITHREADINFO)
        has_gti = False
        try:
            tid = user32.GetWindowThreadProcessId(hwnd, None)
            if tid:
                has_gti = bool(user32.GetGUIThreadInfo(tid, ctypes.byref(gti)))
        except Exception:
            has_gti = False

        # Password field detection strictly on Win32 Edit/RichEdit controls so 0x0020 doesn't misfire on dialogs/combos
        focus_hwnd = gti.hwndFocus if has_gti and gti.hwndFocus else hwnd
        try:
            cls_name = get_window_class_name(focus_hwnd)
            if is_win32_edit_class(cls_name):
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

        fg_rect = wintypes.RECT()
        has_fg_rect = bool(user32.GetWindowRect(hwnd, ctypes.byref(fg_rect))) and (
            fg_rect.right > fg_rect.left and fg_rect.bottom > fg_rect.top
        )

        # Tier 1: Win32 GetGUIThreadInfo caret rect (Notepad, Windows Run dialog, classic Win32 controls)
        if has_gti and gti.hwndCaret:
            try:
                rc = gti.rcCaret
                if rc.right > rc.left or rc.bottom > rc.top:
                    pt1 = wintypes.POINT(rc.left, rc.top)
                    pt2 = wintypes.POINT(rc.right, rc.bottom)
                    if user32.ClientToScreen(gti.hwndCaret, ctypes.byref(pt1)) and user32.ClientToScreen(
                        gti.hwndCaret, ctypes.byref(pt2)
                    ):
                        in_bounds = True
                        if has_fg_rect:
                            margin = 120
                            in_bounds = (
                                (fg_rect.left - margin) <= pt1.x <= (fg_rect.right + margin)
                                and (fg_rect.top - margin) <= pt1.y <= (fg_rect.bottom + margin)
                            )
                        if in_bounds:
                            caret_rect = (pt1.x, pt1.y, max(pt2.x, pt1.x + 2), max(pt2.y, pt1.y + 18))
                            caret_is_physical = True
            except Exception:
                pass

        # Tier 2: Last left-click position inside the same foreground window (Chrome/Electron/WeChat, already Qt logical)
        if caret_rect is None:
            with self._lock:
                lc = self._last_click
            if lc is not None and lc[0] == hwnd:
                cx, cy = lc[1], lc[2]
                caret_rect = (cx, cy, cx + 2, cy + 22)
                caret_is_physical = False

        # Tier 3: Focused child control bounding rect if smaller than main window (Win32 physical pixels)
        if caret_rect is None and has_gti and gti.hwndFocus and gti.hwndFocus != hwnd:
            try:
                fr = wintypes.RECT()
                if user32.GetWindowRect(gti.hwndFocus, ctypes.byref(fr)) and has_fg_rect:
                    fw = fr.right - fr.left
                    fh = fr.bottom - fr.top
                    ww = fg_rect.right - fg_rect.left
                    wh = fg_rect.bottom - fg_rect.top
                    if 0 < fw <= ww and 0 < fh <= wh and (fw < ww or fh < wh):
                        x = int(fr.left + 12)
                        y = int(min(fr.bottom, fr.top + 28))
                        caret_rect = (x, int(fr.top), x + 2, y)
                        caret_is_physical = True
            except Exception:
                pass

        # Tier 4: Foreground window safe fallback (Win32 physical pixels)
        if caret_rect is None and has_fg_rect:
            try:
                cx = int((fg_rect.left + fg_rect.right) // 2 - 140)
                cy = int(min(fg_rect.bottom - 90, fg_rect.top + 140))
                caret_rect = (cx, cy, cx + 2, cy + 20)
                caret_is_physical = True
            except Exception:
                pass

        return is_pwd, caret_rect, caret_is_physical
