"""Sogou-style Gemini candidate window with inset pre-edit panel, seamless catgirl portrait, and dark/light themes."""

import os
from typing import Optional

from PyQt6.QtCore import QPoint, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QLinearGradient,
    QMovie,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import QMenu, QWidget

from config import resolve_sprite_path
from engine.composer import Candidate
from ui.win32_window import apply_no_activate_style, handle_no_activate_native_event


def draw_gemini_star(painter: QPainter, cx: float, cy: float, r: float, color1: QColor, color2: QColor) -> None:
    """Draw a smooth 4-pointed Gemini sparkle star centered at (cx, cy)."""
    path = QPainterPath()
    inner = r * 0.34
    path.moveTo(cx, cy - r)
    path.quadTo(cx + inner * 0.45, cy - inner * 0.45, cx + r, cy)
    path.quadTo(cx + inner * 0.45, cy + inner * 0.45, cx, cy + r)
    path.quadTo(cx - inner * 0.45, cy + inner * 0.45, cx - r, cy)
    path.quadTo(cx - inner * 0.45, cy - inner * 0.45, cx, cy - r)
    path.closeSubpath()

    grad = QLinearGradient(cx - r, cy - r, cx + r, cy + r)
    grad.setColorAt(0.0, color1)
    grad.setColorAt(1.0, color2)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(grad))
    painter.drawPath(path)
    painter.restore()


