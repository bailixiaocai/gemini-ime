"""Low-level Windows keyboard & mouse hooks and Unicode SendInput text injection."""

import ctypes
import queue
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable, Optional

INJECTED_TAG = 0x47454D49  # 'GEMI'

WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_LBUTTONDOWN = 0x0201
WM_RBUTTONDOWN = 0x0204
WM_QUIT = 0x0012

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_CAPITAL = 0x14
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_PRIOR = 0x21
VK_NEXT = 0x22
VK_END = 0x23
VK_HOME = 0x24
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_LWIN = 0x5B
VK_RWIN = 0x5C

VK_NUMPAD0 = 0x60
VK_NUMPAD9 = 0x69
VK_MULTIPLY = 0x6A
VK_ADD = 0x6B
VK_SUBTRACT = 0x6D
VK_DECIMAL = 0x6E
VK_DIVIDE = 0x6F
VK_NUMLOCK = 0x90

VK_OEM_1 = 0xBA       # ;:
VK_OEM_PLUS = 0xBB    # =+
VK_OEM_COMMA = 0xBC   # ,<
VK_OEM_MINUS = 0xBD   # -_
VK_OEM_PERIOD = 0xBE  # .>
VK_OEM_2 = 0xBF       # /?
VK_OEM_3 = 0xC0       # `~
VK_OEM_4 = 0xDB       # [{
VK_OEM_5 = 0xDC       # \|
VK_OEM_6 = 0xDD       # ]}
VK_OEM_7 = 0xDE       # '"

