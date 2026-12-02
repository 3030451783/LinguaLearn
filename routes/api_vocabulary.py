# -*- coding: utf-8 -*-
"""单词 / 词典 / 语言与级别切换相关接口"""
import json
import re

from flask import Blueprint, jsonify, request

from config import LANGUAGES
from models.database import (
    count_custom_words,
    get_checkin_month,
    get_checkin_stats,
    get_current_level,
    get_due_review_cards,
    get_language,
    get_leech_words,
    get_retention_stats,
    get_review_card_stats,
    get_review_queue_status,
    get_streak,
    get_study_history,
    get_word_stats,
    import_custom_words,
    log_study,
    mark_word_known,
    mark_word_mastered,
    pause_word,
    reset_word_schedule,
    review_error_card,
    search_dict,
    set_setting,
)

from .common import daily_plan

bp = Blueprint("api_vocabulary", __name__)


def _parse_word_id(data):
    try:
        word_id = int((data or {}).get("word_id"))
    except (TypeError, ValueError):
        return None
    return word_id if word_id > 0 else None


def _parse_minutes(data, default):
    try:
        minutes = int((data or {}).get("minutes", default))
    except (TypeError, ValueError):
        return None
    return minutes if 0 <= minutes <= 60 else None


@bp.route("/api/mark_word", methods=["POST"])
def api_mark_word():
    """标记单词认识/模糊/不认识"""
    data = request.json or {}
    word_id = _parse_word_id(data)
    if not word_id:
        return jsonify({"success": False, "error": "word_id 无效"}), 400
    known = bool(data.get("known", True))
    fuzzy = bool(data.get("fuzzy", False))
    review_minutes = _parse_minutes(data, 1)
    if review_minutes is None:
        return jsonify({"success": False, "error": "minutes 无效"}), 400

    info = mark_word_known(word_id, known, fuzzy=fuzzy)
    if info is None:
        return jsonify({"success": False, "error": "单词不存在"}), 404
    log_study(minutes=review_minutes, review_words=1,
              correct_rate=0.5 if fuzzy else (1.0 if known else 0.0))

    return jsonify({"success": True, **info})


@bp.route("/api/mark_new_word", methods=["POST"])
def api_mark_new_word():
    """标记新单词"""
    data = request.json or {}
    word_id = _parse_word_id(data)
    if not word_id:
        return jsonify({"success": False, "error": "word_id 无效"}), 400
    known = bool(data.get("known", False))  # 新单词默认不认识
    fuzzy = bool(data.get("fuzzy", False))
    minutes = _parse_minutes(data, 2)
    if minutes is None:
        return jsonify({"success": False, "error": "minutes 无效"}), 400

    info = mark_word_known(word_id, known, fuzzy=fuzzy)
    if info is None:
        return jsonify({"success": False, "error": "单词不存在"}), 404
    log_study(minutes=minutes, new_words=1,
              correct_rate=0.5 if fuzzy else (1.0 if known else 0.0))

    return jsonify({"success": True, **info})


@bp.route("/api/word/master", methods=["POST"])
def api_word_master():
    """标记为熟识，不再进入复习"""
    data = request.json or {}
    word_id = _parse_word_id(data)
    if not word_id:
        return jsonify({"success": False, "error": "缺少 word_id"}), 400
    minutes = _parse_minutes(data, 2)
    if minutes is None:
        return jsonify({"success": False, "error": "minutes 无效"}), 400
    if not mark_word_mastered(word_id):
        return jsonify({"success": False, "error": "单词不存在"}), 404

    if data.get("mode") == "new":
        log_study(minutes=minutes, new_words=1, correct_rate=1.0)
    else:
        log_study(minutes=minutes, review_words=1, correct_rate=1.0)
    return jsonify({"success": True})


@bp.route("/api/word/definition")
def api_word_definition():
    """获取单词英文注释（首次调用由 AI 生成并缓存）"""
    try:
        word_id = int(request.args.get("word_id"))
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "word_id 无效"}), 400

    from services.word_definition import ensure_definition

    refresh = request.args.get("refresh") == "1"
    definition = ensure_definition(word_id, force=refresh)
    return jsonify({
        "success": True,
        "word_id": word_id,
        "definition": definition,
    })


