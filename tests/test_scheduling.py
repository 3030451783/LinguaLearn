# -*- coding: utf-8 -*-
"""核心学习逻辑单元测试：FSRS 调度、熟练度与错误复习卡"""
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import models.database as db
import models.db_core as core
from services import fsrs


class SchedulingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._old_db_path = core.DB_PATH
        core.DB_PATH = os.path.join(self.tmp, "test.db")
        db.init_db()
        with db.get_db() as conn:
            conn.execute(
                "INSERT INTO words (word, meaning, exam_level, language) VALUES (?, ?, ?, ?)",
                ("test", "测试", "cet6", "en"),
            )
            self.word_id = conn.execute("SELECT id FROM words").fetchone()["id"]

    def tearDown(self):
        core.DB_PATH = self._old_db_path
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _row(self):
        with db.get_db() as conn:
            return conn.execute(
                "SELECT * FROM user_words WHERE word_id=?", (self.word_id,)
            ).fetchone()

    def _make_due(self, word_id=None, elapsed_minutes=1):
        """模拟学习步到点：到期时间调到过去，并按间隔回拨 last_review"""
        now = datetime.now()
        due = now - timedelta(minutes=1)
        last = now - timedelta(minutes=elapsed_minutes)
        fmt = "%Y-%m-%d %H:%M:%S"
        with db.get_db() as conn:
            conn.execute(
                "UPDATE user_words SET next_review_at=?, last_review=? WHERE word_id=?",
                (due.strftime(fmt), last.strftime(fmt), word_id or self.word_id),
            )

    def test_schema_has_learning_columns(self):
        with db.get_db() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(user_words)")}
            log_cols = {r["name"] for r in conn.execute("PRAGMA table_info(review_logs)")}
        self.assertEqual(version, 10)
        self.assertIn("next_review_at", cols)
        self.assertIn("learning_step", cols)
        self.assertIn("source", log_cols)
        self.assertIn("learning_step", log_cols)

    def test_first_known_enters_ten_minute_step(self):
        info = db.mark_word_known(self.word_id, known=True)
        row = self._row()
        due_at = datetime.strptime(row["next_review_at"], "%Y-%m-%d %H:%M:%S")
        delta = (due_at - datetime.now()).total_seconds()

        self.assertEqual(row["learning_step"], 1)
        self.assertEqual(row["status"], "learning")
        self.assertEqual(row["familiarity"], 50)
        self.assertEqual(row["current_interval"], 0)
        self.assertEqual(row["next_review"], due_at.strftime("%Y-%m-%d"))
        self.assertGreater(delta, 8 * 60)
        self.assertLessEqual(delta, 10 * 60 + 5)
        self.assertAlmostEqual(row["stability"], round(fsrs.W[2], 4), places=3)

        self.assertEqual(info["learning_step"], 1)
        self.assertIn("分钟后", info["next_label"])

        stats = db.get_fsrs_stats()
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["learning"], 1)
        self.assertEqual(stats["due"], 0)  # 10 分钟后才到期
        self.assertEqual(stats["lapses"], 0)
        self.assertGreater(stats["avg_stability"], 0)

    def test_learning_steps_progress_to_fsrs(self):
        db.mark_word_known(self.word_id, known=True)
        self.assertEqual(self._row()["learning_step"], 1)

        self._make_due(elapsed_minutes=10)
        db.mark_word_known(self.word_id, known=True)
        row = self._row()
        self.assertEqual(row["learning_step"], 2)
        self.assertEqual(row["current_interval"], 1)
        self.assertEqual(row["next_review"],
                         (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d"))

        self._make_due(elapsed_minutes=24 * 60)
        db.mark_word_known(self.word_id, known=True)
        row = self._row()
        self.assertEqual(row["learning_step"], 3)
        self.assertEqual(row["current_interval"], 3)
        self.assertEqual(row["next_review"],
                         (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d"))

        self._make_due(elapsed_minutes=3 * 24 * 60)
        db.mark_word_known(self.word_id, known=True)
        row = self._row()
        self.assertEqual(row["learning_step"], 4)
        self.assertGreater(row["current_interval"], 3)  # 交给 FSRS 天间隔
        self.assertEqual(row["status"], "learning")

    def test_repeated_known_grows_stability(self):
        db.mark_word_known(self.word_id, known=True)
        before = self._row()

        # 学习步到点后再复习，让 FSRS 感知真实间隔
        self._make_due(elapsed_minutes=10)
        db.mark_word_known(self.word_id, known=True)
        after = self._row()
        self.assertGreater(after["stability"], before["stability"])
        self.assertGreater(after["current_interval"], before["current_interval"])

    def test_high_stability_becomes_mastered(self):
        db.mark_word_known(self.word_id, known=True)
        with db.get_db() as conn:
            conn.execute(
                "UPDATE user_words SET stability=70 WHERE word_id=?", (self.word_id,)
            )
        db.mark_word_known(self.word_id, known=True)
        row = self._row()
        self.assertEqual(row["status"], "mastered")
        self.assertEqual(row["learning_step"], 4)
        self.assertLessEqual(row["familiarity"], 100)

    def test_fuzzy_repeats_current_step(self):
        db.mark_word_known(self.word_id, known=True)
        db.mark_word_known(self.word_id, fuzzy=True)
        row = self._row()
        self.assertEqual(row["learning_step"], 1)
        self.assertEqual(row["current_interval"], 0)
        self.assertEqual(row["next_review"], datetime.now().strftime("%Y-%m-%d"))
        self.assertEqual(row["familiarity"], 45)  # 50 - 5
        self.assertEqual(row["status"], "learning")
        due_at = datetime.strptime(row["next_review_at"], "%Y-%m-%d %H:%M:%S")
        self.assertGreater((due_at - datetime.now()).total_seconds(), 0)

    def test_unknown_first_time_enters_step_one(self):
        info = db.mark_word_known(self.word_id, known=False)
        row = self._row()
        self.assertEqual(row["learning_step"], 1)
        self.assertEqual(row["current_interval"], 0)
        self.assertEqual(row["next_review"], datetime.now().strftime("%Y-%m-%d"))
        self.assertEqual(row["familiarity"], 20)
        self.assertEqual(row["wrong_count"], 1)
        self.assertEqual(row["lapses"], 1)
        self.assertIn("分钟后", info["next_label"])

    def test_unknown_resets_to_first_step(self):
        db.mark_word_known(self.word_id, known=True)   # step 1
        self._make_due(elapsed_minutes=10)
        db.mark_word_known(self.word_id, known=True)   # step 2
        before = self._row()["stability"]

        self._make_due(elapsed_minutes=24 * 60)
        db.mark_word_known(self.word_id, known=False)
        row = self._row()
        self.assertEqual(row["learning_step"], 1)
        self.assertEqual(row["next_review"], datetime.now().strftime("%Y-%m-%d"))
        self.assertEqual(row["current_interval"], 0)
        self.assertLess(row["stability"], before)
        self.assertEqual(row["lapses"], 1)

    def test_review_queue_waits_for_learning_step(self):
        db.mark_word_known(self.word_id, known=True)
        self.assertEqual(db.get_today_review_words(), [])

        self._make_due()
        words = db.get_today_review_words()
        self.assertEqual([w["word_id"] for w in words], [self.word_id])
        self.assertEqual(words[0]["learning_step"], 1)

    def test_legacy_word_due_by_date(self):
        with db.get_db() as conn:
            cur = conn.execute(
                "INSERT INTO words (word, meaning, exam_level, language) "
                "VALUES ('legacy', '旧词', 'cet6', 'en')"
            )
            legacy_id = cur.lastrowid
            conn.execute("""
                INSERT INTO user_words
                (word_id, status, familiarity, review_count,
                 current_interval, next_review, learning_step)
                VALUES (?, 'learning', 30, 1, 1, ?, 0)
            """, (legacy_id, datetime.now().strftime("%Y-%m-%d")))
        words = db.get_today_review_words()
        self.assertEqual([w["word_id"] for w in words], [legacy_id])

    def test_mastered_word_not_due(self):
        db.mark_word_known(self.word_id, known=True)
        db.mark_word_mastered(self.word_id)
        row = self._row()
        self.assertEqual(row["learning_step"], 4)
        self.assertIsNone(row["next_review_at"])
        self.assertEqual(db.get_today_review_words(), [])

    def test_next_due_review_hint(self):
        db.mark_word_known(self.word_id, known=True)
        hint = db.get_next_due_review()
        self.assertIsNotNone(hint)
        self.assertIn("分钟后", hint["label"])
        self.assertEqual(len(hint["at"]), 19)

    def test_review_forecast_buckets_and_overdue(self):
        today = datetime.now().date()

        # 单词 A：首次认识 → 10 分钟后（今天）
        db.mark_word_known(self.word_id, known=True)

        with db.get_db() as conn:
            conn.execute(
                "INSERT INTO words (word, meaning, exam_level, language) VALUES ('tomorrow', '明天', 'cet6', 'en')"
            )
            tomorrow_id = conn.execute(
                "SELECT id FROM words WHERE word='tomorrow'"
            ).fetchone()["id"]
            conn.execute(
                "INSERT INTO words (word, meaning, exam_level, language) VALUES ('overdue', '逾期', 'cet6', 'en')"
            )
            overdue_id = conn.execute(
                "SELECT id FROM words WHERE word='overdue'"
            ).fetchone()["id"]

        # 单词 B：首次不认识 → 今天；单词 C：已逾期
        db.mark_word_known(tomorrow_id, known=False)
        with db.get_db() as conn:
            conn.execute("""
                INSERT INTO user_words
                (word_id, status, familiarity, review_count, current_interval, next_review)
                VALUES (?, 'learning', 30, 1, 1, ?)
            """, (overdue_id, (today - timedelta(days=2)).isoformat()))

        # 错误卡：一张明天，一张逾期
        db.save_error_card("en", "speaking", "A1", "B1")
        db.save_error_card("en", "speaking", "A2", "B2")
        with db.get_db() as conn:
            conn.execute(
                "UPDATE review_cards SET next_review=? WHERE front='A2'",
                ((today - timedelta(days=1)).isoformat(),),
            )

        forecast = db.get_review_forecast(7)
        self.assertEqual(len(forecast["days"]), 7)
        self.assertEqual(forecast["overdue"], {"words": 1, "cards": 1})
        self.assertEqual(forecast["days"][0]["words"], 3)  # A + B + 逾期 C
        self.assertEqual(forecast["days"][0]["cards"], 1)
        self.assertEqual(forecast["days"][1]["words"], 0)
        self.assertEqual(forecast["days"][1]["cards"], 1)
        self.assertEqual(forecast["total"], 5)
        self.assertEqual(forecast["days"][0]["label"], "今天")
        self.assertGreaterEqual(forecast["days"][0]["word_pct"], 6)

    def test_answer_updates_familiarity_without_auto_mastery(self):
        db.mark_word_known(self.word_id, known=True)  # familiarity 50，step 1
        db.record_word_answer(self.word_id, True, exam_level="cet6")
        self.assertEqual(self._row()["familiarity"], 62)  # +12

        for _ in range(10):
            db.record_word_answer(self.word_id, True, exam_level="cet6")
        row = self._row()
        self.assertEqual(row["familiarity"], 100)  # 上限 100
        # 试卷答对只累积熟练度，不自动掌握，排期保持学习步
        self.assertEqual(row["status"], "learning")
        self.assertEqual(row["learning_step"], 1)
        self.assertIsNotNone(row["next_review_at"])

    def test_unseen_exam_word_stays_in_new_queue(self):
        db.record_word_answer(self.word_id, True, exam_level="cet6")
        row = self._row()
        self.assertIsNotNone(row)
        self.assertEqual(row["status"], "new")
        self.assertIsNone(row["next_review"])
        self.assertIsNone(row["next_review_at"])
        self.assertIn(self.word_id, [w["id"] for w in db.get_new_words(10)])
        self.assertEqual(db.get_today_review_words(), [])

    def test_mastered_word_wrong_exam_reenters_learning(self):
        db.mark_word_known(self.word_id, known=True)
        db.mark_word_mastered(self.word_id)
        db.record_word_answer(self.word_id, False, exam_level="cet6")

        row = self._row()
        self.assertEqual(row["status"], "learning")
        self.assertEqual(row["learning_step"], 1)
        self.assertEqual(row["familiarity"], 82)  # 100 - 18
        self.assertEqual(row["lapses"], 1)
        due_at = datetime.strptime(row["next_review_at"], "%Y-%m-%d %H:%M:%S")
        self.assertGreater((due_at - datetime.now()).total_seconds(), 0)

        self._make_due()
        self.assertIn(self.word_id, [w["word_id"] for w in db.get_today_review_words()])

    def test_legacy_word_enters_learning_steps_lazily(self):
        db.mark_word_known(self.word_id, known=True)
        with db.get_db() as conn:
            conn.execute("""
                UPDATE user_words
                SET status='learning', learning_step=0, stability=0,
                    difficulty=5.0, next_review=?, next_review_at=NULL,
                    last_review=datetime('now','localtime','-3 day')
                WHERE word_id=?
            """, (datetime.now().strftime("%Y-%m-%d"), self.word_id))

        info = db.mark_word_known(self.word_id, known=True)
        row = self._row()
        self.assertEqual(row["status"], "learning")
        self.assertEqual(row["learning_step"], 1)
        self.assertIn("分钟后", info["next_label"])

    def test_legacy_high_stability_stays_fsrs(self):
        db.mark_word_known(self.word_id, known=True)
        with db.get_db() as conn:
            conn.execute("""
                UPDATE user_words
                SET status='learning', learning_step=0, stability=90,
                    next_review=?, next_review_at=NULL,
                    last_review=datetime('now','localtime','-30 day')
                WHERE word_id=?
            """, (datetime.now().strftime("%Y-%m-%d"), self.word_id))

        db.mark_word_known(self.word_id, known=True)
        row = self._row()
        self.assertEqual(row["learning_step"], 4)
        self.assertGreaterEqual(row["current_interval"], 1)

    def test_exam_first_word_still_gets_learning_steps(self):
        # 先在试卷里遇到：建预览卡，词仍留在新词队列
        db.record_word_answer(self.word_id, True, exam_level="cet6")
        self.assertEqual(self._row()["status"], "new")

        # 之后到背单词页首次作答，仍应进入 10 分钟学习步
        info = db.mark_word_known(self.word_id, known=True)
        row = self._row()
        self.assertEqual(row["status"], "learning")
        self.assertEqual(row["learning_step"], 1)
        self.assertIn("分钟后", info["next_label"])
        self.assertIsNotNone(row["next_review_at"])

    def test_daily_review_progress_counts_unique_words(self):
        db.mark_word_known(self.word_id, known=True)  # 首次接触，不算复习
        self._make_due(elapsed_minutes=10)
        db.mark_word_known(self.word_id, known=True)  # 同一词的第二个学习步
        self._make_due(elapsed_minutes=24 * 60)
        db.mark_word_known(self.word_id, fuzzy=True)  # 仍是同一个词

        self.assertEqual(db.get_today_progress()["review"], 1)

    def test_exam_answer_does_not_consume_review_quota(self):
        db.record_word_answer(self.word_id, True, exam_level="cet6")
        db.record_word_answer(self.word_id, True, exam_level="cet6")
        self.assertEqual(db.get_today_progress()["review"], 0)

    def test_learning_step_repeat_bypasses_daily_cap(self):
        # word1：今天已经复习过一次，现在 10 分钟学习步再次到期
        db.mark_word_known(self.word_id, known=True)
        self._make_due(elapsed_minutes=10)
        db.mark_word_known(self.word_id, known=False)
        self._make_due(elapsed_minutes=10)

        # word2：今天首次到期，还没有复习过
        with db.get_db() as conn:
            conn.execute(
                "INSERT INTO words (word, meaning, exam_level, language) "
                "VALUES ('second', '第二个', 'cet6', 'en')"
            )
            second_id = conn.execute(
                "SELECT id FROM words WHERE word='second'"
            ).fetchone()["id"]
        db.mark_word_known(second_id, known=True)
        self._make_due(second_id, elapsed_minutes=10)

        db.set_setting("daily_review", 1)
        self.assertEqual(db.get_today_progress()["review"], 1)
        self.assertEqual(db.get_today_reviewed_word_ids(), {self.word_id})

        # 额度已满：已复习过的学习步复现仍放行，新到期词被挡住
        selected = db.get_due_review_words_for_quota(0)
        selected_ids = [w["word_id"] for w in selected]
        self.assertIn(self.word_id, selected_ids)
        self.assertNotIn(second_id, selected_ids)

        status = db.get_review_queue_status()
        self.assertEqual(status["due"], 1)
        self.assertEqual(status["blocked"], 1)

    def test_invalid_word_id_is_rejected(self):
        self.assertIsNone(db.mark_word_known(999999, known=True))
        self.assertFalse(db.mark_word_mastered(999999))
        with db.get_db() as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) c FROM user_words").fetchone()["c"], 0
            )

    def test_wrong_answer_floor_zero(self):
        db.mark_word_known(self.word_id, known=True)  # familiarity 50
        db.record_word_answer(self.word_id, False, exam_level="cet6")
        self.assertEqual(self._row()["familiarity"], 32)  # 50 - 18


class VocabularyApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._old_db_path = core.DB_PATH
        core.DB_PATH = os.path.join(self.tmp, "test.db")
        db.init_db()
        with db.get_db() as conn:
            conn.execute(
                "INSERT INTO words (word, meaning, exam_level, language) VALUES (?, ?, ?, ?)",
                ("apiword", "接口测试", "cet6", "en"),
            )
            self.word_id = conn.execute("SELECT id FROM words").fetchone()["id"]

        from app import app as flask_app
        flask_app.config["TESTING"] = True
        self.client = flask_app.test_client()

    def tearDown(self):
        core.DB_PATH = self._old_db_path
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_mark_word_validates_word_id(self):
        self.assertEqual(
            self.client.post("/api/mark_word", json={}).status_code, 400
        )
        self.assertEqual(
            self.client.post("/api/mark_word", json={"word_id": 999999}).status_code,
            404,
        )

    def test_mark_word_returns_next_review(self):
        resp = self.client.post(
            "/api/mark_word", json={"word_id": self.word_id, "known": True}
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(data["learning_step"], 1)
        self.assertIn("分钟后", data["next_label"])

    def test_next_due_endpoint(self):
        self.client.post(
            "/api/mark_word", json={"word_id": self.word_id, "known": True}
        )
        data = self.client.get("/api/review/next_due").get_json()
        self.assertEqual(data["due"], 0)
        self.assertEqual(data["blocked"], 0)
        self.assertIn("分钟后", data["next"]["label"])

    def _backdate(self, word_id, minutes=10):
        now = datetime.now()
        fmt = "%Y-%m-%d %H:%M:%S"
        with db.get_db() as conn:
            conn.execute(
                "UPDATE user_words SET next_review_at=?, last_review=? WHERE word_id=?",
                ((now - timedelta(minutes=1)).strftime(fmt),
                 (now - timedelta(minutes=minutes)).strftime(fmt), word_id),
            )

    def test_learning_step_repeat_still_in_review_page(self):
        # word1 今天已复习过，10 分钟学习步再次到期
        db.mark_word_known(self.word_id, known=True)
        self._backdate(self.word_id)
        db.mark_word_known(self.word_id, known=False)
        self._backdate(self.word_id)

        # word2 今天首次到期，还没有复习过
        with db.get_db() as conn:
            conn.execute(
                "INSERT INTO words (word, meaning, exam_level, language) "
                "VALUES ('newdue', '新到期', 'cet6', 'en')"
            )
            second_id = conn.execute(
                "SELECT id FROM words WHERE word='newdue'"
            ).fetchone()["id"]
        db.mark_word_known(second_id, known=True)
        self._backdate(second_id)

        db.set_setting("daily_review", 1)
        html = self.client.get(
            "/vocabulary?mode=review&start=1"
        ).get_data(as_text=True)
        # 已复习过的学习步复现仍可作答，不应被额度提示挡住
        self.assertIn("apiword", html)
        self.assertNotIn("仍有到期单词", html)
        self.assertNotIn("newdue", html)

    def test_mark_word_rejects_invalid_minutes(self):
        r = self.client.post(
            "/api/mark_word",
            json={"word_id": self.word_id, "minutes": "abc"},
        )
        self.assertEqual(r.status_code, 400)

    def test_exam_answer_validates_input(self):
        r = self.client.post(
            "/api/exam/answer", json={"word_id": "abc", "correct": True}
        )
        self.assertEqual(r.status_code, 400)

        r = self.client.post(
            "/api/exam/answer", json={"word_id": 999999, "correct": True}
        )
        self.assertEqual(r.status_code, 404)

        r = self.client.post(
            "/api/exam/answer", json={"word_id": self.word_id, "correct": "yes"}
        )
        self.assertEqual(r.status_code, 400)

        r = self.client.post(
            "/api/exam/answer", json={"word_id": self.word_id, "correct": True}
        )
        self.assertEqual(r.status_code, 200)


class MigrationTest(unittest.TestCase):
    def test_v5_user_words_gets_learning_columns(self):
        import sqlite3

        tmp = tempfile.mkdtemp()
        old_path = core.DB_PATH
        old_backup = core.BACKUP_DIR
        core.DB_PATH = os.path.join(tmp, "old.db")
        core.BACKUP_DIR = os.path.join(tmp, "backups")
        try:
            conn = sqlite3.connect(core.DB_PATH)
            conn.execute("""
                CREATE TABLE user_words (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    word_id INTEGER NOT NULL,
                    status TEXT DEFAULT 'new',
                    familiarity INTEGER DEFAULT 0,
                    review_count INTEGER DEFAULT 0,
                    correct_count INTEGER DEFAULT 0,
                    wrong_count INTEGER DEFAULT 0,
                    current_interval INTEGER DEFAULT 0,
                    next_review TEXT,
                    last_review TEXT,
                    added_at TEXT,
                    stability REAL DEFAULT 0,
                    difficulty REAL DEFAULT 5.0,
                    fsrs_state TEXT DEFAULT 'new',
                    lapses INTEGER DEFAULT 0
                )
            """)
            conn.execute("""
                CREATE TABLE review_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    word_id INTEGER NOT NULL,
                    language TEXT DEFAULT 'en',
                    rating INTEGER NOT NULL,
                    interval_days INTEGER DEFAULT 0,
                    is_first INTEGER DEFAULT 0,
                    stability_before REAL DEFAULT 0,
                    stability_after REAL DEFAULT 0,
                    reviewed_at TEXT
                )
            """)
            conn.execute("PRAGMA user_version = 5")
            conn.commit()
            conn.close()

            db.init_db()
            with db.get_db() as conn:
                cols = {r["name"] for r in conn.execute("PRAGMA table_info(user_words)")}
                log_cols = {
                    r["name"] for r in conn.execute("PRAGMA table_info(review_logs)")
                }
                study_cols = {
                    r["name"] for r in conn.execute("PRAGMA table_info(study_logs)")
                }
                version = conn.execute("PRAGMA user_version").fetchone()[0]
            self.assertIn("next_review_at", cols)
            self.assertIn("learning_step", cols)
            self.assertIn("source", log_cols)
            self.assertIn("learning_step", log_cols)
            self.assertIn("first_at", study_cols)
            self.assertIn("last_at", study_cols)
            self.assertEqual(version, 10)
        finally:
            core.DB_PATH = old_path
            core.BACKUP_DIR = old_backup
            shutil.rmtree(tmp, ignore_errors=True)

    def test_v8_removes_stranded_exam_cards(self):
        tmp = tempfile.mkdtemp()
        old_path = core.DB_PATH
        old_backup = core.BACKUP_DIR
        core.DB_PATH = os.path.join(tmp, "v8.db")
        core.BACKUP_DIR = os.path.join(tmp, "backups")
        try:
            db.init_db()
            with db.get_db() as conn:
                conn.execute(
                    "INSERT INTO words (word, meaning, exam_level, language) "
                    "VALUES ('stranded', '搁浅', 'cet6', 'en')"
                )
                stranded_id = conn.execute(
                    "SELECT id FROM words WHERE word='stranded'"
                ).fetchone()["id"]
                conn.execute(
                    "INSERT INTO words (word, meaning, exam_level, language) "
                    "VALUES ('paused', '暂停', 'cet6', 'en')"
                )
                paused_id = conn.execute(
                    "SELECT id FROM words WHERE word='paused'"
                ).fetchone()["id"]
                conn.execute("""
                    INSERT INTO user_words
                    (word_id, status, familiarity, learning_step)
                    VALUES (?, 'learning', 12, 0)
                """, (stranded_id,))
                conn.execute("""
                    INSERT INTO user_words
                    (word_id, status, familiarity, learning_step)
                    VALUES (?, 'skipped', 0, 0)
                """, (paused_id,))
                conn.execute("PRAGMA user_version = 7")

            db.init_db()
            with db.get_db() as conn:
                self.assertIsNone(conn.execute(
                    "SELECT id FROM user_words WHERE word_id=?", (stranded_id,)
                ).fetchone())
                self.assertIsNotNone(conn.execute(
                    "SELECT id FROM user_words WHERE word_id=?", (paused_id,)
                ).fetchone())
                self.assertEqual(
                    conn.execute("PRAGMA user_version").fetchone()[0], 10
                )
        finally:
            core.DB_PATH = old_path
            core.BACKUP_DIR = old_backup
            shutil.rmtree(tmp, ignore_errors=True)

    def test_v9_backfills_old_learning_step_logs(self):
        tmp = tempfile.mkdtemp()
        old_path = core.DB_PATH
        old_backup = core.BACKUP_DIR
        core.DB_PATH = os.path.join(tmp, "v9.db")
        core.BACKUP_DIR = os.path.join(tmp, "backups")
        try:
            db.init_db()
            with db.get_db() as conn:
                conn.execute(
                    "INSERT INTO words (word, meaning, exam_level, language) "
                    "VALUES ('v9word', '回填', 'cet6', 'en')"
                )
                word_id = conn.execute(
                    "SELECT id FROM words WHERE word='v9word'"
                ).fetchone()["id"]
                for interval in (0, 3):
                    conn.execute("""
                        INSERT INTO review_logs
                        (word_id, language, rating, interval_days, is_first,
                         source, learning_step, reviewed_at)
                        VALUES (?, 'en', 3, ?, 0, 'vocab', 0,
                                datetime('now','localtime'))
                    """, (word_id, interval))
                conn.execute("PRAGMA user_version = 8")

            db.init_db()
            with db.get_db() as conn:
                short = conn.execute(
                    "SELECT learning_step FROM review_logs WHERE interval_days=0"
                ).fetchone()["learning_step"]
                long = conn.execute(
                    "SELECT learning_step FROM review_logs WHERE interval_days=3"
                ).fetchone()["learning_step"]
                version = conn.execute("PRAGMA user_version").fetchone()[0]
            self.assertEqual(short, 1)   # 当天短间隔按学习步处理
            self.assertEqual(long, 0)    # 多天间隔仍是 FSRS
            self.assertEqual(version, 10)
        finally:
            core.DB_PATH = old_path
            core.BACKUP_DIR = old_backup
            shutil.rmtree(tmp, ignore_errors=True)


class ReviewCardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._old_db_path = core.DB_PATH
        core.DB_PATH = os.path.join(self.tmp, "test.db")
        db.init_db()

    def tearDown(self):
        core.DB_PATH = self._old_db_path
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_due(self):
        with db.get_db() as conn:
            conn.execute("UPDATE review_cards SET next_review=date('now')")

    def test_speaking_error_creates_card_for_tomorrow(self):
        errors = [{"original": "I go yesterday", "corrected": "I went yesterday",
                   "type": "语法", "explanation": "过去时"}]
        db.save_speaking_errors("en", "I go yesterday", errors)
        with db.get_db() as conn:
            row = conn.execute("SELECT * FROM review_cards").fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["front"], "I go yesterday")
        self.assertEqual(row["back"], "I went yesterday")
        self.assertEqual(row["source"], "speaking")
        self.assertEqual(row["next_review"],
                         (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d"))
        # 次日之前不进队列
        self.assertEqual(db.get_due_review_cards("en"), [])

    def test_three_correct_answers_graduate(self):
        db.save_error_card("en", "speaking", "He go", "He goes", "第三人称单数")
        self._make_due()
        cards = db.get_due_review_cards("en")
        self.assertEqual(len(cards), 1)
        card_id = cards[0]["id"]

        card = db.review_error_card(card_id, True)
        self.assertEqual(card["stage"], 1)
        self.assertEqual(card["status"], "learning")
        card = db.review_error_card(card_id, True)
        self.assertEqual(card["stage"], 2)
        card = db.review_error_card(card_id, True)
        self.assertEqual(card["status"], "mastered")
        self.assertEqual(db.get_due_review_cards("en"), [])

        stats = db.get_review_card_stats("en")
        self.assertEqual(stats["due"], 0)
        self.assertEqual(stats["mastered"], 1)

    def test_wrong_answer_resets_stage(self):
        db.save_error_card("en", "speaking", "He go", "He goes")
        self._make_due()
        card_id = db.get_due_review_cards("en")[0]["id"]

        db.review_error_card(card_id, True)
        card = db.review_error_card(card_id, False)
        self.assertEqual(card["stage"], 0)
        self.assertEqual(card["next_review"], datetime.now().strftime("%Y-%m-%d"))
        self.assertEqual(len(db.get_due_review_cards("en")), 1)

    def test_writing_issues_create_cards(self):
        issues = [{"original": "a apple", "suggestion": "an apple",
                   "explanation": "冠词", "type": "语法"}]
        saved = db.save_writing_error_cards("en", issues, "My Day")
        self.assertEqual(saved, 1)
        with db.get_db() as conn:
            row = conn.execute("SELECT * FROM review_cards").fetchone()
        self.assertEqual(row["source"], "writing")
        self.assertEqual(row["source_ref"], "My Day")

    def test_repeated_error_reopens_mastered_card(self):
        db.save_error_card("en", "speaking", "He go", "He goes")
        self._make_due()
        card_id = db.get_due_review_cards("en")[0]["id"]
        for _ in range(3):
            db.review_error_card(card_id, True)
        with db.get_db() as conn:
            self.assertEqual(
                conn.execute("SELECT status FROM review_cards").fetchone()["status"],
                "mastered",
            )

        db.save_speaking_errors("en", "He go", [{
            "original": "He go", "corrected": "He goes", "type": "语法",
            "explanation": "第三人称单数",
        }])
        with db.get_db() as conn:
            row = conn.execute("SELECT * FROM review_cards").fetchone()
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["stage"], 0)


if __name__ == "__main__":
    unittest.main()
