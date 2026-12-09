"""Cosmic Dark Sogou-style Windows GUI Setup Wizard for Gemini IME."""

from __future__ import annotations

import os
import sys

from PyQt6.QtCore import QPoint, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from installer.installer_core import (
    DriveInfo,
    default_install_dir,
    detect_dev_repo_dir,
    elevate_self,
    install_application,
    is_admin,
    launch_github_publish,
    launch_ime_non_elevated,
    list_available_drives,
    read_installed_info,
    resolve_browse_dir,
    resolve_installer_resource,
)
from version import APP_NAME, APP_VERSION

_UNSET = object()

SETUP_QSS = """
QDialog#setupRoot {
    background: transparent;
}
QFrame#cardFrame {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #141129, stop:1 #221A44);
    border: 1px solid #6B4FC4;
    border-radius: 14px;
    font-family: "Microsoft YaHei UI";
    color: #F4F2FF;
}
QLabel {
    color: #EDE9FE;
    background: transparent;
}
QLabel#heroTitle {
    font-size: 18px;
    font-weight: bold;
    color: #FFFFFF;
}
QLabel#heroSub {
    font-size: 12px;
    color: #C4B5FD;
}
QLabel#versionPill {
    background: rgba(139, 92, 246, 0.35);
    border: 1px solid #A78BFA;
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: bold;
    color: #FDE047;
}
QFrame#upgradeBanner {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(124,58,237,0.32), stop:1 rgba(236,72,153,0.28));
    border: 1px solid rgba(244, 114, 182, 0.55);
    border-radius: 8px;
}
QLabel#upgradeText {
    color: #FBCFE8;
    font-size: 12px;
}
QPushButton.driveBtn {
    background: #1B1638;
    border: 1px solid #4C3A85;
    border-radius: 7px;
    color: #CBD5E1;
    padding: 5px 10px;
    font-size: 12px;
}
QPushButton.driveBtn:hover {
    border-color: #A78BFA;
    color: #FFFFFF;
}
QPushButton.driveBtn[active="true"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #5B21B6, stop:1 #9D174D);
    border: 1px solid #F472B6;
    color: #FFFFFF;
    font-weight: bold;
}
QLineEdit#pathEdit {
    background: #100D22;
    border: 1px solid #5B4696;
    border-radius: 7px;
    padding: 7px 10px;
    color: #93C5FD;
    font-size: 12px;
}
QLineEdit#pathEdit:focus {
    border-color: #A78BFA;
}
QPushButton#browseBtn {
    background: #271E4D;
    border: 1px solid #6D52B8;
    border-radius: 7px;
    color: #EDE9FE;
    padding: 7px 14px;
    font-size: 12px;
}
QPushButton#browseBtn:hover {
    background: #352968;
    border-color: #C084FC;
}
QCheckBox {
    color: #DDD6FE;
    spacing: 8px;
    font-size: 12px;
    background: transparent;
}
QPushButton#primaryAction {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7C3AED, stop:1 #EC4899);
    border: none;
    border-radius: 10px;
    color: #FFFFFF;
    font-size: 15px;
    font-weight: bold;
    padding: 11px 28px;
}
QPushButton#primaryAction:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8B5CF6, stop:1 #F472B6);
}
QPushButton#winCtrl {
    background: transparent;
    border: none;
    color: #C4B5FD;
    font-size: 15px;
    font-weight: bold;
    border-radius: 6px;
}
QPushButton#winCtrl:hover {
    background: rgba(255, 255, 255, 0.14);
    color: #FFFFFF;
}
QProgressBar {
    background: #100D22;
    border: 1px solid #4C3A85;
    border-radius: 7px;
    height: 14px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk {
    border-radius: 6px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7C3AED, stop:0.5 #A855F7, stop:1 #EC4899);
}
"""


class InstallWorker(QThread):
    progress = pyqtSignal(int, str)
    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(
        self,
        payload_zip: str,
        dest_dir: str,
        register_tsf: bool,
        autorun: bool,
        start_menu: bool,
        desktop_shortcut: bool,
    ) -> None:
        super().__init__()
        self.payload_zip = payload_zip
        self.dest_dir = dest_dir
        self.register_tsf = register_tsf
        self.autorun = autorun
        self.start_menu = start_menu
        self.desktop_shortcut = desktop_shortcut

    def run(self) -> None:
        try:
            res = install_application(
                payload_zip=self.payload_zip,
                dest_dir=self.dest_dir,
                register_tsf=self.register_tsf,
                autorun=self.autorun,
                start_menu=self.start_menu,
                desktop_shortcut=self.desktop_shortcut,
                progress_cb=lambda pct, msg: self.progress.emit(pct, msg),
            )
            self.finished_ok.emit(res)
        except Exception as exc:
            self.failed.emit(str(exc))


