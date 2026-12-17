# -*- coding: utf-8 -*-
"""不依赖数据库的单元测试：口令哈希、模板、路由守卫、纯函数。"""
import re

from app.security import hash_password, verify_password
from app.vector import _l2_normalize


class TestPassword:
    def test_roundtrip(self):
        stored = hash_password("Cust@123")
        assert stored.startswith("pbkdf2_sha256$260000$")
        assert verify_password("Cust@123", stored)

    def test_wrong_password(self):
        stored = hash_password("Cust@123")
        assert not verify_password("cust@123", stored)
        assert not verify_password("", stored)

    def test_salted(self):
        """同一口令两次哈希必须不同，否则说明没加盐。"""
        assert hash_password("same") != hash_password("same")

    def test_malformed_hash_is_rejected(self):
        for bad in ("", "plain", "pbkdf2_sha256$1$aa$bb"):
            assert not verify_password("x", bad)


class TestVectorMath:
    def test_l2_normalize(self):
        vec = _l2_normalize([3.0, 4.0])
        assert vec == [0.6, 0.8]

    def test_zero_vector(self):
        assert _l2_normalize([0.0, 0.0]) == [0.0, 0.0]


class TestTemplates:
    def test_all_templates_compile(self, app):
        from pathlib import Path

        names = sorted(p.name for p in Path(app.root_path, "templates").glob("*.html"))
        assert names, "模板目录为空"
        for name in names:
            app.jinja_env.get_template(name)


class TestGuards:
    def test_anonymous_redirected_to_login(self, client):
        resp = client.get("/my/orders")
        assert resp.status_code == 302
        assert "/auth/login" in resp.headers["Location"]

    def test_anonymous_cannot_open_admin(self, client):
        resp = client.get("/admin/orders")
        assert resp.status_code == 302
        assert "/auth/login" in resp.headers["Location"]

    def test_login_page_renders(self, client):
        resp = client.get("/auth/login")
        assert resp.status_code == 200
        assert "登录".encode() in resp.data

    def test_healthz(self, client):
        resp = client.get("/healthz")
        assert resp.status_code in (200, 503)


def test_order_no_format():
    """订单号：PO + 14 位时间 + 4 位随机，长度固定 20。"""
    from app.shop import _order_no

    no = _order_no()
    assert re.fullmatch(r"PO\d{14}[0-9A-Fa-f]{4}", no), no
    assert len(no) == 20