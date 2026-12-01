# -*- coding: utf-8 -*-
"""从开源词表批量导入词库（英语 CET/IELTS/TOEFL/GRE + 日语 JLPT N5-N1）

数据来源：qwerty-learner 公开词库（MIT）
英语格式：{"name": str, "trans": [str], "usphone": str, "ukphone": str}
日语格式：{"name": romaji, "notation": 汉字/假名, "trans": [中文释义]}

用法：python data/import_wordlists.py
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.database import get_db, init_db

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wordlists")

# exam_level -> {"files": [...], "language": "en" / "ja"}
SOURCES = {
    "cet6": {"files": ["CET4_T.json", "CET6_T.json"], "language": "en"},
    "ielts": {"files": ["IELTS_3_T.json"], "language": "en"},
    "toefl": {"files": ["TOEFL_3_T.json"], "language": "en"},
    "gre": {"files": ["GRE_3_T.json"], "language": "en"},
    "jlpt_n5": {"files": ["JLPT_N5.json"], "language": "ja"},
    "jlpt_n4": {"files": ["JLPT_N4.json"], "language": "ja"},
    "jlpt_n3": {"files": ["JLPT_N3.json"], "language": "ja"},
    "jlpt_n2": {"files": ["JLPT_N2.json"], "language": "ja"},
    "jlpt_n1": {"files": ["JLPT_N1.json"], "language": "ja"},
}

POS_PATTERN = re.compile(r"^\s*(vt|vi|n|adj|adv|prep|conj|pron|v|a)\.\s*", re.IGNORECASE)
JP_PAREN = re.compile(r"[（(]([^）)]*)[）)]")
JP_KANA = re.compile(r"^[\u3040-\u30ff\u30fc\u30fb]+$")


def japanese_reading(notation):
    """从 男(おとこ)の子(こ) 这类标记中还原假名读音 おとこのこ"""
    out = []
    i = 0
    while i < len(notation):
        ch = notation[i]
        if ch in "（(":
            close = "）" if ch == "（" else ")"
            j = notation.find(close, i + 1)
            if j == -1:
                break
            out.append(notation[i + 1:j])
            i = j + 1
            continue
        if "\u3040" <= ch <= "\u30ff" or ch in "ー・":
            out.append(ch)
        i += 1
    return "".join(out).strip()


def parse_entry(item):
    """把英语开源词条转成 words 表结构"""
    word = (item.get("name") or "").strip()
    if not word:
        return None

    trans = item.get("trans") or []
    if isinstance(trans, str):
        trans = [trans]
    trans = [t.strip() for t in trans if t and t.strip()]
    if not trans:
        return None

    # 从释义中提取词性
    pos = ""
    m = POS_PATTERN.match(trans[0])
    if m:
        pos = m.group(0).strip()
        trans[0] = POS_PATTERN.sub("", trans[0]).strip()

    meaning = "；".join(t for t in trans if t)
    if not meaning:
        return None

    phone = (item.get("ukphone") or item.get("usphone") or "").strip()
    phonetic = f"/{phone}/" if phone and not phone.startswith("/") else phone

    return {
        "word": word,
        "phonetic": phonetic,
        "pos": pos,
        "meaning": meaning,
        "example": "",
        "example_cn": "",
    }


def parse_japanese_entry(item):
    """把日语词条转成 words 表结构

    notation: 男(おとこ)の子(こ) -> 单词 男の子，读音 おとこのこ
    """
    romaji = (item.get("name") or "").strip()
    notation = (item.get("notation") or "").strip()

    trans = item.get("trans") or []
    if isinstance(trans, str):
        trans = [trans]
    trans = [t.strip() for t in trans if t and t.strip()]
    if not trans:
        return None

    source = notation or romaji
    if not source:
        return None

    word = JP_PAREN.sub("", source).strip() or romaji
    reading = japanese_reading(source)
    if not reading and JP_KANA.match(word):
        reading = word
    phonetic = reading or romaji
    meaning = "；".join(trans)

    return {
        "word": word,
        "phonetic": phonetic,
        "pos": "",
        "meaning": meaning,
        "example": "",
        "example_cn": "",
    }


def load_file(filename, language):
    path = os.path.join(BASE, filename)
    if not os.path.exists(path):
        print(f"⚠️  跳过缺失文件: {filename}")
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    parser = parse_japanese_entry if language == "ja" else parse_entry
    out = []
    for item in data:
        parsed = parser(item)
        if parsed:
            out.append(parsed)
    return out


def run():
    init_db()

    with get_db() as conn:
        for level, cfg in SOURCES.items():
            language = cfg["language"]
            before = conn.execute(
                "SELECT COUNT(*) c FROM words WHERE exam_level=? AND language=?",
                (level, language)
            ).fetchone()["c"]

            added = 0
            seen = set()
            for filename in cfg["files"]:
                for w in load_file(filename, language):
                    key = w["word"].lower()
                    if key in seen:
                        continue
                    seen.add(key)
                    cur = conn.execute("""
                        INSERT OR IGNORE INTO words
                        (word, phonetic, pos, meaning, example, example_cn, exam_level, language)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (w["word"], w["phonetic"], w["pos"], w["meaning"],
                          w["example"], w["example_cn"], level, language))
                    if cur.rowcount:
                        added += 1
                    else:
                        # 已存在：刷新读音与释义（修复历史导入）
                        conn.execute("""
                            UPDATE words SET phonetic=?, meaning=?
                            WHERE word=? AND exam_level=? AND language=?
                        """, (w["phonetic"], w["meaning"], w["word"], level, language))

            after = conn.execute(
                "SELECT COUNT(*) c FROM words WHERE exam_level=? AND language=?",
                (level, language)
            ).fetchone()["c"]
            print(f"✅ {level.upper():8s} 词库: {before} -> {after}（本次新增 {added}）")

    with get_db() as conn:
        rows = conn.execute("""
            SELECT language, exam_level, COUNT(*) c FROM words
            GROUP BY language, exam_level ORDER BY language, c DESC
        """).fetchall()
        print("\n📊 全库统计:")
        total = 0
        for r in rows:
            print(f"   [{r['language']}] {r['exam_level']:8s} {r['c']}")
            total += r["c"]
        print(f"   {'合计':10s} {total}")


if __name__ == "__main__":
    run()
