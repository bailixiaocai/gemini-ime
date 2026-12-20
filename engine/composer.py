"""Input composer managing Chinese/English modes, mixed memory candidates, punctuation, and key handling."""

from dataclasses import dataclass, field
from typing import Callable, Optional

from engine.memory_store import MemoryEntry, MemoryStore
from engine.pinyin_engine import PinyinEngine

CN_PUNCT_MAP: dict[str, str] = {
    ",": "，",
    ".": "。",
    "?": "？",
    "!": "！",
    ":": "：",
    ";": "；",
    "(": "（",
    ")": "）",
    "[": "【",
    "]": "】",
    "<": "《",
    ">": "》",
    "\\": "、",
    "^": "……",
    "_": "——",
    "~": "～",
    "$": "￥",
    "`": "·",
}

ASCII_WORD_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._%+-@/:")
DEFAULT_MAX_RESULTS = 40
EXPANDED_MAX_RESULTS = 200


@dataclass
class Candidate:
    text: str
    display_sub: str = ""
    is_memory: bool = False
    memory_kind: str = ""
    pinned: bool = False
    consume_len: int = 0
    py_joined: str = ""


@dataclass
class ComposerAction:
    """Result of handling a key or UI action."""

    commit_text: str = ""
    backspaces: int = 0
    consumed: bool = False
    state_changed: bool = True


