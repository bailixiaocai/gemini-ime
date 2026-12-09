"""Core Windows installer, lossless upgrade, drive discovery, shortcut, and uninstaller logic."""

from __future__ import annotations

import base64
import ctypes
import os
import shutil
import subprocess
import sys
import time
import winreg
import zipfile
from dataclasses import dataclass
from typing import Callable, Optional

from version import APP_EN_NAME, APP_NAME, APP_PUBLISHER, APP_UNINSTALL_KEY, APP_VERSION

GEMINI_REG_PATH = r"Software\GeminiIME"
AUTORUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
UNINSTALL_REG_PATH = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_UNINSTALL_KEY}"
GEMINI_TIP_ID = "0804:{7E4A6F10-9B2C-4D8E-A135-6C2B90F1E842}{8F5B7021-AC3D-4E9F-B246-7D3CA102F953}"

DRIVE_FIXED = 3
MOVEFILE_DELAY_UNTIL_REBOOT = 0x4
ILOT_UNINSTALL = 0x00000001
CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008

ProgressCallback = Optional[Callable[[int, str], None]]


@dataclass
class DriveInfo:
    letter: str
    root: str
    free_gb: float
    total_gb: float


def _emit(cb: ProgressCallback, pct: int, msg: str) -> None:
    if cb is not None:
        cb(max(0, min(100, int(pct))), msg)


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def elevate_self(extra_args: Optional[list[str]] = None) -> bool:
    """Re-launch current script/executable with UAC Administrator elevation."""
    args = list(extra_args if extra_args is not None else sys.argv[1:])
    if getattr(sys, "frozen", False):
        exe = os.path.abspath(sys.executable)
        params = subprocess.list2cmdline(args)
    else:
        exe = os.path.abspath(sys.executable)
        script = os.path.abspath(sys.argv[0])
        params = subprocess.list2cmdline([script, *args])
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
    return int(rc) > 32


def launch_installer_executable(exe_path: str) -> bool:
    """Launch a Setup executable with UAC prompt from inside the IME settings window."""
    if not exe_path or not os.path.exists(exe_path):
        return False
    work_dir = os.path.dirname(os.path.abspath(exe_path))
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", os.path.abspath(exe_path), "", work_dir, 1)
    return int(rc) > 32


def launch_ime_non_elevated(exe_path: str) -> bool:
    """Launch GeminiIME.exe via explorer.exe so it runs in the normal non-elevated user session."""
    if not exe_path or not os.path.exists(exe_path):
        return False
    try:
        subprocess.Popen(["explorer.exe", os.path.abspath(exe_path)])
        return True
    except Exception:
        return False


def detect_dev_repo_dir(base_dir: Optional[str] = None) -> Optional[str]:
    """Return local git repo root only on the developer's machine (contains .git and publish_github.ps1)."""
    candidates: list[str] = []
    if base_dir is not None:
        candidates.append(os.path.abspath(base_dir))
    else:
        if getattr(sys, "frozen", False):
            candidates.append(os.path.dirname(os.path.abspath(sys.executable)))
        pkg_dir = os.path.dirname(os.path.abspath(__file__))
        candidates.append(os.path.dirname(pkg_dir))
    for cand in candidates:
        git_dir = os.path.join(cand, ".git")
        pub_ps1 = os.path.join(cand, "scripts", "publish_github.ps1")
        if os.path.exists(git_dir) and os.path.exists(pub_ps1):
            return os.path.normpath(cand)
    return None


def launch_github_publish(repo_dir: str, version: str, notes: str = "") -> bool:
    """Spawn a visible PowerShell console running scripts/publish_github.ps1 -SkipBuild; auto-close on success."""
    pub_ps1 = os.path.join(os.path.abspath(repo_dir), "scripts", "publish_github.ps1")
    if not os.path.exists(pub_ps1):
        return False
    note_arg = notes.strip() or f"更新至 v{version}"
    ps_cmd = (
        "try { "
        f"& {_ps_quote(pub_ps1)} "
        f"-Version {_ps_quote(version)} "
        f"-Notes {_ps_quote(note_arg)} "
        "-SkipBuild -NoPause; "
        "if ($LASTEXITCODE -ne 0) { throw \"Publish exited with code $LASTEXITCODE\" }; "
        "Write-Host '发布成功，3 秒后自动关闭窗口...' -ForegroundColor Green; "
        "Start-Sleep -Seconds 3 "
        "} catch { "
        "Write-Host $_ -ForegroundColor Red; "
        "Read-Host '发布失败，按回车键关闭窗口' | Out-Null "
        "}"
    )
    encoded = base64.b64encode(ps_cmd.encode("utf-16-le")).decode("ascii")
    try:
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
            cwd=os.path.abspath(repo_dir),
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )
        return True
    except Exception:
        return False


