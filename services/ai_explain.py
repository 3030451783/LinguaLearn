# -*- coding: utf-8 -*-
"""AI 讲解与口语纠错

- 单词 / 错题的结构化讲解（结果由调用方缓存）
- 口语对话中学习者句子的语法与用词错误解析
"""
import json
import threading
import urllib.error
import urllib.request

from services import ai_runtime
from services.ai_writer import _extract_json, get_ai_config

LANG_NAMES = {"en": "英语", "ja": "日语"}
_analyze_lock = threading.Lock()


def _chat_json(system, user, timeout=120, max_tokens=900):
    """调用 OpenAI 兼容接口并解析 JSON，返回 (data, error)"""
    cfg = get_ai_config()
    local = ai_runtime.is_local_ollama()
    if not cfg.get("api_key") and not local:
        return None, "未配置 AI 服务"
    if local:
        ai_runtime.ensure_ollama()

    payload = {
        "model": cfg["model"],
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.3,
        "max_tokens": max_tokens,
    }
    req = urllib.request.Request(
        f"{cfg['base_url']}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg.get('api_key') or 'ollama'}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return None, f"AI 服务返回 {e.code}"
    except urllib.error.URLError as e:
        return None, f"无法连接 AI 服务（{e.reason}）"
    except Exception as e:
        return None, f"AI 调用失败：{type(e).__name__}"

    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return None, "AI 返回格式异常"

    data = _extract_json(content)
    if not isinstance(data, dict):
        return None, "AI 返回内容无法解析"
    return data, None


def _as_list(value):
    return value if isinstance(value, list) else []


def _clean_examples(items):
    out = []
    for item in _as_list(items)[:3]:
        if not isinstance(item, dict):
            continue
        sentence = str(item.get("sentence") or "").strip()
        translation = str(item.get("translation") or "").strip()
        if sentence:
            out.append({"sentence": sentence, "translation": translation})
    return out


def _clean_confusions(items):
    out = []
    for item in _as_list(items)[:3]:
        if not isinstance(item, dict):
            continue
        word = str(item.get("word") or "").strip()
        difference = str(item.get("difference") or "").strip()
        if word and difference:
            out.append({"word": word, "difference": difference})
    return out


def normalize_explanation(data):
    """统一讲解结构，过滤空字段"""
    return {
        "summary": str(data.get("summary") or "").strip(),
        "why": str(data.get("why") or "").strip(),
        "memory_tip": str(data.get("memory_tip") or "").strip(),
        "examples": _clean_examples(data.get("examples")),
        "confusions": _clean_confusions(data.get("confusions")),
    }


def normalize_leech(data):
    """统一顽固词记忆法结构"""
    example = data.get("example")
    if isinstance(example, dict):
        sentence = str(example.get("sentence") or "").strip()
        translation = str(example.get("translation") or "").strip()
    else:
        sentence = str(example or "").strip()
        translation = ""

    return {
        "mnemonic": str(data.get("mnemonic") or "").strip(),
        "root": str(data.get("root") or "").strip(),
        "contrast": str(data.get("contrast") or "").strip(),
        "example": {"sentence": sentence, "translation": translation},
    }


def explain_leech(word_row, language, lapses=0, wrong_count=0):
    """顽固词专项记忆法，返回 (content, error)"""
    lang = LANG_NAMES.get(language, "英语")
    word = word_row.get("word") or ""
    if not word:
        return None, "单词为空"

    system = (
        f"你是一位擅长记忆法的{lang}老师，面向中国学习者。"
        "只输出 JSON，不要输出任何解释性文字。"
    )
    user = f"""这个{lang}单词总是被遗忘，请设计一套好记的方案：
单词：{word}
释义：{word_row.get('meaning') or ''}
词性：{word_row.get('pos') or ''}
例句：{word_row.get('example') or ''}
遗忘次数：{lapses}，答错次数：{wrong_count}

JSON 结构：
{{
  "mnemonic": "生动具体的中文联想记忆法，场景化、有画面感",
  "root": "词根词缀或构词拆解，没有就写“无明显词根”",
  "contrast": "与最易混淆词的一句话对比",
  "example": {{"sentence": "一条简短{lang}例句", "translation": "中文翻译"}}
}}"""

    data, error = _chat_json(system, user, max_tokens=600)
    if error:
        return None, error
    return normalize_leech(data), None


def normalize_errors(data):
    """统一口语错误结构，过滤无效项"""
    out = []
    for item in _as_list(data.get("errors"))[:5]:
        if not isinstance(item, dict):
            continue
        original = str(item.get("original") or "").strip()
        corrected = str(item.get("corrected") or "").strip()
        if not original or not corrected or original == corrected:
            continue
        out.append({
            "original": original,
            "corrected": corrected,
            "type": str(item.get("type") or "").strip()[:20],
            "explanation": str(item.get("explanation") or "").strip(),
        })
    return out


def explain_word(word_row, language):
    """单词讲解，返回 (explanation, error)"""
    lang = LANG_NAMES.get(language, "英语")
    word = word_row.get("word") or ""
    if not word:
        return None, "单词为空"

    system = (
        f"你是一位耐心、专业的{lang}老师，面向中国学习者。"
        "只输出 JSON，不要输出任何解释性文字。"
    )
    user = f"""请讲解这个{lang}单词：
单词：{word}
释义：{word_row.get('meaning') or ''}
词性：{word_row.get('pos') or ''}
例句：{word_row.get('example') or ''}
例句翻译：{word_row.get('example_cn') or ''}

JSON 结构：
{{
  "summary": "一句话核心含义与典型使用场景",
  "memory_tip": "中文记忆技巧（词根、联想或固定搭配）",
  "examples": [{{"sentence": "{lang}例句", "translation": "中文翻译"}}],
  "confusions": [{{"word": "易混词", "difference": "一句话区别"}}]
}}
examples 给 2 条，confusions 最多 2 条；没有易混词就返回空数组。"""

    data, error = _chat_json(system, user, max_tokens=800)
    if error:
        return None, error
    return normalize_explanation(data), None


def explain_wrong(question_row, language):
    """错题讲解，返回 (explanation, error)"""
    lang = LANG_NAMES.get(language, "英语")
    question = (question_row.get("question") or "").strip()
    if not question:
        return None, "错题内容为空"

    system = (
        f"你是一位耐心、专业的{lang}老师，面向中国学习者。"
        "只输出 JSON，不要输出任何解释性文字。"
    )
    user = f"""请讲解这道{lang}错题：
题目：{question}
学生的答案：{question_row.get('user_answer') or '未提供'}
正确答案：{question_row.get('correct_answer') or '未提供'}
相关单词：{question_row.get('word') or ''} {question_row.get('meaning') or ''}

JSON 结构：
{{
  "summary": "一句话指出学生错在哪里",
  "why": "详细解释知识点与判断依据",
  "memory_tip": "中文记忆技巧或口诀",
  "examples": [{{"sentence": "{lang}例句", "translation": "中文翻译"}}],
  "confusions": [{{"word": "易混词或易混点", "difference": "一句话区别"}}]
}}
examples 给 1-2 条，confusions 最多 2 条；没有就返回空数组。"""

    data, error = _chat_json(system, user, max_tokens=900)
    if error:
        return None, error
    return normalize_explanation(data), None


def analyze_errors(text, language):
    """解析学习者句子的语法/用词错误，返回 (errors, error)

    使用非阻塞锁，同一时间只跑一个解析任务，避免和对话争抢模型。
    """
    if not _analyze_lock.acquire(blocking=False):
        return [], "已有分析任务在进行"
    try:
        lang = LANG_NAMES.get(language, "英语")
        system = (
            f"你是一位严格的{lang}教师，负责找出中国学习者句子中的错误。"
            "只输出 JSON，不要输出任何解释性文字。"
        )
        user = f"""学习者说的{lang}句子：
{text}

请只找出真正的语法、用词或拼写错误，不要改写正确的部分。
JSON 结构：
{{"errors": [{{"original": "错误片段", "corrected": "修改后片段", "type": "语法/用词/拼写", "explanation": "简短中文说明"}}]}}
最多 5 条；没有错误返回 {{"errors": []}}。"""

        data, error = _chat_json(system, user, timeout=90, max_tokens=600)
        if error:
            return [], error
        return normalize_errors(data), None
    finally:
        _analyze_lock.release()