LRESULT = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _anonymous_ = ("_u",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("_u", _INPUT_UNION),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetKeyState.argtypes = [ctypes.c_int]
user32.GetKeyState.restype = ctypes.c_short
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = wintypes.BOOL
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE


_SHIFT_DIGIT_CHAR = {
    0x30: ")", 0x31: "!", 0x32: "@", 0x33: "#", 0x34: "$",
    0x35: "%", 0x36: "^", 0x37: "&", 0x38: "*", 0x39: "(",
}

_OEM_CHAR_MAP = {
    VK_OEM_1: (";", ":"),
    VK_OEM_PLUS: ("=", "+"),
    VK_OEM_COMMA: (",", "<"),
    VK_OEM_MINUS: ("-", "_"),
    VK_OEM_PERIOD: (".", ">"),
    VK_OEM_2: ("/", "?"),
    VK_OEM_3: ("`", "~"),
    VK_OEM_4: ("[", "{"),
    VK_OEM_5: ("\\", "|"),
    VK_OEM_6: ("]", "}"),
    VK_OEM_7: ("'", '"'),
}

_SPECIAL_KEY_NAMES = {
    VK_BACK: "Backspace",
    VK_TAB: "Tab",
    VK_RETURN: "Enter",
    VK_ESCAPE: "Esc",
    VK_SPACE: "Space",
    VK_PRIOR: "PageUp",
    VK_NEXT: "PageDown",
    VK_END: "End",
    VK_HOME: "Home",
    VK_LEFT: "Left",
    VK_UP: "Up",
    VK_RIGHT: "Right",
    VK_DOWN: "Down",
}

_PUNCT_CHARS_CHECK = set(',.?!:;()[]<>\\^_~"\'$`')


def _is_key_down(vk: int) -> bool:
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def is_capslock_on() -> bool:
    """Return True when system CapsLock toggle state is ON."""
    return bool(user32.GetKeyState(VK_CAPITAL) & 1)


def toggle_capslock() -> None:
    """Synthesize a CapsLock key press to toggle system CapsLock cleanly."""
    arr = (INPUT * 2)()
    arr[0].type = INPUT_KEYBOARD
    arr[0].ki = KEYBDINPUT(VK_CAPITAL, 0, 0, 0, INJECTED_TAG)
    arr[1].type = INPUT_KEYBOARD
    arr[1].ki = KEYBDINPUT(VK_CAPITAL, 0, KEYEVENTF_KEYUP, 0, INJECTED_TAG)
    user32.SendInput(2, arr, ctypes.sizeof(INPUT))


_NUMPAD_OPS = {
    VK_MULTIPLY: "*",
    VK_ADD: "+",
    VK_SUBTRACT: "-",
    VK_DECIMAL: ".",
    VK_DIVIDE: "/",
}


def _decode_vk(vk: int, shift: bool, capslock: bool) -> tuple[str, str]:
    """Fast side-effect-free VK -> (key_name, char) mapper."""
    if vk in _SPECIAL_KEY_NAMES:
        return _SPECIAL_KEY_NAMES[vk], ""
    if VK_NUMPAD0 <= vk <= VK_NUMPAD9:
        if bool(user32.GetKeyState(VK_NUMLOCK) & 1):
            return "Numpad", chr(ord("0") + (vk - VK_NUMPAD0))
        return "", ""
    if vk in _NUMPAD_OPS:
        return "Numpad", _NUMPAD_OPS[vk]
    if 0x41 <= vk <= 0x5A:  # A-Z
        base = chr(vk).lower()
        upper = shift ^ capslock
        ch = base.upper() if upper else base
        return base, ch
    if 0x30 <= vk <= 0x39:  # 0-9
        digit = chr(vk)
        if shift:
            sym = _SHIFT_DIGIT_CHAR[vk]
            return sym, sym
        return digit, digit
    if vk in _OEM_CHAR_MAP:
        unshifted, shifted = _OEM_CHAR_MAP[vk]
        ch = shifted if shift else unshifted
        # Use unshifted key_name for '-' and '=' paging keys
        return ch if not shift else ch, ch
    return "", ""


def send_unicode_text(text: str) -> None:
    """Inject arbitrary Unicode text into active window via SendInput without touching clipboard."""
    if not text:
        return
    utf16 = text.encode("utf-16-le")
    code_units = [int.from_bytes(utf16[i : i + 2], "little") for i in range(0, len(utf16), 2)]
    n = len(code_units) * 2
    arr = (INPUT * n)()
    idx = 0
    for unit in code_units:
        arr[idx].type = INPUT_KEYBOARD
        arr[idx].ki = KEYBDINPUT(0, unit, KEYEVENTF_UNICODE, 0, INJECTED_TAG)
        idx += 1
        arr[idx].type = INPUT_KEYBOARD
        arr[idx].ki = KEYBDINPUT(0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, INJECTED_TAG)
        idx += 1
    user32.SendInput(n, arr, ctypes.sizeof(INPUT))


def send_backspaces(count: int) -> None:
    """Inject N Backspace key presses via SendInput."""
    if count <= 0:
        return
    n = count * 2
    arr = (INPUT * n)()
    idx = 0
    for _ in range(count):
        arr[idx].type = INPUT_KEYBOARD
        arr[idx].ki = KEYBDINPUT(VK_BACK, 0, 0, 0, INJECTED_TAG)
        idx += 1
        arr[idx].type = INPUT_KEYBOARD
        arr[idx].ki = KEYBDINPUT(VK_BACK, 0, KEYEVENTF_KEYUP, 0, INJECTED_TAG)
        idx += 1
    user32.SendInput(n, arr, ctypes.sizeof(INPUT))


@dataclass
class HookSnapshot:
    enabled: bool = True
    is_chinese: bool = True
    capslock: bool = False
    cn_punct: bool = True
    full_width: bool = False
    has_composition: bool = False
    en_popup_visible: bool = False
    is_password_field: bool = False
    is_ignored_app: bool = False
    is_elevated_app: bool = False


class KeyboardMouseHook:
    """Background Win32 LL hook thread forwarding lightweight events to main thread queue."""

    def __init__(self, on_wakeup: Optional[Callable[[], None]] = None) -> None:
        self.event_queue: queue.SimpleQueue = queue.SimpleQueue()
        self.on_wakeup = on_wakeup
        self._snapshot = HookSnapshot()
        self._thread: Optional[threading.Thread] = None
        self._thread_id: int = 0
        self._kbd_hook = None
        self._mouse_hook = None
        self._kbd_proc = None
        self._mouse_proc = None
        self._shift_solo = False
        self._shift_down_ts = 0.0
        self._caps_key_down = False
        self._caps_override: Optional[bool] = None
        self._caps_override_ts: float = 0.0
        self._running = False

    def _effective_capslock(self) -> bool:
        if self._caps_override is not None:
            if (time.monotonic() - self._caps_override_ts) < 0.25:
                return self._caps_override
            self._caps_override = None
        return is_capslock_on()

    def update_snapshot(self, snap: HookSnapshot) -> None:
        self._snapshot = snap

    def _emit(self, kind: str, payload=None) -> None:
        self.event_queue.put((kind, payload))
        if self.on_wakeup:
            try:
                self.on_wakeup()
            except Exception:
                pass

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        ready = threading.Event()
        self._thread = threading.Thread(target=self._run_loop, args=(ready,), daemon=True)
        self._thread.start()
        ready.wait(timeout=2.0)

    def stop(self) -> None:
        self._running = False
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None
        self._thread_id = 0

    def _run_loop(self, ready: threading.Event) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()
        self._kbd_proc = HOOKPROC(self._kbd_callback)
        self._mouse_proc = HOOKPROC(self._mouse_callback)
        hmod = kernel32.GetModuleHandleW(None)
        self._kbd_hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kbd_proc, hmod, 0)
        self._mouse_hook = user32.SetWindowsHookExW(WH_MOUSE_LL, self._mouse_proc, hmod, 0)
        ready.set()

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass

        if self._kbd_hook:
            user32.UnhookWindowsHookEx(self._kbd_hook)
            self._kbd_hook = None
        if self._mouse_hook:
            user32.UnhookWindowsHookEx(self._mouse_hook)
            self._mouse_hook = None

    def _mouse_callback(self, nCode: int, wParam: wintypes.WPARAM, lParam: wintypes.LPARAM) -> LRESULT:
        if nCode >= 0 and wParam in (WM_LBUTTONDOWN, WM_RBUTTONDOWN):
            self._shift_solo = False
            ms = ctypes.cast(lParam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
            if ms.dwExtraInfo != INJECTED_TAG:
                self._emit("mouse_down", (ms.pt.x, ms.pt.y))
        return user32.CallNextHookEx(self._mouse_hook, nCode, wParam, lParam)

    def _kbd_callback(self, nCode: int, wParam: wintypes.WPARAM, lParam: wintypes.LPARAM) -> LRESULT:
        if nCode < 0:
            return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

        kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
        if kb.dwExtraInfo == INJECTED_TAG:
            return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

        vk = kb.vkCode
        is_down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)
        is_up = wParam in (WM_KEYUP, WM_SYSKEYUP)
        snap = self._snapshot

        # Track CapsLock press/release to immediately sync uppercase mode & status bar 'A'
        if vk == VK_CAPITAL:
            if is_down:
                self._shift_solo = False
                if not self._caps_key_down:
                    self._caps_key_down = True
                    new_caps = not is_capslock_on()
                    self._caps_override = new_caps
                    self._caps_override_ts = time.monotonic()
                    self._emit("capslock_changed", new_caps)
            elif is_up:
                self._caps_key_down = False
                self._emit("capslock_sync", None)
            return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

        # Track Shift solo tap for Chinese/English toggle
        if vk in (VK_SHIFT, VK_LSHIFT, VK_RSHIFT):
            if is_down:
                if not self._shift_solo and not (_is_key_down(VK_CONTROL) or _is_key_down(VK_MENU)):
                    self._shift_solo = True
                    self._shift_down_ts = time.monotonic()
            elif is_up:
                if self._shift_solo and (time.monotonic() - self._shift_down_ts) < 0.45:
                    self._shift_solo = False
                    if (
                        snap.enabled
                        and not self._effective_capslock()
                        and not snap.is_password_field
                        and not snap.is_ignored_app
                        and not snap.is_elevated_app
                    ):
                        self._emit("toggle_mode", None)
                self._shift_solo = False
            return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

        if is_down:
            self._shift_solo = False
        if not is_down:
            return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

        ctrl = _is_key_down(VK_CONTROL) or _is_key_down(VK_LCONTROL) or _is_key_down(VK_RCONTROL)
        alt = _is_key_down(VK_MENU) or _is_key_down(VK_LMENU) or _is_key_down(VK_RMENU)
        shift = _is_key_down(VK_SHIFT) or _is_key_down(VK_LSHIFT) or _is_key_down(VK_RSHIFT)
        win = _is_key_down(VK_LWIN) or _is_key_down(VK_RWIN)

        if win:
            return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

        # Ctrl+Space global enable/pause toggle (works even when paused)
        if ctrl and not alt and not shift and vk == VK_SPACE:
            self._emit("toggle_enabled", None)
            return 1

        if not snap.enabled or snap.is_password_field or snap.is_ignored_app or snap.is_elevated_app:
            return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

        # Ctrl+. toggles Chinese/English punctuation
        if ctrl and not alt and not shift and vk == VK_OEM_PERIOD:
            self._emit("toggle_punct", None)
            return 1

        # Ctrl+Shift+1..5 forgets memory candidate when popup is shown
        if ctrl and shift and not alt and (0x31 <= vk <= 0x35):
            if snap.has_composition or snap.en_popup_visible:
                self._emit("key", (chr(vk), "", True, False, True))
                return 1
            return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

        # Pass through all other Ctrl combinations
        if ctrl:
            if vk in (0x41, 0x43, 0x56, 0x58, 0x5A, 0x59):  # A/C/V/X/Z/Y
                self._emit("flush_en", None)
            return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

        capslock = self._effective_capslock()
        if capslock:
            # CapsLock ON: pass through directly for native uppercase letters and English half-width punctuation
            return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

        key_name, ch = _decode_vk(vk, shift, capslock)

        if snap.is_chinese:
            if alt:
                return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

            # Letters a-z (if Shift+A..Z and no composition, pass through English uppercase!)
            if 0x41 <= vk <= 0x5A:
                if shift and not snap.has_composition:
                    return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)
                self._emit("key", (key_name, ch, False, False, shift))
                return 1

            # While composing Chinese pinyin, intercept control/selection/paging/numpad/punctuation keys
            if snap.has_composition:
                if key_name == "Numpad" and ch:
                    self._emit("key", ("Numpad", ch, False, False, False))
                    return 1
                if key_name in (
                    "Backspace", "Esc", "Enter", "Space", "Tab",
                    "PageUp", "PageDown", "Up", "Down", "Left", "Right",
                ) or (0x31 <= vk <= 0x39 and not shift) or (key_name in ("-", "=") and not shift):
                    self._emit("key", (key_name, ch, False, False, shift))
                    return 1
                if ch and len(ch) == 1 and 0x21 <= ord(ch) <= 0x7E and not ch.isalnum():
                    self._emit("key", (key_name, ch, False, False, shift))
                    return 1
                return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

            # Not composing: intercept Chinese punctuation, full-width ASCII, or mirror Numpad tail
            if key_name == "Numpad" and ch:
                if snap.full_width:
                    self._emit("key", ("Numpad", ch, False, False, False))
                    return 1
                self._emit("key", ("Numpad", ch, False, False, False))
                return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

            if snap.cn_punct and ch and ch in _PUNCT_CHARS_CHECK:
                self._emit("key", (key_name, ch, False, False, shift))
                return 1

            if snap.full_width and ((ch and len(ch) == 1 and 0x21 <= ord(ch) <= 0x7E) or key_name == "Space"):
                self._emit("key", (key_name, ch, False, False, shift))
                return 1

            if key_name in ("Space", "Enter", "Tab", "Backspace", "Left", "Right", "Up", "Down", "Home", "End") or ch:
                self._emit("key", (key_name, ch, False, False, shift))

            return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

        # English mode
        if alt:
            if snap.en_popup_visible and (0x31 <= vk <= 0x35):
                self._emit("key", (chr(vk), "", False, True, shift))
                return 1
            return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

        if snap.en_popup_visible and key_name in ("Tab", "Esc", "Up", "Down"):
            self._emit("key", (key_name, ch, False, False, shift))
            return 1

        # Mirror character / boundary key without swallowing
        if key_name or ch:
            self._emit("key", (key_name, ch, False, False, shift))
        return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)