@bp.route("/api/word/definitions")
def api_word_definitions():
    """批量获取英文注释（拼写模式预取，单次最多 8 个）"""
    ids = []
    for part in (request.args.get("ids") or "").split(","):
        part = part.strip()
        if part.isdigit():
            ids.append(int(part))
        if len(ids) >= 8:
            break

    from services.word_definition import ensure_definition

    definitions = {str(wid): ensure_definition(wid) for wid in ids}
    return jsonify({"success": True, "definitions": definitions})


@bp.route("/api/word/example")
def api_word_example():
    """获取单词例句（首次调用由 AI 生成并缓存）"""
    try:
        word_id = int(request.args.get("word_id"))
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "word_id 无效"}), 400

    from services.word_example import ensure_example

    refresh = request.args.get("refresh") == "1"
    example, example_cn = ensure_example(word_id, force=refresh)
    return jsonify({
        "success": True,
        "word_id": word_id,
        "example": example,
        "example_cn": example_cn,
    })


@bp.route("/api/examples/status")
def api_examples_status():
    """例句覆盖率（按去重单词统计当前语言）"""
    from services.word_example import example_coverage

    return jsonify({"success": True, **example_coverage()})


@bp.route("/api/examples/backfill", methods=["POST"])
def api_examples_backfill():
    """批量补全例句：每次处理少量单词，供设置页循环调用"""
    from services.word_example import backfill_examples

    data = request.json or {}
    try:
        limit = int(data.get("limit", 5))
    except (TypeError, ValueError):
        limit = 5
    try:
        result = backfill_examples(limit)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500
    return jsonify({"success": True, **result})


@bp.route("/api/checkin")
def api_checkin():
    """打卡日历：按月返回打卡日与打卡时间；不传年月默认当月"""
    return jsonify({
        "success": True,
        "month": get_checkin_month(request.args.get("year"), request.args.get("month")),
        "stats": get_checkin_stats(),
    })


@bp.route("/api/daily_plan", methods=["POST"])
def api_daily_plan():
    """调整每日新词 / 复习目标"""
    data = request.json or {}
    updated = {}

    if "daily_new" in data:
        try:
            daily_new = int(data["daily_new"])
        except (TypeError, ValueError):
            return jsonify({"success": False, "error": "无效的新词数量"}), 400
        daily_new = max(5, min(200, daily_new))
        set_setting("daily_new", daily_new)
        updated["daily_new"] = daily_new

    if "daily_review" in data:
        try:
            daily_review = int(data["daily_review"])
        except (TypeError, ValueError):
            return jsonify({"success": False, "error": "无效的复习数量"}), 400
        daily_review = max(10, min(500, daily_review))
        set_setting("daily_review", daily_review)
        updated["daily_review"] = daily_review

    if not updated:
        return jsonify({"success": False, "error": "没有需要更新的目标"}), 400

    current_new, current_review = daily_plan()
    return jsonify({
        "success": True,
        "daily_new": updated.get("daily_new", current_new),
        "daily_review": updated.get("daily_review", current_review),
    })


@bp.route("/api/stats")
def api_stats():
    """获取学习统计"""
    return jsonify({
        "stats": get_word_stats(),
        "streak": get_streak(),
        "history": get_study_history(7),
    })


@bp.route("/api/switch_exam/<level>")
def api_switch_exam(level):
    """切换当前语言的考试级别"""
    language = get_language()
    if level in LANGUAGES[language]["levels"]:
        set_setting(f"exam_level_{language}", level)
        return jsonify({"success": True, "level": level, "language": language})
    return jsonify({"success": False, "error": "级别与当前语言不匹配"}), 400


@bp.route("/api/switch_language/<lang>", methods=["GET", "POST"])
def api_switch_language(lang):
    """切换学习语言（英语 / 日语）"""
    if lang not in LANGUAGES:
        return jsonify({"success": False, "error": "不支持的语言"}), 400
    set_setting("language", lang)
    return jsonify({
        "success": True,
        "language": lang,
        "exam_level": get_current_level(lang),
    })


# ---------- 错误驱动复习卡 ----------

@bp.route("/api/review/next_due")
def api_review_next_due():
    """当前到期数量与下一个学习步时间，用于完成页倒计时"""
    return jsonify(get_review_queue_status())


@bp.route("/api/review/cards")
def api_review_cards():
    """今日到期的口语 / 写作错误复习卡"""
    try:
        limit = max(1, min(50, int(request.args.get("limit", 20))))
    except (TypeError, ValueError):
        limit = 20
    return jsonify({
        "items": get_due_review_cards(limit=limit),
        "stats": get_review_card_stats(),
    })


