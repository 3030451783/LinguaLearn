# -*- coding: utf-8 -*-
"""数据库层 - SQLite 封装"""
import glob
import json
import logging
import shutil
import sqlite3
import os
from datetime import datetime, timedelta
from contextlib import contextmanager

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import DB_PATH, BACKUP_DIR, LANGUAGES, DEFAULT_LANGUAGE


@contextmanager
def get_db():
    """数据库连接上下文管理器"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


SCHEMA_VERSION = 9


def _db_version():
    """读取现有数据库的 schema 版本；文件不存在或损坏时返回 None"""
    if not os.path.exists(DB_PATH):
        return None
    try:
        conn = sqlite3.connect(DB_PATH)
        try:
            return conn.execute("PRAGMA user_version").fetchone()[0]
        finally:
            conn.close()
    except sqlite3.Error:
        return None


def _backup_before_migration(version):
    """升级前用 SQLite 备份 API 生成完整快照"""
    try:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = os.path.join(BACKUP_DIR, f"pre-migrate-v{version}-{stamp}.db")
        src = sqlite3.connect(DB_PATH)
        try:
            dst = sqlite3.connect(target)
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        return target
    except Exception as e:
        logging.getLogger("lingualearn").warning("升级前备份失败: %s", e)
        return None


def _restore_backup(backup_path):
    """迁移失败时用备份覆盖数据库"""
    try:
        for suffix in ("", "-wal", "-shm"):
            path = DB_PATH + suffix
            if os.path.exists(path):
                os.remove(path)
        shutil.copy2(backup_path, DB_PATH)
        return True
    except Exception as e:
        logging.getLogger("lingualearn").error("回滚数据库失败: %s", e)
        return False


def _prune_migration_backups(keep=10):
    """只保留最近 10 份升级前备份"""
    try:
        files = sorted(glob.glob(os.path.join(BACKUP_DIR, "pre-migrate-*.db")))
        for old in files[:-keep]:
            os.remove(old)
    except Exception:
        pass


def init_db():
    """初始化数据库；旧库升级前自动备份，失败时回滚"""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    logger = logging.getLogger("lingualearn")

    version = _db_version()
    backup = None
    if version is not None and version < SCHEMA_VERSION:
        backup = _backup_before_migration(version)
        if backup:
            logger.info("数据库升级前已备份: %s", backup)

    try:
        _create_schema()
    except Exception:
        if backup and _restore_backup(backup):
            logger.error("数据库升级失败，已回滚到备份: %s", backup)
        raise
    else:
        _prune_migration_backups()


def _create_schema():
    """创建 / 升级数据库表结构"""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    
    with get_db() as conn:
        c = conn.cursor()
        
        # 单词表（所有词库）
        c.execute("""
            CREATE TABLE IF NOT EXISTS words (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word TEXT NOT NULL,
                phonetic TEXT,
                pos TEXT,           -- 词性
                meaning TEXT NOT NULL,
                example TEXT,
                example_cn TEXT,
                exam_level TEXT,    -- cet6 / ielts / toefl / jlpt_n5 ...
                language TEXT DEFAULT 'en',   -- en / ja
                UNIQUE(word, exam_level, language)
            )
        """)
        
        # 用户学习记录
        c.execute("""
            CREATE TABLE IF NOT EXISTS user_words (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word_id INTEGER NOT NULL,
                status TEXT DEFAULT 'new',     -- new / learning / mastered / skipped
                familiarity INTEGER DEFAULT 0,  -- 0-100 熟练度
                review_count INTEGER DEFAULT 0,
                correct_count INTEGER DEFAULT 0,
                wrong_count INTEGER DEFAULT 0,
                current_interval INTEGER DEFAULT 0,
                next_review TEXT,               -- ISO日期（兼容日历 / 预测）
                next_review_at TEXT,            -- 精确到分钟的到期时间
                learning_step INTEGER DEFAULT 0, -- 0=旧数据 1-3=学习步 4=已毕业
                last_review TEXT,
                added_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (word_id) REFERENCES words(id)
            )
        """)
        
        # 学习日志（打卡记录）
        c.execute("""
            CREATE TABLE IF NOT EXISTS study_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                study_minutes INTEGER DEFAULT 0,
                new_words INTEGER DEFAULT 0,
                review_words INTEGER DEFAULT 0,
                correct_rate REAL DEFAULT 0,
                exam_level TEXT,
                UNIQUE(date, exam_level)
            )
        """)
        
        # 用户设置
        c.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        
        # 听力练习记录
        c.execute("""
            CREATE TABLE IF NOT EXISTS listening_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                script_id TEXT,
                total_questions INTEGER,
                correct_count INTEGER,
                score REAL,
                language TEXT DEFAULT 'en',
                date TEXT DEFAULT (datetime('now','localtime'))
            )
        """)
        
        # 写作练习记录
        c.execute("""
            CREATE TABLE IF NOT EXISTS writing_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT,
                content TEXT,
                word_count INTEGER,
                score INTEGER,
                feedback TEXT,
                language TEXT DEFAULT 'en',
                date TEXT DEFAULT (datetime('now','localtime'))
            )
        """)
        
        # 阅读记录
        c.execute("""
            CREATE TABLE IF NOT EXISTS reading_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                passage_id TEXT,
                title TEXT,
                words_read INTEGER,
                reading_time INTEGER,   -- 秒
                questions_total INTEGER DEFAULT 0,
                questions_correct INTEGER DEFAULT 0,
                language TEXT DEFAULT 'en',
                date TEXT DEFAULT (datetime('now','localtime'))
            )
        """)
        
        # 口语评分记录
        c.execute("""
            CREATE TABLE IF NOT EXISTS speaking_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sentence TEXT NOT NULL,
                user_text TEXT,
                score INTEGER DEFAULT 0,
                category TEXT,
                difficulty TEXT,
                language TEXT DEFAULT 'en',
                date TEXT DEFAULT (datetime('now','localtime'))
            )
        """)
        
        # 错题本
        c.execute("""
            CREATE TABLE IF NOT EXISTS wrong_questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                user_answer TEXT,
                correct_answer TEXT,
                word TEXT,
                meaning TEXT,
                phonetic TEXT,
                source TEXT DEFAULT 'exam',
                exam_level TEXT,
                mastered INTEGER DEFAULT 0,
                review_count INTEGER DEFAULT 0,
                created_at TEXT DEFAULT (datetime('now'))
            )
        """)
        
        # AI 讲解缓存（单词 / 错题）
        c.execute("""
            CREATE TABLE IF NOT EXISTS ai_explanations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cache_key TEXT NOT NULL UNIQUE,
                kind TEXT NOT NULL,
                content TEXT NOT NULL,
                model TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            )
        """)

        # 口语错误记录（同一错误累计次数）
        c.execute("""
            CREATE TABLE IF NOT EXISTS speaking_errors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                language TEXT DEFAULT 'en',
                user_text TEXT NOT NULL,
                original TEXT NOT NULL,
                corrected TEXT NOT NULL,
                type TEXT,
                explanation TEXT,
                source TEXT DEFAULT 'chat',
                count INTEGER DEFAULT 1,
                created_at TEXT DEFAULT (datetime('now')),
                UNIQUE(language, original, corrected)
            )
        """)

        # 每周 AI 学习教练报告缓存
        c.execute("""
            CREATE TABLE IF NOT EXISTS ai_coach_reports (
                week_key TEXT PRIMARY KEY,
                content TEXT NOT NULL,
                model TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            )
        """)

        # 口语 / 写作错误驱动的复习卡
        c.execute("""
            CREATE TABLE IF NOT EXISTS review_cards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                language TEXT DEFAULT 'en',
                source TEXT DEFAULT 'speaking',   -- speaking / writing
                front TEXT NOT NULL,              -- 错误表达
                back TEXT NOT NULL,               -- 正确表达
                note TEXT,                        -- 简短说明
                source_ref TEXT,                   -- 场景 / 题目
                status TEXT DEFAULT 'pending',    -- pending / learning / mastered
                stage INTEGER DEFAULT 0,          -- 连续答对次数
                review_count INTEGER DEFAULT 0,
                next_review TEXT DEFAULT (date('now', 'localtime', '+1 day')),
                last_review TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                UNIQUE(language, source, front, back)
            )
        """)

        # AI 生成的分级阅读 / 听力材料缓存
        c.execute("""
            CREATE TABLE IF NOT EXISTS ai_content (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,               -- reading / listening
                language TEXT DEFAULT 'en',
                exam_level TEXT,
                title TEXT NOT NULL,
                category TEXT,
                payload TEXT NOT NULL,            -- 完整 JSON
                model TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            )
        """)

        # 每次复习的作答日志（用于真实保持率统计）
        c.execute("""
            CREATE TABLE IF NOT EXISTS review_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word_id INTEGER NOT NULL,
                language TEXT DEFAULT 'en',
                rating INTEGER NOT NULL,           -- 1=遗忘 2=模糊 3=认识
                interval_days INTEGER DEFAULT 0,   -- 距上次复习的天数
                is_first INTEGER DEFAULT 0,        -- 1=首次接触，不计入保持率
                source TEXT DEFAULT 'vocab',       -- vocab=背单词 exam=试卷作答
                learning_step INTEGER DEFAULT 0,   -- 本次复习前所处学习步：0/4=FSRS，1-3=学习步
                stability_before REAL DEFAULT 0,
                stability_after REAL DEFAULT 0,
                reviewed_at TEXT DEFAULT (datetime('now','localtime'))
            )
        """)

        # 场景化口语对话会话
        c.execute("""
            CREATE TABLE IF NOT EXISTS dialogue_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                language TEXT DEFAULT 'en',
                scenario TEXT DEFAULT 'restaurant',
                level TEXT,
                messages TEXT DEFAULT '[]',
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now'))
            )
        """)

        # ---- 兼容旧库：补齐 language 列 ----
        def ensure_column(table, column, ddl):
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            if column not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {ddl}")

        for t in ("words", "listening_records", "writing_records",
                  "reading_records", "speaking_records"):
            ensure_column(t, "language", "language TEXT DEFAULT 'en'")

        # ---- FSRS 调度字段（旧库自动补齐） ----
        ensure_column("user_words", "stability", "stability REAL DEFAULT 0")
        ensure_column("user_words", "difficulty", "difficulty REAL DEFAULT 5.0")
        ensure_column("user_words", "fsrs_state", "fsrs_state TEXT DEFAULT 'new'")
        ensure_column("user_words", "lapses", "lapses INTEGER DEFAULT 0")
        # ---- 遗忘曲线学习步（10 分钟 / 1 天 / 3 天） ----
        ensure_column("user_words", "next_review_at", "next_review_at TEXT")
        ensure_column("user_words", "learning_step", "learning_step INTEGER DEFAULT 0")

        # ---- AI 内容反馈 / 收藏 ----
        ensure_column("ai_content", "feedback", "feedback INTEGER DEFAULT 0")
        ensure_column("ai_content", "favorite", "favorite INTEGER DEFAULT 0")

        # ---- 复习日志：区分首次接触，保持率统计排除首次学习 ----
        ensure_column("review_logs", "is_first", "is_first INTEGER DEFAULT 0")
        # ---- 复习来源：vocab=背单词，exam=试卷作答 ----
        ensure_column("review_logs", "source", "source TEXT DEFAULT 'vocab'")
        # ---- 本次复习前的学习步：用于把学习步复习排除出 FSRS 保持率 ----
        ensure_column("review_logs", "learning_step", "learning_step INTEGER DEFAULT 0")

        c.execute("UPDATE words SET language='en' WHERE language IS NULL OR language=''")
        for t in ("listening_records", "writing_records",
                  "reading_records", "speaking_records"):
            c.execute(f"UPDATE {t} SET language='en' WHERE language IS NULL OR language=''")

        # ---- 高频查询索引（幂等创建） ----
        indexes = [
            "CREATE INDEX IF NOT EXISTS idx_words_level_lang ON words(exam_level, language)",
            "CREATE INDEX IF NOT EXISTS idx_words_lang ON words(language)",
            "CREATE INDEX IF NOT EXISTS idx_user_words_word ON user_words(word_id)",
            "CREATE INDEX IF NOT EXISTS idx_user_words_status ON user_words(status)",
            "CREATE INDEX IF NOT EXISTS idx_user_words_next_review ON user_words(next_review)",
            "CREATE INDEX IF NOT EXISTS idx_user_words_next_review_at ON user_words(next_review_at)",
            "CREATE INDEX IF NOT EXISTS idx_user_words_due ON user_words(status, next_review)",
            "CREATE INDEX IF NOT EXISTS idx_study_logs_date ON study_logs(date)",
            "CREATE INDEX IF NOT EXISTS idx_listening_lang_date ON listening_records(language, date)",
            "CREATE INDEX IF NOT EXISTS idx_writing_lang_date ON writing_records(language, date)",
            "CREATE INDEX IF NOT EXISTS idx_reading_lang_date ON reading_records(language, date)",
            "CREATE INDEX IF NOT EXISTS idx_reading_passage ON reading_records(passage_id)",
            "CREATE INDEX IF NOT EXISTS idx_speaking_lang_date ON speaking_records(language, date)",
            "CREATE INDEX IF NOT EXISTS idx_wrong_level ON wrong_questions(exam_level)",
            "CREATE INDEX IF NOT EXISTS idx_wrong_mastered ON wrong_questions(mastered)",
            "CREATE INDEX IF NOT EXISTS idx_wrong_created ON wrong_questions(created_at)",
            "CREATE INDEX IF NOT EXISTS idx_speaking_errors_lang_date ON speaking_errors(language, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_review_cards_due ON review_cards(language, status, next_review)",
            "CREATE INDEX IF NOT EXISTS idx_ai_content_scope ON ai_content(kind, language, exam_level)",
            "CREATE INDEX IF NOT EXISTS idx_review_logs_lang_time ON review_logs(language, reviewed_at)",
            "CREATE INDEX IF NOT EXISTS idx_review_logs_bucket ON review_logs(language, interval_days)",
            "CREATE INDEX IF NOT EXISTS idx_dialogue_lang_time ON dialogue_sessions(language, created_at)",
        ]
        for ddl in indexes:
            c.execute(ddl)

        # 记录 schema 版本，后续迁移按 PRAGMA user_version 递增
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version < 2:
            conn.execute("PRAGMA user_version = 2")

        if version < 3:
            # 旧数据迁移到 FSRS：用已有间隔作为初始稳定性，避免复习节奏被打乱
            conn.execute("""
                UPDATE user_words
                SET stability = MAX(1.0, COALESCE(current_interval, 0)),
                    difficulty = 5.0,
                    fsrs_state = CASE
                        WHEN status = 'mastered' THEN 'review'
                        WHEN status = 'learning' THEN 'learning'
                        ELSE 'new'
                    END
                WHERE COALESCE(stability, 0) <= 0
                  AND COALESCE(review_count, 0) > 0
            """)
            conn.execute("PRAGMA user_version = 3")

        if version < 4:
            # v4：新增 review_logs / dialogue_sessions 与 AI 内容反馈字段
            conn.execute("PRAGMA user_version = 4")

        if version < 5:
            # v5：复习日志新增 is_first，保持率排除首次学习
            conn.execute("PRAGMA user_version = 5")

        if version < 6:
            # v6：学习步 + 分钟级到期时间；旧数据 step=0 且 next_review_at 为空视为已毕业
            conn.execute("PRAGMA user_version = 6")

        if version < 7:
            # v7：复习日志新增 source，区分背单词与试卷作答（每日复习额度只算背单词）
            conn.execute("PRAGMA user_version = 7")

        if version < 8:
            # v8：复习日志记录学习步；清理试卷首次作答产生、但从未排期的“搁浅”卡
            conn.execute("""
                DELETE FROM user_words
                WHERE status='learning' AND learning_step=0
                  AND next_review IS NULL AND next_review_at IS NULL
            """)
            conn.execute("PRAGMA user_version = 8")

        if version < 9:
            # v9：旧版本的当天短间隔日志没有 learning_step，按学习步回填，
            # 避免它们被当成 FSRS 复习计入保持率。
            conn.execute("""
                UPDATE review_logs SET learning_step=1
                WHERE learning_step=0 AND interval_days=0 AND is_first=0
                  AND COALESCE(source, 'vocab')='vocab'
            """)
            conn.execute("PRAGMA user_version = 9")

        # 插入默认设置（级别按语言分别保存）
        c.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('language', 'en')")
        c.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('exam_level', 'cet6')")
        c.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('exam_level_en', 'cet6')")
        c.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('exam_level_ja', 'jlpt_n5')")
        c.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('daily_new', '30')")
        c.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('daily_review', '50')")

        # 旧版 exam_level 升级为 exam_level_en
        old = conn.execute("SELECT value FROM settings WHERE key='exam_level'").fetchone()
        cur_en = conn.execute("SELECT value FROM settings WHERE key='exam_level_en'").fetchone()
        if old and cur_en and cur_en["value"] == "cet6" and old["value"] in LANGUAGES["en"]["levels"]:
            c.execute("UPDATE settings SET value=? WHERE key='exam_level_en'", (old["value"],))


# ============ 单词相关操作 ============

def get_setting(key, default=None):
    with get_db() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key, value):
    with get_db() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value))
        )


# ============ 语言 / 级别 ============

def get_language():
    """当前学习语言：en / ja"""
    lang = get_setting("language", DEFAULT_LANGUAGE)
    return lang if lang in LANGUAGES else DEFAULT_LANGUAGE


def get_levels(language=None):
    """某语言下可选的全部级别"""
    lang = language if language in LANGUAGES else get_language()
    return list(LANGUAGES[lang]["levels"])


def get_current_level(language=None):
    """当前语言下选中的级别"""
    lang = language if language in LANGUAGES else get_language()
    level = get_setting(f"exam_level_{lang}")
    if not level:
        # 兼容旧版单一 exam_level 设置
        if lang == "en":
            level = get_setting("exam_level", LANGUAGES["en"]["default_level"])
        else:
            level = LANGUAGES[lang]["default_level"]
    if level not in LANGUAGES[lang]["levels"]:
        level = LANGUAGES[lang]["default_level"]
    return level


def _word_scope(language=None):
    """返回 (SQL 条件, 参数)：按语言限定词库范围，含自定义词库"""
    lang = language if language in LANGUAGES else get_language()
    levels = LANGUAGES[lang]["levels"]
    marks = ",".join("?" * len(levels))
    return lang, f"language=? AND exam_level IN ({marks}, 'custom')", [lang] + levels


def _due_clause(alias="uw"):
    """到期条件：优先用分钟级时间；旧数据没有分钟级时间时按日期到期"""
    return (
        f"(({alias}.next_review_at IS NOT NULL AND {alias}.next_review_at <= ?) "
        f"OR ({alias}.next_review_at IS NULL AND {alias}.next_review <= ?))"
    )


def _now_text():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def get_today_review_words(limit=50):
    """获取当前到期需要复习的单词（学习步按分钟判断，旧数据按日期）"""
    now_text = _now_text()
    today = now_text[:10]
    _, clause, params = _word_scope()

    with get_db() as conn:
        rows = conn.execute(f"""
            SELECT w.*, uw.id AS user_word_id, uw.status AS user_status,
                   uw.familiarity, uw.review_count, uw.correct_count,
                   uw.wrong_count, uw.current_interval, uw.next_review,
                   uw.next_review_at, uw.learning_step,
                   uw.last_review, uw.word_id
            FROM words w
            JOIN user_words uw ON w.id = uw.word_id
            WHERE uw.status IN ('learning', 'mastered')
              AND {_due_clause()}
              AND {clause}
            ORDER BY COALESCE(uw.next_review_at, uw.next_review || ' 00:00:00') ASC,
                     uw.current_interval ASC
            LIMIT ?
        """, [now_text, today] + params + [limit]).fetchall()
        return [dict(r) for r in rows]


def get_today_reviewed_word_ids():
    """今天已经复习过的单词 ID（只算背单词，不含试卷）"""
    today = _now_text()[:10]
    language = get_language()
    with get_db() as conn:
        rows = conn.execute("""
            SELECT DISTINCT word_id FROM review_logs
            WHERE language=? AND reviewed_at >= ? AND is_first=0
              AND COALESCE(source, 'vocab')='vocab'
        """, (language, today)).fetchall()
    return {r["word_id"] for r in rows}


def get_due_review_words_for_quota(remaining, max_total=2000):
    """按每日额度取到期词

    - 今天已经复习过的词再次到期（10 分钟 / 1 天学习步）：始终放行；
    - 今天还没复习过的到期词：最多取 remaining 个。
    """
    due = get_today_review_words(max_total)
    reviewed_today = get_today_reviewed_word_ids()
    remaining = max(0, int(remaining or 0))

    selected = []
    new_selected = 0
    for word in due:
        if word["word_id"] in reviewed_today:
            selected.append(word)
        elif new_selected < remaining:
            selected.append(word)
            new_selected += 1
    return selected


def get_new_words(limit=30):
    """获取新单词：完全没学过的，或只在试卷里见过但还没开始学习的"""
    _, clause, params = _word_scope()

    with get_db() as conn:
        rows = conn.execute(f"""
            SELECT w.* FROM words w
            WHERE {clause}
              AND NOT EXISTS (
                  SELECT 1 FROM user_words uw
                  WHERE uw.word_id = w.id AND uw.status != 'new'
              )
            ORDER BY
                (SELECT COUNT(*) FROM user_words uw2
                 WHERE uw2.word_id = w.id AND uw2.status = 'new') DESC,
                w.id ASC
            LIMIT ?
        """, params + [limit]).fetchall()
        return [dict(r) for r in rows]


def _elapsed_days(last_review):
    """距上次复习的天数（本地时间）"""
    if not last_review:
        return 0
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return max(
                0, (datetime.now() - datetime.strptime(str(last_review)[:19], fmt)).days
            )
        except ValueError:
            continue
    return 0


def mark_word_known(word_id, known=True, fuzzy=False):
    """标记单词认识/模糊/不认识：学习步（10 分钟 / 1 天 / 3 天）+ FSRS 混合调度"""
    from services import fsrs

    rating = 2 if fuzzy else (3 if known else 1)
    now = datetime.now()
    now_text = now.strftime("%Y-%m-%d %H:%M:%S")

    with get_db() as conn:
        word = conn.execute(
            "SELECT id FROM words WHERE id=?", (word_id,)
        ).fetchone()
        if not word:
            return None

        existing = conn.execute(
            "SELECT * FROM user_words WHERE word_id=?", (word_id,)
        ).fetchone()

        first_time = existing is None or existing["status"] == "new"
        stability = existing["stability"] if existing else 0
        difficulty = existing["difficulty"] if existing else 5.0
        last_review = existing["last_review"] if existing else None
        stability_before = stability or 0
        step = int(existing["learning_step"] or 0) if existing else 0
        next_review_at = existing["next_review_at"] if existing else None
        previous_review_date = existing["next_review"] if existing else None
        graduated = (not first_time) and fsrs.is_graduated(
            step, next_review_at, previous_review_date
        )
        # 旧数据懒迁移：只有日期排期、step=0 且稳定性不高的词，
        # 下一次复习先进入 10 分钟学习步，再走 1 天 / 3 天，而不是直接跳 FSRS。
        legacy_restart = (
            existing is not None
            and existing["status"] != "new"
            and step == 0
            and not next_review_at
            and bool(previous_review_date)
            and stability_before < 60
        )

        # 距上次复习的天数：用于保持率的分间隔统计
        elapsed_days = _elapsed_days(last_review)

        plan = fsrs.schedule(
            stability, difficulty, rating,
            last_review=last_review, first_time=first_time, now=now,
        )

        # ---- 决定学习步与下次到期时间 ----
        if first_time or rating == 1:
            # 新词首次作答 / 遗忘：回到第 1 步，10 分钟后
            new_step = 1
            due_at = now + timedelta(minutes=fsrs.learning_interval_minutes(1))
        elif legacy_restart and rating in (2, 3):
            # 旧词第一次进入新曲线：先补 10 分钟学习步
            new_step = 1
            due_at = now + timedelta(minutes=fsrs.learning_interval_minutes(1))
        elif not graduated:
            if rating == 2:
                # 模糊：停留当前学习步，重复当前间隔
                new_step = step
                due_at = now + timedelta(
                    minutes=fsrs.learning_interval_minutes(step)
                )
            elif plan["stability"] >= 60 or step >= fsrs.LEARNING_STEP_COUNT:
                # 完成 3 个学习步（或稳定度已足够）：毕业，交给 FSRS
                new_step = fsrs.GRADUATED_STEP
                delay_days = plan["interval"] if plan["interval"] > 0 else 1
                due_at = now + timedelta(days=delay_days)
            else:
                # 认识：进入下一步（10 分钟 → 1 天 → 3 天）
                new_step = step + 1
                due_at = now + timedelta(
                    minutes=fsrs.learning_interval_minutes(new_step)
                )
        else:
            # 已毕业：完全交给 FSRS 天间隔
            new_step = fsrs.GRADUATED_STEP
            if plan["interval"] > 0:
                due_at = now + timedelta(days=plan["interval"])
            else:
                # FSRS 给出 0 天（如“模糊”）时，10 分钟后再见
                due_at = now + timedelta(minutes=fsrs.learning_interval_minutes(1))

        interval = max(0, int(round((due_at - now).total_seconds() / 86400)))
        next_review = due_at.strftime("%Y-%m-%d")
        next_review_at_text = due_at.strftime("%Y-%m-%d %H:%M:%S")

        if rating == 1:
            familiarity_delta, status, wrong_inc, correct_inc, lapse_inc = -10, "learning", 1, 0, 1
        elif rating == 2:
            familiarity_delta, status, wrong_inc, correct_inc, lapse_inc = -5, "learning", 0, 0, 0
        else:
            familiarity_delta, wrong_inc, correct_inc, lapse_inc = 15, 0, 1, 0
            if new_step >= fsrs.GRADUATED_STEP:
                status = "mastered" if plan["stability"] >= 60 else "learning"
            else:
                status = "learning"

        if existing:
            conn.execute("""
                UPDATE user_words
                SET status=?,
                    familiarity=MAX(0, MIN(100, familiarity + ?)),
                    review_count=review_count + 1,
                    correct_count=correct_count + ?,
                    wrong_count=wrong_count + ?,
                    current_interval=?,
                    next_review=?, next_review_at=?, learning_step=?,
                    last_review=datetime('now','localtime'),
                    stability=?, difficulty=?, fsrs_state=?,
                    lapses=lapses + ?
                WHERE word_id=?
            """, (
                status, familiarity_delta, correct_inc, wrong_inc,
                interval, next_review, next_review_at_text, new_step,
                plan["stability"], plan["difficulty"],
                plan["state"], lapse_inc, word_id,
            ))
        else:
            familiarity = 20 if rating == 1 else (25 if rating == 2 else 50)
            conn.execute("""
                INSERT INTO user_words
                (word_id, status, familiarity, review_count, correct_count,
                 wrong_count, current_interval, next_review, next_review_at,
                 learning_step, last_review,
                 stability, difficulty, fsrs_state, lapses)
                VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, datetime('now','localtime'), ?, ?, ?, ?)
            """, (
                word_id, status, familiarity, correct_inc, wrong_inc,
                interval, next_review, next_review_at_text, new_step,
                plan["stability"], plan["difficulty"],
                plan["state"], lapse_inc,
            ))

        lang_row = conn.execute(
            "SELECT language FROM words WHERE id=?", (word_id,)
        ).fetchone()
        word_language = (lang_row["language"] if lang_row else None) or get_language()
        # 本次复习前所在的学习步：1-3 属于学习步，0/4 属于 FSRS 排期
        log_step = 0 if first_time else step
        conn.execute("""
            INSERT INTO review_logs
            (word_id, language, rating, interval_days, is_first, source,
             learning_step, stability_before, stability_after, reviewed_at)
            VALUES (?, ?, ?, ?, ?, 'vocab', ?, ?, ?, ?)
        """, (word_id, word_language, rating, elapsed_days,
              1 if first_time else 0, log_step, stability_before,
              plan["stability"], now_text))

        return {
            "next_review": next_review,
            "next_review_at": next_review_at_text,
            "next_label": fsrs.describe_due(due_at, now),
            "learning_step": new_step,
            "interval": interval,
            "status": status,
        }


def mark_word_mastered(word_id):
    """标记为熟识：不再进入日常复习"""
    with get_db() as conn:
        word = conn.execute(
            "SELECT id FROM words WHERE id=?", (word_id,)
        ).fetchone()
        if not word:
            return False

        existing = conn.execute(
            "SELECT id FROM user_words WHERE word_id=?", (word_id,)
        ).fetchone()
        if existing:
            conn.execute("""
                UPDATE user_words
                SET status='mastered', familiarity=100,
                    current_interval=90, next_review='2099-12-31',
                    next_review_at=NULL, learning_step=4,
                    stability=MAX(COALESCE(stability, 0), 90),
                    difficulty=COALESCE(difficulty, 5.0),
                    fsrs_state='review',
                    last_review=datetime('now','localtime')
                WHERE word_id=?
            """, (word_id,))
        else:
            conn.execute("""
                INSERT INTO user_words
                (word_id, status, familiarity, review_count, correct_count,
                 current_interval, next_review, next_review_at, learning_step,
                 last_review, stability, difficulty, fsrs_state)
                VALUES (?, 'mastered', 100, 1, 1, 90, '2099-12-31', NULL, 4,
                        datetime('now','localtime'), 90, 5.0, 'review')
            """, (word_id,))
        return True


def get_today_progress():
    """今日已学新词 / 已复习单词数（同一单词多次学习步只计 1 个）"""
    today = datetime.now().strftime("%Y-%m-%d")
    exam_level = get_current_level()
    language = get_language()
    with get_db() as conn:
        row = conn.execute(
            "SELECT new_words, review_words FROM study_logs WHERE date=? AND exam_level=?",
            (today, exam_level)
        ).fetchone()
        reviewed = conn.execute("""
            SELECT COUNT(DISTINCT rl.word_id) AS cnt
            FROM review_logs rl
            WHERE rl.language=? AND rl.reviewed_at >= ?
              AND rl.is_first=0 AND COALESCE(rl.source, 'vocab')='vocab'
        """, (language, today)).fetchone()["cnt"]
    return {
        "new": row["new_words"] if row else 0,
        "review": reviewed or 0,
    }


def get_word_stats():
    """获取当前语言的单词学习统计"""
    _, clause, params = _word_scope()

    with get_db() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) as cnt FROM words w WHERE {clause}", params
        ).fetchone()["cnt"]

        learned = conn.execute(f"""
            SELECT COUNT(*) as cnt FROM user_words uw
            JOIN words w ON w.id = uw.word_id
            WHERE {clause} AND uw.status != 'new'
        """, params).fetchone()["cnt"]

        mastered = conn.execute(f"""
            SELECT COUNT(*) as cnt FROM user_words uw
            JOIN words w ON w.id = uw.word_id
            WHERE {clause} AND uw.status = 'mastered'
        """, params).fetchone()["cnt"]

        learning = conn.execute(f"""
            SELECT COUNT(*) as cnt FROM user_words uw
            JOIN words w ON w.id = uw.word_id
            WHERE {clause} AND uw.status = 'learning'
        """, params).fetchone()["cnt"]

        # 今日待复习（学习步按分钟判断）
        now_text = _now_text()
        due_today = conn.execute(f"""
            SELECT COUNT(*) as cnt FROM user_words uw
            JOIN words w ON w.id = uw.word_id
            WHERE {clause} AND uw.status != 'new' AND {_due_clause()}
        """, params + [now_text, now_text[:10]]).fetchone()["cnt"]
        
        return {
            "total": total,
            "learned": learned,
            "mastered": mastered,
            "learning": learning,
            "due_today": due_today,
            "progress": round(learned / total * 100, 1) if total > 0 else 0,
        }


def get_fsrs_stats():
    """当前语言 FSRS 调度概况，用于仪表盘与 AI 教练"""
    _, clause, params = _word_scope()
    now_text = _now_text()

    with get_db() as conn:
        row = conn.execute(f"""
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN uw.status = 'mastered' THEN 1 ELSE 0 END) AS mastered,
                   SUM(CASE WHEN uw.status = 'learning' THEN 1 ELSE 0 END) AS learning,
                   SUM(CASE WHEN uw.status != 'new' AND {_due_clause()} THEN 1 ELSE 0 END) AS due,
                   SUM(COALESCE(uw.lapses, 0)) AS lapses,
                   AVG(CASE WHEN uw.stability > 0 THEN uw.stability END) AS avg_stability,
                   AVG(CASE WHEN uw.difficulty > 0 THEN uw.difficulty END) AS avg_difficulty
            FROM user_words uw
            JOIN words w ON w.id = uw.word_id
            WHERE {clause}
        """, [now_text, now_text[:10]] + params).fetchone()

    return {
        "total": row["total"] or 0,
        "mastered": row["mastered"] or 0,
        "learning": row["learning"] or 0,
        "due": row["due"] or 0,
        "lapses": row["lapses"] or 0,
        "avg_stability": round(row["avg_stability"] or 0, 1),
        "avg_difficulty": round(row["avg_difficulty"] or 0, 2),
    }


# ============ 顽固词（反复遗忘） ============

def get_leech_words(limit=20, min_lapses=2):
    """反复遗忘 / 答错的词：遗忘 ≥ min_lapses 次或答错 ≥ 3 次"""
    _, clause, params = _word_scope()
    with get_db() as conn:
        rows = conn.execute(f"""
            SELECT w.*, uw.id AS user_word_id, uw.status, uw.lapses,
                   uw.wrong_count, uw.review_count, uw.familiarity,
                   uw.current_interval, uw.next_review, uw.next_review_at,
                   uw.learning_step, uw.last_review
            FROM words w
            JOIN user_words uw ON w.id = uw.word_id
            WHERE {clause}
              AND uw.status != 'mastered'
              AND (COALESCE(uw.lapses, 0) >= ? OR COALESCE(uw.wrong_count, 0) >= 3)
            ORDER BY COALESCE(uw.lapses, 0) DESC,
                     COALESCE(uw.wrong_count, 0) DESC,
                     uw.id DESC
            LIMIT ?
        """, params + [max(1, int(min_lapses)), max(1, int(limit))]).fetchall()
        return [dict(r) for r in rows]


def get_mastered_words(limit=30, query=None):
    """已掌握词列表，用于手动恢复复习；支持按单词/释义搜索"""
    _, clause, params = _word_scope()
    conditions = [clause, "uw.status = 'mastered'"]
    query_params = list(params)
    if query:
        like = f"%{query}%"
        conditions.append("(w.word LIKE ? OR w.meaning LIKE ?)")
        query_params += [like, like]
    where = " AND ".join(conditions)

    with get_db() as conn:
        rows = conn.execute(f"""
            SELECT w.*, uw.id AS user_word_id, uw.status, uw.lapses,
                   uw.wrong_count, uw.review_count, uw.familiarity,
                   uw.current_interval, uw.next_review, uw.next_review_at,
                   uw.learning_step, uw.last_review
            FROM words w
            JOIN user_words uw ON w.id = uw.word_id
            WHERE {where}
            ORDER BY uw.last_review DESC, uw.familiarity DESC, uw.id DESC
            LIMIT ?
        """, query_params + [max(1, int(limit))]).fetchall()
        return [dict(r) for r in rows]


def reset_word_schedule(word_id):
    """重置顽固词排期：立即回到第 1 个学习步（10 分钟节奏）"""
    now_text = _now_text()
    with get_db() as conn:
        cur = conn.execute("""
            UPDATE user_words
            SET status='learning', stability=0, difficulty=5.0, lapses=0,
                current_interval=0, next_review=?, next_review_at=?,
                learning_step=1, last_review=NULL,
                fsrs_state='learning',
                familiarity=MIN(COALESCE(familiarity, 0), 30)
            WHERE word_id=?
        """, (now_text[:10], now_text, word_id))
        return cur.rowcount > 0


def pause_word(word_id):
    """暂时搁置一个顽固词，不再进入复习队列"""
    with get_db() as conn:
        cur = conn.execute("""
            UPDATE user_words
            SET status='skipped', next_review=NULL, next_review_at=NULL,
                current_interval=0
            WHERE word_id=?
        """, (word_id,))
        return cur.rowcount > 0


def get_next_due_review():
    """当前语言最近一个尚未到点的学习步 / 复习安排"""
    from services import fsrs

    now_text = _now_text()
    _, clause, params = _word_scope()
    with get_db() as conn:
        row = conn.execute(f"""
            SELECT MIN(uw.next_review_at) AS next_at
            FROM user_words uw
            JOIN words w ON w.id = uw.word_id
            WHERE {clause} AND uw.status IN ('learning', 'mastered')
              AND uw.next_review_at IS NOT NULL AND uw.next_review_at > ?
        """, params + [now_text]).fetchone()
    if not row or not row["next_at"]:
        return None
    try:
        due_at = datetime.strptime(row["next_at"], "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return None
    return {
        "at": row["next_at"],
        "label": fsrs.describe_due(due_at),
    }


def get_review_queue_status():
    """当前可复习数量、被每日上限挡住的到期数量、下一个学习步时间"""
    due = get_today_review_words(2000)
    reviewed_today = get_today_reviewed_word_ids()
    progress = get_today_progress()
    daily_review = int(get_setting("daily_review", 50) or 50)
    remaining = max(0, daily_review - progress["review"])

    selected = 0
    new_selected = 0
    blocked = 0
    for word in due:
        if word["word_id"] in reviewed_today:
            selected += 1
        elif new_selected < remaining:
            selected += 1
            new_selected += 1
        else:
            blocked += 1

    return {
        "due": selected,
        "blocked": blocked,
        "next": get_next_due_review(),
    }


# ============ 真实记忆保持率 ============

RETENTION_BUCKETS = (
    (0, 1, "0-1 天"),
    (2, 3, "2-3 天"),
    (4, 7, "4-7 天"),
    (8, 14, "8-14 天"),
    (15, 30, "15-30 天"),
    (31, None, "30 天+"),
)


def _retention_bucket(interval_days):
    days = max(0, int(interval_days or 0))
    for _, high, label in RETENTION_BUCKETS:
        if high is None or days <= high:
            return label
    return RETENTION_BUCKETS[-1][2]


def _retention_suggestion(buckets, total, retention):
    if total < 10:
        return "样本还少，继续完成每日复习，数据会更可靠。"
    weak = [b for b in buckets if b["count"] >= 5 and b["retention"] < 75]
    if weak:
        item = min(weak, key=lambda x: x["retention"])
        return (f"{item['label']}间隔的保持率只有 {item['retention']}%，"
                "建议缩短复习间隔，或增加该区间单词的专项练习。")
    if retention >= 90:
        return "整体保持率很好，可以适当延长复习间隔，把时间留给新词。"
    if retention >= 80:
        return "保持率良好，维持当前节奏即可。"
    return "保持率偏低，建议减少每日新词量，优先保证复习完成度。"


def get_retention_stats(days=30, language=None):
    """按复习间隔分桶统计真实保持率"""
    lang = language or get_language()
    days = max(1, min(365, int(days)))
    start = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

    buckets = {
        label: {"label": label, "count": 0, "success": 0, "fuzzy": 0, "fail": 0}
        for _, _, label in RETENTION_BUCKETS
    }
    total = success = fuzzy = fail = 0

    with get_db() as conn:
        rows = conn.execute("""
            SELECT interval_days, rating FROM review_logs
            WHERE language=? AND reviewed_at >= ? AND is_first=0
              AND COALESCE(source, 'vocab')='vocab'
              AND COALESCE(learning_step, 0) NOT IN (1, 2, 3)
        """, (lang, start)).fetchall()

    for row in rows:
        rating = int(row["rating"] or 0)
        item = buckets[_retention_bucket(row["interval_days"])]
        item["count"] += 1
        total += 1
        if rating >= 3:
            success += 1
            item["success"] += 1
        elif rating == 2:
            fuzzy += 1
            item["fuzzy"] += 1
        else:
            fail += 1
            item["fail"] += 1

    result = []
    for _, _, label in RETENTION_BUCKETS:
        item = buckets[label]
        item["retention"] = (
            round(item["success"] / item["count"] * 100, 1) if item["count"] else 0
        )
        result.append(item)

    retention = round(success / total * 100, 1) if total else 0
    return {
        "days": days,
        "total": total,
        "success": success,
        "fuzzy": fuzzy,
        "fail": fail,
        "retention": retention,
        "buckets": result,
        "suggestion": _retention_suggestion(result, total, retention),
    }


def get_review_forecast(days=7):
    """未来 N 天复习量预测（FSRS 单词 + 错误复习卡）

    逾期任务统一计入今天，并单独返回逾期数量，方便提前平衡学习量。
    """
    language, clause, params = _word_scope()
    days = max(1, min(14, int(days)))
    today = datetime.now().date()
    start = today.isoformat()
    end = (today + timedelta(days=days - 1)).isoformat()

    word_counts, card_counts = {}, {}
    overdue_words = overdue_cards = 0

    with get_db() as conn:
        rows = conn.execute(f"""
            SELECT uw.next_review AS d, COUNT(*) AS c
            FROM user_words uw
            JOIN words w ON w.id = uw.word_id
            WHERE {clause} AND uw.status != 'new'
              AND uw.next_review IS NOT NULL AND uw.next_review <= ?
            GROUP BY uw.next_review
        """, params + [end]).fetchall()
        for row in rows:
            key = str(row["d"])[:10]
            if key < start:
                overdue_words += row["c"]
            else:
                word_counts[key] = word_counts.get(key, 0) + row["c"]

        rows = conn.execute("""
            SELECT next_review AS d, COUNT(*) AS c
            FROM review_cards
            WHERE language=? AND status IN ('pending', 'learning')
              AND next_review IS NOT NULL AND next_review <= ?
            GROUP BY next_review
        """, (language, end)).fetchall()
        for row in rows:
            key = str(row["d"])[:10]
            if key < start:
                overdue_cards += row["c"]
            else:
                card_counts[key] = card_counts.get(key, 0) + row["c"]

    weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    result = []
    for i in range(days):
        day = today + timedelta(days=i)
        key = day.isoformat()
        label = "今天" if i == 0 else ("明天" if i == 1 else weekdays[day.weekday()])
        words = word_counts.get(key, 0) + (overdue_words if i == 0 else 0)
        cards = card_counts.get(key, 0) + (overdue_cards if i == 0 else 0)
        result.append({
            "date": key,
            "label": label,
            "words": words,
            "cards": cards,
            "total": words + cards,
        })

    max_total = max((item["total"] for item in result), default=0)
    for item in result:
        item["word_pct"] = max(6, round(item["words"] / max_total * 100)) if item["words"] and max_total else 0
        item["card_pct"] = max(6, round(item["cards"] / max_total * 100)) if item["cards"] and max_total else 0

    return {
        "days": result,
        "overdue": {"words": overdue_words, "cards": overdue_cards},
        "total": sum(item["total"] for item in result),
        "max_total": max_total,
    }


# ============ 学习日志 ============

def log_study(minutes=0, new_words=0, review_words=0, correct_rate=0):
    """记录今日学习"""
    today = datetime.now().strftime("%Y-%m-%d")
    exam_level = get_current_level()
    
    with get_db() as conn:
        existing = conn.execute(
            "SELECT * FROM study_logs WHERE date=? AND exam_level=?",
            (today, exam_level)
        ).fetchone()
        
        if existing:
            conn.execute("""
                UPDATE study_logs 
                SET study_minutes=study_minutes+?,
                    new_words=new_words+?,
                    review_words=review_words+?,
                    correct_rate=?
                WHERE date=? AND exam_level=?
            """, (minutes, new_words, review_words, correct_rate, today, exam_level))
        else:
            conn.execute("""
                INSERT INTO study_logs 
                (date, study_minutes, new_words, review_words, correct_rate, exam_level)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (today, minutes, new_words, review_words, correct_rate, exam_level))


