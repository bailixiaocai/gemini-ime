"""Python bridge to native GeminiTSF.dll shared memory and Windows registration."""

import ctypes
import os
import threading
import time
import winreg
from ctypes import wintypes
from typing import Callable, Optional

from config import BASE_DIR, IS_FROZEN, resolve_resource_path

TSF_CLSID = "{7E4A6F10-9B2C-4D8E-A135-6C2B90F1E842}"
TSF_SHARED_MEM = "Local\\GeminiIME_TSF_State"
TSF_CHANGED_EVENT = "Local\\GeminiIME_TSF_Changed"
GEMINI_REG_PATH = r"Software\GeminiIME"

PAGE_READWRITE = 0x04
FILE_MAP_ALL_ACCESS = 0x000F001F
WAIT_OBJECT_0 = 0x00000000

kernel32 = ctypes.windll.kernel32
shell32 = ctypes.windll.shell32

kernel32.CreateFileMappingW.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.LPCWSTR,
]
kernel32.CreateFileMappingW.restype = wintypes.HANDLE
kernel32.MapViewOfFile.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_size_t,
]
kernel32.MapViewOfFile.restype = ctypes.c_void_p
kernel32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
kernel32.UnmapViewOfFile.restype = wintypes.BOOL
kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL


class _TSFSharedState(ctypes.Structure):
    _fields_ = [
        ("active", ctypes.c_long),
        ("active_pid", wintypes.DWORD),
        ("seq", ctypes.c_long),
    ]


def is_tsf_registered() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, f"CLSID\\{TSF_CLSID}", 0, winreg.KEY_READ):
            return True
    except OSError:
        return False


def write_exe_path_registry() -> None:
    """Record GeminiIME.exe path in HKCU so GeminiTSF.dll can auto-launch it on Win+Space."""
    if IS_FROZEN:
        target = os.path.abspath(os.sys.executable)
    else:
        exe_candidate = os.path.join(BASE_DIR, "dist", "GeminiIME", "GeminiIME.exe")
        if not os.path.exists(exe_candidate):
            return
        target = os.path.abspath(exe_candidate)
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, GEMINI_REG_PATH, 0, winreg.KEY_WRITE) as key:
            winreg.SetValueEx(key, "ExePath", 0, winreg.REG_SZ, target)
    except OSError:
        pass


def get_tsf_dll_path() -> str:
    return resolve_resource_path(os.path.join("assets", "tsf", "GeminiTSF.dll"))


def query_initial_tsf_active() -> bool:
    """Query Windows TSF directly on startup to check whether Gemini is the active keyboard."""
    if not is_tsf_registered():
        return True
    dll_path = get_tsf_dll_path()
    if not os.path.exists(dll_path):
        return True
    try:
        dll = ctypes.WinDLL(dll_path)
        fn = dll.IsGeminiProfileActive
        fn.restype = wintypes.BOOL
        return bool(fn())
    except Exception:
        return True


def run_tsf_installer(uninstall: bool = False) -> bool:
    """Launch elevated UAC script/regsvr32 to register or unregister GeminiTSF.dll."""
    write_exe_path_registry()
    script_name = "卸载Gemini输入法.bat" if uninstall else "安装Gemini输入法.bat"
    candidates = [
        os.path.join(BASE_DIR, script_name),
        resolve_resource_path(script_name),
    ]
    for script in candidates:
        if os.path.exists(script):
            rc = shell32.ShellExecuteW(None, "runas", script, None, os.path.dirname(script), 1)
            return int(rc) > 32

    dll_path = get_tsf_dll_path()
    if not os.path.exists(dll_path):
        return False
    args = f'/u /s "{dll_path}"' if uninstall else f'/s "{dll_path}"'
    rc = shell32.ShellExecuteW(None, "runas", "regsvr32.exe", args, os.path.dirname(dll_path), 1)
    return int(rc) > 32


class TSFBridge:
    """Watches GeminiTSF shared memory for Win+Space activation/deactivation events."""

    def __init__(self, on_active_changed: Callable[[bool], None]) -> None:
        self.on_active_changed = on_active_changed
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._hmap = None
        self._ptr = None
        self._hevt = None
        self._last_active: Optional[bool] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._hmap = kernel32.CreateFileMappingW(
            wintypes.HANDLE(-1),
            None,
            PAGE_READWRITE,
            0,
            ctypes.sizeof(_TSFSharedState),
            TSF_SHARED_MEM,
        )
        if self._hmap:
            self._ptr = kernel32.MapViewOfFile(
                self._hmap, FILE_MAP_ALL_ACCESS, 0, 0, ctypes.sizeof(_TSFSharedState)
            )
        self._hevt = kernel32.CreateEventW(None, False, False, TSF_CHANGED_EVENT)
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._hevt:
            kernel32.SetEvent(self._hevt)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        if self._ptr:
            kernel32.UnmapViewOfFile(self._ptr)
            self._ptr = None
        if self._hmap:
            kernel32.CloseHandle(self._hmap)
            self._hmap = None
        if self._hevt:
            kernel32.CloseHandle(self._hevt)
            self._hevt = None

    def _read_state(self) -> tuple[int, int]:
        if not self._ptr:
            return 1, 0
        st = _TSFSharedState.from_address(self._ptr)
        return int(st.active), int(st.seq)

    def _loop(self) -> None:
        while not self._stop.is_set():
            if self._hevt:
                kernel32.WaitForSingleObject(self._hevt, 250)
            else:
                time.sleep(0.25)
            if self._stop.is_set():
                break

            active, seq = self._read_state()
            if seq <= 0:
                continue

            desired = bool(active)
            if not desired and self._last_active is True:
                # Brief debounce so cross-window focus switch doesn't flicker sleep
                time.sleep(0.08)
                if self._stop.is_set():
                    break
                active2, _ = self._read_state()
                desired = bool(active2)

            if desired != self._last_active:
                self._last_active = desired
                try:
                    self.on_active_changed(desired)
                except Exception:
                    pass
