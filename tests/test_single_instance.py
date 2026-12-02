# -*- coding: utf-8 -*-
"""单实例互斥锁测试（Windows）"""
import ctypes
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_module


@unittest.skipUnless(os.name == "nt", "单实例互斥锁仅 Windows")
class SingleInstanceTest(unittest.TestCase):
    def tearDown(self):
        handle = app_module._SINGLE_INSTANCE_MUTEX
        if handle:
            try:
                ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(handle))
            except Exception:
                pass
            app_module._SINGLE_INSTANCE_MUTEX = None

    def test_second_acquire_fails(self):
        app_module._SINGLE_INSTANCE_MUTEX = None
        self.assertTrue(app_module._acquire_single_instance())
        self.assertFalse(app_module._acquire_single_instance())


if __name__ == "__main__":
    unittest.main()