def get_study_history(days=30):
    """获取过去N天的学习记录"""
    exam_level = get_current_level()
    start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    
    with get_db() as conn:
        rows = conn.execute("""
            SELECT * FROM study_logs 
            WHERE date >= ? AND exam_level=?
            ORDER BY date ASC
        """, (start_date, exam_level)).fetchall()
        return [dict(r) for r in rows]


def get_streak():
    """获取连续打卡天数"""
    exam_level = get_current_level()
    
    with get_db() as conn:
        rows = conn.execute("""
            SELECT date FROM study_logs 
            WHERE exam_level=? AND study_minutes > 0
            ORDER BY date DESC
        """, (exam_level,)).fetchall()
        
        if not rows:
            return 0
        
        streak = 0
        check_date = datetime.now().date()
        
        for row in rows:
            row_date = datetime.strptime(row["date"], "%Y-%m-%d").date()
            if row_date == check_date:
                streak += 1
                check_date -= timedelta(days=1)
            elif row_date < check_date:
                break
        
        return streak


# ============ 导入词库 ============

def import_words_from_json(words_data, exam_level, language="en"):
    """从 JSON 数据批量导入单词"""
    with get_db() as conn:
        for w in words_data:
            conn.execute("""
                INSERT OR IGNORE INTO words
                (word, phonetic, pos, meaning, example, example_cn, exam_level, language)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                w.get("word", ""),
                w.get("phonetic", ""),
                w.get("pos", ""),
                w.get("meaning", ""),
                w.get("example", ""),
                w.get("example_cn", ""),
                exam_level,
                language,
            ))


# ============ 词典查询 ============

def search_dict(query, limit=50):
    """本地词库模糊搜索"""
    if not query:
        return []
    _, clause, params = _word_scope()
    like = f"%{query.strip()}%"
    with get_db() as conn:
        rows = conn.execute(f"""
            SELECT * FROM words
            WHERE {clause} AND (word LIKE ? OR meaning LIKE ? OR phonetic LIKE ?)
            ORDER BY CASE WHEN word = ? THEN 0 WHEN word LIKE ? THEN 1 ELSE 2 END, length(word)
            LIMIT ?
        """, params + [like, like, like, query.strip(), f"{query.strip()}%", limit]).fetchall()
        return [dict(r) for r in rows]


def get_random_words(count=1, exclude_ids=None):
    """随机抽取单词（用于出题）"""
    _, clause, params = _word_scope()
    exclude_ids = exclude_ids or []
    with get_db() as conn:
        if exclude_ids:
            ph = ",".join("?" * len(exclude_ids))
            rows = conn.execute(
                f"SELECT * FROM words WHERE {clause} AND id NOT IN ({ph}) ORDER BY RANDOM() LIMIT ?",
                params + list(exclude_ids) + [count]
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT * FROM words WHERE {clause} ORDER BY RANDOM() LIMIT ?",
                params + [count]
            ).fetchall()
        return [dict(r) for r in rows]


# ============ 错题本 ============

def add_wrong_question(question, user_answer, correct_answer, word="", meaning="",
                       phonetic="", source="exam"):
    """记录一道错题（同一题目+答案不重复入库）"""
    exam_level = get_current_level()
    with get_db() as conn:
        existing = conn.execute("""
            SELECT id FROM wrong_questions
            WHERE question=? AND user_answer=? AND correct_answer=? AND mastered=0
        """, (question, user_answer, correct_answer)).fetchone()
        if existing:
            return existing["id"]
        cur = conn.execute("""
            INSERT INTO wrong_questions
            (question, user_answer, correct_answer, word, meaning, phonetic, source, exam_level)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (question, user_answer, correct_answer, word, meaning, phonetic, source, exam_level))
        return cur.lastrowid


