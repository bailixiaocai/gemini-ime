"""Unit tests for offline PinyinEngine, MemoryStore privacy & predictive recall, and Composer."""

import os
import tempfile
import unittest

from config import resolve_resource_path
from engine.composer import Composer
from engine.memory_store import MemoryStore, should_auto_learn
from engine.pinyin_engine import PinyinEngine


class TestGeminiIMEEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.user_db = os.path.join(self.tmp_dir.name, "user_data.db")
        self.pinyin_db = resolve_resource_path(os.path.join("data", "pinyin.db"))
        self.memory = MemoryStore(self.user_db)
        self.pinyin = PinyinEngine(self.pinyin_db, memory_store=self.memory)
        self.composer = Composer(self.pinyin, self.memory)

    def tearDown(self) -> None:
        self.pinyin.close()
        self.memory.close()
        self.tmp_dir.cleanup()

    def test_pinyin_full_initials_sentence_and_heteronym(self) -> None:
        # Full pinyin
        res = self.pinyin.query("nihao")
        words = [c.word for c in res]
        self.assertIn("你好", words[:3])

        # Initials (简拼)
        res_nh = self.pinyin.query("nh")
        self.assertIn("你好", [c.word for c in res_nh[:10]])

        # Long sentence Viterbi decoding
        res_sent = self.pinyin.query("jintiantianqizhenhao")
        self.assertTrue(res_sent)
        self.assertEqual(res_sent[0].word, "今天天气真好")

        # Heteronym support: 行 (hang / xing)
        self.assertIn("行", [c.word for c in self.pinyin.query("xing")])
        self.assertIn("行", [c.word for c in self.pinyin.query("hang")])

    def test_pinyin_personal_frequency_learning(self) -> None:
        # Smooth Sogou-style frequency promotion:
        # 1) Phrase: 'dasheng' initially has 大声 before 大圣
        res0 = [c.word for c in self.pinyin.query("dasheng")]
        self.assertLess(res0.index("大声"), res0.index("大圣"))
        # 1st pick nudges without instant overtake
        self.memory.boost_pinyin_word("大圣", "dasheng")
        res1 = [c.word for c in self.pinyin.query("dasheng")]
        self.assertEqual(res1[0], "大声")
        # 2nd pick promotes 大圣 to #1
        self.memory.boost_pinyin_word("大圣", "dasheng")
        res2 = [c.word for c in self.pinyin.query("dasheng")]
        self.assertEqual(res2[0], "大圣")

        # 2) Single character: '乐' vs ultra-high-frequency '了' -> 3 picks promote 乐 to #1
        self.assertEqual(self.pinyin.query("le")[0].word, "了")
        for _ in range(3):
            self.memory.boost_pinyin_word("乐", "le")
        self.assertEqual(self.pinyin.query("le")[0].word, "乐")

    def test_predictive_email_recall_cn_and_en_and_forget(self) -> None:
        # Simulate user previously typing dasheng@gmail.com in English mode
        self.composer.toggle_mode()  # -> English mode
        self.assertFalse(self.composer.is_chinese)
        for ch in "dasheng@gmail.com":
            act = self.composer.handle_key(ch, ch)
            self.assertFalse(act.consumed)
        self.composer.handle_key("Space", " ")  # Boundary flushes & learns

        # 1) Chinese mode: typing 'das' should show dasheng@gmail.com in slot 1 or 2
        self.composer.toggle_mode()  # -> Chinese mode
        self.assertTrue(self.composer.is_chinese)
        for ch in "das":
            act = self.composer.handle_key(ch, ch)
            self.assertTrue(act.consumed)

        page = self.composer.current_page_candidates()
        texts = [c.text for c in page]
        self.assertIn("dasheng@gmail.com", texts[:2])
        mem_cand = next(c for c in page if c.text == "dasheng@gmail.com")
        self.assertTrue(mem_cand.is_memory)
        self.assertEqual(self.composer.current_sprite_state(), "excited")

        # Clear Chinese composition
        self.composer.handle_key("Esc", "")

        # 2) English mode (default english_popup_enabled=False): NO popup, Tab/Esc pass through, still learns silently
        self.assertFalse(self.composer.english_popup_enabled)
        self.composer.toggle_mode()  # -> English mode
        for ch in "das":
            self.composer.handle_key(ch, ch)
        self.assertFalse(self.composer.en_popup_visible)
        self.assertFalse(self.composer.popup_visible)
        self.assertFalse(self.composer.handle_key("Tab", "").consumed)
        self.composer.flush_en_buffer()

        # 3) English mode (opt-in english_popup_enabled=True): pops up & Tab commits suffix 'heng@gmail.com'
        self.composer.english_popup_enabled = True
        for ch in "das":
            self.composer.handle_key(ch, ch)
        self.assertTrue(self.composer.en_popup_visible)
        self.assertEqual(self.composer.current_page_candidates()[0].text, "dasheng@gmail.com")
        tab_act = self.composer.handle_key("Tab", "")
        self.assertTrue(tab_act.consumed)
        self.assertEqual(tab_act.backspaces, 0)
        self.assertEqual(tab_act.commit_text, "heng@gmail.com")

        # 4) Forget removes it from both modes
        for ch in "das":
            self.composer.handle_key(ch, ch)
        self.assertTrue(self.composer.en_popup_visible)
        forget_act = self.composer.handle_key("1", "", ctrl=True, shift=True)
        self.assertTrue(forget_act.consumed)
        self.assertFalse(self.composer.en_popup_visible)

        self.composer.toggle_mode()  # -> Chinese mode
        for ch in "das":
            self.composer.handle_key(ch, ch)
        self.assertNotIn("dasheng@gmail.com", [c.text for c in self.composer.candidates])

    def test_privacy_filters_and_password_field(self) -> None:
        # High-entropy passwords and pure digits rejected
        self.assertFalse(should_auto_learn("Xk9#mP2$vL8!", heuristic_enabled=True))
        self.assertFalse(should_auto_learn("123456", heuristic_enabled=True))
        self.assertFalse(should_auto_learn("abc", heuristic_enabled=True))

        # Emails & URLs allowed
        self.assertTrue(should_auto_learn("dasheng@gmail.com", heuristic_enabled=True))
        self.assertTrue(should_auto_learn("https://gemini.google.com", heuristic_enabled=True))

        # Password field disables composer interception and learning
        self.composer.set_context_flags(is_password=True, is_ignored=False)
        act = self.composer.handle_key("a", "a")
        self.assertFalse(act.consumed)
        self.assertEqual(self.composer.composition, "")

    def test_chinese_punctuation_and_paired_quotes(self) -> None:
        self.assertTrue(self.composer.is_chinese)
        self.assertTrue(self.composer.cn_punct)

        self.assertEqual(self.composer.handle_key(",", ",").commit_text, "，")
        self.assertEqual(self.composer.handle_key(".", ".").commit_text, "。")
        self.assertEqual(self.composer.handle_key("?", "?").commit_text, "？")
        self.assertEqual(self.composer.handle_key('"', '"').commit_text, "“")
        self.assertEqual(self.composer.handle_key('"', '"').commit_text, "”")

        # Punctuation is strictly bound to Chinese/English/CapsLock mode (toggle_punctuation does not override)
        self.assertTrue(self.composer.toggle_punctuation())
        self.assertTrue(self.composer.cn_punct)
        self.assertEqual(self.composer.handle_key(".", ".").commit_text, "。")

        # Switching to English mode strictly binds punctuation to English ',.' (passthrough ASCII)
        self.composer.toggle_mode()
        self.assertFalse(self.composer.is_chinese)
        self.assertFalse(self.composer.cn_punct)
        self.assertFalse(self.composer.toggle_punctuation())
        act_en = self.composer.handle_key(".", ".")
        self.assertFalse(act_en.consumed)

        # Switching back to Chinese mode restores Chinese '，。' automatically
        self.composer.toggle_mode()
        self.assertTrue(self.composer.is_chinese)
        self.assertTrue(self.composer.cn_punct)
        self.assertEqual(self.composer.handle_key(".", ".").commit_text, "。")

        # CapsLock ON binds punctuation to English ',.' and CapsLock OFF restores Chinese '，。'
        self.composer.set_capslock(True)
        self.assertFalse(self.composer.cn_punct)
        self.assertFalse(self.composer.handle_key(".", ".").consumed)
        self.composer.set_capslock(False)
        self.assertTrue(self.composer.cn_punct)
        self.assertEqual(self.composer.handle_key(".", ".").commit_text, "。")

    def test_colloquial_initials_mixed_dynamic_and_typo_correction(self) -> None:
        # Colloquial initials: mfy -> 没反应, bzd -> 不知道
        self.assertIn("没反应", [c.word for c in self.pinyin.query("mfy")[:5]])
        self.assertIn("不知道", [c.word for c in self.pinyin.query("bzd")[:5]])

        # Mixed full+initials: meify -> 没反应
        self.assertIn("没反应", [c.word for c in self.pinyin.query("meify")[:5]])

        # Dynamic initials combination for phrase not explicitly hardcoded
        dyn = self.pinyin.query("mhg")
        self.assertTrue(len(dyn) > 0)

        # Typo correction: QWERTY neighbor nijao -> 你好, transposition nhiao -> 你好
        self.assertIn("你好", [c.word for c in self.pinyin.query("nijao")[:5]])
        self.assertIn("你好", [c.word for c in self.pinyin.query("nhiao")[:5]])

        # Fuzzy pinyin off vs on: si -> 是 when fuzzy enabled
        self.pinyin.fuzzy_pinyin_enabled = False
        off_words = [c.word for c in self.pinyin.query("si")[:5]]
        self.assertNotIn("是", off_words)
        self.pinyin.fuzzy_pinyin_enabled = True
        on_words = [c.word for c in self.pinyin.query("si")[:10]]
        self.assertIn("是", on_words)

    def test_numpad_behavior_fullwidth_and_user_phrase_recall(self) -> None:
        # 1) Figure 1 Sogou-style in-box numpad: dasheng + Numpad 123456 stays inside box!
        for ch in "dasheng":
            self.composer.handle_key(ch, ch)
        for digit in "123456":
            act = self.composer.handle_key("Numpad", digit)
            self.assertTrue(act.consumed)
            self.assertEqual(act.commit_text, "")
        self.assertEqual(self.composer.composition, "dasheng123456")
        self.assertEqual(self.composer.current_page_candidates()[0].text, "dasheng123456")

        # Backspace edits inside box, then Numpad 6 restores, then 1 commits & learns
        self.composer.handle_key("Backspace", "")
        self.assertEqual(self.composer.composition, "dasheng12345")
        self.composer.handle_key("Numpad", "6")
        commit_act = self.composer.handle_key("1", "1")
        self.assertEqual(commit_act.commit_text, "dasheng123456")
        self.assertFalse(self.composer.has_composition)

        # Memory recall works inside alphanumeric box too
        recalled = [m.text for m in self.memory.query_memory("das", mode="cn")]
        self.assertIn("dasheng123456", recalled)

        # Full-width mode converts space & digits when idle
        self.assertTrue(self.composer.toggle_full_width())
        fw_num = self.composer.handle_key("Numpad", "5")
        self.assertTrue(fw_num.consumed)
        self.assertEqual(fw_num.commit_text, "５")
        self.composer.toggle_full_width()

        # User custom phrase recall via initials
        self.memory.boost_user_phrase("星光猫耳")
        self.assertIn("星光猫耳", [c.word for c in self.pinyin.query("xgme")[:3]])

    def test_mixed_sentence_and_segmented_locking(self) -> None:
        # 1) Direct mixed full+initials decode: nizaigansm -> 你在干什么
        cands = [c.word for c in self.pinyin.query("nizaigansm")[:5]]
        self.assertIn("你在干什么", cands)

        # 2) Segmented locking inside box: type nizaigansm -> pick '你在干' -> locks '你在干 sm|'
        for ch in "nizaigansm":
            self.composer.handle_key(ch, ch)
        page = self.composer.current_page_candidates()
        idx_part = next(i for i, c in enumerate(page) if c.text == "你在干")
        lock_act = self.composer.select_candidate(idx_part)
        self.assertTrue(lock_act.consumed)
        self.assertEqual(lock_act.commit_text, "")
        self.assertEqual(self.composer.locked_text, "你在干")
        self.assertEqual(self.composer.composition, "sm")
        self.assertEqual(self.composer.display_composition, "你在干 sm")

        # Backspace unlocks last segment if tail becomes empty
        self.composer.handle_key("Backspace", "")
        self.composer.handle_key("Backspace", "")
        self.assertEqual(self.composer.composition, "")
        self.composer.handle_key("Backspace", "")
        self.assertEqual(self.composer.locked_text, "")
        self.assertEqual(self.composer.composition, "nizaigan")

        # Now finish locking '你在干' + 'sm' -> pick '什么' -> commits '你在干什么' once!
        self.composer.handle_key("s", "s")
        self.composer.handle_key("m", "m")
        page2 = self.composer.current_page_candidates()
        idx_part2 = next(i for i, c in enumerate(page2) if c.text == "你在干")
        self.composer.select_candidate(idx_part2)
        page_tail = self.composer.current_page_candidates()
        idx_sm = next(i for i, c in enumerate(page_tail) if c.text == "什么")
        final_act = self.composer.select_candidate(idx_sm)
        self.assertEqual(final_act.commit_text, "你在干什么")
        self.assertFalse(self.composer.has_composition)

        # Next time typing nizaigansm promotes 你在干什么
        self.assertEqual(self.pinyin.query("nizaigansm")[0].word, "你在干什么")

    def test_tsf_dll_loadable_and_exports(self) -> None:
        import ctypes

        dll_path = resolve_resource_path(os.path.join("assets", "tsf", "GeminiTSF.dll"))
        self.assertTrue(os.path.exists(dll_path), f"Missing TSF DLL at {dll_path}")
        dll = ctypes.WinDLL(dll_path)
        for sym in (
            "DllCanUnloadNow",
            "DllGetClassObject",
            "DllRegisterServer",
            "DllUnregisterServer",
            "IsGeminiProfileActive",
        ):
            self.assertTrue(hasattr(dll, sym), f"Missing export {sym}")
        self.assertIn(dll.IsGeminiProfileActive(), (0, 1))

    def test_shifted_symbols_and_cn_punctuation_idle_and_composing(self) -> None:
        from win32_bridge.keyboard_hook import VK_OEM_MINUS, VK_OEM_PLUS, _decode_vk

        # 1) _decode_vk must emit symbol key_name for shifted digits so they never collide with 1..9 selection
        for vk, sym in (
            (0x31, "!"),
            (0x32, "@"),
            (0x33, "#"),
            (0x34, "$"),
            (0x35, "%"),
            (0x36, "^"),
            (0x37, "&"),
            (0x38, "*"),
            (0x39, "("),
            (0x30, ")"),
        ):
            self.assertEqual(_decode_vk(vk, shift=True, capslock=False), (sym, sym))
        self.assertEqual(_decode_vk(VK_OEM_MINUS, shift=True, capslock=False), ("_", "_"))
        self.assertEqual(_decode_vk(VK_OEM_PLUS, shift=True, capslock=False), ("+", "+"))
        self.assertEqual(_decode_vk(0x31, shift=False, capslock=False), ("1", "1"))

        # 2) Idle Chinese mode with CN punctuation: ! $ ^ ( ) _ ` map to Chinese forms, @ # % & * + pass through
        idle_mapped = {"!": "！", "$": "￥", "^": "……", "(": "（", ")": "）", "_": "——", "`": "·"}
        for ch, expected in idle_mapped.items():
            act = self.composer.handle_key(ch, ch, shift=True)
            self.assertTrue(act.consumed)
            self.assertEqual(act.commit_text, expected)
        for ch in ("@", "#", "%", "&", "*", "+"):
            act = self.composer.handle_key(ch, ch, shift=True)
            self.assertFalse(act.consumed)

        # 3) Composing dasheng12|: '@' stays in-box for email; other symbols commit dasheng12 + symbol!
        def _type_dasheng12() -> None:
            self.composer.clear_all_buffers()
            for ch in "dasheng":
                self.composer.handle_key(ch, ch)
            self.composer.handle_key("Numpad", "1")
            self.composer.handle_key("Numpad", "2")
            self.assertEqual(self.composer.composition, "dasheng12")

        _type_dasheng12()
        at_act = self.composer.handle_key("@", "@", shift=True)
        self.assertTrue(at_act.consumed)
        self.assertEqual(at_act.commit_text, "")
        self.assertEqual(self.composer.composition, "dasheng12@")

        expected_composing = {
            "#": "dasheng12#",
            "$": "dasheng12￥",
            "%": "dasheng12%",
            "^": "dasheng12……",
            "&": "dasheng12&",
            "*": "dasheng12*",
            "(": "dasheng12（",
            ")": "dasheng12）",
            "_": "dasheng12——",
            "+": "dasheng12+",
            "!": "dasheng12！",
        }
        for sym, expected_out in expected_composing.items():
            _type_dasheng12()
            act = self.composer.handle_key(sym, sym, shift=True)
            self.assertTrue(act.consumed, f"{sym} should be consumed while composing")
            self.assertEqual(act.commit_text, expected_out)
            self.assertFalse(self.composer.has_composition)

        # 4) Composing pure pinyin nihao|: Shift+( commits 你好（, Shift+! commits 你好！, Shift+^ commits 你好……
        for sym, tail in ( ("(", "（"), ("!", "！"), ("^", "……"), ("$", "￥") ):
            self.composer.clear_all_buffers()
            for ch in "nihao":
                self.composer.handle_key(ch, ch)
            act = self.composer.handle_key(sym, sym, shift=True)
            self.assertTrue(act.consumed)
            self.assertEqual(act.commit_text, "你好" + tail)

    def test_expanded_candidates_capacity_selection_and_auto_collapse(self) -> None:
        # Typing 'yi' defaults to <= 40 candidates
        for ch in "yi":
            self.composer.handle_key(ch, ch)
        self.assertFalse(self.composer.expanded)
        self.assertLessEqual(len(self.composer.candidates), 40)

        # Toggle expanded loads up to 200 candidates (> 60 for 'yi')
        self.assertTrue(self.composer.toggle_expanded())
        self.assertTrue(self.composer.expanded)
        self.assertGreater(len(self.composer.candidates), 60)

        # Navigate and commit with Space -> commits selected word and auto-collapses
        self.composer.handle_key("Right", "")
        self.assertEqual(self.composer.expanded_selected_global, 1)
        expected_word = self.composer.candidates[1].text
        self.composer.handle_key("Down", "")
        self.composer.handle_key("PageDown", "")
        self.assertGreater(self.composer.expanded_selected_global, 1)
        chosen = self.composer.candidates[self.composer.expanded_selected_global].text
        act = self.composer.handle_key("Space", " ")
        self.assertTrue(act.consumed)
        self.assertEqual(act.commit_text, chosen)
        self.assertFalse(self.composer.expanded)
        self.assertFalse(self.composer.has_composition)

        # Number key 2 while expanded selects 2nd candidate and auto-collapses
        for ch in "yi":
            self.composer.handle_key(ch, ch)
        self.composer.toggle_expanded()
        second_word = self.composer.candidates[1].text
        num_act = self.composer.handle_key("2", "2")
        self.assertEqual(num_act.commit_text, second_word)
        self.assertFalse(self.composer.expanded)
        self.assertNotEqual(expected_word, "")

        # Esc while expanded clears composition and auto-collapses
        for ch in "yi":
            self.composer.handle_key(ch, ch)
        self.composer.toggle_expanded()
        self.assertTrue(self.composer.expanded)
        esc_act = self.composer.handle_key("Esc", "")
        self.assertTrue(esc_act.consumed)
        self.assertFalse(self.composer.expanded)
        self.assertFalse(self.composer.has_composition)

        # Global click/selection at index 20 commits and auto-collapses
        for ch in "yi":
            self.composer.handle_key(ch, ch)
        self.composer.toggle_expanded()
        word_20 = self.composer.candidates[20].text
        g_act = self.composer.select_candidate_global(20)
        self.assertEqual(g_act.commit_text, word_20)
        self.assertFalse(self.composer.expanded)
        self.assertFalse(self.composer.has_composition)

    def test_pure_initials_combination_and_segmented_locking(self) -> None:
        # 1) Typing 'kyl' directly ranks '可以了' on page 1 above obscure dict words
        for ch in "kyl":
            self.composer.handle_key(ch, ch)
        page1_words = [c.text for c in self.composer.current_page_candidates()]
        self.assertIn("可以了", page1_words)
        all_words = [c.text for c in self.composer.candidates]
        self.assertLess(all_words.index("可以了"), all_words.index("阔叶林"))

        # 2) Segmented 2+1 locking on 'kyl': pick '可以' (consume_len=2) -> locks '可以 l|' -> pick '了' -> commits '可以了'
        idx_keyi = next(i for i, c in enumerate(self.composer.candidates) if c.text == "可以")
        lock1 = self.composer.select_candidate_global(idx_keyi)
        self.assertTrue(lock1.consumed)
        self.assertEqual(lock1.commit_text, "")
        self.assertEqual(self.composer.locked_text, "可以")
        self.assertEqual(self.composer.composition, "l")
        idx_le = next(i for i, c in enumerate(self.composer.candidates) if c.text == "了")
        fin1 = self.composer.select_candidate_global(idx_le)
        self.assertEqual(fin1.commit_text, "可以了")
        self.assertFalse(self.composer.has_composition)

        # 3) Segmented 1+1+1 locking on 'kyl': pick '可' -> locks '可 yl|' -> pick '以' -> locks '可以 l|' -> pick '了' -> '可以了'
        for ch in "kyl":
            self.composer.handle_key(ch, ch)
        idx_ke = next(i for i, c in enumerate(self.composer.candidates) if c.text == "可")
        self.composer.select_candidate_global(idx_ke)
        self.assertEqual(self.composer.locked_text, "可")
        self.assertEqual(self.composer.composition, "yl")

        idx_yi = next(i for i, c in enumerate(self.composer.candidates) if c.text == "以")
        self.composer.select_candidate_global(idx_yi)
        self.assertEqual(self.composer.locked_text, "可以")
        self.assertEqual(self.composer.composition, "l")

        idx_le2 = next(i for i, c in enumerate(self.composer.candidates) if c.text == "了")
        fin2 = self.composer.select_candidate_global(idx_le2)
        self.assertEqual(fin2.commit_text, "可以了")
        self.assertFalse(self.composer.has_composition)
        self.assertEqual(self.pinyin.query("kyl")[0].word, "可以了")

    def test_capslock_uppercase_cn_enter_vs_space_elevated_and_config_migration(self) -> None:
        from config import ConfigManager
        from win32_bridge.context_watcher import is_win32_edit_class

        # 1) Chinese mode typing English: Enter commits exact English (preserving case), Space commits Chinese
        for ch in "nihao":
            self.composer.handle_key(ch, ch)
        sp_act = self.composer.handle_key("Space", " ")
        self.assertTrue(sp_act.consumed)
        self.assertEqual(sp_act.commit_text, "你好")

        for ch in "helloWorld":
            self.composer.handle_key(ch.lower(), ch, shift=ch.isupper())
        en_act = self.composer.handle_key("Enter", "")
        self.assertTrue(en_act.consumed)
        self.assertEqual(en_act.commit_text, "helloWorld")

        # 2) CapsLock ON commits pending composition, hides popup, and passes letters & punctuation through
        for ch in "abc":
            self.composer.handle_key(ch, ch)
        self.assertTrue(self.composer.popup_visible)
        caps_on = self.composer.set_capslock(True)
        self.assertEqual(caps_on.commit_text, "abc")
        self.assertFalse(self.composer.popup_visible)
        self.assertFalse(self.composer.handle_key("a", "A").consumed)
        self.assertFalse(self.composer.handle_key(",", ",").consumed)
        self.assertFalse(self.composer.handle_key("_", "_").consumed)

        # CapsLock OFF restores Chinese mode cleanly
        self.composer.set_capslock(False)
        act_cn = self.composer.handle_key("n", "n")
        self.assertTrue(act_cn.consumed)
        self.assertTrue(self.composer.popup_visible)
        self.composer.handle_key("Esc", "")

        # 3) Elevated foreground window passes through without swallowing keys
        self.composer.set_context_flags(is_password=False, is_ignored=False, is_elevated=True)
        self.assertFalse(self.composer.handle_key("n", "n").consumed)
        self.assertFalse(self.composer.popup_visible)
        self.composer.set_context_flags(is_password=False, is_ignored=False, is_elevated=False)

        # 4) Win32 Edit class guard prevents ES_PASSWORD misfire on dialogs/combos
        self.assertTrue(is_win32_edit_class("Edit"))
        self.assertTrue(is_win32_edit_class("RichEdit20W"))
        self.assertTrue(is_win32_edit_class("RichEditD2DPT"))
        self.assertFalse(is_win32_edit_class("#32770"))
        self.assertFalse(is_win32_edit_class("ComboBox"))
        self.assertFalse(is_win32_edit_class("Chrome_WidgetWin_1"))

        # 5) Config v2 migration disables legacy english_popup_enabled once, while respecting future opt-in
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                f.write('{"english_popup_enabled": true}')
            cfg1 = ConfigManager(cfg_path)
            self.assertFalse(cfg1.get("english_popup_enabled"))
            self.assertEqual(cfg1.get("config_schema_version"), 2)

            cfg1.set("english_popup_enabled", True)
            cfg2 = ConfigManager(cfg_path)
            self.assertTrue(cfg2.get("english_popup_enabled"))


if __name__ == "__main__":
    unittest.main()
