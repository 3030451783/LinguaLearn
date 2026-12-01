# -*- coding: utf-8 -*-
"""口语记录、错误累计与场景对话"""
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
from models.cards import _upsert_review_card


def save_speaking_record(sentence, user_text, score, category="", difficulty="", language=None):
    lang = language or get_language()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as conn:
        cur = conn.execute("""
            INSERT INTO speaking_records
            (sentence, user_text, score, category, difficulty, language, date)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (sentence, user_text, int(score), category, difficulty, lang, now))
        return cur.lastrowid


def get_speaking_stats(language=None):
    """口语练习统计（按语言）"""
    lang = language or get_language()
    with get_db() as conn:
        total = conn.execute("SELECT COUNT(*) c FROM speaking_records WHERE language=?", (lang,)).fetchone()["c"]
        avg = conn.execute("SELECT AVG(score) a FROM speaking_records WHERE language=?", (lang,)).fetchone()["a"]
        best = conn.execute("SELECT MAX(score) b FROM speaking_records WHERE language=?", (lang,)).fetchone()["b"]
        today_str = datetime.now().strftime("%Y-%m-%d")
        today = conn.execute(
            "SELECT COUNT(*) c FROM speaking_records WHERE language=? AND date(date)=?", (lang, today_str)
        ).fetchone()["c"]
        rows = conn.execute("""
            SELECT date(date) d, ROUND(AVG(score),1) avg_score, COUNT(*) cnt
            FROM speaking_records WHERE language=?
            GROUP BY date(date) ORDER BY d DESC LIMIT 7
        """, (lang,)).fetchall()
        trend = [dict(r) for r in reversed(rows)]
        weak = conn.execute("""
            SELECT sentence, ROUND(AVG(score),1) avg_score, COUNT(*) cnt
            FROM speaking_records WHERE language=? GROUP BY sentence
            ORDER BY avg_score ASC LIMIT 3
        """, (lang,)).fetchall()
        return {
            "total": total,
            "avg": round(avg, 1) if avg else 0,
            "best": best or 0,
            "today": today,
            "trend": trend,
            "weak": [dict(r) for r in weak],
        }


def save_speaking_errors(language, user_text, errors, source="chat", card_source="speaking"):
    """写入口语错误，同一错误累计出现次数；返回写入条数"""
    saved = 0
    with get_db() as conn:
        for e in (errors or [])[:8]:
            original = (e.get("original") or "").strip()
            corrected = (e.get("corrected") or "").strip()
            if not original or not corrected or original == corrected:
                continue
            explanation = (e.get("explanation") or "").strip()
            created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute("""
                INSERT INTO speaking_errors
                (language, user_text, original, corrected, type, explanation, source, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(language, original, corrected) DO UPDATE SET
                    count = count + 1,
                    created_at = excluded.created_at,
                    explanation = excluded.explanation
            """, (
                language, user_text[:500], original[:300], corrected[:300],
                (e.get("type") or "")[:20], explanation[:300], source, created_at,
            ))
            # 同一错误自动生成复习卡，次日进入错误复盘队列
            _upsert_review_card(
                conn, language, card_source, original, corrected,
                explanation, user_text[:120],
            )
            saved += 1
    return saved


def get_top_speaking_errors(language=None, days=7, limit=5):
    """近 N 天高频口语错误"""
    lang = language or get_language()
    start = (datetime.now() - timedelta(days=max(1, days) - 1)).strftime("%Y-%m-%d")
    with get_db() as conn:
        rows = conn.execute("""
            SELECT original, corrected, type, explanation, count
            FROM speaking_errors
            WHERE language=? AND created_at >= ?
            ORDER BY count DESC, created_at DESC
            LIMIT ?
        """, (lang, start, limit)).fetchall()
        return [dict(r) for r in rows]


DIALOGUE_SESSION_LIMIT = 50


def create_dialogue_session(language, scenario, level, messages):
    """创建对话会话，返回 session_id（每种语言只保留最近 50 个会话）"""
    with get_db() as conn:
        cur = conn.execute("""
            INSERT INTO dialogue_sessions (language, scenario, level, messages)
            VALUES (?, ?, ?, ?)
        """, (language, scenario, level,
              json.dumps(messages or [], ensure_ascii=False)))
        conn.execute("""
            DELETE FROM dialogue_sessions
            WHERE language=? AND id NOT IN (
                SELECT id FROM dialogue_sessions
                WHERE language=? ORDER BY id DESC LIMIT ?
            )
        """, (language, language, DIALOGUE_SESSION_LIMIT))
        return cur.lastrowid


def get_dialogue_session(session_id):
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM dialogue_sessions WHERE id=?", (session_id,)
        ).fetchone()
    if not row:
        return None
    data = dict(row)
    try:
        data["messages"] = json.loads(data.get("messages") or "[]")
    except (TypeError, ValueError):
        data["messages"] = []
    return data


def update_dialogue_session(session_id, messages):
    with get_db() as conn:
        conn.execute("""
            UPDATE dialogue_sessions
            SET messages=?, updated_at=datetime('now')
            WHERE id=?
        """, (json.dumps(messages or [], ensure_ascii=False), session_id))


def list_dialogue_sessions(language=None, limit=10):
    lang = language or get_language()
    with get_db() as conn:
        rows = conn.execute("""
            SELECT id, scenario, level, created_at, updated_at
            FROM dialogue_sessions WHERE language=?
            ORDER BY id DESC LIMIT ?
        """, (lang, limit)).fetchall()
        return [dict(r) for r in rows]