def get_wrong_questions(mastered=0, limit=200):
    """获取错题列表"""
    exam_level = get_current_level()
    with get_db() as conn:
        rows = conn.execute("""
            SELECT * FROM wrong_questions
            WHERE exam_level=? AND mastered=?
            ORDER BY created_at DESC
            LIMIT ?
        """, (exam_level, mastered, limit)).fetchall()
        return [dict(r) for r in rows]


def get_wrong_question_stats():
    """错题统计"""
    exam_level = get_current_level()
    with get_db() as conn:
        total = conn.execute(
            "SELECT COUNT(*) c FROM wrong_questions WHERE exam_level=?", (exam_level,)
        ).fetchone()["c"]
        mastered = conn.execute(
            "SELECT COUNT(*) c FROM wrong_questions WHERE exam_level=? AND mastered=1", (exam_level,)
        ).fetchone()["c"]
        return {"total": total, "unmastered": total - mastered, "mastered": mastered}


def mark_wrong_mastered(qid, mastered=1):
    """标记错题已掌握"""
    with get_db() as conn:
        conn.execute(
            "UPDATE wrong_questions SET mastered=?, review_count=review_count+1 WHERE id=?",
            (1 if mastered else 0, qid)
        )


def delete_wrong_question(qid):
    with get_db() as conn:
        conn.execute("DELETE FROM wrong_questions WHERE id=?", (qid,))


