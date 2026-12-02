# -*- coding: utf-8 -*-
"""例句生成、覆盖率与批量补全测试"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import models.database as db

SAMPLE = ({"example": "They abandoned the plan.", "example_cn": "他们放弃了计划。"}, None)


class WordExampleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = mock.patch(
            "models.db_core.DB_PATH", os.path.join(self.tmp.name, "test.db")
        )
        self.patch.start()
        db.init_db()
        with db.get_db() as conn:
            for level in ("cet6", "ielts"):
                conn.execute(
                    "INSERT INTO words (word, meaning, pos, exam_level, language) "
                    "VALUES ('abandon', '放弃', 'v.', ?, 'en')",
                    (level,),
                )
            conn.execute(
                "INSERT INTO words (word, meaning, pos, exam_level, language) "
                "VALUES ('benefit', '好处', 'n.', 'cet6', 'en')"
            )
            self.word_id = conn.execute(
                "SELECT id FROM words WHERE word='abandon' ORDER BY id LIMIT 1"
            ).fetchone()["id"]

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_generate_and_cache_syncs_levels(self):
        from services import word_example as we

        with mock.patch.object(we, "_chat_json", return_value=SAMPLE) as mocked:
            example, example_cn = we.ensure_example(self.word_id)
            self.assertEqual(example, "They abandoned the plan.")
            self.assertEqual(example_cn, "他们放弃了计划。")
            self.assertEqual(we.ensure_example(self.word_id)[0], example)
            self.assertEqual(mocked.call_count, 1)

        with db.get_db() as conn:
            rows = conn.execute(
                "SELECT example FROM words WHERE word='abandon'"
            ).fetchall()
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["example"] for r in rows))

    def test_coverage_and_backfill(self):
        from services import word_example as we

        before = we.example_coverage("en")
        self.assertEqual(before["total"], 2)
        self.assertEqual(before["covered"], 0)

        with mock.patch.object(we, "_chat_json", return_value=SAMPLE):
            result = we.backfill_examples(limit=5, language="en")

        self.assertEqual(result["processed"], 2)
        self.assertEqual(result["remaining"], 0)
        after = we.example_coverage("en")
        self.assertEqual(after["covered"], 2)
        self.assertEqual(after["percent"], 100)

    def test_api_endpoints(self):
        from app import app as flask_app
        from services import word_example as we

        client = flask_app.test_client()
        status = client.get("/api/examples/status").get_json()
        self.assertTrue(status["success"])
        self.assertEqual(status["total"], 2)

        with mock.patch.object(we, "_chat_json", return_value=SAMPLE):
            one = client.get(
                f"/api/word/example?word_id={self.word_id}"
            ).get_json()
            self.assertEqual(one["example"], "They abandoned the plan.")

            batch = client.post(
                "/api/examples/backfill", json={"limit": 5}
            ).get_json()
        self.assertTrue(batch["success"])
        self.assertGreaterEqual(batch["processed"], 1)


if __name__ == "__main__":
    unittest.main()
