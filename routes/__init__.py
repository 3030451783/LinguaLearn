# -*- coding: utf-8 -*-
"""API 蓝图包：所有 /api/ 接口按领域拆分，注册时保持原 URL 不变"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from .api_vocabulary import bp as api_vocabulary_bp
from .api_exam import bp as api_exam_bp
from .api_listening import bp as api_listening_bp
from .api_reading import bp as api_reading_bp
from .api_writing import bp as api_writing_bp
from .api_speaking import bp as api_speaking_bp
from .api_system import bp as api_system_bp
from .api_ai import bp as api_ai_bp
from .api_dialogue import bp as api_dialogue_bp

BLUEPRINTS = (
    api_vocabulary_bp,
    api_exam_bp,
    api_listening_bp,
    api_reading_bp,
    api_writing_bp,
    api_speaking_bp,
    api_system_bp,
    api_ai_bp,
    api_dialogue_bp,
)


def register_blueprints(app):
    """注册全部 API 蓝图（不加 url_prefix，路由内已是完整路径）"""
    for bp in BLUEPRINTS:
        app.register_blueprint(bp)