# ============ 口语记录 ============

def save_speaking_record(sentence, user_text, score, category="", difficulty="", language=None):
    lang = language or get_language()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as conn:
        cur = conn.execute("""
            INSERT INTO speaking_records
            (sentence, user_text, score, category, difficulty, language, date)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (sentence, user_text, int(score), category, difficulty, lang, now))
        return cur.lastrowid


def get_speaking_stats(language=None):
    """口语练习统计（按语言）"""
    lang = language or get_language()
    with get_db() as conn:
        total = conn.execute("SELECT COUNT(*) c FROM speaking_records WHERE language=?", (lang,)).fetchone()["c"]
        avg = conn.execute("SELECT AVG(score) a FROM speaking_records WHERE language=?", (lang,)).fetchone()["a"]
        best = conn.execute("SELECT MAX(score) b FROM speaking_records WHERE language=?", (lang,)).fetchone()["b"]
        today_str = datetime.now().strftime("%Y-%m-%d")
        today = conn.execute(
            "SELECT COUNT(*) c FROM speaking_records WHERE language=? AND date(date)=?", (lang, today_str)
        ).fetchone()["c"]
        rows = conn.execute("""
            SELECT date(date) d, ROUND(AVG(score),1) avg_score, COUNT(*) cnt
            FROM speaking_records WHERE language=?
            GROUP BY date(date) ORDER BY d DESC LIMIT 7
        """, (lang,)).fetchall()
        trend = [dict(r) for r in reversed(rows)]
        weak = conn.execute("""
            SELECT sentence, ROUND(AVG(score),1) avg_score, COUNT(*) cnt
            FROM speaking_records WHERE language=? GROUP BY sentence
            ORDER BY avg_score ASC LIMIT 3
        """, (lang,)).fetchall()
        return {
            "total": total,
            "avg": round(avg, 1) if avg else 0,
            "best": best or 0,
            "today": today,
            "trend": trend,
            "weak": [dict(r) for r in weak],
        }


# ============ AI 讲解缓存 ============

def get_cached_explanation(cache_key):
    """读取缓存的 AI 讲解"""
    with get_db() as conn:
        row = conn.execute(
            "SELECT content, model, created_at FROM ai_explanations WHERE cache_key=?",
            (cache_key,)
        ).fetchone()
        return dict(row) if row else None


def save_explanation(cache_key, kind, content, model=""):
    """写入 / 刷新 AI 讲解缓存"""
    with get_db() as conn:
        conn.execute("""
            INSERT INTO ai_explanations (cache_key, kind, content, model)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                content=excluded.content,
                model=excluded.model,
                created_at=datetime('now')
        """, (cache_key, kind, content, model))


# ============ 口语错误 ============

def save_speaking_errors(language, user_text, errors, source="chat", card_source="speaking"):
    """写入口语错误，同一错误累计出现次数；返回写入条数"""
    saved = 0
    with get_db() as conn:
        for e in (errors or [])[:8]:
            original = (e.get("original") or "").strip()
            corrected = (e.get("corrected") or "").strip()
            if not original or not corrected or original == corrected:
                continue
            explanation = (e.get("explanation") or "").strip()
            created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute("""
                INSERT INTO speaking_errors
                (language, user_text, original, corrected, type, explanation, source, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(language, original, corrected) DO UPDATE SET
                    count = count + 1,
                    created_at = excluded.created_at,
                    explanation = excluded.explanation
            """, (
                language, user_text[:500], original[:300], corrected[:300],
                (e.get("type") or "")[:20], explanation[:300], source, created_at,
            ))
            # 同一错误自动生成复习卡，次日进入错误复盘队列
            _upsert_review_card(
                conn, language, card_source, original, corrected,
                explanation, user_text[:120],
            )
            saved += 1
    return saved


def get_top_speaking_errors(language=None, days=7, limit=5):
    """近 N 天高频口语错误"""
    lang = language or get_language()
    start = (datetime.now() - timedelta(days=max(1, days) - 1)).strftime("%Y-%m-%d")
    with get_db() as conn:
        rows = conn.execute("""
            SELECT original, corrected, type, explanation, count
            FROM speaking_errors
            WHERE language=? AND created_at >= ?
            ORDER BY count DESC, created_at DESC
            LIMIT ?
        """, (lang, start, limit)).fetchall()
        return [dict(r) for r in rows]


# ============ 错误驱动复习卡 ============

CARD_INTERVALS = (1, 3)  # 连续答对后的间隔；第 3 次答对转为已掌握


def _upsert_review_card(conn, language, source, front, back, note="", source_ref=""):
    front = (front or "").strip()
    back = (back or "").strip()
    if not front or not back or front == back:
        return False
    # 用本地日期而非 SQLite 的 UTC 日期，避免凌晨 0-8 点创建的卡片当天就进队列
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    conn.execute("""
        INSERT INTO review_cards
        (language, source, front, back, note, source_ref, next_review)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(language, source, front, back) DO UPDATE SET
            note = excluded.note,
            source_ref = excluded.source_ref,
            status = 'pending',
            stage = 0,
            next_review = ?
    """, (language, source, front[:300], back[:300], (note or "")[:300],
          (source_ref or "")[:200], tomorrow, tomorrow))
    return True


def save_error_card(language, source, front, back, note="", source_ref=""):
    """手动写入一张错误复习卡（次日进队列）"""
    with get_db() as conn:
        return _upsert_review_card(conn, language, source, front, back, note, source_ref)


def save_writing_error_cards(language, issues, topic=""):
    """把 AI 批改中的写作问题转成复习卡，返回写入条数"""
    if not isinstance(issues, list):
        return 0
    saved = 0
    with get_db() as conn:
        for item in issues[:8]:
            if not isinstance(item, dict):
                continue
            original = item.get("original") or ""
            suggestion = item.get("suggestion") or item.get("corrected") or ""
            note = item.get("explanation") or item.get("type") or ""
            if _upsert_review_card(conn, language, "writing", original, suggestion,
                                   note, topic):
                saved += 1
    return saved


def save_quiz_mistakes(language, source, title="", mistakes=None):
    """阅读 / 听力错题写入错题本，并生成错误复习卡"""
    saved = 0
    for item in (mistakes or [])[:10]:
        if not isinstance(item, dict):
            continue
        question = str(item.get("question") or "").strip()
        user_answer = str(item.get("user_answer") or "").strip()
        correct_answer = str(item.get("correct_answer") or "").strip()
        if not question or not correct_answer:
            continue

        add_wrong_question(
            question=question,
            user_answer=user_answer,
            correct_answer=correct_answer,
            source=source,
        )
        note = f"出自：{title}" if title else ""
        save_error_card(language, source, question, correct_answer, note, title)
        saved += 1
    return saved


def get_due_review_cards(language=None, limit=20):
    """今日到期的错误复习卡"""
    lang = language or get_language()
    today = datetime.now().strftime("%Y-%m-%d")
    with get_db() as conn:
        rows = conn.execute("""
            SELECT * FROM review_cards
            WHERE language=? AND status IN ('pending', 'learning')
              AND next_review <= ?
            ORDER BY next_review ASC, id ASC
            LIMIT ?
        """, (lang, today, limit)).fetchall()
        return [dict(r) for r in rows]


def review_error_card(card_id, correct):
    """作答一张复习卡：连续答对 3 次退出队列"""
    today = datetime.now()
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM review_cards WHERE id=?", (card_id,)
        ).fetchone()
        if not row:
            return None

        if correct:
            stage = (row["stage"] or 0) + 1
            if stage >= 3:
                status, next_review = "mastered", "2099-12-31"
            else:
                status = "learning"
                next_review = (today + timedelta(days=CARD_INTERVALS[stage - 1])).strftime("%Y-%m-%d")
        else:
            stage, status = 0, "learning"
            next_review = today.strftime("%Y-%m-%d")

        conn.execute("""
            UPDATE review_cards
            SET stage=?, status=?, next_review=?,
                review_count=review_count+1, last_review=datetime('now','localtime')
            WHERE id=?
        """, (stage, status, next_review, card_id))

        updated = conn.execute(
            "SELECT * FROM review_cards WHERE id=?", (card_id,)
        ).fetchone()
        return dict(updated)


def get_review_card_stats(language=None):
    lang = language or get_language()
    today = datetime.now().strftime("%Y-%m-%d")
    with get_db() as conn:
        total = conn.execute(
            "SELECT COUNT(*) c FROM review_cards WHERE language=?", (lang,)
        ).fetchone()["c"]
        due = conn.execute("""
            SELECT COUNT(*) c FROM review_cards
            WHERE language=? AND status IN ('pending', 'learning') AND next_review <= ?
        """, (lang, today)).fetchone()["c"]
        learning = conn.execute("""
            SELECT COUNT(*) c FROM review_cards
            WHERE language=? AND status IN ('pending', 'learning')
        """, (lang,)).fetchone()["c"]
        mastered = conn.execute(
            "SELECT COUNT(*) c FROM review_cards WHERE language=? AND status='mastered'",
            (lang,)
        ).fetchone()["c"]
    return {"total": total, "due": due, "learning": learning, "mastered": mastered}


# ============ AI 生成内容 ============

def save_ai_content(kind, language, exam_level, payload, model=""):
    """保存 AI 生成材料，返回 id"""
    title = str(payload.get("title") or "").strip() or "AI 生成材料"
    category = str(payload.get("category") or "").strip()
    with get_db() as conn:
        cur = conn.execute("""
            INSERT INTO ai_content
            (kind, language, exam_level, title, category, payload, model)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (kind, language, exam_level, title[:120], category[:40],
              json.dumps(payload, ensure_ascii=False), model))
        return cur.lastrowid


def get_ai_content(content_id):
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM ai_content WHERE id=?", (content_id,)
        ).fetchone()
        return dict(row) if row else None


