# -*- coding: utf-8 -*-
"""每周 AI 学习教练

把近 7 天统计、能力分布、学习建议和口语高频错误交给本地模型，
生成一段可执行的周度复盘。结果由调用方按周缓存。
"""
import json

from models.database import (
    get_current_level,
    get_fsrs_stats,
    get_language,
    get_review_card_stats,
    get_top_speaking_errors,
)
from services.ai_explain import LANG_NAMES, _chat_json
from services.ai_writer import get_ai_config
from services.report import get_weekly_report


def normalize_coach(data):
    """统一教练报告结构"""
    def _lines(key, limit=4):
        items = data.get(key)
        if not isinstance(items, list):
            return []
        return [str(x).strip() for x in items if str(x).strip()][:limit]

    return {
        "headline": str(data.get("headline") or "").strip(),
        "insights": _lines("insights"),
        "next_week": _lines("next_week"),
        "daily_tip": str(data.get("daily_tip") or "").strip(),
    }


def generate_coach_report(days=7):
    """生成周度 AI 复盘，返回 (report, model, error)"""
    language = get_language()
    report = get_weekly_report(days)
    errors = get_top_speaking_errors(language, days=days, limit=6)
    lang_name = LANG_NAMES.get(language, "英语")

    snapshot = {
        "语言": lang_name,
        "等级": get_current_level(),
        "统计": report.get("summary"),
        "五项能力": report.get("skills"),
        "模块": report.get("modules"),
        "规则建议": report.get("suggestions"),
        "口语高频错误": errors,
        "FSRS复习调度": get_fsrs_stats(),
        "错误复盘卡": get_review_card_stats(language),
    }

    system = (
        f"你是一位资深的{lang_name}学习教练，面向中国学习者。"
        "你的建议必须具体、可执行、语气友好。只输出 JSON，不要输出任何解释性文字。"
    )
    user = f"""这是学习者近 {days} 天的学习数据：
{json.dumps(snapshot, ensure_ascii=False)}

请基于数据给出本周复盘和下周计划，JSON 结构：
{{
  "headline": "一句话总结本周状态（不超过 30 字）",
  "insights": ["3 条具体观察，引用数据，不要空话"],
  "next_week": ["3 条下周行动，具体到每天做什么"],
  "daily_tip": "今天就能执行的一条小建议"
}}
insights 和 next_week 各 3 条，中文。
注意：如果 FSRS复习调度 中 due 较高、avg_stability 偏低或 lapses 较多，
下周计划要优先安排复习；如果 错误复盘卡 中 due 大于 0，提醒先清空错误卡再学新内容。"""

    data, error = _chat_json(system, user, timeout=150, max_tokens=1000)
    if error:
        return None, "", error
    return normalize_coach(data), get_ai_config().get("model", ""), None
