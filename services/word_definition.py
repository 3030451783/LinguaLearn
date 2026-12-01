# -*- coding: utf-8 -*-
"""单词英文注释（词典式释义）生成与缓存

“看注释拼写”模式需要一个类似词典的英文释义。词库本身只有中文释义，
因此这里用已配置的 AI（Ollama / OpenAI 兼容接口）按需生成，
并按 word + language 缓存到 word_definitions 表，避免重复调用。
未配置 AI 或调用失败时返回空字符串，前端回退显示中文释义。
"""
import re

from models.db_core import get_db
from services.ai_explain import _chat_json

SYSTEM_PROMPT = (
    "You are a learner's dictionary editor. Reply with strict JSON only: "
    '{"definition": "..."}'
)


def _fetch_word(word_id):
    with get_db() as conn:
        return conn.execute(
            "SELECT id, word, meaning, pos, language FROM words WHERE id=?",
            (word_id,),
        ).fetchone()


def get_cached_definition(word_id):
    """按 word_id 查缓存；没有缓存或该词不存在时返回空字符串"""
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT d.definition
            FROM words w
            LEFT JOIN word_definitions d
                   ON d.word = w.word
                  AND d.language = COALESCE(w.language, 'en')
            WHERE w.id = ?
            """,
            (word_id,),
        ).fetchone()
    return (row["definition"] or "").strip() if row else ""


def generate_definition(word, meaning="", pos=""):
    """调用 AI 生成一句简洁英文释义；失败时返回空字符串"""
    word = (word or "").strip()
    if not word:
        return ""
    user = (
        f"Word: {word}\n"
        f"Part of speech: {pos or 'unknown'}\n"
        f"Chinese meaning: {meaning or 'unknown'}\n"
        "Write one concise English dictionary definition for a learner "
        "(max 25 words, no example sentences, no Chinese). "
        "Never use the headword itself. "
        'Return JSON: {"definition": "..."}'
    )
    data, error = _chat_json(SYSTEM_PROMPT, user, timeout=30, max_tokens=120)
    if error or not isinstance(data, dict):
        return ""

    definition = str(data.get("definition") or "").strip().strip('"').strip()
    definition = re.sub(r"\s+", " ", definition)
    if not 3 <= len(definition) <= 220:
        return ""
    # 保险：释义中出现目标词会直接泄露答案，替换掉
    definition = re.sub(
        rf"\b{re.escape(word)}\b", "___", definition, flags=re.IGNORECASE
    ).strip()
    if not definition.strip("_. "):
        return ""
    return definition


def ensure_definition(word_id, force=False):
    """返回英文释义：优先缓存，其次 AI 生成并写入缓存；不可用时返回空字符串

    force=True 时跳过缓存强制重新生成（用于“重新生成注释”）。
    """
    row = _fetch_word(word_id)
    if not row:
        return ""

    language = (row["language"] or "en").lower()
    if language != "en":
        return ""
    if not force:
        cached = get_cached_definition(word_id)
        if cached:
            return cached

    definition = generate_definition(
        row["word"], row["meaning"] or "", row["pos"] or ""
    )
    if not definition:
        return ""

    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO word_definitions (word, language, definition)
            VALUES (?, ?, ?)
            ON CONFLICT(word, language) DO UPDATE SET
                definition = excluded.definition,
                created_at = datetime('now')
            """,
            (row["word"], language, definition),
        )
    return definition