def set_ai_content_feedback(content_id, feedback=None, favorite=None):
    """更新 AI 内容反馈 / 收藏，返回更新后的状态"""
    updates, params = [], []
    if feedback is not None:
        try:
            feedback = int(feedback)
        except (TypeError, ValueError):
            return None
        if feedback not in (-1, 0, 1):
            return None
        updates.append("feedback=?")
        params.append(feedback)
    if favorite is not None:
        updates.append("favorite=?")
        params.append(1 if favorite else 0)
    if not updates:
        return None

    with get_db() as conn:
        conn.execute(
            f"UPDATE ai_content SET {', '.join(updates)} WHERE id=?",
            params + [content_id]
        )
        row = conn.execute(
            "SELECT id, feedback, favorite FROM ai_content WHERE id=?", (content_id,)
        ).fetchone()
        return dict(row) if row else None


def _ai_usage_map(conn, kind, language, exam_level):
    """按 AI 内容 id 汇总练习次数与正确率"""
    if kind == "reading":
        rows = conn.execute("""
            SELECT CAST(SUBSTR(r.passage_id, 4) AS INTEGER) AS cid,
                   COUNT(*) AS n,
                   SUM(r.questions_correct) AS correct,
                   SUM(r.questions_total) AS total,
                   MAX(r.date) AS last_at
            FROM reading_records r
            JOIN ai_content c ON c.id = CAST(SUBSTR(r.passage_id, 4) AS INTEGER)
            WHERE r.passage_id LIKE 'ai:%' AND c.kind='reading'
              AND c.language=? AND c.exam_level=?
            GROUP BY cid
        """, (language, exam_level)).fetchall()
    else:
        rows = conn.execute("""
            SELECT CAST(SUBSTR(l.script_id, 4) AS INTEGER) AS cid,
                   COUNT(*) AS n,
                   SUM(l.correct_count) AS correct,
                   SUM(l.total_questions) AS total,
                   MAX(l.date) AS last_at
            FROM listening_records l
            JOIN ai_content c ON c.id = CAST(SUBSTR(l.script_id, 4) AS INTEGER)
            WHERE l.script_id LIKE 'ai:%' AND c.kind='listening'
              AND c.language=? AND c.exam_level=?
            GROUP BY cid
        """, (language, exam_level)).fetchall()
    return {row["cid"]: dict(row) for row in rows}


