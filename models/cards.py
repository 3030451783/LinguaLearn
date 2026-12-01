# -*- coding: utf-8 -*-
"""错误驱动复习卡"""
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
from models.mistakes import add_wrong_question


CARD_INTERVALS = (1, 3)


def _upsert_review_card(conn, language, source, front, back, note="", source_ref=""):
    front = (front or "").strip()
    back = (back or "").strip()
    if not front or not back or front == back:
        return False
    # 用本地日期而非 SQLite 的 UTC 日期，避免凌晨 0-8 点创建的卡片当天就进队列
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    conn.execute("""
        INSERT INTO review_cards
        (language, source, front, back, note, source_ref, next_review)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(language, source, front, back) DO UPDATE SET
            note = excluded.note,
            source_ref = excluded.source_ref,
            status = 'pending',
            stage = 0,
            next_review = ?
    """, (language, source, front[:300], back[:300], (note or "")[:300],
          (source_ref or "")[:200], tomorrow, tomorrow))
    return True


def save_error_card(language, source, front, back, note="", source_ref=""):
    """手动写入一张错误复习卡（次日进队列）"""
    with get_db() as conn:
        return _upsert_review_card(conn, language, source, front, back, note, source_ref)


def save_writing_error_cards(language, issues, topic=""):
    """把 AI 批改中的写作问题转成复习卡，返回写入条数"""
    if not isinstance(issues, list):
        return 0
    saved = 0
    with get_db() as conn:
        for item in issues[:8]:
            if not isinstance(item, dict):
                continue
            original = item.get("original") or ""
            suggestion = item.get("suggestion") or item.get("corrected") or ""
            note = item.get("explanation") or item.get("type") or ""
            if _upsert_review_card(conn, language, "writing", original, suggestion,
                                   note, topic):
                saved += 1
    return saved


def save_quiz_mistakes(language, source, title="", mistakes=None):
    """阅读 / 听力错题写入错题本，并生成错误复习卡"""
    saved = 0
    for item in (mistakes or [])[:10]:
        if not isinstance(item, dict):
            continue
        question = str(item.get("question") or "").strip()
        user_answer = str(item.get("user_answer") or "").strip()
        correct_answer = str(item.get("correct_answer") or "").strip()
        if not question or not correct_answer:
            continue

        add_wrong_question(
            question=question,
            user_answer=user_answer,
            correct_answer=correct_answer,
            source=source,
        )
        note = f"出自：{title}" if title else ""
        save_error_card(language, source, question, correct_answer, note, title)
        saved += 1
    return saved


def get_due_review_cards(language=None, limit=20):
    """今日到期的错误复习卡"""
    lang = language or get_language()
    today = datetime.now().strftime("%Y-%m-%d")
    with get_db() as conn:
        rows = conn.execute("""
            SELECT * FROM review_cards
            WHERE language=? AND status IN ('pending', 'learning')
              AND next_review <= ?
            ORDER BY next_review ASC, id ASC
            LIMIT ?
        """, (lang, today, limit)).fetchall()
        return [dict(r) for r in rows]


def review_error_card(card_id, correct):
    """作答一张复习卡：连续答对 3 次退出队列"""
    today = datetime.now()
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM review_cards WHERE id=?", (card_id,)
        ).fetchone()
        if not row:
            return None

        if correct:
            stage = (row["stage"] or 0) + 1
            if stage >= 3:
                status, next_review = "mastered", "2099-12-31"
            else:
                status = "learning"
                next_review = (today + timedelta(days=CARD_INTERVALS[stage - 1])).strftime("%Y-%m-%d")
        else:
            stage, status = 0, "learning"
            next_review = today.strftime("%Y-%m-%d")

        conn.execute("""
            UPDATE review_cards
            SET stage=?, status=?, next_review=?,
                review_count=review_count+1, last_review=datetime('now','localtime')
            WHERE id=?
        """, (stage, status, next_review, card_id))

        updated = conn.execute(
            "SELECT * FROM review_cards WHERE id=?", (card_id,)
        ).fetchone()
        return dict(updated)


def get_review_card_stats(language=None):
    lang = language or get_language()
    today = datetime.now().strftime("%Y-%m-%d")
    with get_db() as conn:
        total = conn.execute(
            "SELECT COUNT(*) c FROM review_cards WHERE language=?", (lang,)
        ).fetchone()["c"]
        due = conn.execute("""
            SELECT COUNT(*) c FROM review_cards
            WHERE language=? AND status IN ('pending', 'learning') AND next_review <= ?
        """, (lang, today)).fetchone()["c"]
        learning = conn.execute("""
            SELECT COUNT(*) c FROM review_cards
            WHERE language=? AND status IN ('pending', 'learning')
        """, (lang,)).fetchone()["c"]
        mastered = conn.execute(
            "SELECT COUNT(*) c FROM review_cards WHERE language=? AND status='mastered'",
            (lang,)
        ).fetchone()["c"]
    return {"total": total, "due": due, "learning": learning, "mastered": mastered}
