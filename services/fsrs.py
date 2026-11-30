# -*- coding: utf-8 -*-
"""FSRS 记忆调度

使用 FSRS-4.5 公开公式与默认权重，替代固定艾宾浩斯间隔。
评级：1=遗忘(不认识) 2=困难(模糊) 3=认识 4=熟练
目标留存率固定 0.9，对应间隔约等于稳定性（天）。
"""
import math
from datetime import datetime, timedelta

# FSRS-4.5 默认权重
W = [
    0.4872, 1.4003, 3.7145, 13.8206, 5.1618, 1.2298, 0.8975, 0.031,
    1.6474, 0.1367, 1.0461, 2.1072, 0.0793, 0.3246, 1.587, 0.2272, 2.8755,
]

MIN_STABILITY = 0.1
MIN_DIFFICULTY = 1.0
MAX_DIFFICULTY = 10.0
TARGET_RETENTION = 0.9
MAX_INTERVAL = 365

# 混合学习步：新词先按 10 分钟 / 1 天 / 3 天巩固，毕业后交给 FSRS
LEARNING_STEP_MINUTES = (10, 24 * 60, 3 * 24 * 60)
LEARNING_STEP_COUNT = len(LEARNING_STEP_MINUTES)
GRADUATED_STEP = LEARNING_STEP_COUNT + 1  # 4


def _clamp_difficulty(value):
    return max(MIN_DIFFICULTY, min(MAX_DIFFICULTY, float(value)))


def learning_interval_minutes(step):
    """学习步（1-3）对应的间隔分钟数：10 分钟 / 1 天 / 3 天"""
    step = max(1, min(LEARNING_STEP_COUNT, int(step or 1)))
    return LEARNING_STEP_MINUTES[step - 1]


def is_graduated(step, next_review_at=None, next_review=None):
    """是否已毕业：学习步 4+；旧数据 step=0 且有日期排期也视为已毕业

    仅有 review_logs、没有排期的新建记录（例如先在试卷里遇到的词）
    不算毕业，首次背单词时仍要走 10 分钟 / 1 天 / 3 天学习步。
    """
    step = int(step or 0)
    if step >= GRADUATED_STEP:
        return True
    return step == 0 and not next_review_at and bool(next_review)


def describe_due(due_at, now=None):
    """把到期时间描述成中文：10 分钟后 / 明天 / 3 天后"""
    now = now or datetime.now()
    minutes = int(round((due_at - now).total_seconds() / 60))
    if minutes <= 0:
        return "现在"
    if minutes < 60:
        return f"{minutes} 分钟后"
    hours = int(round(minutes / 60))
    if hours < 24:
        return f"{hours} 小时后"
    days = int(round(minutes / 1440))
    if days == 1:
        return "明天"
    return f"{days} 天后"


def retrievability(stability, elapsed_days):
    """当前记忆可提取概率"""
    if stability <= 0:
        return 0.0
    elapsed = max(0.0, float(elapsed_days))
    return (1 + elapsed / (9 * stability)) ** -1


def init_state(rating):
    """首次学习后的 (稳定性, 难度)"""
    rating = max(1, min(4, int(rating)))
    stability = max(MIN_STABILITY, W[rating - 1])
    difficulty = _clamp_difficulty(W[4] - (rating - 3) * W[5])
    return stability, difficulty


def review_state(stability, difficulty, rating, elapsed_days):
    """复习后更新 (稳定性, 难度)"""
    rating = max(1, min(4, int(rating)))
    stability = max(MIN_STABILITY, float(stability or 0))
    difficulty = _clamp_difficulty(difficulty if difficulty else W[4])
    r = retrievability(stability, elapsed_days)

    if rating == 1:
        new_stability = (
            W[11]
            * difficulty ** -W[12]
            * ((stability + 1) ** W[13] - 1)
            * math.exp((1 - r) * W[14])
        )
        # 遗忘后的稳定性不应超过遗忘前
        new_stability = max(MIN_STABILITY, min(new_stability, stability))
    else:
        hard_penalty = W[15] if rating == 2 else 1.0
        easy_bonus = W[16] if rating == 4 else 1.0
        new_stability = stability * (
            1
            + math.exp(W[8])
            * (11 - difficulty)
            * stability ** -W[9]
            * (math.exp((1 - r) * W[10]) - 1)
            * hard_penalty
            * easy_bonus
        )
        new_stability = max(MIN_STABILITY, new_stability)

    new_difficulty = difficulty - W[6] * (rating - 3)
    new_difficulty = W[7] * W[4] + (1 - W[7]) * new_difficulty
    return new_stability, _clamp_difficulty(new_difficulty)


def interval_days(stability, rating=3, first_time=False):
    """根据稳定性给出下次间隔天数

    - 遗忘：首次学习安排到明天，复习中安排当天重练
    - 模糊：当天再练一次
    - 认识：至少 1 天，约等于稳定性
    """
    rating = max(1, min(4, int(rating)))
    if rating == 1:
        return 1 if first_time else 0
    if rating == 2:
        return 0
    # R = 0.9 时，9 * S * (1/0.9 - 1) == S，因此间隔约等于稳定性
    days = int(round(stability))
    return max(1, min(MAX_INTERVAL, days))


def _elapsed_days(last_review, now):
    if not last_review:
        return 0.0
    text = str(last_review).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(text[:19], fmt)
            return max(0.0, (now - dt).total_seconds() / 86400)
        except ValueError:
            continue
    return 0.0


def schedule(stability, difficulty, rating, last_review=None, first_time=False, now=None):
    """计算一次评级后的调度结果

    返回 dict：stability / difficulty / interval / next_review / state
    """
    now = now or datetime.now()
    rating = max(1, min(4, int(rating)))

    if not stability or stability <= 0:
        new_stability, new_difficulty = init_state(rating)
        state = "learning" if rating <= 2 else "review"
        elapsed = 0.0
    else:
        elapsed = _elapsed_days(last_review, now)
        new_stability, new_difficulty = review_state(
            stability, difficulty, rating, elapsed
        )
        state = "relearning" if rating == 1 else "review"

    interval = interval_days(new_stability, rating, first_time=first_time)
    next_review = (now + timedelta(days=interval)).strftime("%Y-%m-%d")
    return {
        "stability": round(new_stability, 4),
        "difficulty": round(new_difficulty, 3),
        "interval": interval,
        "next_review": next_review,
        "state": state,
    }
