# -*- coding: utf-8 -*-
"""AI 讲解缓存、生成内容与教练报告"""
import json

from models.db_core import (
    get_current_level,
    get_db,
    get_language,
)


def get_cached_explanation(cache_key):
    """读取缓存的 AI 讲解"""
    with get_db() as conn:
        row = conn.execute(
            "SELECT content, model, created_at FROM ai_explanations WHERE cache_key=?",
            (cache_key,)
        ).fetchone()
        return dict(row) if row else None


def save_explanation(cache_key, kind, content, model=""):
    """写入 / 刷新 AI 讲解缓存"""
    with get_db() as conn:
        conn.execute("""
            INSERT INTO ai_explanations (cache_key, kind, content, model)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                content=excluded.content,
                model=excluded.model,
                created_at=datetime('now')
        """, (cache_key, kind, content, model))


def save_ai_content(kind, language, exam_level, payload, model=""):
    """保存 AI 生成材料，返回 id"""
    title = str(payload.get("title") or "").strip() or "AI 生成材料"
    category = str(payload.get("category") or "").strip()
    with get_db() as conn:
        cur = conn.execute("""
            INSERT INTO ai_content
            (kind, language, exam_level, title, category, payload, model)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (kind, language, exam_level, title[:120], category[:40],
              json.dumps(payload, ensure_ascii=False), model))
        return cur.lastrowid


def get_ai_content(content_id):
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM ai_content WHERE id=?", (content_id,)
        ).fetchone()
        return dict(row) if row else None


def delete_ai_content(content_id):
    """删除一条 AI 生成内容，返回是否删除成功"""
    try:
        content_id = int(content_id)
    except (TypeError, ValueError):
        return False
    with get_db() as conn:
        cur = conn.execute("DELETE FROM ai_content WHERE id=?", (content_id,))
        return cur.rowcount > 0


def delete_all_ai_content(kind, language, exam_level):
    """清空当前语言 / 级别下某类 AI 生成内容，返回删除数量"""
    if kind not in ("reading", "listening"):
        return 0
    with get_db() as conn:
        cur = conn.execute(
            "DELETE FROM ai_content WHERE kind=? AND language=? AND exam_level=?",
            (kind, language, exam_level),
        )
        return cur.rowcount


def set_ai_content_feedback(content_id, feedback=None, favorite=None):
    """更新 AI 内容反馈 / 收藏，返回更新后的状态"""
    updates, params = [], []
    if feedback is not None:
        try:
            feedback = int(feedback)
        except (TypeError, ValueError):
            return None
        if feedback not in (-1, 0, 1):
            return None
        updates.append("feedback=?")
        params.append(feedback)
    if favorite is not None:
        updates.append("favorite=?")
        params.append(1 if favorite else 0)
    if not updates:
        return None

    with get_db() as conn:
        conn.execute(
            f"UPDATE ai_content SET {', '.join(updates)} WHERE id=?",
            params + [content_id]
        )
        row = conn.execute(
            "SELECT id, feedback, favorite FROM ai_content WHERE id=?", (content_id,)
        ).fetchone()
        return dict(row) if row else None


def _ai_usage_map(conn, kind, language, exam_level):
    """按 AI 内容 id 汇总练习次数与正确率"""
    if kind == "reading":
        rows = conn.execute("""
            SELECT CAST(SUBSTR(r.passage_id, 4) AS INTEGER) AS cid,
                   COUNT(*) AS n,
                   SUM(r.questions_correct) AS correct,
                   SUM(r.questions_total) AS total,
                   MAX(r.date) AS last_at
            FROM reading_records r
            JOIN ai_content c ON c.id = CAST(SUBSTR(r.passage_id, 4) AS INTEGER)
            WHERE r.passage_id LIKE 'ai:%' AND c.kind='reading'
              AND c.language=? AND c.exam_level=?
            GROUP BY cid
        """, (language, exam_level)).fetchall()
    else:
        rows = conn.execute("""
            SELECT CAST(SUBSTR(l.script_id, 4) AS INTEGER) AS cid,
                   COUNT(*) AS n,
                   SUM(l.correct_count) AS correct,
                   SUM(l.total_questions) AS total,
                   MAX(l.date) AS last_at
            FROM listening_records l
            JOIN ai_content c ON c.id = CAST(SUBSTR(l.script_id, 4) AS INTEGER)
            WHERE l.script_id LIKE 'ai:%' AND c.kind='listening'
              AND c.language=? AND c.exam_level=?
            GROUP BY cid
        """, (language, exam_level)).fetchall()
    return {row["cid"]: dict(row) for row in rows}


def list_ai_content(kind, language=None, exam_level=None, limit=20):
    """列出当前语言 / 级别下生成过的材料（含字数、题目数量与使用情况）"""
    lang = language or get_language()
    level = exam_level or get_current_level(lang)
    with get_db() as conn:
        rows = conn.execute("""
            SELECT id, title, category, payload, created_at, feedback, favorite
            FROM ai_content
            WHERE kind=? AND language=? AND exam_level=?
            ORDER BY id DESC LIMIT ?
        """, (kind, lang, level, limit)).fetchall()
        usage = _ai_usage_map(conn, kind, lang, level)

    items = []
    for row in rows:
        try:
            payload = json.loads(row["payload"])
        except (TypeError, ValueError):
            payload = {}
        content = payload.get("content") or ""
        sentences = payload.get("sentences") or []
        used = usage.get(row["id"], {})
        total = used.get("total") or 0
        correct = used.get("correct") or 0
        items.append({
            "id": row["id"],
            "title": row["title"],
            "category": row["category"] or "AI 生成",
            "created_at": row["created_at"],
            "word_count": len(content.split()) if content else len(sentences),
            "question_count": len(payload.get("questions") or []),
            "sentence_count": len(sentences),
            "practice_count": used.get("n") or 0,
            "accuracy": round(correct / total * 100, 1) if total else 0,
            "last_used": (used.get("last_at") or "")[:10],
            "feedback": row["feedback"] or 0,
            "favorite": row["favorite"] or 0,
        })
    return items


def get_ai_content_stats(language=None, exam_level=None):
    """AI 生成内容使用概况：生成量、练习次数、正确率、最近使用"""
    lang = language or get_language()
    level = exam_level or get_current_level(lang)

    with get_db() as conn:
        stats = {}
        for kind in ("reading", "listening"):
            generated = conn.execute("""
                SELECT COUNT(*) AS c FROM ai_content
                WHERE kind=? AND language=? AND exam_level=?
            """, (kind, lang, level)).fetchone()["c"]
            usage = _ai_usage_map(conn, kind, lang, level)
            practiced = sum((u.get("n") or 0) for u in usage.values())
            correct = sum((u.get("correct") or 0) for u in usage.values())
            total = sum((u.get("total") or 0) for u in usage.values())
            last_at = max((u.get("last_at") or "" for u in usage.values()), default="")
            stats[kind] = {
                "generated": generated,
                "practiced": practiced,
                "accuracy": round(correct / total * 100, 1) if total else 0,
                "last_used": (last_at or "")[:10],
            }
    return stats


def get_cached_coach_report(week_key):
    with get_db() as conn:
        row = conn.execute(
            "SELECT content, model, created_at FROM ai_coach_reports WHERE week_key=?",
            (week_key,)
        ).fetchone()
        return dict(row) if row else None


def save_coach_report(week_key, content, model=""):
    with get_db() as conn:
        conn.execute("""
            INSERT INTO ai_coach_reports (week_key, content, model)
            VALUES (?, ?, ?)
            ON CONFLICT(week_key) DO UPDATE SET
                content=excluded.content,
                model=excluded.model,
                created_at=datetime('now')
        """, (week_key, content, model))
