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


def _free_slot_day():
    """每次运行随机挑一个远期日期，避免和库里已有预约、上一次运行的数据撞车。"""
    import random
    from datetime import date, timedelta

    return date(2027, 1, 1) + timedelta(days=random.randrange(0, 900))


class TestAppointment:
    """预约的服务端校验：时段重叠、过去时间、非法格式、宠物不存在。"""

    DAY = _free_slot_day()
    FUTURE = f"{DAY}T10:00"

    @pytest.fixture(autouse=True)
    def _clean_slots(self, db_ctx):
        """只清理本次运行所用的那一天，不碰别人的预约。"""
        from app import db

        def wipe():
            with db.tx() as cur:
                cur.execute(
                    "DELETE FROM appointment WHERE DATE(appoint_time) = %s", (self.DAY,)
                )

        wipe()
        yield
        wipe()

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
        resp = self._book(client, f"{self.DAY}T10:30", pet["pet_id"])
        assert resp.status_code == 400
        assert "该时段已被预约".encode() in resp.data
        # 11:00 正好接上，不算重叠
        assert self._book(client, f"{self.DAY}T11:00", pet["pet_id"]).status_code == 302

    def test_past_time_rejected(self, client, db_ctx):
        login(client, "cust04", "Cust@123")
        resp = self._book(client, "2020-01-01T10:00", 1)
        assert resp.status_code == 400
        assert "必须晚于当前时间".encode() in resp.data

    def test_bad_format_rejected(self, client, db_ctx):
        login(client, "cust04", "Cust@123")
        resp = self._book(client, f"{self.DAY:%Y/%m/%d} 10:00", 1)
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

