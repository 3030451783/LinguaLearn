# -*- coding: utf-8 -*-
"""敏感配置加密存储测试"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services import secure_store


class SecureStoreTest(unittest.TestCase):
    def test_roundtrip(self):
        raw = "sk-test-123456"
        enc = secure_store.protect(raw)
        if os.name == "nt":
            self.assertTrue(enc.startswith(secure_store.ENC_PREFIX))
            self.assertNotIn(raw, enc)
        self.assertEqual(secure_store.unprotect(enc), raw)

    def test_empty_value(self):
        self.assertEqual(secure_store.protect(""), "")
        self.assertEqual(secure_store.unprotect(""), "")

    def test_legacy_plaintext_passthrough(self):
        self.assertEqual(secure_store.unprotect("sk-old-plain"), "sk-old-plain")

    def test_tampered_ciphertext_returns_empty(self):
        self.assertEqual(secure_store.unprotect(secure_store.ENC_PREFIX + "AAAA"), "")

    def test_load_secret_migrates_plaintext(self):
        store = {"ai_api_key": "sk-legacy"}
        with mock.patch("models.database.get_setting",
                        side_effect=lambda k, d=None: store.get(k, d)), \
                mock.patch("models.database.set_setting",
                           side_effect=lambda k, v: store.__setitem__(k, v)):
            self.assertEqual(secure_store.load_secret("ai_api_key"), "sk-legacy")

        if os.name == "nt":
            self.assertTrue(store["ai_api_key"].startswith(secure_store.ENC_PREFIX))
            with mock.patch("models.database.get_setting",
                            side_effect=lambda k, d=None: store.get(k, d)):
                self.assertEqual(secure_store.load_secret("ai_api_key"), "sk-legacy")


if __name__ == "__main__":
    unittest.main()
