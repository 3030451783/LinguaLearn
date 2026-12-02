# -*- coding: utf-8 -*-
"""数据库核心层 - 连接、建表 / 迁移、设置与语言级别"""
import glob
import logging
import os
import shutil
import sqlite3
from contextlib import contextmanager
from datetime import datetime

from config import BACKUP_DIR, DB_PATH, DEFAULT_LANGUAGE, LANGUAGES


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


SCHEMA_VERSION = 10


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

        # 单词英文注释缓存（按 word + language 缓存，供“看注释拼写”模式使用）
        c.execute("""
            CREATE TABLE IF NOT EXISTS word_definitions (
                word TEXT NOT NULL,
                language TEXT DEFAULT 'en',
                definition TEXT NOT NULL,
                model TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                UNIQUE(word, language)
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

        # ---- 打卡日历：记录当天首次 / 最近一次学习时间 ----
        ensure_column("study_logs", "first_at", "first_at TEXT")
        ensure_column("study_logs", "last_at", "last_at TEXT")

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

        if version < 10:
            # v10：学习日志新增 first_at / last_at，供打卡日历展示当天打卡时间
            conn.execute("PRAGMA user_version = 10")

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
