# -*- coding: utf-8 -*-
"""需要真实数据库的用例：登录、权限隔离、下单事务、数据一致性。

没起 SeekDB 时整个文件会被跳过（见 conftest.require_db）。
"""
import pytest


def login(client, username, password):
    return client.post(
        "/auth/login",
        data={"username": username, "password": password},
        follow_redirects=False,
    )


class TestLogin:
    def test_customer_login(self, client, db_ctx):
        resp = login(client, "cust01", "Cust@123")
        assert resp.status_code == 302
        assert "/auth/login" not in resp.headers["Location"]

    def test_wrong_password(self, client, db_ctx):
        resp = client.post(
            "/auth/login",
            data={"username": "cust01", "password": "wrong"},
            follow_redirects=True,
        )
        assert resp.status_code == 401
        assert "用户名或密码不正确".encode() in resp.data

    def test_unknown_user_same_message(self, client, db_ctx):
        """不存在的账号与口令错误提示一致，避免账号枚举。"""
        resp = client.post(
            "/auth/login",
            data={"username": "nobody_here", "password": "whatever"},
            follow_redirects=True,
        )
        assert resp.status_code == 401
        assert "用户名或密码不正确".encode() in resp.data


class TestIsolation:
    def test_customer_cannot_open_admin(self, client, db_ctx):
        login(client, "cust01", "Cust@123")
        resp = client.get("/admin/orders")
        assert resp.status_code == 403

    def test_clerk_can_open_admin(self, client, db_ctx):
        login(client, "clerk01", "Clerk@123")
        resp = client.get("/admin/orders")
        assert resp.status_code == 200

    def test_customer_sees_only_own_orders(self, client, db_ctx):
        from app import db

        login(client, "cust01", "Cust@123")
        resp = client.get("/my/orders")
        assert resp.status_code == 200

        mine = db.query_all(
            "SELECT order_no FROM pet_order"
            " WHERE customer_id = (SELECT customer_id FROM app_user WHERE username = 'cust01')"
        )
        others = db.query_all(
            "SELECT order_no FROM pet_order"
            " WHERE customer_id <> (SELECT customer_id FROM app_user WHERE username = 'cust01')"
        )
        text = resp.data.decode("utf-8")
        assert all(row["order_no"] in text for row in mine)
        assert all(row["order_no"] not in text for row in others)


class TestOrderFlow:
    def _on_sale_pet(self):
        from app import db

        row = db.query_one(
            "SELECT pet_id, price FROM pet WHERE status = '在售' ORDER BY pet_id LIMIT 1"
        )
        if not row:
            pytest.skip("测试数据里没有在售宠物")
        return row

    def test_duplicate_order_rejected(self, client, db_ctx):
        """同一只宠物第二次下单必须失败，宠物状态不能被改坏。"""
        from app import db

        pet = self._on_sale_pet()
        login(client, "cust01", "Cust@123")

        first = client.post("/order/create", data={"pet_id": pet["pet_id"]})
        assert first.status_code == 302

        second = client.post(
            "/order/create", data={"pet_id": pet["pet_id"]}, follow_redirects=True
        )
        text = second.data.decode("utf-8")
        assert "已被预订" in text or "已售出" in text

        state = db.query_scalar("SELECT status FROM pet WHERE pet_id = %s", (pet["pet_id"],))
        assert state == "已预订"

        # 清理：取消刚下的订单，让测试可重复运行
        order = db.query_one(
            "SELECT order_id FROM pet_order WHERE pet_id = %s AND status = '待支付'",
            (pet["pet_id"],),
        )
        if order:
            client.post(f"/order/{order['order_id']}/cancel")

    def test_cancel_restores_pet(self, client, db_ctx):
        from app import db

        pet = self._on_sale_pet()
        login(client, "cust01", "Cust@123")
        client.post("/order/create", data={"pet_id": pet["pet_id"]})

        order = db.query_one(
            "SELECT order_id FROM pet_order WHERE pet_id = %s AND status = '待支付'"
            " ORDER BY order_id DESC LIMIT 1",
            (pet["pet_id"],),
        )
        assert order, "下单后应存在待支付订单"

        client.post(f"/order/{order['order_id']}/cancel")
        assert db.query_scalar("SELECT status FROM pet WHERE pet_id = %s", (pet["pet_id"],)) == "在售"
        assert (
            db.query_scalar(
                "SELECT status FROM pet_order WHERE order_id = %s", (order["order_id"],)
            )
            == "已取消"
        )

    def test_price_comes_from_db(self, client, db_ctx):
        """前端传的 price 必须被忽略，金额取数据库售价。"""
        from app import db

        pet = self._on_sale_pet()
        login(client, "cust02", "Cust@123")
        client.post(
            "/order/create",
            data={"pet_id": pet["pet_id"], "price": "1", "amount": "1"},
        )
        order = db.query_one(
            "SELECT order_id, amount FROM pet_order"
            " WHERE pet_id = %s AND status = '待支付' ORDER BY order_id DESC LIMIT 1",
            (pet["pet_id"],),
        )
        if order:
            assert float(order["amount"]) == float(pet["price"])
            client.post(f"/order/{order['order_id']}/cancel")


