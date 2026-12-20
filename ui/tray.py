"""System tray icon and context menu for Gemini IME."""

import os
from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtWidgets import QMenu, QSystemTrayIcon

from config import resolve_resource_path


class TrayManager(QSystemTrayIcon):
    """System tray controller providing quick toggles, manager access, and clean exit."""

    def __init__(
        self,
        on_toggle_enabled,
        on_toggle_mode,
        on_toggle_punct,
        on_toggle_status_bar,
        on_toggle_theme,
        on_open_manager,
        on_quit,
        on_select_theme=None,
        parent=None,
    ) -> None:
        ico_path = resolve_resource_path(os.path.join("assets", "gemini.ico"))
        icon = QIcon(ico_path) if os.path.exists(ico_path) else QIcon()
        super().__init__(icon, parent)

        self.menu = QMenu()
        self.act_enabled = QAction("启用输入法 (Ctrl+Space)", self.menu)
        self.act_mode = QAction("切换中/英文 (Shift)", self.menu)
        self.act_punct = QAction("标点：中文 ，。 / 英文 ,.", self.menu)
        self.act_punct.setEnabled(False)
        self.act_bar = QAction("显示迷你状态条", self.menu)

        self.theme_menu = QMenu("切换主题", self.menu)
        self.act_theme_dark = QAction("粉紫星穹深色（猫娘）", self.theme_menu)
        self.act_theme_dark.setCheckable(True)
        self.act_theme_zodiac = QAction("双子座娘·星蓝暗夜", self.theme_menu)
        self.act_theme_zodiac.setCheckable(True)
        if on_select_theme is not None:
            self.act_theme_dark.triggered.connect(lambda: on_select_theme("dark"))
            self.act_theme_zodiac.triggered.connect(lambda: on_select_theme("gemini_dark"))
        else:
            self.act_theme_dark.triggered.connect(on_toggle_theme)
            self.act_theme_zodiac.triggered.connect(on_toggle_theme)
        self.theme_menu.addAction(self.act_theme_dark)
        self.theme_menu.addAction(self.act_theme_zodiac)

        self.act_manager = QAction("记忆词库与皮肤设置...", self.menu)
        self.act_quit = QAction("退出 Gemini 输入法", self.menu)

        self.act_enabled.triggered.connect(on_toggle_enabled)
        self.act_mode.triggered.connect(on_toggle_mode)
        self.act_bar.triggered.connect(on_toggle_status_bar)
        self.act_manager.triggered.connect(on_open_manager)
        self.act_quit.triggered.connect(on_quit)

        self.menu.addAction(self.act_enabled)
        self.menu.addSeparator()
        self.menu.addAction(self.act_mode)
        self.menu.addAction(self.act_punct)
        self.menu.addAction(self.act_bar)
        self.menu.addMenu(self.theme_menu)
        self.menu.addSeparator()
        self.menu.addAction(self.act_manager)
        self.menu.addSeparator()
        self.menu.addAction(self.act_quit)

        self.setContextMenu(self.menu)
        self.activated.connect(
            lambda reason: on_open_manager()
            if reason == QSystemTrayIcon.ActivationReason.DoubleClick
            else None
        )

    def sync_labels(self, enabled: bool, is_chinese: bool, cn_punct: bool, bar_visible: bool, theme: str) -> None:
        self.act_enabled.setText("暂停输入法 (Ctrl+Space)" if enabled else "恢复输入法 (Ctrl+Space)")
        self.act_mode.setText(f"当前：{'中文' if is_chinese else '英文'}（点击切换）")
        self.act_punct.setText(f"标点：{'中文 ，。' if (is_chinese and cn_punct) else '英文 ,.'}（随模式自动切换）")
        self.act_bar.setText("隐藏迷你状态条" if bar_visible else "显示迷你状态条")
        self.act_theme_dark.setChecked(theme != "gemini_dark")
        self.act_theme_zodiac.setChecked(theme == "gemini_dark")
        state_str = "暂停" if not enabled else ("中" if is_chinese else "英")
        self.setToolTip(f"Gemini 智能输入法 [{state_str}]")
