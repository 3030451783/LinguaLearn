# -*- coding: utf-8 -*-
"""场景化口语对话

AI 扮演固定角色与学习者多轮对话，每轮顺带纠正最新一句，
纠正结果由接口层写入口语错误与复习卡。
"""
from services.ai_content import level_info
from services.ai_explain import LANG_NAMES, _chat_json

SCENARIOS = {
    "restaurant": {
        "title": "餐厅点餐",
        "emoji": "🍽️",
        "desc": "点餐、询问推荐、结账",
        "prompts": {
            "en": "You are a friendly waiter in a restaurant. Greet the guest, recommend dishes, ask about drinks and handle payment. Stay in character.",
            "ja": "あなたはレストランの店員です。お客さんを迎え、おすすめ料理を紹介し、飲み物や会計まで案内してください。役になりきってください。",
        },
        "openers": {
            "en": "Hi! Welcome to our restaurant. Here's the menu — can I start you off with something to drink?",
            "ja": "いらっしゃいませ！こちらがメニューです。まずはお飲み物はいかがですか？",
        },
    },
    "interview": {
        "title": "求职面试",
        "emoji": "💼",
        "desc": "自我介绍、经历与技能",
        "prompts": {
            "en": "You are a hiring manager conducting a job interview. Ask about the candidate's background, skills and motivation, one question at a time.",
            "ja": "あなたは面接官です。応募者の経歴、スキル、志望動機について、一度に一つずつ質問してください。",
        },
        "openers": {
            "en": "Thanks for coming in today. Could you start by telling me a little about yourself?",
            "ja": "本日はお越しいただきありがとうございます。まずは自己紹介をお願いします。",
        },
    },
    "airport": {
        "title": "机场值机",
        "emoji": "✈️",
        "desc": "值机、托运行李、登机口",
        "prompts": {
            "en": "You are an airline check-in agent at the airport. Help the passenger check in, ask about luggage and give gate information.",
            "ja": "あなたは空港のチェックインカウンターの係員です。搭乗手続き、荷物、搭乗口の案内をしてください。",
        },
        "openers": {
            "en": "Good morning! May I see your passport and booking confirmation, please?",
            "ja": "おはようございます。パスポートとご予約の確認書を見せていただけますか？",
        },
    },
    "hotel": {
        "title": "酒店入住",
        "emoji": "🏨",
        "desc": "预订确认、房型与设施",
        "prompts": {
            "en": "You are a hotel front desk receptionist. Help the guest check in, confirm the reservation and explain hotel facilities.",
            "ja": "あなたはホテルのフロント係です。チェックインを手伝い、予約内容と館内施設を案内してください。",
        },
        "openers": {
            "en": "Welcome to our hotel! Do you have a reservation with us?",
            "ja": "ようこそ！ご予約はいただいておりますか？",
        },
    },
    "smalltalk": {
        "title": "日常闲聊",
        "emoji": "💬",
        "desc": "兴趣、天气、周末计划",
        "prompts": {
            "en": "You are a friendly language exchange partner. Chat naturally about hobbies, weather, weekends and everyday life.",
            "ja": "あなたは気さくな語学パートナーです。趣味、天気、週末、日常生活について自然に雑談してください。",
        },
        "openers": {
            "en": "Hey! Nice to meet you. What have you been up to lately?",
            "ja": "こんにちは！はじめまして。最近は何をしていますか？",
        },
    },
}


def scenario_options(language="en"):
    """给前端场景列表（含开场白）"""
    lang = language if language in LANG_NAMES else "en"
    return [
        {
            "key": key,
            "title": item["title"],
            "emoji": item["emoji"],
            "desc": item["desc"],
            "opener": item["openers"].get(lang) or item["openers"]["en"],
        }
        for key, item in SCENARIOS.items()
    ]


def scenario_meta(scenario, language="en"):
    key = scenario if scenario in SCENARIOS else "smalltalk"
    item = SCENARIOS[key]
    return {"key": key, "title": item["title"], "emoji": item["emoji"]}


def start_dialogue(language, scenario):
    """生成开场白（本地完成，不消耗模型）"""
    key = scenario if scenario in SCENARIOS else "smalltalk"
    lang = language if language in LANG_NAMES else "en"
    item = SCENARIOS[key]
    return {
        "scenario": key,
        "title": item["title"],
        "emoji": item["emoji"],
        "opener": item["openers"].get(lang) or item["openers"]["en"],
    }


def normalize_dialogue(data):
    """校验并统一对话回复结构"""
    reply = str(data.get("reply") or "").strip()
    if not reply:
        return None

    correction = None
    raw = data.get("correction")
    if isinstance(raw, dict):
        original = str(raw.get("original") or "").strip()
        corrected = str(raw.get("corrected") or "").strip()
        if original and corrected and original != corrected:
            correction = {
                "original": original[:300],
                "corrected": corrected[:300],
                "type": str(raw.get("type") or "").strip()[:20],
                "explanation": str(raw.get("explanation") or "").strip()[:300],
            }
    return {"reply": reply[:1500], "correction": correction}


def reply_dialogue(language, scenario, level, messages, user_text, timeout=90):
    """生成角色回复与纠错，返回 (result, error)"""
    lang = LANG_NAMES.get(language, "英语")
    key = scenario if scenario in SCENARIOS else "smalltalk"
    item = SCENARIOS[key]
    role = item["prompts"].get(language) or item["prompts"]["en"]
    level_name = level_info(level)[0]

    history_lines = []
    for m in (messages or [])[-10:]:
        role_name = m.get("role")
        content = (m.get("content") or "").strip()
        if role_name in ("user", "assistant") and content:
            history_lines.append(
                ("学习者" if role_name == "user" else "AI") + "：" + content
            )
    history_text = "\n".join(history_lines) or "（对话刚开始）"

    system = (
        f"你正在进行{lang}角色扮演对话，面向中国学习者。"
        f"角色设定：{role}"
        "只输出 JSON，不要输出任何解释性文字。"
    )
    user = f"""学习者水平：{level_name}
已有对话：
{history_text}
学习者最新一句：{user_text}

要求：
1. 用自然{lang}回复 1-3 句，保持角色，并以一个简短问题结尾推动对话。
2. 若学习者最新一句有明显语法、用词或拼写错误，给出最值得纠正的一条；没有错误则 correction 为 null。
3. 只纠正最新一句，不要改写正确的部分。
JSON 结构：
{{"reply": "AI 回复", "correction": {{"original": "错误片段", "corrected": "修改后片段", "type": "语法/用词/拼写", "explanation": "简短中文说明"}}}}
没有错误时：{{"reply": "...", "correction": null}}"""

    data, error = _chat_json(system, user, timeout=timeout, max_tokens=500)
    if error:
        return None, error
    result = normalize_dialogue(data)
    if not result:
        return None, "AI 回复无法解析"
    return result, None
