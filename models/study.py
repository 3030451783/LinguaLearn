# -*- coding: utf-8 -*-
"""学习日志与听力 / 写作 / 阅读记录统计"""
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


def log_study(minutes=0, new_words=0, review_words=0, correct_rate=0):
    """记录今日学习"""
    today = datetime.now().strftime("%Y-%m-%d")
    exam_level = get_current_level()
    
    with get_db() as conn:
        existing = conn.execute(
            "SELECT * FROM study_logs WHERE date=? AND exam_level=?",
            (today, exam_level)
        ).fetchone()
        
        if existing:
            conn.execute("""
                UPDATE study_logs 
                SET study_minutes=study_minutes+?,
                    new_words=new_words+?,
                    review_words=review_words+?,
                    correct_rate=?
                WHERE date=? AND exam_level=?
            """, (minutes, new_words, review_words, correct_rate, today, exam_level))
        else:
            conn.execute("""
                INSERT INTO study_logs 
                (date, study_minutes, new_words, review_words, correct_rate, exam_level)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (today, minutes, new_words, review_words, correct_rate, exam_level))


def get_study_history(days=30):
    """获取过去N天的学习记录"""
    exam_level = get_current_level()
    start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    
    with get_db() as conn:
        rows = conn.execute("""
            SELECT * FROM study_logs 
            WHERE date >= ? AND exam_level=?
            ORDER BY date ASC
        """, (start_date, exam_level)).fetchall()
        return [dict(r) for r in rows]


def get_streak():
    """获取连续打卡天数"""
    exam_level = get_current_level()
    
    with get_db() as conn:
        rows = conn.execute("""
            SELECT date FROM study_logs 
            WHERE exam_level=? AND study_minutes > 0
            ORDER BY date DESC
        """, (exam_level,)).fetchall()
        
        if not rows:
            return 0
        
        streak = 0
        check_date = datetime.now().date()
        
        for row in rows:
            row_date = datetime.strptime(row["date"], "%Y-%m-%d").date()
            if row_date == check_date:
                streak += 1
                check_date -= timedelta(days=1)
            elif row_date < check_date:
                break
        
        return streak


def save_listening_record(script_id, total_questions, correct_count, score, language=None):
    lang = language or get_language()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as conn:
        conn.execute("""
            INSERT INTO listening_records
            (script_id, total_questions, correct_count, score, language, date)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (script_id, total_questions, correct_count, score, lang, now))


def get_listening_stats(language=None):
    lang = language or get_language()
    with get_db() as conn:
        total = conn.execute("SELECT COUNT(*) c FROM listening_records WHERE language=?", (lang,)).fetchone()["c"]
        avg = conn.execute("SELECT AVG(score) a FROM listening_records WHERE language=?", (lang,)).fetchone()["a"]
        today_str = datetime.now().strftime("%Y-%m-%d")
        today = conn.execute(
            "SELECT COUNT(*) c FROM listening_records WHERE language=? AND date(date)=?", (lang, today_str)
        ).fetchone()["c"]
        return {"total": total, "avg": round(avg, 1) if avg else 0, "today": today}


def save_writing_record(topic, content, word_count, score, feedback="", language=None):
    lang = language or get_language()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as conn:
        cur = conn.execute("""
            INSERT INTO writing_records
            (topic, content, word_count, score, feedback, language, date)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (topic, content, word_count, int(score), feedback, lang, now))
        return cur.lastrowid


def get_writing_records(limit=10, language=None):
    lang = language or get_language()
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM writing_records WHERE language=? ORDER BY date DESC LIMIT ?", (lang, limit)
        ).fetchall()
        return [dict(r) for r in rows]


def save_reading_record(passage_id, title, words_read, reading_time,
                        questions_total=0, questions_correct=0, language=None):
    lang = language or get_language()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as conn:
        conn.execute("""
            INSERT INTO reading_records
            (passage_id, title, words_read, reading_time, questions_total, questions_correct, language, date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (passage_id, title, words_read, reading_time, questions_total, questions_correct, lang, now))


def get_reading_stats(language=None):
    lang = language or get_language()
    with get_db() as conn:
        total = conn.execute("SELECT COUNT(*) c FROM reading_records WHERE language=?", (lang,)).fetchone()["c"]
        words = conn.execute("SELECT COALESCE(SUM(words_read),0) w FROM reading_records WHERE language=?", (lang,)).fetchone()["w"]
        secs = conn.execute("SELECT COALESCE(SUM(reading_time),0) s FROM reading_records WHERE language=?", (lang,)).fetchone()["s"]
        q_total = conn.execute("SELECT COALESCE(SUM(questions_total),0) q FROM reading_records WHERE language=?", (lang,)).fetchone()["q"]
        q_ok = conn.execute("SELECT COALESCE(SUM(questions_correct),0) q FROM reading_records WHERE language=?", (lang,)).fetchone()["q"]
        speed = round(words / (secs / 60)) if secs > 0 else 0
        acc = round(q_ok / q_total * 100) if q_total > 0 else 0
        return {
            "total": total, "words": words, "speed": speed,
            "questions": q_total, "accuracy": acc,
        }
