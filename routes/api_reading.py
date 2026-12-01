# -*- coding: utf-8 -*-
"""阅读理解相关接口"""
from flask import Blueprint, jsonify, request

from models.database import (
    get_language,
    get_reading_stats,
    log_study,
    save_quiz_mistakes,
    save_reading_record,
)

bp = Blueprint("api_reading", __name__)


@bp.route("/api/reading/passages")
def api_reading_passages():
    from data.reading_passages import get_passage_list
    return jsonify({"items": get_passage_list()})


@bp.route("/api/reading/passage/<pid>")
def api_reading_passage(pid):
    from data.reading_passages import get_passage
    p = get_passage(pid)
    if not p:
        return jsonify({"error": "not found"}), 404
    return jsonify(p)


@bp.route("/api/reading/stats")
def api_reading_stats():
    return jsonify(get_reading_stats())


@bp.route("/api/reading/record", methods=["POST"])
def api_reading_record():
    data = request.json or {}
    save_reading_record(
        passage_id=data.get("passage_id", ""),
        title=data.get("title", ""),
        words_read=data.get("words_read", 0),
        reading_time=data.get("reading_time", 0),
        questions_total=data.get("questions_total", 0),
        questions_correct=data.get("questions_correct", 0),
    )
    log_study(minutes=data.get("minutes", 8))

    saved = save_quiz_mistakes(
        get_language(), "reading", data.get("title", ""),
        data.get("wrong_answers") or [],
    )
    return jsonify({
        "success": True,
        "stats": get_reading_stats(),
        "mistakes_saved": saved,
    })