def resolve_installer_resource(rel_path: str) -> str:
    """Resolve resource relative to frozen _MEIPASS, installer script dir, or repo root."""
    candidates: list[str] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(os.path.join(meipass, rel_path))
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(os.path.dirname(os.path.abspath(sys.executable)), rel_path))
    pkg_dir = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.dirname(pkg_dir)
    candidates.append(os.path.join(repo_root, rel_path))
    candidates.append(os.path.join(repo_root, "build", "installer_payload", os.path.basename(rel_path)))
    for c in candidates:
        if os.path.exists(c):
            return c
    return candidates[0]


def list_available_drives() -> list[DriveInfo]:
    """Enumerate local fixed drives (C:, D:, E:, ...) with free/total GB."""
    drives: list[DriveInfo] = []
    try:
        mask = ctypes.windll.kernel32.GetLogicalDrives()
    except Exception:
        mask = 0
    for idx in range(26):
        if not (mask & (1 << idx)):
            continue
        letter = chr(ord("A") + idx)
        root = f"{letter}:\\"
        try:
            dtype = ctypes.windll.kernel32.GetDriveTypeW(root)
            if dtype != DRIVE_FIXED:
                continue
            usage = shutil.disk_usage(root)
            drives.append(
                DriveInfo(
                    letter=letter,
                    root=root,
                    free_gb=round(usage.free / (1024**3), 1),
                    total_gb=round(usage.total / (1024**3), 1),
                )
            )
        except OSError:
            continue
    return drives


def read_installed_info() -> Optional[dict]:
    """Read existing installation location & version from Windows registry if installed."""
    info: dict[str, str] = {}
    for root_hive, subkey in (
        (winreg.HKEY_LOCAL_MACHINE, UNINSTALL_REG_PATH),
        (winreg.HKEY_CURRENT_USER, GEMINI_REG_PATH),
    ):
        try:
            with winreg.OpenKey(root_hive, subkey, 0, winreg.KEY_READ) as key:
                for src_name, dst_name in (
                    ("InstallLocation", "InstallDir"),
                    ("InstallDir", "InstallDir"),
                    ("DisplayVersion", "Version"),
                    ("Version", "Version"),
                    ("ExePath", "ExePath"),
                ):
                    try:
                        val, _ = winreg.QueryValueEx(key, src_name)
                        if val and dst_name not in info:
                            info[dst_name] = str(val).strip()
                    except FileNotFoundError:
                        pass
        except OSError:
            pass

    exe_path = info.get("ExePath", "")
    install_dir = info.get("InstallDir", "")
    if not install_dir and exe_path:
        install_dir = os.path.dirname(exe_path)
    if not exe_path and install_dir:
        exe_path = os.path.join(install_dir, f"{APP_EN_NAME}.exe")

    if install_dir and os.path.exists(exe_path):
        return {
            "InstallDir": os.path.normpath(install_dir),
            "ExePath": os.path.normpath(exe_path),
            "Version": info.get("Version", ""),
        }
    return None


def default_install_dir() -> str:
    """Return existing InstallDir on upgrade, else D:\\GeminiIME when D: exists, else C:\\Program Files\\GeminiIME."""
    existing = read_installed_info()
    if existing and existing.get("InstallDir"):
        return existing["InstallDir"]

    drives = list_available_drives()
    for d in drives:
        if d.letter.upper() == "D" and d.free_gb >= 0.5:
            return r"D:\GeminiIME"
    for d in drives:
        if d.letter.upper() not in ("C",) and d.free_gb >= 0.5:
            return os.path.join(d.root, APP_EN_NAME)
    return os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), APP_EN_NAME)


