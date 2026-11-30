# -*- coding: utf-8 -*-
"""高质量语音合成（edge-tts）与本地缓存

浏览器自带的 speechSynthesis 使用的是系统旧版语音，音质发闷、细节不清。
这里改用 edge-tts 的神经网络语音，音质与听力材料音频一致，
并把结果缓存到 storage/tts_cache，重复内容秒开、离线也能播。
"""
import asyncio
import hashlib
import os
import threading
import urllib.parse
import urllib.request

import edge_tts

from config import STORAGE_DIR

CACHE_DIR = os.path.join(STORAGE_DIR, "tts_cache")
MAX_CACHE_MB = 300

# 洛琪希音色（GPT-SoVITS 本地服务）
ROXY_API = "http://127.0.0.1:9880/tts"
ROXY_REF = os.path.join(STORAGE_DIR, "roxy_ref", "roxy_ref.wav")
ROXY_PROMPT_TEXT = "ルディ、ちょっと背中を貸してもらっていいですか"

# 日语配音偏好：roxy = 洛琪希（本地 GPT-SoVITS），nanami = edge-tts 标准女声
JA_VOICE_SETTING = "tts_voice_ja"
JA_VOICES = ("roxy", "nanami")


def ja_voice():
    """当前日语配音选择，默认洛琪希"""
    try:
        from models.database import get_setting
        value = (get_setting(JA_VOICE_SETTING, "roxy") or "roxy").strip().lower()
    except Exception:
        value = "roxy"
    return value if value in JA_VOICES else "roxy"

# 语言 -> 音色
VOICE_MAP = {
    "en": "en-US-AriaNeural",
    "en-us": "en-US-AriaNeural",
    "en-gb": "en-GB-SoniaNeural",
    "ja": "ja-JP-NanamiNeural",
    "ja-jp": "ja-JP-NanamiNeural",
}

MAX_CHARS = 300


def _normalize_lang(lang):
    key = (lang or "en").strip().lower().replace("_", "-")
    if key in VOICE_MAP:
        return key, VOICE_MAP[key]
    prefix = key.split("-")[0]
    return prefix, VOICE_MAP.get(prefix, VOICE_MAP["en"])


def _rate_for(text):
    """短词/短语放慢，帮助听清细节；长句稍慢即可"""
    return "-18%" if len(text) <= 24 else "-10%"


def _cache_path(text, voice, rate):
    digest = hashlib.md5(f"{voice}|{rate}|{text}".encode("utf-8")).hexdigest()
    return os.path.join(CACHE_DIR, voice, digest + ".mp3")


def roxy_available(timeout=2):
    """洛琪希 GPT-SoVITS 服务是否在线"""
    if not os.path.exists(ROXY_REF):
        return False
    try:
        urllib.request.urlopen("http://127.0.0.1:9880/docs", timeout=timeout)
        return True
    except Exception:
        return False


def _roxy_synth(text, path):
    """调用 GPT-SoVITS 以洛琪希音色合成，返回是否成功"""
    params = urllib.parse.urlencode({
        "text": text,
        "text_lang": "ja",
        "ref_audio_path": ROXY_REF.replace("\\", "/"),
        "prompt_text": ROXY_PROMPT_TEXT,
        "prompt_lang": "ja",
        "media_type": "wav",
        "streaming_mode": "false",
        "speed_factor": 1.0,
    })
    try:
        with urllib.request.urlopen(ROXY_API + "?" + params, timeout=120) as r:
            data = r.read()
        if len(data) < 4000:
            return False
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


async def _synth(text, voice, rate, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    communicate = edge_tts.Communicate(text, voice, rate=rate)
    await communicate.save(tmp)
    os.replace(tmp, path)


# 同一文本并发请求时只合成一次
_gen_locks = {}
_gen_locks_guard = threading.Lock()


def _key_lock(key):
    with _gen_locks_guard:
        lock = _gen_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _gen_locks[key] = lock
        return lock


def _prune_cache(max_mb=MAX_CACHE_MB):
    """缓存超过上限时按最久未使用删除，保留到上限的 80%"""
    entries = []
    total = 0
    for root, _, files in os.walk(CACHE_DIR):
        for name in files:
            if not name.endswith((".mp3", ".wav")):
                continue
            path = os.path.join(root, name)
            try:
                st = os.stat(path)
            except OSError:
                continue
            entries.append((st.st_mtime, st.st_size, path))
            total += st.st_size

    limit = max_mb * 1024 * 1024
    if total <= limit:
        return
    entries.sort()
    target = int(limit * 0.8)
    for _, size, path in entries:
        try:
            os.remove(path)
        except OSError:
            continue
        total -= size
        if total <= target:
            break


def get_or_create(text, lang="en"):
    """返回音频文件路径；失败返回 None"""
    text = (text or "").strip()
    if not text or len(text) > MAX_CHARS:
        return None

    lang_key, voice = _normalize_lang(lang)

    # 日语可选洛琪希音色（GPT-SoVITS 本地模型）；选择标准女声时直接走 edge-tts
    if lang_key.startswith("ja") and ja_voice() == "roxy":
        roxy_path = os.path.join(
            CACHE_DIR, "roxy", hashlib.md5(text.encode("utf-8")).hexdigest() + ".wav"
        )
        if os.path.exists(roxy_path) and os.path.getsize(roxy_path) > 4000:
            return roxy_path
        with _key_lock("roxy|" + text):
            if os.path.exists(roxy_path) and os.path.getsize(roxy_path) > 4000:
                return roxy_path
            from services import ai_runtime
            # 服务未运行则后台拉起（不阻塞本次请求），本次先用 edge-tts 回退
            if ai_runtime.ensure_roxy() and _roxy_synth(text, roxy_path):
                ai_runtime.touch_roxy()
                _prune_cache()
                return roxy_path

    # 回退 edge-tts 神经网络语音
    rate = _rate_for(text)
    path = _cache_path(text, voice, rate)

    if os.path.exists(path) and os.path.getsize(path) > 1000:
        return path

    with _key_lock(f"{voice}|{rate}|{text}"):
        if os.path.exists(path) and os.path.getsize(path) > 1000:
            return path
        try:
            asyncio.run(_synth(text, voice, rate, path))
        except Exception:
            return None

    if os.path.exists(path) and os.path.getsize(path) > 1000:
        _prune_cache()
        return path
    return None


def cache_stats():
    total = 0
    size = 0
    if os.path.isdir(CACHE_DIR):
        for root, _, files in os.walk(CACHE_DIR):
            for f in files:
                if f.endswith((".mp3", ".wav")):
                    total += 1
                    try:
                        size += os.path.getsize(os.path.join(root, f))
                    except OSError:
                        pass
    return {"count": total, "size_mb": round(size / 1024 / 1024, 2)}
