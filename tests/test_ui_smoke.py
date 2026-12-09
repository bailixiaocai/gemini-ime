"""UI smoke tests for CandidateWindow, MiniStatusBar, and ManagerDialog."""

import os
import tempfile
import unittest

from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QMouseEvent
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

        cands = [
            Candidate(text="大声", consume_len=3),
            Candidate(text="dasheng@gmail.com", is_memory=True, memory_kind="email", pinned=True, consume_len=3),
            Candidate(text="但是", consume_len=3),
        ]

        for theme in ("dark", "light"):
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
        win.close()

    def test_status_bar_and_manager_dialog_crud(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(os.path.join(tmp, "config.json"))
            mem = MemoryStore(os.path.join(tmp, "user.db"))
            mem.record_text("dasheng@gmail.com")

            bar = MiniStatusBar()
            self.assertIsNotNone(bar._bg_pixmap)
            self.assertFalse(bar._bg_pixmap.isNull())
            self.assertEqual(bar.width(), 138)
            self.assertEqual(bar.height(), 78)
            bar.update_status(
                enabled=True, is_chinese=True, cn_punct=True, theme="dark", full_width=False
            )
            bar.repaint()
            bar.update_status(
                enabled=False, is_chinese=False, cn_punct=False, theme="light", full_width=True
            )
            bar.repaint()
            bar.close()

            dlg = ManagerDialog(cfg, mem)
            dlg.refresh_memory_table()
            self.assertEqual(dlg.mem_table.rowCount(), 1)
            mem.add_or_update_custom("https://gemini.google.com", kind="url", pinned=True)
            dlg.refresh_memory_table()
            self.assertEqual(dlg.mem_table.rowCount(), 2)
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


if __name__ == "__main__":
    unittest.main()
