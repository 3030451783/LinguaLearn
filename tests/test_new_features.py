# -*- coding: utf-8 -*-
"""顽固词 / 保持率 / AI 反馈 / 场景对话 / 工程项测试"""
import os
import sys
import tempfile
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import database as db
from routes.api_system import BACKUP_TABLES, _is_newer
from services.ai_dialogue import normalize_dialogue, reply_dialogue
from services.ai_explain import normalize_leech


class TempDBTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test.db")
        self.patch = mock.patch("models.db_core.DB_PATH", self.db_path)
        self.patch.start()
        db.init_db()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def add_word(self, word="abandon", meaning="放弃", level="cet6", language="en"):
        with db.get_db() as conn:
            cur = conn.execute(
                "INSERT INTO words (word, meaning, exam_level, language) VALUES (?, ?, ?, ?)",
                (word, meaning, level, language),
            )
            return cur.lastrowid

    def add_user_word(self, word_id, status="learning", lapses=0, wrong_count=0):
        with db.get_db() as conn:
            conn.execute("""
                INSERT INTO user_words
                (word_id, status, lapses, wrong_count, stability, difficulty, next_review)
                VALUES (?, ?, ?, ?, 2.0, 5.0, '2026-01-01')
            """, (word_id, status, lapses, wrong_count))


class LeechTest(TempDBTest):
    def test_filter_and_reset(self):
        leech_id = self.add_word("abandon")
        normal_id = self.add_word("benefit")
        mastered_id = self.add_word("crucial")

        self.add_user_word(leech_id, "learning", lapses=3, wrong_count=1)
        self.add_user_word(normal_id, "learning", lapses=0, wrong_count=0)
        self.add_user_word(mastered_id, "mastered", lapses=9, wrong_count=9)

        rows = db.get_leech_words()
        self.assertEqual([r["id"] for r in rows], [leech_id])

        self.assertTrue(db.reset_word_schedule(leech_id))
        with db.get_db() as conn:
            row = conn.execute(
                "SELECT * FROM user_words WHERE word_id=?", (leech_id,)
            ).fetchone()
        self.assertEqual(row["status"], "learning")
        self.assertEqual(row["lapses"], 0)
        self.assertEqual(row["stability"], 0)
        self.assertEqual(row["difficulty"], 5.0)
        self.assertEqual(row["current_interval"], 0)
        self.assertEqual(row["next_review"], datetime.now().strftime("%Y-%m-%d"))
        self.assertEqual(row["learning_step"], 1)
        self.assertIsNotNone(row["next_review_at"])
        self.assertIn(leech_id, [w["word_id"] for w in db.get_today_review_words()])

    def test_pause_keeps_leech_but_hides_from_review(self):
        word_id = self.add_word()
        self.add_user_word(word_id, "learning", lapses=2)
        self.assertTrue(db.pause_word(word_id))

        rows = db.get_leech_words()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "skipped")
        self.assertEqual(db.get_today_review_words(), [])

        with db.get_db() as conn:
            row = conn.execute(
                "SELECT status, next_review FROM user_words WHERE word_id=?", (word_id,)
            ).fetchone()
        self.assertEqual(row["status"], "skipped")
        self.assertIsNone(row["next_review"])

    def test_mastered_words_can_be_listed_and_reset(self):
        word_id = self.add_word("masteredword", "已掌握词")
        self.assertTrue(db.mark_word_mastered(word_id))

        items = db.get_mastered_words(10)
        self.assertIn(word_id, [r["id"] for r in items])

        self.assertTrue(db.reset_word_schedule(word_id))
        self.assertNotIn(word_id, [r["id"] for r in db.get_mastered_words(10)])
        with db.get_db() as conn:
            row = conn.execute(
                "SELECT status, learning_step, next_review_at "
                "FROM user_words WHERE word_id=?", (word_id,)
            ).fetchone()
        self.assertEqual(row["status"], "learning")
        self.assertEqual(row["learning_step"], 1)
        self.assertIsNotNone(row["next_review_at"])

    def test_mastered_words_support_search(self):
        alpha = self.add_word("alpha_mastered", "甲词")
        beta = self.add_word("beta_mastered", "乙词")
        db.mark_word_mastered(alpha)
        db.mark_word_mastered(beta)

        self.assertEqual(
            [w["id"] for w in db.get_mastered_words(10, query="alpha")],
            [alpha],
        )
        self.assertEqual(
            [w["id"] for w in db.get_mastered_words(10, query="乙")],
            [beta],
        )


