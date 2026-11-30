# -*- coding: utf-8 -*-
"""页面与 API 蓝图共用的辅助函数"""
import logging

from config import DAILY_REVIEW_COUNT, DAILY_NEW_COUNT
from models.database import get_setting


# 与 app.py 中 _setup_runtime_dirs() 配置的是同一个 logger 对象
runtime_logger = logging.getLogger("lingualearn")


def daily_plan():
    """读取用户在设置页保存的每日计划，回退到默认值"""
    def _int(key, default):
        try:
            return max(1, int(get_setting(key, default)))
        except (TypeError, ValueError):
            return default
    return _int("daily_new", DAILY_NEW_COUNT), _int("daily_review", DAILY_REVIEW_COUNT)
