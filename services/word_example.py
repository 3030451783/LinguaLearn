# -*- coding: utf-8 -*-
"""例句生成与缓存

词库本身没有例句，这里用已配置的 AI 为缺少例句的单词按需生成
一句自然例句 + 中文翻译，写入 words.example / words.example_cn，
并按 word + language 同步该词在所有级别下的行。
未配置 AI 或生成失败时返回空字符串，不影响页面。
"""
import re

from models.db_core import get_db, get_language
from services.ai_explain import _chat_json

SYSTEM_PROMPT = (
    "You are a language-learning example writer. Reply with strict JSON only: "
    '{"example": "...", "example_cn": "..."}'
)

LANGUAGE_NAMES = {"en": "English", "ja": "Japanese"}


def _current_language(language):
    return (language or get_language() or "en").lower()


def _fetch_word(word_id):
    with get_db() as conn:
        return conn.execute(
            "SELECT id, word, meaning, pos, language FROM words WHERE id=?",
            (word_id,),
        ).fetchone()


def get_cached_example(word_id):
    """读取已缓存的例句，返回 (英文/日文例句, 中文翻译)"""
    with get_db() as conn:
        row = conn.execute(
            "SELECT example, example_cn FROM words WHERE id=?", (word_id,)
        ).fetchone()
    if not row:
        return "", ""
    return (row["example"] or "").strip(), (row["example_cn"] or "").strip()


def generate_example(word, meaning="", pos="", language="en"):
    """调用 AI 生成一句例句与中文翻译；失败返回 ("", "")"""
    word = (word or "").strip()
    if not word:
        return "", ""
    lang = _current_language(language)
    lang_name = LANGUAGE_NAMES.get(lang, "English")
    user = (
        f"Word: {word}\n"
        f"Language: {lang_name}\n"
        f"Part of speech: {pos or 'unknown'}\n"
        f"Chinese meaning: {meaning or 'unknown'}\n"
        f"Write one natural, learner-friendly example sentence in {lang_name} "
        "(6-18 words) that uses the word, then its concise Chinese translation. "
        'Return JSON: {"example": "...", "example_cn": "..."}'
    )
    data, error = _chat_json(SYSTEM_PROMPT, user, timeout=30, max_tokens=220)
    if error or not isinstance(data, dict):
        return "", ""

    example = re.sub(r"\s+", " ", str(data.get("example") or "").strip().strip('"'))
    example_cn = re.sub(r"\s+", " ", str(data.get("example_cn") or "").strip().strip('"'))
    if not 5 <= len(example) <= 260:
        return "", ""
    if len(example_cn) > 240:
        example_cn = ""
    return example, example_cn


def ensure_example(word_id, force=False):
    """返回例句：优先缓存，其次 AI 生成并写入缓存；不可用时返回 ("", "")"""
    row = _fetch_word(word_id)
    if not row:
        return "", ""
    example, example_cn = get_cached_example(word_id)
    if example and not force:
        return example, example_cn

    language = _current_language(row["language"])
    example, example_cn = generate_example(
        row["word"], row["meaning"] or "", row["pos"] or "", language
    )
    if not example:
        return "", ""
    _save_example(row["word"], language, example, example_cn)
    return example, example_cn


def _save_example(word, language, example, example_cn):
    """写入该词在所有级别下的行"""
    with get_db() as conn:
        conn.execute(
            "UPDATE words SET example=?, example_cn=? WHERE word=? AND language=?",
            (example, example_cn, word, language),
        )


def example_coverage(language=None):
    """当前语言下按去重单词统计例句覆盖率"""
    lang = _current_language(language)
    with get_db() as conn:
        total = conn.execute(
            "SELECT COUNT(DISTINCT word) c FROM words WHERE language=?", (lang,)
        ).fetchone()["c"]
        covered = conn.execute(
            "SELECT COUNT(DISTINCT word) c FROM words "
            "WHERE language=? AND example IS NOT NULL AND example<>''",
            (lang,),
        ).fetchone()["c"]
    remaining = max(0, total - covered)
    percent = round(covered / total * 100) if total else 0
    return {
        "language": lang,
        "total": total,
        "covered": covered,
        "remaining": remaining,
        "percent": percent,
    }


def backfill_examples(limit=5, language=None):
    """为当前语言下缺少例句的去重单词生成例句，返回本轮处理与剩余数量"""
    lang = _current_language(language)
    try:
        limit = max(1, min(20, int(limit)))
    except (TypeError, ValueError):
        limit = 5

    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT MIN(id) id, word, meaning, pos
            FROM words
            WHERE language=? AND (example IS NULL OR example='')
            GROUP BY word
            ORDER BY MIN(id) ASC
            LIMIT ?
            """,
            (lang, limit),
        ).fetchall()

    processed = 0
    for row in rows:
        example, example_cn = generate_example(
            row["word"], row["meaning"] or "", row["pos"] or "", lang
        )
        if not example:
            continue
        _save_example(row["word"], lang, example, example_cn)
        processed += 1

    stats = example_coverage(lang)
    return {
        "processed": processed,
        "remaining": stats["remaining"],
        "covered": stats["covered"],
        "total": stats["total"],
    }
