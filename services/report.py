# -*- coding: utf-8 -*-
"""学习周报生成服务"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.database import get_db, get_language, get_current_level


def _start_date(days=7):
    return (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d")


def get_weekly_report(days=7):
    """汇总近 N 天学习数据（按当前语言）"""
    exam_level = get_current_level()
    language = get_language()
    start = _start_date(days)

    with get_db() as conn:
        # 学习日志（按天）
        logs = conn.execute("""
            SELECT date, study_minutes, new_words, review_words, correct_rate
            FROM study_logs
            WHERE date >= ? AND exam_level = ?
            ORDER BY date ASC
        """, (start, exam_level)).fetchall()
        logs = [dict(r) for r in logs]

        # 补齐 7 天
        daily = []
        today = datetime.now()
        for i in range(days - 1, -1, -1):
            d = (today - timedelta(days=i)).strftime("%Y-%m-%d")
            found = next((l for l in logs if l["date"] == d), None)
            daily.append({
                "date": d[5:],
                "minutes": found["study_minutes"] if found else 0,
                "words": (found["new_words"] or 0) + (found["review_words"] or 0) if found else 0,
            })

        total_minutes = sum(d["minutes"] for d in daily)
        total_words = sum(d["words"] for d in daily)
        active_days = sum(1 for d in daily if d["minutes"] > 0)

        # 口语
        speaking = conn.execute("""
            SELECT COUNT(*) cnt, COALESCE(AVG(score),0) avg, COALESCE(MAX(score),0) best
            FROM speaking_records WHERE date >= ? AND language = ?
        """, (start, language)).fetchone()

        # 听力
        listening = conn.execute("""
            SELECT COUNT(*) cnt, COALESCE(AVG(score),0) avg
            FROM listening_records WHERE date >= ? AND language = ?
        """, (start, language)).fetchone()

        # 阅读
        reading = conn.execute("""
            SELECT COUNT(*) cnt,
                   COALESCE(SUM(words_read),0) words,
                   COALESCE(SUM(reading_time),0) secs,
                   COALESCE(SUM(questions_total),0) q_total,
                   COALESCE(SUM(questions_correct),0) q_ok
            FROM reading_records WHERE date >= ? AND language = ?
        """, (start, language)).fetchone()

        # 写作
        writing = conn.execute("""
            SELECT COUNT(*) cnt, COALESCE(AVG(score),0) avg
            FROM writing_records WHERE date >= ? AND language = ?
        """, (start, language)).fetchone()

        # 口语高频错误
        error_rows = conn.execute("""
            SELECT original, corrected, type, explanation, count
            FROM speaking_errors
            WHERE language=? AND created_at >= ?
            ORDER BY count DESC, created_at DESC
            LIMIT 5
        """, (language, start)).fetchall()
        speaking_errors = [dict(r) for r in error_rows]

        # 错题
        wrong_new = conn.execute("""
            SELECT COUNT(*) cnt FROM wrong_questions
            WHERE created_at >= ? AND exam_level = ?
        """, (start, exam_level)).fetchone()["cnt"]
        wrong_mastered = conn.execute("""
            SELECT COUNT(*) cnt FROM wrong_questions
            WHERE mastered=1 AND exam_level = ?
        """, (exam_level,)).fetchone()["cnt"]

        # 词汇总进度
        total_words_bank = conn.execute(
            "SELECT COUNT(*) c FROM words WHERE exam_level=?", (exam_level,)
        ).fetchone()["c"]
        mastered_words = conn.execute("""
            SELECT COUNT(*) c FROM user_words uw
            JOIN words w ON w.id = uw.word_id
            WHERE w.exam_level=? AND uw.status='mastered'
        """, (exam_level,)).fetchone()["c"]

        # 连续打卡
        streak_rows = conn.execute("""
            SELECT date FROM study_logs
            WHERE exam_level=? AND study_minutes > 0 ORDER BY date DESC
        """, (exam_level,)).fetchall()
        streak = 0
        check = datetime.now().date()
        for r in streak_rows:
            rd = datetime.strptime(r["date"], "%Y-%m-%d").date()
            if rd == check:
                streak += 1
                check -= timedelta(days=1)
            elif rd < check:
                break

    read_speed = round(reading["words"] / (reading["secs"] / 60)) if reading["secs"] > 0 else 0
    read_acc = round(reading["q_ok"] / reading["q_total"] * 100) if reading["q_total"] > 0 else 0

    # ---------- 诊断与建议 ----------
    skills = [
        {"name": "词汇", "score": round(mastered_words / total_words_bank * 100) if total_words_bank else 0,
         "detail": f"{mastered_words}/{total_words_bank} 词已掌握"},
        {"name": "口语", "score": round(speaking["avg"]), "detail": f"{speaking['cnt']} 次练习"},
        {"name": "听力", "score": round(listening["avg"]), "detail": f"{listening['cnt']} 次练习"},
        {"name": "阅读", "score": read_acc, "detail": f"{reading['cnt']} 篇 · {read_speed} 词/分"},
        {"name": "写作", "score": round(writing["avg"]), "detail": f"{writing['cnt']} 篇"},
    ]

    suggestions = []
    if active_days < 4:
        suggestions.append(f"本周仅学习 {active_days} 天，建议至少保持 5 天，形成稳定节奏。")
    if total_minutes < 120:
        suggestions.append(f"本周累计 {total_minutes} 分钟，建议提升到 150 分钟以上。")
    if speaking["cnt"] == 0:
        suggestions.append("本周没有口语练习，建议每天跟读 3-5 句，提升语感。")
    if listening["cnt"] == 0:
        suggestions.append("本周没有听力练习，建议每天精听 1 段材料。")
    if reading["cnt"] == 0:
        suggestions.append("本周没有阅读练习，建议完成 2-3 篇精读。")
    if writing["cnt"] == 0:
        suggestions.append("本周没有写作练习，建议至少完成 1 篇作文。")
    if wrong_new > 0 and wrong_mastered < wrong_new:
        suggestions.append(f"本周新增 {wrong_new} 道错题，还有 {wrong_new - wrong_mastered} 道待攻克，建议集中复习。")

    weakest = min(skills, key=lambda s: s["score"]) if skills else None
    if weakest and weakest["score"] < 60:
        suggestions.append(f"当前最薄弱的是【{weakest['name']}】，建议优先分配时间。")

    if not suggestions:
        suggestions.append("本周表现均衡，保持当前节奏即可，可尝试挑战更高难度的题目。")

    if streak >= 7:
        level = "优秀"
    elif streak >= 4:
        level = "良好"
    elif streak >= 1:
        level = "起步"
    else:
        level = "待启动"

    return {
        "range": f"{start} ~ {datetime.now().strftime('%Y-%m-%d')}",
        "days": days,
        "daily": daily,
        "summary": {
            "total_minutes": total_minutes,
            "total_words": total_words,
            "active_days": active_days,
            "avg_minutes": round(total_minutes / days, 1),
            "streak": streak,
            "level": level,
        },
        "skills": skills,
        "modules": {
            "speaking": {"count": speaking["cnt"], "avg": round(speaking["avg"], 1), "best": speaking["best"]},
            "listening": {"count": listening["cnt"], "avg": round(listening["avg"], 1)},
            "reading": {"count": reading["cnt"], "words": reading["words"],
                        "speed": read_speed, "accuracy": read_acc},
            "writing": {"count": writing["cnt"], "avg": round(writing["avg"], 1)},
            "vocabulary": {"bank": total_words_bank, "mastered": mastered_words},
            "wrong": {"new": wrong_new, "mastered": wrong_mastered},
        },
        "suggestions": suggestions,
        "speaking_errors": speaking_errors,
    }
