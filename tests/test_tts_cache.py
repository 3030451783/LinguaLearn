# -*- coding: utf-8 -*-
"""TTS 缓存清理逻辑测试"""
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services import tts


class TTSCacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._old_dir = tts.CACHE_DIR
        tts.CACHE_DIR = self.tmp

    def tearDown(self):
        tts.CACHE_DIR = self._old_dir
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_file(self, name, size_kb, age_seconds=0):
        path = os.path.join(self.tmp, name)
        with open(path, "wb") as f:
            f.write(b"0" * (size_kb * 1024))
        if age_seconds:
            old = time.time() - age_seconds
            os.utime(path, (old, old))
        return path

    def test_prune_removes_oldest_first(self):
        old = self._make_file("old.mp3", 600, age_seconds=3600)
        new = self._make_file("new.mp3", 600, age_seconds=10)
        tts._prune_cache(max_mb=1)
        self.assertFalse(os.path.exists(old))
        # 删到 80% 以下即停止：先删最旧的一个后剩余 600KB <= 819KB
        self.assertTrue(os.path.exists(new))

    def test_prune_noop_under_limit(self):
        path = self._make_file("small.mp3", 100)
        tts._prune_cache(max_mb=10)
        self.assertTrue(os.path.exists(path))

    def test_prune_ignores_temp_files(self):
        tmp = self._make_file("x.mp3.tmp", 600, age_seconds=3600)
        self._make_file("a.mp3", 600, age_seconds=10)
        tts._prune_cache(max_mb=1)
        self.assertTrue(os.path.exists(tmp))


class JaVoiceSelectionTest(unittest.TestCase):
    """日语配音切换：标准女声不应触发洛琪希合成"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._old_dir = tts.CACHE_DIR
        tts.CACHE_DIR = self.tmp

    def tearDown(self):
        tts.CACHE_DIR = self._old_dir
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_nanami_skips_roxy(self):
        async def fake_synth(text, voice, rate, path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(b"0" * 2048)

        with mock.patch("models.database.get_setting", return_value="nanami"), \
                mock.patch.object(tts, "_roxy_synth",
                                  side_effect=AssertionError("不应调用洛琪希合成")), \
                mock.patch.object(tts, "_synth", fake_synth):
            path = tts.get_or_create("こんにちは、テストです", "ja")

        self.assertIsNotNone(path)
        self.assertTrue(path.endswith(".mp3"))

    def test_roxy_preferred(self):
        holder = {}

        def fake_roxy(text, path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(b"0" * 5000)
            holder["path"] = path
            return True

        with mock.patch("models.database.get_setting", return_value="roxy"), \
                mock.patch("services.ai_runtime.ensure_roxy", return_value=True), \
                mock.patch("services.ai_runtime.touch_roxy"), \
                mock.patch.object(tts, "_roxy_synth", side_effect=fake_roxy):
            path = tts.get_or_create("おはようございます", "ja")

        self.assertIsNotNone(path)
        self.assertTrue(path.endswith(".wav"))
        self.assertEqual(path, holder.get("path"))


if __name__ == "__main__":
    unittest.main()
