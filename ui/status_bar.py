"""Sogou-style compact rectangular status bar (138x78) with zoomed catgirl portrait and frosted 2x2 grid."""

import os
from typing import Optional

from PyQt6.QtCore import QPoint, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QAction,
    QColor,
    QFont,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import QMenu, QWidget

from config import normalize_theme, resolve_sprite_path
from ui.win32_window import apply_no_activate_style, handle_no_activate_native_event


class MiniStatusBar(QWidget):
    """Non-activating draggable Sogou-skin status card (138x78)."""

    toggle_mode_clicked = pyqtSignal()
    toggle_capslock_clicked = pyqtSignal()
    toggle_punct_clicked = pyqtSignal()
    toggle_full_width_clicked = pyqtSignal()
    toggle_theme_clicked = pyqtSignal()
    theme_selected = pyqtSignal(str)
    toggle_layout_clicked = pyqtSignal()
    open_manager_clicked = pyqtSignal()
    hide_bar_clicked = pyqtSignal()
    toggle_enabled_clicked = pyqtSignal()
    quit_clicked = pyqtSignal()
    position_changed = pyqtSignal(int, int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)

        self.theme: str = "dark"
        self.layout_mode: str = "horizontal"
        self.enabled: bool = True
        self.is_chinese: bool = True
        self.capslock: bool = False
        self.cn_punct: bool = True
        self.full_width: bool = False
        self.custom_sprites: dict[str, str] = {}

        self._bg_pixmap: Optional[QPixmap] = None
        self._bg_dark_pixmap: Optional[QPixmap] = None
        self._bg_zodiac_pixmap: Optional[QPixmap] = None
        self._hover_btn: str = ""
        self._drag_origin: Optional[QPoint] = None
        self._drag_moved: bool = False

        # Double-layer frosted white 2x2 box matching Sogou screenshot
        self._outer_grid_rect = QRectF(8, 10, 58, 58)
        self._inner_grid_rect = QRectF(10.5, 12.5, 53, 53)
        self._btn_rects: dict[str, QRectF] = {
            "manager": QRectF(10.5, 12.5, 26.5, 26.5),
            "width": QRectF(37.0, 12.5, 26.5, 26.5),
            "mode": QRectF(10.5, 39.0, 26.5, 26.5),
            "punct": QRectF(37.0, 39.0, 26.5, 26.5),
        }
        self._font_cn = QFont("Microsoft YaHei UI", 11, QFont.Weight.DemiBold)
        self._font_caps = QFont("Segoe UI", 12, QFont.Weight.Bold)
        self._font_paused = QFont("Microsoft YaHei UI", 8, QFont.Weight.Bold)

        self.resize(138, 78)
        self.reload_avatar()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        apply_no_activate_style(int(self.winId()))

    def nativeEvent(self, eventType, message):
        res = handle_no_activate_native_event(eventType, message)
        if res is not None:
            return res
        return False, 0

    def reload_avatar(self, custom_sprites: Optional[dict[str, str]] = None) -> None:
        if custom_sprites is not None:
            self.custom_sprites = dict(custom_sprites)
        self._bg_pixmap = None
        self._bg_dark_pixmap = None
        self._bg_zodiac_pixmap = None
        path = resolve_sprite_path("status_bg", self.custom_sprites)
        if not path or not os.path.exists(path):
            path = resolve_sprite_path("avatar", self.custom_sprites)
        if path and os.path.exists(path):
            pm = QPixmap(path)
            if not pm.isNull():
                self._bg_pixmap = pm

        dark_path = resolve_sprite_path("status_bg_dark", self.custom_sprites)
        if dark_path and os.path.exists(dark_path):
            dpm = QPixmap(dark_path)
            if not dpm.isNull():
                self._bg_dark_pixmap = dpm

        zodiac_path = resolve_sprite_path("status_bg_zodiac", self.custom_sprites)
        if zodiac_path and os.path.exists(zodiac_path):
            zpm = QPixmap(zodiac_path)
            if not zpm.isNull():
                self._bg_zodiac_pixmap = zpm
        self.update()

    def set_default_position(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        avail = screen.availableGeometry()
        x = avail.right() - self.width() - 28
        y = avail.bottom() - self.height() - 24
        self.move(x, y)

    def set_saved_position(self, pos: Optional[list[int]]) -> None:
        if pos and len(pos) == 2:
            x, y = int(pos[0]), int(pos[1])
            screen = QGuiApplication.screenAt(QPoint(x + 20, y + 20)) or QGuiApplication.primaryScreen()
            if screen:
                avail = screen.availableGeometry()
                x = max(avail.left(), min(x, avail.right() - self.width()))
                y = max(avail.top(), min(y, avail.bottom() - self.height()))
                self.move(x, y)
                return
        self.set_default_position()

    def update_status(
        self,
        enabled: bool,
        is_chinese: bool,
        cn_punct: bool,
        theme: str,
        full_width: bool = False,
        layout_mode: str = "horizontal",
        capslock: bool = False,
    ) -> None:
        self.enabled = enabled
        self.is_chinese = is_chinese
        self.capslock = bool(capslock)
        self.cn_punct = cn_punct
        self.theme = normalize_theme(theme)
        self.full_width = full_width
        self.layout_mode = layout_mode
        self.update()

    def _draw_shirt_icon(self, p: QPainter, rect: QRectF, color: QColor) -> None:
        cx = rect.center().x()
        cy = rect.center().y() + 0.5
        path = QPainterPath()
        path.moveTo(cx - 4.0, cy - 6.5)
        path.quadTo(cx, cy - 3.5, cx + 4.0, cy - 6.5)
        path.lineTo(cx + 8.5, cy - 3.5)
        path.lineTo(cx + 7.0, cy + 0.5)
        path.lineTo(cx + 4.8, cy - 0.5)
        path.lineTo(cx + 4.8, cy + 7.0)
        path.lineTo(cx - 4.8, cy + 7.0)
        path.lineTo(cx - 4.8, cy - 0.5)
        path.lineTo(cx - 7.0, cy + 0.5)
        path.lineTo(cx - 8.5, cy - 3.5)
        path.closeSubpath()
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPath(path)
        p.restore()

    def _draw_punct_icon(self, p: QPainter, rect: QRectF, cn: bool, color: QColor) -> None:
        """Draw mathematically centered vector ',。' or ',.' icon."""
        cx = rect.center().x()
        cy = rect.center().y()
        p.save()
        # Comma on the left
        comma = QPainterPath()
        lx = cx - 4.2
        comma.addEllipse(QRectF(lx - 1.4, cy - 1.6, 2.8, 2.8))
        comma.moveTo(lx + 1.2, cy - 0.2)
        comma.quadTo(lx + 1.6, cy + 3.2, lx - 1.2, cy + 4.2)
        comma.quadTo(lx + 0.1, cy + 2.2, lx - 0.4, cy + 0.6)
        comma.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPath(comma)

        # Period on the right: hollow circle for CN '。', filled dot for EN '.'
        rx = cx + 4.4
        if cn:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(color, 1.6))
            p.drawEllipse(QRectF(rx - 3.1, cy - 2.9, 6.2, 6.2))
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawEllipse(QRectF(rx - 1.6, cy - 0.8, 3.2, 3.2))
        p.restore()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        card_rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        clip = QPainterPath()
        clip.addRoundedRect(card_rect, 9.0, 9.0)

        is_zodiac = self.theme == "gemini_dark"
        has_custom_bg = bool((self.custom_sprites.get("status_bg") or "").strip())
        if is_zodiac and not has_custom_bg and self._bg_zodiac_pixmap and not self._bg_zodiac_pixmap.isNull():
            active_bg = self._bg_zodiac_pixmap
        elif not is_zodiac and not has_custom_bg and self._bg_dark_pixmap and not self._bg_dark_pixmap.isNull():
            active_bg = self._bg_dark_pixmap
        else:
            active_bg = self._bg_pixmap

        p.save()
        p.setClipPath(clip)
        if active_bg and not active_bg.isNull():
            sw = float(active_bg.width())
            sh = float(active_bg.height())
            tw = max(1.0, float(self.width()))
            th = max(1.0, float(self.height()))
            if (sw / max(1.0, sh)) > (tw / th):
                crop_h = sh
                crop_w = sh * (tw / th)
                sx = (sw - crop_w) / 2.0
                sy = 0.0
            else:
                crop_w = sw
                crop_h = sw * (th / tw)
                sx = 0.0
                sy = (sh - crop_h) / 2.0
            if not self.enabled:
                p.setOpacity(0.55)
            p.drawPixmap(
                QRectF(0.0, 0.0, tw, th),
                active_bg,
                QRectF(sx, sy, crop_w, crop_h),
            )
        else:
            grad = QLinearGradient(card_rect.topLeft(), card_rect.bottomRight())
            if is_zodiac:
                grad.setColorAt(0.0, QColor(10, 17, 40))
                grad.setColorAt(1.0, QColor(24, 41, 90))
            else:
                grad.setColorAt(0.0, QColor(24, 20, 52))
                grad.setColorAt(1.0, QColor(42, 28, 78))
            p.fillRect(card_rect, grad)

        # Antialiased cosmic micro-stars overlay
        star_specs = (
            (
                (67.0, 12.0, 3.6, QColor(125, 211, 252, 225)),
                (128.0, 13.0, 3.4, QColor(253, 230, 138, 215)),
            )
            if is_zodiac
            else (
                (67.0, 12.0, 3.6, QColor(253, 224, 71, 215)),
                (128.0, 13.0, 3.4, QColor(244, 114, 182, 205)),
            )
        )
        for sx, sy, sr, scol in star_specs:
            sp = QPainterPath()
            ir = sr * 0.34
            sp.moveTo(sx, sy - sr)
            sp.quadTo(sx + ir * 0.45, sy - ir * 0.45, sx + sr, sy)
            sp.quadTo(sx + ir * 0.45, sy + ir * 0.45, sx, sy + sr)
            sp.quadTo(sx - ir * 0.45, sy + ir * 0.45, sx - sr, sy)
            sp.quadTo(sx - ir * 0.45, sy - ir * 0.45, sx, sy - sr)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(scol)
            p.drawPath(sp)
        p.restore()

        if is_zodiac:
            # Cold starry-blue border & frosted deep-navy glass 2x2 grid
            p.setPen(QPen(QColor(125, 211, 252, 185), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(card_rect, 9.0, 9.0)

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(56, 189, 248, 62))
            p.drawRoundedRect(self._outer_grid_rect, 4.0, 4.0)

            p.setBrush(QColor(10, 17, 40, 234))
            p.setPen(QPen(QColor(125, 211, 252, 95), 0.8))
            p.drawRoundedRect(self._inner_grid_rect, 2.5, 2.5)

            blue_icon = QColor(186, 230, 253) if self.enabled else QColor(96, 118, 158)
            active_purple = QColor(167, 139, 250)
            hover_fill = QColor(125, 211, 252, 46)
        else:
            # Cosmic midnight border & frosted dark-indigo glass 2x2 grid
            p.setPen(QPen(QColor(186, 148, 255, 185), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(card_rect, 9.0, 9.0)

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(156, 132, 244, 72))
            p.drawRoundedRect(self._outer_grid_rect, 4.0, 4.0)

            p.setBrush(QColor(21, 17, 42, 232))
            p.setPen(QPen(QColor(167, 139, 250, 85), 0.8))
            p.drawRoundedRect(self._inner_grid_rect, 2.5, 2.5)

            blue_icon = QColor(147, 197, 253) if self.enabled else QColor(108, 118, 156)
            active_purple = QColor(244, 114, 182)
            hover_fill = QColor(167, 139, 250, 52)

        for key, rect in self._btn_rects.items():
            if key == "punct":
                continue
            if self._hover_btn == key:
                p.save()
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(hover_fill)
                p.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), 4.0, 4.0)
                p.restore()

        self._draw_shirt_icon(p, self._btn_rects["manager"], blue_icon)

        p.setFont(self._font_cn)
        p.setPen(active_purple if (self.full_width and self.enabled) else blue_icon)
        p.drawText(self._btn_rects["width"], Qt.AlignmentFlag.AlignCenter, "全" if self.full_width else "半")

        if self.capslock and self.enabled:
            caps_pill = self._btn_rects["mode"].adjusted(2.0, 2.0, -2.0, -2.0)
            p.save()
            p.setBrush(QColor(56, 189, 248, 76) if is_zodiac else QColor(236, 72, 153, 84))
            p.setPen(QPen(QColor(253, 230, 138, 215) if is_zodiac else QColor(253, 224, 71, 215), 1.0))
            p.drawRoundedRect(caps_pill, 4.5, 4.5)
            p.setFont(self._font_caps)
            p.setPen(QColor(253, 230, 138) if is_zodiac else QColor(253, 224, 71))
            p.drawText(self._btn_rects["mode"], Qt.AlignmentFlag.AlignCenter, "A")
            p.restore()
        else:
            p.setPen(blue_icon if self.is_chinese else active_purple)
            p.drawText(self._btn_rects["mode"], Qt.AlignmentFlag.AlignCenter, "中" if self.is_chinese else "英")

        effective_cn_punct = self.is_chinese and not self.capslock
        self._draw_punct_icon(
            p, self._btn_rects["punct"], effective_cn_punct, blue_icon if effective_cn_punct else active_purple
        )

        if not self.enabled:
            pill = QRectF(72, 52, 58, 18)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(24, 20, 48, 185))
            p.drawRoundedRect(pill, 8.0, 8.0)
            p.setFont(self._font_paused)
            p.setPen(QColor(253, 224, 71))
            p.drawText(pill, Qt.AlignmentFlag.AlignCenter, "已暂停")

    def _hit_btn(self, pos: QPoint) -> str:
        for name, rect in self._btn_rects.items():
            if name == "punct":
                continue
            if rect.contains(pos.x(), pos.y()):
                return name
        return ""

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._drag_moved = False
        elif event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event.globalPosition().toPoint())
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_origin is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            target = event.globalPosition().toPoint() - self._drag_origin
            if (target - self.pos()).manhattanLength() > 4:
                self._drag_moved = True
                self.move(target)
                return
        btn = self._hit_btn(event.pos())
        if btn != self._hover_btn:
            self._hover_btn = btn
            self.setCursor(Qt.CursorShape.PointingHandCursor if btn else Qt.CursorShape.ArrowCursor)
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            moved = self._drag_moved
            self._drag_origin = None
            self._drag_moved = False
            if moved:
                self.position_changed.emit(self.x(), self.y())
                return
            btn = self._hit_btn(event.pos())
            if btn == "manager":
                self.open_manager_clicked.emit()
            elif not self.enabled:
                self.toggle_enabled_clicked.emit()
            elif btn == "width":
                self.toggle_full_width_clicked.emit()
            elif btn == "mode":
                if self.capslock:
                    self.toggle_capslock_clicked.emit()
                else:
                    self.toggle_mode_clicked.emit()
        super().mouseReleaseEvent(event)

    def _show_context_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        act_mgr = QAction("记忆词库与皮肤设置...", menu)
        act_width = QAction("切换到半角" if self.full_width else "切换到全角", menu)

        theme_menu = QMenu("切换主题", menu)
        theme_menu.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        act_theme_dark = QAction("粉紫星穹深色（猫娘）", theme_menu)
        act_theme_dark.setCheckable(True)
        act_theme_dark.setChecked(self.theme != "gemini_dark")
        act_theme_zodiac = QAction("双子座娘·星蓝暗夜", theme_menu)
        act_theme_zodiac.setCheckable(True)
        act_theme_zodiac.setChecked(self.theme == "gemini_dark")
        act_theme_dark.triggered.connect(lambda: self.theme_selected.emit("dark"))
        act_theme_zodiac.triggered.connect(lambda: self.theme_selected.emit("gemini_dark"))
        theme_menu.addAction(act_theme_dark)
        theme_menu.addAction(act_theme_zodiac)

        act_layout = QAction("切换到竖排候选栏" if self.layout_mode == "horizontal" else "切换到横排候选栏", menu)
        act_toggle = QAction("暂停输入法 (Ctrl+Space)" if self.enabled else "恢复输入法 (Ctrl+Space)", menu)
        act_hide = QAction("暂时隐藏状态栏", menu)
        act_quit = QAction("退出 Gemini 输入法", menu)

        act_mgr.triggered.connect(self.open_manager_clicked.emit)
        act_width.triggered.connect(self.toggle_full_width_clicked.emit)
        act_layout.triggered.connect(self.toggle_layout_clicked.emit)
        act_toggle.triggered.connect(self.toggle_enabled_clicked.emit)
        act_hide.triggered.connect(self.hide_bar_clicked.emit)
        act_quit.triggered.connect(self.quit_clicked.emit)

        menu.addAction(act_mgr)
        menu.addSeparator()
        menu.addAction(act_width)
        menu.addMenu(theme_menu)
        menu.addAction(act_layout)
        menu.addSeparator()
        menu.addAction(act_toggle)
        menu.addAction(act_hide)
        menu.addSeparator()
        menu.addAction(act_quit)
        menu.exec(global_pos)
