# -*- coding: utf-8 -*-
"""模拟考试 / 自适应出题 / 错题本相关接口"""
import random

from flask import Blueprint, jsonify, request

from models.database import (
    add_wrong_question,
    delete_wrong_question,
    get_adaptive_words,
    get_learning_level,
    get_random_words,
    get_wrong_question_stats,
    get_wrong_questions,
    log_study,
    mark_wrong_mastered,
    record_word_answer,
)

bp = Blueprint("api_exam", __name__)


def _build_questions(words):
    """把单词列表构造成英译中选择题"""
    if not words:
        return []
    all_ids = [w["id"] for w in words]
    questions = []
    for w in words:
        distractors = get_random_words(3, exclude_ids=[w["id"]] + all_ids)
        options = [w["meaning"]] + [d["meaning"] for d in distractors]
        seen, uniq = set(), []
        for o in options:
            if o not in seen:
                seen.add(o)
                uniq.append(o)
        while len(uniq) < 4:
            uniq.append(f"以上都不是 ({len(uniq)})")
        random.shuffle(uniq)

        questions.append({
            "id": w["id"],
            "type": "vocab",
            "word": w["word"],
            "phonetic": w["phonetic"] or "",
            "question": f"请选择 \"{w['word']}\" 的正确释义",
            "options": uniq,
            "answer": uniq.index(w["meaning"]),
            "explanation": f"{w['word']} {w['phonetic'] or ''} {w['pos'] or ''} {w['meaning']}"
                + (f"，例: {w['example']}" if w.get("example") else ""),
        })
    return questions


@bp.route("/api/exam/generate")
def api_exam_generate():
    """从词库随机生成词汇题（英译中选择题）"""
    count = min(int(request.args.get("count", 10)), 50)
    return jsonify({"questions": _build_questions(get_random_words(count))})


@bp.route("/api/exam/adaptive/info")
def api_adaptive_info():
    """当前学习水平与建议题量"""
    return jsonify(get_learning_level())


@bp.route("/api/exam/adaptive/generate")
def api_adaptive_generate():
    """自适应出题：按熟练度分层抽取"""
    info = get_learning_level()
    count = int(request.args.get("count", 0)) or info["suggested_count"]
    count = min(count, 50)
    words = get_adaptive_words(count)
    return jsonify({"questions": _build_questions(words), "info": info})


@bp.route("/api/exam/answer", methods=["POST"])
def api_exam_answer():
    """记录单题作答，更新单词熟练度"""
    data = request.json or {}
    try:
        word_id = int(data.get("word_id"))
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "word_id 无效"}), 400
    if word_id <= 0:
        return jsonify({"success": False, "error": "word_id 无效"}), 400
    correct = data.get("correct")
    if not isinstance(correct, bool):
        return jsonify({"success": False, "error": "correct 必须是布尔值"}), 400
    if not record_word_answer(word_id, correct):
        return jsonify({"success": False, "error": "单词不存在"}), 404
    return jsonify({"success": True})


@bp.route("/api/exam/submit", methods=["POST"])
def api_exam_submit():
    """提交考试，错题自动入库"""
    data = request.json or {}
    records = data.get("wrong", [])
    for r in records:
        add_wrong_question(
            question=r.get("question", ""),
            user_answer=r.get("user_answer", ""),
            correct_answer=r.get("correct_answer", ""),
            word=r.get("word", ""),
            meaning=r.get("meaning", ""),
            phonetic=r.get("phonetic", ""),
            source=r.get("source", "exam"),
        )
    # 记录学习时长
    log_study(minutes=data.get("minutes", 10))
    return jsonify({"success": True, "saved": len(records)})


# ---------- 错题本 ----------

@bp.route("/api/wrong_questions")
def api_wrong_questions():
    mastered = int(request.args.get("mastered", 0))
    items = get_wrong_questions(mastered)
    return jsonify({"items": items, "stats": get_wrong_question_stats()})


@bp.route("/api/wrong_questions/<int:qid>/master", methods=["POST"])
def api_wrong_master(qid):
    mark_wrong_mastered(qid, 1)
    return jsonify({"success": True, "stats": get_wrong_question_stats()})


@bp.route("/api/wrong_questions/<int:qid>/restore", methods=["POST"])
def api_wrong_restore(qid):
    mark_wrong_mastered(qid, 0)
    return jsonify({"success": True, "stats": get_wrong_question_stats()})


@bp.route("/api/wrong_questions/<int:qid>", methods=["DELETE"])
def api_wrong_delete(qid):
    delete_wrong_question(qid)
    return jsonify({"success": True, "stats": get_wrong_question_stats()})
