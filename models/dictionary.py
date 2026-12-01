# -*- coding: utf-8 -*-
"""词库导入与词典查询"""
import json
import logging
import os
import sqlite3
from datetime import datetime, timedelta

from config import LANGUAGES, DEFAULT_LANGUAGE
from models.db_core import (
    get_db, get_setting, set_setting, get_language, get_levels,
    get_current_level, _word_scope, _due_clause, _now_text, SCHEMA_VERSION,
)


def import_words_from_json(words_data, exam_level, language="en"):
    """从 JSON 数据批量导入单词"""
    with get_db() as conn:
        for w in words_data:
            conn.execute("""
                INSERT OR IGNORE INTO words
                (word, phonetic, pos, meaning, example, example_cn, exam_level, language)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                w.get("word", ""),
                w.get("phonetic", ""),
                w.get("pos", ""),
                w.get("meaning", ""),
                w.get("example", ""),
                w.get("example_cn", ""),
                exam_level,
                language,
            ))


def search_dict(query, limit=50):
    """本地词库模糊搜索"""
    if not query:
        return []
    _, clause, params = _word_scope()
    like = f"%{query.strip()}%"
    with get_db() as conn:
        rows = conn.execute(f"""
            SELECT * FROM words
            WHERE {clause} AND (word LIKE ? OR meaning LIKE ? OR phonetic LIKE ?)
            ORDER BY CASE WHEN word = ? THEN 0 WHEN word LIKE ? THEN 1 ELSE 2 END, length(word)
            LIMIT ?
        """, params + [like, like, like, query.strip(), f"{query.strip()}%", limit]).fetchall()
        return [dict(r) for r in rows]


def get_random_words(count=1, exclude_ids=None):
    """随机抽取单词（用于出题）"""
    _, clause, params = _word_scope()
    exclude_ids = exclude_ids or []
    with get_db() as conn:
        if exclude_ids:
            ph = ",".join("?" * len(exclude_ids))
            rows = conn.execute(
                f"SELECT * FROM words WHERE {clause} AND id NOT IN ({ph}) ORDER BY RANDOM() LIMIT ?",
                params + list(exclude_ids) + [count]
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT * FROM words WHERE {clause} ORDER BY RANDOM() LIMIT ?",
                params + [count]
            ).fetchall()
        return [dict(r) for r in rows]


def import_custom_words(words, exam_level="custom", language=None):
    """批量导入自定义单词，返回 (新增数, 跳过数)

    words: [{"word":..., "phonetic":..., "pos":..., "meaning":..., "example":...}]
    """
    added = skipped = 0
    lang = language or get_language()
    current_level = get_current_level(lang)
    with get_db() as conn:
        for w in words:
            word = (w.get("word") or "").strip()
            meaning = (w.get("meaning") or "").strip()
            if not word or not meaning:
                skipped += 1
                continue
            # 已存在于当前级别或自定义词库则跳过，避免重复
            exists = conn.execute(
                "SELECT 1 FROM words WHERE word=? AND language=? "
                "AND exam_level IN (?, 'custom', ?) LIMIT 1",
                (word, lang, current_level, exam_level)
            ).fetchone()
            if exists:
                skipped += 1
                continue
            cur = conn.execute("""
                INSERT OR IGNORE INTO words
                (word, phonetic, pos, meaning, example, example_cn, exam_level, language)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (word, w.get("phonetic", ""), w.get("pos", ""), meaning,
                  w.get("example", ""), w.get("example_cn", ""), exam_level, lang))
            if cur.rowcount:
                added += 1
            else:
                skipped += 1
    return added, skipped


def count_custom_words(exam_level="custom", language=None):
    lang = language or get_language()
    with get_db() as conn:
        return conn.execute(
            "SELECT COUNT(*) c FROM words WHERE exam_level=? AND language=?",
            (exam_level, lang)
        ).fetchone()["c"]
