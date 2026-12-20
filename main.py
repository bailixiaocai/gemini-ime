"""Entry point for Gemini IME desktop assistant."""

import ctypes
import os
import sys
import traceback

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtGui import QCursor, QIcon
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon

from config import (
    DATA_DIR,
    ERROR_LOG_PATH,
    ConfigManager,
    normalize_theme,
    resolve_resource_path,
)
from engine.composer import Composer, ComposerAction
from engine.memory_store import MemoryStore
from engine.pinyin_engine import PinyinEngine
from installer.uninstall_gui import run_uninstaller_gui
from ui.candidate_window import CandidateWindow
from ui.manager_dialog import ManagerDialog
from ui.status_bar import MiniStatusBar
from ui.tray import TrayManager
from ui.win32_window import physical_rect_to_logical
from win32_bridge.context_watcher import ContextState, ContextWatcher
from win32_bridge.keyboard_hook import (
    HookSnapshot,
    KeyboardMouseHook,
    is_capslock_on,
    send_backspaces,
    send_unicode_text,
    toggle_capslock,
)
from win32_bridge.tsf_bridge import (
    TSFBridge,
    is_tsf_registered,
    query_initial_tsf_active,
    write_exe_path_registry,
)

# Enable Per-Monitor / System High-DPI awareness
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


class BridgeSignaler(QObject):
    """Thread-safe Qt signal bridge from background hook/watcher threads to GUI thread."""

    hook_wakeup = pyqtSignal()
    context_updated = pyqtSignal(object)
    window_switched = pyqtSignal()
    tsf_active_changed = pyqtSignal(bool)


