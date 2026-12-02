# -*- coding: utf-8 -*-
"""AI 讲解 / 每周学习教练接口"""
import json
from datetime import datetime

from flask import Blueprint, jsonify, request

from models.database import (
    delete_ai_content,
    delete_all_ai_content,
    get_ai_content,
    get_ai_content_stats,
    get_cached_coach_report,
    get_cached_explanation,
    get_current_level,
    get_db,
    get_language,
    list_ai_content,
    save_ai_content,
    save_coach_report,
    save_explanation,
    set_ai_content_feedback,
)

from .common import runtime_logger

bp = Blueprint("api_ai", __name__)


def _ai_ready():
    """本地 Ollama 未填 Key 也可用"""
    from services import ai_runtime
    from services.ai_writer import get_ai_config
    cfg = get_ai_config()
    return bool(cfg.get("api_key")) or ai_runtime.is_local_ollama()


@bp.route("/api/ai/explain", methods=["POST"])
def api_ai_explain():
    """单词 / 错题 AI 讲解（按对象缓存，避免重复推理）"""
    from services.ai_explain import explain_word, explain_wrong

    if not _ai_ready():
        return jsonify({"success": False, "error": "未配置 AI 服务"}), 400

    data = request.json or {}
    kind = data.get("kind")
    language = get_language()

    if kind == "word":
        try:
            word_id = int(data.get("word_id"))
        except (TypeError, ValueError):
            return jsonify({"success": False, "error": "word_id 无效"}), 400

        with get_db() as conn:
            row = conn.execute("SELECT * FROM words WHERE id=?", (word_id,)).fetchone()
        if not row:
            return jsonify({"success": False, "error": "单词不存在"}), 404

        cache_key = f"word:{language}:{word_id}"
        explain = lambda: explain_word(dict(row), language)
    elif kind == "wrong":
        try:
            wrong_id = int(data.get("wrong_id"))
        except (TypeError, ValueError):
            return jsonify({"success": False, "error": "wrong_id 无效"}), 400

        with get_db() as conn:
            row = conn.execute("SELECT * FROM wrong_questions WHERE id=?", (wrong_id,)).fetchone()
        if not row:
            return jsonify({"success": False, "error": "错题不存在"}), 404

        cache_key = f"wrong:{wrong_id}"
        explain = lambda: explain_wrong(dict(row), language)
    else:
        return jsonify({"success": False, "error": "kind 无效"}), 400

    cached = get_cached_explanation(cache_key)
    if cached:
        try:
            content = json.loads(cached["content"])
        except (TypeError, ValueError):
            content = None
        if content:
            return jsonify({
                "success": True, "cached": True,
                "explanation": content, "model": cached.get("model", ""),
            })

    result, error = explain()
    if error:
        return jsonify({"success": False, "error": error}), 502

    from services.ai_writer import get_ai_config
    model = get_ai_config().get("model", "")
    save_explanation(cache_key, kind, json.dumps(result, ensure_ascii=False), model)
    return jsonify({
        "success": True, "cached": False,
        "explanation": result, "model": model,
    })


@bp.route("/api/ai/leech", methods=["POST"])
def api_ai_leech():
    """顽固词 AI 记忆法（按单词缓存）"""
    from services.ai_explain import explain_leech

    if not _ai_ready():
        return jsonify({"success": False, "error": "未配置 AI 服务"}), 400

    data = request.json or {}
    try:
        word_id = int(data.get("word_id"))
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "word_id 无效"}), 400

    language = get_language()
    with get_db() as conn:
        row = conn.execute("SELECT * FROM words WHERE id=?", (word_id,)).fetchone()
        uw = conn.execute(
            "SELECT lapses, wrong_count FROM user_words WHERE word_id=?",
            (word_id,)
        ).fetchone()
    if not row:
        return jsonify({"success": False, "error": "单词不存在"}), 404

    cache_key = f"leech:{language}:{word_id}"
    cached = get_cached_explanation(cache_key)
    if cached:
        try:
            content = json.loads(cached["content"])
        except (TypeError, ValueError):
            content = None
        if content:
            return jsonify({
                "success": True, "cached": True,
                "explanation": content, "model": cached.get("model", ""),
            })

    result, error = explain_leech(
        dict(row), language,
        lapses=(uw["lapses"] if uw else 0) or 0,
        wrong_count=(uw["wrong_count"] if uw else 0) or 0,
    )
    if error:
        return jsonify({"success": False, "error": error}), 502

    from services.ai_writer import get_ai_config
    model = get_ai_config().get("model", "")
    save_explanation(cache_key, "leech", json.dumps(result, ensure_ascii=False), model)
    return jsonify({
        "success": True, "cached": False,
        "explanation": result, "model": model,
    })


@bp.route("/api/ai/content/generate", methods=["POST"])
def api_ai_content_generate():
    """按当前语言与级别生成阅读 / 听力材料并存库缓存"""
    from services.ai_content import (
        generate_listening,
        generate_reading,
        level_info,
    )

    if not _ai_ready():
        return jsonify({"success": False, "error": "未配置 AI 服务"}), 400

    data = request.json or {}
    kind = data.get("kind")
    if kind not in ("reading", "listening"):
        return jsonify({"success": False, "error": "kind 无效"}), 400

    language = get_language()
    exam_level = get_current_level(language)
    generator = generate_reading if kind == "reading" else generate_listening

    payload, model, error = generator(language, exam_level)
    if error:
        runtime_logger.warning("AI 内容生成失败(%s): %s", kind, error)
        return jsonify({"success": False, "error": error}), 502

    content_id = save_ai_content(kind, language, exam_level, payload, model)
    payload["id"] = f"ai:{content_id}"
    payload["exam_level"] = exam_level
    payload["level"] = level_info(exam_level)[2]
    payload["model"] = model
    return jsonify({"success": True, "item": payload})


