# -*- coding: utf-8 -*-
"""扩充词库导入脚本：把 data/extra_vocab_*.py 中的词条导入 CET-6 词库"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.extra_vocab_a import EXTRA_CET6_A
from data.extra_vocab_b import EXTRA_CET6_B
from data.extra_vocab_c import EXTRA_CET6_C
from models.database import get_db, init_db


def tuples_to_words(tuples):
    """(word, phonetic, pos, meaning, example, example_cn) -> dict"""
    return [
        {
            "word": t[0],
            "phonetic": t[1] if len(t) > 1 else "",
            "pos": t[2] if len(t) > 2 else "",
            "meaning": t[3] if len(t) > 3 else "",
            "example": t[4] if len(t) > 4 else "",
            "example_cn": t[5] if len(t) > 5 else "",
        }
        for t in tuples
    ]


def expand_word_bank():
    init_db()
    all_extra = (tuples_to_words(EXTRA_CET6_A)
                 + tuples_to_words(EXTRA_CET6_B)
                 + tuples_to_words(EXTRA_CET6_C))

    with get_db() as conn:
        before = conn.execute(
            "SELECT COUNT(*) c FROM words WHERE exam_level='cet6'"
        ).fetchone()["c"]

        for w in all_extra:
            conn.execute("""
                INSERT OR IGNORE INTO words
                (word, phonetic, pos, meaning, example, example_cn, exam_level)
                VALUES (?, ?, ?, ?, ?, ?, 'cet6')
            """, (w["word"], w["phonetic"], w["pos"], w["meaning"],
                  w["example"], w["example_cn"]))

        after = conn.execute(
            "SELECT COUNT(*) c FROM words WHERE exam_level='cet6'"
        ).fetchone()["c"]

        # 雅思托福也补充这批词（扩充其词库规模）
        for level in ("ielts", "toefl"):
            for w in all_extra[:200]:
                conn.execute("""
                    INSERT OR IGNORE INTO words
                    (word, phonetic, pos, meaning, example, example_cn, exam_level)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (w["word"], w["phonetic"], w["pos"], w["meaning"],
                      w["example"], w["example_cn"], level))

    print(f"✅ CET-6 词库: {before} -> {after}（新增 {after - before} 词）")
    return after


if __name__ == "__main__":
    expand_word_bank()
