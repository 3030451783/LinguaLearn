# -*- coding: utf-8 -*-
"""AI 讲解 / 口语错误 / 周报缓存测试"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import database as db
from services.ai_coach import generate_coach_report, normalize_coach
from services.ai_content import adaptation_for, normalize_listening, normalize_reading
from services.ai_explain import normalize_errors, normalize_explanation
from services.ai_writer import _extract_json


class NormalizeTest(unittest.TestCase):
    def test_normalize_explanation_filters_empty(self):
        data = {
            "summary": "核心含义",
            "memory_tip": "联想记忆",
            "examples": [
                {"sentence": "An example.", "translation": "一个例子。"},
                {"sentence": "", "translation": "空"},
                "bad",
            ],
            "confusions": [
                {"word": "affect", "difference": "动词"},
                {"word": "", "difference": "空"},
            ],
        }
        result = normalize_explanation(data)
        self.assertEqual(result["summary"], "核心含义")
        self.assertEqual(len(result["examples"]), 1)
        self.assertEqual(len(result["confusions"]), 1)

    def test_normalize_errors_filters_invalid(self):
        data = {"errors": [
            {"original": "I go", "corrected": "I went", "type": "语法", "explanation": "过去时"},
            {"original": "same", "corrected": "same"},
            {"original": "", "corrected": "x"},
            "bad",
        ]}
        result = normalize_errors(data)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["corrected"], "I went")

    def test_extract_json_tolerates_trailing_comma(self):
        data = _extract_json('{"headline": "ok", "insights": ["a", "b",],}')
        self.assertEqual(data["headline"], "ok")
        self.assertEqual(data["insights"], ["a", "b"])

    def test_normalize_coach_limits(self):
        data = {"headline": "稳步前进", "insights": ["a", "b", "c", "d", "e"],
                "next_week": ["1", "2"], "daily_tip": "复习 10 个单词"}
        result = normalize_coach(data)
        self.assertEqual(len(result["insights"]), 4)
        self.assertEqual(len(result["next_week"]), 2)


class CoachPromptTest(unittest.TestCase):
    def test_prompt_includes_fsrs_and_error_cards(self):
        captured = {}

        def fake_chat(system, user, **kwargs):
            captured["user"] = user
            return ({"headline": "稳", "insights": ["a"], "next_week": ["b"],
                     "daily_tip": "c"}, None)

        with mock.patch.multiple(
            "services.ai_coach",
            get_language=mock.Mock(return_value="en"),
            get_current_level=mock.Mock(return_value="cet6"),
            get_weekly_report=mock.Mock(return_value={
                "summary": {}, "skills": {}, "modules": {}, "suggestions": [],
            }),
            get_top_speaking_errors=mock.Mock(return_value=[]),
            get_fsrs_stats=mock.Mock(return_value={
                "due": 5, "avg_stability": 2.5, "lapses": 3,
            }),
            get_review_card_stats=mock.Mock(return_value={
                "due": 2, "mastered": 1,
            }),
            get_ai_config=mock.Mock(return_value={"model": "test-model"}),
            _chat_json=mock.Mock(side_effect=fake_chat),
        ):
            report, model, error = generate_coach_report()

        self.assertIsNone(error)
        self.assertEqual(model, "test-model")
        self.assertIn("FSRS复习调度", captured["user"])
        self.assertIn("avg_stability", captured["user"])
        self.assertIn("错误复盘卡", captured["user"])
        self.assertEqual(report["headline"], "稳")


class ContentNormalizeTest(unittest.TestCase):
    def test_reading_accepts_valid_payload(self):
        data = {
            "title": "Test Passage",
            "category": "科技",
            "content": "A" * 120,
            "questions": [
                {"q": "Q1?", "options": ["a", "b", "c", "d"], "answer": 2},
                {"q": "Q2?", "options": ["a", "b", "c"], "answer": 0},
            ],
            "vocab": [{"word": "test", "meaning": "测试"}],
        }
        result = normalize_reading(data, "cet6")
        self.assertIsNotNone(result)
        self.assertEqual(result["level"], "CET-6")
        self.assertEqual(len(result["questions"]), 2)
        self.assertEqual(result["questions"][0]["answer"], 2)

    def test_reading_rejects_short_or_invalid(self):
        self.assertIsNone(normalize_reading({"title": "x", "content": "short"}, "cet6"))
        bad_answer = {
            "title": "x", "content": "A" * 120,
            "questions": [
                {"q": "Q1?", "options": ["a", "b"], "answer": 0},
                {"q": "Q2?", "options": ["a", "b"], "answer": 9},
            ],
        }
        self.assertIsNone(normalize_reading(bad_answer, "cet6"))

    def test_listening_requires_sentences_and_questions(self):
        data = {
            "title": "Campus Talk",
            "topic": "校园生活",
            "sentences": ["One.", "Two.", "Three."],
            "questions": [
                {"q": "Q1?", "options": ["a", "b", "c"], "answer": 1},
                {"q": "Q2?", "options": ["a", "b", "c"], "answer": 2},
            ],
        }
        result = normalize_listening(data, "ilts")  # 未知级别走默认
        self.assertIsNotNone(result)
        self.assertEqual(result["accent"], "AI 语音")
        self.assertEqual(len(result["sentences"]), 3)

        data["sentences"] = ["Only one."]
        self.assertIsNone(normalize_listening(data, "cet6"))


class AdaptationTest(unittest.TestCase):
    def test_requires_two_practices(self):
        self.assertIsNone(adaptation_for("en", "cet6", "reading", {
            "practiced": 1, "accuracy": 100,
        }))

    def test_harder_and_easier(self):
        harder = adaptation_for("en", "cet6", "reading", {
            "practiced": 3, "accuracy": 90,
        })
        self.assertEqual(harder["mode"], "harder")
        self.assertEqual(harder["target_level"], "ielts")
        self.assertIn("提高难度", harder["label"])

        easier = adaptation_for("en", "cet6", "reading", {
            "practiced": 3, "accuracy": 50,
        })
        self.assertEqual(easier["mode"], "easier")
        self.assertEqual(easier["target_level"], "cet6")

        steady = adaptation_for("en", "cet6", "reading", {
            "practiced": 3, "accuracy": 70,
        })
        self.assertIsNone(steady)

    def test_top_level_extends_length(self):
        rec = adaptation_for("en", "gre", "reading", {
            "practiced": 4, "accuracy": 95,
        })
        self.assertEqual(rec["mode"], "harder")
        self.assertEqual(rec["target_level"], "gre")
        self.assertIn("篇幅增加", rec["prompt"])


class QuizMistakeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test.db")
        self.patch = mock.patch("models.db_core.DB_PATH", self.db_path)
        self.patch.start()
        db.init_db()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_reading_mistakes_saved_and_cards_created(self):
        mistakes = [
            {"question": "What is the main idea?",
             "user_answer": "Option A", "correct_answer": "Option B"},
            {"question": "Why did the author write this?",
             "user_answer": "Option C", "correct_answer": "Option D"},
        ]
        self.assertEqual(
            db.save_quiz_mistakes("en", "reading", "Test Passage", mistakes), 2
        )

        with db.get_db() as conn:
            wrong = conn.execute(
                "SELECT * FROM wrong_questions ORDER BY id"
            ).fetchall()
            cards = conn.execute(
                "SELECT * FROM review_cards ORDER BY id"
            ).fetchall()

        self.assertEqual(len(wrong), 2)
        self.assertEqual(wrong[0]["source"], "reading")
        self.assertEqual(wrong[0]["question"], "What is the main idea?")
        self.assertEqual(len(cards), 2)
        self.assertEqual(cards[0]["source"], "reading")
        self.assertEqual(cards[0]["front"], "What is the main idea?")
        self.assertEqual(cards[0]["back"], "Option B")
        self.assertIn("Test Passage", cards[0]["note"])

        # 重复提交不重复入库错题，但会重置同名复习卡
        db.save_quiz_mistakes("en", "reading", "Test Passage", mistakes)
        with db.get_db() as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) c FROM wrong_questions").fetchone()["c"], 2
            )
            self.assertEqual(
                conn.execute("SELECT COUNT(*) c FROM review_cards").fetchone()["c"], 2
            )


class AIUsageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test.db")
        self.patch = mock.patch("models.db_core.DB_PATH", self.db_path)
        self.patch.start()
        db.init_db()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_reading_usage_stats_and_item_list(self):
        cid = db.save_ai_content("reading", "en", "cet6", {
            "title": "AI Reading",
            "content": "word " * 80,
            "questions": [{"q": "Q?", "options": ["a", "b", "c"], "answer": 1}],
        }, "test-model")
        with db.get_db() as conn:
            for _ in range(2):
                conn.execute("""
                    INSERT INTO reading_records
                    (passage_id, title, words_read, reading_time,
                     questions_total, questions_correct, language)
                    VALUES (?, 'AI Reading', 80, 60, 4, 3, 'en')
                """, (f"ai:{cid}",))

        stats = db.get_ai_content_stats("en", "cet6")["reading"]
        self.assertEqual(stats["generated"], 1)
        self.assertEqual(stats["practiced"], 2)
        self.assertEqual(stats["accuracy"], 75.0)
        self.assertTrue(stats["last_used"])

        item = db.list_ai_content("reading", "en", "cet6")[0]
        self.assertEqual(item["practice_count"], 2)
        self.assertEqual(item["accuracy"], 75.0)
        self.assertTrue(item["last_used"])

    def test_listening_usage_stats(self):
        cid = db.save_ai_content("listening", "en", "cet6", {
            "title": "AI Listening",
            "sentences": ["one", "two", "three"],
            "questions": [
                {"q": "Q1?", "options": ["a", "b", "c"], "answer": 0},
                {"q": "Q2?", "options": ["a", "b", "c"], "answer": 2},
            ],
        }, "test-model")
        with db.get_db() as conn:
            conn.execute("""
                INSERT INTO listening_records
                (script_id, total_questions, correct_count, score, language)
                VALUES (?, 3, 2, 66.7, 'en')
            """, (f"ai:{cid}",))

        stats = db.get_ai_content_stats("en", "cet6")["listening"]
        self.assertEqual(stats["generated"], 1)
        self.assertEqual(stats["practiced"], 1)
        self.assertEqual(stats["accuracy"], 66.7)

        item = db.list_ai_content("listening", "en", "cet6")[0]
        self.assertEqual(item["practice_count"], 1)
        self.assertEqual(item["accuracy"], 66.7)


    def test_delete_ai_content_and_clear(self):
        rid = db.save_ai_content(
            "reading", "en", "cet6",
            {"title": "R", "content": "x", "questions": []},
        )
        lid = db.save_ai_content(
            "listening", "en", "cet6",
            {"title": "L", "sentences": [], "questions": []},
        )
        self.assertTrue(db.delete_ai_content(rid))
        self.assertFalse(db.delete_ai_content(rid))
        self.assertIsNotNone(db.get_ai_content(lid))
        self.assertEqual(db.delete_all_ai_content("listening", "en", "cet6"), 1)
        self.assertIsNone(db.get_ai_content(lid))

    def test_delete_ai_content_api(self):
        from app import app as flask_app

        cid = db.save_ai_content(
            "reading", "en", "cet6",
            {"title": "R", "content": "x", "questions": []},
        )
        client = flask_app.test_client()
        resp = client.delete(f"/api/ai/content/{cid}").get_json()
        self.assertTrue(resp["success"])
        self.assertEqual(client.delete(f"/api/ai/content/{cid}").status_code, 404)


class CacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test.db")
        self.patch = mock.patch("models.db_core.DB_PATH", self.db_path)
        self.patch.start()
        db.init_db()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_explanation_cache_roundtrip(self):
        db.save_explanation("word:en:1", "word", '{"summary":"测试"}', "qwen")
        row = db.get_cached_explanation("word:en:1")
        self.assertEqual(json.loads(row["content"])["summary"], "测试")

    def test_speaking_error_upsert_count(self):
        error = {"original": "go", "corrected": "went", "type": "语法", "explanation": "过去时"}
        db.save_speaking_errors("en", "I go yesterday", [error])
        db.save_speaking_errors("en", "I go yesterday", [error])
        rows = db.get_top_speaking_errors("en", days=7, limit=5)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["count"], 2)

    def test_coach_report_cache(self):
        db.save_coach_report("2026-W47:en", '{"headline":"ok"}', "qwen")
        row = db.get_cached_coach_report("2026-W47:en")
        self.assertEqual(json.loads(row["content"])["headline"], "ok")


if __name__ == "__main__":
    unittest.main()