class SetupWindow(QDialog):
    """Cosmic Dark multi-page installation wizard with drive picker and lossless upgrade."""

    def __init__(self, payload_zip: str | None = None, dev_repo_dir=_UNSET, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("setupRoot")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION} 安装向导")
        self.resize(620, 485)

        ico = resolve_installer_resource(os.path.join("assets", "gemini.ico"))
        if os.path.exists(ico):
            self.setWindowIcon(QIcon(ico))

        self.payload_zip = payload_zip or resolve_installer_resource(os.path.join("payload", "payload.zip"))
        if dev_repo_dir is _UNSET:
            self.dev_repo_dir: str | None = detect_dev_repo_dir()
        else:
            self.dev_repo_dir = str(dev_repo_dir).strip() or None
        self.installed_info = read_installed_info()
        self.drives: list[DriveInfo] = list_available_drives()
        self.drive_buttons: list[tuple[DriveInfo, QPushButton]] = []
        self._drag_origin: QPoint | None = None
        self._worker: InstallWorker | None = None
        self._install_result: dict = {}

        self.setStyleSheet(SETUP_QSS)
        self._build_ui()
        self._select_initial_path()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)

        self.card = QFrame()
        self.card.setObjectName("cardFrame")
        outer.addWidget(self.card)

        root = QVBoxLayout(self.card)
        root.setContentsMargins(22, 16, 22, 20)
        root.setSpacing(12)

        # ---- Top Header with Gemini Catgirl ----
        hdr = QHBoxLayout()
        hdr.setSpacing(14)

        avatar_lbl = QLabel()
        avatar_lbl.setFixedSize(64, 64)
        avatar_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for rel in (
            os.path.join("assets", "sprites", "gemini_avatar.png"),
            os.path.join("assets", "sprites", "gemini_normal.png"),
        ):
            sp = resolve_installer_resource(rel)
            if os.path.exists(sp):
                pm = QPixmap(sp)
                if not pm.isNull():
                    avatar_lbl.setPixmap(
                        pm.scaled(62, 62, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                    )
                    break

        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        lbl_title = QLabel(f"{APP_NAME} 安装向导")
        lbl_title.setObjectName("heroTitle")

        is_upgrade = bool(self.installed_info)
        old_ver = (self.installed_info or {}).get("Version", "")
        pill_txt = f"升级 v{old_ver or '?'} → v{APP_VERSION}" if is_upgrade else f"v{APP_VERSION} 星穹暗夜版"
        lbl_ver = QLabel(pill_txt)
        lbl_ver.setObjectName("versionPill")
        top_row.addWidget(lbl_title)
        top_row.addWidget(lbl_ver)
        top_row.addStretch()

        lbl_sub = QLabel("搜狗手感拼音 · 个人词库预输入记忆 · 自由拖拽候选框 · Win+Space 无缝切换")
        lbl_sub.setObjectName("heroSub")
        title_col.addLayout(top_row)
        title_col.addWidget(lbl_sub)

        ctrl_col = QVBoxLayout()
        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(4)
        btn_min = QPushButton("—")
        btn_min.setObjectName("winCtrl")
        btn_min.setFixedSize(28, 28)
        btn_min.clicked.connect(self.showMinimized)
        btn_close = QPushButton("×")
        btn_close.setObjectName("winCtrl")
        btn_close.setFixedSize(28, 28)
        btn_close.clicked.connect(self.reject)
        ctrl_row.addWidget(btn_min)
        ctrl_row.addWidget(btn_close)
        ctrl_col.addLayout(ctrl_row)
        ctrl_col.addStretch()

        hdr.addWidget(avatar_lbl)
        hdr.addLayout(title_col, 1)
        hdr.addLayout(ctrl_col)
        root.addLayout(hdr)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: rgba(167, 139, 250, 0.28);")
        root.addWidget(sep)

        # ---- Stacked Pages ----
        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)

        self._build_page_config()
        self._build_page_progress()
        self._build_page_done()

    def _build_page_config(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 2, 0, 0)
        lay.setSpacing(10)

        if self.installed_info:
            banner = QFrame()
            banner.setObjectName("upgradeBanner")
            bl = QHBoxLayout(banner)
            bl.setContentsMargins(12, 8, 12, 8)
            txt = QLabel(
                f"✨ 检测到已安装位置 ({self.installed_info['InstallDir']})：覆盖升级将 100% 保留您的记忆词库与皮肤配置"
            )
            txt.setObjectName("upgradeText")
            txt.setWordWrap(True)
            bl.addWidget(txt)
            lay.addWidget(banner)

        lbl_drv = QLabel("选择安装磁盘与目录（可自由选 C / D / 其他盘或任意文件夹）：")
        lbl_drv.setStyleSheet("font-weight: bold; color: #C4B5FD; font-size: 12px;")
        lay.addWidget(lbl_drv)

        drv_row = QHBoxLayout()
        drv_row.setSpacing(8)
        for d in self.drives:
            btn = QPushButton(f"{d.letter}:\\ (剩 {d.free_gb:.0f} GB)")
            btn.setProperty("class", "driveBtn")
            btn.setProperty("active", "false")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, info=d: self._on_pick_drive(info))
            drv_row.addWidget(btn)
            self.drive_buttons.append((d, btn))
        drv_row.addStretch()
        lay.addLayout(drv_row)

        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        self.path_edit = QLineEdit()
        self.path_edit.setObjectName("pathEdit")
        self.path_edit.textChanged.connect(self._sync_active_drive_button)
        btn_browse = QPushButton("浏览文件夹...")
        btn_browse.setObjectName("browseBtn")
        btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_browse.clicked.connect(self._on_browse)
        path_row.addWidget(self.path_edit, 1)
        path_row.addWidget(btn_browse)
        lay.addLayout(path_row)

        self.chk_tsf = QCheckBox("注册到 Windows 系统输入法列表（支持 Win+Space 与搜狗输入法切换）")
        self.chk_tsf.setChecked(True)
        self.chk_autorun = QCheckBox("开机自动静默就绪（无隐藏托盘图标）")
        self.chk_autorun.setChecked(True)
        self.chk_start_menu = QCheckBox("在开始菜单创建快捷方式与卸载入口")
        self.chk_start_menu.setChecked(True)
        self.chk_desktop = QCheckBox("创建桌面快捷方式")
        self.chk_desktop.setChecked(False)

        opts_col = QVBoxLayout()
        opts_col.setSpacing(6)
        for chk in (self.chk_tsf, self.chk_autorun, self.chk_start_menu, self.chk_desktop):
            opts_col.addWidget(chk)
        lay.addLayout(opts_col)
        lay.addStretch()

        bottom = QHBoxLayout()
        lbl_note = QLabel("词库与设置独立保存在本地数据目录，后续覆盖更新不丢失")
        lbl_note.setStyleSheet("font-size: 11px; color: #94A3B8;")
        self.btn_install = QPushButton("立即升级更新" if self.installed_info else "立即安装")
        self.btn_install.setObjectName("primaryAction")
        self.btn_install.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_install.clicked.connect(self._start_install)
        bottom.addWidget(lbl_note)
        bottom.addStretch()
        bottom.addWidget(self.btn_install)
        lay.addLayout(bottom)

        self.pages.addWidget(page)

    def _build_page_progress(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(10, 24, 10, 16)
        lay.setSpacing(14)

        lay.addStretch()
        self.lbl_prog_title = QLabel("正在安装 Gemini 智能输入法，请稍候...")
        self.lbl_prog_title.setStyleSheet("font-size: 15px; font-weight: bold; color: #FFFFFF;")
        self.lbl_prog_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        self.lbl_prog_step = QLabel("正在初始化安装流程...")
        self.lbl_prog_step.setStyleSheet("font-size: 12px; color: #C4B5FD;")
        self.lbl_prog_step.setAlignment(Qt.AlignmentFlag.AlignCenter)

        lay.addWidget(self.lbl_prog_title)
        lay.addWidget(self.progress_bar)
        lay.addWidget(self.lbl_prog_step)
        lay.addStretch()
        self.pages.addWidget(page)

    def _build_page_done(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 18, 8, 8)
        lay.setSpacing(12)

        lay.addStretch()
        self.lbl_done_title = QLabel("✨ 安装成功！")
        self.lbl_done_title.setStyleSheet("font-size: 18px; font-weight: bold; color: #FDE047;")
        self.lbl_done_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl_done_detail = QLabel("")
        self.lbl_done_detail.setStyleSheet("font-size: 12px; color: #E2E8F0; line-height: 150%;")
        self.lbl_done_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_done_detail.setWordWrap(True)

        self.chk_launch_now = QCheckBox("完成后立即启动 Gemini 智能输入法")
        self.chk_launch_now.setChecked(True)

        chk_row = QHBoxLayout()
        chk_row.addStretch()
        chk_row.addWidget(self.chk_launch_now)
        chk_row.addStretch()

        self.dev_sync_box = QFrame()
        self.dev_sync_box.setObjectName("upgradeBanner")
        dev_lay = QVBoxLayout(self.dev_sync_box)
        dev_lay.setContentsMargins(12, 8, 12, 10)
        dev_lay.setSpacing(6)

        self.chk_sync_github = QCheckBox(f"同时推送源码并发布 v{APP_VERSION} 到 GitHub（仅开发者本机显示）")
        self.chk_sync_github.setChecked(True)
        self.edit_release_notes = QLineEdit()
        self.edit_release_notes.setObjectName("pathEdit")
        self.edit_release_notes.setPlaceholderText("可选：填写本次 GitHub Release 更新说明（留空使用默认说明）")
        self.chk_sync_github.toggled.connect(self.edit_release_notes.setEnabled)

        dev_lay.addWidget(self.chk_sync_github)
        dev_lay.addWidget(self.edit_release_notes)
        self.dev_sync_box.setVisible(bool(self.dev_repo_dir))

        lay.addWidget(self.lbl_done_title)
        lay.addWidget(self.lbl_done_detail)
        lay.addLayout(chk_row)
        lay.addWidget(self.dev_sync_box)
        lay.addStretch()

        btn_row = QHBoxLayout()
        btn_finish = QPushButton("完成")
        btn_finish.setObjectName("primaryAction")
        btn_finish.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_finish.clicked.connect(self._on_finish)
        btn_row.addStretch()
        btn_row.addWidget(btn_finish)
        btn_row.addStretch()
        lay.addLayout(btn_row)
        self.pages.addWidget(page)

    def _select_initial_path(self) -> None:
        self.path_edit.setText(default_install_dir())
        self._sync_active_drive_button()

    def _sync_active_drive_button(self) -> None:
        drive, _ = os.path.splitdrive(self.path_edit.text().strip())
        cur_letter = drive.rstrip(":").upper()
        for info, btn in self.drive_buttons:
            is_act = info.letter.upper() == cur_letter
            btn.setProperty("active", "true" if is_act else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _on_pick_drive(self, info: DriveInfo) -> None:
        if info.letter.upper() == "C":
            base = os.environ.get("ProgramFiles", r"C:\Program Files")
            target = os.path.join(base, "GeminiIME")
        else:
            target = os.path.join(info.root, "GeminiIME")
        self.path_edit.setText(target)

    def _on_browse(self) -> None:
        start_dir = self.path_edit.text().strip() or default_install_dir()
        if not os.path.exists(start_dir):
            parent = os.path.dirname(start_dir)
            start_dir = parent if os.path.exists(parent) else "C:\\"
        chosen = QFileDialog.getExistingDirectory(self, "选择安装位置", start_dir)
        if chosen:
            self.path_edit.setText(resolve_browse_dir(chosen))

    def _start_install(self) -> None:
        dest = self.path_edit.text().strip()
        if not dest:
            QMessageBox.warning(self, "路径无效", "请选择或输入有效的安装路径。")
            return
        if not os.path.exists(self.payload_zip):
            QMessageBox.critical(self, "安装包异常", f"找不到内嵌安装数据包：{self.payload_zip}")
            return

        self.pages.setCurrentIndex(1)
        self._worker = InstallWorker(
            payload_zip=self.payload_zip,
            dest_dir=dest,
            register_tsf=self.chk_tsf.isChecked(),
            autorun=self.chk_autorun.isChecked(),
            start_menu=self.chk_start_menu.isChecked(),
            desktop_shortcut=self.chk_desktop.isChecked(),
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_install_ok)
        self._worker.failed.connect(self._on_install_failed)
        self._worker.start()

    def _on_progress(self, pct: int, msg: str) -> None:
        self.progress_bar.setValue(pct)
        self.lbl_prog_step.setText(msg)

    def _on_install_ok(self, res: dict) -> None:
        self._install_result = res
        dest = res.get("install_dir", "")
        data_dir = res.get("user_data_dir", "")
        upgraded = res.get("upgraded_from", "")
        self.lbl_done_title.setText(f"✨ 升级成功 (v{APP_VERSION})" if upgraded else f"✨ 安装成功 (v{APP_VERSION})")
        self.lbl_done_detail.setText(
            f"安装目录：{dest}\n"
            f"个人词库与设置目录：{data_dir}\n"
            f"可在 Windows 中按 Win + Space 与搜狗输入法自由切换。"
        )
        self.pages.setCurrentIndex(2)

    def _on_install_failed(self, err: str) -> None:
        QMessageBox.critical(self, "安装失败", f"安装过程中遇到错误：\n{err}")
        self.pages.setCurrentIndex(0)

    def _on_finish(self) -> None:
        if self.chk_launch_now.isChecked():
            exe = self._install_result.get("exe_path", "")
            if exe:
                launch_ime_non_elevated(exe)
        if self.dev_repo_dir and self.chk_sync_github.isChecked():
            notes = self.edit_release_notes.text().strip()
            launch_github_publish(self.dev_repo_dir, APP_VERSION, notes)
        self.accept()

    # Frameless drag support
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_origin is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_origin)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_origin = None
        super().mouseReleaseEvent(event)


def main() -> int:
    smoke = "--smoke-test" in sys.argv
    if not smoke and not is_admin():
        elevate_self()
        return 0

    app = QApplication(sys.argv)
    win = SetupWindow()
    win.show()
    if smoke:
        QTimer.singleShot(250, win.close)
        return app.exec()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