class RetentionTest(TempDBTest):
    def test_logs_and_buckets(self):
        word_id = self.add_word()
        db.mark_word_known(word_id, known=False)
        db.mark_word_known(word_id, fuzzy=True)
        db.mark_word_known(word_id, known=True)

        with db.get_db() as conn:
            rows = conn.execute(
                "SELECT rating, is_first, source, learning_step "
                "FROM review_logs ORDER BY id"
            ).fetchall()
        self.assertEqual([r["rating"] for r in rows], [1, 2, 3])
        # 首次接触标记为 is_first；后两次仍是 10 分钟学习步
        self.assertEqual([r["is_first"] for r in rows], [1, 0, 0])
        self.assertEqual([r["learning_step"] for r in rows], [0, 1, 1])
        self.assertTrue(all(r["source"] == "vocab" for r in rows))

        # 学习步复习不进入 FSRS 保持率
        self.assertEqual(db.get_retention_stats(30)["total"], 0)

        # 直接写入两条已毕业的 FSRS 复习日志
        with db.get_db() as conn:
            conn.executemany("""
                INSERT INTO review_logs
                (word_id, language, rating, interval_days, is_first, source,
                 learning_step, stability_before, stability_after, reviewed_at)
                VALUES (?, 'en', ?, ?, 0, 'vocab', 4, ?, ?,
                        datetime('now','localtime'))
            """, [
                (word_id, 3, 1, 5.0, 6.0),
                (word_id, 1, 3, 6.0, 5.0),
            ])

        stats = db.get_retention_stats(30)
        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["success"], 1)
        self.assertEqual(stats["fail"], 1)
        self.assertEqual(stats["retention"], 50.0)
        self.assertEqual(len(stats["buckets"]), 6)
        self.assertEqual(stats["buckets"][0]["count"], 1)   # 1 天
        self.assertEqual(stats["buckets"][0]["retention"], 100.0)
        self.assertEqual(stats["buckets"][1]["count"], 1)   # 3 天
        self.assertEqual(stats["buckets"][1]["retention"], 0.0)

    def test_exam_answer_logged_after_first(self):
        word_id = self.add_word()
        # 未学过的词：试卷作答建预览卡，词仍留在新词队列
        db.record_word_answer(word_id, correct=True)
        with db.get_db() as conn:
            preview = conn.execute(
                "SELECT status, next_review, familiarity FROM user_words WHERE word_id=?",
                (word_id,),
            ).fetchone()
        self.assertEqual(preview["status"], "new")
        self.assertIsNone(preview["next_review"])
        self.assertGreater(preview["familiarity"], 0)
        self.assertIn(word_id, [w["id"] for w in db.get_new_words(10)])
        self.assertEqual(db.get_retention_stats(30)["total"], 0)

        # 学过之后再答错：日志记录，词回到第 1 个学习步
        db.mark_word_known(word_id, known=True)
        with db.get_db() as conn:
            conn.execute("""
                UPDATE user_words
                SET last_review=datetime('now','localtime','-1 day'), stability=3.0
                WHERE word_id=?
            """, (word_id,))

        db.record_word_answer(word_id, correct=False)
        with db.get_db() as conn:
            log = conn.execute(
                "SELECT rating, interval_days, is_first, source, learning_step "
                "FROM review_logs ORDER BY id DESC LIMIT 1"
            ).fetchone()
            row = conn.execute(
                "SELECT status, learning_step, next_review_at, lapses "
                "FROM user_words WHERE word_id=?", (word_id,)
            ).fetchone()
        self.assertEqual(log["rating"], 1)
        self.assertEqual(log["is_first"], 0)
        self.assertGreaterEqual(log["interval_days"], 1)
        self.assertEqual(log["source"], "exam")
        self.assertEqual(row["status"], "learning")
        self.assertEqual(row["learning_step"], 1)
        self.assertIsNotNone(row["next_review_at"])
        self.assertEqual(row["lapses"], 1)
        # 试卷作答不进入 FSRS 保持率
        self.assertEqual(db.get_retention_stats(30)["total"], 0)

    def test_new_words_dedupe_across_levels(self):
        # 同一单词在不同 exam_level 各有一行
        cet6_id = self.add_word("dupword", "重复", level="cet6")
        ielts_id = self.add_word("dupword", "重复", level="ielts")

        # 新词队列里只出现一次（取最小 id 作为代表行）
        ids = [w["id"] for w in db.get_new_words(10)]
        self.assertEqual(ids.count(cet6_id), 1)
        self.assertNotIn(ielts_id, ids)

        # 在 cet6 下学过之后，切到 ielts 也不应再作为新词出现
        db.mark_word_known(cet6_id, known=True)
        ids_after = [w["id"] for w in db.get_new_words(10)]
        self.assertNotIn(cet6_id, ids_after)
        self.assertNotIn(ielts_id, ids_after)

    def test_log_study_records_checkin_time(self):
        db.log_study(minutes=5, new_words=1)
        with db.get_db() as conn:
            row = conn.execute(
                "SELECT first_at, last_at FROM study_logs"
            ).fetchone()
        self.assertIsNotNone(row["first_at"])
        self.assertIsNotNone(row["last_at"])

    def test_checkin_calendar_marks_today(self):
        from datetime import date

        db.log_study(minutes=7, new_words=2)
        month = db.get_checkin_month()
        today = date.today().strftime("%Y-%m-%d")
        cells = [c for week in month["weeks"] for c in week
                 if c and c["date"] == today]
        self.assertEqual(len(cells), 1)
        self.assertTrue(cells[0]["checked"])
        self.assertEqual(cells[0]["minutes"], 7)
        self.assertIsNotNone(cells[0]["first_at"])
        self.assertEqual(month["checked_days"], 1)

    def test_checkin_streak_counts_consecutive_days(self):
        from datetime import timedelta

        today = datetime.now().date()
        with db.get_db() as conn:
            for offset in (0, 1):
                d = (today - timedelta(days=offset)).strftime("%Y-%m-%d")
                conn.execute(
                    "INSERT INTO study_logs "
                    "(date, study_minutes, exam_level, first_at, last_at) "
                    "VALUES (?, 5, 'cet6', ?, ?)",
                    (d, d + " 09:00:00", d + " 20:00:00"),
                )
        stats = db.get_checkin_stats()
        self.assertEqual(stats["current_streak"], 2)
        self.assertEqual(stats["longest_streak"], 2)
        self.assertEqual(stats["total_days"], 2)
        self.assertEqual(db.get_streak(), 2)


