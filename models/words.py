# -*- coding: utf-8 -*-
"""单词学习与复习 - 队列、评分、FSRS 统计、自适应出题"""
from datetime import datetime, timedelta

from models.db_core import (
    _due_clause,
    _now_text,
    _word_scope,
    get_current_level,
    get_db,
    get_language,
    get_setting,
)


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
    """获取新单词：完全没学过的，或只在试卷里见过但还没开始学习的

    词库按 exam_level 存了同一单词的多行（cet6 / ielts ...），
    这里以 (word, language) 为单位去重并按学习进度跨级别判定，
    避免切换级别后把同一个单词当成新词重复学习。
    """
    _, clause, params = _word_scope()

    with get_db() as conn:
        rows = conn.execute(f"""
            SELECT w.* FROM words w
            WHERE {clause}
              AND NOT EXISTS (
                  SELECT 1 FROM user_words uw
                  JOIN words w2 ON w2.id = uw.word_id
                  WHERE w2.word = w.word
                    AND COALESCE(w2.language, 'en') = COALESCE(w.language, 'en')
                    AND uw.status != 'new'
              )
              AND w.id = (
                  SELECT MIN(w3.id) FROM words w3
                  WHERE w3.word = w.word
                    AND COALESCE(w3.language, 'en') = COALESCE(w.language, 'en')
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