class Composer:
    """Stateful IME composer coordinating PinyinEngine and MemoryStore."""

    def __init__(
        self,
        pinyin_engine: PinyinEngine,
        memory_store: MemoryStore,
        page_size: int = 5,
        cn_punct_default: bool = True,
        english_popup_enabled: bool = False,
        auto_learn_enabled: bool = True,
        password_heuristic_enabled: bool = True,
        numpad_mode: str = "raw_append",
    ) -> None:
        self.pinyin_engine = pinyin_engine
        self.memory_store = memory_store
        self.page_size = max(3, min(9, page_size))

        self.enabled: bool = True
        self.tsf_active: bool = True
        self.is_chinese: bool = True
        self.capslock: bool = False
        self.full_width: bool = False
        self.english_popup_enabled: bool = english_popup_enabled
        self.auto_learn_enabled: bool = auto_learn_enabled
        self.password_heuristic_enabled: bool = password_heuristic_enabled
        self.numpad_mode: str = numpad_mode
        self.is_password_field: bool = False
        self.is_ignored_app: bool = False
        self.is_elevated_app: bool = False

        self.composition: str = ""
        self.locked_segments: list[tuple[str, str]] = []  # [(word, py_slice), ...]
        self.en_buffer: str = ""
        self.candidates: list[Candidate] = []
        self.page_index: int = 0
        self.selected_index: int = 0
        self.expanded: bool = False
        self.expanded_selected_global: int = 0
        self.on_expanded_nav: Optional[Callable[[str, int], Optional[int]]] = None

        self._double_quote_open: bool = True
        self._single_quote_open: bool = True
        self.on_state_change: Optional[Callable[[], None]] = None

    @property
    def cn_punct(self) -> bool:
        """Punctuation is strictly bound to mode: Chinese -> '，。', English / CapsLock -> ',.'."""
        return self.is_chinese and not self.capslock

    @cn_punct.setter
    def cn_punct(self, _value: bool) -> None:
        pass

    @property
    def locked_text(self) -> str:
        return "".join(w for w, _ in self.locked_segments)

    @property
    def locked_py(self) -> str:
        return "".join(py for _, py in self.locked_segments)

    @property
    def display_composition(self) -> str:
        if self.locked_segments and self.composition:
            return f"{self.locked_text} {self.composition}"
        if self.locked_segments:
            return self.locked_text
        return self.composition

    def _is_alnum_composition(self) -> bool:
        return bool(self.composition) and any(not ("a" <= ch <= "z") for ch in self.composition.lower())

    @property
    def has_composition(self) -> bool:
        return bool(self.composition or self.locked_segments)

    @property
    def en_popup_visible(self) -> bool:
        return (not self.is_chinese) and (not self.capslock) and self.english_popup_enabled and bool(self.candidates)

    @property
    def popup_visible(self) -> bool:
        if (
            not self.enabled
            or not self.tsf_active
            or self.capslock
            or self.is_password_field
            or self.is_ignored_app
            or self.is_elevated_app
        ):
            return False
        if self.is_chinese:
            return bool(self.composition or self.locked_segments)
        return self.en_popup_visible

    @property
    def total_pages(self) -> int:
        if not self.candidates:
            return 0
        return (len(self.candidates) + self.page_size - 1) // self.page_size

    def current_page_candidates(self) -> list[Candidate]:
        start = self.page_index * self.page_size
        return self.candidates[start : start + self.page_size]

    def has_memory_hit(self) -> bool:
        return any(c.is_memory for c in self.current_page_candidates())

    def current_sprite_state(self) -> str:
        if self.has_memory_hit():
            return "excited"
        if not self.is_chinese:
            return "english"
        return "normal"

    def _notify(self) -> None:
        if self.on_state_change:
            self.on_state_change()

    def _refresh_candidates(self, keep_expanded: bool = False) -> None:
        if not keep_expanded:
            self.expanded = False
            self.expanded_selected_global = 0
        self.page_index = 0
        self.selected_index = 0
        max_res = EXPANDED_MAX_RESULTS if self.expanded else DEFAULT_MAX_RESULTS
        mem_limit = 60 if self.expanded else 8
        if self.is_chinese:
            if not self.composition:
                self.candidates = []
                self.expanded = False
                self.expanded_selected_global = 0
                return
            if self._is_alnum_composition():
                cands = [
                    Candidate(
                        text=self.composition,
                        is_memory=False,
                        consume_len=len(self.composition),
                    )
                ]
                mem_entries = self.memory_store.query_memory(self.composition, mode="en", limit=mem_limit)
                for m in mem_entries:
                    if m.text != self.composition:
                        cands.append(
                            Candidate(
                                text=m.text,
                                display_sub=m.kind,
                                is_memory=True,
                                memory_kind=m.kind,
                                pinned=m.pinned,
                                consume_len=len(self.composition),
                            )
                        )
                self.candidates = cands
            else:
                self.candidates = self._build_cn_candidates(self.composition, max_results=max_res)
        else:
            if not self.english_popup_enabled or len(self.en_buffer) < 2:
                self.candidates = []
                self.expanded = False
                self.expanded_selected_global = 0
                return
            en_limit = 60 if self.expanded else 15
            mem_entries = self.memory_store.query_memory(self.en_buffer, mode="en", limit=en_limit)
            self.candidates = [
                Candidate(
                    text=m.text,
                    display_sub=m.kind,
                    is_memory=True,
                    memory_kind=m.kind,
                    pinned=m.pinned,
                    consume_len=len(self.en_buffer),
                )
                for m in mem_entries
            ]
        if keep_expanded and self.candidates:
            self.expanded_selected_global = max(0, min(self.expanded_selected_global, len(self.candidates) - 1))
        elif keep_expanded:
            self.expanded_selected_global = 0

    def _build_cn_candidates(self, query: str, max_results: int = DEFAULT_MAX_RESULTS) -> list[Candidate]:
        py_results = self.pinyin_engine.query(query, max_results=max_results)
        mem_limit = 20 if max_results > DEFAULT_MAX_RESULTS else 8
        mem_entries = self.memory_store.query_memory(query, mode="cn", limit=mem_limit)

        py_cands = [
            Candidate(
                text=p.word,
                is_memory=False,
                consume_len=p.consume_len,
                py_joined=p.py_joined,
            )
            for p in py_results
        ]
        mem_cands = [
            Candidate(
                text=m.text,
                display_sub=m.kind,
                is_memory=True,
                memory_kind=m.kind,
                pinned=m.pinned,
                consume_len=len(query),
            )
            for m in mem_entries
        ]

        if not mem_cands:
            return py_cands

        # Interleave memory candidates prominently in first page
        # Strong match (pinned, freq >= 2, or email/url prefix >= 3 chars) goes to slot #2 (or #1 if no exact pinyin word)
        merged: list[Candidate] = []
        seen: set[str] = set()

        def is_strong_mem(idx: int) -> bool:
            m_entry = mem_entries[idx]
            if m_entry.pinned or m_entry.freq >= 2:
                return True
            if m_entry.kind in ("email", "url", "custom") and len(query) >= 3:
                return True
            return False

        # Place up to 1st strong memory at index 1 (or 0 if py_cands empty)
        strong_indices = [i for i in range(len(mem_cands)) if is_strong_mem(i)]
        normal_indices = [i for i in range(len(mem_cands)) if i not in strong_indices]

        if strong_indices:
            if py_cands:
                merged.append(py_cands[0])
                seen.add(py_cands[0].text)
            for idx in strong_indices[:2]:
                mc = mem_cands[idx]
                if mc.text not in seen:
                    merged.append(mc)
                    seen.add(mc.text)
            for pc in py_cands[1:]:
                if pc.text not in seen:
                    merged.append(pc)
                    seen.add(pc.text)
            for idx in strong_indices[2:] + normal_indices:
                mc = mem_cands[idx]
                if mc.text not in seen:
                    merged.append(mc)
                    seen.add(mc.text)
        else:
            # Place normal memory matches in slots 2..4 of page 1
            for pc in py_cands[:2]:
                merged.append(pc)
                seen.add(pc.text)
            for mc in mem_cands:
                if mc.text not in seen:
                    merged.append(mc)
                    seen.add(mc.text)
            for pc in py_cands[2:]:
                if pc.text not in seen:
                    merged.append(pc)
                    seen.add(pc.text)

        return merged

    def _learn_text(self, text: str) -> None:
        if not self.auto_learn_enabled or self.is_password_field or self.is_ignored_app or self.is_elevated_app:
            return
        self.memory_store.record_text(
            text,
            heuristic_enabled=self.password_heuristic_enabled,
        )

    def flush_en_buffer(self) -> None:
        """Commit buffered English word for auto-learning when typing boundary is reached."""
        if self.en_buffer:
            buf = self.en_buffer
            self.en_buffer = ""
            self._learn_text(buf)
            if not self.is_chinese:
                self.candidates = []
                self.page_index = 0
                self.selected_index = 0
                self.expanded = False
                self.expanded_selected_global = 0
            self._notify()

    def clear_all_buffers(self) -> None:
        self.composition = ""
        self.locked_segments = []
        self.en_buffer = ""
        self.candidates = []
        self.page_index = 0
        self.selected_index = 0
        self.expanded = False
        self.expanded_selected_global = 0
        self._notify()

    def toggle_enabled(self) -> bool:
        self.enabled = not self.enabled
        if not self.enabled:
            self.clear_all_buffers()
        else:
            self._notify()
        return self.enabled

    def toggle_mode(self) -> ComposerAction:
        """Toggle between Chinese and English modes (Sogou single-Shift behavior)."""
        commit = ""
        if self.is_chinese and (self.composition or self.locked_segments):
            commit = self.locked_text + self.composition
            self._learn_text(commit)
            self.composition = ""
            self.locked_segments = []
        elif not self.is_chinese:
            self.flush_en_buffer()

        self.is_chinese = not self.is_chinese
        self.candidates = []
        self.page_index = 0
        self.selected_index = 0
        self.expanded = False
        self.expanded_selected_global = 0
        self._notify()
        return ComposerAction(commit_text=commit, consumed=False, state_changed=True)

    def toggle_punctuation(self) -> bool:
        """Punctuation is strictly bound to Chinese/English/CapsLock mode and cannot be toggled independently."""
        return self.cn_punct

    def toggle_full_width(self) -> bool:
        self.full_width = not self.full_width
        self._notify()
        return self.full_width

    @staticmethod
    def _to_full_width(ch: str) -> str:
        if ch == " ":
            return "\u3000"
        if len(ch) == 1 and 0x21 <= ord(ch) <= 0x7E:
            return chr(ord(ch) + 0xFEE0)
        return ch

    def set_tsf_active(self, active: bool) -> None:
        if self.tsf_active == active:
            return
        self.tsf_active = active
        if not active and (self.composition or self.locked_segments or self.en_buffer or self.candidates):
            self.composition = ""
            self.locked_segments = []
            self.en_buffer = ""
            self.candidates = []
            self.expanded = False
            self.expanded_selected_global = 0
        self._notify()

    def set_capslock(self, active: bool) -> ComposerAction:
        """Sync system CapsLock state: turning ON commits/clears composition and switches to native uppercase."""
        active_b = bool(active)
        if self.capslock == active_b:
            return ComposerAction(consumed=False, state_changed=False)
        self.capslock = active_b
        commit = ""
        if active_b:
            if self.is_chinese and (self.composition or self.locked_segments):
                commit = self.locked_text + self.composition
                self._learn_text(commit)
                self.composition = ""
                self.locked_segments = []
                self.candidates = []
                self.page_index = 0
                self.selected_index = 0
                self.expanded = False
                self.expanded_selected_global = 0
            elif not self.is_chinese:
                self.flush_en_buffer()
        self._notify()
        return ComposerAction(commit_text=commit, consumed=False, state_changed=True)

    def set_context_flags(self, is_password: bool, is_ignored: bool, is_elevated: bool = False) -> None:
        changed = (
            (self.is_password_field != is_password)
            or (self.is_ignored_app != is_ignored)
            or (self.is_elevated_app != is_elevated)
        )
        self.is_password_field = is_password
        self.is_ignored_app = is_ignored
        self.is_elevated_app = is_elevated
        if (is_password or is_ignored or is_elevated) and (
            self.composition or self.locked_segments or self.en_buffer or self.candidates
        ):
            self.composition = ""
            self.locked_segments = []
            self.en_buffer = ""
            self.candidates = []
            self.expanded = False
            self.expanded_selected_global = 0
            changed = True
        if changed:
            self._notify()

    def set_expanded(self, expanded: bool) -> bool:
        """Expand or collapse the multi-row candidate panel and adjust candidate capacity."""
        if expanded and not self.popup_visible:
            self.expanded = False
            self.expanded_selected_global = 0
            return False
        if expanded == self.expanded:
            return self.expanded
        if expanded:
            prev_global = self.page_index * self.page_size + self.selected_index
            self.expanded = True
            self._refresh_candidates(keep_expanded=True)
            self.page_index = 0
            self.selected_index = 0
            self.expanded_selected_global = min(prev_global, max(0, len(self.candidates) - 1))
        else:
            self.expanded = False
            self.expanded_selected_global = 0
            self.page_index = 0
            self.selected_index = 0
        self._notify()
        return self.expanded

    def toggle_expanded(self) -> bool:
        return self.set_expanded(not self.expanded)

    def _commit_candidate(self, cand: Candidate) -> ComposerAction:
        self.expanded = False
        self.expanded_selected_global = 0

        if not self.is_chinese:
            buf = self.en_buffer
            self.en_buffer = ""
            self.candidates = []
            self.page_index = 0
            self.selected_index = 0
            self.memory_store.boost_memory(cand.text)
            self._notify()
            if buf and cand.text.startswith(buf):
                return ComposerAction(commit_text=cand.text[len(buf) :], backspaces=0, consumed=True)
            return ComposerAction(commit_text=cand.text, backspaces=len(buf), consumed=True)

        # Alphanumeric in-box composition selection (e.g. dasheng123456 or dasheng123456@gmail.com)
        if self._is_alnum_composition():
            commit = self.locked_text + cand.text
            self.locked_segments = []
            self.composition = ""
            self.candidates = []
            self.page_index = 0
            self.selected_index = 0
            if cand.is_memory:
                self.memory_store.boost_memory(cand.text)
            else:
                self._learn_text(cand.text)
            self._notify()
            return ComposerAction(commit_text=commit, consumed=True)

        # Chinese mode selection
        if cand.is_memory:
            self.memory_store.boost_memory(cand.text)
        else:
            py_key = cand.py_joined or self.composition[: cand.consume_len].lower()
            self.memory_store.boost_pinyin_word(cand.text, py_key)

        consumed_len = max(1, min(len(self.composition), cand.consume_len or len(self.composition)))
        consumed_py = self.composition[:consumed_len]
        remaining = self.composition[consumed_len:]

        if cand.is_memory:
            full_phrase = self.locked_text + cand.text
            self.composition = ""
            self.locked_segments = []
            self.candidates = []
            self.page_index = 0
            self._notify()
            return ComposerAction(commit_text=full_phrase, consumed=True)

        if remaining:
            # Lock selected segment inside candidate box and keep remaining pinyin
            self.locked_segments.append((cand.text, consumed_py))
            self.composition = remaining
            self._refresh_candidates()
            self._notify()
            return ComposerAction(commit_text="", consumed=True)

        # Finished full composition: commit locked segments + final segment together
        full_phrase = self.locked_text + cand.text
        full_raw_py = (self.locked_py + self.composition).lower()
        was_segmented = bool(self.locked_segments)
        self.locked_segments = []
        self.composition = ""
        self.candidates = []
        self.page_index = 0
        if 2 <= len(full_phrase) <= 12:
            self.memory_store.boost_user_phrase(full_phrase)
            if was_segmented and full_raw_py:
                self.memory_store.boost_pinyin_word(full_phrase, full_raw_py)
        if len(full_phrase) >= 4:
            self._learn_text(full_phrase)
        self._notify()
        return ComposerAction(commit_text=full_phrase, consumed=True)

    def select_candidate(self, index_in_page: int) -> ComposerAction:
        page = self.current_page_candidates()
        if index_in_page < 0 or index_in_page >= len(page):
            return ComposerAction(consumed=False, state_changed=False)
        return self._commit_candidate(page[index_in_page])

    def select_candidate_global(self, global_index: int) -> ComposerAction:
        if global_index < 0 or global_index >= len(self.candidates):
            return ComposerAction(consumed=False, state_changed=False)
        return self._commit_candidate(self.candidates[global_index])

    def forget_candidate(self, index_in_page: int) -> bool:
        page = self.current_page_candidates()
        if index_in_page < 0 or index_in_page >= len(page):
            return False
        cand = page[index_in_page]
        if not cand.is_memory:
            return False
        removed = self.memory_store.forget_text(cand.text)
        if removed:
            self._refresh_candidates(keep_expanded=self.expanded)
            self._notify()
        return removed

    def forget_candidate_global(self, global_index: int) -> bool:
        if global_index < 0 or global_index >= len(self.candidates):
            return False
        cand = self.candidates[global_index]
        if not cand.is_memory:
            return False
        removed = self.memory_store.forget_text(cand.text)
        if removed:
            self._refresh_candidates(keep_expanded=self.expanded)
            self._notify()
        return removed

    def toggle_pin_candidate(self, index_in_page: int) -> bool:
        page = self.current_page_candidates()
        if index_in_page < 0 or index_in_page >= len(page):
            return False
        cand = page[index_in_page]
        if not cand.is_memory:
            return False
        ok = self.memory_store.set_pinned(cand.text, not cand.pinned)
        if ok:
            self._refresh_candidates(keep_expanded=self.expanded)
            self._notify()
        return ok

    def toggle_pin_candidate_global(self, global_index: int) -> bool:
        if global_index < 0 or global_index >= len(self.candidates):
            return False
        cand = self.candidates[global_index]
        if not cand.is_memory:
            return False
        ok = self.memory_store.set_pinned(cand.text, not cand.pinned)
        if ok:
            self._refresh_candidates(keep_expanded=self.expanded)
            self._notify()
        return ok

    def next_page(self) -> bool:
        if self.page_index + 1 < self.total_pages:
            self.page_index += 1
            self.selected_index = 0
            self._notify()
            return True
        return False

    def prev_page(self) -> bool:
        if self.page_index > 0:
            self.page_index -= 1
            self.selected_index = 0
            self._notify()
            return True
        return False

    def move_selection(self, delta: int) -> None:
        page = self.current_page_candidates()
        if not page:
            return
        self.selected_index = (self.selected_index + delta) % len(page)
        self._notify()

    def _handle_expanded_navigation(self, key_name: str) -> None:
        if not self.candidates:
            return
        n = len(self.candidates)
        nxt: Optional[int] = None
        if self.on_expanded_nav is not None:
            nxt = self.on_expanded_nav(key_name, self.expanded_selected_global)
        else:
            cur = self.expanded_selected_global
            if key_name in ("Left", "Up"):
                nxt = (cur - 1) % n
            elif key_name in ("Right", "Down"):
                nxt = (cur + 1) % n
            elif key_name in ("-", "PageUp"):
                nxt = max(0, cur - 15)
            elif key_name in ("=", "PageDown"):
                nxt = min(n - 1, cur + 15)
        if nxt is not None:
            self.expanded_selected_global = max(0, min(n - 1, nxt))
        self._notify()

    def _map_cn_punctuation(self, ch: str) -> Optional[str]:
        if not self.cn_punct:
            return None
        if ch == '"':
            res = "“" if self._double_quote_open else "”"
            self._double_quote_open = not self._double_quote_open
            return res
        if ch == "'":
            res = "‘" if self._single_quote_open else "’"
            self._single_quote_open = not self._single_quote_open
            return res
        return CN_PUNCT_MAP.get(ch)

    def handle_key(
        self,
        key_name: str,
        char: str = "",
        ctrl: bool = False,
        alt: bool = False,
        shift: bool = False,
    ) -> ComposerAction:
        """Process a key event and return what to commit/consume."""
        if (
            not self.enabled
            or not self.tsf_active
            or self.capslock
            or self.is_password_field
            or self.is_ignored_app
            or self.is_elevated_app
        ):
            return ComposerAction(consumed=False, state_changed=False)

        # Ctrl+Shift+1..5 forgets a memory candidate on current page
        if ctrl and shift and key_name in ("1", "2", "3", "4", "5"):
            idx = int(key_name) - 1
            if self.popup_visible and self.forget_candidate(idx):
                return ComposerAction(consumed=True, state_changed=True)
            return ComposerAction(consumed=False, state_changed=False)

        if ctrl:
            return ComposerAction(consumed=False, state_changed=False)

        if not self.is_chinese:
            return self._handle_english_key(key_name, char, alt)
        if alt:
            return ComposerAction(consumed=False, state_changed=False)
        return self._handle_chinese_key(key_name, char, shift=shift)

    def _handle_english_key(self, key_name: str, char: str, alt: bool) -> ComposerAction:
        # Alt+1..5 selects English popup candidate
        if alt and key_name in ("1", "2", "3", "4", "5") and self.en_popup_visible:
            return self.select_candidate(int(key_name) - 1)
        if alt:
            return ComposerAction(consumed=False, state_changed=False)

        if self.en_popup_visible:
            if self.expanded:
                if key_name == "Tab":
                    return self.select_candidate_global(self.expanded_selected_global)
                if key_name == "Esc":
                    self.candidates = []
                    self.page_index = 0
                    self.selected_index = 0
                    self.expanded = False
                    self.expanded_selected_global = 0
                    self._notify()
                    return ComposerAction(consumed=True, state_changed=True)
                if key_name in ("Up", "Down", "Left", "Right", "PageUp", "PageDown"):
                    self._handle_expanded_navigation(key_name)
                    return ComposerAction(consumed=True, state_changed=True)
            else:
                if key_name == "Tab":
                    return self.select_candidate(self.selected_index)
                if key_name == "Esc":
                    self.candidates = []
                    self.page_index = 0
                    self.selected_index = 0
                    self.expanded = False
                    self.expanded_selected_global = 0
                    self._notify()
                    return ComposerAction(consumed=True, state_changed=True)
                if key_name in ("Up", "Left"):
                    self.move_selection(-1)
                    return ComposerAction(consumed=True, state_changed=True)
                if key_name in ("Down", "Right"):
                    self.move_selection(1)
                    return ComposerAction(consumed=True, state_changed=True)

        # Mirror typed characters without consuming them
        if key_name == "Backspace":
            if self.en_buffer:
                self.en_buffer = self.en_buffer[:-1]
                self._refresh_candidates()
                self._notify()
            return ComposerAction(consumed=False, state_changed=False)

        if char and char in ASCII_WORD_CHARS:
            self.en_buffer += char
            self._refresh_candidates()
            self._notify()
            return ComposerAction(consumed=False, state_changed=False)

        # Boundary keys (Space, Enter, Tab, punctuation, arrows) flush buffer for learning
        if key_name in ("Space", "Enter", "Tab", "Left", "Right", "Up", "Down", "Home", "End") or char:
            self.flush_en_buffer()
        return ComposerAction(consumed=False, state_changed=False)

    def _handle_chinese_key(self, key_name: str, char: str, shift: bool = False) -> ComposerAction:
        # Handle letter input (preserve typed case so Enter commits exact English while Space commits Chinese)
        if char and "a" <= char.lower() <= "z" and len(char) == 1:
            self.composition += char
            self._refresh_candidates()
            self._notify()
            return ComposerAction(consumed=True, state_changed=True)

        if not self.composition and not self.locked_segments:
            if key_name == "Numpad" and char:
                if self.full_width:
                    return ComposerAction(commit_text=self._to_full_width(char), consumed=True, state_changed=False)
                return ComposerAction(consumed=False, state_changed=False)

            if char:
                mapped = self._map_cn_punctuation(char)
                if mapped:
                    return ComposerAction(commit_text=mapped, consumed=True, state_changed=False)
                if self.full_width and 0x21 <= ord(char) <= 0x7E:
                    return ComposerAction(commit_text=self._to_full_width(char), consumed=True, state_changed=False)
            if self.full_width and key_name == "Space":
                return ComposerAction(commit_text="\u3000", consumed=True, state_changed=False)
            return ComposerAction(consumed=False, state_changed=False)

        # Composing / locked-segments controls
        if key_name == "Backspace":
            if self.composition:
                self.composition = self.composition[:-1]
            elif self.locked_segments:
                _, prev_py = self.locked_segments.pop()
                self.composition = prev_py
            self._refresh_candidates()
            self._notify()
            return ComposerAction(consumed=True, state_changed=True)

        if key_name == "Esc":
            self.composition = ""
            self.locked_segments = []
            self.candidates = []
            self.page_index = 0
            self.expanded = False
            self.expanded_selected_global = 0
            self._notify()
            return ComposerAction(consumed=True, state_changed=True)

        if key_name == "Enter":
            raw = self.locked_text + self.composition
            raw_comp = self.composition
            self.composition = ""
            self.locked_segments = []
            self.candidates = []
            self.page_index = 0
            self.expanded = False
            self.expanded_selected_global = 0
            self._learn_text(raw_comp or raw)
            self._notify()
            return ComposerAction(commit_text=raw, consumed=True, state_changed=True)

        if key_name == "Space":
            if self.candidates:
                if self.expanded:
                    return self.select_candidate_global(self.expanded_selected_global)
                return self.select_candidate(self.selected_index)
            raw = self.locked_text + self.composition
            self.composition = ""
            self.locked_segments = []
            self.candidates = []
            self.expanded = False
            self.expanded_selected_global = 0
            self._learn_text(raw)
            self._notify()
            return ComposerAction(commit_text=raw, consumed=True, state_changed=True)

        if key_name == "Tab":
            page = self.current_page_candidates()
            if page:
                mem_idx = next((i for i, c in enumerate(page) if c.is_memory), self.selected_index)
                return self.select_candidate(mem_idx)
            return ComposerAction(consumed=True, state_changed=False)

        if key_name == "Numpad":
            if self.numpad_mode == "select" and char in ("1", "2", "3", "4", "5", "6", "7", "8", "9"):
                idx = int(char) - 1
                if idx < len(self.current_page_candidates()):
                    return self.select_candidate(idx)
                return ComposerAction(consumed=True, state_changed=False)
            if self.numpad_mode == "sogou_commit":
                page = self.current_page_candidates()
                if page and 0 <= self.selected_index < len(page):
                    cand = page[self.selected_index]
                    base = self.locked_text + cand.text
                    if cand.is_memory:
                        self.memory_store.boost_memory(cand.text)
                    else:
                        py_key = cand.py_joined or self.composition[: cand.consume_len]
                        self.memory_store.boost_pinyin_word(cand.text, py_key)
                else:
                    base = self.locked_text + self.composition
                self.composition = ""
                self.locked_segments = []
                self.candidates = []
                self.page_index = 0
                self.expanded = False
                self.expanded_selected_global = 0
                self._notify()
                return ComposerAction(commit_text=base + char, consumed=True, state_changed=True)
            # Default 'raw_append': keep composition inside candidate box (e.g. dasheng123456|)
            self.composition += char
            self._refresh_candidates()
            self._notify()
            return ComposerAction(consumed=True, state_changed=True)

        if not shift and key_name in ("1", "2", "3", "4", "5", "6", "7", "8", "9"):
            idx = int(key_name) - 1
            if self.expanded:
                if idx < min(self.page_size, len(self.candidates)):
                    return self.select_candidate_global(idx)
                return ComposerAction(consumed=True, state_changed=False)
            if idx < len(self.current_page_candidates()):
                return self.select_candidate(idx)
            return ComposerAction(consumed=True, state_changed=False)

        if self.expanded and (
            key_name in ("Up", "Down", "Left", "Right")
            or (not shift and key_name in ("-", "=", "PageUp", "PageDown"))
        ):
            self._handle_expanded_navigation(key_name)
            return ComposerAction(consumed=True, state_changed=True)

        if not shift and key_name in ("-", "PageUp"):
            self.prev_page()
            return ComposerAction(consumed=True, state_changed=True)

        if not shift and key_name in ("=", "PageDown"):
            self.next_page()
            return ComposerAction(consumed=True, state_changed=True)

        if key_name in ("Up", "Left"):
            self.move_selection(-1)
            return ComposerAction(consumed=True, state_changed=True)

        if key_name in ("Down", "Right"):
            self.move_selection(1)
            return ComposerAction(consumed=True, state_changed=True)

        # Keep '@' in-box for emails (dasheng@ -> dasheng@gmail.com), and './:-' when already alphanumeric
        if char == "@" or (self._is_alnum_composition() and char and char in "./:-"):
            self.composition += char
            self._refresh_candidates()
            self._notify()
            return ComposerAction(consumed=True, state_changed=True)

        # Any other printable ASCII symbol commits selected candidate + mapped CN punctuation (or full-width/raw char)
        if char and len(char) == 1 and 0x21 <= ord(char) <= 0x7E:
            if self.candidates:
                if self.expanded:
                    act = self.select_candidate_global(self.expanded_selected_global)
                else:
                    act = self.select_candidate(self.selected_index)
                base = act.commit_text
            else:
                base = self.locked_text + self.composition
                self.composition = ""
                self.locked_segments = []
                self.candidates = []
                self.page_index = 0
                self.expanded = False
                self.expanded_selected_global = 0
                self._notify()
            punct = self._map_cn_punctuation(char)
            if punct is None:
                punct = self._to_full_width(char) if self.full_width else char
            return ComposerAction(commit_text=base + punct, consumed=True, state_changed=True)

        return ComposerAction(consumed=True, state_changed=False)
