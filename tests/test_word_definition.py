# -*- coding: utf-8 -*-
"""英文注释生成与缓存测试（看注释拼写模式）"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import models.database as db
import models.db_core as core


class WordDefinitionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._old_db_path = core.DB_PATH
        core.DB_PATH = os.path.join(self.tmp, "test.db")
        db.init_db()
        with db.get_db() as conn:
            conn.execute(
                "INSERT INTO words (word, meaning, pos, exam_level, language) "
                "VALUES (?, ?, ?, ?, ?)",
                ("abandon", "放弃；抛弃", "v.", "cet6", "en"),
            )
            self.word_id = conn.execute(
                "SELECT id FROM words WHERE word='abandon'"
            ).fetchone()["id"]
            conn.execute(
                "INSERT INTO words (word, meaning, pos, exam_level, language) "
                "VALUES (?, ?, ?, ?, ?)",
                ("勉強", "学习", "n.", "jlpt_n5", "ja"),
            )
            self.ja_id = conn.execute(
                "SELECT id FROM words WHERE language='ja'"
            ).fetchone()["id"]

    def tearDown(self):
        core.DB_PATH = self._old_db_path
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_generate_and_cache(self):
        from services import word_definition as wd

        with mock.patch.object(
            wd, "_chat_json", return_value=({"definition": "give up completely"}, None)
        ) as mocked:
            first = wd.ensure_definition(self.word_id)
            second = wd.ensure_definition(self.word_id)

        self.assertEqual(first, "give up completely")
        self.assertEqual(second, first)
        self.assertEqual(mocked.call_count, 1)

    def test_headword_is_masked(self):
        from services import word_definition as wd

        with mock.patch.object(
            wd,
            "_chat_json",
            return_value=({"definition": "to abandon someone completely"}, None),
        ):
            definition = wd.ensure_definition(self.word_id)

        self.assertNotIn("abandon", definition.lower())

    def test_non_english_skips_ai(self):
        from services import word_definition as wd

        with mock.patch.object(wd, "_chat_json") as mocked:
            self.assertEqual(wd.ensure_definition(self.ja_id), "")
        mocked.assert_not_called()

    def test_api_endpoint(self):
        from app import app as flask_app
        from services import word_definition as wd

        with mock.patch.object(
            wd, "_chat_json", return_value=({"definition": "leave behind"}, None)
        ):
            client = flask_app.test_client()
            resp = client.get(f"/api/word/definition?word_id={self.word_id}")

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["definition"], "leave behind")

    def test_api_rejects_invalid_word_id(self):
        from app import app as flask_app

        client = flask_app.test_client()
        resp = client.get("/api/word/definition?word_id=x")
        self.assertEqual(resp.status_code, 400)

    def test_force_regenerates_past_cache(self):
        from services import word_definition as wd

        with mock.patch.object(
            wd, "_chat_json", return_value=({"definition": "first meaning"}, None)
        ) as mocked:
            self.assertEqual(wd.ensure_definition(self.word_id), "first meaning")
            self.assertEqual(wd.ensure_definition(self.word_id), "first meaning")
            self.assertEqual(mocked.call_count, 1)
            self.assertEqual(
                wd.ensure_definition(self.word_id, force=True), "first meaning"
            )
            self.assertEqual(mocked.call_count, 2)

    def test_batch_endpoint(self):
        from app import app as flask_app
        from services import word_definition as wd

        with mock.patch.object(
            wd, "_chat_json", return_value=({"definition": "leave behind"}, None)
        ):
            client = flask_app.test_client()
            resp = client.get(
                f"/api/word/definitions?ids={self.word_id},{self.ja_id},bad"
            )

        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["definitions"][str(self.word_id)], "leave behind")
        self.assertEqual(data["definitions"][str(self.ja_id)], "")


if __name__ == "__main__":
    unittest.main()
