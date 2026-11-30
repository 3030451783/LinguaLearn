# -*- coding: utf-8 -*-
"""AI 分级内容生成

按当前语言与考试级别生成阅读短文 / 听力材料，生成后由调用方入库缓存，
解决固定题库用完的问题。生成失败时由前端回退到现有材料。
"""
import random

from config import LANGUAGES
from models.database import get_ai_content_stats
from services.ai_explain import LANG_NAMES, _chat_json
from services.ai_writer import get_ai_config

READING_TOPICS = ["科技", "教育", "环境", "职场", "健康", "文化", "旅行", "社会"]
LISTENING_TOPICS = ["校园生活", "旅行", "职场", "健康", "科技", "文化"]

LEVEL_GUIDE = {
    "cet6": ("大学英语六级", "180-260 个英文单词", "CET-6"),
    "ielts": ("雅思 6.0-6.5 分", "200-280 个英文单词", "IELTS"),
    "toefl": ("托福 80-100 分", "220-300 个英文单词", "TOEFL"),
    "gre": ("GRE 阅读", "220-320 个英文单词", "GRE"),
    "jlpt_n5": ("JLPT N5 入门", "150-220 个日语字符", "N5"),
    "jlpt_n4": ("JLPT N4 初级", "180-260 个日语字符", "N4"),
    "jlpt_n3": ("JLPT N3 中级", "220-320 个日语字符", "N3"),
    "jlpt_n2": ("JLPT N2 中高级", "260-380 个日语字符", "N2"),
    "jlpt_n1": ("JLPT N1 高级", "300-420 个日语字符", "N1"),
}


def level_info(exam_level):
    return LEVEL_GUIDE.get(exam_level, ("中级", "200 个词", "中级"))


def adaptation_for(language, exam_level, kind="reading", stats=None):
    """根据最近正确率给出难度调整建议

    练习满 2 次且正确率 >=85% 提高难度，<60% 降低难度，其余保持。
    """
    if stats is None:
        stats = get_ai_content_stats(language, exam_level).get(kind, {})

    practiced = stats.get("practiced") or 0
    accuracy = stats.get("accuracy") or 0
    if practiced < 2:
        return None

    levels = LANGUAGES.get(language, {}).get("levels", [])
    index = levels.index(exam_level) if exam_level in levels else -1

    if accuracy >= 85:
        target = levels[index + 1] if 0 <= index < len(levels) - 1 else exam_level
        extra = "难度略高于当前级别，词汇和句式更丰富，篇幅增加约 20%。"
        if target != exam_level:
            extra += f"可参考{level_info(target)[0]}的词汇与句式。"
        return {
            "mode": "harder",
            "label": f"根据最近正确率 {accuracy}% 提高难度",
            "target_level": target,
            "prompt": extra,
        }

    if accuracy < 60:
        target = levels[index - 1] if index > 0 else exam_level
        extra = "难度略低于当前级别，句子更短，篇幅缩短约 20%。"
        if target != exam_level:
            extra += f"可参考{level_info(target)[0]}的词汇与句式。"
        return {
            "mode": "easier",
            "label": f"根据最近正确率 {accuracy}% 降低难度",
            "target_level": target,
            "prompt": extra,
        }

    return None


def _clean_questions(items, limit=4):
    out = []
    for item in (items if isinstance(items, list) else [])[:limit]:
        if not isinstance(item, dict):
            continue
        question = str(item.get("q") or "").strip()
        options = [str(o).strip() for o in (item.get("options") or []) if str(o).strip()]
        if not question or len(options) < 3:
            continue
        try:
            answer = int(item.get("answer"))
        except (TypeError, ValueError):
            continue
        if answer < 0 or answer >= len(options):
            continue
        out.append({"q": question[:400], "options": options[:4], "answer": answer})
    return out


def _clean_vocab(items, limit=5):
    out = []
    for item in (items if isinstance(items, list) else [])[:limit]:
        if not isinstance(item, dict):
            continue
        word = str(item.get("word") or "").strip()
        meaning = str(item.get("meaning") or "").strip()
        if word and meaning:
            out.append({"word": word[:60], "meaning": meaning[:120]})
    return out


def normalize_reading(data, exam_level):
    """校验并统一阅读材料结构，不合格返回 None"""
    title = str(data.get("title") or "").strip()
    content = str(data.get("content") or "").replace("\r\n", "\n").strip()
    if not title or len(content) < 80:
        return None

    questions = _clean_questions(data.get("questions"))
    if len(questions) < 2:
        return None

    category = str(data.get("category") or "").strip()
    if category not in READING_TOPICS:
        category = "AI 生成"

    return {
        "title": title[:120],
        "category": category,
        "level": level_info(exam_level)[2],
        "content": content[:6000],
        "questions": questions,
        "vocab": _clean_vocab(data.get("vocab")),
    }


