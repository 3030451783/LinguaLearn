# -*- coding: utf-8 -*-
"""错题本"""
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


def add_wrong_question(question, user_answer, correct_answer, word="", meaning="",
                       phonetic="", source="exam"):
    """记录一道错题（同一题目+答案不重复入库）"""
    exam_level = get_current_level()
    with get_db() as conn:
        existing = conn.execute("""
            SELECT id FROM wrong_questions
            WHERE question=? AND user_answer=? AND correct_answer=? AND mastered=0
        """, (question, user_answer, correct_answer)).fetchone()
        if existing:
            return existing["id"]
        cur = conn.execute("""
            INSERT INTO wrong_questions
            (question, user_answer, correct_answer, word, meaning, phonetic, source, exam_level)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (question, user_answer, correct_answer, word, meaning, phonetic, source, exam_level))
        return cur.lastrowid


def get_wrong_questions(mastered=0, limit=200):
    """获取错题列表"""
    exam_level = get_current_level()
    with get_db() as conn:
        rows = conn.execute("""
            SELECT * FROM wrong_questions
            WHERE exam_level=? AND mastered=?
            ORDER BY created_at DESC
            LIMIT ?
        """, (exam_level, mastered, limit)).fetchall()
        return [dict(r) for r in rows]


def get_wrong_question_stats():
    """错题统计"""
    exam_level = get_current_level()
    with get_db() as conn:
        total = conn.execute(
            "SELECT COUNT(*) c FROM wrong_questions WHERE exam_level=?", (exam_level,)
        ).fetchone()["c"]
        mastered = conn.execute(
            "SELECT COUNT(*) c FROM wrong_questions WHERE exam_level=? AND mastered=1", (exam_level,)
        ).fetchone()["c"]
        return {"total": total, "unmastered": total - mastered, "mastered": mastered}


def mark_wrong_mastered(qid, mastered=1):
    """标记错题已掌握"""
    with get_db() as conn:
        conn.execute(
            "UPDATE wrong_questions SET mastered=?, review_count=review_count+1 WHERE id=?",
            (1 if mastered else 0, qid)
        )


def delete_wrong_question(qid):
    with get_db() as conn:
        conn.execute("DELETE FROM wrong_questions WHERE id=?", (qid,))