def list_ai_content(kind, language=None, exam_level=None, limit=20):
    """列出当前语言 / 级别下生成过的材料（含字数、题目数量与使用情况）"""
    lang = language or get_language()
    level = exam_level or get_current_level(lang)
    with get_db() as conn:
        rows = conn.execute("""
            SELECT id, title, category, payload, created_at, feedback, favorite
            FROM ai_content
            WHERE kind=? AND language=? AND exam_level=?
            ORDER BY id DESC LIMIT ?
        """, (kind, lang, level, limit)).fetchall()
        usage = _ai_usage_map(conn, kind, lang, level)

    items = []
    for row in rows:
        try:
            payload = json.loads(row["payload"])
        except (TypeError, ValueError):
            payload = {}
        content = payload.get("content") or ""
        sentences = payload.get("sentences") or []
        used = usage.get(row["id"], {})
        total = used.get("total") or 0
        correct = used.get("correct") or 0
        items.append({
            "id": row["id"],
            "title": row["title"],
            "category": row["category"] or "AI 生成",
            "created_at": row["created_at"],
            "word_count": len(content.split()) if content else len(sentences),
            "question_count": len(payload.get("questions") or []),
            "sentence_count": len(sentences),
            "practice_count": used.get("n") or 0,
            "accuracy": round(correct / total * 100, 1) if total else 0,
            "last_used": (used.get("last_at") or "")[:10],
            "feedback": row["feedback"] or 0,
            "favorite": row["favorite"] or 0,
        })
    return items