class AIFeedbackTest(TempDBTest):
    def test_feedback_and_favorite_roundtrip(self):
        content_id = db.save_ai_content("reading", "en", "cet6", {
            "title": "Feedback Test",
            "content": "word " * 80,
            "questions": [{"q": "Q?", "options": ["a", "b", "c"], "answer": 1}],
        }, "test-model")

        self.assertEqual(
            db.set_ai_content_feedback(content_id, feedback=1)["feedback"], 1
        )
        self.assertEqual(
            db.set_ai_content_feedback(content_id, favorite=1)["favorite"], 1
        )

        item = db.list_ai_content("reading", "en", "cet6")[0]
        self.assertEqual(item["feedback"], 1)
        self.assertEqual(item["favorite"], 1)

        self.assertIsNone(db.set_ai_content_feedback(content_id, feedback=5))
        self.assertIsNone(db.set_ai_content_feedback(9999, feedback=1))


class DialogueTest(TempDBTest):
    def test_normalize_dialogue(self):
        data = {
            "reply": "Sure, here is the menu.",
            "correction": {
                "original": "I go yesterday",
                "corrected": "I went yesterday",
                "type": "语法",
                "explanation": "过去时",
            },
        }
        result = normalize_dialogue(data)
        self.assertEqual(result["reply"], "Sure, here is the menu.")
        self.assertEqual(result["correction"]["corrected"], "I went yesterday")

        self.assertIsNone(normalize_dialogue({"reply": ""}))
        same = normalize_dialogue({
            "reply": "ok",
            "correction": {"original": "same", "corrected": "same"},
        })
        self.assertIsNone(same["correction"])

    def test_reply_dialogue_uses_model(self):
        fake = ({"reply": "Hello! What would you like?",
                 "correction": {"original": "I want food", "corrected": "I'd like some food",
                                "type": "用词", "explanation": "更礼貌"}}, None)
        with mock.patch("services.ai_dialogue._chat_json", return_value=fake):
            result, error = reply_dialogue(
                "en", "restaurant", "cet6", [], "I want food"
            )
        self.assertIsNone(error)
        self.assertEqual(result["reply"], "Hello! What would you like?")
        self.assertEqual(result["correction"]["type"], "用词")

    def test_session_roundtrip_and_error_card(self):
        session_id = db.create_dialogue_session(
            "en", "restaurant", "cet6",
            [{"role": "assistant", "content": "Hi"}],
        )
        session = db.get_dialogue_session(session_id)
        self.assertEqual(session["messages"][0]["content"], "Hi")

        db.update_dialogue_session(
            session_id, session["messages"] + [{"role": "user", "content": "Hello"}]
        )
        self.assertEqual(len(db.get_dialogue_session(session_id)["messages"]), 2)

        saved = db.save_speaking_errors(
            "en", "I go yesterday",
            [{"original": "go", "corrected": "went", "type": "语法", "explanation": "过去时"}],
            source="dialogue", card_source="dialogue",
        )
        self.assertEqual(saved, 1)
        with db.get_db() as conn:
            card = conn.execute("SELECT * FROM review_cards").fetchone()
        self.assertEqual(card["source"], "dialogue")

    def test_session_pruning(self):
        for i in range(db.DIALOGUE_SESSION_LIMIT + 5):
            db.create_dialogue_session(
                "en", "restaurant", "cet6",
                [{"role": "assistant", "content": str(i)}],
            )
        with db.get_db() as conn:
            count = conn.execute(
                "SELECT COUNT(*) c FROM dialogue_sessions"
            ).fetchone()["c"]
            oldest = conn.execute(
                "SELECT MIN(id) m FROM dialogue_sessions"
            ).fetchone()["m"]
        self.assertEqual(count, db.DIALOGUE_SESSION_LIMIT)
        self.assertEqual(oldest, 6)


