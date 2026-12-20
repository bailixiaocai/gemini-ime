"""Sogou-style Gemini candidate window with inset pre-edit panel, seamless catgirl portrait, and dark/light themes."""

import math
import os
from typing import Optional

from PyQt6.QtCore import QPoint, QRectF, Qt, QTimer, pyqtSignal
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

from config import normalize_theme, resolve_sprite_path
from engine.composer import Candidate
from ui.win32_window import (
    apply_no_activate_style,
    ensure_topmost_no_activate,
    handle_no_activate_native_event,
)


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
    candidate_global_clicked = pyqtSignal(int)
    forget_requested = pyqtSignal(int)
    forget_global_requested = pyqtSignal(int)
    pin_requested = pyqtSignal(int)
    pin_global_requested = pyqtSignal(int)
    page_prev_requested = pyqtSignal()
    page_next_requested = pyqtSignal()
    menu_clicked = pyqtSignal()
    expand_toggled = pyqtSignal()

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
        self._all_candidates: list[Candidate] = []
        self._page_size: int = 5
        self._selected_index: int = 0
        self._hover_index: int = -1
        self._hover_global_idx: int = -1
        self._hover_ctrl: str = ""
        self._page_index: int = 0
        self._total_pages: int = 0
        self._sprite_state: str = "normal"

        self._expanded: bool = False
        self._expanded_selected_global: int = 0
        self._expanded_page_idx: int = 0
        self._expanded_pages: list[list[list[tuple[int, QRectF]]]] = []
        self._expanded_rect = QRectF()
        self._exp_prev_btn_rect = QRectF()
        self._exp_next_btn_rect = QRectF()
        self._top_card_h: int = 86
        self._last_caret_rect: Optional[tuple[int, int, int, int]] = None
        self._last_query_key: tuple[str, str, str] = ("", "", "")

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
        self._portrait_zodiac_pixmap: Optional[QPixmap] = None
        self._chibi_pixmap: Optional[QPixmap] = None
        self._chibi_zodiac_pixmap: Optional[QPixmap] = None
        self._movies: dict[str, QMovie] = {}
        self._active_movie: Optional[QMovie] = None
        self._chibi_movie: Optional[QMovie] = None

        self._font_query = QFont("Microsoft YaHei UI", 11)
        self._font_locked = QFont("Microsoft YaHei UI", 11, QFont.Weight.DemiBold)
        self._font_cand = QFont("Microsoft YaHei UI", 12)
        self._font_num = QFont("Segoe UI", 10)
        self._font_badge = QFont("Microsoft YaHei UI", 8, QFont.Weight.Bold)
        self._font_hint = QFont("Microsoft YaHei UI", 8)

        self._frame_pad = 5
        self._portrait_w = 78
        self._card_w = 290
        self._card_h = 82

        self._anim_phase: float = 0.0
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(55)
        self._anim_timer.timeout.connect(self._on_anim_tick)

        self.reload_sprites()

    def _on_anim_tick(self) -> None:
        if not self.animation_enabled or not self.isVisible():
            self._anim_timer.stop()
            return
        self._anim_phase = (self._anim_phase + 0.14) % (math.pi * 2.0)
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        apply_no_activate_style(int(self.winId()))
        if self.animation_enabled and not self._anim_timer.isActive():
            self._anim_timer.start()

    def hideEvent(self, event) -> None:
        self._anim_timer.stop()
        self._user_dragged = False
        self._drag_origin = None
        self._press_pos = None
        self._drag_moved = False
        self._expanded = False
        self._expanded_page_idx = 0
        self._hover_global_idx = -1
        self._hover_ctrl = ""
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
        self._portrait_zodiac_pixmap = None
        self._chibi_pixmap = None
        self._chibi_zodiac_pixmap = None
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

        p_zodiac_path = resolve_sprite_path("cand_portrait_zodiac", self.custom_sprites)
        if p_zodiac_path and os.path.exists(p_zodiac_path):
            zpm = QPixmap(p_zodiac_path)
            if not zpm.isNull():
                self._portrait_zodiac_pixmap = zpm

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

        chibi_zodiac_path = resolve_sprite_path("chibi_peek_zodiac", self.custom_sprites)
        if chibi_zodiac_path and os.path.exists(chibi_zodiac_path):
            czpm = QPixmap(chibi_zodiac_path)
            if not czpm.isNull():
                self._chibi_zodiac_pixmap = czpm
        self.update()

    def set_appearance(
        self,
        theme: Optional[str] = None,
        layout_mode: Optional[str] = None,
        animation_enabled: Optional[bool] = None,
    ) -> None:
        if theme is not None:
            self.theme = normalize_theme(theme)
        if layout_mode in ("horizontal", "vertical"):
            self.layout_mode = layout_mode
        if animation_enabled is not None:
            self.animation_enabled = bool(animation_enabled)
            if self.animation_enabled and self.isVisible():
                if not self._anim_timer.isActive():
                    self._anim_timer.start()
            elif not self.animation_enabled:
                self._anim_timer.stop()
                self._anim_phase = 0.0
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
        all_candidates: Optional[list[Candidate]] = None,
        expanded: bool = False,
        expanded_selected_global: int = 0,
        page_size: int = 5,
    ) -> None:
        query_key = (query_text, locked_text, raw_composition)
        was_expanded = self._expanded
        self._query_text = query_text
        self._locked_text = locked_text
        self._raw_composition = raw_composition if (locked_text or raw_composition) else query_text
        self._is_chinese = is_chinese
        self._candidates = list(candidates)
        self._all_candidates = list(all_candidates) if all_candidates is not None else list(candidates)
        self._page_size = max(1, int(page_size))
        self._selected_index = selected_index
        self._page_index = page_index
        self._total_pages = total_pages
        self._hover_index = -1
        self._hover_global_idx = -1
        self._hover_ctrl = ""
        self._sprite_state = sprite_state
        self._expanded = bool(expanded)
        self._expanded_selected_global = int(expanded_selected_global)

        if not self._expanded or query_key != self._last_query_key or (not was_expanded and self._expanded):
            self._expanded_page_idx = 0
        self._last_query_key = query_key

        if caret_rect is not None:
            self._last_caret_rect = caret_rect

        if "normal" in self._movies and self._active_movie is None:
            self._active_movie = self._movies["normal"]
            self._active_movie.start()

        self._recalculate_geometry()
        if self._expanded and self._expanded_selected_global >= self._page_size:
            target_page = self._find_expanded_page_for_global(self._expanded_selected_global)
            if target_page is not None and target_page != self._expanded_page_idx:
                self._expanded_page_idx = target_page
                self._recalculate_geometry()

        eff_caret = caret_rect if caret_rect is not None else self._last_caret_rect
        if self._user_dragged:
            cx, cy = self._clamp_to_screen(self.x(), self.y())
            if cx != self.x() or cy != self.y():
                self.move(cx, cy)
        elif eff_caret is not None:
            self._position_near_caret(eff_caret)
        if not self.isVisible():
            self.show()
        ensure_topmost_no_activate(int(self.winId()))
        self.update()

    def _find_expanded_page_for_global(self, global_idx: int) -> Optional[int]:
        for p_idx, page_rows in enumerate(self._expanded_pages):
            for row in page_rows:
                for g_idx, _ in row:
                    if g_idx == global_idx:
                        return p_idx
        return None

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
            top_inner_h = 6 + top_row_h + div_gap + rows_h + 26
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
            top_inner_h = 6 + top_row_h + div_gap + row_h + 6

        fp = self._frame_pad
        if self._expanded:
            min_card_w = 430
            if fp + inner_w + self._portrait_w + 2 < min_card_w:
                inner_w = min_card_w - fp - self._portrait_w - 2

        self._card_w = int(fp + inner_w + self._portrait_w + 2)
        self._top_card_h = int(max(82, fp * 2 + top_inner_h))
        self._inner_rect = QRectF(fp, fp, inner_w, self._top_card_h - fp * 2)

        if self._expanded:
            portrait_h = min(self._top_card_h, 96)
            self._portrait_rect = QRectF(fp + inner_w, 0, self._card_w - (fp + inner_w), portrait_h)

            exp_w = self._card_w - fp * 2
            exp_pad_x = 10.0
            exp_pad_y = 6.0
            exp_row_h = 28.0
            exp_row_gap = 4.0
            exp_col_gap = 6.0
            max_rows_per_page = 4
            footer_h = 22.0
            usable_w = max(80.0, exp_w - exp_pad_x * 2)

            extra = self._all_candidates[self._page_size :]
            all_rows: list[list[tuple[int, float]]] = []
            cur_row: list[tuple[int, float]] = []
            cur_x = 0.0
            for offset, cand in enumerate(extra):
                g_idx = self._page_size + offset
                item_w = max(34.0, 10.0 + fm_c.horizontalAdvance(cand.text) + 10.0)
                if cand.is_memory:
                    badge_txt = "置顶" if cand.pinned else "记忆"
                    item_w += fm_b.horizontalAdvance(badge_txt) + 15.0
                item_w = min(item_w, usable_w)
                if cur_row and (cur_x + item_w > usable_w):
                    all_rows.append(cur_row)
                    cur_row = [(g_idx, item_w)]
                    cur_x = item_w + exp_col_gap
                else:
                    cur_row.append((g_idx, item_w))
                    cur_x += item_w + exp_col_gap
            if cur_row:
                all_rows.append(cur_row)

            self._expanded_pages = []
            for start_r in range(0, len(all_rows), max_rows_per_page):
                page_rows: list[list[tuple[int, QRectF]]] = []
                ry = exp_pad_y
                for row_items in all_rows[start_r : start_r + max_rows_per_page]:
                    rx = exp_pad_x
                    placed_row: list[tuple[int, QRectF]] = []
                    for g_idx, item_w in row_items:
                        placed_row.append((g_idx, QRectF(rx, ry, item_w, exp_row_h)))
                        rx += item_w + exp_col_gap
                    page_rows.append(placed_row)
                    ry += exp_row_h + exp_row_gap
                self._expanded_pages.append(page_rows)

            if self._expanded_pages:
                self._expanded_page_idx = max(0, min(self._expanded_page_idx, len(self._expanded_pages) - 1))
            else:
                self._expanded_page_idx = 0

            active_rows = len(self._expanded_pages[self._expanded_page_idx]) if self._expanded_pages else 1
            rows_h = active_rows * exp_row_h + max(0, active_rows - 1) * exp_row_gap
            exp_h = exp_pad_y * 2 + rows_h + footer_h
            self._expanded_rect = QRectF(fp, self._top_card_h, exp_w, exp_h)
            self._card_h = int(self._top_card_h + exp_h + fp)
        else:
            self._expanded_pages = []
            self._expanded_rect = QRectF()
            self._card_h = self._top_card_h
            self._portrait_rect = QRectF(fp + inner_w, 0, self._card_w - (fp + inner_w), self._card_h)

        ox, oy = 2.0, 2.0
        inner_t = self._inner_rect.translated(ox, oy)
        ctrl_y = inner_t.bottom() - 28
        ctrl_h = 20
        self._menu_btn_rect = QRectF(inner_t.right() - 20, ctrl_y, 16, ctrl_h)
        self._next_btn_rect = QRectF(self._menu_btn_rect.left() - 16, ctrl_y, 12, ctrl_h)
        self._prev_btn_rect = QRectF(self._next_btn_rect.left() - 14, ctrl_y, 12, ctrl_h)

        if self._expanded and len(self._expanded_pages) > 1:
            exp_t = self._expanded_rect.translated(ox, oy)
            fy = exp_t.bottom() - 20
            self._exp_next_btn_rect = QRectF(exp_t.right() - 22, fy, 14, 16)
            self._exp_prev_btn_rect = QRectF(self._exp_next_btn_rect.left() - 18, fy, 14, 16)
        else:
            self._exp_prev_btn_rect = QRectF()
            self._exp_next_btn_rect = QRectF()

        self.resize(self._card_w + 4, self._card_h + 4)

    def navigate_expanded(self, key_name: str, cur_global: int) -> Optional[int]:
        """Handle directional/paging navigation across the top bar and active expanded panel."""
        if not self._expanded or not self._all_candidates:
            return None
        total_pages = len(self._expanded_pages)

        if key_name in ("=", "PageDown"):
            if total_pages > 0 and self._expanded_page_idx + 1 < total_pages:
                self._expanded_page_idx += 1
                self._recalculate_geometry()
                return self._expanded_pages[self._expanded_page_idx][0][0][0]
            return cur_global

        if key_name in ("-", "PageUp"):
            if self._expanded_page_idx > 0:
                self._expanded_page_idx -= 1
                self._recalculate_geometry()
                return self._expanded_pages[self._expanded_page_idx][0][0][0]
            return cur_global

        visible_rows: list[list[tuple[int, float]]] = []
        top_count = min(self._page_size, len(self._cand_rects), len(self._all_candidates))
        if top_count > 0:
            if self.layout_mode == "vertical":
                for idx in range(top_count):
                    cx = self._cand_rects[idx].translated(self._inner_rect.left(), self._inner_rect.top()).center().x()
                    visible_rows.append([(idx, cx)])
            else:
                row0: list[tuple[int, float]] = []
                for idx in range(top_count):
                    cx = self._cand_rects[idx].translated(self._inner_rect.left(), self._inner_rect.top()).center().x()
                    row0.append((idx, cx))
                visible_rows.append(row0)

        if total_pages > 0 and 0 <= self._expanded_page_idx < total_pages:
            for row in self._expanded_pages[self._expanded_page_idx]:
                placed: list[tuple[int, float]] = []
                for g_idx, local_r in row:
                    cx = local_r.translated(self._expanded_rect.left(), self._expanded_rect.top()).center().x()
                    placed.append((g_idx, cx))
                if placed:
                    visible_rows.append(placed)

        if not visible_rows:
            return cur_global

        r_idx, c_idx = -1, -1
        for ri, row in enumerate(visible_rows):
            for ci, (g_idx, _) in enumerate(row):
                if g_idx == cur_global:
                    r_idx, c_idx = ri, ci
                    break
            if r_idx >= 0:
                break
        if r_idx < 0:
            r_idx, c_idx = 0, 0

        cur_cx = visible_rows[r_idx][c_idx][1]

        def _closest_in_row(target_row: list[tuple[int, float]], ref_x: float) -> int:
            return min(target_row, key=lambda item: abs(item[1] - ref_x))[0]

        if key_name == "Left":
            if c_idx > 0:
                return visible_rows[r_idx][c_idx - 1][0]
            if r_idx > 0:
                return visible_rows[r_idx - 1][-1][0]
            if self._expanded_page_idx > 0:
                self._expanded_page_idx -= 1
                self._recalculate_geometry()
                return self._expanded_pages[self._expanded_page_idx][-1][-1][0]
            return cur_global

        if key_name == "Right":
            if c_idx + 1 < len(visible_rows[r_idx]):
                return visible_rows[r_idx][c_idx + 1][0]
            if r_idx + 1 < len(visible_rows):
                return visible_rows[r_idx + 1][0][0]
            if self._expanded_page_idx + 1 < total_pages:
                self._expanded_page_idx += 1
                self._recalculate_geometry()
                return self._expanded_pages[self._expanded_page_idx][0][0][0]
            return cur_global

        if key_name == "Up":
            if r_idx > 0:
                return _closest_in_row(visible_rows[r_idx - 1], cur_cx)
            if self._expanded_page_idx > 0:
                self._expanded_page_idx -= 1
                self._recalculate_geometry()
                last_row = [
                    (g_idx, lr.translated(self._expanded_rect.left(), self._expanded_rect.top()).center().x())
                    for g_idx, lr in self._expanded_pages[self._expanded_page_idx][-1]
                ]
                return _closest_in_row(last_row, cur_cx)
            return cur_global

        if key_name == "Down":
            if r_idx + 1 < len(visible_rows):
                return _closest_in_row(visible_rows[r_idx + 1], cur_cx)
            if self._expanded_page_idx + 1 < total_pages:
                self._expanded_page_idx += 1
                self._recalculate_geometry()
                first_row = [
                    (g_idx, lr.translated(self._expanded_rect.left(), self._expanded_rect.top()).center().x())
                    for g_idx, lr in self._expanded_pages[self._expanded_page_idx][0]
                ]
                return _closest_in_row(first_row, cur_cx)
            return cur_global

        return cur_global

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
        if self.theme == "gemini_dark":
            # Cold starry-blue night theme inspired by the Gemini Zodiac Goddess artwork
            return {
                "frame1": QColor(13, 21, 50, 252),
                "frame2": QColor(30, 44, 98, 252),
                "border": QColor(125, 211, 252, 195),
                "inner_bg": QColor(9, 15, 36, 252),
                "banner_l": QColor(10, 16, 38, 252),
                "banner_m": QColor(18, 30, 68, 245),
                "banner_r": QColor(28, 44, 94, 236),
                "tray_bg": QColor(8, 13, 32, 250),
                "star1": QColor(125, 211, 252, 235),
                "star2": QColor(253, 230, 138, 215),
                "constellation": QColor(125, 211, 252, 72),
                "locked": QColor(196, 181, 253),
                "query": QColor(125, 211, 252),
                "caret": QColor(186, 230, 253),
                "cand_sel": QColor(125, 211, 252),
                "cand_text": QColor(232, 242, 255),
                "num_text": QColor(126, 152, 198),
                "hover_bg": QColor(125, 211, 252, 26),
                "sel_bg": QColor(56, 189, 248, 56),
                "mem_bg1": QColor(56, 189, 248),
                "mem_bg2": QColor(129, 140, 248),
                "divider": QColor(125, 211, 252, 105),
                "ctrl": QColor(165, 206, 252),
                "ctrl_dim": QColor(70, 88, 128),
            }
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

        # Right-side seamless portrait (select dark catgirl or zodiac goddess unless custom override)
        pr = self._portrait_rect.translated(ox, oy)
        has_custom_portrait = bool((self.custom_sprites.get("cand_portrait") or "").strip())
        if (
            self.theme == "gemini_dark"
            and not has_custom_portrait
            and self._portrait_zodiac_pixmap
            and not self._portrait_zodiac_pixmap.isNull()
        ):
            pm = self._portrait_zodiac_pixmap
        elif (
            self.theme == "dark"
            and not has_custom_portrait
            and self._portrait_dark_pixmap
            and not self._portrait_dark_pixmap.isNull()
        ):
            pm = self._portrait_dark_pixmap
        else:
            pm = self._active_movie.currentPixmap() if self._active_movie else self._portrait_pixmap
        if pm and not pm.isNull():
            sw = float(pm.width())
            sh = float(pm.height())
            tw = max(1.0, float(pr.width()))
            th = max(1.0, float(pr.height()))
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
            p.drawPixmap(pr, pm, QRectF(sx, sy, crop_w, crop_h))

        # Subtle sparkle indicator when memory hit or EN badge in English mode
        if self._sprite_state == "excited":
            if self.theme == "gemini_dark":
                draw_gemini_star(p, pr.right() - 14, pr.top() + 14, 7.0, QColor(125, 211, 252), QColor(253, 230, 138))
            else:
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
        has_custom_chibi = bool((self.custom_sprites.get("chibi_peek") or "").strip())
        if (
            self.theme == "gemini_dark"
            and not has_custom_chibi
            and self._chibi_zodiac_pixmap
            and not self._chibi_zodiac_pixmap.isNull()
        ):
            chibi_pm = self._chibi_zodiac_pixmap
        else:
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
                bob_dy = ((math.sin(self._anim_phase) + 1.0) * 1.05) if self.animation_enabled else 0.0
                chibi_y = div_y - chibi_h + 1.6 + bob_dy
                chibi_box = QRectF(chibi_x, div_y - chibi_h + 2.0, chibi_w, chibi_h)

                p.save()
                chibi_clip = QPainterPath()
                chibi_clip.addRect(QRectF(0.0, 0.0, float(self.width()), div_y + 1.8))
                p.setClipPath(outer_clip.intersected(chibi_clip))
                p.setOpacity(chibi_alpha)
                p.drawPixmap(
                    QRectF(chibi_x, chibi_y, chibi_w, chibi_h),
                    chibi_pm,
                    QRectF(0.0, 0.0, float(chibi_pm.width()), float(chibi_pm.height())),
                )
                p.restore()

                # Excited memory-hit sparkles around chibi
                if self._sprite_state == "excited":
                    p.save()
                    p.setClipPath(outer_clip)
                    p.setOpacity(chibi_alpha)
                    if self.theme == "gemini_dark":
                        s_c1 = QColor(125, 211, 252, 240)
                        s_c2 = QColor(253, 230, 138, 225)
                    else:
                        s_c1 = QColor(253, 224, 71, 240)
                        s_c2 = QColor(244, 114, 182, 235)
                    tw1 = (1.0 + 0.16 * math.sin(self._anim_phase)) if self.animation_enabled else 1.0
                    tw2 = (1.0 + 0.16 * math.sin(self._anim_phase + 2.1)) if self.animation_enabled else 1.0
                    tw3 = (1.0 + 0.18 * math.sin(self._anim_phase + 4.2)) if self.animation_enabled else 1.0
                    if chibi_x - 10.0 > text_end_x + 4.0:
                        draw_gemini_star(p, chibi_x - 7.0, inner.top() + 11.0, 5.2 * tw1, s_c1, s_c2)
                    if chibi_x + chibi_w + 9.0 < inner.right() - 4.0:
                        draw_gemini_star(p, chibi_x + chibi_w + 6.0, inner.top() + 13.0, 5.8 * tw2, s_c2, s_c1)
                    if chibi_x - 16.0 > text_end_x + 4.0:
                        draw_gemini_star(p, chibi_x - 15.0, inner.top() + 23.0, 3.6 * tw3, s_c2, s_c1)
                    p.restore()

        # Subtle constellation line decoration in Gemini Zodiac dark mode (open left-center banner area)
        if self.theme == "gemini_dark" and avail_w >= 80.0:
            c_pts = [
                (text_end_x + avail_w * 0.14, inner.top() + 18.0),
                (text_end_x + avail_w * 0.25, inner.top() + 10.0),
                (text_end_x + avail_w * 0.34, inner.top() + 22.0),
                (text_end_x + avail_w * 0.42, inner.top() + 13.0),
            ]
            if all(
                (px_c > text_end_x + 4.0 and px_c < inner.right() - 6.0)
                and (chibi_box is None or not chibi_box.adjusted(-8, -4, 8, 4).contains(px_c, py_c))
                for px_c, py_c in c_pts
            ):
                p.save()
                p.setPen(QPen(pal.get("constellation", QColor(125, 211, 252, 72)), 0.9))
                for i in range(len(c_pts) - 1):
                    p.drawLine(
                        int(c_pts[i][0]),
                        int(c_pts[i][1]),
                        int(c_pts[i + 1][0]),
                        int(c_pts[i + 1][1]),
                    )
                p.setPen(Qt.PenStyle.NoPen)
                for idx_pt, (px_c, py_c) in enumerate(c_pts):
                    p.setBrush(pal["star2"] if idx_pt == 1 else pal["star1"])
                    p.drawEllipse(QRectF(px_c - 1.5, py_c - 1.5, 3.0, 3.0))
                p.restore()

        # Subtle decorative Gemini mini sparkles in open banner whitespace (avoiding text & chibi)
        if avail_w >= 55.0:
            star_spots = [
                (text_end_x + avail_w * 0.24, inner.top() + 11.0, 4.0, pal["star1"], pal["star2"]),
                (inner.right() - 15.0, inner.top() + 12.0, 4.5, pal["star2"], pal["star1"]),
                (text_end_x + avail_w * 0.80, inner.top() + 22.0, 3.2, pal["star1"], pal["star2"]),
            ]
            for s_idx, (sx, sy, sr, sc1, sc2) in enumerate(star_spots):
                if sx - sr <= text_end_x + 2.0 or sx + sr >= inner.right() - 4.0:
                    continue
                if chibi_box is not None and chibi_box.adjusted(-6, -4, 6, 4).contains(sx, sy):
                    continue
                if self.animation_enabled:
                    pulse = 0.5 + 0.5 * math.sin(self._anim_phase + s_idx * 1.85)
                    eff_r = sr * (0.86 + 0.28 * pulse)
                    p.save()
                    p.setOpacity(0.68 + 0.32 * pulse)
                    draw_gemini_star(p, sx, sy, eff_r, sc1, sc2)
                    p.restore()
                else:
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
            is_sel = (idx == self._expanded_selected_global) if self._expanded else (idx == self._selected_index)
            is_hover = (idx == self._hover_global_idx) if self._expanded else (idx == self._hover_index)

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

        # Bottom-right Sogou controls: ◀  ▶ | ≡ (or ∧ when expanded)
        ctrl_y = inner.bottom() - 28
        ctrl_h = 20
        self._menu_btn_rect = QRectF(inner.right() - 20, ctrl_y, 16, ctrl_h)
        self._next_btn_rect = QRectF(self._menu_btn_rect.left() - 16, ctrl_y, 12, ctrl_h)
        self._prev_btn_rect = QRectF(self._next_btn_rect.left() - 14, ctrl_y, 12, ctrl_h)

        if self._expanded:
            has_prev = self._expanded_page_idx > 0
            has_next = (self._expanded_page_idx + 1) < len(self._expanded_pages)
        else:
            has_prev = self._page_index > 0
            has_next = (self._page_index + 1) < self._total_pages

        # ◀ arrow
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(pal["ctrl"] if has_prev else pal["ctrl_dim"])
        pcx, pcy = self._prev_btn_rect.center().x(), self._prev_btn_rect.center().y()
        prev_tri = QPainterPath()
        prev_tri.moveTo(pcx - 3, pcy)
        prev_tri.lineTo(pcx + 3, pcy - 4.5)
        prev_tri.lineTo(pcx + 3, pcy + 4.5)
        prev_tri.closeSubpath()
        p.drawPath(prev_tri)

        # ▶ arrow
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

        # ≡ hamburger / ∧ collapse icon
        mcx, mcy = self._menu_btn_rect.center().x(), self._menu_btn_rect.center().y()
        if self._expanded:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(pal["sel_bg"])
            p.drawRoundedRect(self._menu_btn_rect.adjusted(-1, 0, 1, 0), 4, 4)
            chev = QPainterPath()
            chev.moveTo(mcx - 4.5, mcy + 2.0)
            chev.lineTo(mcx, mcy - 2.5)
            chev.lineTo(mcx + 4.5, mcy + 2.0)
            chev_pen = QPen(pal["cand_sel"], 1.8)
            chev_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            chev_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(chev_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(chev)
        else:
            if self._hover_ctrl == "menu":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(pal["hover_bg"])
                p.drawRoundedRect(self._menu_btn_rect.adjusted(-1, 0, 1, 0), 4, 4)
            p.setPen(QPen(pal["ctrl"], 1.4))
            for dy in (-3.5, 0.0, 3.5):
                p.drawLine(int(mcx - 5), int(mcy + dy), int(mcx + 5), int(mcy + dy))

        # Full-width expanded multi-row candidate tray
        if self._expanded and self._expanded_rect.isValid():
            exp_r = self._expanded_rect.translated(ox, oy)
            p.save()
            exp_clip = QPainterPath()
            exp_clip.addRoundedRect(exp_r, 6, 6)
            p.setClipPath(exp_clip)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(pal["tray_bg"])
            p.drawRect(exp_r)

            # Top accent separator between top card and expanded tray
            p.setPen(QPen(pal["divider"], 1.0))
            p.drawLine(int(exp_r.left() + 8), int(exp_r.top() + 1), int(exp_r.right() - 8), int(exp_r.top() + 1))

            if self._expanded_pages and 0 <= self._expanded_page_idx < len(self._expanded_pages):
                for row in self._expanded_pages[self._expanded_page_idx]:
                    for g_idx, local_r in row:
                        if g_idx >= len(self._all_candidates):
                            continue
                        cand = self._all_candidates[g_idx]
                        r = local_r.translated(exp_r.left(), exp_r.top())
                        is_sel = g_idx == self._expanded_selected_global
                        is_hover = g_idx == self._hover_global_idx

                        if is_sel:
                            p.setBrush(pal["sel_bg"])
                            p.setPen(QPen(pal["border"], 1.0))
                            p.drawRoundedRect(r, 5, 5)
                        elif is_hover:
                            p.setBrush(pal["hover_bg"])
                            p.setPen(Qt.PenStyle.NoPen)
                            p.drawRoundedRect(r, 5, 5)

                        tw = fm_c.horizontalAdvance(cand.text)
                        p.setFont(self._font_cand)
                        p.setPen(pal["cand_sel"] if is_sel else pal["cand_text"])
                        if cand.is_memory:
                            tx = r.left() + 8
                            p.drawText(
                                QRectF(tx, r.top(), tw + 2, r.height()),
                                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                                cand.text,
                            )
                            badge_txt = "置顶" if cand.pinned else "记忆"
                            bw = fm_b.horizontalAdvance(badge_txt) + 10
                            bx = tx + tw + 4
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
                        else:
                            p.drawText(r, Qt.AlignmentFlag.AlignCenter, cand.text)
            else:
                p.setFont(self._font_cand)
                p.setPen(pal["num_text"])
                p.drawText(
                    QRectF(exp_r.left() + 12, exp_r.top() + 6, exp_r.width() - 24, 28),
                    Qt.AlignmentFlag.AlignCenter,
                    "暂无更多候选词",
                )

            # Expanded tray footer: page indicator + mini paging buttons
            total_exp_pages = len(self._expanded_pages)
            extra_cnt = max(0, len(self._all_candidates) - self._page_size)
            if total_exp_pages > 1:
                hint = f"更多候选  {self._expanded_page_idx + 1} / {total_exp_pages} 页 · 滚轮/方向键翻页"
            elif extra_cnt > 0:
                hint = f"共 {extra_cnt} 个更多候选 · 右键「≡」打开设置"
            else:
                hint = "右键「≡」打开设置"

            p.setFont(self._font_hint)
            p.setPen(pal["num_text"])
            p.drawText(
                QRectF(exp_r.left() + 10, exp_r.bottom() - 20, exp_r.width() - 60, 16),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                hint,
            )

            if total_exp_pages > 1 and self._exp_prev_btn_rect.isValid() and self._exp_next_btn_rect.isValid():
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(pal["ctrl"] if has_prev else pal["ctrl_dim"])
                epcx, epcy = self._exp_prev_btn_rect.center().x(), self._exp_prev_btn_rect.center().y()
                ep_tri = QPainterPath()
                ep_tri.moveTo(epcx - 3, epcy)
                ep_tri.lineTo(epcx + 3, epcy - 4)
                ep_tri.lineTo(epcx + 3, epcy + 4)
                ep_tri.closeSubpath()
                p.drawPath(ep_tri)

                p.setBrush(pal["ctrl"] if has_next else pal["ctrl_dim"])
                encx, ency = self._exp_next_btn_rect.center().x(), self._exp_next_btn_rect.center().y()
                en_tri = QPainterPath()
                en_tri.moveTo(encx + 3, ency)
                en_tri.lineTo(encx - 3, ency - 4)
                en_tri.lineTo(encx - 3, ency + 4)
                en_tri.closeSubpath()
                p.drawPath(en_tri)

            p.restore()

    def _hit_test_candidate(self, pos: QPoint) -> int:
        ox, oy = 2.0, 2.0
        inner = self._inner_rect.translated(ox, oy)
        for idx, r in enumerate(self._cand_rects):
            if r.translated(inner.left(), inner.top()).contains(pos.x(), pos.y()):
                return idx
        return -1

    def _hit_test_expanded_candidate(self, pos: QPoint) -> int:
        if not self._expanded or not self._expanded_rect.isValid():
            return -1
        if not (0 <= self._expanded_page_idx < len(self._expanded_pages)):
            return -1
        ox, oy = 2.0, 2.0
        exp_r = self._expanded_rect.translated(ox, oy)
        for row in self._expanded_pages[self._expanded_page_idx]:
            for g_idx, local_r in row:
                if local_r.translated(exp_r.left(), exp_r.top()).contains(pos.x(), pos.y()):
                    return g_idx
        return -1

    def _hit_test_ctrl(self, pos: QPoint) -> str:
        for name, rect in (
            ("prev", self._prev_btn_rect),
            ("next", self._next_btn_rect),
            ("menu", self._menu_btn_rect),
            ("exp_prev", self._exp_prev_btn_rect),
            ("exp_next", self._exp_next_btn_rect),
        ):
            if rect.isValid() and rect.contains(pos.x(), pos.y()):
                return name
        return ""

    def _is_over_interactive(self, pos: QPoint) -> bool:
        if self._hit_test_candidate(pos) >= 0:
            return True
        if self._hit_test_expanded_candidate(pos) >= 0:
            return True
        if self._hit_test_ctrl(pos):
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
        exp_idx = self._hit_test_expanded_candidate(pos) if idx < 0 else -1
        g_hover = idx if idx >= 0 else exp_idx
        ctrl_hover = self._hit_test_ctrl(pos)

        changed = False
        if idx != self._hover_index:
            self._hover_index = idx
            changed = True
        if g_hover != self._hover_global_idx:
            self._hover_global_idx = g_hover
            changed = True
        if ctrl_hover != self._hover_ctrl:
            self._hover_ctrl = ctrl_hover
            changed = True
        if changed:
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
            if self._menu_btn_rect.contains(pos.x(), pos.y()):
                self.menu_clicked.emit()
                return
            idx = self._hit_test_candidate(pos)
            if idx >= 0:
                cands = self._all_candidates if self._expanded else self._candidates
                if idx < len(cands) and cands[idx].is_memory:
                    self._show_memory_context_menu(idx, event.globalPosition().toPoint(), is_global=self._expanded)
                    return
            g_idx = self._hit_test_expanded_candidate(pos)
            if g_idx >= 0 and g_idx < len(self._all_candidates) and self._all_candidates[g_idx].is_memory:
                self._show_memory_context_menu(g_idx, event.globalPosition().toPoint(), is_global=True)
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
            if self._prev_btn_rect.contains(pos.x(), pos.y()) or (
                self._exp_prev_btn_rect.isValid() and self._exp_prev_btn_rect.contains(pos.x(), pos.y())
            ):
                self.page_prev_requested.emit()
                return
            if self._next_btn_rect.contains(pos.x(), pos.y()) or (
                self._exp_next_btn_rect.isValid() and self._exp_next_btn_rect.contains(pos.x(), pos.y())
            ):
                self.page_next_requested.emit()
                return
            if self._menu_btn_rect.contains(pos.x(), pos.y()):
                self.expand_toggled.emit()
                return
            idx = self._hit_test_candidate(pos)
            if idx >= 0:
                if self._expanded:
                    self.candidate_global_clicked.emit(idx)
                else:
                    self.candidate_clicked.emit(idx)
                return
            g_idx = self._hit_test_expanded_candidate(pos)
            if g_idx >= 0:
                self.candidate_global_clicked.emit(g_idx)
                return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:
        delta = event.angleDelta().y()
        if delta < 0:
            self.page_next_requested.emit()
        elif delta > 0:
            self.page_prev_requested.emit()
        event.accept()

    def _show_memory_context_menu(self, idx: int, global_pos: QPoint, is_global: bool = False) -> None:
        cands = self._all_candidates if is_global else self._candidates
        cand = cands[idx]
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        pin_label = "取消置顶" if cand.pinned else "置顶记忆"
        act_pin = QAction(pin_label, menu)
        act_forget = QAction("忘掉此词", menu)
        if is_global:
            act_pin.triggered.connect(lambda: self.pin_global_requested.emit(idx))
            act_forget.triggered.connect(lambda: self.forget_global_requested.emit(idx))
        else:
            act_pin.triggered.connect(lambda: self.pin_requested.emit(idx))
            act_forget.triggered.connect(lambda: self.forget_requested.emit(idx))
        menu.addAction(act_pin)
        menu.addAction(act_forget)
        menu.exec(global_pos)