def test_stale_order_expires_on_view(client, db_ctx):
    """超过 15 分钟未支付：打开订单页时应自动取消并把宠物放回在售。"""
    from app import db

    pet = db.query_one(
        "SELECT pet_id FROM pet WHERE status = '在售' ORDER BY pet_id LIMIT 1"
    )
    if not pet:
        pytest.skip("测试数据里没有在售宠物")

    login(client, "cust03", "Cust@123")
    client.post("/order/create", data={"pet_id": pet["pet_id"]})

    order = db.query_one(
        "SELECT order_id FROM pet_order WHERE pet_id = %s AND status = '待支付'"
        " ORDER BY order_id DESC LIMIT 1",
        (pet["pet_id"],),
    )
    assert order, "下单后应存在待支付订单"

    # 把下单时间往前挪 20 分钟，模拟超时
    with db.tx() as cur:
        cur.execute(
            "UPDATE pet_order SET created_at = NOW() - INTERVAL 20 MINUTE"
            " WHERE order_id = %s",
            (order["order_id"],),
        )

    assert client.get("/my/orders").status_code == 200

    assert db.query_scalar(
        "SELECT status FROM pet_order WHERE order_id = %s", (order["order_id"],)
    ) == "已取消"
    assert db.query_scalar("SELECT status FROM pet WHERE pet_id = %s", (pet["pet_id"],)) == "在售"


class TestAppointment:
    """预约的服务端校验：时段重叠、过去时间、非法格式、宠物不存在。"""

    FUTURE = "2027-06-01T10:00"

    def _book(self, client, when, pet_id, service_id=1):
        return client.post(
            "/appointment",
            data={
                "service_id": str(service_id),
                "pet_id": str(pet_id),
                "appoint_time": when,
            },
        )

    def test_overlap_rejected(self, client, db_ctx):
        from app import db

        login(client, "cust04", "Cust@123")
        pet = db.query_one("SELECT pet_id FROM pet ORDER BY pet_id LIMIT 1")
        assert self._book(client, self.FUTURE, pet["pet_id"]).status_code == 302
        # 基础洗护 60 分钟，10:30 与 10:00-11:00 重叠
        resp = self._book(client, "2027-06-01T10:30", pet["pet_id"])
        assert resp.status_code == 400
        assert "该时段已被预约".encode() in resp.data
        # 11:00 正好接上，不算重叠
        assert self._book(client, "2027-06-01T11:00", pet["pet_id"]).status_code == 302

    def test_past_time_rejected(self, client, db_ctx):
        login(client, "cust04", "Cust@123")
        resp = self._book(client, "2020-01-01T10:00", 1)
        assert resp.status_code == 400
        assert "必须晚于当前时间".encode() in resp.data

    def test_bad_format_rejected(self, client, db_ctx):
        login(client, "cust04", "Cust@123")
        resp = self._book(client, "2027/06/01 10:00", 1)
        assert resp.status_code == 400
        assert "合法的预约时间".encode() in resp.data


class TestConsistency:
    def test_no_orphan_state(self, db_ctx):
        """订单状态与宠物状态必须匹配，且没有一宠多单。"""
        from app import db

        bad = db.query_all(
            "SELECT o.order_no FROM pet_order o JOIN pet p ON p.pet_id = o.pet_id"
            " WHERE (o.status = '待支付' AND p.status <> '已预订')"
            "    OR (o.status IN ('已支付','已完成') AND p.status <> '已售')"
        )
        assert bad == []

        dup = db.query_all(
            "SELECT pet_id FROM pet_order"
            " WHERE status IN ('待支付','已支付','已完成')"
            " GROUP BY pet_id HAVING COUNT(*) > 1"
        )
        assert dup == []