@bp.route("/api/ai/content/list")
def api_ai_content_list():
    """当前语言 / 级别下已生成的 AI 材料"""
    from services.ai_content import level_info

    kind = request.args.get("kind", "reading")
    if kind not in ("reading", "listening"):
        return jsonify({"success": False, "error": "kind 无效"}), 400

    language = get_language()
    exam_level = get_current_level(language)
    items = list_ai_content(kind, language, exam_level)
    tag = level_info(exam_level)[2]
    for item in items:
        item["id"] = f"ai:{item['id']}"
        item["level"] = tag
        item["ai"] = True
    return jsonify({"items": items})


@bp.route("/api/ai/content/stats")
def api_ai_content_stats():
    """当前语言 / 级别下 AI 内容的使用统计"""
    from services.ai_content import adaptation_for, level_info

    language = get_language()
    exam_level = get_current_level(language)
    stats = get_ai_content_stats(language, exam_level)
    for kind in ("reading", "listening"):
        rec = adaptation_for(language, exam_level, kind, stats[kind])
        stats[kind]["recommendation"] = (
            {k: rec[k] for k in ("mode", "label", "target_level")} if rec else None
        )
    return jsonify({
        "stats": stats,
        "language": language,
        "exam_level": exam_level,
        "level": level_info(exam_level)[2],
    })


@bp.route("/api/ai/content/feedback", methods=["POST"])
def api_ai_content_feedback():
    """AI 内容「有用 / 没用 / 收藏」反馈"""
    data = request.json or {}
    raw_id = str(data.get("id") or "").strip()
    if raw_id.startswith("ai:"):
        raw_id = raw_id[3:]
    try:
        content_id = int(raw_id)
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "id 无效"}), 400

    feedback = data.get("feedback") if "feedback" in data else None
    favorite = data.get("favorite") if "favorite" in data else None
    if feedback is None and favorite is None:
        return jsonify({"success": False, "error": "没有需要更新的反馈"}), 400

    row = set_ai_content_feedback(content_id, feedback=feedback, favorite=favorite)
    if not row:
        return jsonify({"success": False, "error": "内容不存在或反馈值无效"}), 404
    return jsonify({
        "success": True,
        "id": f"ai:{row['id']}",
        "feedback": row["feedback"] or 0,
        "favorite": row["favorite"] or 0,
    })


@bp.route("/api/ai/content/<int:content_id>")
def api_ai_content_detail(content_id):
    from services.ai_content import level_info

    row = get_ai_content(content_id)
    if not row:
        return jsonify({"success": False, "error": "内容不存在"}), 404

    try:
        payload = json.loads(row["payload"])
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "内容已损坏"}), 500

    payload["id"] = f"ai:{row['id']}"
    payload["exam_level"] = row["exam_level"]
    payload["level"] = level_info(row["exam_level"])[2]
    payload["category"] = row["category"] or payload.get("category") or "AI 生成"
    payload["model"] = row["model"]
    payload["feedback"] = row.get("feedback") or 0
    payload["favorite"] = row.get("favorite") or 0
    return jsonify(payload)


@bp.route("/api/ai/content/<int:content_id>", methods=["DELETE"])
def api_ai_content_delete(content_id):
    """删除一条 AI 生成内容"""
    if delete_ai_content(content_id):
        return jsonify({"success": True, "id": content_id})
    return jsonify({"success": False, "error": "内容不存在"}), 404


@bp.route("/api/ai/content", methods=["DELETE"])
def api_ai_content_clear():
    """清空当前语言 / 级别下某类 AI 生成内容"""
    kind = request.args.get("kind", "reading")
    if kind not in ("reading", "listening"):
        return jsonify({"success": False, "error": "kind 无效"}), 400
    language = get_language()
    exam_level = get_current_level(language)
    removed = delete_all_ai_content(kind, language, exam_level)
    return jsonify({"success": True, "removed": removed})


@bp.route("/api/report/ai_coach")
def api_report_ai_coach():
    """每周 AI 学习教练（按 ISO 周 + 语言缓存）"""
    if not _ai_ready():
        return jsonify({
            "success": False, "enabled": False,
            "error": "未配置 AI 服务，配置后可生成周度复盘",
        })

    language = get_language()
    iso = datetime.now().isocalendar()
    week_key = f"{iso.year}-W{iso.week:02d}:{language}"
    refresh = request.args.get("refresh") == "1"

    if not refresh:
        cached = get_cached_coach_report(week_key)
        if cached:
            try:
                content = json.loads(cached["content"])
            except (TypeError, ValueError):
                content = None
            if content:
                return jsonify({
                    "success": True, "cached": True, "report": content,
                    "model": cached.get("model", ""),
                    "created_at": cached.get("created_at", ""),
                })

    from services.ai_coach import generate_coach_report
    report, model, error = generate_coach_report()
    if error:
        runtime_logger.warning("AI 学习教练生成失败: %s", error)
        return jsonify({"success": False, "enabled": True, "error": error}), 502

    save_coach_report(week_key, json.dumps(report, ensure_ascii=False), model)
    return jsonify({
        "success": True, "cached": False, "report": report,
        "model": model, "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
