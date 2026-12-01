# -*- coding: utf-8 -*-
"""口语练习 / 语音合成 / AI 陪练相关接口"""
import json

from flask import Blueprint, jsonify, request

from models.database import (
    get_language,
    get_speaking_stats,
    save_speaking_record,
    set_setting,
)

bp = Blueprint("api_speaking", __name__)


@bp.route("/api/speaking/record", methods=["POST"])
def api_speaking_record():
    data = request.json or {}
    save_speaking_record(
        sentence=data.get("sentence", ""),
        user_text=data.get("user_text", ""),
        score=data.get("score", 0),
        category=data.get("category", ""),
        difficulty=data.get("difficulty", ""),
    )
    return jsonify({"success": True, "stats": get_speaking_stats()})


@bp.route("/api/speaking/stats")
def api_speaking_stats():
    return jsonify(get_speaking_stats())


@bp.route("/api/tts")
def api_tts():
    """高质量语音合成（edge-tts 神经网络语音 + 本地缓存）"""
    from flask import send_file

    from services import tts

    text = (request.args.get("text") or "").strip()
    lang = request.args.get("lang") or get_language()
    if not text:
        return jsonify({"success": False, "error": "text 不能为空"}), 400

    path = tts.get_or_create(text, lang)
    if not path:
        return jsonify({"success": False, "error": "语音合成失败"}), 503

    mimetype = "audio/wav" if path.lower().endswith(".wav") else "audio/mpeg"
    # 同一文本切换配音后 URL 不变，必须让浏览器重新校验，避免继续播放旧音色
    resp = send_file(path, mimetype=mimetype, max_age=0)
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@bp.route("/api/tts/voice")
def api_tts_voice_get():
    """日语配音选择与洛琪希运行状态"""
    from services import ai_runtime, tts

    installed = ai_runtime.roxy_installed()
    return jsonify({
        "success": True,
        "current": tts.ja_voice(),
        "roxy_installed": installed,
        "roxy_online": ai_runtime.roxy_online(0.6) if installed else False,
    })


@bp.route("/api/tts/voice", methods=["POST"])
def api_tts_voice_set():
    """切换日语配音：roxy（洛琪希）/ nanami（标准女声）"""
    from services import tts

    voice = ((request.json or {}).get("voice") or "").strip().lower()
    if voice not in tts.JA_VOICES:
        return jsonify({"success": False, "error": "voice 无效"}), 400
    set_setting(tts.JA_VOICE_SETTING, voice)
    return jsonify({"success": True, "current": voice})


@bp.route("/api/tts/roxy/warm", methods=["POST"])
def api_tts_roxy_warm():
    """预热洛琪希语音服务（首次加载约 1 分钟，不阻塞请求）"""
    from services import ai_runtime

    if not ai_runtime.roxy_installed():
        return jsonify({"success": False, "error": "未找到洛琪希模型或运行环境"}), 404
    if ai_runtime.roxy_online(1):
        return jsonify({"success": True, "online": True, "message": "洛琪希语音已在线"})
    ai_runtime.ensure_roxy()
    return jsonify({
        "success": True,
        "online": False,
        "message": "正在启动洛琪希语音，首次加载约需 1 分钟",
    })


@bp.route("/api/speaking/ai_status")
def api_speaking_ai_status():
    from services.ai_tutor import is_configured, ping
    from services.ai_writer import get_ai_config
    cfg = get_ai_config()
    configured = is_configured()
    online, detail = ping() if configured else (False, "未配置")
    return jsonify({
        "configured": configured,
        "online": online,
        "detail": detail,
        "model": cfg.get("model", ""),
        "base_url": cfg.get("base_url", ""),
    })


@bp.route("/api/speaking/chat_stream", methods=["POST"])
def api_speaking_chat_stream():
    """流式口语对话（SSE），用于实时语音对话"""
    from flask import Response, stream_with_context

    from services.ai_tutor import chat_stream

    data = request.json or {}
    message = (data.get("message") or "").strip()
    if not message:
        return jsonify({"success": False, "error": "消息不能为空"}), 400

    language = get_language()
    scenario = data.get("scenario") or "free"
    history = data.get("history") or []

    def generate():
        try:
            for delta in chat_stream(language, scenario, history, message):
                yield "data: " + json.dumps({"delta": delta}, ensure_ascii=False) + "\n\n"
        except Exception as e:
            yield "data: " + json.dumps({"error": str(e)}, ensure_ascii=False) + "\n\n"
        yield "data: [DONE]\n\n"

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@bp.route("/api/speaking/analyze_errors", methods=["POST"])
def api_speaking_analyze_errors():
    """解析学习者句子的口语错误并写入错题沉淀"""
    from models.database import save_speaking_errors
    from services import ai_runtime
    from services.ai_explain import analyze_errors
    from services.ai_writer import get_ai_config

    data = request.json or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"success": True, "errors": [], "saved": 0})
    text = text[:600]

    cfg = get_ai_config()
    if not cfg.get("api_key") and not ai_runtime.is_local_ollama():
        return jsonify({"success": False, "skipped": True, "errors": [], "saved": 0})

    language = get_language()
    errors, error = analyze_errors(text, language)
    if error:
        return jsonify({"success": False, "error": error, "errors": [], "saved": 0})

    saved = save_speaking_errors(language, text, errors)
    return jsonify({"success": True, "errors": errors, "saved": saved})


@bp.route("/api/speaking/chat", methods=["POST"])
def api_speaking_chat():
    from services.ai_tutor import chat
    data = request.json or {}
    message = (data.get("message") or "").strip()
    if not message:
        return jsonify({"success": False, "error": "消息不能为空"}), 400
    if len(message) > 1000:
        return jsonify({"success": False, "error": "消息过长"}), 400

    reply, error = chat(
        language=get_language(),
        scenario=data.get("scenario") or "free",
        history=data.get("history") or [],
        user_text=message,
    )
    if error:
        return jsonify({"success": False, "error": error}), 502
    return jsonify({"success": True, "reply": reply})