@bp.route("/api/review/card", methods=["POST"])
def api_review_card():
    """作答错误复习卡；连续答对 3 次退出队列"""
    data = request.json or {}
    try:
        card_id = int(data.get("card_id"))
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "card_id 无效"}), 400

    card = review_error_card(card_id, bool(data.get("correct")))
    if not card:
        return jsonify({"success": False, "error": "复习卡不存在"}), 404
    return jsonify({
        "success": True,
        "card": card,
        "stats": get_review_card_stats(),
    })


# ---------- 顽固词专项 ----------

@bp.route("/api/leeches")
def api_leeches():
    """反复遗忘 / 答错的词列表"""
    try:
        limit = max(1, min(100, int(request.args.get("limit", 30))))
    except (TypeError, ValueError):
        limit = 30
    items = get_leech_words(limit=limit)
    return jsonify({"items": items, "count": len(items)})


def _leech_word_id():
    data = request.json or {}
    try:
        return int(data.get("word_id"))
    except (TypeError, ValueError):
        return None


@bp.route("/api/leeches/reset", methods=["POST"])
def api_leech_reset():
    """重置顽固词排期，回到今天的学习队列"""
    word_id = _leech_word_id()
    if not word_id:
        return jsonify({"success": False, "error": "word_id 无效"}), 400
    if not reset_word_schedule(word_id):
        return jsonify({"success": False, "error": "该词不在学习记录中"}), 404
    return jsonify({"success": True})


@bp.route("/api/leeches/pause", methods=["POST"])
def api_leech_pause():
    """暂时搁置顽固词"""
    word_id = _leech_word_id()
    if not word_id:
        return jsonify({"success": False, "error": "word_id 无效"}), 400
    if not pause_word(word_id):
        return jsonify({"success": False, "error": "该词不在学习记录中"}), 404
    return jsonify({"success": True})


@bp.route("/api/leeches/master", methods=["POST"])
def api_leech_master():
    """把顽固词标记为已掌握"""
    word_id = _leech_word_id()
    if not word_id:
        return jsonify({"success": False, "error": "word_id 无效"}), 400
    if not mark_word_mastered(word_id):
        return jsonify({"success": False, "error": "单词不存在"}), 404
    return jsonify({"success": True})


# ---------- 真实记忆保持率 ----------

@bp.route("/api/review/retention")
def api_review_retention():
    try:
        days = max(1, min(365, int(request.args.get("days", 30))))
    except (TypeError, ValueError):
        days = 30
    return jsonify(get_retention_stats(days))


# ---------- 词典 ----------

@bp.route("/api/dict/search")
def api_dict_search():
    """本地词库搜索"""
    q = request.args.get("q", "").strip()
    results = search_dict(q, 60)
    return jsonify({"count": len(results), "results": results})


# ---------- 自定义词库 ----------

@bp.route("/api/words/custom/count")
def api_custom_word_count():
    return jsonify({"count": count_custom_words("custom")})


@bp.route("/api/words/import", methods=["POST"])
def api_words_import():
    """导入自定义词库（JSON 数组 / CSV / 纯文本 每行 word,meaning）"""
    data = request.json or {}
    raw = data.get("content", "")
    fmt = data.get("format", "auto")

    items = []

    # 1) 尝试 JSON
    if fmt in ("auto", "json"):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                items = [p for p in parsed if isinstance(p, dict)]
        except Exception:
            pass

    # 2) 按行解析（CSV / 文本）
    if not items:
        lines = [ln for ln in raw.splitlines() if ln.strip()]
        for idx, line in enumerate(lines):
            if idx == 0 and re.search(r"word\s*[,，\t]", line, re.IGNORECASE):
                continue  # 跳过表头
            parts = re.split(r"[,，\t]", line, maxsplit=5)
            parts = [p.strip() for p in parts]
            if len(parts) < 2:
                continue
            item = {"word": parts[0], "meaning": parts[1]}
            if len(parts) > 2:
                item["phonetic"] = parts[2]
            if len(parts) > 3:
                item["pos"] = parts[3]
            if len(parts) > 4:
                item["example"] = parts[4]
            if len(parts) > 5:
                item["example_cn"] = parts[5]
            items.append(item)

    if not items:
        return jsonify({
            "success": False,
            "error": "未解析到有效词条。支持格式：每行 word,meaning[,phonetic,pos,example]",
        }), 400

    added, skipped = import_custom_words(items, "custom")
    return jsonify({
        "success": True,
        "added": added,
        "skipped": skipped,
        "total": count_custom_words("custom"),
    })