class TestPetImages:
    """店员/管理员给宠物上传图片：入库、去重、主图切换、权限。

    CLIP 编码与向量库用 monkeypatch 打桩，只验证业务表与文件落盘，
    这样用例不依赖 700MB 权重与 pyseekdb 服务。
    """

    @pytest.fixture(autouse=True)
    def _isolate_uploads(self, db_ctx):
        """只清理本用例新写入的行，绝不碰库里已有的图片。

        这里的 isolation 是有代价换来的教训：早先按 `file_path LIKE 'pets/%'`
        一把梭，把用户真实上传的图片连行带文件一起删了。测试清理必须
        "先记下当前最大 id，结束时只删 id 更大的那些"。
        """
        from pathlib import Path

        from app import db

        root = Path(db.__file__).resolve().parents[1] / "app" / "static" / "uploads"
        before = db.query_scalar("SELECT COALESCE(MAX(image_id), 0) FROM pet_image")
        state = {"before": before}
        yield state

        rows = db.query_all(
            "SELECT image_id, file_path FROM pet_image WHERE image_id > %s", (state["before"],)
        )
        if not rows:
            return
        ids = [r["image_id"] for r in rows]
        marks = ",".join(["%s"] * len(ids))
        with db.tx() as cur:
            cur.execute(f"DELETE FROM pet_image WHERE image_id IN ({marks})", ids)
        for r in rows:
            f = root / r["file_path"]
            if f.exists():
                f.unlink()

    @pytest.fixture
    def stub_vector(self, monkeypatch):
        from app import vector

        calls = {"upsert": [], "delete": []}
        monkeypatch.setattr(vector, "encode_image", lambda path: [0.1] * 8)
        monkeypatch.setattr(vector, "refresh_index", lambda: None)
        monkeypatch.setattr(
            vector,
            "upsert",
            lambda ids=None, embeddings=None, metadatas=None, **kw: calls["upsert"].append(
                (list(ids), list(metadatas))
            ),
        )
        monkeypatch.setattr(vector, "delete", lambda ids: calls["delete"].append(list(ids)))
        return calls

    def _png(self):
        """每次生成不同颜色的图，避免撞上库里已有图片的哈希。"""
        import io
        import os

        from PIL import Image

        rgb = tuple(b for b in os.urandom(3))
        buf = io.BytesIO()
        Image.new("RGB", (60, 40), rgb).save(buf, format="PNG")
        return buf.getvalue()

    def _upload(self, client, pet_id, name="a.png", data=None):
        import io

        return client.post(
            f"/admin/pets/{pet_id}/images",
            data={"image": (io.BytesIO(data or self._png()), name)},
            content_type="multipart/form-data",
            follow_redirects=True,
        )

    def test_upload_dedupe_and_permissions(self, client, db_ctx, stub_vector):
        from app import db

        login(client, "clerk01", "Clerk@123")
        before = db.query_scalar("SELECT COUNT(*) FROM pet_image WHERE pet_id = 1")
        png = self._png()

        resp = self._upload(client, 1, data=png)
        assert resp.status_code == 200
        row = db.query_one(
            "SELECT image_id, file_path, embed_status, file_hash FROM pet_image"
            " WHERE pet_id = 1 ORDER BY image_id DESC LIMIT 1"
        )
        assert db.query_scalar("SELECT COUNT(*) FROM pet_image WHERE pet_id = 1") == before + 1
        assert row["embed_status"] == "已编码"
        assert stub_vector["upsert"], "上传后应写入向量"
        assert stub_vector["upsert"][0][1][0]["pet_id"] == 1
        assert stub_vector["upsert"][0][0] == [str(row["image_id"])]

        # 同一张图再传一次，被哈希去重拦下
        resp = self._upload(client, 1, name="b.png", data=png)
        assert "已经在系统里".encode() in resp.data
        assert db.query_scalar("SELECT COUNT(*) FROM pet_image WHERE pet_id = 1") == before + 1

        # 客户无权上传
        client.post("/auth/logout")
        login(client, "cust01", "Cust@123")
        assert self._upload(client, 1).status_code == 403

    def test_reject_non_image(self, client, db_ctx, stub_vector):
        from app import db

        login(client, "clerk01", "Clerk@123")
        before = db.query_scalar("SELECT COUNT(*) FROM pet_image WHERE pet_id = 2")
        resp = self._upload(client, 2, name="evil.png", data=b"this is not a png")
        assert "不是有效的图片".encode() in resp.data
        assert db.query_scalar("SELECT COUNT(*) FROM pet_image WHERE pet_id = 2") == before

    def test_delete_primary_promotes_next(self, client, db_ctx, stub_vector):
        """删掉主图后，剩下最早的一张要自动顶上，否则列表里这只宠物就没封面。"""
        from app import db

        login(client, "clerk01", "Clerk@123")
        seed_id = db.query_scalar(
            "SELECT image_id FROM pet_image WHERE pet_id = 3 ORDER BY is_primary DESC, image_id LIMIT 1"
        )

        assert self._upload(client, 3).status_code == 200
        new_id = db.query_scalar("SELECT MAX(image_id) FROM pet_image WHERE pet_id = 3")
        client.post(f"/admin/pets/3/images/{new_id}/primary", follow_redirects=True)
        assert db.query_scalar("SELECT is_primary FROM pet_image WHERE image_id = %s", (new_id,)) == 1
        assert db.query_scalar("SELECT is_primary FROM pet_image WHERE image_id = %s", (seed_id,)) == 0

        client.post(f"/admin/pets/3/images/{new_id}/delete", follow_redirects=True)
        assert db.query_scalar("SELECT COUNT(*) FROM pet_image WHERE pet_id = 3") == 1
        assert db.query_scalar("SELECT is_primary FROM pet_image WHERE image_id = %s", (seed_id,)) == 1

    def test_cover_falls_back_without_primary(self, db_ctx):
        """一只宠物可能有图片但没有主图（历史数据），列表页仍然要有封面。"""
        from app import db

        first_id = db.query_scalar("SELECT MIN(image_id) FROM pet_image WHERE pet_id = 5")
        with db.tx() as cur:
            cur.execute("UPDATE pet_image SET is_primary = 0 WHERE pet_id = 5")
        try:
            cover = db.query_scalar("SELECT cover_path FROM v_pet_public WHERE pet_id = 5")
            assert cover, "没有主图时也应该退回到某一张图"
        finally:
            with db.tx() as cur:
                cur.execute(
                    "UPDATE pet_image SET is_primary = 1 WHERE image_id = %s", (first_id,)
                )
