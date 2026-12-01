# -*- coding: utf-8 -*-
"""记忆保持率与复习预测"""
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


RETENTION_BUCKETS = (
    (0, 1, "0-1 天"),
    (2, 3, "2-3 天"),
    (4, 7, "4-7 天"),
    (8, 14, "8-14 天"),
    (15, 30, "15-30 天"),
    (31, None, "30 天+"),
)


def _retention_bucket(interval_days):
    days = max(0, int(interval_days or 0))
    for _, high, label in RETENTION_BUCKETS:
        if high is None or days <= high:
            return label
    return RETENTION_BUCKETS[-1][2]


def _retention_suggestion(buckets, total, retention):
    if total < 10:
        return "样本还少，继续完成每日复习，数据会更可靠。"
    weak = [b for b in buckets if b["count"] >= 5 and b["retention"] < 75]
    if weak:
        item = min(weak, key=lambda x: x["retention"])
        return (f"{item['label']}间隔的保持率只有 {item['retention']}%，"
                "建议缩短复习间隔，或增加该区间单词的专项练习。")
    if retention >= 90:
        return "整体保持率很好，可以适当延长复习间隔，把时间留给新词。"
    if retention >= 80:
        return "保持率良好，维持当前节奏即可。"
    return "保持率偏低，建议减少每日新词量，优先保证复习完成度。"


def get_retention_stats(days=30, language=None):
    """按复习间隔分桶统计真实保持率"""
    lang = language or get_language()
    days = max(1, min(365, int(days)))
    start = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

    buckets = {
        label: {"label": label, "count": 0, "success": 0, "fuzzy": 0, "fail": 0}
        for _, _, label in RETENTION_BUCKETS
    }
    total = success = fuzzy = fail = 0

    with get_db() as conn:
        rows = conn.execute("""
            SELECT interval_days, rating FROM review_logs
            WHERE language=? AND reviewed_at >= ? AND is_first=0
              AND COALESCE(source, 'vocab')='vocab'
              AND COALESCE(learning_step, 0) NOT IN (1, 2, 3)
        """, (lang, start)).fetchall()

    for row in rows:
        rating = int(row["rating"] or 0)
        item = buckets[_retention_bucket(row["interval_days"])]
        item["count"] += 1
        total += 1
        if rating >= 3:
            success += 1
            item["success"] += 1
        elif rating == 2:
            fuzzy += 1
            item["fuzzy"] += 1
        else:
            fail += 1
            item["fail"] += 1

    result = []
    for _, _, label in RETENTION_BUCKETS:
        item = buckets[label]
        item["retention"] = (
            round(item["success"] / item["count"] * 100, 1) if item["count"] else 0
        )
        result.append(item)

    retention = round(success / total * 100, 1) if total else 0
    return {
        "days": days,
        "total": total,
        "success": success,
        "fuzzy": fuzzy,
        "fail": fail,
        "retention": retention,
        "buckets": result,
        "suggestion": _retention_suggestion(result, total, retention),
    }


def get_review_forecast(days=7):
    """未来 N 天复习量预测（FSRS 单词 + 错误复习卡）

    逾期任务统一计入今天，并单独返回逾期数量，方便提前平衡学习量。
    """
    language, clause, params = _word_scope()
    days = max(1, min(14, int(days)))
    today = datetime.now().date()
    start = today.isoformat()
    end = (today + timedelta(days=days - 1)).isoformat()

    word_counts, card_counts = {}, {}
    overdue_words = overdue_cards = 0

    with get_db() as conn:
        rows = conn.execute(f"""
            SELECT uw.next_review AS d, COUNT(*) AS c
            FROM user_words uw
            JOIN words w ON w.id = uw.word_id
            WHERE {clause} AND uw.status != 'new'
              AND uw.next_review IS NOT NULL AND uw.next_review <= ?
            GROUP BY uw.next_review
        """, params + [end]).fetchall()
        for row in rows:
            key = str(row["d"])[:10]
            if key < start:
                overdue_words += row["c"]
            else:
                word_counts[key] = word_counts.get(key, 0) + row["c"]

        rows = conn.execute("""
            SELECT next_review AS d, COUNT(*) AS c
            FROM review_cards
            WHERE language=? AND status IN ('pending', 'learning')
              AND next_review IS NOT NULL AND next_review <= ?
            GROUP BY next_review
        """, (language, end)).fetchall()
        for row in rows:
            key = str(row["d"])[:10]
            if key < start:
                overdue_cards += row["c"]
            else:
                card_counts[key] = card_counts.get(key, 0) + row["c"]

    weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    result = []
    for i in range(days):
        day = today + timedelta(days=i)
        key = day.isoformat()
        label = "今天" if i == 0 else ("明天" if i == 1 else weekdays[day.weekday()])
        words = word_counts.get(key, 0) + (overdue_words if i == 0 else 0)
        cards = card_counts.get(key, 0) + (overdue_cards if i == 0 else 0)
        result.append({
            "date": key,
            "label": label,
            "words": words,
            "cards": cards,
            "total": words + cards,
        })

    max_total = max((item["total"] for item in result), default=0)
    for item in result:
        item["word_pct"] = max(6, round(item["words"] / max_total * 100)) if item["words"] and max_total else 0
        item["card_pct"] = max(6, round(item["cards"] / max_total * 100)) if item["cards"] and max_total else 0

    return {
        "days": result,
        "overdue": {"words": overdue_words, "cards": overdue_cards},
        "total": sum(item["total"] for item in result),
        "max_total": max_total,
    }
