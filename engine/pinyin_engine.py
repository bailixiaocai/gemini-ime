"""Offline Chinese Pinyin engine with DAG segmentation, Viterbi decoding, dynamic initials, typo correction, and fuzzy pinyin."""

import math
import os
import sqlite3
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from itertools import product
from typing import Optional

from engine.memory_store import MemoryStore

# Complete set of standard Mandarin syllables (using 'v' for 'ü')
VALID_SYLLABLES: frozenset[str] = frozenset(
    {
        "a", "ai", "an", "ang", "ao",
        "ba", "bai", "ban", "bang", "bao", "bei", "ben", "beng", "bi", "bian", "biao", "bie", "bin", "bing", "bo", "bu",
        "ca", "cai", "can", "cang", "cao", "ce", "cen", "ceng", "cha", "chai", "chan", "chang", "chao", "che", "chen", "cheng", "chi", "chong", "chou", "chu", "chua", "chuai", "chuan", "chuang", "chui", "chun", "chuo", "ci", "cong", "cou", "cu", "cuan", "cui", "cun", "cuo",
        "da", "dai", "dan", "dang", "dao", "de", "dei", "den", "deng", "di", "dia", "dian", "diao", "die", "ding", "diu", "dong", "dou", "du", "duan", "dui", "dun", "duo",
        "e", "ei", "en", "eng", "er",
        "fa", "fan", "fang", "fei", "fen", "feng", "fiao", "fo", "fou", "fu",
        "ga", "gai", "gan", "gang", "gao", "ge", "gei", "gen", "geng", "gong", "gou", "gu", "gua", "guai", "guan", "guang", "gui", "gun", "guo",
        "ha", "hai", "han", "hang", "hao", "he", "hei", "hen", "heng", "hong", "hou", "hu", "hua", "huai", "huan", "huang", "hui", "hun", "huo",
        "ji", "jia", "jian", "jiang", "jiao", "jie", "jin", "jing", "jiong", "jiu", "ju", "juan", "jue", "jun",
        "ka", "kai", "kan", "kang", "kao", "ke", "kei", "ken", "keng", "kong", "kou", "ku", "kua", "kuai", "kuan", "kuang", "kui", "kun", "kuo",
        "la", "lai", "lan", "lang", "lao", "le", "lei", "leng", "li", "lia", "lian", "liang", "liao", "lie", "lin", "ling", "liu", "lo", "long", "lou", "lu", "luan", "lun", "luo", "lv", "lve",
        "ma", "mai", "man", "mang", "mao", "me", "mei", "men", "meng", "mi", "mian", "miao", "mie", "min", "ming", "miu", "mo", "mou", "mu",
        "na", "nai", "nan", "nang", "nao", "ne", "nei", "nen", "neng", "ni", "nian", "niang", "niao", "nie", "nin", "ning", "niu", "nong", "nou", "nu", "nuan", "nun", "nuo", "nv", "nve",
        "o", "ou",
        "pa", "pai", "pan", "pang", "pao", "pei", "pen", "peng", "pi", "pian", "piao", "pie", "pin", "ping", "po", "pou", "pu",
        "qi", "qia", "qian", "qiang", "qiao", "qie", "qin", "qing", "qiong", "qiu", "qu", "quan", "que", "qun",
        "ran", "rang", "rao", "re", "ren", "reng", "ri", "rong", "rou", "ru", "rua", "ruan", "rui", "run", "ruo",
        "sa", "sai", "san", "sang", "sao", "se", "sen", "seng", "sha", "shai", "shan", "shang", "shao", "she", "shei", "shen", "sheng", "shi", "shou", "shu", "shua", "shuai", "shuan", "shuang", "shui", "shun", "shuo", "si", "song", "sou", "su", "suan", "sui", "sun", "suo",
        "ta", "tai", "tan", "tang", "tao", "te", "tei", "teng", "ti", "tian", "tiao", "tie", "ting", "tong", "tou", "tu", "tuan", "tui", "tun", "tuo",
        "wa", "wai", "wan", "wang", "wei", "wen", "weng", "wo", "wu",
        "xi", "xia", "xian", "xiang", "xiao", "xie", "xin", "xing", "xiong", "xiu", "xu", "xuan", "xue", "xun",
        "ya", "yan", "yang", "yao", "ye", "yi", "yin", "ying", "yo", "yong", "you", "yu", "yuan", "yue", "yun",
        "za", "zai", "zan", "zang", "zao", "ze", "zei", "zen", "zeng", "zha", "zhai", "zhan", "zhang", "zhao", "zhe", "zhei", "zhen", "zheng", "zhi", "zhong", "zhou", "zhu", "zhua", "zhuai", "zhuan", "zhuang", "zhui", "zhun", "zhuo", "zi", "zong", "zou", "zu", "zuan", "zui", "zun", "zuo",
    }
)

