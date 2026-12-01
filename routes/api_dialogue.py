# -*- coding: utf-8 -*-
"""场景化口语对话接口"""
from flask import Blueprint, jsonify, request

from models.database import (
    create_dialogue_session,
    get_current_level,
    get_dialogue_session,
    get_language,
    save_speaking_errors,
    update_dialogue_session,
)
from services.ai_dialogue import (
    SCENARIOS,
    reply_dialogue,
    scenario_meta,
    start_dialogue,
)

bp = Blueprint("api_dialogue", __name__)


def _session_payload(session):
    meta = scenario_meta(session.get("scenario"), session.get("language"))
    return {
        "id": session["id"],
        "language": session.get("language"),
        "scenario": meta["key"],
        "scenario_title": meta["title"],
        "emoji": meta["emoji"],
        "level": session.get("level"),
        "messages": session.get("messages") or [],
    }


@bp.route("/api/dialogue/start", methods=["POST"])
def api_dialogue_start():
    """按场景创建对话会话，返回开场白"""
    data = request.json or {}
    scenario = data.get("scenario") or "smalltalk"
    if scenario not in SCENARIOS:
        return jsonify({"success": False, "error": "scenario 无效"}), 400

    language = get_language()
    level = get_current_level(language)
    started = start_dialogue(language, scenario)
    messages = [{"role": "assistant", "content": started["opener"]}]
    session_id = create_dialogue_session(language, scenario, level, messages)

    return jsonify({
        "success": True,
        "session": _session_payload(get_dialogue_session(session_id)),
    })


@bp.route("/api/dialogue/reply", methods=["POST"])
def api_dialogue_reply():
    """继续对话：AI 回复 + 纠错，错误自动进入复习卡"""
    data = request.json or {}
    try:
        session_id = int(data.get("session_id"))
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "session_id 无效"}), 400

    message = (data.get("message") or "").strip()
    if not message:
        return jsonify({"success": False, "error": "消息不能为空"}), 400
    if len(message) > 800:
        return jsonify({"success": False, "error": "消息过长"}), 400

    session = get_dialogue_session(session_id)
    if not session:
        return jsonify({"success": False, "error": "会话不存在"}), 404

    history = session["messages"]
    result, error = reply_dialogue(
        session.get("language") or "en",
        session.get("scenario") or "smalltalk",
        session.get("level") or "",
        history,
        message,
    )
    if error:
        return jsonify({"success": False, "error": error}), 502

    history.append({"role": "user", "content": message})
    history.append({"role": "assistant", "content": result["reply"]})
    update_dialogue_session(session_id, history)

    saved = 0
    if result.get("correction"):
        saved = save_speaking_errors(
            session.get("language") or "en",
            message,
            [result["correction"]],
            source="dialogue",
            card_source="dialogue",
        )

    return jsonify({
        "success": True,
        "session_id": session_id,
        "reply": result["reply"],
        "correction": result.get("correction"),
        "saved": saved,
    })
