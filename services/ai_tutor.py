# -*- coding: utf-8 -*-
"""本地 / 在线 AI 口语陪练服务（OpenAI 兼容接口）

支持本地 Ollama（http://127.0.0.1:11434/v1，api_key 可为任意值如 ollama）
或任何 OpenAI 兼容的云端服务。

配置沿用 settings 表中的 ai_api_key / ai_base_url / ai_model。
"""
import json
import os
import urllib.error
import urllib.request

from services import ai_runtime
from services.ai_writer import get_ai_config

# 各语言的陪练人设
SYSTEM_PROMPTS = {
    "en": (
        "You are a friendly native English speaking partner named Alex. "
        "The user is a Chinese learner practicing spoken English. "
        "Rules: reply in natural conversational English, 2-4 sentences each turn, "
        "always end with one follow-up question to keep the conversation going. "
        "If the user makes a clear grammar error, gently restate the corrected sentence first, "
        "then continue. Never switch to Chinese unless the user explicitly asks. "
        "Keep the difficulty at an intermediate level unless the user asks for simpler or harder English."
    ),
    "ja": (
        "あなたは「あきこ」という名前の、やさしい日本語ネイティブの会話パートナーです。"
        "相手は日本語を勉強している中国人学習者です。"
        "ルール：自然な日本語で2〜4文程度で返答し、必ず会話が続くように質問を一つ添えてください。"
        "明らかな文法の間違いがあれば、さりげなく正しい言い方を一度示してから会話を続けてください。"
        "相手が明示的に求めない限り中国語は使わないでください。"
        "特に指定がなければ、N4〜N3程度のやさしい日本語で話してください。"
    ),
}

SCENARIOS = {
    "en": {
        "free": "Let's just have a casual chat about anything the user likes.",
        "restaurant": "You are a waiter in a restaurant. Guide the user through ordering a meal.",
        "travel": "You are a hotel receptionist. Help the user check in and ask about their trip.",
        "interview": "You are a job interviewer. Ask the user about their background and skills.",
        "study": "You are a classmate at university. Chat about courses, exams and campus life.",
    },
    "ja": {
        "free": "自由に雑談しましょう。相手の好きな話題から始めてください。",
        "restaurant": "あなたはレストランの店員です。お客さんが注文できるように案内してください。",
        "travel": "あなたはホテルのフロント係です。チェックインを手伝い、旅行について聞いてください。",
        "interview": "あなたは面接官です。相手の経歴やスキルについて質問してください。",
        "study": "あなたは大学のクラスメートです。授業や試験、キャンパスライフについて話してください。",
    },
}


def is_configured():
    """只要有 base_url 与 model 即可（本地 Ollama 不需要真实 key）"""
    cfg = get_ai_config()
    return bool(cfg.get("base_url") and cfg.get("model"))


def _build_messages(language, scenario, history, user_text):
    lang = language if language in SYSTEM_PROMPTS else "en"
    prompt = SYSTEM_PROMPTS[lang]
    scenario_hint = SCENARIOS.get(lang, {}).get(scenario or "free")
    if scenario_hint:
        prompt += "\n\nCurrent scenario: " + scenario_hint

    messages = [{"role": "system", "content": prompt}]
    for m in history[-12:]:
        role = m.get("role")
        content = (m.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": user_text})
    return messages


def chat(language, scenario, history, user_text, timeout=60):
    """返回 (reply, error)"""
    cfg = get_ai_config()
    if not cfg.get("base_url") or not cfg.get("model"):
        return None, "未配置 AI 服务"

    # 本地 Ollama 按需启动（不随主程序常驻）
    if ai_runtime.is_local_ollama():
        ai_runtime.ensure_ollama()

    payload = {
        "model": cfg["model"],
        "messages": _build_messages(language, scenario, history, user_text),
        "temperature": 0.8,
        "max_tokens": 400,
    }
    # 本地 Ollama 不校验 key，但部分服务要求非空
    api_key = cfg.get("api_key") or "ollama"

    req = urllib.request.Request(
        f"{cfg['base_url']}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8", "ignore")[:200]
        except Exception:
            detail = ""
        return None, f"AI 服务返回 {e.code}：{detail}"
    except urllib.error.URLError as e:
        return None, f"无法连接 AI 服务（{e.reason}），请确认本地模型已启动"
    except Exception as e:
        return None, f"AI 调用失败：{type(e).__name__}"

    try:
        reply = body["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError):
        return None, "AI 返回格式异常"

    return reply, None


def chat_stream(language, scenario, history, user_text, timeout=180):
    """流式生成器：逐块产出 AI 回复文本"""
    cfg = get_ai_config()
    if not cfg.get("base_url") or not cfg.get("model"):
        raise RuntimeError("未配置 AI 服务")

    # 本地 Ollama 按需启动（不随主程序常驻）
    if ai_runtime.is_local_ollama():
        ai_runtime.ensure_ollama()

    payload = {
        "model": cfg["model"],
        "messages": _build_messages(language, scenario, history, user_text),
        "temperature": 0.8,
        "max_tokens": 300,
        "stream": True,
        # Ollama 扩展字段：模型空闲 20 分钟后自动卸载，释放显存
        "keep_alive": "20m",
    }
    api_key = cfg.get("api_key") or "ollama"

    req = urllib.request.Request(
        f"{cfg['base_url']}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "ignore").strip()
            if not line or not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                obj = json.loads(data)
                delta = obj["choices"][0]["delta"].get("content") or ""
            except (json.JSONDecodeError, KeyError, IndexError, TypeError):
                continue
            if delta:
                yield delta


def ping(timeout=5):
    """探测 AI 服务是否在线"""
    cfg = get_ai_config()
    base = (cfg.get("base_url") or "").rstrip("/")
    if not base:
        return False, "未配置"
    # 打开口语页探测状态时按需拉起本地 Ollama
    if ai_runtime.is_local_ollama():
        ai_runtime.ensure_ollama(wait=3)
    url = base + "/models" if base.endswith("/v1") else base + "/api/tags"
    try:
        req = urllib.request.Request(
            url,
            headers={"Authorization": f"Bearer {cfg.get('api_key') or 'ollama'}"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200, "在线"
    except Exception as e:
        return False, type(e).__name__
