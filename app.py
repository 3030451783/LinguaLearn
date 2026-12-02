# -*- coding: utf-8 -*-
"""LinguaLearn 多语言学习系统（英语 / 日语）- 主应用"""
import gzip
import json
import logging
import os
import shutil
import sys
import threading
import traceback
from datetime import datetime, timedelta
from logging.handlers import TimedRotatingFileHandler

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask import (
    Flask,
    got_request_exception,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)

from config import (
    APP_NAME,
    APP_NAME_CN,
    APP_VERSION,
    BACKUP_DIR,
    DATA_HOME,
    DB_PATH,
    EXAM_LEVELS,
    EXPORT_DIR,
    LANGUAGES,
    LEGACY_DB_FILENAME,
    LOG_DIR,
    RESOURCE_DIR,
    SECRET_KEY,
    STORAGE_DIR,
)
from models.database import (
    SCHEMA_VERSION,
    get_checkin_month,
    get_checkin_stats,
    get_current_level,
    get_due_review_words_for_quota,
    get_fsrs_stats,
    get_language,
    get_leech_words,
    get_listening_stats,
    get_mastered_words,
    get_new_words,
    get_next_due_review,
    get_reading_stats,
    get_review_card_stats,
    get_review_forecast,
    get_setting,
    get_speaking_stats,
    get_streak,
    get_study_history,
    get_today_progress,
    get_today_review_words,
    get_word_stats,
    get_wrong_question_stats,
    get_wrong_questions,
    init_db,
    set_setting,
)
from routes import register_blueprints
from routes.common import daily_plan, runtime_logger

app = Flask(
    __name__,
    template_folder=os.path.join(RESOURCE_DIR, "templates"),
    static_folder=os.path.join(RESOURCE_DIR, "static"),
)
app.secret_key = SECRET_KEY
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)

# 注册 /api/ 接口蓝图（URL 与拆分前保持一致）
register_blueprints(app)


@app.after_request
def _optimize_response(resp):
    """静态资源缓存头 + 安全响应头 + 文本响应 gzip 压缩"""
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    path = request.path
    if path.startswith("/static/vendor/"):
        resp.headers["Cache-Control"] = "public, max-age=2592000, immutable"
    elif path.startswith("/static/"):
        resp.headers["Cache-Control"] = "public, max-age=86400"
    elif path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    else:
        resp.headers["Cache-Control"] = "no-cache"

    if (
        resp.status_code == 200
        and not resp.direct_passthrough
        and "Content-Encoding" not in resp.headers
        and "gzip" in request.headers.get("Accept-Encoding", "")
        and resp.mimetype in (
            "text/html", "text/css", "text/javascript",
            "application/javascript", "application/json", "image/svg+xml",
        )
    ):
        data = resp.get_data()
        if len(data) > 1024:
            compressed = gzip.compress(data, 6)
            if len(compressed) < len(data):
                resp.set_data(compressed)
                resp.headers["Content-Encoding"] = "gzip"
                resp.headers["Content-Length"] = str(len(compressed))
    resp.headers.setdefault("Vary", "Accept-Encoding")
    return resp


def _setup_runtime_dirs():
    """创建运行数据目录并配置日志"""
    for d in (STORAGE_DIR, LOG_DIR, BACKUP_DIR, EXPORT_DIR):
        os.makedirs(d, exist_ok=True)

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"
    )

    # 按天轮转：INFO 及以上写 app.log，WARNING 及以上另写 error.log
    handler = TimedRotatingFileHandler(
        os.path.join(LOG_DIR, "app.log"),
        when="midnight", backupCount=14, encoding="utf-8"
    )
    handler.setFormatter(fmt)
    handler.setLevel(logging.INFO)

    error_handler = TimedRotatingFileHandler(
        os.path.join(LOG_DIR, "error.log"),
        when="midnight", backupCount=30, encoding="utf-8"
    )
    error_handler.setFormatter(fmt)
    error_handler.setLevel(logging.WARNING)

    logger = logging.getLogger("lingualearn")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        logger.addHandler(handler)
        logger.addHandler(error_handler)
    app.logger.handlers = [handler, error_handler]
    app.logger.setLevel(logging.INFO)
    return logger


