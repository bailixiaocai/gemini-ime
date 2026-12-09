"""Build offline SQLite Chinese pinyin dictionary from jieba + pypinyin + colloquial phrases."""

import os
import re
import sqlite3
import time
import jieba
from pypinyin import Style, pinyin

CN_WORD_RE = re.compile(r"^[\u4e00-\u9fff]{1,6}$")
ALPHA_RE = re.compile(r"[^a-z]")

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(ROOT_DIR, "data", "pinyin.db")

# High-frequency everyday colloquial phrases & tech/chat terms often missing from jieba dict.txt
COLLOQUIAL_PHRASES: list[tuple[str, int]] = [
    ("没反应", 12000), ("没办法", 9500), ("没关系", 11000), ("没问题", 11500),
    ("没什么", 9000), ("没意思", 7500), ("没看到", 8500), ("没收到", 8200),
    ("没时间", 8000), ("没毛病", 8800), ("没说话", 6000), ("没必要", 7800),
    ("没意思啊", 4500), ("没用过", 5500), ("没听过", 5500), ("没想到", 9200),
    ("不知道", 12500), ("不好意思", 10500), ("不要紧", 7500), ("不一样", 9000),
    ("不客气", 8500), ("不可能", 9500), ("不应该", 8000), ("不太行", 6500),
    ("差不多", 9800), ("怎么回事", 9200), ("怎么样", 11000), ("怎么弄", 6500),
    ("为什么", 12500), ("干什么", 8200), ("什么时候", 9600), ("在哪里", 8500),
    ("好不好", 8800), ("可不可以", 8600), ("能不能", 9400), ("有没有", 10800),
    ("是不是", 11500), ("对不起", 10200), ("太好了", 9400), ("辛苦了", 8500),
    ("马上来", 7200), ("等一下", 9600), ("试一下", 8400), ("看一下", 9500),
    ("打不开", 9800), ("进不去", 8200), ("用不了", 8400), ("找不到", 9000),
    ("发给你", 8600), ("发微信", 8000), ("打电话", 8800), ("吃了吗", 6800),
    ("输入法", 11000), ("搜狗输入法", 9500), ("微软拼音", 6500), ("快捷键", 8500),
    ("小键盘", 8000), ("人工智能", 10500), ("大模型", 9200), ("验证码", 9500),
    ("微信号", 8200), ("手机号", 9200), ("快递单号", 7200), ("挺好的", 8600),
    ("谢谢你", 9400), ("太难了", 7800), ("还可以", 9000), ("无所谓", 8400),
    ("太棒了", 8000), ("加油呀", 6200), ("别客气", 7600), ("真的吗", 8800),
    ("确定吗", 7600), ("收到请回复", 5500), ("麻烦你了", 7800), ("不好用", 7400),
    ("重启一下", 7600), ("刷新一下", 7500), ("等会再说", 6500), ("回头聊", 6200),
    ("一会见", 6800), ("晚上好", 8200), ("早上好", 8600), ("中午好", 7200),
    ("晚安啦", 6500), ("在干嘛", 8400), ("睡了吗", 6800), ("去哪里", 7400),
    ("多少钱", 9600), ("怎么买", 6800), ("发定位", 6200), ("发链接", 6500),
    ("帮个忙", 7800), ("帮我看看", 8200), ("帮我改一下", 6800), ("搞定了", 8400),
    ("没搞定", 6200), ("出问题了", 7600), ("报错了", 7800), ("卡住了", 7600),
    ("闪退了", 7200), ("连不上", 7500), ("断网了", 7000), ("太卡了", 7400),
    ("有点卡", 6800), ("很流畅", 7000), ("真不错", 8200), ("很好看", 8400),
    ("超级可爱", 7000), ("太大了", 7200), ("太小了", 7000), ("差不多吧", 6800),
    ("我想想", 7800), ("我觉得", 10500), ("我认为", 9200), ("我感觉", 8800),
    ("我知道了", 9400), ("我明白了", 8200), ("我不确定", 7400), ("我看看", 8800),
    ("你看看", 8200), ("你确定", 7600), ("你觉得呢", 7800), ("怎么样啊", 6800),
    ("怎么搞的", 6800), ("啥意思", 8000), ("什么意思", 9600), ("啥情况", 7800),
    ("什么情况", 9200), ("有道理", 8500), ("没道理", 6200), ("太离谱", 7000),
    ("真离谱", 6200), ("好家伙", 7200), ("没眼看", 5800), ("笑死我了", 6500),
    ("不至于", 7400), ("算了吧", 7800), ("就这样吧", 7200), ("行不行", 8400),
    ("可以的", 9000), ("没问题的", 8200), ("好的呢", 7200), ("收到啦", 7000),
    ("拜托了", 7600), ("恭喜发财", 7200), ("新年快乐", 8500), ("生日快乐", 8800),
    ("周末愉快", 7000), ("一路顺风", 7400), ("注意安全", 8600), ("保重身体", 7400),
    ("早点休息", 8200), ("别太累了", 6800), ("喝水了吗", 5800), ("去吃饭", 7600),
    ("点外卖", 7400), ("拿快递", 7200), ("开会呢", 7000), ("在忙吗", 7600),
    ("在开会", 7200), ("刚看到", 7800), ("不好意思啊", 7000), ("抱歉久等了", 5800),
    ("现在就去", 6800), ("马上就好", 8200), ("还要多久", 7600), ("来得及", 7800),
    ("来不及", 8200), ("赶时间", 7400), ("慢慢来", 8000), ("别着急", 8200),
    ("不着急", 7800), ("稳住", 7200), ("太快了", 7400), ("太慢了", 7400),
    ("清晰度", 7200), ("分辨率", 8000), ("开机自启", 6800), ("管理员权限", 7500),
    ("桌面快捷方式", 6500), ("安装包", 7800), ("压缩包", 7600), ("网盘链接", 6600),
    ("百度网盘", 7400), ("阿里云盘", 6800), ("哔哩哔哩", 7600), ("小红书", 8200),
    ("朋友圈", 9000), ("公众号", 8600), ("小程序", 8800), ("聊天记录", 8200),
    ("截图给你", 6500), ("录屏看看", 5800), ("发邮件", 7600), ("邮箱地址", 8400),
    ("密码不对", 7200), ("忘记密码", 7800), ("验证码不对", 6200), ("登录不上", 6800),
    ("退出登录", 6800), ("切换账号", 7400), ("复制粘贴", 8200), ("撤销一下", 6000),
    ("保存一下", 7800), ("备份一下", 7200), ("打包好了", 6800), ("测试一下", 8400),
    ("运行一下", 7400), ("安装一下", 7400), ("下载一下", 7600), ("升级一下", 7200),
    ("优化一下", 8000), ("换个皮肤", 6500), ("换一个", 8400), ("再试试", 8200),
    ("试一试", 8000), ("想一想", 7800), ("看一看", 7800), ("问一下", 8200),
    ("查一下", 8200), ("搜一下", 8000), ("改一下", 8200), ("调一下", 7400),
    ("算一下", 7400), ("写一下", 7200), ("读一下", 6800), ("听一下", 7000),
    ("等一等", 7600), ("停一下", 7200), ("放这里", 6600), ("放哪里", 6800),
    ("怎么用", 8600), ("怎么写", 8200), ("怎么做", 8600), ("怎么改", 8000),
    ("怎么关", 7400), ("怎么开", 7400), ("怎么删", 7200), ("怎么找", 7600),
    ("去哪儿", 7200), ("干嘛呢", 7600), ("干啥呢", 7200), ("好不好用", 7000),
    ("喜不喜欢", 7400), ("方不方便", 7800), ("合不合适", 7400), ("正不正常", 7400),
    ("对不对", 8800), ("行不行啊", 6200), ("好不好啊", 6200), ("是不是啊", 6800),
    ("真的假的", 8400), ("不会吧", 8200), ("不是吧", 7800), ("真的吗啊", 5000),
    ("可以吗", 8800), ("好吗", 8600), ("对吗", 8400), ("是吗", 8800),
    ("行吗", 8200), ("成吗", 6600), ("走吧", 8200), ("来吧", 8000),
    ("去吧", 7800), ("好吧", 9400), ("行吧", 8600), ("对吧", 8800),
    ("是吧", 9000), ("是啊", 9000), ("对啊", 9000), ("好啊", 8600),
    ("太好了吧", 6000), ("这也行", 7200), ("绝了", 7600), ("厉害了", 7800),
    ("牛哇", 6800), ("太强了", 7600), ("稳了", 7400), ("完蛋了", 7200),
    ("搞错了", 7800), ("弄错了", 7600), ("打错了", 7800), ("看错了", 7800),
    ("听错了", 7200), ("记错了", 7600), ("发错了", 7800), ("点错了", 7600),
    ("选错了", 7200), ("写错了", 7600), ("说错了", 7600), ("买错了", 7200),
    ("买贵了", 6600), ("退货了", 6800), ("发货了", 7600), ("到了吗", 7600),
    ("到了", 9500), ("回家了", 8000), ("到家了", 8000), ("出门了", 7800),
    ("上班了", 7800), ("下班了", 8400), ("放假了", 8000), ("开学了", 7400),
    ("天气真好", 7800), ("今天天气真好", 6500), ("下雪了", 7200), ("下雨了", 8200),
    ("好冷啊", 7200), ("好热啊", 7200), ("刮风了", 6400), ("出太阳了", 6600),
    ("没电了", 7800), ("充电器", 8000), ("数据线", 7800), ("蓝牙耳机", 7400),
    ("笔记本电脑", 8000), ("台式机", 7400), ("显卡", 7800), ("内存条", 7000),
    ("固态硬盘", 7400), ("显示器", 8200), ("机械键盘", 7400), ("鼠标垫", 7000),
]