def resolve_browse_dir(chosen: str) -> str:
    """Normalize a folder-picker selection so selecting a drive or parent folder appends \\GeminiIME."""
    cleaned = os.path.normpath((chosen or "").strip())
    if not cleaned:
        return default_install_dir()
    # Handle drive roots like 'D:' or 'D:\'
    drive, tail = os.path.splitdrive(cleaned)
    if drive and tail in ("", "\\", "/"):
        return os.path.join(drive + "\\", APP_EN_NAME)
    base = os.path.basename(cleaned).lower()
    if base in ("geminiime", "gemini-ime", "gemini智能输入法"):
        return cleaned
    return os.path.join(cleaned, APP_EN_NAME)


def get_user_data_dir() -> str:
    appdata = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(appdata, APP_EN_NAME)


def find_tsf_dll(install_dir: str) -> Optional[str]:
    for rel in (os.path.join("_internal", "assets", "tsf", "GeminiTSF.dll"), os.path.join("assets", "tsf", "GeminiTSF.dll")):
        p = os.path.join(install_dir, rel)
        if os.path.exists(p):
            return p
    return None


def stop_running_ime(exclude_current_pid: bool = False) -> None:
    """Terminate running GeminiIME.exe processes so binaries and TSF DLLs can be replaced."""
    cmd = ["taskkill", "/F"]
    if exclude_current_pid:
        cmd.extend(["/FI", f"PID ne {os.getpid()}"])
    cmd.extend(["/IM", f"{APP_EN_NAME}.exe"])
    try:
        subprocess.run(cmd, capture_output=True, creationflags=CREATE_NO_WINDOW)
    except Exception:
        pass
    time.sleep(0.5)


def _schedule_delete_on_reboot(path: str) -> None:
    try:
        ctypes.windll.kernel32.MoveFileExW(path, None, MOVEFILE_DELAY_UNTIL_REBOOT)
    except Exception:
        pass


def cleanup_stale_old_files(dest_dir: str) -> None:
    """Best-effort removal of leftover .old.* files from earlier hot upgrades."""
    if not os.path.isdir(dest_dir):
        return
    for root, _dirs, files in os.walk(dest_dir):
        for name in files:
            if ".old." in name:
                try:
                    os.remove(os.path.join(root, name))
                except OSError:
                    pass


def safe_extract_payload(
    zip_path: str,
    dest_dir: str,
    progress_cb: ProgressCallback = None,
    start_pct: int = 20,
    end_pct: int = 75,
) -> int:
    """Extract zip payload safely, renaming any OS-locked target file (e.g. loaded DLL) cleanly."""
    if not os.path.exists(zip_path):
        raise FileNotFoundError(f"未找到安装包资源文件: {zip_path}")

    dest_abs = os.path.normpath(os.path.abspath(dest_dir))
    os.makedirs(dest_abs, exist_ok=True)
    cleanup_stale_old_files(dest_abs)

    written = 0
    stamp = str(int(time.time()))
    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = [info for info in zf.infolist() if not info.is_dir()]
        total = max(1, len(infos))
        for idx, info in enumerate(infos):
            rel = info.filename.replace("/", os.sep).lstrip("\\/")
            if not rel:
                continue
            target = os.path.normpath(os.path.join(dest_abs, rel))
            if not target.startswith(dest_abs + os.sep) and target != dest_abs:
                raise ValueError(f"非法压缩路径: {info.filename}")

            os.makedirs(os.path.dirname(target), exist_ok=True)
            data = zf.read(info.filename)
            try:
                with open(target, "wb") as out_f:
                    out_f.write(data)
            except (PermissionError, OSError):
                # Rename locked file (such as GeminiTSF.dll loaded in another process) and schedule cleanup
                if os.path.exists(target):
                    old_path = f"{target}.old.{stamp}"
                    try:
                        os.replace(target, old_path)
                        _schedule_delete_on_reboot(old_path)
                    except OSError:
                        pass
                with open(target, "wb") as out_f:
                    out_f.write(data)

            written += 1
            if idx % 20 == 0 or idx == total - 1:
                pct = start_pct + int(((idx + 1) / total) * (end_pct - start_pct))
                _emit(progress_cb, pct, f"正在写入程序文件 ({idx + 1}/{total})...")
    return written


