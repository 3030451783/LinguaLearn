# -*- coding: utf-8 -*-
"""Web 稳定性与安全行为测试（错误页 / 安全头 / 跨站写请求拦截）"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app


class WebSecurityTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_api_404_returns_json(self):
        resp = self.client.get("/api/not-exist")
        self.assertEqual(resp.status_code, 404)
        self.assertFalse(resp.get_json()["success"])

    def test_page_404_returns_friendly_html(self):
        resp = self.client.get("/not-exist-page")
        self.assertEqual(resp.status_code, 404)
        body = resp.get_data(as_text=True)
        self.assertIn("返回首页", body)

    def test_cross_origin_write_is_rejected(self):
        resp = self.client.post(
            "/api/mark_word", json={}, headers={"Origin": "http://evil.example"}
        )
        self.assertEqual(resp.status_code, 403)

    def test_same_origin_write_is_allowed(self):
        resp = self.client.post(
            "/api/mark_word", json={}, headers={"Origin": "http://localhost"}
        )
        self.assertNotEqual(resp.status_code, 403)

    def test_security_headers_present(self):
        resp = self.client.get("/not-exist-page")
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resp.headers.get("X-Frame-Options"), "SAMEORIGIN")


if __name__ == "__main__":
    unittest.main()
