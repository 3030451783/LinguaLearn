# -*- coding: utf-8 -*-
"""本地 AI 服务空闲回收测试"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services import ai_runtime


class _FakeProc:
    def __init__(self):
        self.terminated = False

    def poll(self):
        return None

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        return 0

    def kill(self):
        pass


class IdleReapTest(unittest.TestCase):
    def setUp(self):
        self._old_proc = ai_runtime._roxy_proc
        self._old_used = ai_runtime._roxy_last_used

    def tearDown(self):
        ai_runtime._roxy_proc = self._old_proc
        ai_runtime._roxy_last_used = self._old_used

    def test_reap_terminates_idle_process(self):
        proc = _FakeProc()
        ai_runtime._roxy_proc = proc
        ai_runtime._roxy_last_used = 100
        reaped = ai_runtime.reap_idle(now=100 + ai_runtime.ROXY_IDLE_SECONDS + 1)
        self.assertTrue(reaped)
        self.assertTrue(proc.terminated)
        self.assertIsNone(ai_runtime._roxy_proc)

    def test_reap_keeps_recently_used_process(self):
        proc = _FakeProc()
        ai_runtime._roxy_proc = proc
        ai_runtime._roxy_last_used = 100
        self.assertFalse(ai_runtime.reap_idle(now=100 + ai_runtime.ROXY_IDLE_SECONDS - 1))
        self.assertFalse(proc.terminated)

    def test_reap_noop_without_process(self):
        ai_runtime._roxy_proc = None
        self.assertFalse(ai_runtime.reap_idle(now=10 ** 9))


if __name__ == "__main__":
    unittest.main()