class GeminiIMEApp:
    """Main application coordinator."""

    def __init__(self, qt_app: QApplication, smoke_test: bool = False) -> None:
        self.app = qt_app
        self.smoke_test = smoke_test
        self.config = ConfigManager()

        pinyin_db = resolve_resource_path(os.path.join("data", "pinyin.db"))
        user_db = os.path.join(DATA_DIR, "user_data.db")

        self.memory_store = MemoryStore(user_db)
        self.pinyin_engine = PinyinEngine(
            pinyin_db,
            memory_store=self.memory_store,
            fuzzy_pinyin_enabled=bool(self.config.get("fuzzy_pinyin_enabled", False)),
        )
        self.composer = Composer(
            pinyin_engine=self.pinyin_engine,
            memory_store=self.memory_store,
            page_size=int(self.config.get("page_size", 5)),
            cn_punct_default=bool(self.config.get("cn_punct_default", True)),
            english_popup_enabled=bool(self.config.get("english_popup_enabled", False)),
            auto_learn_enabled=bool(self.config.get("auto_learn_enabled", True)),
            password_heuristic_enabled=bool(self.config.get("password_heuristic_enabled", True)),
            numpad_mode=str(self.config.get("numpad_mode", "raw_append")),
        )

        self.candidate_win = CandidateWindow()
        self.status_bar = MiniStatusBar()
        self.manager_dialog: ManagerDialog | None = None

        self.tray = TrayManager(
            on_toggle_enabled=self._on_toggle_enabled,
            on_toggle_mode=self._on_toggle_mode,
            on_toggle_punct=self._on_toggle_punct,
            on_toggle_status_bar=self._on_toggle_status_bar,
            on_toggle_theme=self._on_toggle_theme,
            on_open_manager=self.open_manager,
            on_quit=self.quit,
            on_select_theme=self._on_select_theme,
        )

        self.signaler = BridgeSignaler()
        self.signaler.hook_wakeup.connect(self._drain_hook_events)
        self.signaler.context_updated.connect(self._on_context_updated)
        self.signaler.window_switched.connect(self._on_window_switched)
        self.signaler.tsf_active_changed.connect(self._on_tsf_active_changed)

        self.watcher = ContextWatcher(
            get_ignored_apps=self.config.get_ignored_apps_set,
            on_context_update=lambda st: self.signaler.context_updated.emit(st),
            on_window_switched=lambda: self.signaler.window_switched.emit(),
        )
        self.tsf_bridge = TSFBridge(
            on_active_changed=lambda act: self.signaler.tsf_active_changed.emit(act)
        )
        self.hook = KeyboardMouseHook(on_wakeup=lambda: self.signaler.hook_wakeup.emit())
        self._last_cn_punct_default = bool(self.config.get("cn_punct_default", True))

        self._connect_ui_signals()
        self.composer.on_state_change = self._sync_all_ui
        self._apply_config_to_ui()

    def _connect_ui_signals(self) -> None:
        self.candidate_win.candidate_clicked.connect(self._on_candidate_clicked)
        self.candidate_win.candidate_global_clicked.connect(self._on_candidate_global_clicked)
        self.candidate_win.forget_requested.connect(self._on_forget_requested)
        self.candidate_win.forget_global_requested.connect(self._on_forget_global_requested)
        self.candidate_win.pin_requested.connect(self._on_pin_requested)
        self.candidate_win.pin_global_requested.connect(self._on_pin_global_requested)
        self.candidate_win.page_prev_requested.connect(self._on_page_prev)
        self.candidate_win.page_next_requested.connect(self._on_page_next)
        self.candidate_win.menu_clicked.connect(self.open_manager)
        self.candidate_win.expand_toggled.connect(self._on_toggle_expanded)
        self.composer.on_expanded_nav = self.candidate_win.navigate_expanded

        self.status_bar.toggle_mode_clicked.connect(self._on_toggle_mode)
        self.status_bar.toggle_capslock_clicked.connect(self._on_toggle_capslock)
        self.status_bar.toggle_punct_clicked.connect(self._on_toggle_punct)
        self.status_bar.toggle_full_width_clicked.connect(self._on_toggle_full_width)
        self.status_bar.toggle_theme_clicked.connect(self._on_toggle_theme)
        self.status_bar.theme_selected.connect(self._on_select_theme)
        self.status_bar.toggle_layout_clicked.connect(self._on_toggle_layout)
        self.status_bar.open_manager_clicked.connect(self.open_manager)
        self.status_bar.hide_bar_clicked.connect(self._on_hide_status_bar)
        self.status_bar.toggle_enabled_clicked.connect(self._on_toggle_enabled)
        self.status_bar.quit_clicked.connect(self.quit)
        self.status_bar.position_changed.connect(
            lambda x, y: self.config.set("status_bar_pos", [x, y])
        )

    def _apply_config_to_ui(self) -> None:
        theme = normalize_theme(self.config.get("theme", "dark"))
        layout = self.config.get("layout", "horizontal")
        anim = bool(self.config.get("animation_enabled", True))
        sprites = self.config.get("custom_sprites", {})

        self.composer.page_size = max(3, min(9, int(self.config.get("page_size", 5))))
        cn_def = bool(self.config.get("cn_punct_default", True))
        if cn_def != self._last_cn_punct_default:
            self._last_cn_punct_default = cn_def
            self.composer.cn_punct = cn_def
        self.composer.english_popup_enabled = bool(self.config.get("english_popup_enabled", False))
        self.composer.auto_learn_enabled = bool(self.config.get("auto_learn_enabled", True))
        self.composer.password_heuristic_enabled = bool(
            self.config.get("password_heuristic_enabled", True)
        )
        self.composer.numpad_mode = str(self.config.get("numpad_mode", "raw_append"))
        self.pinyin_engine.fuzzy_pinyin_enabled = bool(self.config.get("fuzzy_pinyin_enabled", False))
        if not (bool(self.config.get("tsf_sync_enabled", True)) and is_tsf_registered()):
            self.composer.set_tsf_active(True)

        self.candidate_win.reload_sprites(sprites)
        self.candidate_win.set_appearance(theme=theme, layout_mode=layout, animation_enabled=anim)
        self.status_bar.reload_avatar(sprites)
        self.status_bar.set_saved_position(self.config.get("status_bar_pos"))

        if self.config.get("show_status_bar", True) and (self.composer.tsf_active or self.smoke_test):
            self.status_bar.show()
        else:
            self.status_bar.hide()

        if not self.smoke_test:
            if bool(self.config.get("show_tray_icon", False)):
                self.tray.show()
            else:
                self.tray.hide()

        self._sync_all_ui()

    def start(self) -> None:
        if not self.smoke_test:
            write_exe_path_registry()
            self.composer.set_capslock(is_capslock_on())
            if bool(self.config.get("tsf_sync_enabled", True)) and is_tsf_registered():
                self.composer.set_tsf_active(query_initial_tsf_active())
                if self.config.get("show_status_bar", True) and self.composer.tsf_active:
                    self.status_bar.show()
                else:
                    self.status_bar.hide()
            if bool(self.config.get("show_tray_icon", False)):
                self.tray.show()
        self.watcher.start()
        self.tsf_bridge.start()
        self.hook.start()
        self._sync_hook_snapshot()

        if self.smoke_test:
            # Verify pinyin + composer + UI rendering briefly then exit cleanly
            self.composer.handle_key("n", "n")
            self.composer.handle_key("i", "i")
            self.composer.handle_key("h", "h")
            self.composer.handle_key("a", "a")
            self.composer.handle_key("o", "o")
            QTimer.singleShot(300, self.quit)

    def quit(self) -> None:
        self.hook.stop()
        self.tsf_bridge.stop()
        self.watcher.stop()
        self.candidate_win.hide()
        self.status_bar.hide()
        self.tray.hide()
        self.pinyin_engine.close()
        self.memory_store.close()
        self.app.quit()

    def _sync_hook_snapshot(self) -> None:
        self.hook.update_snapshot(
            HookSnapshot(
                enabled=(self.composer.enabled and self.composer.tsf_active),
                is_chinese=self.composer.is_chinese,
                capslock=self.composer.capslock,
                cn_punct=self.composer.cn_punct,
                full_width=self.composer.full_width,
                has_composition=self.composer.has_composition,
                en_popup_visible=self.composer.en_popup_visible,
                is_password_field=self.composer.is_password_field,
                is_ignored_app=self.composer.is_ignored_app,
                is_elevated_app=self.composer.is_elevated_app,
            )
        )

    def _sync_all_ui(self) -> None:
        self._sync_hook_snapshot()
        theme = normalize_theme(self.config.get("theme", "dark"))
        layout = self.config.get("layout", "horizontal")

        self.status_bar.update_status(
            enabled=(self.composer.enabled and self.composer.tsf_active),
            is_chinese=self.composer.is_chinese,
            cn_punct=self.composer.cn_punct,
            theme=theme,
            full_width=self.composer.full_width,
            layout_mode=layout,
            capslock=self.composer.capslock,
        )
        self.tray.sync_labels(
            enabled=(self.composer.enabled and self.composer.tsf_active),
            is_chinese=self.composer.is_chinese,
            cn_punct=self.composer.cn_punct,
            bar_visible=self.status_bar.isVisible(),
            theme=theme,
        )

        if self.composer.popup_visible:
            query_txt = self.composer.display_composition if self.composer.is_chinese else self.composer.en_buffer
            ctx = self.watcher.get_snapshot()
            caret = ctx.caret_rect
            if caret is not None and ctx.caret_is_physical:
                caret = physical_rect_to_logical(caret)
            top_cands = (
                self.composer.candidates[: self.composer.page_size]
                if self.composer.expanded
                else self.composer.current_page_candidates()
            )
            self.candidate_win.update_state(
                query_text=query_txt,
                is_chinese=self.composer.is_chinese,
                candidates=top_cands,
                selected_index=self.composer.selected_index,
                page_index=self.composer.page_index,
                total_pages=self.composer.total_pages,
                sprite_state=self.composer.current_sprite_state(),
                caret_rect=caret,
                locked_text=self.composer.locked_text if self.composer.is_chinese else "",
                raw_composition=self.composer.composition if self.composer.is_chinese else self.composer.en_buffer,
                all_candidates=self.composer.candidates,
                expanded=self.composer.expanded,
                expanded_selected_global=self.composer.expanded_selected_global,
                page_size=self.composer.page_size,
            )
        else:
            if self.candidate_win.isVisible():
                self.candidate_win.hide()

    def _execute_action(self, action: ComposerAction) -> None:
        if action.backspaces > 0:
            send_backspaces(action.backspaces)
        if action.commit_text:
            send_unicode_text(action.commit_text)
        self._sync_hook_snapshot()

    def _drain_hook_events(self) -> None:
        while not self.hook.event_queue.empty():
            try:
                kind, payload = self.hook.event_queue.get_nowait()
            except Exception:
                break

            if kind == "toggle_enabled":
                self.composer.toggle_enabled()
            elif kind == "toggle_mode":
                act = self.composer.toggle_mode()
                self._execute_action(act)
            elif kind == "capslock_changed":
                act = self.composer.set_capslock(bool(payload))
                self._execute_action(act)
            elif kind == "capslock_sync":
                QTimer.singleShot(25, self._sync_capslock_from_os)
            elif kind == "toggle_punct":
                self.composer.toggle_punctuation()
            elif kind == "flush_en":
                self.composer.flush_en_buffer()
            elif kind == "mouse_down":
                pos = QCursor.pos()
                in_cand = self.candidate_win.isVisible() and self.candidate_win.frameGeometry().contains(pos)
                in_bar = self.status_bar.isVisible() and self.status_bar.frameGeometry().contains(pos)
                if not in_cand and not in_bar:
                    self.watcher.set_last_click_pos(pos.x(), pos.y())
                    self.composer.flush_en_buffer()
                    self.watcher.request_refresh()
            elif kind == "key":
                key_name, ch, ctrl, alt, shift = payload
                act = self.composer.handle_key(key_name, ch, ctrl=ctrl, alt=alt, shift=shift)
                self._execute_action(act)
                if self.composer.popup_visible:
                    self.watcher.request_refresh()

    def _sync_capslock_from_os(self) -> None:
        if self.smoke_test:
            return
        act = self.composer.set_capslock(is_capslock_on())
        if act.commit_text or act.backspaces:
            self._execute_action(act)

    def _on_context_updated(self, st: ContextState) -> None:
        self.composer.set_context_flags(st.is_password, st.is_ignored, st.is_elevated)
        if not self.smoke_test:
            os_caps = is_capslock_on()
            if os_caps != self.composer.capslock:
                act = self.composer.set_capslock(os_caps)
                if act.commit_text or act.backspaces:
                    self._execute_action(act)
        self._sync_hook_snapshot()

    def _on_window_switched(self) -> None:
        self.composer.flush_en_buffer()
        if self.composer.composition:
            self.composer.clear_all_buffers()

    def _on_tsf_active_changed(self, active: bool) -> None:
        if bool(self.config.get("tsf_sync_enabled", True)) and is_tsf_registered():
            self.composer.set_tsf_active(active)
            if self.config.get("show_status_bar", True):
                if active:
                    self.status_bar.show()
                else:
                    self.status_bar.hide()
            self._sync_hook_snapshot()

    def _on_candidate_clicked(self, idx: int) -> None:
        act = self.composer.select_candidate(idx)
        self._execute_action(act)

    def _on_candidate_global_clicked(self, g_idx: int) -> None:
        act = self.composer.select_candidate_global(g_idx)
        self._execute_action(act)

    def _on_toggle_expanded(self) -> None:
        self.composer.toggle_expanded()

    def _on_page_prev(self) -> None:
        if self.composer.expanded:
            self.composer._handle_expanded_navigation("PageUp")
        else:
            self.composer.prev_page()

    def _on_page_next(self) -> None:
        if self.composer.expanded:
            self.composer._handle_expanded_navigation("PageDown")
        else:
            self.composer.next_page()

    def _on_forget_requested(self, idx: int) -> None:
        self.composer.forget_candidate(idx)
        if self.manager_dialog and self.manager_dialog.isVisible():
            self.manager_dialog.refresh_memory_table()

    def _on_forget_global_requested(self, g_idx: int) -> None:
        self.composer.forget_candidate_global(g_idx)
        if self.manager_dialog and self.manager_dialog.isVisible():
            self.manager_dialog.refresh_memory_table()

    def _on_pin_requested(self, idx: int) -> None:
        self.composer.toggle_pin_candidate(idx)
        if self.manager_dialog and self.manager_dialog.isVisible():
            self.manager_dialog.refresh_memory_table()

    def _on_pin_global_requested(self, g_idx: int) -> None:
        self.composer.toggle_pin_candidate_global(g_idx)
        if self.manager_dialog and self.manager_dialog.isVisible():
            self.manager_dialog.refresh_memory_table()

    def _on_toggle_enabled(self) -> None:
        self.composer.toggle_enabled()

    def _on_toggle_mode(self) -> None:
        act = self.composer.toggle_mode()
        self._execute_action(act)

    def _on_toggle_capslock(self) -> None:
        toggle_capslock()
        act = self.composer.set_capslock(not self.composer.capslock)
        self._execute_action(act)
        QTimer.singleShot(40, self._sync_capslock_from_os)

    def _on_toggle_punct(self) -> None:
        self.composer.toggle_punctuation()

    def _on_toggle_full_width(self) -> None:
        self.composer.toggle_full_width()

    def _on_toggle_layout(self) -> None:
        cur = self.config.get("layout", "horizontal")
        nxt = "vertical" if cur == "horizontal" else "horizontal"
        self.config.set("layout", nxt)
        self._apply_config_to_ui()
        if self.manager_dialog:
            self.manager_dialog.sync_from_config()

    def _on_select_theme(self, theme_key: str) -> None:
        nxt = normalize_theme(theme_key)
        self.config.set("theme", nxt)
        self._apply_config_to_ui()
        if self.manager_dialog:
            self.manager_dialog.sync_from_config()
            self.manager_dialog.apply_theme()

    def _on_toggle_theme(self) -> None:
        cur = normalize_theme(self.config.get("theme", "dark"))
        nxt = "gemini_dark" if cur == "dark" else "dark"
        self._on_select_theme(nxt)

    def _on_hide_status_bar(self) -> None:
        self.config.set("show_status_bar", False)
        self.status_bar.hide()
        self._sync_all_ui()

    def _on_toggle_status_bar(self) -> None:
        nxt = not self.status_bar.isVisible()
        self.config.set("show_status_bar", nxt)
        if nxt:
            self.status_bar.show()
        else:
            self.status_bar.hide()
        self._sync_all_ui()

    def open_manager(self) -> None:
        if self.manager_dialog is None:
            self.manager_dialog = ManagerDialog(self.config, self.memory_store)
            self.manager_dialog.settings_applied.connect(self._apply_config_to_ui)
        self.manager_dialog.refresh_memory_table()
        self.manager_dialog.sync_from_config()
        self.manager_dialog.apply_theme()
        self.manager_dialog.show()
        self.manager_dialog.raise_()
        self.manager_dialog.activateWindow()


def _acquire_single_instance_mutex():
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, "Local\\GeminiIME_SingleInstance_Mutex")
    err = kernel32.GetLastError()
    if err == 183:  # ERROR_ALREADY_EXISTS
        return None
    return handle


def main() -> int:
    if "--uninstall" in sys.argv:
        return run_uninstaller_gui()

    smoke = "--smoke-test" in sys.argv
    mutex = None
    if not smoke:
        mutex = _acquire_single_instance_mutex()
        if mutex is None:
            return 0

    try:
        qt_app = QApplication(sys.argv)
        qt_app.setQuitOnLastWindowClosed(False)
        ico_path = resolve_resource_path(os.path.join("assets", "gemini.ico"))
        if os.path.exists(ico_path):
            qt_app.setWindowIcon(QIcon(ico_path))

        ime = GeminiIMEApp(qt_app, smoke_test=smoke)
        ime.start()
        return qt_app.exec()
    except Exception:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(ERROR_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(traceback.format_exc() + "\n")
        return 1
    finally:
        if mutex:
            try:
                ctypes.windll.kernel32.CloseHandle(mutex)
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
