# -*- coding: utf-8 -*-
"""系统级接口：AI 配置状态、数据备份 / 恢复 / 快照 / 清空"""
import base64
import io
import json
import os
import platform
import re
import sys
import urllib.error
import urllib.request
import zipfile
from datetime import datetime

from flask import Blueprint, jsonify, request, send_file

from config import APP_VERSION, BACKUP_DIR, LOG_DIR, STORAGE_DIR
from models.database import get_setting, set_setting

from .common import runtime_logger

bp = Blueprint("api_system", __name__)

BACKUP_TABLES = [
    "user_words", "study_logs", "settings",
    "listening_records", "writing_records", "reading_records",
    "speaking_records", "speaking_errors", "wrong_questions", "review_cards",
    "ai_content", "review_logs", "dialogue_sessions",
]


def _version_tuple(value):
    parts = re.findall(r"\d+", str(value or ""))
    return tuple(int(p) for p in parts[:4]) or (0,)


def _is_newer(remote, current):
    """远端版本是否高于当前版本"""
    if not remote:
        return False
    return _version_tuple(remote) > _version_tuple(current)


UPDATE_HISTORY_FILE = os.path.join(LOG_DIR, "update_history.jsonl")


def _record_update(result):
    """把一次检查结果追加到本地更新记录（JSONL，一行一条）"""
    entry = {
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "current": result.get("current", ""),
        "latest": result.get("latest", ""),
        "available": bool(result.get("available")),
        "url": result.get("url", ""),
        "result": "error" if result.get("error") else "ok",
    }
    if result.get("error"):
        entry["error"] = str(result["error"])[:300]
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(UPDATE_HISTORY_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as e:
        runtime_logger.warning("写入更新记录失败: %s", e)


# ---------- AI 配置 ----------

@bp.route("/api/ai/status")
def api_ai_status():
    from services.ai_writer import get_ai_config, is_ai_enabled
    cfg = get_ai_config()
    return jsonify({
        "enabled": is_ai_enabled(),
        "model": cfg["model"],
        "base_url": cfg["base_url"],
        "key_hint": (cfg["api_key"][:6] + "..." + cfg["api_key"][-4:]) if cfg["api_key"] else "",
        "warm_on_start": get_setting("ai_warm_on_start", "0") == "1",
    })


@bp.route("/api/system/selfcheck")
def api_system_selfcheck():
    """新手引导 / 设置页的环境自检：AI 服务、模型、语音与数据库"""
    import importlib.util
    import urllib.error
    import urllib.request

    from config import LANGUAGES
    from models.database import get_current_level, get_db, get_language
    from services import ai_runtime
    from services.ai_writer import get_ai_config

    language = get_language()
    level = get_current_level(language)
    cfg = get_ai_config()
    local = ai_runtime.is_local_ollama()

    online = False
    models = []
    detail = ""
    if local:
        online = ai_runtime.ollama_online()
        if not online and cfg.get("api_key"):
            online = ai_runtime.ensure_ollama(wait=3.0)
        if online:
            try:
                with urllib.request.urlopen(
                    "http://127.0.0.1:11434/api/tags", timeout=3
                ) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                models = [m.get("name", "") for m in payload.get("models", []) if m.get("name")]
                detail = "本地 Ollama 在线"
            except Exception:
                detail = "本地 Ollama 在线，但模型列表读取失败"
        else:
            detail = "本地 Ollama 未运行"
    elif not cfg.get("api_key"):
        detail = "未配置 API Key"
    else:
        try:
            req = urllib.request.Request(
                f"{cfg['base_url']}/models",
                headers={"Authorization": f"Bearer {cfg['api_key']}"},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                online = resp.status == 200
                try:
                    payload = json.loads(resp.read().decode("utf-8"))
                    models = [m.get("id", "") for m in payload.get("data", []) if m.get("id")]
                except Exception:
                    pass
            detail = "AI 接口可访问" if online else "AI 接口无响应"
        except urllib.error.HTTPError as e:
            detail = f"AI 接口返回 {e.code}"
        except Exception:
            detail = "无法连接 AI 接口"

    model_name = cfg.get("model", "")
    model_ready = bool(model_name) and (
        not models or any(m == model_name or m.startswith(model_name) for m in models)
    )

    try:
        with get_db() as conn:
            total_words = conn.execute("SELECT COUNT(*) c FROM words").fetchone()["c"]
            learned = conn.execute("SELECT COUNT(*) c FROM user_words").fetchone()["c"]
    except Exception:
        total_words = learned = 0

    return jsonify({
        "language": language,
        "language_name": LANGUAGES[language]["name"],
        "level": level,
        "db": {"words": total_words, "learned": learned},
        "ai": {
            "configured": bool(cfg.get("api_key")) or local,
            "local": local,
            "online": online,
            "model": model_name,
            "model_ready": model_ready,
            "models": models[:20],
            "detail": detail,
            "base_url": cfg.get("base_url", ""),
        },
        "tts": {
            "edge": importlib.util.find_spec("edge_tts") is not None,
            "roxy": ai_runtime.roxy_online(1) if language == "ja" else False,
        },
    })


@bp.route("/api/ai/config", methods=["POST"])
def api_ai_config():
    from services import secure_store
    from services.ai_writer import DEFAULT_BASE_URL, DEFAULT_MODEL, is_ai_enabled
    data = request.json or {}

    # 未携带 api_key 字段表示保持不变；显式传空串表示清除配置
    if "api_key" in data:
        secure_store.save_secret("ai_api_key", (data.get("api_key") or "").strip())

    base = (data.get("base_url") or "").strip() or DEFAULT_BASE_URL
    model = (data.get("model") or "").strip() or DEFAULT_MODEL
    set_setting("ai_base_url", base)
    set_setting("ai_model", model)

    if "warm_on_start" in data:
        set_setting("ai_warm_on_start", "1" if data.get("warm_on_start") else "0")

    return jsonify({"success": True, "enabled": is_ai_enabled()})


# ---------- 更新检查 ----------

@bp.route("/api/system/update_url", methods=["POST"])
def api_system_update_url():
    """保存更新清单地址（JSON：version / url / notes）"""
    url = ((request.json or {}).get("url") or "").strip()
    set_setting("update_url", url)
    return jsonify({"success": True, "url": url})


def _fetch_manifest(url):
    req = urllib.request.Request(
        url, headers={"User-Agent": f"LinguaLearn/{APP_VERSION}"}
    )
    # 使用系统默认 CA；部分旧版 certifi 包缺少 GitHub 根证书。
    with urllib.request.urlopen(req, timeout=6) as resp:
        return json.loads(resp.read().decode("utf-8"))


_RAW_GITHUB = re.compile(
    r"^https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/([^/]+)/(.+)$"
)


def _fetch_manifest_via_api(url):
    """raw.githubusercontent.com 不可达时，经 GitHub API 读取同一文件"""
    match = _RAW_GITHUB.match(url)
    if not match:
        return None
    owner, repo, ref, path = match.groups()
    api = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}?ref={ref}"
    req = urllib.request.Request(api, headers={
        "User-Agent": f"LinguaLearn/{APP_VERSION}",
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(req, timeout=6) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    content = payload.get("content") or ""
    if not content:
        return None
    return json.loads(base64.b64decode(content).decode("utf-8"))


@bp.route("/api/system/update_check")
def api_system_update_check():
    """读取更新清单并与当前版本比较；未配置时直接返回不可用"""
    url = (request.args.get("url") or get_setting("update_url", "") or "").strip()
    result = {
        "success": True,
        "configured": bool(url),
        "current": APP_VERSION,
        "available": False,
        "latest": "",
        "url": "",
        "notes": "",
    }
    if not url:
        return jsonify(result)

    payload = None
    errors = []
    try:
        payload = _fetch_manifest(url)
    except Exception as e:
        errors.append(f"{type(e).__name__}：{str(e)[:110]}")
        try:
            payload = _fetch_manifest_via_api(url)
        except Exception as e2:
            errors.append(f"API {type(e2).__name__}：{str(e2)[:110]}")

    if payload is None:
        result["error"] = "检查失败：" + "；".join(errors)
        _record_update(result)
        return jsonify(result)

    if not isinstance(payload, dict):
        result["error"] = "更新清单格式错误"
        _record_update(result)
        return jsonify(result)

    latest = str(payload.get("version") or "").strip()
    result["latest"] = latest
    result["url"] = str(payload.get("url") or "").strip()
    result["notes"] = str(payload.get("notes") or "").strip()[:500]
    result["available"] = _is_newer(latest, APP_VERSION)
    _record_update(result)
    return jsonify(result)


@bp.route("/api/system/update_history")
def api_system_update_history():
    """读取本地更新检查记录，最新的在前"""
    try:
        limit = max(1, min(50, int(request.args.get("limit", 10))))
    except (TypeError, ValueError):
        limit = 10

    items = []
    try:
        with open(UPDATE_HISTORY_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()[-limit:]
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    except FileNotFoundError:
        pass
    except OSError:
        pass
    items.reverse()
    return jsonify({"success": True, "items": items})


# ---------- 日志与诊断 ----------

@bp.route("/api/system/logs")
def api_system_logs():
    """列出本地日志文件"""
    items = []
    try:
        names = sorted(os.listdir(LOG_DIR))
    except OSError:
        names = []
    for name in names:
        path = os.path.join(LOG_DIR, name)
        if not os.path.isfile(path):
            continue
        try:
            st = os.stat(path)
        except OSError:
            continue
        items.append({
            "name": name,
            "size": st.st_size,
            "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
        })
    return jsonify({"success": True, "dir": LOG_DIR, "items": items})


@bp.route("/api/system/logs/export")
def api_system_logs_export():
    """打包日志与运行环境，便于反馈问题时定位"""
    buf = io.BytesIO()
    total = 0
    limit = 30 * 1024 * 1024
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        try:
            names = sorted(os.listdir(LOG_DIR))
        except OSError:
            names = []
        for name in names:
            path = os.path.join(LOG_DIR, name)
            if not os.path.isfile(path):
                continue
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            if total + size > limit:
                continue
            zf.write(path, arcname=f"logs/{name}")
            total += size

        diag = {
            "app": "lingualearn",
            "app_version": APP_VERSION,
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "platform": platform.platform(),
            "python": sys.version,
            "storage_dir": STORAGE_DIR,
            "log_dir": LOG_DIR,
        }
        zf.writestr("diagnostics.json", json.dumps(diag, ensure_ascii=False, indent=2))

    buf.seek(0)
    filename = f"LinguaLearn-diagnostics-{datetime.now():%Y%m%d-%H%M%S}.zip"
    return send_file(buf, as_attachment=True, download_name=filename,
                     mimetype="application/zip")


@bp.route("/api/system/logs/open", methods=["POST"])
def api_system_logs_open():
    """在文件管理器中打开日志目录（仅本机调用）"""
    try:
        if os.name == "nt":
            os.startfile(LOG_DIR)
            return jsonify({"success": True, "dir": LOG_DIR})
        return jsonify({"success": False, "error": "仅支持 Windows"}), 400
    except Exception as e:
        return jsonify({"success": False, "error": str(e)[:200]}), 500


# ---------- 数据备份 / 恢复 ----------

@bp.route("/api/backup/export")
def api_backup_export():
    """导出学习数据（可选包含词库）"""
    from models.database import get_db
    include_words = request.args.get("words") == "1"

    with get_db() as conn:
        tables = (["words"] if include_words else []) + BACKUP_TABLES
        data = {}
        for t in tables:
            rows = conn.execute(f"SELECT * FROM {t}").fetchall()
            data[t] = [dict(r) for r in rows]

    return jsonify({
        "app": "lingualearn",
        "version": 3,
        "schema_version": 9,
        "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "include_words": include_words,
        "counts": {k: len(v) for k, v in data.items()},
        "data": data,
    })


@bp.route("/api/backup/import", methods=["POST"])
def api_backup_import():
    """从备份 JSON 恢复数据"""
    from models.database import get_db

    payload = request.json or {}
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    if not isinstance(data, dict):
        return jsonify({"success": False, "error": "格式错误：缺少 data 字段"}), 400

    restored = {}
    try:
        with get_db() as conn:
            # 先恢复词库（如包含），保证外键 id 可用
            if "words" in data and data["words"]:
                cols = [r["name"] for r in conn.execute("PRAGMA table_info(words)").fetchall()]
                rows = [{k: v for k, v in row.items() if k in cols} for row in data["words"]]
                if rows:
                    ph = ",".join("?" * len(rows[0]))
                    names = ",".join(rows[0].keys())
                    conn.executemany(
                        f"INSERT OR REPLACE INTO words ({names}) VALUES ({ph})",
                        [list(r.values()) for r in rows]
                    )
                    restored["words"] = len(rows)

            for table in BACKUP_TABLES:
                if table not in data:
                    continue
                rows = data[table]
                if not rows:
                    restored[table] = 0
                    continue
                cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
                cleaned = [{k: v for k, v in row.items() if k in cols} for row in rows]
                cleaned = [r for r in cleaned if r]
                if not cleaned:
                    continue
                ph = ",".join("?" * len(cleaned[0]))
                names = ",".join(cleaned[0].keys())
                conn.executemany(
                    f"INSERT OR REPLACE INTO {table} ({names}) VALUES ({ph})",
                    [list(r.values()) for r in cleaned]
                )
                restored[table] = len(cleaned)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400

    return jsonify({
        "success": True,
        "restored": restored,
        "total": sum(restored.values()),
    })


@bp.route("/api/backup/snapshot", methods=["POST"])
def api_backup_snapshot():
    """在项目 storage/backups 下创建本地快照"""
    from models.database import get_db

    include_words = bool((request.json or {}).get("words"))
    tables = (["words"] if include_words else []) + BACKUP_TABLES

    data = {}
    with get_db() as conn:
        for t in tables:
            rows = conn.execute(f"SELECT * FROM {t}").fetchall()
            data[t] = [dict(r) for r in rows]

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"manual-{stamp}{'-full' if include_words else ''}.json"
    path = os.path.join(BACKUP_DIR, name)
    payload = {
        "app": "lingualearn", "version": 2,
        "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "include_words": include_words,
        "counts": {k: len(v) for k, v in data.items()},
        "data": data,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)

    # 手动快照最多保留 20 份
    manual = sorted(x for x in os.listdir(BACKUP_DIR)
                    if x.startswith("manual-") and x.endswith(".json"))
    for old in manual[:-20]:
        os.remove(os.path.join(BACKUP_DIR, old))

    size_kb = round(os.path.getsize(path) / 1024, 1)
    runtime_logger.info("手动快照: %s (%s KB)", name, size_kb)
    return jsonify({"success": True, "file": name, "size_kb": size_kb,
                    "total": sum(payload["counts"].values())})


@bp.route("/api/backup/list")
def api_backup_list():
    """列出本地快照与存储目录"""
    items = []
    if os.path.isdir(BACKUP_DIR):
        for name in sorted(os.listdir(BACKUP_DIR), reverse=True):
            if not name.endswith(".json"):
                continue
            p = os.path.join(BACKUP_DIR, name)
            items.append({
                "file": name,
                "size_kb": round(os.path.getsize(p) / 1024, 1),
                "modified": datetime.fromtimestamp(os.path.getmtime(p)).strftime("%Y-%m-%d %H:%M"),
                "auto": name.startswith("auto-"),
            })
    return jsonify({"items": items, "dir": BACKUP_DIR, "storage": STORAGE_DIR})


@bp.route("/api/backup/reset", methods=["POST"])
def api_backup_reset():
    """清空学习进度（保留词库）"""
    from models.database import get_db
    with get_db() as conn:
        for t in BACKUP_TABLES:
            if t == "settings":
                continue
            conn.execute(f"DELETE FROM {t}")
    return jsonify({"success": True})