_setup_runtime_dirs()


def _append_crash_log(exc_type, exc_value, exc_tb):
    """把未捕获异常写入 storage/logs/crash.log"""
    try:
        with open(os.path.join(LOG_DIR, "crash.log"), "a", encoding="utf-8") as f:
            f.write(f"\n==== {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ====\n")
            traceback.print_exception(exc_type, exc_value, exc_tb, file=f)
    except Exception:
        pass


def _setup_crash_log():
    """主线程 / 子线程 / Flask 请求异常统一落盘"""
    sys.excepthook = _append_crash_log

    def _thread_hook(args):
        _append_crash_log(args.exc_type, args.exc_value, args.exc_traceback)
    threading.excepthook = _thread_hook

    def _request_hook(sender, exception, **extra):
        _append_crash_log(type(exception), exception, exception.__traceback__)
    got_request_exception.connect(_request_hook, app)


_setup_crash_log()


@app.before_request
def _check_request_origin():
    """拒绝跨站写请求：带 Origin/Referer 且主机不一致时拦截（无头客户端放行）"""
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return None
    origin = request.headers.get("Origin") or request.headers.get("Referer")
    if not origin:
        return None
    from urllib.parse import urlparse

    host = urlparse(origin).netloc
    if host and host != request.host:
        return jsonify(success=False, error="跨站请求已被拒绝"), 403
    return None


