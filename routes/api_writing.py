# -*- coding: utf-8 -*-
"""写作训练 / AI 批改相关接口"""
import re

from flask import Blueprint, jsonify, request

from models.database import save_writing_record, get_writing_records, log_study, get_language

bp = Blueprint("api_writing", __name__)


@bp.route("/api/writing/topics")
def api_writing_topics():
    """写作题库（按当前语言）"""
    from data.writing_topics import get_writing_topics
    return jsonify({"items": get_writing_topics()})


@bp.route("/api/writing/record", methods=["POST"])
def api_writing_record():
    data = request.json or {}
    save_writing_record(
        topic=data.get("topic", ""),
        content=data.get("content", ""),
        word_count=data.get("word_count", 0),
        score=data.get("score", 0),
        feedback=data.get("feedback", ""),
    )
    log_study(minutes=data.get("minutes", 20))
    return jsonify({"success": True})


@bp.route("/api/writing/history")
def api_writing_history():
    return jsonify({"items": get_writing_records(10)})


@bp.route("/api/writing/analyze", methods=["POST"])
def api_writing_analyze():
    """语法检测（英语规则引擎；日语提示使用 AI 精批）"""
    data = request.json or {}
    text = data.get("text", "")

    if get_language() == "ja":
        chars = len([c for c in text if not c.isspace()])
        sentences = len([s for s in re.split(r"[。！？!?]", text) if s.strip()])
        return jsonify({
            "score": 85,
            "word_count": chars,
            "sentence_count": sentences,
            "avg_sentence_length": round(chars / sentences, 1) if sentences else 0,
            "summary": {"high": 0, "medium": 0, "low": 0},
            "issues": [],
            "note": "日语暂不提供本地语法规则检测，建议使用 AI 精批",
        })

    from services.grammar import analyze
    return jsonify(analyze(text))


@bp.route("/api/writing/ai_review", methods=["POST"])
def api_writing_ai_review():
    """AI 语义级批改（未配置或失败时返回 fallback 标记）"""
    from services.ai_writer import ai_review, is_ai_enabled
    data = request.json or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"success": False, "error": "内容为空"}), 400

    if not is_ai_enabled():
        return jsonify({
            "success": False,
            "fallback": True,
            "error": "未配置 AI 批改服务，已使用本地语法引擎评分",
        })

    result = ai_review(data.get("topic", ""), text)
    if result is None:
        return jsonify({
            "success": False,
            "fallback": True,
            "error": "AI 服务调用失败，已回退到本地评分",
        })

    # 写入写作记录
    score100 = result["scores"]["total"]
    topic = data.get("topic", "")
    save_writing_record(
        topic=topic,
        content=text,
        word_count=len(text.split()),
        score=score100,
        feedback=(result.get("summary") or "")[:300],
    )
    log_study(minutes=25)

    # 写作问题自动生成复习卡，次日进入错误复盘队列
    from models.database import save_writing_error_cards
    save_writing_error_cards(get_language(), result.get("issues") or [], topic)

    return jsonify({"success": True, "review": result})
