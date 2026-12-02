# -*- coding: utf-8 -*-
"""全局配置"""
import os
import secrets
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ==================== 应用标识 ====================
APP_NAME = "LinguaLearn"
APP_NAME_CN = "多语言学习系统"
APP_VERSION = "2.2.3"


def _resource_dir():
    """打包后资源目录（templates/static），开发时为源码目录"""
    return getattr(sys, "_MEIPASS", BASE_DIR)


def _data_home():
    """数据根目录：优先环境变量，其次 exe 上溯到项目根，最后源码目录"""
    env = os.environ.get("LINGUALEARN_HOME") or os.environ.get("ENGLISH_STUDY_HOME")
    if env and os.path.isdir(env):
        return env
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(sys.executable)
        parent = os.path.dirname(exe_dir)
        # release/LinguaLearn/LinguaLearn.exe -> 项目根
        if os.path.basename(parent).lower() == "release":
            return os.path.dirname(parent)
        # release/LinguaLearn.exe（单文件）-> 项目根，与目录版共用数据
        if os.path.basename(exe_dir).lower() == "release":
            return parent
        return exe_dir
    return BASE_DIR


RESOURCE_DIR = _resource_dir()
DATA_HOME = _data_home()

# 运行数据统一放在 storage/，按类型分目录
STORAGE_DIR = os.path.join(DATA_HOME, "storage")
LOG_DIR = os.path.join(STORAGE_DIR, "logs")
BACKUP_DIR = os.path.join(STORAGE_DIR, "backups")
EXPORT_DIR = os.path.join(STORAGE_DIR, "exports")

DB_FILENAME = "lingualearn.db"
DB_PATH = os.path.join(STORAGE_DIR, DB_FILENAME)
LEGACY_DB_FILENAME = "english_learner.db"

# 数据目录（词库、题库）
DATA_DIR = os.path.join(RESOURCE_DIR, "data")

def _load_secret_key():
    """读取或生成本机随机会话密钥，持久化到 storage/secret_key"""
    path = os.path.join(STORAGE_DIR, "secret_key")
    try:
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                key = f.read().strip()
            if key:
                return key
    except OSError:
        pass
    key = secrets.token_hex(32)
    try:
        os.makedirs(STORAGE_DIR, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(key)
        os.chmod(path, 0o600)
    except OSError:
        pass
    return key


# Flask 配置
SECRET_KEY = _load_secret_key()
DEBUG = False

# ==================== 多语言配置 ====================
DEFAULT_LANGUAGE = "en"

LANGUAGES = {
    "en": {
        "name": "英语",
        "native": "English",
        "code": "en-US",
        "tts_voice": "en-US-AriaNeural",
        "levels": ["cet6", "ielts", "toefl", "gre"],
        "default_level": "cet6",
        "placeholder": "输入英文单词或中文释义，例如 abandon / 放弃",
        "custom_sample": (
            "abandon,放弃；抛弃,/əˈbændən/,v.,He abandoned his car.\n"
            "consensus,共识；一致意见,/kənˈsensəs/,n.,They reached a consensus."
        ),
    },
    "ja": {
        "name": "日语",
        "native": "日本語",
        "code": "ja-JP",
        "tts_voice": "ja-JP-NanamiNeural",
        "levels": ["jlpt_n5", "jlpt_n4", "jlpt_n3", "jlpt_n2", "jlpt_n1"],
        "default_level": "jlpt_n5",
        "placeholder": "输入日语单词、假名或中文释义，例如 勉強 / べんきょう / 学习",
        "custom_sample": (
            "勉強,学习；用功,べんきょう,n.,毎日日本語を勉強します。\n"
            "旅行,旅行；旅游,りょこう,n.,来週、京都へ旅行に行きます。"
        ),
    },
}

# 艾宾浩斯复习间隔（天）
EBBINGHAUS_INTERVALS = [0, 1, 2, 4, 7, 15, 30, 60, 120]

# 每次复习的单词数量
DAILY_REVIEW_COUNT = 50
DAILY_NEW_COUNT = 30

# 级别配置（lang 字段用于区分语言）
EXAM_LEVELS = {
    "cet6": {"name": "英语六级", "lang": "en", "word_count": 5500, "color": "#e74c3c"},
    "ielts": {"name": "雅思 IELTS", "lang": "en", "word_count": 7000, "color": "#3498db"},
    "toefl": {"name": "托福 TOEFL", "lang": "en", "word_count": 8000, "color": "#2ecc71"},
    "gre": {"name": "GRE", "lang": "en", "word_count": 10000, "color": "#8e44ad"},
    "jlpt_n5": {"name": "日语 N5（入门）", "lang": "ja", "word_count": 700, "color": "#10b981"},
    "jlpt_n4": {"name": "日语 N4（初级）", "lang": "ja", "word_count": 650, "color": "#3b82f6"},
    "jlpt_n3": {"name": "日语 N3（中级）", "lang": "ja", "word_count": 1830, "color": "#6366f1"},
    "jlpt_n2": {"name": "日语 N2（中高级）", "lang": "ja", "word_count": 1836, "color": "#f59e0b"},
    "jlpt_n1": {"name": "日语 N1（高级）", "lang": "ja", "word_count": 3477, "color": "#ef4444"},
}


def levels_of(language):
    """返回某语言的级别键列表"""
    lang = LANGUAGES.get(language) or LANGUAGES[DEFAULT_LANGUAGE]
    return lang["levels"]
