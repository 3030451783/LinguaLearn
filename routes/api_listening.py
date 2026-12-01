# -*- coding: utf-8 -*-
"""听力练习相关接口"""
from flask import Blueprint, jsonify, request

from models.database import (
    get_language,
    get_listening_stats,
    log_study,
    save_listening_record,
    save_quiz_mistakes,
)

bp = Blueprint("api_listening", __name__)


@bp.route("/api/listening/materials")
def api_listening_materials():
    from data.listening_materials import get_listening_list
    return jsonify({"items": get_listening_list()})


@bp.route("/api/listening/material/<mid>")
def api_listening_material(mid):
    from data.listening_materials import get_listening_material
    m = get_listening_material(mid)
    if not m:
        return jsonify({"error": "not found"}), 404
    data = dict(m)
    data["audio"] = {
        "full": f"/static/audio/{mid}/full.mp3",
        "sentences": [f"/static/audio/{mid}/s{i}.mp3" for i in range(1, len(m["sentences"]) + 1)],
    }
    return jsonify(data)


@bp.route("/api/listening/resources")
def api_listening_resources():
    """真实场景听力资源（外链）"""
    from data.listening_resources import get_resource_list
    return jsonify({"items": get_resource_list()})


@bp.route("/api/listening/stats")
def api_listening_stats():
    return jsonify(get_listening_stats())


@bp.route("/api/listening/record", methods=["POST"])
def api_listening_record():
    data = request.json or {}
    save_listening_record(
        data.get("script_id", ""),
        data.get("total_questions", 0),
        data.get("correct_count", 0),
        data.get("score", 0),
    )
    log_study(minutes=data.get("minutes", 5))

    saved = save_quiz_mistakes(
        get_language(), "listening", data.get("title", ""),
        data.get("wrong_answers") or [],
    )
    return jsonify({
        "success": True,
        "stats": get_listening_stats(),
        "mistakes_saved": saved,
    })