class CandidateWindow(QWidget):
    """Non-activating floating candidate bar matching Sogou Figure 1 layout with catgirl portrait."""

    candidate_clicked = pyqtSignal(int)
    forget_requested = pyqtSignal(int)
    pin_requested = pyqtSignal(int)
    page_prev_requested = pyqtSignal()
    page_next_requested = pyqtSignal()
    menu_clicked = pyqtSignal()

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
        self.animation_enabled: bool = True
        self.custom_sprites: dict[str, str] = {}

        self._query_text: str = ""
        self._locked_text: str = ""
        self._raw_composition: str = ""
        self._is_chinese: bool = True
        self._candidates: list[Candidate] = []
        self._selected_index: int = 0
        self._hover_index: int = -1
        self._page_index: int = 0
        self._total_pages: int = 0
        self._sprite_state: str = "normal"

        self._cand_rects: list[QRectF] = []
        self._prev_btn_rect = QRectF()
        self._next_btn_rect = QRectF()
        self._menu_btn_rect = QRectF()
        self._inner_rect = QRectF()
        self._portrait_rect = QRectF()

        self._drag_origin: Optional[QPoint] = None
        self._press_pos: Optional[QPoint] = None
        self._drag_moved: bool = False
        self._user_dragged: bool = False

        self._portrait_pixmap: Optional[QPixmap] = None
        self._portrait_dark_pixmap: Optional[QPixmap] = None
        self._chibi_pixmap: Optional[QPixmap] = None
        self._movies: dict[str, QMovie] = {}
        self._active_movie: Optional[QMovie] = None
        self._chibi_movie: Optional[QMovie] = None

        self._font_query = QFont("Microsoft YaHei UI", 11)
        self._font_locked = QFont("Microsoft YaHei UI", 11, QFont.Weight.DemiBold)
        self._font_cand = QFont("Microsoft YaHei UI", 12)
        self._font_num = QFont("Segoe UI", 10)
        self._font_badge = QFont("Microsoft YaHei UI", 8, QFont.Weight.Bold)

        self._frame_pad = 5
        self._portrait_w = 78
        self._card_w = 290
        self._card_h = 82

        self.reload_sprites()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        apply_no_activate_style(int(self.winId()))

    def hideEvent(self, event) -> None:
        self._user_dragged = False
        self._drag_origin = None
        self._press_pos = None
        self._drag_moved = False
        super().hideEvent(event)

    def nativeEvent(self, eventType, message):
        res = handle_no_activate_native_event(eventType, message)
        if res is not None:
            return res
        return False, 0

    def reload_sprites(self, custom_sprites: Optional[dict[str, str]] = None) -> None:
        if custom_sprites is not None:
            self.custom_sprites = dict(custom_sprites)
        self._portrait_pixmap = None
        self._portrait_dark_pixmap = None
        self._chibi_pixmap = None
        for m in self._movies.values():
            m.stop()
        self._movies.clear()
        self._active_movie = None
        if self._chibi_movie is not None:
            self._chibi_movie.stop()
            self._chibi_movie = None

        p_path = resolve_sprite_path("cand_portrait", self.custom_sprites)
        if not p_path or not os.path.exists(p_path):
            p_path = resolve_sprite_path("normal", self.custom_sprites)
        if p_path and os.path.exists(p_path):
            if p_path.lower().endswith(".gif"):
                mv = QMovie(p_path)
                mv.frameChanged.connect(self.update)
                self._movies["normal"] = mv
            else:
                pm = QPixmap(p_path)
                if not pm.isNull():
                    self._portrait_pixmap = pm

        p_dark_path = resolve_sprite_path("cand_portrait_dark", self.custom_sprites)
        if p_dark_path and os.path.exists(p_dark_path):
            dpm = QPixmap(p_dark_path)
            if not dpm.isNull():
                self._portrait_dark_pixmap = dpm

        chibi_path = resolve_sprite_path("chibi_peek", self.custom_sprites)
        if chibi_path and os.path.exists(chibi_path):
            if chibi_path.lower().endswith(".gif"):
                cmv = QMovie(chibi_path)
                cmv.frameChanged.connect(self.update)
                self._chibi_movie = cmv
                cmv.start()
            else:
                cpm = QPixmap(chibi_path)
                if not cpm.isNull():
                    self._chibi_pixmap = cpm
        self.update()

    def set_appearance(
        self,
        theme: Optional[str] = None,
        layout_mode: Optional[str] = None,
        animation_enabled: Optional[bool] = None,
    ) -> None:
        if theme in ("dark", "light"):
            self.theme = theme
        if layout_mode in ("horizontal", "vertical"):
            self.layout_mode = layout_mode
        if animation_enabled is not None:
            self.animation_enabled = bool(animation_enabled)
        self._recalculate_geometry()
        self.update()

    def update_state(
        self,
        query_text: str,
        is_chinese: bool,
        candidates: list[Candidate],
        selected_index: int,
        page_index: int,
        total_pages: int,
        sprite_state: str,
        caret_rect: Optional[tuple[int, int, int, int]] = None,
        locked_text: str = "",
        raw_composition: str = "",
    ) -> None:
        self._query_text = query_text
        self._locked_text = locked_text
        self._raw_composition = raw_composition if (locked_text or raw_composition) else query_text
        self._is_chinese = is_chinese
        self._candidates = list(candidates)
        self._selected_index = selected_index
        self._page_index = page_index
        self._total_pages = total_pages
        self._hover_index = -1
        self._sprite_state = sprite_state

        if "normal" in self._movies and self._active_movie is None:
            self._active_movie = self._movies["normal"]
            self._active_movie.start()

        self._recalculate_geometry()
        if self._user_dragged:
            cx, cy = self._clamp_to_screen(self.x(), self.y())
            if cx != self.x() or cy != self.y():
                self.move(cx, cy)
        elif caret_rect is not None:
            self._position_near_caret(caret_rect)
        if not self.isVisible():
            self.show()
        self.update()

    def _recalculate_geometry(self) -> None:
        fm_q = QFontMetrics(self._font_query)
        fm_l = QFontMetrics(self._font_locked)
        fm_c = QFontMetrics(self._font_cand)
        fm_b = QFontMetrics(self._font_badge)

        pre_w = 24
        if self._locked_text:
            pre_w += fm_l.horizontalAdvance(self._locked_text) + 6
        pre_w += fm_q.horizontalAdvance(self._raw_composition or self._query_text or " ") + 24

        controls_w = 58  # space for ◀ ▶ | ≡
        self._cand_rects = []
        pad_x = 10
        top_row_h = 30
        div_gap = 4

        if self.layout_mode == "vertical":
            row_h = 30
            max_row_w = max(pre_w, 220)
            for cand in self._candidates:
                w = 28 + fm_c.horizontalAdvance(cand.text) + 16
                if cand.is_memory:
                    badge_txt = "置顶" if cand.pinned else "记忆"
                    w += fm_b.horizontalAdvance(badge_txt) + 18
                max_row_w = max(max_row_w, w)

            inner_w = max(250, min(640, max_row_w + pad_x * 2))
            rows_h = max(row_h, len(self._candidates) * (row_h + 3))
            inner_h = 6 + top_row_h + div_gap + rows_h + 26
            y = 6 + top_row_h + div_gap
            for _ in self._candidates:
                self._cand_rects.append(QRectF(pad_x, y, inner_w - pad_x * 2, row_h))
                y += row_h + 3
        else:
            x = pad_x
            row_y = 6 + top_row_h + div_gap
            row_h = 30
            gap = 5
            for cand in self._candidates:
                item_w = 18 + fm_c.horizontalAdvance(cand.text) + 8
                if cand.is_memory:
                    badge_txt = "置顶" if cand.pinned else "记忆"
                    item_w += fm_b.horizontalAdvance(badge_txt) + 12
                self._cand_rects.append(QRectF(x, row_y, item_w, row_h))
                x += item_w + gap
            items_w = (x - gap + pad_x + controls_w) if self._candidates else (pad_x * 2 + controls_w + 100)
            inner_w = max(180, pre_w + 18, items_w)
            inner_h = 6 + top_row_h + div_gap + row_h + 6

        fp = self._frame_pad
        self._card_w = int(fp + inner_w + self._portrait_w + 2)
        self._card_h = int(max(82, fp * 2 + inner_h))
        self._inner_rect = QRectF(fp, fp, inner_w, self._card_h - fp * 2)
        self._portrait_rect = QRectF(fp + inner_w, 0, self._card_w - (fp + inner_w), self._card_h)
        self.resize(self._card_w + 4, self._card_h + 4)

    def _clamp_to_screen(self, x: int, y: int) -> tuple[int, int]:
        screen = QGuiApplication.screenAt(QPoint(x + self.width() // 2, y + self.height() // 2)) or QGuiApplication.primaryScreen()
        if not screen:
            return x, y
        avail = screen.availableGeometry()
        cx = max(avail.left() + 2, min(x, avail.right() - self.width() - 2))
        cy = max(avail.top() + 2, min(y, avail.bottom() - self.height() - 2))
        return int(cx), int(cy)

    def _position_near_caret(self, caret_rect: tuple[int, int, int, int]) -> None:
        l, t, r, b = caret_rect
        screen = QGuiApplication.screenAt(QPoint(l, b)) or QGuiApplication.primaryScreen()
        if not screen:
            return
        avail = screen.availableGeometry()
        w, h = self.width(), self.height()

        x = l
        y = b + 6
        if y + h > avail.bottom() - 4:
            y = max(avail.top() + 4, t - h - 6)
        if x + w > avail.right() - 4:
            x = max(avail.left() + 4, avail.right() - w - 4)
        if x < avail.left() + 4:
            x = avail.left() + 4
        self.move(int(x), int(y))

    def _palette(self) -> dict[str, QColor]:
        if self.theme == "dark":
            return {
                "frame1": QColor(44, 34, 88, 250),
                "frame2": QColor(88, 50, 142, 250),
                "border": QColor(186, 148, 255, 195),
                "inner_bg": QColor(20, 17, 40, 250),
                "banner_l": QColor(20, 17, 40, 250),
                "banner_m": QColor(34, 28, 68, 240),
                "banner_r": QColor(40, 31, 78, 228),
                "tray_bg": QColor(17, 15, 34, 248),
                "star1": QColor(253, 224, 71, 225),
                "star2": QColor(244, 114, 182, 215),
                "locked": QColor(249, 168, 212),
                "query": QColor(147, 197, 253),
                "caret": QColor(216, 180, 254),
                "cand_sel": QColor(147, 197, 253),
                "cand_text": QColor(238, 242, 255),
                "num_text": QColor(148, 160, 206),
                "hover_bg": QColor(255, 255, 255, 24),
                "sel_bg": QColor(139, 92, 246, 68),
                "mem_bg1": QColor(236, 72, 153),
                "mem_bg2": QColor(139, 92, 246),
                "divider": QColor(167, 139, 250, 110),
                "ctrl": QColor(172, 188, 242),
                "ctrl_dim": QColor(84, 92, 130),
            }
        # Sogou Figure 1 light theme + dreamy Gemini catgirl upper banner
        return {
            "frame1": QColor(164, 188, 242, 245),
            "frame2": QColor(198, 178, 246, 245),
            "border": QColor(156, 176, 232, 220),
            "inner_bg": QColor(255, 255, 255, 252),
            "banner_l": QColor(255, 255, 255, 250),
            "banner_m": QColor(235, 240, 255, 232),
            "banner_r": QColor(188, 198, 248, 182),
            "tray_bg": QColor(255, 255, 255, 244),
            "star1": QColor(129, 140, 248, 175),
            "star2": QColor(244, 114, 182, 165),
            "locked": QColor(42, 68, 140),
            "query": QColor(74, 125, 218),
            "caret": QColor(88, 134, 224),
            "cand_sel": QColor(56, 106, 212),
            "cand_text": QColor(44, 52, 74),
            "num_text": QColor(120, 132, 162),
            "hover_bg": QColor(74, 125, 218, 22),
            "sel_bg": QColor(74, 125, 218, 24),
            "mem_bg1": QColor(236, 72, 153),
            "mem_bg2": QColor(124, 58, 237),
            "divider": QColor(186, 198, 242, 210),
            "ctrl": QColor(132, 160, 224),
            "ctrl_dim": QColor(196, 208, 236),
        }

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pal = self._palette()

        ox, oy = 2.0, 2.0
        outer_rect = QRectF(ox, oy, self._card_w, self._card_h)

        # Soft drop shadow
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(28, 36, 68, 42))
        p.drawRoundedRect(outer_rect.adjusted(-1, 1, 2, 3), 11, 11)

        # Outer card clipped path
        outer_clip = QPainterPath()
        outer_clip.addRoundedRect(outer_rect, 10, 10)
        p.save()
        p.setClipPath(outer_clip)

        # Frame background gradient
        fg = QLinearGradient(outer_rect.topLeft(), outer_rect.bottomRight())
        fg.setColorAt(0.0, pal["frame1"])
        fg.setColorAt(1.0, pal["frame2"])
        p.fillRect(outer_rect, fg)

        # Right-side seamless catgirl portrait (use dark cosmic portrait in dark mode unless custom override)
        pr = self._portrait_rect.translated(ox, oy)
        has_custom_portrait = bool((self.custom_sprites.get("cand_portrait") or "").strip())
        if self.theme == "dark" and not has_custom_portrait and self._portrait_dark_pixmap and not self._portrait_dark_pixmap.isNull():
            pm = self._portrait_dark_pixmap
        else:
            pm = self._active_movie.currentPixmap() if self._active_movie else self._portrait_pixmap
        if pm and not pm.isNull():
            scaled = pm.scaled(
                pr.size().toSize(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            sx = max(0, (scaled.width() - int(pr.width())) // 2)
            sy = max(0, (scaled.height() - int(pr.height())) // 2)
            p.drawPixmap(int(pr.left()), int(pr.top()), scaled, sx, sy, int(pr.width()), int(pr.height()))

        # Subtle sparkle indicator when memory hit or EN badge in English mode
        if self._sprite_state == "excited":
            draw_gemini_star(p, pr.right() - 14, pr.top() + 14, 7.0, QColor(253, 224, 71), QColor(244, 114, 182))
        elif self._sprite_state == "english":
            en_pill = QRectF(pr.right() - 28, pr.bottom() - 20, 24, 15)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(79, 70, 229, 220))
            p.drawRoundedRect(en_pill, 7, 7)
            p.setFont(self._font_badge)
            p.setPen(QColor(255, 255, 255))
            p.drawText(en_pill, Qt.AlignmentFlag.AlignCenter, "EN")

        p.restore()

        # Two-zone seamless left panel: dreamy gradient banner (top) + crisp frosted tray (bottom)
        inner = self._inner_rect.translated(ox, oy)
        div_y = inner.top() + 34.0
        inner_clip = QPainterPath()
        inner_clip.addRoundedRect(inner, 6, 6)

        p.save()
        p.setClipPath(inner_clip)
        p.setPen(Qt.PenStyle.NoPen)

        top_rect = QRectF(inner.left(), inner.top(), inner.width(), max(1.0, div_y - inner.top()))
        bg_banner = QLinearGradient(top_rect.topLeft(), top_rect.topRight())
        bg_banner.setColorAt(0.0, pal["banner_l"])
        bg_banner.setColorAt(0.24, pal["banner_l"])
        bg_banner.setColorAt(0.62, pal["banner_m"])
        bg_banner.setColorAt(1.0, pal["banner_r"])
        p.fillRect(top_rect, bg_banner)

        tray_rect = QRectF(inner.left(), div_y, inner.width(), max(1.0, inner.bottom() - div_y))
        p.setBrush(pal["tray_bg"])
        p.drawRect(tray_rect)
        p.restore()

        # Pre-edit row: locked_text + raw_composition + caret '|'
        qx = inner.left() + 10
        qy = inner.top() + 4
        qh = 26

        if self._locked_text:
            fm_l = QFontMetrics(self._font_locked)
            lw = fm_l.horizontalAdvance(self._locked_text)
            p.setFont(self._font_locked)
            p.setPen(pal["locked"])
            p.drawText(QRectF(qx, qy, lw + 4, qh), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._locked_text)
            qx += lw + 6

        comp_str = self._raw_composition or ("" if self._locked_text else self._query_text)
        fm_q = QFontMetrics(self._font_query)
        cw = fm_q.horizontalAdvance(comp_str) if comp_str else 0
        if comp_str:
            p.setFont(self._font_query)
            p.setPen(pal["query"])
            p.drawText(QRectF(qx, qy, cw + 4, qh), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, comp_str)
            qx += cw + 1

        # Thin vertical caret '|'
        p.setPen(QPen(pal["caret"], 1.3))
        p.drawLine(int(qx + 1), int(qy + 5), int(qx + 1), int(qy + qh - 5))

        # Subtle gradient divider under pre-edit line (drawn before chibi so paws rest atop it)
        dg = QLinearGradient(inner.left() + 8, div_y, inner.right() - 8, div_y)
        div_c = pal["divider"]
        dg.setColorAt(0.0, div_c)
        dg.setColorAt(0.75, div_c)
        dg.setColorAt(1.0, QColor(div_c.red(), div_c.green(), div_c.blue(), 120))
        p.setPen(QPen(QBrush(dg), 1.0))
        p.drawLine(int(inner.left() + 8), int(div_y), int(inner.right() - 6), int(div_y))

        # Smart avoidance zone on the upper-right blank banner area
        text_end_x = qx + 8.0
        avail_w = (inner.right() - 8.0) - text_end_x
        chibi_pm = self._chibi_movie.currentPixmap() if self._chibi_movie else self._chibi_pixmap
        chibi_box: Optional[QRectF] = None

        if chibi_pm and not chibi_pm.isNull():
            chibi_h = 36
            chibi_w = min(84, max(36, int(round(chibi_h * chibi_pm.width() / max(1, chibi_pm.height())))))
            if avail_w >= chibi_w + 26:
                chibi_alpha = 1.0
            elif avail_w > chibi_w + 6:
                chibi_alpha = (avail_w - (chibi_w + 6)) / 20.0
            else:
                chibi_alpha = 0.0

            if chibi_alpha > 0.02:
                ideal_x = text_end_x + avail_w * 0.56 - chibi_w / 2.0
                chibi_x = max(text_end_x + 10.0, min(inner.right() - chibi_w - 8.0, ideal_x))
                chibi_y = div_y - chibi_h + 2.0
                chibi_box = QRectF(chibi_x, chibi_y, chibi_w, chibi_h)

                p.save()
                p.setClipPath(outer_clip)
                p.setOpacity(chibi_alpha)
                scaled_chibi = chibi_pm.scaled(
                    int(chibi_w * 2),
                    int(chibi_h * 2),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                p.drawPixmap(QRectF(chibi_x, chibi_y, chibi_w, chibi_h), scaled_chibi, QRectF(scaled_chibi.rect()))

                # Excited memory-hit golden & pink sparkles around chibi
                if self._sprite_state == "excited":
                    gold = QColor(253, 224, 71, 240)
                    pink = QColor(244, 114, 182, 235)
                    if chibi_x - 10.0 > text_end_x + 4.0:
                        draw_gemini_star(p, chibi_x - 7.0, inner.top() + 11.0, 5.2, gold, pink)
                    if chibi_x + chibi_w + 9.0 < inner.right() - 4.0:
                        draw_gemini_star(p, chibi_x + chibi_w + 6.0, inner.top() + 13.0, 5.8, pink, gold)
                    if chibi_x - 16.0 > text_end_x + 4.0:
                        draw_gemini_star(p, chibi_x - 15.0, inner.top() + 23.0, 3.6, pink, gold)
                p.restore()

        # Subtle decorative Gemini mini sparkles in open banner whitespace (avoiding text & chibi)
        if avail_w >= 55.0:
            star_spots = [
                (text_end_x + avail_w * 0.24, inner.top() + 11.0, 4.0, pal["star1"], pal["star2"]),
                (inner.right() - 15.0, inner.top() + 12.0, 4.5, pal["star2"], pal["star1"]),
                (text_end_x + avail_w * 0.80, inner.top() + 22.0, 3.2, pal["star1"], pal["star2"]),
            ]
            for sx, sy, sr, sc1, sc2 in star_spots:
                if sx - sr <= text_end_x + 2.0 or sx + sr >= inner.right() - 4.0:
                    continue
                if chibi_box is not None and chibi_box.adjusted(-6, -4, 6, 4).contains(sx, sy):
                    continue
                draw_gemini_star(p, sx, sy, sr, sc1, sc2)

        # Outer thin border
        p.setPen(QPen(pal["border"], 1.1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(outer_rect, 10, 10)

        # Candidates
        fm_c = QFontMetrics(self._font_cand)
        fm_b = QFontMetrics(self._font_badge)
        for idx, cand in enumerate(self._candidates):
            if idx >= len(self._cand_rects):
                break
            r = self._cand_rects[idx].translated(inner.left(), inner.top())
            is_sel = idx == self._selected_index
            is_hover = idx == self._hover_index

            if is_sel:
                p.setBrush(pal["sel_bg"])
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(r, 5, 5)
            elif is_hover:
                p.setBrush(pal["hover_bg"])
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(r, 5, 5)

            # Index number (clean Sogou style without clunky box when unselected)
            num_str = f"{idx + 1}"
            p.setFont(self._font_num)
            p.setPen(pal["cand_sel"] if is_sel else pal["num_text"])
            p.drawText(QRectF(r.left() + 5, r.top(), 14, r.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, num_str)

            tx = r.left() + 20
            tw = fm_c.horizontalAdvance(cand.text)
            p.setFont(self._font_cand)
            p.setPen(pal["cand_sel"] if is_sel else pal["cand_text"])
            p.drawText(QRectF(tx, r.top(), tw + 4, r.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, cand.text)

            if cand.is_memory:
                badge_txt = "置顶" if cand.pinned else "记忆"
                bw = fm_b.horizontalAdvance(badge_txt) + 10
                bx = tx + tw + 5
                by = r.top() + (r.height() - 16) / 2
                br = QRectF(bx, by, bw, 16)
                mg = QLinearGradient(br.topLeft(), br.bottomRight())
                mg.setColorAt(0.0, pal["mem_bg1"])
                mg.setColorAt(1.0, pal["mem_bg2"])
                p.setBrush(QBrush(mg))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(br, 8, 8)
                p.setFont(self._font_badge)
                p.setPen(QColor(255, 255, 255))
                p.drawText(br, Qt.AlignmentFlag.AlignCenter, badge_txt)

        if not self._candidates:
            p.setFont(self._font_cand)
            p.setPen(pal["num_text"])
            p.drawText(
                QRectF(inner.left() + 12, div_y + 4, inner.width() - 80, 32),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                "按 Enter 上屏原文",
            )

        # Bottom-right Sogou controls: ◀  ▶ | ≡
        ctrl_y = inner.bottom() - 28
        ctrl_h = 20
        self._menu_btn_rect = QRectF(inner.right() - 20, ctrl_y, 16, ctrl_h)
        self._next_btn_rect = QRectF(self._menu_btn_rect.left() - 16, ctrl_y, 12, ctrl_h)
        self._prev_btn_rect = QRectF(self._next_btn_rect.left() - 14, ctrl_y, 12, ctrl_h)

        # ◀ arrow
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(pal["ctrl"] if self._page_index > 0 else pal["ctrl_dim"])
        pcx, pcy = self._prev_btn_rect.center().x(), self._prev_btn_rect.center().y()
        prev_tri = QPainterPath()
        prev_tri.moveTo(pcx - 3, pcy)
        prev_tri.lineTo(pcx + 3, pcy - 4.5)
        prev_tri.lineTo(pcx + 3, pcy + 4.5)
        prev_tri.closeSubpath()
        p.drawPath(prev_tri)

        # ▶ arrow
        has_next = (self._page_index + 1) < self._total_pages
        p.setBrush(pal["ctrl"] if has_next else pal["ctrl_dim"])
        ncx, ncy = self._next_btn_rect.center().x(), self._next_btn_rect.center().y()
        next_tri = QPainterPath()
        next_tri.moveTo(ncx + 3, ncy)
        next_tri.lineTo(ncx - 3, ncy - 4.5)
        next_tri.lineTo(ncx - 3, ncy + 4.5)
        next_tri.closeSubpath()
        p.drawPath(next_tri)

        # Thin vertical divider '|'
        div_x = self._next_btn_rect.right() + 2
        p.setPen(QPen(pal["divider"], 1.0))
        p.drawLine(int(div_x), int(ctrl_y + 4), int(div_x), int(ctrl_y + ctrl_h - 4))

        # ≡ hamburger icon
        mcx, mcy = self._menu_btn_rect.center().x(), self._menu_btn_rect.center().y()
        p.setPen(QPen(pal["ctrl"], 1.4))
        for dy in (-3.5, 0.0, 3.5):
            p.drawLine(int(mcx - 5), int(mcy + dy), int(mcx + 5), int(mcy + dy))

    def _hit_test_candidate(self, pos: QPoint) -> int:
        ox, oy = 2.0, 2.0
        inner = self._inner_rect.translated(ox, oy)
        for idx, r in enumerate(self._cand_rects):
            if r.translated(inner.left(), inner.top()).contains(pos.x(), pos.y()):
                return idx
        return -1

    def _is_over_interactive(self, pos: QPoint) -> bool:
        if self._hit_test_candidate(pos) >= 0:
            return True
        for r in (self._prev_btn_rect, self._next_btn_rect, self._menu_btn_rect):
            if r.contains(pos.x(), pos.y()):
                return True
        return False

    def mouseMoveEvent(self, event) -> None:
        if self._drag_origin is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            target = event.globalPosition().toPoint() - self._drag_origin
            if not self._drag_moved:
                delta_global = (target - self.pos()).manhattanLength()
                delta_local = (event.pos() - self._press_pos).manhattanLength() if self._press_pos is not None else 0
                if max(delta_global, delta_local) > 4:
                    self._drag_moved = True
                    self._user_dragged = True
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
            if self._drag_moved:
                cx, cy = self._clamp_to_screen(target.x(), target.y())
                self.move(cx, cy)
                return

        pos = event.pos()
        idx = self._hit_test_candidate(pos)
        if idx != self._hover_index:
            self._hover_index = idx
            self.update()
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if self._is_over_interactive(pos) else Qt.CursorShape.OpenHandCursor
        )
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        pos = event.pos()
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._press_pos = pos
            self._drag_moved = False
            return
        elif event.button() == Qt.MouseButton.RightButton:
            idx = self._hit_test_candidate(pos)
            if idx >= 0 and idx < len(self._candidates) and self._candidates[idx].is_memory:
                self._show_memory_context_menu(idx, event.globalPosition().toPoint())
                return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._drag_origin is not None:
            moved = self._drag_moved
            self._drag_origin = None
            self._press_pos = None
            self._drag_moved = False
            pos = event.pos()
            self.setCursor(
                Qt.CursorShape.PointingHandCursor if self._is_over_interactive(pos) else Qt.CursorShape.OpenHandCursor
            )
            if moved:
                return
            if self._prev_btn_rect.contains(pos.x(), pos.y()):
                self.page_prev_requested.emit()
                return
            if self._next_btn_rect.contains(pos.x(), pos.y()):
                self.page_next_requested.emit()
                return
            if self._menu_btn_rect.contains(pos.x(), pos.y()):
                self.menu_clicked.emit()
                return
            idx = self._hit_test_candidate(pos)
            if idx >= 0:
                self.candidate_clicked.emit(idx)
                return
        super().mouseReleaseEvent(event)

    def _show_memory_context_menu(self, idx: int, global_pos: QPoint) -> None:
        cand = self._candidates[idx]
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        pin_label = "取消置顶" if cand.pinned else "置顶记忆"
        act_pin = QAction(pin_label, menu)
        act_forget = QAction("忘掉此词", menu)
        act_pin.triggered.connect(lambda: self.pin_requested.emit(idx))
        act_forget.triggered.connect(lambda: self.forget_requested.emit(idx))
        menu.addAction(act_pin)
        menu.addAction(act_forget)
        menu.exec(global_pos)