def _ps_quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def create_shortcut(
    lnk_path: str,
    target_path: str,
    work_dir: str,
    icon_path: str,
    description: str,
    arguments: str = "",
) -> None:
    """Create a Windows .lnk shortcut via PowerShell EncodedCommand (Unicode-safe)."""
    os.makedirs(os.path.dirname(os.path.abspath(lnk_path)), exist_ok=True)
    ps_lines = [
        "$ws = New-Object -ComObject WScript.Shell",
        f"$sc = $ws.CreateShortcut({_ps_quote(os.path.abspath(lnk_path))})",
        f"$sc.TargetPath = {_ps_quote(os.path.abspath(target_path))}",
        f"$sc.WorkingDirectory = {_ps_quote(os.path.abspath(work_dir))}",
        f"$sc.IconLocation = {_ps_quote(os.path.abspath(icon_path))}",
        f"$sc.Description = {_ps_quote(description)}",
    ]
    if arguments:
        ps_lines.append(f"$sc.Arguments = {_ps_quote(arguments)}")
    ps_lines.append("$sc.Save()")
    script = "; ".join(ps_lines)
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    res = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        capture_output=True,
        creationflags=CREATE_NO_WINDOW,
    )
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"创建快捷方式失败: {err}")


def _calc_dir_size_kb(folder: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(folder):
        for fn in files:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    return max(1024, total // 1024)


def _desktop_shortcut_path() -> str:
    return os.path.join(os.path.expanduser("~"), "Desktop", f"{APP_NAME}.lnk")


def _start_menu_dir() -> str:
    prog_data = os.environ.get("ProgramData", r"C:\ProgramData")
    return os.path.join(prog_data, "Microsoft", "Windows", "Start Menu", "Programs", APP_NAME)


def install_application(
    payload_zip: str,
    dest_dir: str,
    register_tsf: bool = True,
    autorun: bool = True,
    start_menu: bool = True,
    desktop_shortcut: bool = False,
    progress_cb: ProgressCallback = None,
) -> dict:
    """Install or losslessly upgrade Gemini IME into dest_dir."""
    dest_abs = os.path.normpath(os.path.abspath(dest_dir))
    exe_path = os.path.join(dest_abs, f"{APP_EN_NAME}.exe")
    old_info = read_installed_info()

    _emit(progress_cb, 5, "正在准备安装环境并停止旧版进程...")
    stop_running_ime(exclude_current_pid=False)

    # If moving installation directory from an earlier path, unregister the old TSF DLL first
    if old_info and old_info.get("InstallDir"):
        old_dir = os.path.normpath(os.path.abspath(old_info["InstallDir"]))
        if old_dir.lower() != dest_abs.lower():
            old_dll = find_tsf_dll(old_dir)
            if old_dll:
                _emit(progress_cb, 12, "正在注销旧目录系统键盘组件...")
                subprocess.run(["regsvr32", "/u", "/s", old_dll], capture_output=True, creationflags=CREATE_NO_WINDOW)

    # Seed %LOCALAPPDATA%\GeminiIME from old install dir's portable data folder if present before replacing
    user_data = get_user_data_dir()
    os.makedirs(user_data, exist_ok=True)
    if old_info and old_info.get("InstallDir"):
        old_data = os.path.join(old_info["InstallDir"], "data")
        for fn in ("user_data.db", "config.json"):
            src_f = os.path.join(old_data, fn)
            dst_f = os.path.join(user_data, fn)
            if os.path.exists(src_f) and not os.path.exists(dst_f):
                try:
                    shutil.copy2(src_f, dst_f)
                except OSError:
                    pass

    _emit(progress_cb, 18, f"正在解压安装到 {dest_abs}...")
    safe_extract_payload(payload_zip, dest_abs, progress_cb=progress_cb, start_pct=20, end_pct=72)

    if not os.path.exists(exe_path):
        raise FileNotFoundError(f"解压完成但未找到主程序: {exe_path}")

    _emit(progress_cb, 76, "正在授予现代应用与系统输入权限...")
    subprocess.run(
        ["icacls", dest_abs, "/grant", "*S-1-15-2-1:(OI)(CI)(RX)", "/T", "/Q"],
        capture_output=True,
        creationflags=CREATE_NO_WINDOW,
    )

    if register_tsf:
        _emit(progress_cb, 82, "正在注册 Windows 系统输入法 (Win+Space 切换)...")
        dll = find_tsf_dll(dest_abs)
        if not dll:
            raise FileNotFoundError("未找到 GeminiTSF.dll，无法注册系统键盘。")
        reg_res = subprocess.run(["regsvr32", "/s", dll], capture_output=True, creationflags=CREATE_NO_WINDOW)
        if reg_res.returncode != 0:
            raise RuntimeError(f"系统输入法组件注册失败 (regsvr32 返回码 {reg_res.returncode})")
        enable_windows_keyboard_tip(True)

    _emit(progress_cb, 88, "正在写入版本信息与系统卸载登记...")
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, GEMINI_REG_PATH, 0, winreg.KEY_WRITE) as key:
        winreg.SetValueEx(key, "InstallDir", 0, winreg.REG_SZ, dest_abs)
        winreg.SetValueEx(key, "ExePath", 0, winreg.REG_SZ, exe_path)
        winreg.SetValueEx(key, "Version", 0, winreg.REG_SZ, APP_VERSION)

    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, AUTORUN_REG_PATH, 0, winreg.KEY_WRITE) as key:
        if autorun:
            winreg.SetValueEx(key, APP_EN_NAME, 0, winreg.REG_SZ, f'"{exe_path}"')
        else:
            try:
                winreg.DeleteValue(key, APP_EN_NAME)
            except FileNotFoundError:
                pass

    ico_path = os.path.join(dest_abs, "_internal", "assets", "gemini.ico")
    if not os.path.exists(ico_path):
        ico_path = exe_path

    size_kb = _calc_dir_size_kb(dest_abs)
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, UNINSTALL_REG_PATH, 0, winreg.KEY_WRITE) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, APP_PUBLISHER)
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, ico_path)
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, dest_abs)
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{exe_path}" --uninstall')
        winreg.SetValueEx(key, "QuietUninstallString", 0, winreg.REG_SZ, f'"{exe_path}" --uninstall --quiet')
        winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, int(size_kb))
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)

    _emit(progress_cb, 94, "正在创建快捷方式...")
    sm_dir = _start_menu_dir()
    if start_menu:
        create_shortcut(
            os.path.join(sm_dir, f"{APP_NAME}.lnk"),
            exe_path,
            dest_abs,
            ico_path,
            "启动 Gemini 智能输入法",
        )
        create_shortcut(
            os.path.join(sm_dir, f"卸载 {APP_NAME}.lnk"),
            exe_path,
            dest_abs,
            ico_path,
            "卸载 Gemini 智能输入法",
            arguments="--uninstall",
        )
    elif os.path.isdir(sm_dir):
        shutil.rmtree(sm_dir, ignore_errors=True)

    desk_lnk = _desktop_shortcut_path()
    if desktop_shortcut:
        create_shortcut(desk_lnk, exe_path, dest_abs, ico_path, "Gemini 智能输入法")
    elif os.path.exists(desk_lnk):
        try:
            os.remove(desk_lnk)
        except OSError:
            pass

    _emit(progress_cb, 100, f"安装完成！已安装到 {dest_abs}")
    return {
        "install_dir": dest_abs,
        "exe_path": exe_path,
        "user_data_dir": user_data,
        "upgraded_from": old_info.get("Version", "") if old_info else "",
    }