def get_ai_content_stats(language=None, exam_level=None):
    """AI 生成内容使用概况：生成量、练习次数、正确率、最近使用"""
    lang = language or get_language()
    level = exam_level or get_current_level(lang)

    with get_db() as conn:
        stats = {}
        for kind in ("reading", "listening"):
            generated = conn.execute("""
                SELECT COUNT(*) AS c FROM ai_content
                WHERE kind=? AND language=? AND exam_level=?
            """, (kind, lang, level)).fetchone()["c"]
            usage = _ai_usage_map(conn, kind, lang, level)
            practiced = sum((u.get("n") or 0) for u in usage.values())
            correct = sum((u.get("correct") or 0) for u in usage.values())
            total = sum((u.get("total") or 0) for u in usage.values())
            last_at = max((u.get("last_at") or "" for u in usage.values()), default="")
            stats[kind] = {
                "generated": generated,
                "practiced": practiced,
                "accuracy": round(correct / total * 100, 1) if total else 0,
                "last_used": (last_at or "")[:10],
            }
    return stats


# ============ 场景化口语对话 ============

DIALOGUE_SESSION_LIMIT = 50


def create_dialogue_session(language, scenario, level, messages):
    """创建对话会话，返回 session_id（每种语言只保留最近 50 个会话）"""
    with get_db() as conn:
        cur = conn.execute("""
            INSERT INTO dialogue_sessions (language, scenario, level, messages)
            VALUES (?, ?, ?, ?)
        """, (language, scenario, level,
              json.dumps(messages or [], ensure_ascii=False)))
        conn.execute("""
            DELETE FROM dialogue_sessions
            WHERE language=? AND id NOT IN (
                SELECT id FROM dialogue_sessions
                WHERE language=? ORDER BY id DESC LIMIT ?
            )
        """, (language, language, DIALOGUE_SESSION_LIMIT))
        return cur.lastrowid


def get_dialogue_session(session_id):
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM dialogue_sessions WHERE id=?", (session_id,)
        ).fetchone()
    if not row:
        return None
    data = dict(row)
    try:
        data["messages"] = json.loads(data.get("messages") or "[]")
    except (TypeError, ValueError):
        data["messages"] = []
    return data


def update_dialogue_session(session_id, messages):
    with get_db() as conn:
        conn.execute("""
            UPDATE dialogue_sessions
            SET messages=?, updated_at=datetime('now')
            WHERE id=?
        """, (json.dumps(messages or [], ensure_ascii=False), session_id))


def list_dialogue_sessions(language=None, limit=10):
    lang = language or get_language()
    with get_db() as conn:
        rows = conn.execute("""
            SELECT id, scenario, level, created_at, updated_at
            FROM dialogue_sessions WHERE language=?
            ORDER BY id DESC LIMIT ?
        """, (lang, limit)).fetchall()
        return [dict(r) for r in rows]


# ============ AI 学习教练报告 ============

def get_cached_coach_report(week_key):
    with get_db() as conn:
        row = conn.execute(
            "SELECT content, model, created_at FROM ai_coach_reports WHERE week_key=?",
            (week_key,)
        ).fetchone()
        return dict(row) if row else None


def save_coach_report(week_key, content, model=""):
    with get_db() as conn:
        conn.execute("""
            INSERT INTO ai_coach_reports (week_key, content, model)
            VALUES (?, ?, ?)
            ON CONFLICT(week_key) DO UPDATE SET
                content=excluded.content,
                model=excluded.model,
                created_at=datetime('now')
        """, (week_key, content, model))


# ============ 听力 / 写作 / 阅读 记录 ============

def save_listening_record(script_id, total_questions, correct_count, score, language=None):
    lang = language or get_language()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as conn:
        conn.execute("""
            INSERT INTO listening_records
            (script_id, total_questions, correct_count, score, language, date)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (script_id, total_questions, correct_count, score, lang, now))


def get_listening_stats(language=None):
    lang = language or get_language()
    with get_db() as conn:
        total = conn.execute("SELECT COUNT(*) c FROM listening_records WHERE language=?", (lang,)).fetchone()["c"]
        avg = conn.execute("SELECT AVG(score) a FROM listening_records WHERE language=?", (lang,)).fetchone()["a"]
        today_str = datetime.now().strftime("%Y-%m-%d")
        today = conn.execute(
            "SELECT COUNT(*) c FROM listening_records WHERE language=? AND date(date)=?", (lang, today_str)
        ).fetchone()["c"]
        return {"total": total, "avg": round(avg, 1) if avg else 0, "today": today}


def save_writing_record(topic, content, word_count, score, feedback="", language=None):
    lang = language or get_language()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as conn:
        cur = conn.execute("""
            INSERT INTO writing_records
            (topic, content, word_count, score, feedback, language, date)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (topic, content, word_count, int(score), feedback, lang, now))
        return cur.lastrowid


def get_writing_records(limit=10, language=None):
    lang = language or get_language()
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM writing_records WHERE language=? ORDER BY date DESC LIMIT ?", (lang, limit)
        ).fetchall()
        return [dict(r) for r in rows]


