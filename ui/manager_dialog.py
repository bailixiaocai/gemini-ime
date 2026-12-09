"""Visual memory manager, Gemini skin customizer, and privacy/startup settings dialog."""

import datetime
import os
from typing import Callable, Optional

from PyQt6.QtCore import Qt, QThread, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from config import (
    BASE_DIR,
    DATA_DIR,
    ConfigManager,
    normalize_theme,
    resolve_resource_path,
    resolve_sprite_path,
)
from engine.memory_store import MemoryStore
from installer.installer_core import launch_installer_executable, read_installed_info
from installer.updater import (
    ReleaseInfo,
    download_release_asset,
    fetch_latest_release,
    is_newer_version,
)
from version import APP_NAME, APP_VERSION, GITHUB_RELEASES_URL, GITHUB_REPO_URL
from win32_bridge.tsf_bridge import is_tsf_registered, run_tsf_installer

KIND_LABELS = {
    "all": "全部",
    "email": "邮箱",
    "url": "网址",
    "english": "英文",
    "chinese": "中文",
    "custom": "自定义",
}

DARK_QSS = """
QDialog { background-color: #16142C; color: #F5F2FF; font-family: "Microsoft YaHei UI"; }
QTabWidget::pane { border: 1px solid #4A387C; border-radius: 10px; background: #1D1838; padding: 8px; }
QTabBar::tab { background: #261F49; color: #C4B5FD; padding: 8px 18px; margin-right: 4px; border-top-left-radius: 8px; border-top-right-radius: 8px; }
QTabBar::tab:selected { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #7C3AED, stop:1 #EC4899); color: #FFFFFF; font-weight: bold; }
QGroupBox { border: 1px solid #4A387C; border-radius: 8px; margin-top: 10px; padding-top: 12px; font-weight: bold; color: #F9A8D4; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; }
QLineEdit, QComboBox, QPlainTextEdit { background: #131026; color: #F5F2FF; border: 1px solid #5B4696; border-radius: 6px; padding: 5px 8px; }
QTableWidget { background: #131026; color: #F5F2FF; gridline-color: #2D2454; border: 1px solid #4A387C; border-radius: 6px; selection-background-color: #6D28D9; }
QHeaderView::section { background: #261F49; color: #FDE047; border: none; padding: 6px; font-weight: bold; }
QPushButton { background: #2D2356; color: #F5F2FF; border: 1px solid #5B4696; border-radius: 6px; padding: 6px 12px; }
QPushButton:hover { background: #3D2E73; border-color: #E879F9; }
QPushButton#primaryBtn { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #7C3AED, stop:1 #EC4899); border: none; color: #FFFFFF; font-weight: bold; }
QPushButton#dangerBtn { background: #4C1D2F; border-color: #9F1239; color: #FECDD3; }
QCheckBox { spacing: 8px; }
"""

ZODIAC_DARK_QSS = """
QDialog { background-color: #0B1124; color: #E8F2FF; font-family: "Microsoft YaHei UI"; }
QTabWidget::pane { border: 1px solid #2A4378; border-radius: 10px; background: #101936; padding: 8px; }
QTabBar::tab { background: #152246; color: #93C5FD; padding: 8px 18px; margin-right: 4px; border-top-left-radius: 8px; border-top-right-radius: 8px; }
QTabBar::tab:selected { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #2563EB, stop:1 #6366F1); color: #FFFFFF; font-weight: bold; }
QGroupBox { border: 1px solid #2A4378; border-radius: 8px; margin-top: 10px; padding-top: 12px; font-weight: bold; color: #7DD3FC; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; }
QLineEdit, QComboBox, QPlainTextEdit { background: #090F22; color: #E8F2FF; border: 1px solid #35528F; border-radius: 6px; padding: 5px 8px; }
QTableWidget { background: #090F22; color: #E8F2FF; gridline-color: #1A2B54; border: 1px solid #2A4378; border-radius: 6px; selection-background-color: #1D4ED8; }
QHeaderView::section { background: #152246; color: #FDE68A; border: none; padding: 6px; font-weight: bold; }
QPushButton { background: #17254C; color: #E8F2FF; border: 1px solid #35528F; border-radius: 6px; padding: 6px 12px; }
QPushButton:hover { background: #1F3266; border-color: #7DD3FC; }
QPushButton#primaryBtn { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #2563EB, stop:1 #7C3AED); border: none; color: #FFFFFF; font-weight: bold; }
QPushButton#dangerBtn { background: #3F192B; border-color: #9F1239; color: #FECDD3; }
QCheckBox { spacing: 8px; }
"""