def enable_windows_keyboard_tip(enable: bool = True) -> bool:
    """Add or remove Gemini IME in the current user's Windows installed keyboards list (Settings & Win+Space)."""
    ok_dll = False
    try:
        input_dll = ctypes.WinDLL("input.dll")
        fn = input_dll.InstallLayoutOrTip
        fn.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32]
        fn.restype = ctypes.c_int
        ok_dll = bool(fn(GEMINI_TIP_ID, 0 if enable else ILOT_UNINSTALL))
    except Exception:
        ok_dll = False

    if enable:
        ps = (
            "$list = Get-WinUserLanguageList; "
            "$zh = $list | Where-Object { $_.LanguageTag -like 'zh-Hans*' } | Select-Object -First 1; "
            f"if ($zh -and -not ($zh.InputMethodTips -contains '{GEMINI_TIP_ID}')) {{ "
            f"$zh.InputMethodTips.Add('{GEMINI_TIP_ID}'); "
            "Set-WinUserLanguageList $list -Force }"
        )
    else:
        ps = (
            "$list = Get-WinUserLanguageList; "
            "$changed = $false; "
            "foreach ($lang in $list) { "
            f"if ($lang.InputMethodTips -contains '{GEMINI_TIP_ID}') {{ "
            f"[void]$lang.InputMethodTips.Remove('{GEMINI_TIP_ID}'); $changed = $true }} }}; "
            "if ($changed) { Set-WinUserLanguageList $list -Force }"
        )

    ok_ps = False
    try:
        encoded = base64.b64encode(ps.encode("utf-16-le")).decode("ascii")
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
            capture_output=True,
            creationflags=CREATE_NO_WINDOW,
        )
        ok_ps = res.returncode == 0
    except Exception:
        ok_ps = False
    return ok_dll or ok_ps


