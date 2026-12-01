# -*- coding: utf-8 -*-
"""AI 写作批改服务（OpenAI 兼容接口）

配置来源优先级：
1. 环境变量 AI_API_KEY / AI_BASE_URL / AI_MODEL
2. settings 表中的 ai_api_key（DPAPI 加密存储）/ ai_base_url / ai_model

未配置或调用失败时返回 None，前端自动降级为规则引擎评分。
"""
import json
import os
import re
import urllib.error
import urllib.request

from services import secure_store

DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_MODEL = "deepseek-chat"

SYSTEM_PROMPT = """你是一位资深的英语写作教师，专精中国大学英语六级、雅思与托福写作评分。
请对用户提交的英语作文做严格、具体的批改，只输出 JSON，不要输出任何解释性文字。

JSON 结构：
{
  "scores": {"content": 0-25, "structure": 0-25, "language": 0-25, "vocabulary": 0-25},
  "strengths": ["优点1", "优点2"],
  "issues": [
    {"original": "原文片段", "type": "语法/用词/逻辑/拼写", "suggestion": "修改后", "explanation": "简短中文说明"}
  ],
  "upgraded_sentences": [
    {"original": "原句", "better": "更地道的表达"}
  ],
  "summary": "80字以内的中文总体评价与最优先改进建议"
}

评分标准：内容切题与论证充分度、结构连贯与段落逻辑、语言准确与句式多样性、词汇丰富度与搭配地道性。
issues 最多 6 条，只挑最影响分数的；upgraded_sentences 最多 3 条。"""


def get_ai_config():
    """读取 AI 配置"""
    try:
        from models.database import get_setting
        key = os.environ.get("AI_API_KEY") or secure_store.load_secret("ai_api_key")
        base = os.environ.get("AI_BASE_URL") or get_setting("ai_base_url", "") or DEFAULT_BASE_URL
        model = os.environ.get("AI_MODEL") or get_setting("ai_model", "") or DEFAULT_MODEL
    except Exception:
        key = os.environ.get("AI_API_KEY", "")
        base = os.environ.get("AI_BASE_URL", "") or DEFAULT_BASE_URL
        model = os.environ.get("AI_MODEL", "") or DEFAULT_MODEL
    return {"api_key": key, "base_url": base.rstrip("/"), "model": model}


def is_ai_enabled():
    return bool(get_ai_config().get("api_key"))


def _loads_lenient(text):
    """解析 JSON，容忍模型常见的尾随逗号"""
    try:
        return json.loads(text)
    except Exception:
        pass
    repaired = re.sub(r",\s*([}\]])", r"\1", text)
    try:
        return json.loads(repaired)
    except Exception:
        return None


def _extract_json(text):
    """从模型输出中提取 JSON 对象"""
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    data = _loads_lenient(text)
    if data is not None:
        return data
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        return _loads_lenient(text[start:end + 1])
    return None


def ai_review(topic, text, timeout=30):
    """调用 AI 批改。成功返回结构化结果，失败返回 None"""
    cfg = get_ai_config()
    if not cfg["api_key"]:
        return None

    # 本地 Ollama 未运行则按需拉起，避免主程序启动时常驻
    from services import ai_runtime
    if ai_runtime.is_local_ollama():
        ai_runtime.ensure_ollama()

    payload = {
        "model": cfg["model"],
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"作文题目：{topic or '未提供'}\n\n作文内容：\n{text}"},
        ],
        "temperature": 0.3,
        "max_tokens": 1800,
    }

    req = urllib.request.Request(
        f"{cfg['base_url']}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg['api_key']}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError):
        return None
    except Exception:
        return None

    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return None

    result = _extract_json(content)
    if not isinstance(result, dict) or "scores" not in result:
        return None

    scores = result.get("scores") or {}
    for k in ("content", "structure", "language", "vocabulary"):
        try:
            scores[k] = max(0, min(25, int(round(float(scores.get(k, 0))))))
        except (TypeError, ValueError):
            scores[k] = 0
    scores["total"] = sum(scores[k] for k in ("content", "structure", "language", "vocabulary"))

    result["scores"] = scores
    result["model"] = cfg["model"]
    return result
