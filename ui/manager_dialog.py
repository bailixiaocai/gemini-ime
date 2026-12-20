"""Modern sidebar-based settings, visual memory manager, and theme customizer for Gemini IME."""

from __future__ import annotations

import datetime
import os
from typing import Optional

from PyQt6.QtCore import QPoint, QRectF, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QDesktopServices,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from config import (
    BASE_DIR,
    DATA_DIR,
    DEFAULT_CONFIG,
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
from ui.candidate_window import draw_gemini_star
from version import APP_NAME, APP_VERSION, GITHUB_RELEASES_URL, GITHUB_REPO_URL
from win32_bridge.tsf_bridge import is_tsf_registered, run_tsf_installer

KIND_LABELS = {
    "all": "全部类型",
    "email": "邮箱",
    "url": "网址",
    "english": "英文",
    "chinese": "中文",
    "custom": "自定义",
}

KIND_BADGE_COLORS = {
    "email": "#38BDF8",
    "url": "#34D399",
    "english": "#FBBF24",
    "chinese": "#C084FC",
    "custom": "#F472B6",
}

PAGE_META: list[tuple[str, str, str, str]] = [
    ("memory", "✦  记忆词库", "记忆词库管理", "管理自动学习与手动置顶的常用邮箱、网址、短语，支持双击编辑与右键快捷操作"),
    ("skin", "🎨  皮肤外观", "皮肤与外观定制", "一键切换内置双暗夜主题、候选框排版方向与专属立绘素材，所有修改即时生效"),
    ("input", "⌨  输入习惯", "输入习惯与系统集成", "自定义每页候选数量、模糊音、小键盘行为、桌面悬浮条及 Windows 系统输入法联动"),
    ("privacy", "🛡  隐私安全", "隐私保护与忽略名单", "所有词库 100% 离线存储在本地；密码框与忽略名单内的应用自动直出不记录"),
    ("shortcuts", "⚡  快捷键", "全局与选词快捷键", "熟悉常用按键组合，打字、选词、展开更多候选与管理记忆词条更顺手"),
    ("update", "🚀  关于更新", "版本信息与无损升级", "查看安装与本地数据路径，在线检测 GitHub 最新版本并保留个人词库一键升级"),
]


def _build_qss(is_zodiac: bool) -> str:
    if is_zodiac:
        bg_main = "#0A1022"
        bg_side = "#070C1A"
        bg_card = "#101935"
        bg_input = "#090F22"
        bg_hover = "#182750"
        border = "#243B6E"
        border_hi = "#7DD3FC"
        text_main = "#E8F2FF"
        text_muted = "#8EA8D6"
        accent_title = "#7DD3FC"
        nav_sel_bg = "qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 rgba(37,99,235,0.36), stop:1 rgba(99,102,241,0.16))"
        nav_sel_border = "#38BDF8"
        pri_grad = "qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #2563EB, stop:1 #6366F1)"
        btn_bg = "#152348"
        tbl_alt = "#0D152E"
        tbl_sel = "#1E3A8A"
        hdr_bg = "#132042"
        hdr_fg = "#FDE68A"
        key_bg = "#16254C"
        key_border = "#3B5BA5"
        toast_bg = "rgba(14, 116, 144, 0.35)"
        toast_fg = "#7DD3FC"
        toast_bd = "#38BDF8"
    else:
        bg_main = "#15122A"
        bg_side = "#100D22"
        bg_card = "#1E193A"
        bg_input = "#120F25"
        bg_hover = "#2E2559"
        border = "#443475"
        border_hi = "#E879F9"
        text_main = "#F5F2FF"
        text_muted = "#B3A5D9"
        accent_title = "#F9A8D4"
        nav_sel_bg = "qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 rgba(124,58,237,0.42), stop:1 rgba(236,72,153,0.18))"
        nav_sel_border = "#EC4899"
        pri_grad = "qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #7C3AED, stop:1 #EC4899)"
        btn_bg = "#28204D"
        tbl_alt = "#181430"
        tbl_sel = "#5B21B6"
        hdr_bg = "#241D46"
        hdr_fg = "#FDE047"
        key_bg = "#2A2152"
        key_border = "#6D54B5"
        toast_bg = "rgba(124, 58, 237, 0.32)"
        toast_fg = "#F9A8D4"
        toast_bd = "#EC4899"

    return f"""
    QDialog {{
        background-color: {bg_main};
        color: {text_main};
        font-family: "Microsoft YaHei UI";
        font-size: 13px;
    }}
    QFrame#sidebar {{
        background-color: {bg_side};
        border-right: 1px solid {border};
    }}
    QLabel#brandTitle {{
        font-size: 15px;
        font-weight: bold;
        color: {text_main};
    }}
    QLabel#versionPill {{
        background: {btn_bg};
        color: {hdr_fg};
        border: 1px solid {border};
        border-radius: 9px;
        padding: 1px 9px;
        font-size: 11px;
        font-weight: bold;
    }}
    QPushButton#navBtn {{
        text-align: left;
        padding: 10px 14px;
        border-radius: 8px;
        border: 1px solid transparent;
        background: transparent;
        color: {text_muted};
        font-size: 13px;
        font-weight: 500;
    }}
    QPushButton#navBtn:hover {{
        background: {bg_hover};
        color: {text_main};
    }}
    QPushButton#navBtn:checked {{
        background: {nav_sel_bg};
        border-left: 3px solid {nav_sel_border};
        border-top: 1px solid {border};
        border-right: 1px solid {border};
        border-bottom: 1px solid {border};
        color: #FFFFFF;
        font-weight: bold;
    }}
    QLabel#pageTitle {{
        font-size: 19px;
        font-weight: bold;
        color: {text_main};
    }}
    QLabel#pageSub {{
        font-size: 12px;
        color: {text_muted};
    }}
    QLabel#savedToast {{
        background: {toast_bg};
        color: {toast_fg};
        border: 1px solid {toast_bd};
        border-radius: 11px;
        padding: 3px 12px;
        font-size: 12px;
        font-weight: bold;
    }}
    QFrame#card {{
        background-color: {bg_card};
        border: 1px solid {border};
        border-radius: 10px;
    }}
    QLabel#cardTitle {{
        font-size: 13px;
        font-weight: bold;
        color: {accent_title};
    }}
    QLabel#mutedText {{
        font-size: 12px;
        color: {text_muted};
    }}
    QLabel#countPill {{
        background: {btn_bg};
        color: {accent_title};
        border: 1px solid {border};
        border-radius: 11px;
        padding: 4px 11px;
        font-size: 12px;
        font-weight: bold;
    }}
    QLineEdit, QComboBox, QPlainTextEdit {{
        background: {bg_input};
        color: {text_main};
        border: 1px solid {border};
        border-radius: 7px;
        padding: 6px 10px;
        selection-background-color: {tbl_sel};
    }}
    QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{
        border: 1px solid {border_hi};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QComboBox QAbstractItemView {{
        background: {bg_card};
        color: {text_main};
        border: 1px solid {border_hi};
        selection-background-color: {tbl_sel};
    }}
    QTableWidget {{
        background-color: {bg_input};
        alternate-background-color: {tbl_alt};
        color: {text_main};
        border: 1px solid {border};
        border-radius: 8px;
        selection-background-color: {tbl_sel};
        selection-color: #FFFFFF;
        outline: none;
    }}
    QHeaderView::section {{
        background-color: {hdr_bg};
        color: {hdr_fg};
        border: none;
        border-bottom: 1px solid {border};
        padding: 7px 6px;
        font-weight: bold;
        font-size: 12px;
    }}
    QListWidget {{
        background-color: {bg_input};
        alternate-background-color: {tbl_alt};
        color: {text_main};
        border: 1px solid {border};
        border-radius: 8px;
        padding: 4px;
        outline: none;
    }}
    QListWidget::item {{
        padding: 6px 10px;
        border-radius: 5px;
    }}
    QListWidget::item:selected {{
        background: {tbl_sel};
        color: #FFFFFF;
    }}
    QPushButton {{
        background: {btn_bg};
        color: {text_main};
        border: 1px solid {border};
        border-radius: 7px;
        padding: 6px 13px;
    }}
    QPushButton:hover {{
        background: {bg_hover};
        border-color: {border_hi};
    }}
    QPushButton#miniBtn {{
        padding: 4px 9px;
        font-size: 12px;
        border-radius: 6px;
    }}
    QPushButton#segBtn {{
        padding: 6px 14px;
        border-radius: 7px;
        font-weight: 500;
    }}
    QPushButton#segBtn:checked {{
        background: {pri_grad};
        border: none;
        color: #FFFFFF;
        font-weight: bold;
    }}
    QPushButton#primaryBtn {{
        background: {pri_grad};
        border: none;
        color: #FFFFFF;
        font-weight: bold;
        padding: 7px 15px;
    }}
    QPushButton#primaryBtn:hover {{
        opacity: 0.94;
    }}
    QPushButton#dangerBtn {{
        background: #3F192B;
        border: 1px solid #9F1239;
        color: #FECDD3;
    }}
    QPushButton#dangerBtn:hover {{
        background: #581C37;
        border-color: #FB7185;
    }}
    QLabel#keycap {{
        background: {key_bg};
        color: #FFFFFF;
        border: 1px solid {key_border};
        border-bottom: 2px solid {key_border};
        border-radius: 6px;
        padding: 3px 9px;
        font-family: "Segoe UI", "Microsoft YaHei UI";
        font-size: 12px;
        font-weight: bold;
    }}
    QCheckBox {{
        spacing: 9px;
        color: {text_main};
    }}
    QProgressBar {{
        background: {bg_input};
        border: 1px solid {border};
        border-radius: 6px;
        text-align: center;
        color: #FFFFFF;
        height: 16px;
    }}
    QProgressBar::chunk {{
        background: {pri_grad};
        border-radius: 5px;
    }}
    """


ZODIAC_DARK_QSS = _build_qss(True)
DARK_QSS = _build_qss(False)


def _make_circular_avatar(theme: str, custom_sprites: dict, size: int = 58) -> QPixmap:
    """Render a crisp 2x supersampled circular theme avatar with glowing ring."""
    dpr = 2
    px_size = size * dpr
    out = QPixmap(px_size, px_size)
    out.fill(Qt.GlobalColor.transparent)

    is_zodiac = normalize_theme(theme) == "gemini_dark"
    lookup = "cand_portrait_zodiac" if is_zodiac else "avatar"
    path = resolve_sprite_path(lookup, custom_sprites)
    if not path or not os.path.exists(path):
        path = resolve_sprite_path("cand_portrait_dark" if not is_zodiac else "cand_portrait", custom_sprites)

    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    pad = 3.0 * dpr
    circle_rect = QRectF(pad, pad, px_size - pad * 2, px_size - pad * 2)
    clip = QPainterPath()
    clip.addEllipse(circle_rect)
    p.save()
    p.setClipPath(clip)
    src = QPixmap(path) if (path and os.path.exists(path)) else QPixmap()
    if not src.isNull():
        sw, sh = float(src.width()), float(src.height())
        side = min(sw, sh)
        sx = (sw - side) / 2.0
        sy = 0.0
        p.drawPixmap(circle_rect, src, QRectF(sx, sy, side, side))
    else:
        p.fillRect(circle_rect, QColor(30, 44, 98) if is_zodiac else QColor(68, 42, 118))
    p.restore()

    ring_c = QColor(125, 211, 252, 225) if is_zodiac else QColor(236, 72, 153, 225)
    p.setPen(QPen(ring_c, 1.8 * dpr))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(circle_rect)
    p.end()

    out.setDevicePixelRatio(float(dpr))
    return out


def _make_rounded_preview(path: str, target_w: int, target_h: int, radius: float = 8.0) -> QPixmap:
    """Render an aspect-fill center-cropped rounded preview pixmap at 2x HiDPI with zero black bars."""
    dpr = 2
    pw, ph = target_w * dpr, target_h * dpr
    out = QPixmap(pw, ph)
    out.fill(Qt.GlobalColor.transparent)
    src = QPixmap(path)
    if src.isNull():
        return out

    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    rect = QRectF(0.0, 0.0, float(pw), float(ph))
    clip = QPainterPath()
    clip.addRoundedRect(rect, radius * dpr, radius * dpr)
    p.setClipPath(clip)

    sw, sh = float(src.width()), float(src.height())
    if (sw / max(1.0, sh)) > (pw / max(1.0, ph)):
        crop_h = sh
        crop_w = sh * (pw / float(ph))
        sx = (sw - crop_w) / 2.0
        sy = 0.0
    else:
        crop_w = sw
        crop_h = sw * (ph / float(pw))
        sx = 0.0
        sy = (sh - crop_h) / 2.0

    p.drawPixmap(rect, src, QRectF(sx, sy, crop_w, crop_h))
    p.end()
    out.setDevicePixelRatio(float(dpr))
    return out


class ThemePreviewCard(QFrame):
    """Clickable visual theme card rendering a live miniature candidate bar preview."""

    clicked = pyqtSignal(str)

    def __init__(self, theme_key: str, title: str, subtitle: str, parent=None) -> None:
        super().__init__(parent)
        self.theme_key = theme_key
        self.title = title
        self.subtitle = subtitle
        self.selected: bool = False
        self._hovered: bool = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(130)

        is_zodiac = theme_key == "gemini_dark"
        p_key = "cand_portrait_zodiac" if is_zodiac else "cand_portrait_dark"
        c_key = "chibi_peek_zodiac" if is_zodiac else "chibi_peek"
        p_path = resolve_sprite_path(p_key)
        c_path = resolve_sprite_path(c_key)
        self._portrait_pm = QPixmap(p_path) if (p_path and os.path.exists(p_path)) else QPixmap()
        self._chibi_pm = QPixmap(c_path) if (c_path and os.path.exists(c_path)) else QPixmap()

    def set_selected(self, sel: bool) -> None:
        if self.selected != sel:
            self.selected = sel
            self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.theme_key)
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        is_zodiac = self.theme_key == "gemini_dark"
        r = QRectF(1.5, 1.5, self.width() - 3.0, self.height() - 3.0)

        # Card outer background & selection border
        bg_c = QColor(14, 23, 52) if is_zodiac else QColor(28, 22, 54)
        p.setBrush(bg_c)
        if self.selected:
            hi_c = QColor(56, 189, 248) if is_zodiac else QColor(236, 72, 153)
            p.setPen(QPen(hi_c, 2.0))
        elif self._hovered:
            hi_c = QColor(125, 211, 252, 160) if is_zodiac else QColor(192, 132, 252, 160)
            p.setPen(QPen(hi_c, 1.3))
        else:
            bd_c = QColor(38, 60, 112) if is_zodiac else QColor(72, 54, 122)
            p.setPen(QPen(bd_c, 1.0))
        p.drawRoundedRect(r, 10.0, 10.0)

        # Miniature candidate window mockup in upper area
        mock = QRectF(14.0, 12.0, self.width() - 28.0, 66.0)
        mock_clip = QPainterPath()
        mock_clip.addRoundedRect(mock, 8.0, 8.0)
        p.save()
        p.setClipPath(mock_clip)

        fg = QLinearGradient(mock.topLeft(), mock.bottomRight())
        if is_zodiac:
            fg.setColorAt(0.0, QColor(13, 21, 50))
            fg.setColorAt(1.0, QColor(30, 44, 98))
        else:
            fg.setColorAt(0.0, QColor(44, 34, 88))
            fg.setColorAt(1.0, QColor(88, 50, 142))
        p.fillRect(mock, fg)

        port_w = 60.0
        pr = QRectF(mock.right() - port_w, mock.top(), port_w, mock.height())
        if not self._portrait_pm.isNull():
            sw, sh = float(self._portrait_pm.width()), float(self._portrait_pm.height())
            side = min(sw, sh)
            p.drawPixmap(pr, self._portrait_pm, QRectF((sw - side) / 2.0, 0.0, side, side))

        inner = QRectF(mock.left() + 4.0, mock.top() + 4.0, mock.width() - port_w - 6.0, mock.height() - 8.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(9, 15, 36) if is_zodiac else QColor(19, 16, 38))
        p.drawRoundedRect(inner, 5.0, 5.0)

        div_y = inner.top() + 25.0
        p.setPen(QPen(QColor(125, 211, 252, 95) if is_zodiac else QColor(167, 139, 250, 105), 1.0))
        p.drawLine(int(inner.left() + 6), int(div_y), int(inner.right() - 6), int(div_y))

        # Mini query text & constellation/stars
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        p.setPen(QColor(125, 211, 252) if is_zodiac else QColor(147, 197, 253))
        p.drawText(QRectF(inner.left() + 8, inner.top() + 2, 70, 22), Qt.AlignmentFlag.AlignVCenter, "gemini|")

        if not self._chibi_pm.isNull() and inner.width() > 140:
            ch = 25.0
            cw = ch * self._chibi_pm.width() / max(1, self._chibi_pm.height())
            cx = inner.left() + inner.width() * 0.62 - cw / 2.0
            p.drawPixmap(
                QRectF(cx, div_y - ch + 1.5, cw, ch),
                self._chibi_pm,
                QRectF(0.0, 0.0, float(self._chibi_pm.width()), float(self._chibi_pm.height())),
            )

        s1 = QColor(125, 211, 252) if is_zodiac else QColor(253, 224, 71)
        s2 = QColor(253, 230, 138) if is_zodiac else QColor(244, 114, 182)
        draw_gemini_star(p, inner.right() - 12.0, inner.top() + 10.0, 3.8, s1, s2)

        # Mini candidate pills
        sel_pill = QRectF(inner.left() + 6.0, div_y + 4.0, 54.0, 23.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(56, 189, 248, 58) if is_zodiac else QColor(139, 92, 246, 72))
        p.drawRoundedRect(sel_pill, 4.0, 4.0)

        p.setFont(QFont("Microsoft YaHei UI", 9))
        p.setPen(QColor(125, 211, 252) if is_zodiac else QColor(196, 181, 253))
        p.drawText(sel_pill, Qt.AlignmentFlag.AlignCenter, "1 星辰")
        p.setPen(QColor(232, 242, 255))
        p.drawText(
            QRectF(sel_pill.right() + 8.0, div_y + 4.0, 110.0, 23.0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            "2 双子   3 夜空",
        )
        p.restore()

        p.setPen(QPen(QColor(125, 211, 252, 155) if is_zodiac else QColor(186, 148, 255, 165), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(mock, 8.0, 8.0)

        # Card footer: Title + Subtitle + Active badge
        p.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold))
        p.setPen(QColor(240, 246, 255))
        p.drawText(QRectF(15.0, 84.0, self.width() - 105.0, 20.0), Qt.AlignmentFlag.AlignVCenter, self.title)

        p.setFont(QFont("Microsoft YaHei UI", 8))
        p.setPen(QColor(142, 168, 214) if is_zodiac else QColor(179, 165, 217))
        p.drawText(QRectF(15.0, 103.0, self.width() - 30.0, 18.0), Qt.AlignmentFlag.AlignVCenter, self.subtitle)

        if self.selected:
            badge = QRectF(self.width() - 82.0, 85.0, 68.0, 21.0)
            bg_grad = QLinearGradient(badge.topLeft(), badge.topRight())
            if is_zodiac:
                bg_grad.setColorAt(0.0, QColor(37, 99, 235))
                bg_grad.setColorAt(1.0, QColor(99, 102, 241))
            else:
                bg_grad.setColorAt(0.0, QColor(124, 58, 237))
                bg_grad.setColorAt(1.0, QColor(236, 72, 153))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(bg_grad))
            p.drawRoundedRect(badge, 10.0, 10.0)
            p.setFont(QFont("Microsoft YaHei UI", 8, QFont.Weight.Bold))
            p.setPen(QColor(255, 255, 255))
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, "✓ 使用中")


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
    """Modern 6-page sidebar settings & predictive memory management window."""

    settings_applied = pyqtSignal()

    def __init__(self, config: ConfigManager, memory_store: MemoryStore, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self.memory_store = memory_store
        self.setWindowTitle(f"{APP_NAME} · 设置与词库中心")
        self.resize(940, 620)
        self.setMinimumSize(880, 580)
        ico = resolve_resource_path(os.path.join("assets", "gemini.ico"))
        if os.path.exists(ico):
            self.setWindowIcon(QIcon(ico))

        self._syncing_ui: bool = False
        self._sprite_previews: dict[str, QLabel] = {}
        self.theme_cards: dict[str, ThemePreviewCard] = {}
        self.nav_buttons: list[QPushButton] = []
        self._latest_release: Optional[ReleaseInfo] = None
        self._check_worker: Optional[UpdateCheckWorker] = None
        self._dl_worker: Optional[UpdateDownloadWorker] = None

        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.setInterval(1500)
        self._toast_timer.timeout.connect(self._hide_saved_toast)

        self._build_ui()
        self.apply_theme()
        self.refresh_memory_table()
        self.sync_from_config()

    @staticmethod
    def _make_card() -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 13, 16, 14)
        lay.setSpacing(10)
        return card, lay

    def _flash_saved_toast(self, text: str = "✓ 已保存并生效") -> None:
        if self._syncing_ui:
            return
        self.toast_lbl.setText(text)
        self.toast_lbl.show()
        self._toast_timer.start()

    def _hide_saved_toast(self) -> None:
        self.toast_lbl.hide()

    def apply_theme(self) -> None:
        theme = normalize_theme(self.config.get("theme", "dark"))
        self.setStyleSheet(ZODIAC_DARK_QSS if theme == "gemini_dark" else DARK_QSS)
        custom = self.config.get("custom_sprites", {})
        av_pm = _make_circular_avatar(theme, custom, size=56)
        self.sidebar_avatar.setPixmap(av_pm)
        if hasattr(self, "about_avatar"):
            self.about_avatar.setPixmap(_make_circular_avatar(theme, custom, size=62))
        for key, card in self.theme_cards.items():
            card.set_selected(key == theme)

    def _build_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---- Left Sidebar ----
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(206)
        s_lay = QVBoxLayout(sidebar)
        s_lay.setContentsMargins(14, 18, 14, 16)
        s_lay.setSpacing(6)

        # Brand profile header
        brand_box = QVBoxLayout()
        brand_box.setSpacing(6)
        self.sidebar_avatar = QLabel()
        self.sidebar_avatar.setFixedSize(58, 58)
        self.sidebar_avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)

        lbl_brand = QLabel("Gemini 输入法")
        lbl_brand.setObjectName("brandTitle")
        lbl_brand.setAlignment(Qt.AlignmentFlag.AlignCenter)

        ver_pill = QLabel(f"v{APP_VERSION}")
        ver_pill.setObjectName("versionPill")
        ver_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)

        brand_box.addWidget(self.sidebar_avatar, 0, Qt.AlignmentFlag.AlignCenter)
        brand_box.addWidget(lbl_brand, 0, Qt.AlignmentFlag.AlignCenter)
        brand_box.addWidget(ver_pill, 0, Qt.AlignmentFlag.AlignCenter)
        s_lay.addLayout(brand_box)
        s_lay.addSpacing(12)

        for idx, (_key, nav_label, _title, _sub) in enumerate(PAGE_META):
            btn = QPushButton(nav_label)
            btn.setObjectName("navBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, i=idx: self.set_page(i))
            s_lay.addWidget(btn)
            self.nav_buttons.append(btn)

        s_lay.addStretch()
        lbl_offline = QLabel("🔒 100% 本地离线引擎")
        lbl_offline.setObjectName("mutedText")
        lbl_offline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        s_lay.addWidget(lbl_offline)
        outer.addWidget(sidebar)

        # ---- Right Content Area ----
        content_wrap = QWidget()
        c_lay = QVBoxLayout(content_wrap)
        c_lay.setContentsMargins(22, 18, 22, 18)
        c_lay.setSpacing(12)

        hdr_row = QHBoxLayout()
        hdr_text_col = QVBoxLayout()
        hdr_text_col.setSpacing(3)
        self.lbl_page_title = QLabel(PAGE_META[0][2])
        self.lbl_page_title.setObjectName("pageTitle")
        self.lbl_page_sub = QLabel(PAGE_META[0][3])
        self.lbl_page_sub.setObjectName("pageSub")
        self.lbl_page_sub.setWordWrap(True)
        hdr_text_col.addWidget(self.lbl_page_title)
        hdr_text_col.addWidget(self.lbl_page_sub)

        self.toast_lbl = QLabel("✓ 已保存并生效")
        self.toast_lbl.setObjectName("savedToast")
        self.toast_lbl.hide()

        hdr_row.addLayout(hdr_text_col, 1)
        hdr_row.addWidget(self.toast_lbl, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        c_lay.addLayout(hdr_row)

        self.tabs = QStackedWidget()
        self.pages = self.tabs
        self.tabs.currentChanged.connect(self._on_stack_changed)
        c_lay.addWidget(self.tabs, 1)

        self._build_memory_page()
        self._build_skin_page()
        self._build_input_page()
        self._build_privacy_page()
        self._build_shortcuts_page()
        self._build_update_page()

        outer.addWidget(content_wrap, 1)
        self.set_page(0)

    def set_page(self, idx: int) -> None:
        if 0 <= idx < self.tabs.count():
            self.tabs.setCurrentIndex(idx)

    def _on_stack_changed(self, idx: int) -> None:
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == idx)
        if 0 <= idx < len(PAGE_META):
            self.lbl_page_title.setText(PAGE_META[idx][2])
            self.lbl_page_sub.setText(PAGE_META[idx][3])

    # ---------------- Page 0: Memory Manager ----------------
    def _build_memory_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setPlaceholderText("搜索记忆词条或拼音（例如 dasheng、gmail）...")
        self.search_edit.textChanged.connect(self.refresh_memory_table)

        self.kind_combo = QComboBox()
        for k, label in KIND_LABELS.items():
            self.kind_combo.addItem(label, k)
        self.kind_combo.currentIndexChanged.connect(self.refresh_memory_table)

        self.lbl_mem_count = QLabel("共 0 条")
        self.lbl_mem_count.setObjectName("countPill")

        btn_add = QPushButton("+ 新增常用词")
        btn_add.setObjectName("primaryBtn")
        btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add.clicked.connect(self._on_add_memory)

        top_row.addWidget(self.search_edit, 3)
        top_row.addWidget(self.kind_combo, 1)
        top_row.addWidget(self.lbl_mem_count)
        top_row.addWidget(btn_add)
        layout.addLayout(top_row)

        table_container = QWidget()
        tc_lay = QVBoxLayout(table_container)
        tc_lay.setContentsMargins(0, 0, 0, 0)
        tc_lay.setSpacing(0)

        self.mem_table = QTableWidget(0, 5)
        self.mem_table.setHorizontalHeaderLabels(["词条内容", "分类", "频次", "置顶", "最近使用"])
        self.mem_table.verticalHeader().setVisible(False)
        self.mem_table.setCornerButtonEnabled(False)
        self.mem_table.setAlternatingRowColors(True)
        self.mem_table.setShowGrid(False)
        self.mem_table.verticalHeader().setDefaultSectionSize(36)
        self.mem_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.mem_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.mem_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        hdr = self.mem_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.mem_table.setColumnWidth(1, 74)
        self.mem_table.setColumnWidth(2, 62)
        self.mem_table.setColumnWidth(3, 56)
        self.mem_table.setColumnWidth(4, 118)

        self.mem_table.itemDoubleClicked.connect(lambda _it: self._on_edit_memory())
        self.mem_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.mem_table.customContextMenuRequested.connect(self._on_memory_context_menu)
        tc_lay.addWidget(self.mem_table, 1)

        self.lbl_mem_empty = QLabel(
            "✨ 暂无匹配的记忆词条\n平时输入的常用邮箱、网址与 ≥4 字中文长词会自动学习到这里，也可点击右上角「+ 新增常用词」手动置顶。"
        )
        self.lbl_mem_empty.setObjectName("mutedText")
        self.lbl_mem_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_mem_empty.setContentsMargins(16, 14, 16, 14)
        self.lbl_mem_empty.hide()
        tc_lay.addWidget(self.lbl_mem_empty)

        layout.addWidget(table_container, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_edit = QPushButton("编辑选中")
        btn_pin = QPushButton("📌 置顶 / 取消")
        btn_del = QPushButton("删除选中")
        btn_del.setObjectName("dangerBtn")
        btn_import = QPushButton("导入 JSON")
        btn_export = QPushButton("导出 JSON")
        btn_clear = QPushButton("清空非置顶")
        btn_clear.setObjectName("dangerBtn")

        btn_edit.clicked.connect(self._on_edit_memory)
        btn_pin.clicked.connect(self._on_toggle_pin_memory)
        btn_del.clicked.connect(self._on_delete_memory)
        btn_import.clicked.connect(self._on_import_json)
        btn_export.clicked.connect(self._on_export_json)
        btn_clear.clicked.connect(self._on_clear_unpinned)

        for b in (btn_edit, btn_pin, btn_del):
            btn_row.addWidget(b)
        btn_row.addStretch()
        btn_row.addWidget(btn_import)
        btn_row.addWidget(btn_export)
        btn_row.addSpacing(8)
        btn_row.addWidget(btn_clear)
        layout.addLayout(btn_row)

        self.tabs.addWidget(page)

    def refresh_memory_table(self) -> None:
        search = self.search_edit.text() if hasattr(self, "search_edit") else ""
        kind = self.kind_combo.currentData() if hasattr(self, "kind_combo") else "all"
        entries = self.memory_store.list_all(search=search, kind=kind or "all")

        if hasattr(self, "lbl_mem_count"):
            self.lbl_mem_count.setText(f"共 {len(entries)} 条")
        if hasattr(self, "lbl_mem_empty"):
            self.lbl_mem_empty.setVisible(len(entries) == 0)

        self.mem_table.setRowCount(len(entries))
        for row, e in enumerate(entries):
            item_text = QTableWidgetItem(e.text)
            item_text.setData(Qt.ItemDataRole.UserRole, e.text)
            item_text.setData(Qt.ItemDataRole.UserRole + 1, bool(e.pinned))

            item_kind = QTableWidgetItem(KIND_LABELS.get(e.kind, e.kind))
            badge_hex = KIND_BADGE_COLORS.get(e.kind)
            if badge_hex:
                item_kind.setForeground(QBrush(QColor(badge_hex)))

            item_freq = QTableWidgetItem(str(e.freq))
            item_pin = QTableWidgetItem("📌" if e.pinned else "")
            dt_str = datetime.datetime.fromtimestamp(e.last_used_ts).strftime("%m-%d %H:%M")
            item_dt = QTableWidgetItem(dt_str)

            for it in (item_kind, item_freq, item_pin, item_dt):
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            self.mem_table.setItem(row, 0, item_text)
            self.mem_table.setItem(row, 1, item_kind)
            self.mem_table.setItem(row, 2, item_freq)
            self.mem_table.setItem(row, 3, item_pin)
            self.mem_table.setItem(row, 4, item_dt)

    def _on_memory_context_menu(self, pos: QPoint) -> None:
        row = self.mem_table.rowAt(pos.y())
        if row < 0:
            return
        self.mem_table.selectRow(row)
        item0 = self.mem_table.item(row, 0)
        is_pinned = bool(item0.data(Qt.ItemDataRole.UserRole + 1)) if item0 else False

        menu = QMenu(self)
        act_edit = QAction("编辑此词条...", menu)
        act_pin = QAction("取消置顶" if is_pinned else "📌 置顶此词条", menu)
        act_del = QAction("删除此词条", menu)
        act_edit.triggered.connect(self._on_edit_memory)
        act_pin.triggered.connect(self._on_toggle_pin_memory)
        act_del.triggered.connect(self._on_delete_memory)
        menu.addAction(act_edit)
        menu.addAction(act_pin)
        menu.addSeparator()
        menu.addAction(act_del)
        menu.exec(self.mem_table.viewport().mapToGlobal(pos))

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
            self._flash_saved_toast("✓ 已新增置顶词条")

    def _on_edit_memory(self) -> None:
        old = self._selected_memory_text()
        if not old:
            return
        new_text, ok = QInputDialog.getText(self, "编辑记忆词条", "修改内容：", text=old)
        if ok and new_text.strip():
            self.memory_store.add_or_update_custom(new_text.strip(), kind="auto", pinned=True, old_text=old)
            self.refresh_memory_table()
            self._flash_saved_toast("✓ 词条已更新")

    def _on_toggle_pin_memory(self) -> None:
        txt = self._selected_memory_text()
        if not txt:
            return
        row = self.mem_table.currentRow()
        item0 = self.mem_table.item(row, 0)
        is_pinned = bool(item0.data(Qt.ItemDataRole.UserRole + 1)) if item0 else False
        self.memory_store.set_pinned(txt, not is_pinned)
        self.refresh_memory_table()
        self._flash_saved_toast("✓ 已切换置顶状态")

    def _on_delete_memory(self) -> None:
        txt = self._selected_memory_text()
        if not txt:
            return
        self.memory_store.forget_text(txt)
        self.refresh_memory_table()
        self._flash_saved_toast("✓ 已删除词条")

    def _on_clear_unpinned(self) -> None:
        ans = QMessageBox.question(
            self, "确认清空", "确定要清空所有未置顶的自动记忆词条吗？置顶词条会完整保留。"
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.memory_store.clear_unpinned()
            self.refresh_memory_table()
            self._flash_saved_toast("✓ 已清空非置顶词条")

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

    # ---------------- Page 1: Skin & Appearance ----------------
    def _build_skin_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        # Card 1: Visual theme cards
        theme_card, tc_lay = self._make_card()
        lbl_tc = QLabel("内置主题选择（点击即刻切换全套配色与默认立绘）")
        lbl_tc.setObjectName("cardTitle")
        tc_lay.addWidget(lbl_tc)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(14)
        card_catgirl = ThemePreviewCard(
            "dark", "粉紫星穹深色 · 猫娘", "梦幻粉紫星云配色 · 猫耳异色瞳默认立绘"
        )
        card_zodiac = ThemePreviewCard(
            "gemini_dark", "双子座娘 · 星蓝暗夜", "冷邃深蓝冰晶配色 · 双子星座光环与星座连线"
        )
        card_catgirl.clicked.connect(self._on_theme_card_clicked)
        card_zodiac.clicked.connect(self._on_theme_card_clicked)
        self.theme_cards = {"dark": card_catgirl, "gemini_dark": card_zodiac}
        cards_row.addWidget(card_catgirl, 1)
        cards_row.addWidget(card_zodiac, 1)
        tc_lay.addLayout(cards_row)
        layout.addWidget(theme_card)

        # Keep hidden theme_combo synchronized for backward compatibility
        self.theme_combo = QComboBox(page)
        self.theme_combo.addItem("粉紫星穹深色（猫娘）", "dark")
        self.theme_combo.addItem("双子座娘·星蓝暗夜", "gemini_dark")
        self.theme_combo.hide()

        # Card 2: Layout segmented toggle & breathing animation
        opt_card, oc_lay = self._make_card()
        lay_row = QHBoxLayout()
        lay_lbl_col = QVBoxLayout()
        lay_lbl_col.setSpacing(2)
        lay_lbl_col.addWidget(QLabel("候选词排列方向"))
        sub_lay = QLabel("横排紧凑经典；竖排适合超长邮箱和网址阅读")
        sub_lay.setObjectName("mutedText")
        lay_lbl_col.addWidget(sub_lay)

        self.btn_layout_h = QPushButton("横排候选栏")
        self.btn_layout_h.setObjectName("segBtn")
        self.btn_layout_h.setCheckable(True)
        self.btn_layout_h.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_layout_v = QPushButton("竖排候选栏")
        self.btn_layout_v.setObjectName("segBtn")
        self.btn_layout_v.setCheckable(True)
        self.btn_layout_v.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_layout_h.clicked.connect(lambda: self._on_layout_seg_clicked("horizontal"))
        self.btn_layout_v.clicked.connect(lambda: self._on_layout_seg_clicked("vertical"))

        lay_row.addLayout(lay_lbl_col, 1)
        lay_row.addWidget(self.btn_layout_h)
        lay_row.addWidget(self.btn_layout_v)
        oc_lay.addLayout(lay_row)

        self.anim_check = QCheckBox("启用 Gemini 娘轻柔呼吸浮动与背景星芒微光闪烁动效")
        self.anim_check.toggled.connect(lambda v: self._on_instant_bool("animation_enabled", v))
        oc_lay.addWidget(self.anim_check)
        layout.addWidget(opt_card)

        # Card 3: 4 Sprite customizer slots (status_bg uses exact 138:78 wide aspect!)
        sp_card, sp_lay = self._make_card()
        lbl_sp = QLabel("专属皮肤立绘（支持自定义 PNG / GIF，未自定义时随主题自动切换）")
        lbl_sp.setObjectName("cardTitle")
        sp_lay.addWidget(lbl_sp)

        slots_row = QHBoxLayout()
        slots_row.setSpacing(12)
        slot_specs = (
            ("cand_portrait", "候选框头像", 94, 94),
            ("status_bg", "状态栏皮肤 (138:78)", 162, 94),
            ("excited", "命中记忆", 94, 94),
            ("english", "英文模式", 94, 94),
        )
        for state, title, pw, ph in slot_specs:
            col = QVBoxLayout()
            col.setSpacing(6)
            lbl_t = QLabel(title)
            lbl_t.setObjectName("mutedText")
            lbl_t.setAlignment(Qt.AlignmentFlag.AlignCenter)

            preview = QLabel()
            preview.setFixedSize(pw, ph)
            preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
            preview.setStyleSheet(
                "border: 1px dashed rgba(125, 211, 252, 0.45); border-radius: 9px; background: rgba(0,0,0,0.18);"
            )
            self._sprite_previews[state] = preview

            btns = QHBoxLayout()
            btns.setSpacing(5)
            btn_pick = QPushButton("更换")
            btn_pick.setObjectName("miniBtn")
            btn_pick.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_pick.clicked.connect(lambda _=False, s=state: self._pick_sprite(s))
            btn_reset = QPushButton("默认")
            btn_reset.setObjectName("miniBtn")
            btn_reset.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_reset.clicked.connect(lambda _=False, s=state: self._reset_sprite(s))
            btns.addWidget(btn_pick)
            btns.addWidget(btn_reset)

            col.addWidget(lbl_t)
            col.addWidget(preview, 0, Qt.AlignmentFlag.AlignCenter)
            col.addLayout(btns)
            slots_row.addLayout(col, 2 if state == "status_bg" else 1)

        sp_lay.addLayout(slots_row)
        layout.addWidget(sp_card)
        layout.addStretch()

        self.tabs.addWidget(page)

    def _on_theme_card_clicked(self, theme_key: str) -> None:
        if self._syncing_ui:
            return
        nxt = normalize_theme(theme_key)
        self.config.set("theme", nxt)
        idx_t = self.theme_combo.findData(nxt)
        if idx_t >= 0:
            self.theme_combo.setCurrentIndex(idx_t)
        self.apply_theme()
        self._refresh_sprite_previews(nxt)
        self.settings_applied.emit()
        self._flash_saved_toast("✓ 主题已切换")

    def _on_layout_seg_clicked(self, mode: str) -> None:
        if self._syncing_ui:
            return
        self.btn_layout_h.setChecked(mode == "horizontal")
        self.btn_layout_v.setChecked(mode == "vertical")
        self.config.set("layout", mode)
        self.settings_applied.emit()
        self._flash_saved_toast("✓ 候选排版已更新")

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
                tw = max(16, lbl.width() - 6)
                th = max(16, lbl.height() - 6)
                pm = _make_rounded_preview(path, tw, th, radius=7.0)
                if not pm.isNull():
                    lbl.setPixmap(pm)
                    continue
            lbl.setPixmap(QPixmap())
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
            self.apply_theme()
            self.settings_applied.emit()
            self._flash_saved_toast("✓ 自定义皮肤已应用")

    def _reset_sprite(self, state: str) -> None:
        custom = dict(self.config.get("custom_sprites", {}))
        custom[state] = ""
        self.config.set("custom_sprites", custom)
        self._refresh_sprite_previews()
        self.apply_theme()
        self.settings_applied.emit()
        self._flash_saved_toast("✓ 已恢复默认立绘")

    # ---------------- Page 2: Input Habits & System Integration ----------------
    def _build_input_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        # Card 1: Pinyin & Candidate behavior
        in_card, in_lay = self._make_card()
        lbl_in = QLabel("拼音与选词行为")
        lbl_in.setObjectName("cardTitle")
        in_lay.addWidget(lbl_in)

        row_ps = QHBoxLayout()
        row_ps.addWidget(QLabel("单页候选词数量（折叠态首行显示个数）："))
        row_ps.addStretch()
        self.page_size_combo = QComboBox()
        for n in range(3, 10):
            suffix = "（推荐默认）" if n == 5 else ""
            self.page_size_combo.addItem(f"每页 {n} 个候选词{suffix}", n)
        self.page_size_combo.currentIndexChanged.connect(
            lambda: self._on_instant_combo("page_size", self.page_size_combo)
        )
        row_ps.addWidget(self.page_size_combo)
        in_lay.addLayout(row_ps)

        row_np = QHBoxLayout()
        row_np.addWidget(QLabel("打拼音时右侧小键盘数字行为："))
        self.numpad_combo = QComboBox()
        self.numpad_combo.addItem("原字母 + 数字（搜狗风格框内打编号，如 dasheng123）（默认）", "raw_append")
        self.numpad_combo.addItem("上屏首选词 + 数字（如 大圣1）", "sogou_commit")
        self.numpad_combo.addItem("同主键盘数字选词（直接上屏对应候选词）", "select")
        self.numpad_combo.currentIndexChanged.connect(
            lambda: self._on_instant_combo("numpad_mode", self.numpad_combo)
        )
        row_np.addWidget(self.numpad_combo, 1)
        in_lay.addLayout(row_np)

        self.chk_cn_punct = QCheckBox("启动时默认使用中文标点（打字时可按 Ctrl+. 随时切换中英标点）")
        self.chk_fuzzy = QCheckBox("启用常见模糊音（zh/z、ch/c、sh/s、n/l、an/ang、en/eng、in/ing）")
        self.chk_en_popup = QCheckBox("英文模式下输入前缀时弹出预输入记忆补全（默认关闭，开启后按 Tab 补全）")

        self.chk_cn_punct.toggled.connect(lambda v: self._on_instant_bool("cn_punct_default", v))
        self.chk_fuzzy.toggled.connect(lambda v: self._on_instant_bool("fuzzy_pinyin_enabled", v))
        self.chk_en_popup.toggled.connect(lambda v: self._on_instant_bool("english_popup_enabled", v))

        for c in (self.chk_cn_punct, self.chk_fuzzy, self.chk_en_popup):
            in_lay.addWidget(c)
        layout.addWidget(in_card)

        # Card 2: Desktop widgets & Autorun
        desk_card, desk_lay = self._make_card()
        lbl_desk = QLabel("桌面组件与开机自启")
        lbl_desk.setObjectName("cardTitle")
        desk_lay.addWidget(lbl_desk)

        self.chk_status_bar = QCheckBox("显示桌面迷你 Gemini 悬浮状态条（支持任意位置拖拽与右键快捷菜单）")
        self.chk_tray_icon = QCheckBox("在 Windows 右下角系统托盘区显示图标")
        self.chk_autorun = QCheckBox("开机自动启动 Gemini 智能输入法")

        self.chk_status_bar.toggled.connect(lambda v: self._on_instant_bool("show_status_bar", v))
        self.chk_tray_icon.toggled.connect(lambda v: self._on_instant_bool("show_tray_icon", v))
        self.chk_autorun.toggled.connect(lambda v: self._on_instant_bool("autorun", v))

        for c in (self.chk_status_bar, self.chk_tray_icon, self.chk_autorun):
            desk_lay.addWidget(c)
        layout.addWidget(desk_card)

        # Card 3: Windows TSF System Keyboard registration
        tsf_card, tsf_lay = self._make_card()
        lbl_tsf = QLabel("Windows 系统输入法列表联动（支持 Win + Space 与搜狗/微软输入法无缝切换）")
        lbl_tsf.setObjectName("cardTitle")
        tsf_lay.addWidget(lbl_tsf)

        tsf_top_row = QHBoxLayout()
        tsf_top_row.setSpacing(8)
        self.tsf_status_lbl = QLabel("状态：检测中...")

        btn_tsf_install = QPushButton("注册到系统输入法列表")
        btn_tsf_install.setObjectName("primaryBtn")
        btn_tsf_install.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_tsf_install.clicked.connect(lambda: self._on_tsf_action(uninstall=False))
        btn_tsf_uninstall = QPushButton("从系统列表卸载")
        btn_tsf_uninstall.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_tsf_uninstall.clicked.connect(lambda: self._on_tsf_action(uninstall=True))

        tsf_top_row.addWidget(self.tsf_status_lbl)
        tsf_top_row.addStretch()
        tsf_top_row.addWidget(btn_tsf_install)
        tsf_top_row.addWidget(btn_tsf_uninstall)
        tsf_lay.addLayout(tsf_top_row)

        self.chk_tsf_sync = QCheckBox("切换到其他系统输入法（如搜狗、微软拼音）时自动休眠避让")
        self.chk_tsf_sync.toggled.connect(lambda v: self._on_instant_bool("tsf_sync_enabled", v))
        tsf_lay.addWidget(self.chk_tsf_sync)
        layout.addWidget(tsf_card)
        layout.addStretch()

        self.tabs.addWidget(page)

    # ---------------- Page 3: Privacy & Ignored Apps ----------------
    def _build_privacy_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        p_card, p_lay = self._make_card()
        lbl_p = QLabel("本地学习与密码安全过滤")
        lbl_p.setObjectName("cardTitle")
        p_lay.addWidget(lbl_p)

        self.chk_auto_learn = QCheckBox("自动记忆常用输入（邮箱、网址、英文长词、≥4 字中文短语，仅保存在本机数据库）")
        self.chk_pwd_heuristic = QCheckBox("启发式过滤疑似高熵随机密码（系统密码框始终强制跳过，永不拦截或记录）")
        self.chk_auto_learn.toggled.connect(lambda v: self._on_instant_bool("auto_learn_enabled", v))
        self.chk_pwd_heuristic.toggled.connect(lambda v: self._on_instant_bool("password_heuristic_enabled", v))
        p_lay.addWidget(self.chk_auto_learn)
        p_lay.addWidget(self.chk_pwd_heuristic)
        layout.addWidget(p_card)

        ign_card, ign_lay = self._make_card()
        lbl_ign = QLabel("忽略应用程序名单（在这些进程中自动休眠直出：不弹候选框、不记录任何按键）")
        lbl_ign.setObjectName("cardTitle")
        ign_lay.addWidget(lbl_ign)

        add_row = QHBoxLayout()
        add_row.setSpacing(8)
        self.ignored_add_edit = QLineEdit()
        self.ignored_add_edit.setPlaceholderText("输入进程名（如 keepassxc.exe、valorant.exe），按回车或点击添加...")
        self.ignored_add_edit.returnPressed.connect(self._on_add_ignored_app)
        btn_add_app = QPushButton("+ 添加进程")
        btn_add_app.setObjectName("primaryBtn")
        btn_add_app.clicked.connect(self._on_add_ignored_app)
        btn_rm_app = QPushButton("移除选中")
        btn_rm_app.setObjectName("dangerBtn")
        btn_rm_app.clicked.connect(self._on_remove_ignored_app)
        btn_reset_app = QPushButton("恢复默认名单")
        btn_reset_app.clicked.connect(self._on_reset_ignored_apps)

        add_row.addWidget(self.ignored_add_edit, 1)
        add_row.addWidget(btn_add_app)
        add_row.addWidget(btn_rm_app)
        add_row.addWidget(btn_reset_app)
        ign_lay.addLayout(add_row)

        self.ignored_list = QListWidget()
        self.ignored_list.setAlternatingRowColors(True)
        ign_lay.addWidget(self.ignored_list, 1)
        layout.addWidget(ign_card, 1)

        self.tabs.addWidget(page)

    def _persist_ignored_list(self) -> None:
        apps = [
            self.ignored_list.item(i).text().strip().lower()
            for i in range(self.ignored_list.count())
            if self.ignored_list.item(i) and self.ignored_list.item(i).text().strip()
        ]
        self.config.set("ignored_apps", apps)
        self.settings_applied.emit()
        self._flash_saved_toast("✓ 忽略名单已更新")

    def _on_add_ignored_app(self) -> None:
        raw = self.ignored_add_edit.text().strip().lower()
        if not raw:
            return
        if not raw.endswith(".exe") and "." not in raw:
            raw += ".exe"
        existing = {
            self.ignored_list.item(i).text().strip().lower()
            for i in range(self.ignored_list.count())
        }
        if raw not in existing:
            self.ignored_list.addItem(QListWidgetItem(raw))
            self._persist_ignored_list()
        self.ignored_add_edit.clear()

    def _on_remove_ignored_app(self) -> None:
        row = self.ignored_list.currentRow()
        if row >= 0:
            self.ignored_list.takeItem(row)
            self._persist_ignored_list()

    def _on_reset_ignored_apps(self) -> None:
        defaults = list(DEFAULT_CONFIG.get("ignored_apps", []))
        self.ignored_list.clear()
        for app_name in defaults:
            self.ignored_list.addItem(QListWidgetItem(app_name))
        self._persist_ignored_list()

    # ---------------- Page 4: Keyboard Shortcuts Grid ----------------
    def _build_shortcuts_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        shortcuts = [
            ("切换中 / 英文模式", "打字途中按一下会将当前缓冲直接上屏", ["Shift"]),
            ("上屏当前高亮候选词", "默认上屏首选词，展开态下上屏高亮项", ["Space"]),
            ("按序号快速选词", "常规与展开态均直接上屏首行对应词", ["1 ~ 5"]),
            ("补全预输入记忆词", "命中邮箱/网址/常用短语时闪电补全", ["Tab"]),
            ("上屏原始拼音字母", "不转汉字，直接输出框内字母或编号", ["Enter"]),
            ("候选词上一页 / 下一页", "展开面板同样支持按键翻屏与滚轮翻页", ["- / ="]),
            ("展开 / 收起更多候选", "铺开最多 200 个候选词，支持方向键导航", ["左键 ≡"]),
            ("打开设置与词库中心", "也可点击悬浮状态条衣架图标进入", ["右键 ≡"]),
            ("切换中 / 英文标点", "如 ，。？！ 与 ,.?! 实时互切", ["Ctrl", "."]),
            ("全局暂停 / 恢复拦截", "游戏或纯英文编码时一键静默放行", ["Ctrl", "Space"]),
            ("忘掉当前页某条记忆", "无需打开词库表，当场清除错误记忆", ["Ctrl", "Shift", "1~5"]),
            ("切换系统输入法列表", "与搜狗、微软拼音等系统键盘无缝切换", ["Win", "Space"]),
        ]

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        for idx, (title, desc, keys) in enumerate(shortcuts):
            card = QFrame()
            card.setObjectName("card")
            c_lay = QHBoxLayout(card)
            c_lay.setContentsMargins(13, 9, 13, 9)
            c_lay.setSpacing(10)

            txt_col = QVBoxLayout()
            txt_col.setSpacing(2)
            lbl_t = QLabel(title)
            lbl_t.setStyleSheet("font-weight: bold; font-size: 12.5px;")
            lbl_d = QLabel(desc)
            lbl_d.setObjectName("mutedText")
            lbl_d.setStyleSheet("font-size: 11px;")
            lbl_d.setWordWrap(True)
            txt_col.addWidget(lbl_t)
            txt_col.addWidget(lbl_d)
            c_lay.addLayout(txt_col, 1)

            keys_wrap = QWidget()
            keys_wrap.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            keys_row = QHBoxLayout(keys_wrap)
            keys_row.setContentsMargins(0, 0, 0, 0)
            keys_row.setSpacing(4)
            for k_i, k_txt in enumerate(keys):
                if k_i > 0:
                    plus = QLabel("+")
                    plus.setObjectName("mutedText")
                    plus.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                    keys_row.addWidget(plus)
                cap = QLabel(k_txt)
                cap.setObjectName("keycap")
                cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
                cap.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                keys_row.addWidget(cap)
            c_lay.addWidget(keys_wrap, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)

            grid.addWidget(card, idx // 2, idx % 2)

        layout.addLayout(grid)
        layout.addStretch()
        self.tabs.addWidget(page)

    # ---------------- Page 5: Version & Updates ----------------
    def _build_update_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        # Hero Brand Banner Card
        hero_card, hero_lay = self._make_card()
        hero_row = QHBoxLayout()
        hero_row.setSpacing(14)
        self.about_avatar = QLabel()
        self.about_avatar.setFixedSize(64, 64)
        self.about_avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)

        hero_info = QVBoxLayout()
        hero_info.setSpacing(4)
        self.lbl_version = QLabel(f"{APP_NAME}  v{APP_VERSION}")
        self.lbl_version.setStyleSheet("font-size: 17px; font-weight: bold; color: #FDE68A;")
        lbl_tagline = QLabel("离线高速拼音引擎 · 个人词库预输入记忆 · 双子星穹定制主题")
        lbl_tagline.setObjectName("mutedText")
        hero_info.addWidget(self.lbl_version)
        hero_info.addWidget(lbl_tagline)

        btn_repo = QPushButton("GitHub 开源仓库")
        btn_repo.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_repo.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(GITHUB_REPO_URL)))

        hero_row.addWidget(self.about_avatar)
        hero_row.addLayout(hero_info, 1)
        hero_row.addWidget(btn_repo, 0, Qt.AlignmentFlag.AlignVCenter)
        hero_lay.addLayout(hero_row)
        layout.addWidget(hero_card)

        # Paths Card
        path_card, path_lay = self._make_card()
        lbl_paths = QLabel("本地程序与数据存储路径")
        lbl_paths.setObjectName("cardTitle")
        path_lay.addWidget(lbl_paths)

        installed = read_installed_info() or {}
        install_dir = installed.get("InstallDir") or BASE_DIR

        install_row = QHBoxLayout()
        lbl_in_tag = QLabel("程序安装目录：")
        lbl_in_tag.setFixedWidth(115)
        self.lbl_install_dir = QLabel(install_dir)
        self.lbl_install_dir.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        btn_open_install = QPushButton("打开目录")
        btn_open_install.setObjectName("miniBtn")
        btn_open_install.clicked.connect(lambda: self._open_local_dir(install_dir))
        install_row.addWidget(lbl_in_tag)
        install_row.addWidget(self.lbl_install_dir, 1)
        install_row.addWidget(btn_open_install)

        data_row = QHBoxLayout()
        lbl_dt_tag = QLabel("词库与设置目录：")
        lbl_dt_tag.setFixedWidth(115)
        self.lbl_data_dir = QLabel(DATA_DIR)
        self.lbl_data_dir.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        btn_open_data = QPushButton("打开数据目录")
        btn_open_data.setObjectName("miniBtn")
        btn_open_data.clicked.connect(lambda: self._open_local_dir(DATA_DIR))
        data_row.addWidget(lbl_dt_tag)
        data_row.addWidget(self.lbl_data_dir, 1)
        data_row.addWidget(btn_open_data)

        lbl_safe = QLabel("💡 个人记忆词库 (user_data.db) 与配置文件 (config.json) 独立存放，覆盖升级版本时 100% 自动保留。")
        lbl_safe.setObjectName("mutedText")

        path_lay.addLayout(install_row)
        path_lay.addLayout(data_row)
        path_lay.addWidget(lbl_safe)
        layout.addWidget(path_card)

        # Online Update Card
        upd_card, upd_lay = self._make_card()
        lbl_upd = QLabel("在线检查更新与无损升级")
        lbl_upd.setObjectName("cardTitle")
        upd_lay.addWidget(lbl_upd)

        self.lbl_update_status = QLabel("点击下方按钮连接 GitHub Releases 检测是否有新版本发布。")
        self.lbl_update_status.setWordWrap(True)
        upd_lay.addWidget(self.lbl_update_status)

        self.update_notes_view = QPlainTextEdit()
        self.update_notes_view.setReadOnly(True)
        self.update_notes_view.setFixedHeight(84)
        self.update_notes_view.hide()
        upd_lay.addWidget(self.update_notes_view)

        self.update_progress = QProgressBar()
        self.update_progress.setRange(0, 100)
        self.update_progress.hide()
        upd_lay.addWidget(self.update_progress)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_check_update = QPushButton("检查 GitHub 最新版本")
        self.btn_check_update.setObjectName("primaryBtn")
        self.btn_check_update.setCursor(Qt.CursorShape.PointingHandCursor)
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
        upd_lay.addLayout(btn_row)

        layout.addWidget(upd_card)
        layout.addStretch()
        self.tabs.addWidget(page)

    # ---------------- Instant-save helpers ----------------
    def _on_instant_bool(self, key: str, val: bool) -> None:
        if self._syncing_ui:
            return
        self.config.set(key, bool(val))
        self.settings_applied.emit()
        self._flash_saved_toast()

    def _on_instant_combo(self, key: str, combo: QComboBox) -> None:
        if self._syncing_ui:
            return
        self.config.set(key, combo.currentData())
        self.settings_applied.emit()
        self._flash_saved_toast()

    # ---------------- Update & System handlers ----------------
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
            self.lbl_update_status.setText(
                f"✅ 当前 v{APP_VERSION} 已是最新版本（线上最新：{rel.tag_name or APP_VERSION}）。"
            )

    def _on_update_check_failed(self, err: str) -> None:
        self.btn_check_update.setEnabled(True)
        self.lbl_update_status.setText(f"⚠️ {err}")
        self.btn_open_release.show()

    def _on_open_release_page(self) -> None:
        url = (
            self._latest_release.html_url
            if self._latest_release and self._latest_release.html_url
            else GITHUB_RELEASES_URL
        )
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

        self._dl_worker = UpdateDownloadWorker(
            rel.asset_url, rel.asset_name or f"GeminiIME-{rel.tag_name}-Setup.exe"
        )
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
            QMessageBox.warning(
                self, "未能自动启动安装程序", f"安装包已下载到：\n{path}\n\n请手动双击运行即可完成升级。"
            )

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

    def sync_from_config(self) -> None:
        self._syncing_ui = True
        try:
            theme = normalize_theme(self.config.get("theme", "dark"))
            idx_t = self.theme_combo.findData(theme)
            if idx_t >= 0:
                self.theme_combo.setCurrentIndex(idx_t)
            for key, card in self.theme_cards.items():
                card.set_selected(key == theme)

            layout_mode = self.config.get("layout", "horizontal")
            self.btn_layout_h.setChecked(layout_mode != "vertical")
            self.btn_layout_v.setChecked(layout_mode == "vertical")
            self.anim_check.setChecked(bool(self.config.get("animation_enabled", True)))
            self._refresh_sprite_previews(theme)

            idx_ps = self.page_size_combo.findData(int(self.config.get("page_size", 5)))
            if idx_ps >= 0:
                self.page_size_combo.setCurrentIndex(idx_ps)

            idx_n = self.numpad_combo.findData(self.config.get("numpad_mode", "raw_append"))
            if idx_n >= 0:
                self.numpad_combo.setCurrentIndex(idx_n)

            self.chk_cn_punct.setChecked(bool(self.config.get("cn_punct_default", True)))
            self.chk_fuzzy.setChecked(bool(self.config.get("fuzzy_pinyin_enabled", False)))
            self.chk_en_popup.setChecked(bool(self.config.get("english_popup_enabled", True)))
            self.chk_status_bar.setChecked(bool(self.config.get("show_status_bar", True)))
            self.chk_tray_icon.setChecked(bool(self.config.get("show_tray_icon", False)))
            self.chk_autorun.setChecked(bool(self.config.get("autorun", False)))
            self.chk_tsf_sync.setChecked(bool(self.config.get("tsf_sync_enabled", True)))
            self._refresh_tsf_status()

            self.chk_auto_learn.setChecked(bool(self.config.get("auto_learn_enabled", True)))
            self.chk_pwd_heuristic.setChecked(bool(self.config.get("password_heuristic_enabled", True)))

            self.ignored_list.clear()
            for app_name in self.config.get("ignored_apps", []):
                if str(app_name).strip():
                    self.ignored_list.addItem(QListWidgetItem(str(app_name).strip().lower()))
        finally:
            self._syncing_ui = False