class UpdateCheckWorker(QThread):
    checked = pyqtSignal(object)
    failed = pyqtSignal(str)

    def run(self) -> None:
        try:
            rel = fetch_latest_release()
            self.checked.emit(rel)
        except Exception as exc:
            self.failed.emit(str(exc))


class UpdateDownloadWorker(QThread):
    progress = pyqtSignal(int, int)
    downloaded = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, asset_url: str, filename: str) -> None:
        super().__init__()
        self.asset_url = asset_url
        self.filename = filename

    def run(self) -> None:
        try:
            path = download_release_asset(
                self.asset_url,
                self.filename,
                progress_cb=lambda done, total: self.progress.emit(done, total),
            )
            self.downloaded.emit(path)
        except Exception as exc:
            self.failed.emit(str(exc))


class ManagerDialog(QDialog):
    """Settings & predictive memory management window."""

    settings_applied = pyqtSignal()

    def __init__(self, config: ConfigManager, memory_store: MemoryStore, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self.memory_store = memory_store
        self.setWindowTitle("Gemini 智能输入法 · 记忆词库与皮肤设置")
        self.resize(820, 580)
        ico = resolve_resource_path(os.path.join("assets", "gemini.ico"))
        if os.path.exists(ico):
            self.setWindowIcon(QIcon(ico))

        self._sprite_previews: dict[str, QLabel] = {}
        self._latest_release: Optional[ReleaseInfo] = None
        self._check_worker: Optional[UpdateCheckWorker] = None
        self._dl_worker: Optional[UpdateDownloadWorker] = None
        self._build_ui()
        self.apply_theme()
        self.refresh_memory_table()
        self.sync_from_config()

    def apply_theme(self) -> None:
        theme = normalize_theme(self.config.get("theme", "dark"))
        self.setStyleSheet(ZODIAC_DARK_QSS if theme == "gemini_dark" else DARK_QSS)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)

        self._build_memory_tab()
        self._build_skin_tab()
        self._build_privacy_tab()
        self._build_update_tab()

    # ---------------- Tab 1: Memory Manager ----------------
    def _build_memory_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        top_row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索记忆词条或拼音（例如 dasheng、gmail）...")
        self.search_edit.textChanged.connect(self.refresh_memory_table)

        self.kind_combo = QComboBox()
        for k, label in KIND_LABELS.items():
            self.kind_combo.addItem(label, k)
        self.kind_combo.currentIndexChanged.connect(self.refresh_memory_table)

        btn_add = QPushButton("+ 新增常用词")
        btn_add.setObjectName("primaryBtn")
        btn_add.clicked.connect(self._on_add_memory)

        top_row.addWidget(self.search_edit, 3)
        top_row.addWidget(self.kind_combo, 1)
        top_row.addWidget(btn_add)
        layout.addLayout(top_row)

        self.mem_table = QTableWidget(0, 5)
        self.mem_table.setHorizontalHeaderLabels(["词条内容", "分类", "频次", "置顶", "最近使用"])
        self.mem_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.mem_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.mem_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.mem_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.mem_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.mem_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.mem_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.mem_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.mem_table)

        btn_row = QHBoxLayout()
        btn_edit = QPushButton("编辑选中")
        btn_pin = QPushButton("置顶 / 取消置顶")
        btn_del = QPushButton("删除选中")
        btn_del.setObjectName("dangerBtn")
        btn_clear = QPushButton("清空非置顶")
        btn_clear.setObjectName("dangerBtn")
        btn_import = QPushButton("导入 JSON")
        btn_export = QPushButton("导出 JSON")

        btn_edit.clicked.connect(self._on_edit_memory)
        btn_pin.clicked.connect(self._on_toggle_pin_memory)
        btn_del.clicked.connect(self._on_delete_memory)
        btn_clear.clicked.connect(self._on_clear_unpinned)
        btn_import.clicked.connect(self._on_import_json)
        btn_export.clicked.connect(self._on_export_json)

        for b in (btn_edit, btn_pin, btn_del, btn_clear):
            btn_row.addWidget(b)
        btn_row.addStretch()
        btn_row.addWidget(btn_import)
        btn_row.addWidget(btn_export)
        layout.addLayout(btn_row)

        self.tabs.addTab(tab, "记忆词库")

    def refresh_memory_table(self) -> None:
        search = self.search_edit.text() if hasattr(self, "search_edit") else ""
        kind = self.kind_combo.currentData() if hasattr(self, "kind_combo") else "all"
        entries = self.memory_store.list_all(search=search, kind=kind or "all")

        self.mem_table.setRowCount(len(entries))
        for row, e in enumerate(entries):
            item_text = QTableWidgetItem(e.text)
            item_text.setData(Qt.ItemDataRole.UserRole, e.text)
            item_kind = QTableWidgetItem(KIND_LABELS.get(e.kind, e.kind))
            item_freq = QTableWidgetItem(str(e.freq))
            item_pin = QTableWidgetItem("📌 是" if e.pinned else "否")
            dt_str = datetime.datetime.fromtimestamp(e.last_used_ts).strftime("%m-%d %H:%M")
            item_dt = QTableWidgetItem(dt_str)

            for it in (item_kind, item_freq, item_pin, item_dt):
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            self.mem_table.setItem(row, 0, item_text)
            self.mem_table.setItem(row, 1, item_kind)
            self.mem_table.setItem(row, 2, item_freq)
            self.mem_table.setItem(row, 3, item_pin)
            self.mem_table.setItem(row, 4, item_dt)

    def _selected_memory_text(self) -> Optional[str]:
        row = self.mem_table.currentRow()
        if row < 0:
            return None
        item = self.mem_table.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _on_add_memory(self) -> None:
        text, ok = QInputDialog.getText(
            self, "新增常用预输入词条", "请输入要记忆的邮箱、网址、短语或账号："
        )
        if ok and text.strip():
            self.memory_store.add_or_update_custom(text.strip(), kind="auto", pinned=True)
            self.refresh_memory_table()

    def _on_edit_memory(self) -> None:
        old = self._selected_memory_text()
        if not old:
            return
        new_text, ok = QInputDialog.getText(self, "编辑记忆词条", "修改内容：", text=old)
        if ok and new_text.strip():
            self.memory_store.add_or_update_custom(new_text.strip(), kind="auto", pinned=True, old_text=old)
            self.refresh_memory_table()

    def _on_toggle_pin_memory(self) -> None:
        txt = self._selected_memory_text()
        if not txt:
            return
        row = self.mem_table.currentRow()
        is_pinned = "是" in (self.mem_table.item(row, 3).text() if self.mem_table.item(row, 3) else "")
        self.memory_store.set_pinned(txt, not is_pinned)
        self.refresh_memory_table()

    def _on_delete_memory(self) -> None:
        txt = self._selected_memory_text()
        if not txt:
            return
        self.memory_store.forget_text(txt)
        self.refresh_memory_table()

    def _on_clear_unpinned(self) -> None:
        ans = QMessageBox.question(
            self, "确认清空", "确定要清空所有未置顶的自动记忆词条吗？置顶词条会保留。"
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.memory_store.clear_unpinned()
            self.refresh_memory_table()

    def _on_export_json(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出记忆词库", "gemini_memory.json", "JSON (*.json)")
        if path:
            cnt = self.memory_store.export_json(path)
            QMessageBox.information(self, "导出完成", f"已导出 {cnt} 条记忆词条。")

    def _on_import_json(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入记忆词库", "", "JSON (*.json)")
        if path:
            cnt = self.memory_store.import_json(path)
            self.refresh_memory_table()
            QMessageBox.information(self, "导入完成", f"已导入 {cnt} 条记忆词条。")

    # ---------------- Tab 2: Skin & Appearance ----------------
    def _build_skin_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        style_group = QGroupBox("候选栏样式")
        form = QFormLayout(style_group)

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("粉紫星穹深色（猫娘）", "dark")
        self.theme_combo.addItem("双子座娘·星蓝暗夜", "gemini_dark")
        self.theme_combo.currentIndexChanged.connect(
            lambda: self._refresh_sprite_previews(self.theme_combo.currentData())
        )

        self.layout_combo = QComboBox()
        self.layout_combo.addItem("横排候选栏（搜狗风格）", "horizontal")
        self.layout_combo.addItem("竖排候选栏（适合超长邮箱/网址）", "vertical")

        self.anim_check = QCheckBox("启用 Gemini 娘轻柔呼吸浮动动效")

        form.addRow("主题配色：", self.theme_combo)
        form.addRow("候选排版：", self.layout_combo)
        form.addRow("", self.anim_check)
        layout.addWidget(style_group)

        sprite_group = QGroupBox("Gemini 娘皮肤立绘（支持自定义 PNG / GIF）")
        sp_layout = QHBoxLayout(sprite_group)

        for state, title in (
            ("cand_portrait", "候选框头像"),
            ("status_bg", "状态栏皮肤"),
            ("excited", "命中记忆"),
            ("english", "英文模式"),
        ):
            card = QVBoxLayout()
            lbl_title = QLabel(title)
            lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

            preview = QLabel()
            preview.setFixedSize(112, 112)
            preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
            preview.setStyleSheet("border: 1px dashed #6366F1; border-radius: 10px;")
            self._sprite_previews[state] = preview

            btn_pick = QPushButton("选择图片")
            btn_pick.clicked.connect(lambda _=False, s=state: self._pick_sprite(s))
            btn_reset = QPushButton("恢复默认")
            btn_reset.clicked.connect(lambda _=False, s=state: self._reset_sprite(s))

            card.addWidget(lbl_title)
            card.addWidget(preview, 0, Qt.AlignmentFlag.AlignCenter)
            card.addWidget(btn_pick)
            card.addWidget(btn_reset)
            sp_layout.addLayout(card)

        layout.addWidget(sprite_group)

        btn_save_skin = QPushButton("应用皮肤设置")
        btn_save_skin.setObjectName("primaryBtn")
        btn_save_skin.clicked.connect(self._save_skin_settings)
        layout.addWidget(btn_save_skin, 0, Qt.AlignmentFlag.AlignRight)
        layout.addStretch()

        self.tabs.addTab(tab, "皮肤与外观")

    def _refresh_sprite_previews(self, theme_override: Optional[str] = None) -> None:
        custom = self.config.get("custom_sprites", {})
        theme = normalize_theme(theme_override if theme_override is not None else self.config.get("theme", "dark"))
        for state, lbl in self._sprite_previews.items():
            lookup_state = state
            if (
                theme == "gemini_dark"
                and state in ("cand_portrait", "status_bg", "excited", "english")
                and not (custom.get(state) or "").strip()
            ):
                lookup_state = f"{state}_zodiac"
            elif theme == "dark" and state in ("cand_portrait", "status_bg") and not (custom.get(state) or "").strip():
                lookup_state = f"{state}_dark"
            path = resolve_sprite_path(lookup_state, custom)
            if (not path or not os.path.exists(path)) and lookup_state != state:
                path = resolve_sprite_path(state, custom)
            if path and os.path.exists(path):
                pm = QPixmap(path)
                if not pm.isNull():
                    lbl.setPixmap(
                        pm.scaled(
                            104, 104, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                        )
                    )
                    continue
            lbl.setText("无图片")

    def _pick_sprite(self, state: str) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, f"选择 {state} 状态皮肤", "", "Images (*.png *.gif *.jpg *.webp)"
        )
        if path:
            custom = dict(self.config.get("custom_sprites", {}))
            custom[state] = path
            self.config.set("custom_sprites", custom)
            self._refresh_sprite_previews()
            self.settings_applied.emit()

    def _reset_sprite(self, state: str) -> None:
        custom = dict(self.config.get("custom_sprites", {}))
        custom[state] = ""
        self.config.set("custom_sprites", custom)
        self._refresh_sprite_previews()
        self.settings_applied.emit()

    def _save_skin_settings(self) -> None:
        self.config.set("theme", self.theme_combo.currentData(), save_now=False)
        self.config.set("layout", self.layout_combo.currentData(), save_now=False)
        self.config.set("animation_enabled", self.anim_check.isChecked(), save_now=True)
        self._refresh_sprite_previews()
        self.apply_theme()
        self.settings_applied.emit()

    # ---------------- Tab 3: General & Privacy ----------------
    def _build_privacy_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        opts_group = QGroupBox("输入与隐私保护")
        opts_layout = QVBoxLayout(opts_group)

        self.chk_en_popup = QCheckBox("英文模式下输入前缀时弹出预输入记忆补全（按 Tab 一键上屏）")
        self.chk_auto_learn = QCheckBox("自动记忆常用输入（邮箱、网址、英文词、≥4字中文长词）")
        self.chk_pwd_heuristic = QCheckBox("启发式过滤疑似随机密码（自动跳过密码框始终开启）")
        self.chk_fuzzy = QCheckBox("启用常见模糊音（zh/z、ch/c、sh/s、n/l、an/ang、en/eng、in/ing）")
        self.chk_status_bar = QCheckBox("显示桌面迷你 Gemini 悬浮状态条")
        self.chk_autorun = QCheckBox("开机自动启动 Gemini 输入法")

        for c in (
            self.chk_en_popup,
            self.chk_auto_learn,
            self.chk_pwd_heuristic,
            self.chk_fuzzy,
            self.chk_status_bar,
            self.chk_autorun,
        ):
            opts_layout.addWidget(c)

        numpad_row = QHBoxLayout()
        numpad_row.addWidget(QLabel("打拼音时右侧小键盘行为："))
        self.numpad_combo = QComboBox()
        self.numpad_combo.addItem("原字母 + 数字（搜狗小键盘打编号，如 dasheng123456）（默认）", "raw_append")
        self.numpad_combo.addItem("上屏首选词 + 数字（如 大圣1）", "sogou_commit")
        self.numpad_combo.addItem("同主键盘数字选词（仅上屏候选词）", "select")
        numpad_row.addWidget(self.numpad_combo, 1)
        opts_layout.addLayout(numpad_row)
        layout.addWidget(opts_group)

        tsf_group = QGroupBox("Windows 系统输入法切换（Win+Space 与搜狗输入法来回切换）")
        tsf_layout = QHBoxLayout(tsf_group)
        self.tsf_status_lbl = QLabel("检测中...")
        self.chk_tsf_sync = QCheckBox("切到搜狗/微软拼音时自动休眠避让")
        btn_tsf_install = QPushButton("注册到系统输入法列表")
        btn_tsf_install.setObjectName("primaryBtn")
        btn_tsf_install.clicked.connect(lambda: self._on_tsf_action(uninstall=False))
        btn_tsf_uninstall = QPushButton("从系统列表卸载")
        btn_tsf_uninstall.clicked.connect(lambda: self._on_tsf_action(uninstall=True))
        tsf_layout.addWidget(self.tsf_status_lbl)
        tsf_layout.addWidget(self.chk_tsf_sync)
        tsf_layout.addStretch()
        tsf_layout.addWidget(btn_tsf_install)
        tsf_layout.addWidget(btn_tsf_uninstall)
        layout.addWidget(tsf_group)

        ign_group = QGroupBox("忽略应用程序名单（在这些软件中自动直出不拦截、不记忆，每行一个进程名）")
        ign_layout = QVBoxLayout(ign_group)
        self.ignored_edit = QPlainTextEdit()
        self.ignored_edit.setFixedHeight(72)
        ign_layout.addWidget(self.ignored_edit)
        layout.addWidget(ign_group)

        shortcut_lbl = QLabel(
            "常用快捷键：单按 Shift 切换中/英  |  Space 上屏首选  |  1~5 选词  |  Tab 补全记忆词  |  "
            "Enter 上屏原字母  |  -/= 翻页  |  点「≡」展开更多候选词（右键「≡」打开设置）  |  "
            "Ctrl+. 切中英标点  |  Ctrl+Space 暂停/恢复  |  Ctrl+Shift+1~5 忘掉记忆词"
        )
        shortcut_lbl.setWordWrap(True)
        layout.addWidget(shortcut_lbl)

        btn_save = QPushButton("保存常规与隐私设置")
        btn_save.setObjectName("primaryBtn")
        btn_save.clicked.connect(self._save_privacy_settings)
        layout.addWidget(btn_save, 0, Qt.AlignmentFlag.AlignRight)

        self.tabs.addTab(tab, "常规与隐私")

    # ---------------- Tab 4: Version & Updates ----------------
    def _build_update_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        info_group = QGroupBox("版本与路径信息")
        form = QFormLayout(info_group)

        installed = read_installed_info() or {}
        install_dir = installed.get("InstallDir") or BASE_DIR

        ver_row = QHBoxLayout()
        self.lbl_version = QLabel(f"{APP_NAME} v{APP_VERSION}")
        self.lbl_version.setStyleSheet("font-weight: bold; color: #FDE047;")
        btn_repo = QPushButton("打开 GitHub 仓库")
        btn_repo.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(GITHUB_REPO_URL)))
        ver_row.addWidget(self.lbl_version, 1)
        ver_row.addWidget(btn_repo)

        install_row = QHBoxLayout()
        self.lbl_install_dir = QLabel(install_dir)
        self.lbl_install_dir.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        btn_open_install = QPushButton("打开目录")
        btn_open_install.clicked.connect(lambda: self._open_local_dir(install_dir))
        install_row.addWidget(self.lbl_install_dir, 1)
        install_row.addWidget(btn_open_install)

        data_row = QHBoxLayout()
        self.lbl_data_dir = QLabel(DATA_DIR)
        self.lbl_data_dir.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        btn_open_data = QPushButton("打开数据目录")
        btn_open_data.clicked.connect(lambda: self._open_local_dir(DATA_DIR))
        data_row.addWidget(self.lbl_data_dir, 1)
        data_row.addWidget(btn_open_data)

        form.addRow("当前版本：", ver_row)
        form.addRow("安装目录：", install_row)
        form.addRow("词库与设置目录：", data_row)
        layout.addWidget(info_group)

        upd_group = QGroupBox("在线检查更新与无损升级")
        upd_layout = QVBoxLayout(upd_group)

        self.lbl_update_status = QLabel("点击下方按钮检测 GitHub Releases 最新版本（个人词库与皮肤配置自动保留）")
        self.lbl_update_status.setWordWrap(True)
        upd_layout.addWidget(self.lbl_update_status)

        self.update_notes_view = QPlainTextEdit()
        self.update_notes_view.setReadOnly(True)
        self.update_notes_view.setFixedHeight(86)
        self.update_notes_view.hide()
        upd_layout.addWidget(self.update_notes_view)

        self.update_progress = QProgressBar()
        self.update_progress.setRange(0, 100)
        self.update_progress.hide()
        upd_layout.addWidget(self.update_progress)

        btn_row = QHBoxLayout()
        self.btn_check_update = QPushButton("检查 GitHub 最新版本")
        self.btn_check_update.setObjectName("primaryBtn")
        self.btn_check_update.clicked.connect(self._on_check_update)

        self.btn_download_update = QPushButton("一键下载并安装更新")
        self.btn_download_update.setObjectName("primaryBtn")
        self.btn_download_update.clicked.connect(self._on_download_update)
        self.btn_download_update.hide()

        self.btn_open_release = QPushButton("前往发布页下载")
        self.btn_open_release.clicked.connect(self._on_open_release_page)
        self.btn_open_release.hide()

        btn_pick_upd = QPushButton("选择本地安装包升级...")
        btn_pick_upd.clicked.connect(self._on_pick_update_installer)

        btn_row.addWidget(self.btn_check_update)
        btn_row.addWidget(self.btn_download_update)
        btn_row.addWidget(self.btn_open_release)
        btn_row.addStretch()
        btn_row.addWidget(btn_pick_upd)
        upd_layout.addLayout(btn_row)

        layout.addWidget(upd_group)
        layout.addStretch()
        self.tabs.addTab(tab, "版本与更新")

    def _on_check_update(self) -> None:
        if self._check_worker is not None and self._check_worker.isRunning():
            return
        self.btn_check_update.setEnabled(False)
        self.btn_download_update.hide()
        self.btn_open_release.hide()
        self.update_notes_view.hide()
        self.lbl_update_status.setText("正在连接 GitHub Releases 检测最新版本...")

        self._check_worker = UpdateCheckWorker()
        self._check_worker.checked.connect(self._on_update_checked)
        self._check_worker.failed.connect(self._on_update_check_failed)
        self._check_worker.start()

    def _on_update_checked(self, rel: ReleaseInfo) -> None:
        self.btn_check_update.setEnabled(True)
        self._latest_release = rel
        if is_newer_version(rel.version, APP_VERSION):
            size_mb = f" ({rel.asset_size / (1024 * 1024):.1f} MB)" if rel.asset_size > 0 else ""
            self.lbl_update_status.setText(
                f"✨ 发现新版本 {rel.tag_name}（当前 v{APP_VERSION}）{size_mb}，点击「一键下载并安装更新」即可无损覆盖升级。"
            )
            if rel.notes:
                self.update_notes_view.setPlainText(rel.notes)
                self.update_notes_view.show()
            if rel.asset_url:
                self.btn_download_update.show()
            if rel.html_url:
                self.btn_open_release.show()
        else:
            self.lbl_update_status.setText(f"✅ 当前 v{APP_VERSION} 已是最新版本（线上最新：{rel.tag_name or APP_VERSION}）。")

    def _on_update_check_failed(self, err: str) -> None:
        self.btn_check_update.setEnabled(True)
        self.lbl_update_status.setText(f"⚠️ {err}")
        self.btn_open_release.show()

    def _on_open_release_page(self) -> None:
        url = (self._latest_release.html_url if self._latest_release and self._latest_release.html_url else GITHUB_RELEASES_URL)
        QDesktopServices.openUrl(QUrl(url))

    def _on_download_update(self) -> None:
        rel = self._latest_release
        if not rel or not rel.asset_url:
            self._on_open_release_page()
            return
        if self._dl_worker is not None and self._dl_worker.isRunning():
            return

        self.btn_check_update.setEnabled(False)
        self.btn_download_update.setEnabled(False)
        self.update_progress.setValue(0)
        self.update_progress.show()
        self.lbl_update_status.setText(f"正在从 GitHub 下载 {rel.asset_name or 'Setup.exe'}...")

        self._dl_worker = UpdateDownloadWorker(rel.asset_url, rel.asset_name or f"GeminiIME-{rel.tag_name}-Setup.exe")
        self._dl_worker.progress.connect(self._on_download_progress)
        self._dl_worker.downloaded.connect(self._on_download_done)
        self._dl_worker.failed.connect(self._on_download_failed)
        self._dl_worker.start()

    def _on_download_progress(self, done: int, total: int) -> None:
        if total > 0:
            pct = max(0, min(100, int(done * 100 / total)))
            self.update_progress.setValue(pct)
            self.lbl_update_status.setText(
                f"正在下载更新安装包：{done / (1024 * 1024):.1f} / {total / (1024 * 1024):.1f} MB ({pct}%)"
            )
        else:
            self.lbl_update_status.setText(f"正在下载更新安装包：{done / (1024 * 1024):.1f} MB...")

    def _on_download_done(self, path: str) -> None:
        self.btn_check_update.setEnabled(True)
        self.btn_download_update.setEnabled(True)
        self.update_progress.setValue(100)
        self.lbl_update_status.setText(f"✅ 下载完成：{path}，正在启动安装向导执行无损升级...")
        if not launch_installer_executable(path):
            QMessageBox.warning(self, "未能自动启动安装程序", f"安装包已下载到：\n{path}\n\n请手动双击运行即可完成升级。")

    def _on_download_failed(self, err: str) -> None:
        self.btn_check_update.setEnabled(True)
        self.btn_download_update.setEnabled(True)
        self.update_progress.hide()
        self.lbl_update_status.setText(f"⚠️ {err}")
        self.btn_open_release.show()

    def _open_local_dir(self, folder: str) -> None:
        if folder and os.path.exists(folder):
            os.startfile(folder)
        else:
            QMessageBox.information(self, "目录不存在", f"目录尚未创建：{folder}")

    def _on_pick_update_installer(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择新版 Gemini 输入法安装包",
            BASE_DIR,
            "安装程序 (*.exe)",
        )
        if not path:
            return
        ok = launch_installer_executable(path)
        if not ok:
            QMessageBox.warning(self, "未能启动安装包", "未能自动启动所选安装包，请手动右键以管理员身份运行。")

    def _on_tsf_action(self, uninstall: bool) -> None:
        ok = run_tsf_installer(uninstall=uninstall)
        if not ok:
            QMessageBox.warning(self, "未能启动注册工具", "请手动右键以管理员身份运行安装/卸载脚本。")
        self._refresh_tsf_status()

    def _refresh_tsf_status(self) -> None:
        reg = is_tsf_registered()
        self.tsf_status_lbl.setText("状态：✅ 已注册系统键盘" if reg else "状态：未注册")

    def _save_privacy_settings(self) -> None:
        self.config.set("english_popup_enabled", self.chk_en_popup.isChecked(), save_now=False)
        self.config.set("auto_learn_enabled", self.chk_auto_learn.isChecked(), save_now=False)
        self.config.set("password_heuristic_enabled", self.chk_pwd_heuristic.isChecked(), save_now=False)
        self.config.set("fuzzy_pinyin_enabled", self.chk_fuzzy.isChecked(), save_now=False)
        self.config.set("numpad_mode", self.numpad_combo.currentData(), save_now=False)
        self.config.set("tsf_sync_enabled", self.chk_tsf_sync.isChecked(), save_now=False)
        self.config.set("show_status_bar", self.chk_status_bar.isChecked(), save_now=False)
        apps = [
            line.strip().lower()
            for line in self.ignored_edit.toPlainText().splitlines()
            if line.strip()
        ]
        self.config.set("ignored_apps", apps, save_now=False)
        self.config.set("autorun", self.chk_autorun.isChecked(), save_now=True)
        self.settings_applied.emit()
        QMessageBox.information(self, "已保存", "设置已保存并立即生效。")

    def sync_from_config(self) -> None:
        idx_t = self.theme_combo.findData(normalize_theme(self.config.get("theme", "dark")))
        if idx_t >= 0:
            self.theme_combo.setCurrentIndex(idx_t)
        idx_l = self.layout_combo.findData(self.config.get("layout", "horizontal"))
        if idx_l >= 0:
            self.layout_combo.setCurrentIndex(idx_l)
        self.anim_check.setChecked(bool(self.config.get("animation_enabled", True)))
        self._refresh_sprite_previews()

        self.chk_en_popup.setChecked(bool(self.config.get("english_popup_enabled", True)))
        self.chk_auto_learn.setChecked(bool(self.config.get("auto_learn_enabled", True)))
        self.chk_pwd_heuristic.setChecked(bool(self.config.get("password_heuristic_enabled", True)))
        self.chk_fuzzy.setChecked(bool(self.config.get("fuzzy_pinyin_enabled", False)))
        idx_n = self.numpad_combo.findData(self.config.get("numpad_mode", "raw_append"))
        if idx_n >= 0:
            self.numpad_combo.setCurrentIndex(idx_n)
        self.chk_tsf_sync.setChecked(bool(self.config.get("tsf_sync_enabled", True)))
        self._refresh_tsf_status()
        self.chk_status_bar.setChecked(bool(self.config.get("show_status_bar", True)))
        self.chk_autorun.setChecked(bool(self.config.get("autorun", False)))
        self.ignored_edit.setPlainText("\n".join(self.config.get("ignored_apps", [])))