QWERTY_NEIGHBORS: dict[str, str] = {
    "q": "wa",
    "w": "qesa",
    "e": "wrsd",
    "r": "etdf",
    "t": "ryfg",
    "y": "tugh",
    "u": "yihj",
    "i": "uojk",
    "o": "ipkl",
    "p": "ol",
    "a": "qwsz",
    "s": "wedxza",
    "d": "erfcxs",
    "f": "rtgvcd",
    "g": "tyhbvf",
    "h": "yujnbg",
    "j": "uikmnh",
    "k": "iolmj",
    "l": "opk",
    "z": "asx",
    "x": "zsdc",
    "c": "xdfv",
    "v": "cfgb",
    "b": "vghn",
    "n": "bhjm",
    "m": "njk",
}

FUZZY_INITIAL_SWAPS: tuple[tuple[str, str], ...] = (
    ("zh", "z"),
    ("ch", "c"),
    ("sh", "s"),
    ("n", "l"),
    ("f", "h"),
    ("r", "l"),
)

FUZZY_FINAL_SWAPS: tuple[tuple[str, str], ...] = (
    ("iang", "ian"),
    ("uang", "uan"),
    ("ang", "an"),
    ("eng", "en"),
    ("ing", "in"),
)


@dataclass
class PinyinCandidate:
    word: str
    py_joined: str
    consume_len: int
    score: float


