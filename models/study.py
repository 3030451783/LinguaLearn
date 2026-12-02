# -*- coding: utf-8 -*-
"""学习日志与听力 / 写作 / 阅读记录统计"""
from calendar import Calendar
from datetime import datetime, timedelta

from models.db_core import (
    get_current_level,
    get_db,
    get_language,
)


def log_study(minutes=0, new_words=0, review_words=0, correct_rate=0):
    """记录今日学习（同时记录当天首次 / 最近一次打卡时间）"""
    today = datetime.now().strftime("%Y-%m-%d")
    now_text = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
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
                    correct_rate=?,
                    first_at=COALESCE(first_at, ?),
                    last_at=?
                WHERE date=? AND exam_level=?
            """, (minutes, new_words, review_words, correct_rate,
                  now_text, now_text, today, exam_level))
        else:
            conn.execute("""
                INSERT INTO study_logs
                (date, study_minutes, new_words, review_words, correct_rate,
                 exam_level, first_at, last_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (today, minutes, new_words, review_words, correct_rate,
                  exam_level, now_text, now_text))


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


def _checked_dates():
    """所有打卡日期（跨级别 / 语言，按升序去重）"""
    with get_db() as conn:
        rows = conn.execute("""
            SELECT DISTINCT date FROM study_logs
            WHERE study_minutes > 0 AND date IS NOT NULL
            ORDER BY date ASC
        """).fetchall()
    return [r["date"] for r in rows]


def _parse_dates(dates):
    parsed = []
    for value in dates:
        try:
            parsed.append(datetime.strptime(str(value)[:10], "%Y-%m-%d").date())
        except (TypeError, ValueError):
            continue
    return sorted(set(parsed))


def _streak_from_dates(parsed):
    """返回 (当前连续天数, 最长连续天数)"""
    if not parsed:
        return 0, 0
    longest = 1
    run = 1
    for i in range(1, len(parsed)):
        if parsed[i] - parsed[i - 1] == timedelta(days=1):
            run += 1
            longest = max(longest, run)
        else:
            run = 1
    date_set = set(parsed)
    current = 0
    check = datetime.now().date()
    while check in date_set:
        current += 1
        check -= timedelta(days=1)
    return current, longest


def get_streak():
    """获取连续打卡天数（跨级别 / 语言，今天未打卡则为 0）"""
    current, _ = _streak_from_dates(_parse_dates(_checked_dates()))
    return current


def get_checkin_stats():
    """打卡汇总：当前连续、最长连续、累计打卡天数、累计学习分钟"""
    parsed = _parse_dates(_checked_dates())
    current, longest = _streak_from_dates(parsed)
    with get_db() as conn:
        minutes = conn.execute(
            "SELECT COALESCE(SUM(study_minutes), 0) m FROM study_logs"
        ).fetchone()["m"]
    return {
        "current_streak": current,
        "longest_streak": longest,
        "total_days": len(parsed),
        "total_minutes": int(minutes or 0),
    }


def get_checkin_month(year=None, month=None):
    """打卡日历：返回某年某月的周结构，含每天是否打卡与打卡时间"""
    today = datetime.now().date()
    try:
        year = int(year) if year is not None else today.year
        month = int(month) if month is not None else today.month
    except (TypeError, ValueError):
        year, month = today.year, today.month
    if not (1 <= month <= 12):
        year, month = today.year, today.month

    first = datetime(year, month, 1).date()
    next_first = (datetime(year + 1, 1, 1) if month == 12
                  else datetime(year, month + 1, 1)).date()
    start = first.strftime("%Y-%m-%d")
    end = (next_first - timedelta(days=1)).strftime("%Y-%m-%d")

    with get_db() as conn:
        rows = conn.execute("""
            SELECT date,
                   COALESCE(SUM(study_minutes), 0) minutes,
                   COALESCE(SUM(new_words), 0) new_words,
                   COALESCE(SUM(review_words), 0) review_words,
                   MIN(first_at) first_at,
                   MAX(last_at) last_at
            FROM study_logs
            WHERE date >= ? AND date <= ? AND study_minutes > 0
            GROUP BY date
        """, (start, end)).fetchall()
    by_date = {r["date"]: dict(r) for r in rows}

    weeks = []
    checked_days = 0
    total_minutes = 0
    for week in Calendar(firstweekday=0).monthdatescalendar(year, month):
        cells = []
        for day in week:
            if day.month != month:
                cells.append(None)
                continue
            key = day.strftime("%Y-%m-%d")
            info = by_date.get(key)
            checked = bool(info)
            minutes = int(info["minutes"] or 0) if info else 0
            if checked:
                checked_days += 1
                total_minutes += minutes
            cells.append({
                "day": day.day,
                "date": key,
                "checked": checked,
                "minutes": minutes,
                "new_words": int(info["new_words"] or 0) if info else 0,
                "review_words": int(info["review_words"] or 0) if info else 0,
                "first_at": info["first_at"] if info else None,
                "last_at": info["last_at"] if info else None,
                "is_today": day == today,
                "is_future": day > today,
            })
        weeks.append(cells)

    return {
        "year": year,
        "month": month,
        "label": f"{year}年{month}月",
        "weekdays": ["一", "二", "三", "四", "五", "六", "日"],
        "weeks": weeks,
        "checked_days": checked_days,
        "total_minutes": total_minutes,
    }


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
