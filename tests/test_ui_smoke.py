"""UI smoke tests for CandidateWindow, MiniStatusBar, and ManagerDialog."""

import os
import tempfile
import unittest

from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QMouseEvent, QWheelEvent
from PyQt6.QtWidgets import QApplication

from config import ConfigManager
from engine.composer import Candidate
from engine.memory_store import MemoryStore
from ui.candidate_window import CandidateWindow
from ui.manager_dialog import ManagerDialog
from ui.status_bar import MiniStatusBar


class TestGeminiUISmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_candidate_window_themes_layouts_and_sprites(self) -> None:
        win = CandidateWindow()
        self.assertIsNotNone(win._portrait_pixmap)
        self.assertFalse(win._portrait_pixmap.isNull(), "cand_portrait sprite should load cleanly")
        self.assertIsNotNone(win._portrait_zodiac_pixmap)
        self.assertFalse(win._portrait_zodiac_pixmap.isNull(), "cand_portrait_zodiac sprite should load cleanly")
        self.assertIsNotNone(win._chibi_zodiac_pixmap)
        self.assertFalse(win._chibi_zodiac_pixmap.isNull(), "chibi_peek_zodiac sprite should load cleanly")

        cands = [
            Candidate(text="大声", consume_len=3),
            Candidate(text="dasheng@gmail.com", is_memory=True, memory_kind="email", pinned=True, consume_len=3),
            Candidate(text="但是", consume_len=3),
        ]

        for theme in ("dark", "gemini_dark"):
            for layout in ("horizontal", "vertical"):
                for sprite in ("normal", "excited", "english"):
                    win.set_appearance(theme=theme, layout_mode=layout, animation_enabled=True)
                    win.update_state(
                        query_text="das",
                        is_chinese=(sprite != "english"),
                        candidates=cands,
                        selected_index=0,
                        page_index=0,
                        total_pages=2,
                        sprite_state=sprite,
                        caret_rect=(200, 200, 202, 224),
                        locked_text="你在干",
                        raw_composition="sm",
                    )
                    win.repaint()
                    self.assertGreater(win.width(), 200)
                    self.assertGreater(win.height(), 80)
        # Breathing float animation advances phase when enabled & resets when disabled
        win.set_appearance(animation_enabled=True)
        win.show()
        self.app.processEvents()
        p0 = win._anim_phase
        win._on_anim_tick()
        self.assertNotEqual(win._anim_phase, p0)
        win.repaint()
        win.set_appearance(animation_enabled=False)
        self.assertEqual(win._anim_phase, 0.0)

        # Legacy 'light' theme falls back safely to 'dark'
        win.set_appearance(theme="light")
        self.assertEqual(win.theme, "dark")
        win.close()

    def test_status_bar_and_manager_dialog_crud(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                f.write('{"theme": "light"}')
            cfg = ConfigManager(cfg_path)
            self.assertEqual(cfg.get("theme"), "dark")

            mem = MemoryStore(os.path.join(tmp, "user.db"))
            mem.record_text("dasheng@gmail.com")

            bar = MiniStatusBar()
            self.assertIsNotNone(bar._bg_pixmap)
            self.assertFalse(bar._bg_pixmap.isNull())
            self.assertIsNotNone(bar._bg_zodiac_pixmap)
            self.assertFalse(bar._bg_zodiac_pixmap.isNull())
            self.assertEqual(bar.width(), 138)
            self.assertEqual(bar.height(), 78)
            bar.update_status(
                enabled=True, is_chinese=True, cn_punct=True, theme="dark", full_width=False, capslock=False
            )
            bar.repaint()
            bar.update_status(
                enabled=True, is_chinese=True, cn_punct=True, theme="gemini_dark", full_width=False, capslock=True
            )
            bar.repaint()

            # Clicking mode cell while CapsLock ON emits toggle_capslock_clicked, not toggle_mode_clicked
            caps_clicks: list[bool] = []
            mode_clicks: list[bool] = []
            bar.toggle_capslock_clicked.connect(lambda: caps_clicks.append(True))
            bar.toggle_mode_clicked.connect(lambda: mode_clicks.append(True))
            mode_pt = bar._btn_rects["mode"].center()
            bar.mousePressEvent(
                QMouseEvent(
                    QEvent.Type.MouseButtonPress,
                    mode_pt,
                    mode_pt,
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                )
            )
            bar.mouseReleaseEvent(
                QMouseEvent(
                    QEvent.Type.MouseButtonRelease,
                    mode_pt,
                    mode_pt,
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier,
                )
            )
            self.assertEqual(len(caps_clicks), 1)
            self.assertEqual(len(mode_clicks), 0)

            # Bottom-right punctuation cell is read-only status display: clicking does not emit toggle_punct_clicked
            punct_clicks: list[bool] = []
            bar.toggle_punct_clicked.connect(lambda: punct_clicks.append(True))
            punct_pt = bar._btn_rects["punct"].center()
            self.assertEqual(bar._hit_btn(punct_pt.toPoint()), "")
            bar.mousePressEvent(
                QMouseEvent(
                    QEvent.Type.MouseButtonPress,
                    punct_pt,
                    punct_pt,
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                )
            )
            bar.mouseReleaseEvent(
                QMouseEvent(
                    QEvent.Type.MouseButtonRelease,
                    punct_pt,
                    punct_pt,
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier,
                )
            )
            self.assertEqual(len(punct_clicks), 0)

            bar.update_status(
                enabled=False, is_chinese=False, cn_punct=False, theme="gemini_dark", full_width=True, capslock=False
            )
            bar.repaint()
            bar.close()

            dlg = ManagerDialog(cfg, mem)
            self.assertEqual(dlg.tabs.count(), 6)
            self.assertEqual(len(dlg.nav_buttons), 6)
            self.assertEqual(dlg.theme_combo.count(), 2)
            self.assertIn("dark", dlg.theme_cards)
            self.assertIn("gemini_dark", dlg.theme_cards)

            from config import resolve_sprite_path
            self.assertTrue(os.path.exists(resolve_sprite_path("excited_zodiac")))
            self.assertTrue(os.path.exists(resolve_sprite_path("english_zodiac")))

            # Instant theme card switch updates config, stylesheet, and wide status_bg preview
            dlg._on_theme_card_clicked("gemini_dark")
            self.assertEqual(cfg.get("theme"), "gemini_dark")
            self.assertTrue(dlg.theme_cards["gemini_dark"].selected)
            self.assertIn("#0A1022", dlg.styleSheet())
            self.assertGreater(
                dlg._sprite_previews["status_bg"].width(),
                dlg._sprite_previews["status_bg"].height(),
            )
            for skey in ("cand_portrait", "status_bg", "excited", "english"):
                pm = dlg._sprite_previews[skey].pixmap()
                self.assertIsNotNone(pm)
                self.assertFalse(pm.isNull())

            # Instant boolean & ignored-app list updates save immediately
            dlg.chk_fuzzy.setChecked(True)
            self.assertTrue(cfg.get("fuzzy_pinyin_enabled"))
            dlg.ignored_add_edit.setText("notepad.exe")
            dlg._on_add_ignored_app()
            self.assertIn("notepad.exe", cfg.get("ignored_apps"))

            # Step through all 6 pages cleanly
            dlg.show()
            for page_i in range(dlg.tabs.count()):
                dlg.set_page(page_i)
                self.app.processEvents()
                dlg.repaint()

            dlg.set_page(0)
            dlg.refresh_memory_table()
            self.assertEqual(dlg.mem_table.rowCount(), 1)
            mem.add_or_update_custom("https://gemini.google.com", kind="url", pinned=True)
            dlg.refresh_memory_table()
            self.assertEqual(dlg.mem_table.rowCount(), 2)
            self.assertEqual(dlg.lbl_mem_count.text(), "共 2 条")
            dlg.close()
            mem.close()

    def test_candidate_window_drag_and_reset_on_hide(self) -> None:
        win = CandidateWindow()
        cands = [Candidate(text="南欧", consume_len=2), Candidate(text="年藕", consume_len=2)]
        win.update_state(
            query_text="no",
            is_chinese=True,
            candidates=cands,
            selected_index=0,
            page_index=0,
            total_pages=1,
            sprite_state="normal",
            caret_rect=(120, 120, 122, 144),
        )
        win.repaint()
        self.app.processEvents()
        start_pos = win.pos()

        clicked: list[int] = []
        win.candidate_clicked.connect(clicked.append)

        # Drag card from banner area by (+180, +90)
        local_pt = QPointF(24, 16)
        press_global = QPointF(start_pos.x() + 24, start_pos.y() + 16)
        move_global = QPointF(press_global.x() + 180, press_global.y() + 90)
        win.mousePressEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonPress,
                local_pt,
                press_global,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        win.mouseMoveEvent(
            QMouseEvent(
                QEvent.Type.MouseMove,
                local_pt,
                move_global,
                Qt.MouseButton.NoButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        win.mouseReleaseEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonRelease,
                local_pt,
                move_global,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        self.assertTrue(win._user_dragged)
        self.assertEqual(clicked, [])
        dragged_pos = win.pos()
        self.assertGreater(dragged_pos.x(), start_pos.x() + 100)
        self.assertGreater(dragged_pos.y(), start_pos.y() + 50)

        # Further composition/page updates keep dragged position instead of snapping back
        win.update_state(
            query_text="nou",
            is_chinese=True,
            candidates=cands,
            selected_index=0,
            page_index=0,
            total_pages=1,
            sprite_state="typing",
            caret_rect=(120, 120, 122, 144),
        )
        self.assertEqual(win.pos(), dragged_pos)

        # Clicking first candidate without moving triggers selection
        r0 = win._cand_rects[0].translated(win._inner_rect.left() + 2, win._inner_rect.top() + 2).center()
        cand_global = QPointF(win.x() + r0.x(), win.y() + r0.y())
        win.mousePressEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonPress,
                r0,
                cand_global,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        win.mouseReleaseEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonRelease,
                r0,
                cand_global,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        self.assertEqual(clicked, [0])

        # Hiding resets _user_dragged so next typing session tracks the new caret
        win.hide()
        self.app.processEvents()
        self.assertFalse(win._user_dragged)
        win.update_state(
            query_text="n",
            is_chinese=True,
            candidates=cands,
            selected_index=0,
            page_index=0,
            total_pages=1,
            sprite_state="normal",
            caret_rect=(140, 160, 142, 184),
        )
        self.assertEqual(win.x(), 140)
        win.close()

    def test_candidate_window_expanded_panel_layout_interaction_and_wheel(self) -> None:
        win = CandidateWindow()
        cands80 = [
            Candidate(
                text=f"词{i}" if i != 10 else "记忆词条",
                is_memory=(i == 10),
                memory_kind="custom" if i == 10 else "",
                pinned=(i == 10),
                consume_len=2,
            )
            for i in range(80)
        ]

        expand_hits: list[bool] = []
        menu_hits: list[bool] = []
        prev_hits: list[bool] = []
        next_hits: list[bool] = []
        global_clicks: list[int] = []
        win.expand_toggled.connect(lambda: expand_hits.append(True))
        win.menu_clicked.connect(lambda: menu_hits.append(True))
        win.page_prev_requested.connect(lambda: prev_hits.append(True))
        win.page_next_requested.connect(lambda: next_hits.append(True))
        win.candidate_global_clicked.connect(global_clicks.append)

        # Collapsed state first
        win.update_state(
            query_text="yi",
            is_chinese=True,
            candidates=cands80[:5],
            selected_index=0,
            page_index=0,
            total_pages=16,
            sprite_state="normal",
            caret_rect=(180, 180, 182, 204),
            all_candidates=cands80,
            expanded=False,
            page_size=5,
        )
        win.repaint()
        collapsed_h = win.height()

        # Left-clicking ≡ emits expand_toggled (not menu_clicked)
        menu_center = win._menu_btn_rect.center()
        menu_global = QPointF(win.x() + menu_center.x(), win.y() + menu_center.y())
        win.mousePressEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonPress,
                menu_center,
                menu_global,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        win.mouseReleaseEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonRelease,
                menu_center,
                menu_global,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        self.assertEqual(len(expand_hits), 1)
        self.assertEqual(len(menu_hits), 0)

        # Right-clicking ≡ emits menu_clicked
        win.mousePressEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonPress,
                menu_center,
                menu_global,
                Qt.MouseButton.RightButton,
                Qt.MouseButton.RightButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        self.assertEqual(len(menu_hits), 1)

        # Expanded state across dark/gemini_dark themes & horizontal/vertical layouts
        for theme in ("dark", "gemini_dark"):
            for layout in ("horizontal", "vertical"):
                win.set_appearance(theme=theme, layout_mode=layout, animation_enabled=True)
                win.update_state(
                    query_text="yi",
                    is_chinese=True,
                    candidates=cands80[:5],
                    selected_index=0,
                    page_index=0,
                    total_pages=16,
                    sprite_state="excited",
                    caret_rect=(180, 180, 182, 204),
                    all_candidates=cands80,
                    expanded=True,
                    expanded_selected_global=0,
                    page_size=5,
                )
                win.repaint()
                self.assertGreater(win.height(), collapsed_h + 60)
                self.assertLessEqual(win._portrait_rect.height(), 96)
                self.assertGreater(win._expanded_rect.width(), win._inner_rect.width())
                self.assertGreaterEqual(len(win._expanded_pages), 2)

        # Reset to horizontal dark for navigation, wheel, and click tests
        win.set_appearance(theme="dark", layout_mode="horizontal", animation_enabled=True)
        win.update_state(
            query_text="yi",
            is_chinese=True,
            candidates=cands80[:5],
            selected_index=0,
            page_index=0,
            total_pages=16,
            sprite_state="excited",
            caret_rect=(180, 180, 182, 204),
            all_candidates=cands80,
            expanded=True,
            expanded_selected_global=0,
            page_size=5,
        )

        # Keyboard navigation across rows and expanded pages
        g1 = win.navigate_expanded("Down", 0)
        self.assertIsNotNone(g1)
        self.assertGreaterEqual(g1, 5)
        g2 = win.navigate_expanded("Right", g1)
        self.assertEqual(g2, g1 + 1)
        g3 = win.navigate_expanded("Left", g2)
        self.assertEqual(g3, g1)
        g4 = win.navigate_expanded("Up", g1)
        self.assertLess(g4, 5)

        g_next_page = win.navigate_expanded("PageDown", 0)
        self.assertEqual(win._expanded_page_idx, 1)
        self.assertGreater(g_next_page, 5)
        g_prev_page = win.navigate_expanded("PageUp", g_next_page)
        self.assertEqual(win._expanded_page_idx, 0)
        self.assertEqual(g_prev_page, 5)

        # Mouse wheel scrolling triggers page next / prev signals
        win.wheelEvent(
            QWheelEvent(
                QPointF(100, 100),
                QPointF(win.x() + 100, win.y() + 100),
                QPoint(0, 0),
                QPoint(0, -120),
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.ScrollUpdate,
                False,
            )
        )
        win.wheelEvent(
            QWheelEvent(
                QPointF(100, 100),
                QPointF(win.x() + 100, win.y() + 100),
                QPoint(0, 0),
                QPoint(0, 120),
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.ScrollUpdate,
                False,
            )
        )
        self.assertEqual(len(next_hits), 1)
        self.assertEqual(len(prev_hits), 1)

        # Clicking an expanded candidate inside _expanded_pages[0] emits candidate_global_clicked
        target_g_idx, target_local_rect = win._expanded_pages[0][0][0]
        exp_origin = win._expanded_rect.translated(2.0, 2.0).topLeft()
        click_pt = target_local_rect.translated(exp_origin.x(), exp_origin.y()).center()
        click_global = QPointF(win.x() + click_pt.x(), win.y() + click_pt.y())
        win.mousePressEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonPress,
                click_pt,
                click_global,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        win.mouseReleaseEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonRelease,
                click_pt,
                click_global,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        self.assertEqual(global_clicks, [target_g_idx])
        win.close()


if __name__ == "__main__":
    unittest.main()
