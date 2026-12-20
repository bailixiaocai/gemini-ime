"""Configuration management and Windows startup registration for Gemini IME."""

from __future__ import annotations

import copy
import json
import os
import shutil
import sys
import winreg

IS_FROZEN = bool(getattr(sys, "frozen", False))
BASE_DIR = (
    os.path.dirname(os.path.abspath(sys.executable))
    if IS_FROZEN
    else os.path.dirname(os.path.abspath(__file__))
)
RESOURCE_DIR = getattr(sys, "_MEIPASS", BASE_DIR) if IS_FROZEN else BASE_DIR


def _resolve_writable_data_dir() -> str:
    """Use %LOCALAPPDATA%\\GeminiIME in frozen/installed builds (survives upgrades & drive moves), with safe fallback to BASE_DIR/data."""
    local_dir = os.path.join(BASE_DIR, "data")
    if IS_FROZEN:
        appdata_root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        target_dir = os.path.join(appdata_root, "GeminiIME")
        try:
            os.makedirs(target_dir, exist_ok=True)
            probe = os.path.join(target_dir, ".write_test")
            with open(probe, "w", encoding="utf-8") as f:
                f.write("ok")
            os.remove(probe)
            for fname in ("user_data.db", "config.json"):
                src = os.path.join(local_dir, fname)
                dst = os.path.join(target_dir, fname)
                if os.path.exists(src) and not os.path.exists(dst):
                    try:
                        shutil.copy2(src, dst)
                    except OSError:
                        pass
            return target_dir
        except OSError:
            pass
    return local_dir


DATA_DIR = _resolve_writable_data_dir()
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
USER_DB_PATH = os.path.join(DATA_DIR, "user_data.db")
ERROR_LOG_PATH = os.path.join(DATA_DIR, "error.log")

AUTORUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTORUN_KEY_NAME = "GeminiIME"

VALID_THEMES: tuple[str, ...] = ("dark", "gemini_dark")


def normalize_theme(theme: str | None) -> str:
    """Normalize theme identifier; legacy 'light' or unknown values fall back to 'dark'."""
    if theme in VALID_THEMES:
        return str(theme)
    return "dark"


CURRENT_CONFIG_SCHEMA_VERSION = 2

DEFAULT_CONFIG: dict = {
    "config_schema_version": CURRENT_CONFIG_SCHEMA_VERSION,
    "theme": "dark",  # "dark" (Cosmic Catgirl Dark) | "gemini_dark" (Gemini Zodiac Starlight Dark)
    "layout": "horizontal",  # "horizontal" | "vertical"
    "animation_enabled": True,
    "english_popup_enabled": False,
    "auto_learn_enabled": True,
    "password_heuristic_enabled": True,
    "show_status_bar": True,
    "show_tray_icon": False,
    "status_bar_pos": None,  # [x, y] or None for default bottom-right
    "page_size": 5,
    "cn_punct_default": True,
    "fuzzy_pinyin_enabled": False,
    "numpad_mode": "raw_append",  # "raw_append" | "sogou_commit" | "select"
    "tsf_sync_enabled": True,
    "custom_sprites": {
        "normal": "",
        "excited": "",
        "excited_zodiac": "",
        "english": "",
        "english_zodiac": "",
        "avatar": "",
        "status_bg": "",
        "status_bg_dark": "",
        "status_bg_zodiac": "",
        "cand_portrait": "",
        "cand_portrait_dark": "",
        "cand_portrait_zodiac": "",
        "chibi_peek": "",
        "chibi_peek_zodiac": "",
    },
    "ignored_apps": [
        "keepass.exe",
        "keepassxc.exe",
        "1password.exe",
        "bitwarden.exe",
        "enpass.exe",
    ],
    "autorun": False,
}


def resolve_resource_path(rel_path: str) -> str:
    """Resolve read-only bundled resource: prefer external file beside exe/script, fallback to _MEIPASS."""
    external = os.path.join(BASE_DIR, rel_path)
    if os.path.exists(external):
        return external
    bundled = os.path.join(RESOURCE_DIR, rel_path)
    if os.path.exists(bundled):
        return bundled
    return external


def resolve_sprite_path(state: str, custom_sprites: dict | None = None) -> str:
    """Resolve sprite path for 'normal' | 'excited' | 'english' | 'avatar'."""
    if custom_sprites:
        custom = (custom_sprites.get(state) or "").strip()
        if custom and os.path.exists(custom):
            return custom
    return resolve_resource_path(os.path.join("assets", "sprites", f"gemini_{state}.png"))


def _get_autorun_command() -> str:
    if IS_FROZEN:
        return f'"{os.path.abspath(sys.executable)}"'
    py_dir = os.path.dirname(os.path.abspath(sys.executable))
    pythonw = os.path.join(py_dir, "pythonw.exe")
    exe = pythonw if os.path.exists(pythonw) else os.path.abspath(sys.executable)
    main_py = os.path.join(BASE_DIR, "main.py")
    return f'"{exe}" "{main_py}"'


def get_autorun() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTORUN_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, AUTORUN_KEY_NAME)
            return bool(val)
    except FileNotFoundError:
        return False
    except OSError:
        return False


def set_autorun(enabled: bool) -> bool:
    try:
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, AUTORUN_REG_PATH, 0, winreg.KEY_WRITE
        ) as key:
            if enabled:
                winreg.SetValueEx(key, AUTORUN_KEY_NAME, 0, winreg.REG_SZ, _get_autorun_command())
            else:
                try:
                    winreg.DeleteValue(key, AUTORUN_KEY_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


class ConfigManager:
    """Load, update, and persist user configuration safely."""

    def __init__(self, config_path: str = CONFIG_PATH) -> None:
        self.config_path = config_path
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        self.data: dict = copy.deepcopy(DEFAULT_CONFIG)
        self.load()

    def load(self) -> dict:
        migrated = False
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    loaded_ver = int(loaded.get("config_schema_version", 1) or 1)
                    self._merge_dict(self.data, loaded)
                    if loaded_ver < CURRENT_CONFIG_SCHEMA_VERSION:
                        # v2 migration: turn off English-mode popup by default (still toggleable in Settings)
                        self.data["english_popup_enabled"] = False
                        self.data["config_schema_version"] = CURRENT_CONFIG_SCHEMA_VERSION
                        migrated = True
            except Exception:
                pass
        # Keep autorun synced with actual registry state if file didn't explicitly exist
        self.data["autorun"] = get_autorun()
        self.data["theme"] = normalize_theme(self.data.get("theme"))
        if migrated:
            try:
                self.save()
            except Exception:
                pass
        return self.data

    def _merge_dict(self, base: dict, override: dict) -> None:
        for k, v in override.items():
            if k in base and isinstance(base[k], dict) and isinstance(v, dict):
                self._merge_dict(base[k], v)
            elif k in base:
                base[k] = v

    def save(self) -> None:
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        tmp_path = self.config_path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, self.config_path)

    def get(self, key: str, default=None):
        return self.data.get(key, default)

    def set(self, key: str, value, save_now: bool = True) -> None:
        if key == "autorun":
            set_autorun(bool(value))
            self.data["autorun"] = get_autorun()
        elif key == "theme":
            self.data["theme"] = normalize_theme(value)
        else:
            self.data[key] = value
        if save_now:
            self.save()

    def get_ignored_apps_set(self) -> set[str]:
        apps = self.data.get("ignored_apps") or []
        return {str(a).strip().lower() for a in apps if str(a).strip()}