def _delete_reg_tree(root_hive, subkey: str) -> None:
    try:
        winreg.DeleteKey(root_hive, subkey)
    except OSError:
        pass


def uninstall_application(
    install_dir: str,
    keep_user_data: bool = True,
    progress_cb: ProgressCallback = None,
) -> None:
    """Cleanly unregister TSF, shortcuts, registry entries, and schedule install directory removal."""
    dest_abs = os.path.normpath(os.path.abspath(install_dir)) if install_dir else ""

    _emit(progress_cb, 15, "正在停止输入法服务进程...")
    stop_running_ime(exclude_current_pid=True)

    _emit(progress_cb, 35, "正在从 Windows 输入法列表注销...")
    enable_windows_keyboard_tip(False)
    if dest_abs:
        dll = find_tsf_dll(dest_abs)
        if dll:
            subprocess.run(["regsvr32", "/u", "/s", dll], capture_output=True, creationflags=CREATE_NO_WINDOW)

    _emit(progress_cb, 55, "正在移除开始菜单与桌面快捷方式...")
    sm_dir = _start_menu_dir()
    if os.path.isdir(sm_dir):
        shutil.rmtree(sm_dir, ignore_errors=True)
    desk_lnk = _desktop_shortcut_path()
    if os.path.exists(desk_lnk):
        try:
            os.remove(desk_lnk)
        except OSError:
            pass

    _emit(progress_cb, 75, "正在清理注册表与开机自启配置...")
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTORUN_REG_PATH, 0, winreg.KEY_WRITE) as key:
            winreg.DeleteValue(key, APP_EN_NAME)
    except OSError:
        pass
    _delete_reg_tree(winreg.HKEY_CURRENT_USER, GEMINI_REG_PATH)
    _delete_reg_tree(winreg.HKEY_LOCAL_MACHINE, UNINSTALL_REG_PATH)

    if not keep_user_data:
        _emit(progress_cb, 88, "正在清理本地用户词库与配置文件...")
        shutil.rmtree(get_user_data_dir(), ignore_errors=True)

    _emit(progress_cb, 96, "正在清理程序安装目录...")
    if dest_abs and os.path.isdir(dest_abs):
        # Launch detached cmd to delete the folder after current EXE exits
        cmd_str = f'ping 127.0.0.1 -n 3 >nul & rmdir /s /q "{dest_abs}"'
        try:
            subprocess.Popen(
                ["cmd.exe", "/c", cmd_str],
                creationflags=CREATE_NO_WINDOW | DETACHED_PROCESS,
                cwd=os.environ.get("TEMP", r"C:\Windows\Temp"),
            )
        except Exception:
            pass

    _emit(progress_cb, 100, "已完整卸载 Gemini 智能输入法。")
