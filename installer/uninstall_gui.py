"""Cosmic Dark GUI uninstaller invoked by GeminiIME.exe --uninstall."""

from __future__ import annotations

import os
import sys

from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from config import BASE_DIR, resolve_resource_path
from installer.installer_core import (
    elevate_self,
    is_admin,
    read_installed_info,
    uninstall_application,
)
from version import APP_NAME, APP_VERSION

UNINSTALL_QSS = """
QDialog {
    background-color: #16142C;
    color: #F4F2FF;
    font-family: "Microsoft YaHei UI";
}
QLabel#uTitle { font-size: 16px; font-weight: bold; color: #FFFFFF; }
QLabel#uPath { font-size: 12px; color: #93C5FD; }
QCheckBox { color: #DDD6FE; spacing: 8px; font-size: 12px; }
QPushButton {
    background: #271E4D;
    border: 1px solid #5B4696;
    border-radius: 8px;
    color: #EDE9FE;
    padding: 8px 18px;
    font-size: 13px;
}
QPushButton:hover { background: #352968; }
QPushButton#dangerBtn {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #BE123C, stop:1 #9333EA);
    border: none;
    color: #FFFFFF;
    font-weight: bold;
}
QProgressBar {
    background: #100D22;
    border: 1px solid #4C3A85;
    border-radius: 6px;
    height: 12px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk {
    border-radius: 5px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #EC4899, stop:1 #7C3AED);
}
"""


class UninstallWorker(QThread):
    progress = pyqtSignal(int, str)
    finished_ok = pyqtSignal()
    failed = pyqtSignal(str)

    def __init__(self, install_dir: str, keep_user_data: bool) -> None:
        super().__init__()
        self.install_dir = install_dir
        self.keep_user_data = keep_user_data

    def run(self) -> None:
        try:
            uninstall_application(
                install_dir=self.install_dir,
                keep_user_data=self.keep_user_data,
                progress_cb=lambda pct, msg: self.progress.emit(pct, msg),
            )
            self.finished_ok.emit()
        except Exception as exc:
            self.failed.emit(str(exc))


class UninstallDialog(QDialog):
    """Confirmation dialog and progress runner for uninstalling Gemini IME."""

    def __init__(self, install_dir: str | None = None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"卸载 {APP_NAME}")
        self.resize(450, 260)
        self.setStyleSheet(UNINSTALL_QSS)

        ico = resolve_resource_path(os.path.join("assets", "gemini.ico"))
        if os.path.exists(ico):
            self.setWindowIcon(QIcon(ico))

        info = read_installed_info() or {}
        self.install_dir = install_dir or info.get("InstallDir") or BASE_DIR
        self._worker: UninstallWorker | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)

        lbl_title = QLabel(f"确定要卸载 {APP_NAME} (v{APP_VERSION}) 吗？")
        lbl_title.setObjectName("uTitle")
        lbl_path = QLabel(f"安装位置：{self.install_dir}")
        lbl_path.setObjectName("uPath")
        lbl_path.setWordWrap(True)

        self.chk_keep_data = QCheckBox("保留我的个人记忆词库、邮箱快捷词与皮肤配置（推荐，重装不丢失）")
        self.chk_keep_data.setChecked(True)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.hide()

        self.lbl_status = QLabel("")
        self.lbl_status.setStyleSheet("font-size: 12px; color: #C4B5FD;")

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_confirm = QPushButton("确认卸载")
        self.btn_confirm.setObjectName("dangerBtn")
        self.btn_confirm.clicked.connect(self._on_confirm)
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_confirm)

        lay.addWidget(lbl_title)
        lay.addWidget(lbl_path)
        lay.addWidget(self.chk_keep_data)
        lay.addWidget(self.progress)
        lay.addWidget(self.lbl_status)
        lay.addStretch()
        lay.addLayout(btn_row)

    def _on_confirm(self) -> None:
        self.btn_confirm.setEnabled(False)
        self.btn_cancel.setEnabled(False)
        self.chk_keep_data.setEnabled(False)
        self.progress.show()
        self._worker = UninstallWorker(self.install_dir, self.chk_keep_data.isChecked())
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_progress(self, pct: int, msg: str) -> None:
        self.progress.setValue(pct)
        self.lbl_status.setText(msg)

    def _on_done(self) -> None:
        QMessageBox.information(self, "卸载完成", f"已成功卸载 {APP_NAME}。")
        self.accept()

    def _on_failed(self, err: str) -> None:
        QMessageBox.critical(self, "卸载失败", f"卸载过程中出错：\n{err}")
        self.btn_confirm.setEnabled(True)
        self.btn_cancel.setEnabled(True)


def run_uninstaller_gui() -> int:
    smoke = "--smoke-test" in sys.argv
    quiet = "--quiet" in sys.argv
    if not smoke and not is_admin():
        elevate_self(sys.argv[1:])
        return 0

    if quiet:
        info = read_installed_info() or {}
        uninstall_application(info.get("InstallDir") or BASE_DIR, keep_user_data=True)
        return 0

    app = QApplication.instance() or QApplication(sys.argv)
    dlg = UninstallDialog()
    dlg.show()
    if smoke:
        QTimer.singleShot(250, dlg.close)
        return app.exec()
    return app.exec()