class NormalizeLeechTest(unittest.TestCase):
    def test_normalize_leech(self):
        result = normalize_leech({
            "mnemonic": "联想",
            "root": "ab-",
            "contrast": "与 give up 区别",
            "example": {"sentence": "He abandoned it.", "translation": "他放弃了。"},
        })
        self.assertEqual(result["mnemonic"], "联想")
        self.assertEqual(result["example"]["sentence"], "He abandoned it.")
        self.assertEqual(result["example"]["translation"], "他放弃了。")


class EngineeringTest(unittest.TestCase):
    def test_crash_log_written(self):
        import app as app_module

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(app_module, "LOG_DIR", tmp):
                try:
                    raise ValueError("boom")
                except ValueError:
                    app_module._append_crash_log(*sys.exc_info())
            path = os.path.join(tmp, "crash.log")
            self.assertTrue(os.path.exists(path))
            with open(path, encoding="utf-8") as f:
                content = f.read()
        self.assertIn("ValueError: boom", content)

    def test_version_compare(self):
        self.assertTrue(_is_newer("2.1.0", "2.0.0"))
        self.assertTrue(_is_newer("2.0.10", "2.0.9"))
        self.assertFalse(_is_newer("2.0.0", "2.0.0"))
        self.assertFalse(_is_newer("", "2.0.0"))

    def test_backup_tables_include_new_features(self):
        for table in ("ai_content", "review_logs", "dialogue_sessions",
                      "review_cards", "speaking_errors"):
            self.assertIn(table, BACKUP_TABLES)


if __name__ == "__main__":
    unittest.main()