def normalize_listening(data, exam_level):
    """校验并统一听力材料结构，不合格返回 None"""
    title = str(data.get("title") or "").strip()
    sentences = [
        str(s).strip() for s in (data.get("sentences") or [])
        if str(s).strip()
    ]
    if not title or len(sentences) < 3:
        return None

    questions = _clean_questions(data.get("questions"))
    if len(questions) < 2:
        return None

    topic = str(data.get("topic") or "").strip()
    if topic not in LISTENING_TOPICS:
        topic = "AI 生成"

    return {
        "title": title[:120],
        "topic": topic,
        "level": level_info(exam_level)[2],
        "accent": "AI 语音",
        "sentences": [s[:400] for s in sentences[:8]],
        "questions": questions,
    }


def _call_with_retry(system, user, exam_level, normalizer, timeout, max_tokens):
    """模型偶发输出截断时重试一次，仍失败则返回错误"""
    error = ""
    for _ in range(2):
        data, err = _chat_json(system, user, timeout=timeout, max_tokens=max_tokens)
        if err:
            error = err
        else:
            payload = normalizer(data, exam_level)
            if payload:
                return payload, None
            error = "AI 生成内容不完整，请重试"
        if not any(k in error for k in ("解析", "格式", "不完整")):
            break
    return None, error


def generate_reading(language, exam_level, timeout=120, adaptation=None):
    """生成一篇分级阅读，返回 (payload, model, error)"""
    lang = LANG_NAMES.get(language, "英语")
    level_name, length_desc, _ = level_info(exam_level)
    topic = random.choice(READING_TOPICS)
    if adaptation is None:
        adaptation = adaptation_for(language, exam_level, "reading")

    system = (
        f"你是一位资深的{lang}教学材料作者，面向中国学习者。"
        "只输出 JSON，不要输出任何解释性文字。"
    )
    user = (
        f"请生成一篇{level_name}难度的{lang}阅读理解短文。\n"
        f"主题：{topic}\n长度：{length_desc}\n"
        "要求：内容完整、有明确主旨和细节，适合精读；题目只考查文章内容。\n"
        'JSON 结构：{"title":"标题", "category":"' + topic + '", '
        '"content":"正文，段落之间用\\n\\n分隔", '
        '"questions":[{"q":"题目","options":["选项A","选项B","选项C","选项D"],"answer":0}], '
        '"vocab":[{"word":"重点词","meaning":"中文释义"}]}\n'
        "3 道单选题，answer 为正确选项下标；vocab 给 3 个；"
        f"正文使用{'日语' if language == 'ja' else '英语'}。"
    )
    if language == "ja":
        user += "\n题目风格：参考 JLPT 阅读理解题型，选项简洁、干扰项合理。"
    if adaptation:
        user += f"\n难度调整：{adaptation['prompt']}"

    payload, error = _call_with_retry(
        system, user, exam_level, normalize_reading, timeout, 1800
    )
    if error:
        return None, "", error
    if adaptation:
        payload["adaptation"] = {
            "mode": adaptation["mode"], "label": adaptation["label"],
        }
    return payload, get_ai_config().get("model", ""), None


def generate_listening(language, exam_level, timeout=120, adaptation=None):
    """生成一段分级听力，返回 (payload, model, error)"""
    lang = LANG_NAMES.get(language, "英语")
    level_name, length_desc, _ = level_info(exam_level)
    topic = random.choice(LISTENING_TOPICS)
    if adaptation is None:
        adaptation = adaptation_for(language, exam_level, "listening")

    system = (
        f"你是一位资深的{lang}听力教学材料作者，面向中国学习者。"
        "只输出 JSON，不要输出任何解释性文字。"
    )
    user = (
        f"请生成一段{level_name}难度的{lang}听力材料。\n"
        f"话题：{topic}\n长度：{length_desc}，拆成 4-6 个完整句子\n"
        "要求：口语化、连贯，适合逐句精听；题目只考查听到的内容。\n"
        'JSON 结构：{"title":"标题", "topic":"' + topic + '", '
        '"sentences":["句子1","句子2"], '
        '"questions":[{"q":"题目","options":["选项A","选项B","选项C","选项D"],"answer":0}]}\n'
        "3 道单选题，answer 为正确选项下标；"
        f"内容使用{'日语' if language == 'ja' else '英语'}。"
    )
    if language == "ja":
        user += "\n题目风格：参考 JLPT 听力题型，选项简洁、干扰项合理。"
    if adaptation:
        user += f"\n难度调整：{adaptation['prompt']}"

    payload, error = _call_with_retry(
        system, user, exam_level, normalize_listening, timeout, 1500
    )
    if error:
        return None, "", error
    if adaptation:
        payload["adaptation"] = {
            "mode": adaptation["mode"], "label": adaptation["label"],
        }
    return payload, get_ai_config().get("model", ""), None