_ERROR_PAGE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:#0f172a;color:#e2e8f0;font-family:system-ui,"Segoe UI","Microsoft YaHei",sans-serif}}
.box{{text-align:center;padding:48px}}
.code{{font-size:72px;font-weight:700;color:#38bdf8;margin:0}}
.msg{{font-size:16px;color:#94a3b8;margin:16px 0 28px}}
a{{color:#38bdf8;text-decoration:none;font-size:15px}}
a:hover{{text-decoration:underline}}
</style></head>
<body><div class="box"><p class="code">{code}</p>
<p class="msg">{msg}</p><a href="/">返回首页</a></div></body></html>"""


def _wants_json():
    return request.path.startswith("/api/")


@app.errorhandler(404)
def _handle_not_found(error):
    if _wants_json():
        return jsonify(success=False, error="接口不存在"), 404
    return _ERROR_PAGE.format(
        title="页面不存在", code="404", msg="你访问的页面不存在或已被移动。"
    ), 404


@app.errorhandler(500)
def _handle_server_error(error):
    if _wants_json():
        return jsonify(success=False, error="服务器内部错误"), 500
    return _ERROR_PAGE.format(
        title="服务器错误", code="500", msg="服务器出了点问题，请稍后重试。"
    ), 500


def _migrate_legacy_db():
    """旧版数据库（english_learner.db）迁移为 lingualearn.db"""
    if os.path.exists(DB_PATH):
        return
    candidates = [
        os.path.join(STORAGE_DIR, LEGACY_DB_FILENAME),
        os.path.join(DATA_HOME, LEGACY_DB_FILENAME),
    ]
    for legacy in candidates:
        if not os.path.exists(legacy):
            continue
        try:
            shutil.move(legacy, DB_PATH)
            for suffix in ("-wal", "-shm"):
                if os.path.exists(legacy + suffix):
                    shutil.move(legacy + suffix, DB_PATH + suffix)
            runtime_logger.info("数据库已迁移: %s -> %s", legacy, DB_PATH)
            return
        except Exception as e:
            runtime_logger.error("数据库迁移失败: %s", e)


_migrate_legacy_db()


def _auto_snapshot():
    """启动时自动快照：每天最多一次，保留最近 10 份"""
    try:
        today = datetime.now().strftime("%Y%m%d")
        target = os.path.join(BACKUP_DIR, f"auto-{today}.json")
        if os.path.exists(target):
            return
        from models.database import get_db

        tables = ["user_words", "study_logs", "settings", "listening_records",
                  "writing_records", "reading_records", "speaking_records",
                  "speaking_errors", "wrong_questions", "review_cards",
                  "ai_content", "review_logs", "dialogue_sessions"]
        data = {}
        with get_db() as conn:
            for t in tables:
                rows = conn.execute(f"SELECT * FROM {t}").fetchall()
                data[t] = [dict(r) for r in rows]

        payload = {
            "app": "lingualearn", "version": 3, "schema_version": SCHEMA_VERSION, "auto": True,
            "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "data": data,
        }
        with open(target, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)

        # 只保留最近 10 份自动快照
        autos = sorted(
            [x for x in os.listdir(BACKUP_DIR) if x.startswith("auto-") and x.endswith(".json")]
        )
        for old in autos[:-10]:
            os.remove(os.path.join(BACKUP_DIR, old))
        runtime_logger.info("自动快照已创建: %s", target)
    except Exception as e:
        runtime_logger.warning("自动快照失败: %s", e)


@app.context_processor
def inject_common_data():
    """向所有模板注入公共数据"""
    language = get_language()
    lang_info = LANGUAGES[language]
    exam_level = get_current_level(language)
    language_levels = {
        k: EXAM_LEVELS[k] for k in lang_info["levels"] if k in EXAM_LEVELS
    }
    stats = get_word_stats()
    streak = get_streak()
    return {
        "app_name": APP_NAME,
        "app_name_cn": APP_NAME_CN,
        "app_version": APP_VERSION,
        "language": language,
        "lang_info": lang_info,
        "lang_code": lang_info["code"],
        "all_languages": LANGUAGES,
        "exam_level": exam_level,
        "exam_info": EXAM_LEVELS.get(exam_level, {}),
        "stats": stats,
        "streak": streak,
        "all_exam_levels": language_levels,
        "onboarding_done": get_setting("onboarding_done", "0") == "1",
        "exam_levels_by_language": {
            code: {k: EXAM_LEVELS[k] for k in info["levels"] if k in EXAM_LEVELS}
            for code, info in LANGUAGES.items()
        },
        "get_setting": get_setting,
    }


# ==================== 页面路由 ====================

def _build_smart_plan(progress, fsrs_stats, card_stats, daily_new, daily_review):
    """规则驱动的今日任务顺序：错误复盘 → 到期复习 → 新词 → 拓展练习"""
    plan = []

    if card_stats["due"] > 0:
        plan.append({
            "icon": "🔁",
            "title": f"错误复盘 {card_stats['due']} 张",
            "url": url_for("review"),
        })

    review_left = max(0, min(fsrs_stats["due"], daily_review) - progress["review"])
    if review_left > 0:
        plan.append({
            "icon": "🔄",
            "title": f"复习到期词 {review_left} 个",
            "url": url_for("vocabulary", mode="review", start=1),
        })

    # 到期复习压力大时，自动减半新词量
    new_target = daily_new
    if fsrs_stats["due"] > daily_review:
        new_target = max(5, daily_new // 2)
    new_left = max(0, new_target - progress["new"])
    if new_left > 0:
        plan.append({
            "icon": "📚",
            "title": f"学习新词 {new_left} 个",
            "url": url_for("vocabulary", mode="new", start=1),
        })

    # 阅读 / 听力隔天交替，作为选做拓展
    if datetime.now().weekday() % 2 == 0:
        title, target = "拓展阅读 15 分钟", "reading"
    else:
        title, target = "拓展听力 15 分钟", "listening"
    plan.append({
        "icon": "✨",
        "title": title,
        "url": url_for(target),
        "optional": True,
    })
    return plan


@app.route("/")
def dashboard():
    """仪表盘首页"""
    history = get_study_history(30)
    # 给前端图表用的数据
    chart_data = []
    date_set = set()
    for h in history:
        date_set.add(h["date"])
    # 补齐日期
    today = datetime.now()
    for i in range(29, -1, -1):
        d = (today - timedelta(days=i)).strftime("%Y-%m-%d")
        found = next((h for h in history if h["date"] == d), None)
        chart_data.append({
            "date": d[5:],  # 显示 MM-DD
            "minutes": found["study_minutes"] if found else 0,
            "words": (found["new_words"] or 0) + (found["review_words"] or 0) if found else 0,
        })
    
    # 今日待复习数量
    stats = get_word_stats()
    review_count = stats["due_today"]
    new_count, daily_review = daily_plan()
    progress = get_today_progress()
    error_review_stats = get_review_card_stats()
    fsrs_stats = get_fsrs_stats()
    smart_plan = _build_smart_plan(
        progress, fsrs_stats, error_review_stats, new_count, daily_review
    )

    return render_template(
        "dashboard.html",
        chart_data=json.dumps(chart_data),
        review_count=review_count,
        new_count=new_count,
        wq_stats=get_wrong_question_stats(),
        error_review_stats=error_review_stats,
        fsrs_stats=fsrs_stats,
        smart_plan=smart_plan,
        forecast=get_review_forecast(7),
        speaking_stats=get_speaking_stats(),
        listening_stats=get_listening_stats(),
        reading_stats=get_reading_stats(),
        checkin_month=get_checkin_month(),
        checkin_stats=get_checkin_stats(),
    )


@app.route("/vocabulary")
def vocabulary():
    """背单词页面：先展示今日计划，开始后进入卡片学习"""
    mode = request.args.get("mode", "new")  # review / new
    if mode not in ("review", "new"):
        mode = "new"
    style = request.args.get("style", "card")  # card / spell
    if style not in ("card", "spell"):
        style = "card"

    daily_new, daily_review = daily_plan()
    started = request.args.get("start") == "1"
    progress = get_today_progress()

    # 今日计划页
    if not started:
        return render_template(
            "vocabulary.html",
            setup=True, mode=mode, style=style, words=[], no_more=False,
            daily_new=daily_new, daily_review=daily_review,
            today_progress=progress,
        )

    # 扣除今天已经学过的数量，只补足剩余目标
    quota_reached = False
    if mode == "new":
        remaining = max(0, daily_new - progress["new"])
        words = get_new_words(remaining) if remaining else []
    else:
        remaining = max(0, daily_review - progress["review"])
        words = get_due_review_words_for_quota(remaining)
        # 队列为空但仍有到期词，说明今天还没复习过的新到期词被额度挡住了；
        # 已复习过的学习步复现会被上面的函数放行，不会误报。
        quota_reached = not words and bool(get_today_review_words(1))

    if not words:
        if mode == "review":
            if quota_reached:
                message = "已达到每日复习上限，仍有到期单词。可在计划页提高复习上限。"
            else:
                message = "当前没有到期的复习词，学习步内的词到点后会自动出现。"
        else:
            message = "🎉 今天的新词已经学完了！"
        return render_template(
            "vocabulary.html",
            setup=False, words=[], mode=mode, style=style, no_more=True,
            daily_new=daily_new, daily_review=daily_review,
            today_progress=get_today_progress(),
            next_due=get_next_due_review(),
            message=message,
        )

    return render_template(
        "vocabulary.html",
        setup=False, words=words, mode=mode, style=style, no_more=False,
        daily_new=daily_new, daily_review=daily_review,
        today_progress=get_today_progress(),
    )


@app.route("/listening")
def listening():
    """听力练习页面"""
    return render_template("listening.html")


@app.route("/reading")
def reading():
    """阅读理解页面"""
    return render_template("reading.html")


@app.route("/writing")
def writing():
    """写作训练页面"""
    return render_template("writing.html")


@app.route("/speaking")
def speaking():
    """口语训练页面"""
    return render_template("speaking.html")


@app.route("/leeches")
def leeches():
    """顽固词专项页面"""
    mastered_q = request.args.get("mastered_q", "").strip()
    try:
        mastered_limit = int(request.args.get("mastered_limit", 30))
    except (TypeError, ValueError):
        mastered_limit = 30
    mastered_limit = max(10, min(200, mastered_limit))

    items = get_mastered_words(
        limit=mastered_limit + 1,
        query=mastered_q or None,
    )
    return render_template(
        "leeches.html",
        leeches=get_leech_words(limit=50),
        mastered_words=items[:mastered_limit],
        mastered_q=mastered_q,
        mastered_limit=mastered_limit,
        mastered_has_more=len(items) > mastered_limit,
    )


@app.route("/dialogue")
def dialogue():
    """场景化口语对话页面"""
    from services.ai_dialogue import scenario_options
    return render_template(
        "dialogue.html",
        scenarios=scenario_options(get_language()),
    )


@app.route("/review")
def review():
    """错题本页面"""
    return render_template(
        "review.html",
        wrong_list=get_wrong_questions(0),
        mastered_list=get_wrong_questions(1, 100),
        wq_stats=get_wrong_question_stats(),
    )


@app.route("/dictionary")
def dictionary():
    """词典工具页面"""
    return render_template("dictionary.html")


@app.route("/report")
def report():
    """学习周报页面"""
    from services.report import get_weekly_report
    return render_template("report.html", report=get_weekly_report(7))


# ==================== PWA ====================

@app.route("/manifest.json")
def pwa_manifest():
    return send_from_directory(os.path.join(RESOURCE_DIR, "static"), "manifest.json",
                               mimetype="application/manifest+json")


@app.route("/sw.js")
def pwa_service_worker():
    """Service Worker 必须从根路径提供，才能控制整个站点作用域"""
    resp = send_from_directory(os.path.join(RESOURCE_DIR, "static"), "sw.js",
                               mimetype="application/javascript")
    resp.headers["Cache-Control"] = "no-cache"
    resp.headers["Service-Worker-Allowed"] = "/"
    return resp


@app.route("/offline")
def offline():
    return render_template("offline.html")


def _audio_dirs():
    """听力音频查找顺序：exe 同级 audio → 上级 audio → 数据目录 → 内置资源"""
    dirs = []
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(sys.executable)
        dirs.append(os.path.join(exe_dir, "audio"))
        dirs.append(os.path.join(os.path.dirname(exe_dir), "audio"))
    dirs.append(os.path.join(DATA_HOME, "audio"))
    dirs.append(os.path.join(RESOURCE_DIR, "static", "audio"))
    return [d for d in dirs if os.path.isdir(d)]


@app.route("/static/audio/<path:filename>")
def serve_audio(filename):
    """听力音频优先从外置 audio 目录读取（单文件版音频不再打进 exe）"""
    for d in _audio_dirs():
        if os.path.isfile(os.path.join(d, filename)):
            return send_from_directory(d, filename)
    return send_from_directory(
        os.path.join(RESOURCE_DIR, "static", "audio"), filename
    )


@app.route("/health")
def health():
    """健康检查：数据库延迟、词库规模、音频文件数"""
    import time

    from models.database import get_db

    t0 = time.time()
    try:
        with get_db() as conn:
            words = conn.execute("SELECT COUNT(*) c FROM words").fetchone()["c"]
            learned = conn.execute("SELECT COUNT(*) c FROM user_words").fetchone()["c"]
        latency = round((time.time() - t0) * 1000, 1)
        status = "ok"
    except Exception as e:
        words = learned = 0
        latency = -1
        status = f"db_error: {e}"

    audio_dirs = _audio_dirs()
    audio_files = 0
    audio_bytes = 0
    for audio_dir in audio_dirs[:1]:
        for root, _, files in os.walk(audio_dir):
            for f in files:
                if f.endswith(".mp3"):
                    audio_files += 1
                    audio_bytes += os.path.getsize(os.path.join(root, f))

    return jsonify({
        "status": status,
        "db_latency_ms": latency,
        "words": words,
        "learned_words": learned,
        "audio_files": audio_files,
        "audio_mb": round(audio_bytes / 1024 / 1024, 1),
        "language": get_language(),
        "exam_level": get_current_level(),
        "server_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })


@app.route("/api/report/weekly")
def api_report_weekly():
    from services.report import get_weekly_report
    days = int(request.args.get("days", 7))
    return jsonify(get_weekly_report(days))



@app.route("/exam")
def exam():
    """模拟考试页面"""
    return render_template("exam.html")


@app.route("/settings", methods=["GET", "POST"])
def settings():
    """设置页面"""
    if request.method == "POST":
        language = request.form.get("language") or get_language()
        if language in LANGUAGES:
            set_setting("language", language)

        exam_level = request.form.get("exam_level") or get_current_level(language)
        if exam_level in LANGUAGES[language]["levels"]:
            set_setting(f"exam_level_{language}", exam_level)

        daily_new = request.form.get("daily_new", "30")
        daily_review = request.form.get("daily_review", "50")

        set_setting("daily_new", daily_new)
        set_setting("daily_review", daily_review)

        return redirect(url_for("settings", saved=1))
    
    saved = request.args.get("saved")
    from models.database import get_db
    with get_db() as conn:
        rows = conn.execute(
            "SELECT exam_level, COUNT(*) c FROM words GROUP BY exam_level"
        ).fetchall()
        word_bank_counts = {r["exam_level"]: r["c"] for r in rows}

    return render_template("settings.html", saved=saved,
                           word_bank_counts=word_bank_counts,
                           ja_voice=get_setting("tts_voice_ja", "roxy"))


@app.route("/onboarding", methods=["GET", "POST"])
def onboarding():
    """新手引导：语言 / 考试级别 / 每日目标 + 环境自检"""
    if request.method == "POST":
        if request.form.get("skip") != "1":
            language = request.form.get("language") or get_language()
            if language in LANGUAGES:
                set_setting("language", language)

            level = request.form.get("exam_level")
            if level in LANGUAGES[language]["levels"]:
                set_setting(f"exam_level_{language}", level)

            for key, low, high, default in (
                ("daily_new", 5, 200, 30),
                ("daily_review", 10, 500, 50),
            ):
                try:
                    value = int(request.form.get(key, default))
                except (TypeError, ValueError):
                    value = default
                set_setting(key, max(low, min(high, value)))

        set_setting("onboarding_done", "1")
        return redirect(url_for("dashboard"))

    return render_template(
        "onboarding.html",
        done=get_setting("onboarding_done", "0") == "1",
    )


# ==================== 启动 ====================

def _instance_running(port):
    """检测本机是否已有 LinguaLearn 实例在运行"""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data.get("status") == "ok" and "words" in data
    except Exception:
        return False


def _find_running_instance(start, attempts=10):
    """在端口区间内查找已在运行的实例"""
    for port in range(start, start + attempts):
        if _instance_running(port):
            return port
    return None


def _port_available(port):
    """端口是否可用（临时绑定探测）"""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _find_free_port(start, attempts=20):
    """从起始端口向后寻找一个可绑定端口"""
    for port in range(start, start + attempts):
        if _port_available(port):
            return port
    return start


def _ui_state_path():
    return os.path.join(STORAGE_DIR, "ui_state.json")


def _on_screen(x, y, width, height):
    """窗口落点是否在可见屏幕范围内（避免拔掉外接屏后窗口跑到屏幕外）"""
    if os.name != "nt":
        return True
    try:
        import ctypes
        u = ctypes.windll.user32
        vx, vy = u.GetSystemMetrics(76), u.GetSystemMetrics(77)
        vw, vh = u.GetSystemMetrics(78), u.GetSystemMetrics(79)
        return (
            x + 100 > vx
            and x < vx + vw - 100
            and y >= vy - 10
            and y < vy + vh - 80
            and width >= 1024
            and height >= 700
        )
    except Exception:
        return True


def _load_window_state():
    """读取上次窗口位置 / 尺寸，异常或越界时回退默认值"""
    state = {"width": 1280, "height": 860}
    try:
        with open(_ui_state_path(), encoding="utf-8") as f:
            data = json.load(f)
        width = max(1024, int(data.get("width", 1280)))
        height = max(700, int(data.get("height", 860)))
        x, y = data.get("x"), data.get("y")
        state.update(width=width, height=height)
        if isinstance(x, int) and isinstance(y, int) and _on_screen(x, y, width, height):
            state.update(x=x, y=y)
    except Exception:
        pass
    return state


def _save_window_state(window):
    """窗口关闭前把位置 / 尺寸写回 ui_state.json"""
    try:
        state = {
            "x": int(window.x),
            "y": int(window.y),
            "width": int(window.width),
            "height": int(window.height),
        }
        os.makedirs(STORAGE_DIR, exist_ok=True)
        with open(_ui_state_path(), "w", encoding="utf-8") as f:
            json.dump(state, f)
    except Exception as e:
        runtime_logger.warning("保存窗口位置失败: %s", e)


def _open_window(port):
    """用系统 WebView2 打开独立桌面窗口；组件不可用时返回 False"""
    try:
        import webview
    except Exception as e:
        runtime_logger.warning("桌面窗口组件不可用: %s", e)
        return False
    try:
        state = _load_window_state()
        window = webview.create_window(
            f"{APP_NAME_CN} {APP_NAME}",
            f"http://127.0.0.1:{port}",
            width=state["width"],
            height=state["height"],
            x=state.get("x"),
            y=state.get("y"),
            min_size=(1024, 700),
        )
        window.events.closing += _save_window_state
        webview.start()
        return True
    except Exception as e:
        runtime_logger.warning("桌面窗口启动失败: %s", e)
        return False


def _serve(port):
    app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False)


def _wait_ready(port, timeout=15.0):
    """等待本地服务就绪，避免窗口先于服务打开出现白屏"""
    import time
    import urllib.request
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/health", timeout=1
            ) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.2)
    return False


_SINGLE_INSTANCE_MUTEX = None


def _acquire_single_instance():
    """获取单实例锁：成功返回 True，已有实例在运行返回 False"""
    global _SINGLE_INSTANCE_MUTEX
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            kernel32.CreateMutexW.restype = ctypes.c_void_p
            kernel32.CreateMutexW.argtypes = [
                ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p
            ]
            handle = kernel32.CreateMutexW(
                None, False, "LinguaLearn_SingleInstance_Mutex"
            )
            if not handle:
                return True
            # ERROR_ALREADY_EXISTS = 183
            if kernel32.GetLastError() == 183:
                kernel32.CloseHandle(handle)
                return False
            _SINGLE_INSTANCE_MUTEX = handle
            return True
        except Exception:
            return True

    try:
        import fcntl

        handle = open(os.path.join(STORAGE_DIR, "app.lock"), "a+")
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        _SINGLE_INSTANCE_MUTEX = handle
        return True
    except Exception:
        return True


def _focus_existing_window():
    """把已在运行的 LinguaLearn 桌面窗口切到前台"""
    if os.name != "nt":
        return False
    try:
        import ctypes

        user32 = ctypes.windll.user32
        user32.FindWindowW.restype = ctypes.c_void_p
        user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
        hwnd = user32.FindWindowW(None, f"{APP_NAME_CN} {APP_NAME}")
        if not hwnd:
            return False
        user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def main():
    # 无控制台模式（windowed 打包）下 stdout/stderr 为 None，避免 print 报错
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(
                os.devnull, "w", encoding="utf-8", errors="replace"
            ))

    if os.name == "nt":
        # 控制台使用 UTF-8，避免中文日志乱码
        os.system("chcp 65001 >nul")
        # Python 的 stdout 编码在启动时已确定，需显式切换，避免中文/emoji 打印失败
        for stream in (sys.stdout, sys.stderr):
            if stream is not None and hasattr(stream, "reconfigure"):
                try:
                    stream.reconfigure(encoding="utf-8", errors="replace")
                except Exception:
                    pass

    base_port = int(os.environ.get("PORT", 5000))
    headless = (
        os.environ.get("LINGUALEARN_NO_BROWSER") == "1"
        or os.environ.get("ENGLISH_STUDY_NO_BROWSER") == "1"
    )

    # 单实例：已有实例则把它的窗口切到前台并退出，避免重复打开多个界面
    if not _acquire_single_instance():
        if _focus_existing_window():
            print(f"{APP_NAME} 已在运行，已切换到现有窗口")
        else:
            print(f"{APP_NAME} 已在运行（未找到窗口，可能仍在启动）")
        return

    # 兜底：旧版本实例（未加锁）已占用端口时，同样只切窗口、不再新开
    running_port = _find_running_instance(base_port)
    if running_port:
        print(f"{APP_NAME} 已在运行: http://127.0.0.1:{running_port}")
        _focus_existing_window()
        return

    # 端口被其他程序占用时自动顺延，避免后台线程 OSError 后浏览器白页
    port = _find_free_port(base_port)
    if port != base_port:
        runtime_logger.warning("端口 %s 被占用，改用 %s", base_port, port)

    init_db()
    _auto_snapshot()

    # 本地 AI（Ollama / 洛琪希语音）默认按需启动，空闲自动释放
    import atexit

    from services import ai_runtime
    if ai_runtime.warm_on_start():
        ai_runtime.warm_all()
    ai_runtime.start_idle_monitor()
    atexit.register(ai_runtime.shutdown)

    # 如果没有词库，提示初始化
    from models.database import get_db
    with get_db() as conn:
        count = conn.execute("SELECT COUNT(*) as cnt FROM words").fetchone()["cnt"]

    if count == 0:
        print("[!] 词库为空，正在初始化...")
        try:
            # 优先导入完整词表（CET / IELTS / TOEFL / GRE / JLPT）
            from data.import_wordlists import run as import_wordlists
            import_wordlists()
        except Exception as e:
            runtime_logger.error("完整词库导入失败，回退内置词库: %s", e)
            try:
                from init_wordbank import init_word_bank
                init_word_bank()
            except Exception as e2:
                runtime_logger.error("词库初始化失败: %s", e2)

    runtime_logger.info("服务启动 port=%s data_home=%s", port, DATA_HOME)

    print(f"\n{'='*50}")
    print(f"  {APP_NAME_CN} {APP_NAME} 已启动")
    print(f"  访问地址: http://127.0.0.1:{port}")
    print(f"  数据目录: {STORAGE_DIR}")
    print(f"  日志目录: {LOG_DIR}")
    print(f"{'='*50}\n")

    # 无窗口模式（测试 / 服务器场景）：直接前台运行 Flask
    if headless:
        _serve(port)
        return

    # 先启动本地服务，再开独立桌面窗口；窗口不可用时回退浏览器
    server = threading.Thread(target=_serve, args=(port,), daemon=True)
    server.start()
    if _wait_ready(port) and _open_window(port):
        return

    import webbrowser
    webbrowser.open(f"http://127.0.0.1:{port}")
    try:
        while server.is_alive():
            server.join(1.0)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