def normalize_syllable(raw: str) -> str:
    s = raw.lower().replace("ü", "v").replace("u:", "v")
    return ALPHA_RE.sub("", s)


def build_database(db_path: str = DB_PATH, max_multi_words: int = 70000) -> None:
    t0 = time.perf_counter()
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    if os.path.exists(db_path):
        os.remove(db_path)

    jieba_dict = os.path.join(os.path.dirname(jieba.__file__), "dict.txt")
    if not os.path.exists(jieba_dict):
        raise FileNotFoundError(f"Cannot find jieba dict.txt at {jieba_dict}")

    single_chars: dict[str, int] = {}
    multi_map: dict[str, int] = {}

    with open(jieba_dict, "r", encoding="utf-8") as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) < 2:
                continue
            word = parts[0]
            if not CN_WORD_RE.match(word):
                continue
            try:
                freq = int(parts[1])
            except ValueError:
                freq = 1
            if len(word) == 1:
                if freq > single_chars.get(word, 0):
                    single_chars[word] = freq
            else:
                if freq > multi_map.get(word, 0):
                    multi_map[word] = freq

    # Merge colloquial phrases (boost if absent or too low frequency)
    for phrase, cfreq in COLLOQUIAL_PHRASES:
        if CN_WORD_RE.match(phrase) and len(phrase) >= 2:
            if cfreq > multi_map.get(phrase, 0):
                multi_map[phrase] = cfreq

    multi_words = sorted(multi_map.items(), key=lambda x: x[1], reverse=True)[:max_multi_words]

    # Ensure every single character appearing in top multi_words is also in single_chars
    for word, freq in multi_words:
        for ch in word:
            if ch not in single_chars:
                single_chars[ch] = max(5, freq // 20)

    sorted_singles = sorted(single_chars.items(), key=lambda x: x[1], reverse=True)[:9500]

    rows: list[tuple[str, str, str, str, int, int]] = []
    seen_pairs: set[tuple[str, str]] = set()

    for ch, freq in sorted_singles:
        res = pinyin(ch, style=Style.NORMAL, heteronym=True, v_to_u=False, errors="ignore")
        if not res or not res[0]:
            continue
        syllables: list[str] = []
        for raw in res[0]:
            s = normalize_syllable(raw)
            if s and s not in syllables:
                syllables.append(s)
        for idx, syl in enumerate(syllables[:4]):
            if idx == 0:
                adj_freq = freq
            elif idx == 1:
                adj_freq = min(2500, max(10, freq // 80))
            elif idx == 2:
                adj_freq = min(500, max(5, freq // 300))
            else:
                adj_freq = min(100, max(2, freq // 1000))
            key = (ch, syl)
            if key not in seen_pairs:
                seen_pairs.add(key)
                rows.append((ch, syl, syl, syl[0], 1, adj_freq))

    for word, freq in multi_words:
        res = pinyin(word, style=Style.NORMAL, heteronym=False, v_to_u=False, errors="ignore")
        if len(res) != len(word):
            continue
        syllables = [normalize_syllable(item[0]) if item else "" for item in res]
        if any(not s for s in syllables):
            continue
        py_spaced = " ".join(syllables)
        py_joined = "".join(syllables)
        initials = "".join(s[0] for s in syllables)
        key = (word, py_joined)
        if key not in seen_pairs:
            seen_pairs.add(key)
            rows.append((word, py_joined, py_spaced, initials, len(word), freq))

    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute("PRAGMA synchronous = OFF")
        cur.execute("PRAGMA temp_store = MEMORY")
        cur.execute(
            """
            CREATE TABLE dict_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word TEXT NOT NULL,
                py_joined TEXT NOT NULL,
                py_spaced TEXT NOT NULL,
                initials TEXT NOT NULL,
                char_len INTEGER NOT NULL,
                freq INTEGER NOT NULL
            )
            """
        )
        cur.executemany(
            """
            INSERT INTO dict_entries (word, py_joined, py_spaced, initials, char_len, freq)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        cur.execute("CREATE INDEX idx_py_joined ON dict_entries(py_joined, freq DESC)")
        cur.execute("CREATE INDEX idx_initials ON dict_entries(initials, freq DESC)")
        cur.execute("CREATE INDEX idx_py_spaced ON dict_entries(py_spaced, freq DESC)")
        cur.execute("CREATE INDEX idx_word ON dict_entries(word)")
        conn.commit()
        cur.execute("PRAGMA journal_mode = DELETE")
        cur.execute("VACUUM")
        conn.commit()

        q0 = time.perf_counter()
        sample = cur.execute(
            "SELECT word, freq FROM dict_entries WHERE initials = 'mfy' ORDER BY freq DESC LIMIT 5"
        ).fetchall()
        q1 = (time.perf_counter() - q0) * 1000
    finally:
        conn.close()

    size_mb = os.path.getsize(db_path) / (1024 * 1024)
    elapsed = time.perf_counter() - t0
    print(f"Built {db_path}")
    print(f"Entries: {len(rows)} (singles: {len(sorted_singles)}, multi: {len(multi_words)})")
    print(f"Size: {size_mb:.2f} MB | Build time: {elapsed:.2f}s | Sample 'mfy' ({q1:.2f}ms): {sample}")


if __name__ == "__main__":
    build_database()