def save_reading_record(passage_id, title, words_read, reading_time,
                        questions_total=0, questions_correct=0, language=None):
    lang = language or get_language()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as conn:
        conn.execute("""
            INSERT INTO reading_records
            (passage_id, title, words_read, reading_time, questions_total, questions_correct, language, date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (passage_id, title, words_read, reading_time, questions_total, questions_correct, lang, now))


def get_reading_stats(language=None):
    lang = language or get_language()
    with get_db() as conn:
        total = conn.execute("SELECT COUNT(*) c FROM reading_records WHERE language=?", (lang,)).fetchone()["c"]
        words = conn.execute("SELECT COALESCE(SUM(words_read),0) w FROM reading_records WHERE language=?", (lang,)).fetchone()["w"]
        secs = conn.execute("SELECT COALESCE(SUM(reading_time),0) s FROM reading_records WHERE language=?", (lang,)).fetchone()["s"]
        q_total = conn.execute("SELECT COALESCE(SUM(questions_total),0) q FROM reading_records WHERE language=?", (lang,)).fetchone()["q"]
        q_ok = conn.execute("SELECT COALESCE(SUM(questions_correct),0) q FROM reading_records WHERE language=?", (lang,)).fetchone()["q"]
        speed = round(words / (secs / 60)) if secs > 0 else 0
        acc = round(q_ok / q_total * 100) if q_total > 0 else 0
        return {
            "total": total, "words": words, "speed": speed,
            "questions": q_total, "accuracy": acc,
        }


# ============ 自定义词库 ============

def import_custom_words(words, exam_level="custom", language=None):
    """批量导入自定义单词，返回 (新增数, 跳过数)

    words: [{"word":..., "phonetic":..., "pos":..., "meaning":..., "example":...}]
    """
    added = skipped = 0
    lang = language or get_language()
    current_level = get_current_level(lang)
    with get_db() as conn:
        for w in words:
            word = (w.get("word") or "").strip()
            meaning = (w.get("meaning") or "").strip()
            if not word or not meaning:
                skipped += 1
                continue
            # 已存在于当前级别或自定义词库则跳过，避免重复
            exists = conn.execute(
                "SELECT 1 FROM words WHERE word=? AND language=? "
                "AND exam_level IN (?, 'custom', ?) LIMIT 1",
                (word, lang, current_level, exam_level)
            ).fetchone()
            if exists:
                skipped += 1
                continue
            cur = conn.execute("""
                INSERT OR IGNORE INTO words
                (word, phonetic, pos, meaning, example, example_cn, exam_level, language)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (word, w.get("phonetic", ""), w.get("pos", ""), meaning,
                  w.get("example", ""), w.get("example_cn", ""), exam_level, lang))
            if cur.rowcount:
                added += 1
            else:
                skipped += 1
    return added, skipped


def count_custom_words(exam_level="custom", language=None):
    lang = language or get_language()
    with get_db() as conn:
        return conn.execute(
            "SELECT COUNT(*) c FROM words WHERE exam_level=? AND language=?",
            (exam_level, lang)
        ).fetchone()["c"]


# ============ 自适应出题 ============

def get_adaptive_words(count=10, exam_level=None):
    """按熟练度分层抽题：生词 40% / 复习中 40% / 已掌握 20%"""
    _, clause, params = _word_scope()

    n_weak = max(1, round(count * 0.4))
    n_mid = max(1, round(count * 0.4))
    n_strong = max(1, count - n_weak - n_mid)

    with get_db() as conn:
        weak = conn.execute(f"""
            SELECT w.* FROM words w
            LEFT JOIN user_words uw ON uw.word_id = w.id
            WHERE {clause}
              AND (uw.id IS NULL OR uw.status IN ('new','learning') OR uw.familiarity < 40)
            ORDER BY RANDOM() LIMIT ?
        """, params + [n_weak]).fetchall()

        mid = conn.execute(f"""
            SELECT w.* FROM words w
            JOIN user_words uw ON uw.word_id = w.id
            WHERE {clause} AND uw.familiarity BETWEEN 40 AND 75
            ORDER BY RANDOM() LIMIT ?
        """, params + [n_mid]).fetchall()

        strong = conn.execute(f"""
            SELECT w.* FROM words w
            JOIN user_words uw ON uw.word_id = w.id
            WHERE {clause} AND uw.familiarity > 75
            ORDER BY RANDOM() LIMIT ?
        """, params + [n_strong]).fetchall()

        picked = [dict(r) for r in list(weak) + list(mid) + list(strong)]
        seen = {p["id"] for p in picked}

        # 不足则随机补齐
        if len(picked) < count:
            extra = conn.execute(f"""
                SELECT * FROM words WHERE {clause} ORDER BY RANDOM() LIMIT ?
            """, params + [count * 2]).fetchall()
            for r in extra:
                if r["id"] not in seen and len(picked) < count:
                    picked.append(dict(r))
                    seen.add(r["id"])

    return picked[:count]


def record_word_answer(word_id, correct, exam_level=None):
    """记录一次试卷单词作答

    试卷只作为辅助证据：
    - 未学过的词建一张 status='new' 的预览卡，保留在新词队列里，避免“搁浅”；
    - 答对只累积熟练度，不自动掌握、不增长 FSRS 稳定性；
    - 答错会累计遗忘并回到第 1 个学习步（10 分钟后），已掌握词也会因此降级。
    """
    from services import fsrs

    if exam_level is None:
        exam_level = get_current_level()
    delta = 12 if correct else -18
    rating = 3 if correct else 1
    now = datetime.now()
    now_text = now.strftime("%Y-%m-%d %H:%M:%S")

    with get_db() as conn:
        row = conn.execute("""
            SELECT uw.id, uw.word_id, uw.status, uw.familiarity, uw.last_review,
                   uw.stability, uw.difficulty, uw.learning_step, w.language
            FROM user_words uw LEFT JOIN words w ON w.id = uw.word_id
            WHERE uw.word_id=?
        """, (word_id,)).fetchone()
        lang_row = conn.execute(
            "SELECT language FROM words WHERE id=?", (word_id,)
        ).fetchone()
        if not lang_row:
            return False
        word_language = (
            (row["language"] if row and row["language"] else None)
            or lang_row["language"]
            or get_language()
        )

        if not row:
            # 未学过的词：建预览卡保留试卷证据，词仍留在新词队列
            conn.execute("""
                INSERT INTO user_words
                (word_id, status, familiarity, review_count,
                 correct_count, wrong_count, learning_step)
                VALUES (?, 'new', ?, 1, ?, ?, 0)
            """, (word_id, 12 if correct else 0,
                  1 if correct else 0, 0 if correct else 1))
            conn.execute("""
                INSERT INTO review_logs
                (word_id, language, rating, interval_days, is_first, source,
                 learning_step, stability_before, stability_after, reviewed_at)
                VALUES (?, ?, ?, 0, 1, 'exam', 0, 0, 0, ?)
            """, (word_id, word_language, rating, now_text))
            return True

        fam = max(0, min(100, row["familiarity"] + delta))
        elapsed_days = _elapsed_days(row["last_review"])
        stability_before = row["stability"] or 0
        stability_after = stability_before
        prev_step = int(row["learning_step"] or 0)

        if correct:
            # 答对不改变 FSRS 排期，也不刷新 last_review，避免影响下次真实复习的间隔
            conn.execute("""
                UPDATE user_words
                SET familiarity=?, correct_count=correct_count+1,
                    review_count=review_count+1
                WHERE id=?
            """, (fam, row["id"]))
        elif row["status"] in ("skipped", "new"):
            # 搁置词 / 只在试卷里见过的预览词：只更新熟练度，不强行拉回队列
            conn.execute("""
                UPDATE user_words
                SET familiarity=?, wrong_count=wrong_count+1,
                    review_count=review_count+1
                WHERE id=?
            """, (fam, row["id"]))
        else:
            # 答错：累计遗忘，回到第 1 个学习步（10 分钟后）
            stability_after, new_difficulty = fsrs.review_state(
                stability_before, row["difficulty"] or 5.0, 1, elapsed_days
            )
            due_at = now + timedelta(minutes=fsrs.learning_interval_minutes(1))
            conn.execute("""
                UPDATE user_words
                SET status='learning', familiarity=?,
                    wrong_count=wrong_count+1, review_count=review_count+1,
                    current_interval=0, next_review=?, next_review_at=?,
                    learning_step=1,
                    last_review=datetime('now','localtime'),
                    stability=?, difficulty=?, fsrs_state='relearning',
                    lapses=lapses+1
                WHERE id=?
            """, (fam, due_at.strftime("%Y-%m-%d"),
                  due_at.strftime("%Y-%m-%d %H:%M:%S"),
                  stability_after, new_difficulty, row["id"]))

        conn.execute("""
            INSERT INTO review_logs
            (word_id, language, rating, interval_days, is_first, source,
             learning_step, stability_before, stability_after, reviewed_at)
            VALUES (?, ?, ?, ?, 0, 'exam', ?, ?, ?, ?)
        """, (word_id, word_language, rating, elapsed_days, prev_step,
              stability_before, stability_after, now_text))
        return True


def get_learning_level():
    """根据整体熟练度给出自适应难度等级与建议题量"""
    _, clause, params = _word_scope()
    with get_db() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) c FROM words w WHERE {clause}", params
        ).fetchone()["c"]
        learned = conn.execute(f"""
            SELECT COUNT(*) c FROM user_words uw
            JOIN words w ON w.id = uw.word_id WHERE {clause}
        """, params).fetchone()["c"]
        avg_fam = conn.execute(f"""
            SELECT COALESCE(AVG(uw.familiarity),0) a FROM user_words uw
            JOIN words w ON w.id = uw.word_id WHERE {clause}
        """, params).fetchone()["a"]
        weak = conn.execute(f"""
            SELECT COUNT(*) c FROM user_words uw
            JOIN words w ON w.id = uw.word_id
            WHERE {clause} AND uw.familiarity < 40
        """, params).fetchone()["c"]

    coverage = round(learned / total * 100) if total else 0
    if avg_fam >= 75 and coverage >= 50:
        level, label, count = "advanced", "进阶挑战", 20
    elif avg_fam >= 45 or coverage >= 25:
        level, label, count = "intermediate", "稳步提升", 15
    else:
        level, label, count = "beginner", "夯实基础", 10

    return {
        "level": level,
        "label": label,
        "suggested_count": count,
        "coverage": coverage,
        "avg_familiarity": round(avg_fam, 1),
        "weak_count": weak,
        "learned": learned,
        "total": total,
    }