class PinyinEngine:
    """Fast SQLite-backed Chinese Pinyin lookup + Viterbi decoder + smart initials & typo correction."""

    def __init__(
        self,
        db_path: str,
        memory_store: Optional[MemoryStore] = None,
        fuzzy_pinyin_enabled: bool = False,
    ) -> None:
        self.db_path = db_path
        self.memory_store = memory_store
        self.fuzzy_pinyin_enabled = fuzzy_pinyin_enabled
        self._lock = threading.RLock()
        if not os.path.exists(self.db_path):
            raise FileNotFoundError(f"Pinyin dictionary not found: {self.db_path}")
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass

    @staticmethod
    def segment_greedy(query: str) -> tuple[list[str], str]:
        """Greedy longest-match syllable segmentation returning (syllables, leftover)."""
        q = query.lower()
        syllables: list[str] = []
        i = 0
        n = len(q)
        while i < n:
            matched = ""
            for end in range(min(n, i + 6), i, -1):
                sub = q[i:end]
                if sub in VALID_SYLLABLES:
                    matched = sub
                    break
            if not matched:
                return syllables, q[i:]
            syllables.append(matched)
            i += len(matched)
        return syllables, ""

    @staticmethod
    def find_all_syllable_edges(query: str) -> list[list[int]]:
        """Return adjacency list edges[start] = [end1, end2, ...] for valid syllables."""
        n = len(query)
        edges: list[list[int]] = [[] for _ in range(n)]
        for i in range(n):
            for end in range(i + 1, min(n, i + 6) + 1):
                if query[i:end] in VALID_SYLLABLES:
                    edges[i].append(end)
        return edges

    @classmethod
    def _is_fully_segmentable(cls, query: str) -> bool:
        n = len(query)
        if n == 0:
            return False
        edges = cls.find_all_syllable_edges(query)
        reachable = [False] * (n + 1)
        reachable[0] = True
        for i in range(n):
            if reachable[i]:
                for nxt in edges[i]:
                    reachable[nxt] = True
        return reachable[n]

    @lru_cache(maxsize=2048)
    def _fetch_by_py_joined(self, py_joined: str, limit: int = 30) -> tuple[tuple[str, int, int], ...]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT word, freq, char_len FROM dict_entries WHERE py_joined = ? ORDER BY freq DESC LIMIT ?",
                (py_joined, limit),
            ).fetchall()
        return tuple((r["word"], r["freq"], r["char_len"]) for r in rows)

    @lru_cache(maxsize=1024)
    def _fetch_by_initials(self, initials: str, limit: int = 20) -> tuple[tuple[str, str, int], ...]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT word, py_joined, freq FROM dict_entries WHERE initials = ? ORDER BY freq DESC LIMIT ?",
                (initials, limit),
            ).fetchall()
        return tuple((r["word"], r["py_joined"], r["freq"]) for r in rows)

    @lru_cache(maxsize=128)
    def _fetch_top_chars_by_initial(self, initial: str, limit: int = 6) -> tuple[tuple[str, str, int], ...]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT word, py_joined, freq FROM dict_entries
                WHERE initials = ? AND char_len = 1
                ORDER BY freq DESC LIMIT ?
                """,
                (initial, limit),
            ).fetchall()
        return tuple((r["word"], r["py_joined"], r["freq"]) for r in rows)

    @lru_cache(maxsize=1024)
    def _fetch_by_py_spaced_prefix(
        self, prefix_pattern: str, max_chars: int = 4, limit: int = 20
    ) -> tuple[tuple[str, str, int], ...]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT word, py_joined, freq FROM dict_entries
                WHERE py_spaced LIKE ? AND char_len <= ?
                ORDER BY freq DESC LIMIT ?
                """,
                (prefix_pattern, max_chars, limit),
            ).fetchall()
        return tuple((r["word"], r["py_joined"], r["freq"]) for r in rows)

    @lru_cache(maxsize=1024)
    def _fetch_by_spaced_exact_len(
        self, pattern: str, char_len: int, limit: int = 8
    ) -> tuple[tuple[str, str, int], ...]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT word, py_joined, freq FROM dict_entries
                WHERE py_spaced LIKE ? AND char_len = ?
                ORDER BY freq DESC LIMIT ?
                """,
                (pattern, char_len, limit),
            ).fetchall()
        return tuple((r["word"], r["py_joined"], r["freq"]) for r in rows)

    @lru_cache(maxsize=1024)
    def _fetch_single_prefix(self, prefix_pattern: str, limit: int = 25) -> tuple[tuple[str, str, int], ...]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT word, py_joined, freq FROM dict_entries
                WHERE py_joined LIKE ? AND char_len = 1
                ORDER BY freq DESC LIMIT ?
                """,
                (prefix_pattern, limit),
            ).fetchall()
        return tuple((r["word"], r["py_joined"], r["freq"]) for r in rows)

    def _viterbi_decode(self, query: str) -> Optional[PinyinCandidate]:
        """Find highest-scoring sentence covering the entire query string."""
        n = len(query)
        if n < 2 or n > 48:
            return None

        edges = self.find_all_syllable_edges(query)
        reachable = [False] * (n + 1)
        reachable[0] = True
        for i in range(n):
            if reachable[i]:
                for nxt in edges[i]:
                    reachable[nxt] = True
        if not reachable[n]:
            return None

        spans_by_start: dict[int, list[tuple[int, str, int]]] = {}
        needed_pys: set[str] = set()
        raw_spans: list[tuple[int, int, str, int]] = []

        for start in range(n):
            if not reachable[start]:
                continue
            frontier: list[tuple[int, int]] = [(start, 0)]
            visited_ends: set[int] = set()
            while frontier:
                pos, depth = frontier.pop(0)
                if pos >= n or depth >= 5:
                    continue
                for nxt in edges[pos]:
                    syl_count = depth + 1
                    if nxt not in visited_ends:
                        visited_ends.add(nxt)
                        py_sub = query[start:nxt]
                        needed_pys.add(py_sub)
                        raw_spans.append((start, nxt, py_sub, syl_count))
                        frontier.append((nxt, syl_count))

        if not needed_pys:
            return None

        best_word_for_py: dict[tuple[str, int], tuple[str, int]] = {}
        py_list = list(needed_pys)
        for idx in range(0, len(py_list), 80):
            chunk = py_list[idx : idx + 80]
            placeholders = ",".join("?" for _ in chunk)
            with self._lock:
                rows = self._conn.execute(
                    f"""
                    SELECT word, py_joined, freq, char_len FROM dict_entries
                    WHERE py_joined IN ({placeholders})
                    ORDER BY freq DESC
                    """,
                    chunk,
                ).fetchall()
            for r in rows:
                key = (r["py_joined"], r["char_len"])
                if key not in best_word_for_py:
                    best_word_for_py[key] = (r["word"], r["freq"])

        if self.memory_store and best_word_for_py:
            for py_j in py_list:
                boosts = self.memory_store.get_pinyin_boosts(py_j)
                if boosts:
                    for b_word, b_cnt in boosts.items():
                        b_key = (py_j, len(b_word))
                        cur_w, cur_f = best_word_for_py.get(b_key, (b_word, 1))
                        if b_cnt * 5000 + cur_f > cur_f or b_key not in best_word_for_py:
                            best_word_for_py[b_key] = (b_word, cur_f + b_cnt * 5000)

        for start, end, py_sub, syl_count in raw_spans:
            if (py_sub, syl_count) in best_word_for_py:
                spans_by_start.setdefault(start, []).append((end, py_sub, syl_count))

        NEG_INF = -1e18
        dp = [NEG_INF] * (n + 1)
        back: list[Optional[tuple[int, str]]] = [None] * (n + 1)
        dp[0] = 0.0

        for i in range(n):
            if dp[i] <= NEG_INF / 2:
                continue
            for end, py_sub, syl_count in spans_by_start.get(i, ()):
                word, freq = best_word_for_py[(py_sub, syl_count)]
                step_score = math.log(max(freq, 1) + 1.0) + 5.5 * (syl_count - 1) - 14.5
                cand_score = dp[i] + step_score
                if cand_score > dp[end]:
                    dp[end] = cand_score
                    back[end] = (i, word)

        if dp[n] <= NEG_INF / 2 or back[n] is None:
            return None

        parts: list[str] = []
        cur = n
        while cur > 0:
            prev_item = back[cur]
            if prev_item is None:
                return None
            prev_pos, word = prev_item
            parts.append(word)
            cur = prev_pos
        parts.reverse()
        sentence = "".join(parts)
        return PinyinCandidate(
            word=sentence,
            py_joined=query,
            consume_len=n,
            score=dp[n],
        )

    def _combine_initials(self, q: str, limit: int = 8) -> list[tuple[str, str, float]]:
        """Dynamically combine 2-3 high-frequency word/char segments for initials like 'kyl' or 'mfy'."""
        n = len(q)
        if not (2 <= n <= 5 and q.isalpha()):
            return []
        if n == 2 and len(self._fetch_by_initials(q, limit=5)) >= 5:
            return []

        def pool_for(sub: str) -> list[tuple[str, str, int]]:
            if len(sub) == 1:
                return list(self._fetch_top_chars_by_initial(sub, limit=4))
            res = [r for r in self._fetch_by_initials(sub, limit=5) if len(r[0]) == len(sub)]
            return res[:4]

        def score_parts(parts: list[tuple[str, str, int]]) -> float:
            logs = [math.log(max(f, 1) + 1.0) for _, _, f in parts]
            avg_log = sum(logs) / len(logs)
            min_log = min(logs)
            word_bonus = sum(1.8 * (len(w) - 1) for w, _, _ in parts)
            split_penalty = 2.2 * (len(parts) - 1)
            return 0.65 * avg_log + 0.35 * min_log + word_bonus - split_penalty

        best_by_word: dict[str, tuple[str, str, float]] = {}

        def record_combo(parts: list[tuple[str, str, int]]) -> None:
            word = "".join(w for w, _, _ in parts)
            py_j = "".join(py for _, py, _ in parts)
            sc = score_parts(parts)
            prev = best_by_word.get(word)
            if prev is None or sc > prev[2]:
                best_by_word[word] = (word, py_j, sc)

        # 2-part splits (e.g. 'ky'+'l', 'k'+'yl')
        for k in range(1, n):
            p1 = pool_for(q[:k])
            p2 = pool_for(q[k:])
            if not p1 or not p2:
                continue
            for part1 in p1[:3]:
                for part2 in p2[:3]:
                    record_combo([part1, part2])

        # 3-part splits for 3-4 letter initials (e.g. 'k'+'y'+'l')
        if n in (3, 4):
            for i in range(1, n - 1):
                for j in range(i + 1, n):
                    p1 = pool_for(q[:i])
                    p2 = pool_for(q[i:j])
                    p3 = pool_for(q[j:])
                    if not p1 or not p2 or not p3:
                        continue
                    for part1 in p1[:2]:
                        for part2 in p2[:2]:
                            for part3 in p3[:2]:
                                record_combo([part1, part2, part3])

        combos = list(best_by_word.values())
        combos.sort(key=lambda x: x[2], reverse=True)
        return combos[:limit]

    def _query_mixed_initials(self, q: str, limit: int = 8) -> list[tuple[str, str, int]]:
        """Match mixed full-syllable + initial queries like 'meify' -> 'mei f% y%' -> '没反应'."""
        n = len(q)
        if not (3 <= n <= 14 and q.isalpha()):
            return []

        splits: list[list[tuple[str, bool]]] = []  # (token, is_full_syllable)

        def dfs(pos: int, cur: list[tuple[str, bool]]) -> None:
            if len(splits) >= 10:
                return
            if pos == n:
                has_full = any(is_full for _, is_full in cur)
                has_init = any(not is_full for _, is_full in cur)
                if has_full and has_init and 2 <= len(cur) <= 4:
                    splits.append(list(cur))
                return
            if len(cur) >= 4:
                return
            # Prefer full syllables (len >= 2) first, then single initial
            for end in range(min(n, pos + 6), pos + 1, -1):
                sub = q[pos:end]
                if sub in VALID_SYLLABLES:
                    cur.append((sub, True))
                    dfs(end, cur)
                    cur.pop()
            cur.append((q[pos], False))
            dfs(pos + 1, cur)
            cur.pop()

        dfs(0, [])
        hits: list[tuple[str, str, int]] = []
        for sp in splits[:6]:
            pattern = " ".join(tok if is_full else f"{tok}%" for tok, is_full in sp)
            hits.extend(self._fetch_by_spaced_exact_len(pattern, len(sp), limit=4))
        hits.sort(key=lambda x: x[2], reverse=True)
        return hits[:limit]

    def _query_typo_corrections(self, q: str, limit: int = 8) -> list[tuple[str, str, float]]:
        """Generate QWERTY neighbor and adjacent-transposition corrections for invalid pinyin."""
        n = len(q)
        if not (3 <= n <= 14 and q.isalpha()):
            return []

        candidates_q: list[str] = []
        seen_q: set[str] = {q}

        # 1. Adjacent character transpositions (e.g. 'nhiao' -> 'nihao')
        for i in range(n - 1):
            if q[i] != q[i + 1]:
                swapped = q[:i] + q[i + 1] + q[i] + q[i + 2 :]
                if swapped not in seen_q and self._is_fully_segmentable(swapped):
                    seen_q.add(swapped)
                    candidates_q.append(swapped)

        # 2. Single-character QWERTY neighbor substitutions (e.g. 'nijao' -> 'nihao')
        for i in range(n):
            for alt in QWERTY_NEIGHBORS.get(q[i], ""):
                sub = q[:i] + alt + q[i + 1 :]
                if sub not in seen_q and self._is_fully_segmentable(sub):
                    seen_q.add(sub)
                    candidates_q.append(sub)

        out: list[tuple[str, str, float]] = []
        for cq in candidates_q[:10]:
            exact = self._fetch_by_py_joined(cq, limit=4)
            if exact:
                for word, freq, char_len in exact:
                    out.append((word, cq, float(freq) + char_len * 200.0))
            else:
                vit = self._viterbi_decode(cq)
                if vit:
                    out.append((vit.word, cq, 500.0))

        out.sort(key=lambda x: x[2], reverse=True)
        return out[:limit]

    @staticmethod
    def _fuzzy_syllable_variants(syl: str) -> list[str]:
        variants: list[str] = [syl]
        # Initial swaps
        init_list = [syl]
        for a, b in FUZZY_INITIAL_SWAPS:
            if syl.startswith(a):
                init_list.append(b + syl[len(a) :])
            elif syl.startswith(b):
                init_list.append(a + syl[len(b) :])
        # Final swaps
        for base in init_list:
            if base not in variants and base in VALID_SYLLABLES:
                variants.append(base)
            for a, b in FUZZY_FINAL_SWAPS:
                if base.endswith(a):
                    cand = base[: -len(a)] + b
                    if cand in VALID_SYLLABLES and cand not in variants:
                        variants.append(cand)
                elif base.endswith(b):
                    cand = base[: -len(b)] + a
                    if cand in VALID_SYLLABLES and cand not in variants:
                        variants.append(cand)
        return variants[:4]

    def _query_fuzzy_variants(self, q: str, limit: int = 10) -> list[tuple[str, str, int]]:
        syllables, leftover = self.segment_greedy(q)
        if leftover or not (1 <= len(syllables) <= 4):
            return []
        var_lists = [self._fuzzy_syllable_variants(s) for s in syllables]
        combos: list[str] = []
        for tup in product(*var_lists):
            joined = "".join(tup)
            if joined != q:
                combos.append(joined)
            if len(combos) >= 12:
                break
        hits: list[tuple[str, str, int]] = []
        for vq in combos:
            for word, freq, _ in self._fetch_by_py_joined(vq, limit=6):
                hits.append((word, vq, freq))
        hits.sort(key=lambda x: x[2], reverse=True)
        return hits[:limit]

    def _viterbi_mixed_decode(self, query: str, limit: int = 3) -> list[tuple[str, str, float]]:
        """Decode mixed full-pinyin prefix + initials/mixed tail (e.g. 'nizaigansm' -> '你在干什么')."""
        n = len(query)
        if not (4 <= n <= 28 and query.isalpha()):
            return []
        edges = self.find_all_syllable_edges(query)
        reachable = [False] * (n + 1)
        reachable[0] = True
        for i in range(n):
            if reachable[i]:
                for nxt in edges[i]:
                    reachable[nxt] = True

        # Try longest valid syllable prefixes first
        split_positions = [pos for pos in range(n - 1, 1, -1) if reachable[pos] and 1 <= (n - pos) <= 6]
        out: list[tuple[str, str, float]] = []
        seen: set[str] = set()
        for pos in split_positions[:2]:
            prefix = query[:pos]
            tail = query[pos:]
            vit_prefix = self._viterbi_decode(prefix)
            if not vit_prefix:
                continue

            tail_cands: list[tuple[str, str, int]] = []
            if len(tail) == 1:
                tail_cands.extend(self._fetch_top_chars_by_initial(tail, limit=2))
            else:
                for w, py_j, f in self._fetch_by_initials(tail, limit=5):
                    if f >= 150:
                        tail_cands.append((w, py_j, f))
                if len(tail) >= 3 and not tail_cands:
                    for w, py_j, f in self._query_mixed_initials(tail, limit=4):
                        if f >= 150:
                            tail_cands.append((w, py_j, f))

            for tw, tpy, tf in tail_cands[:3]:
                phrase = vit_prefix.word + tw
                if phrase not in seen:
                    seen.add(phrase)
                    sc = self._base_freq_score(tf) + 0.3 * pos
                    out.append((phrase, vit_prefix.py_joined + tpy, sc))
            if len(out) >= limit:
                break
        out.sort(key=lambda x: x[2], reverse=True)
        return out[:limit]

    @staticmethod
    def _user_boost_bonus(count: int) -> float:
        """Sogou-style smooth boost: 1st pick nudges forward, 2-3 picks promote to #1."""
        if count <= 0:
            return 0.0
        if count == 1:
            return 0.55
        if count == 2:
            return 1.85
        return 4.6 + 0.7 * (count - 3)

    @staticmethod
    def _base_freq_score(freq: int) -> float:
        return math.log10(max(freq, 1) + 10.0)

    def query(self, raw_query: str, max_results: int = 40) -> list[PinyinCandidate]:
        """Return ranked PinyinCandidate list for the input composition string."""
        q = raw_query.strip().lower()
        if not q:
            return []

        t0 = time.perf_counter()
        results: list[PinyinCandidate] = []
        seen_words: set[str] = set()

        def add_cand(word: str, py_joined: str, consume_len: int, score: float) -> None:
            if not word or word in seen_words:
                return
            seen_words.add(word)
            results.append(
                PinyinCandidate(word=word, py_joined=py_joined, consume_len=consume_len, score=score)
            )

        user_phrases = self.memory_store.query_user_phrases(q, limit=10) if self.memory_store else []
        user_phrase_full_cnt: dict[str, int] = {}
        user_phrase_init_cnt: dict[str, tuple[str, int]] = {}
        for u_word, u_py, u_cnt in user_phrases:
            if u_py == q:
                user_phrase_full_cnt[u_word] = max(user_phrase_full_cnt.get(u_word, 0), u_cnt)
            else:
                user_phrase_init_cnt[u_word] = (u_py, u_cnt)

        exact_boosts = self.memory_store.get_pinyin_boosts(q) if self.memory_store else {}

        # 1. Exact full py_joined match (e.g. 'nihao', 'dasheng', 'hang', 'le')
        exact_rows = self._fetch_by_py_joined(q, limit=max(30, max_results))
        if exact_rows or exact_boosts or user_phrase_full_cnt:
            scored_exact = []
            seen_exact_words: set[str] = set()
            for word, freq, char_len in exact_rows:
                seen_exact_words.add(word)
                boost = max(exact_boosts.get(word, 0), user_phrase_full_cnt.get(word, 0))
                score = 100.0 + self._base_freq_score(freq) + self._user_boost_bonus(boost) + 0.05 * char_len
                scored_exact.append((score, word, char_len))
            for b_word in set(exact_boosts.keys()) | set(user_phrase_full_cnt.keys()):
                if b_word not in seen_exact_words:
                    boost = max(exact_boosts.get(b_word, 0), user_phrase_full_cnt.get(b_word, 0))
                    score = 100.0 + 2.4 + self._user_boost_bonus(boost) + 0.05 * len(b_word)
                    scored_exact.append((score, b_word, len(b_word)))
            scored_exact.sort(key=lambda x: x[0], reverse=True)
            for score, word, _ in scored_exact:
                add_cand(word, q, len(q), score)

        # 2. Viterbi full-sentence decode (e.g. 'jintiantianqizhenhao' -> '今天天气真好')
        viterbi_cand = self._viterbi_decode(q)
        if viterbi_cand and viterbi_cand.word not in seen_words:
            insert_pos = 0 if not results else min(1, len(results))
            seen_words.add(viterbi_cand.word)
            results.insert(
                insert_pos,
                PinyinCandidate(
                    word=viterbi_cand.word,
                    py_joined=q,
                    consume_len=len(q),
                    score=99.0,
                ),
            )

        # 3. Mixed full-pinyin + initials sentence & typo correction when not fully segmentable
        is_seg = self._is_fully_segmentable(q)
        if not is_seg and len(q) >= 3:
            mixed_sent_hits = self._viterbi_mixed_decode(q, limit=3)
            for idx, (phrase, full_py, sc) in enumerate(mixed_sent_hits):
                if phrase not in seen_words:
                    if idx == 0 and not exact_rows:
                        seen_words.add(phrase)
                        results.insert(
                            0,
                            PinyinCandidate(word=phrase, py_joined=full_py, consume_len=len(q), score=96.0 + sc),
                        )
                    else:
                        add_cand(phrase, full_py, len(q), 95.0 + sc)

            typo_hits = [] if (mixed_sent_hits and len(q) >= 7) else self._query_typo_corrections(q, limit=8)
            for idx, (word, cq, sc) in enumerate(typo_hits):
                if word not in seen_words:
                    if idx == 0 and not exact_rows and not mixed_sent_hits:
                        seen_words.add(word)
                        results.insert(
                            0,
                            PinyinCandidate(word=word, py_joined=cq, consume_len=len(q), score=92.0 + math.log10(sc + 10.0)),
                        )
                    else:
                        add_cand(word, cq, len(q), 91.0 + math.log10(sc + 10.0))

        # 4. Fuzzy pinyin expansion if enabled
        if self.fuzzy_pinyin_enabled and (time.perf_counter() - t0) < 0.025:
            fuzzy_hits = self._query_fuzzy_variants(q, limit=8)
            insert_at = min(3, len(results))
            for word, vq, freq in fuzzy_hits:
                if word not in seen_words:
                    seen_words.add(word)
                    results.insert(
                        insert_at,
                        PinyinCandidate(
                            word=word,
                            py_joined=vq,
                            consume_len=len(q),
                            score=90.0 + self._base_freq_score(freq),
                        ),
                    )
                    insert_at += 1

        # 5. Initials (简拼) match e.g. 'nh' -> '你好', 'mfy' -> '没反应', 'kyl' -> '可以了'
        if 2 <= len(q) <= 6 and q.isalpha():
            init_rows = self._fetch_by_initials(q, limit=max(20, min(80, max_results // 2)))
            scored_init = []
            seen_init_words: set[str] = set()
            for word, py_j, freq in init_rows:
                seen_init_words.add(word)
                u_cnt = user_phrase_init_cnt.get(word, (py_j, 0))[1]
                p_cnt = self.memory_store.get_pinyin_boosts(py_j).get(word, 0) if self.memory_store else 0
                boost = max(u_cnt, p_cnt)
                sc = 50.0 + self._base_freq_score(freq) + self._user_boost_bonus(boost)
                scored_init.append((sc, word, py_j))
            for u_word, (u_py, u_cnt) in user_phrase_init_cnt.items():
                if u_word not in seen_init_words:
                    seen_init_words.add(u_word)
                    sc = 50.0 + 3.2 + self._user_boost_bonus(u_cnt)
                    scored_init.append((sc, u_word, u_py))

            if (len(q) >= 3 or len(init_rows) < 5) and (time.perf_counter() - t0) < 0.025:
                comb_limit = 6 if max_results <= 40 else 14
                for word, py_j, comb_sc in self._combine_initials(q, limit=comb_limit):
                    if word not in seen_init_words:
                        seen_init_words.add(word)
                        u_cnt = user_phrase_init_cnt.get(word, (py_j, 0))[1]
                        p_cnt = self.memory_store.get_pinyin_boosts(py_j).get(word, 0) if self.memory_store else 0
                        boost = max(u_cnt, p_cnt)
                        scored_init.append((42.0 + comb_sc + self._user_boost_bonus(boost), word, py_j))

            scored_init.sort(key=lambda x: x[0], reverse=True)
            for sc, word, py_j in scored_init:
                add_cand(word, py_j, len(q), sc)

            if (time.perf_counter() - t0) < 0.025:
                for word, py_j, freq in self._query_mixed_initials(q, limit=6):
                    add_cand(word, py_j, len(q), 48.0 + self._base_freq_score(freq))
        elif 3 <= len(q) <= 14 and q.isalpha() and (time.perf_counter() - t0) < 0.025:
            for word, py_j, freq in self._query_mixed_initials(q, limit=6):
                add_cand(word, py_j, len(q), 48.0 + self._base_freq_score(freq))

        # 6. Syllable-prefix match (e.g. 'das' -> 'da s%' -> '大声', '但是')
        syllables, leftover = self.segment_greedy(q)
        if syllables and leftover:
            spaced_prefix = " ".join(syllables) + " " + leftover + "%"
            prefix_rows = self._fetch_by_py_spaced_prefix(
                spaced_prefix, max_chars=len(syllables) + 2, limit=max(20, min(60, max_results // 3))
            )
            for word, py_j, freq in prefix_rows:
                add_cand(word, py_j, len(q), 40.0 + self._base_freq_score(freq))

        # 7. Partial leading syllable single-char match when no full syllable yet
        if not syllables and len(q) <= 5:
            single_rows = self._fetch_single_prefix(q + "%", limit=max(25, min(100, max_results)))
            for word, py_j, freq in single_rows:
                add_cand(word, py_j, len(q), 30.0 + self._base_freq_score(freq))

        # 8. First syllable / leading sub-phrase candidates for partial consumption (e.g. 'nizaigan' in 'nizaigansm', '可以'/'可' in 'kyl')
        if len(syllables) >= 1:
            prefix_len = sum(len(s) for s in syllables)
            if prefix_len < len(q) and len(syllables) >= 2:
                prefix_py = "".join(syllables)
                p_boosts = self.memory_store.get_pinyin_boosts(prefix_py) if self.memory_store else {}
                scored_sub = []
                for word, freq, _ in self._fetch_by_py_joined(prefix_py, limit=max(10, min(40, max_results // 4))):
                    b = p_boosts.get(word, 0)
                    scored_sub.append((22.0 + self._base_freq_score(freq) + self._user_boost_bonus(b), word))
                scored_sub.sort(key=lambda x: x[0], reverse=True)
                for sc, word in scored_sub:
                    add_cand(word, prefix_py, prefix_len, sc)

                # Multi-word prefix Viterbi decode (e.g. 'nizaigan' -> '你在干' for segmented locking)
                prefix_vit = self._viterbi_decode(prefix_py)
                if prefix_vit and prefix_vit.word not in seen_words:
                    insert_pos = min(2, len(results))
                    seen_words.add(prefix_vit.word)
                    results.insert(
                        insert_pos,
                        PinyinCandidate(
                            word=prefix_vit.word,
                            py_joined=prefix_py,
                            consume_len=prefix_len,
                            score=85.0,
                        ),
                    )
            elif len(syllables) >= 3 and prefix_len == len(q):
                sub2_py = "".join(syllables[:2])
                p_boosts2 = self.memory_store.get_pinyin_boosts(sub2_py) if self.memory_store else {}
                scored_sub2 = []
                for word, freq, _ in self._fetch_by_py_joined(sub2_py, limit=6):
                    b = p_boosts2.get(word, 0)
                    scored_sub2.append((20.0 + self._base_freq_score(freq) + self._user_boost_bonus(b), word))
                scored_sub2.sort(key=lambda x: x[0], reverse=True)
                for sc, word in scored_sub2:
                    add_cand(word, sub2_py, len(sub2_py), sc)

            first_syl = syllables[0]
            if first_syl != q:
                f_boosts = self.memory_store.get_pinyin_boosts(first_syl) if self.memory_store else {}
                scored_first = []
                for word, freq, _ in self._fetch_by_py_joined(first_syl, limit=max(20, min(100, max_results // 2))):
                    b = f_boosts.get(word, 0)
                    scored_first.append((10.0 + self._base_freq_score(freq) + self._user_boost_bonus(b), word))
                scored_first.sort(key=lambda x: x[0], reverse=True)
                for sc, word in scored_first:
                    add_cand(word, first_syl, len(first_syl), sc)
        elif len(q) >= 2 and q.isalpha():
            sub_init_limit = 8 if max_results <= 40 else 20
            for plen in range(min(len(q) - 1, 4), 1, -1):
                sub_init = q[:plen]
                sub_rows = self._fetch_by_initials(sub_init, limit=sub_init_limit)
                scored_sub_init = []
                for word, py_j, freq in sub_rows:
                    b = self.memory_store.get_pinyin_boosts(py_j).get(word, 0) if self.memory_store else 0
                    scored_sub_init.append(
                        (22.0 + self._base_freq_score(freq) + self._user_boost_bonus(b), word, py_j)
                    )
                scored_sub_init.sort(key=lambda x: x[0], reverse=True)
                for sc, word, py_j in scored_sub_init:
                    add_cand(word, py_j, plen, sc)

            first_init = q[0]
            first_rows = self._fetch_top_chars_by_initial(
                first_init, limit=max(16, min(80, max_results // 2))
            )
            scored_first_init = []
            for word, py_j, freq in first_rows:
                b = self.memory_store.get_pinyin_boosts(py_j).get(word, 0) if self.memory_store else 0
                scored_first_init.append(
                    (10.0 + self._base_freq_score(freq) + self._user_boost_bonus(b), word, py_j)
                )
            scored_first_init.sort(key=lambda x: x[0], reverse=True)
            for sc, word, py_j in scored_first_init:
                add_cand(word, py_j, 1, sc)

        return results[:max_results]
