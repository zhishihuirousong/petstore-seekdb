# -*- coding: utf-8 -*-
"""店员 / 管理员后台：宠物维护、订单核销、经营统计。

权限规则（与报告中的权限矩阵一致）：
* 店员可维护宠物基础信息、确认收款、完成交付；
* 只有管理员能调价、上下架与查看统计的成本信息。
"""
import uuid
from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for

from . import db, shop
from .errors import BizError, NotFoundError
from .security import current_user, role_required

bp = Blueprint("admin", __name__, url_prefix="/admin")

STATUSES = ("在售", "已预订", "已售", "下架")


@bp.before_request
@role_required("clerk", "admin")
def _guard():
    """整个蓝图都要求店员及以上角色。"""
    return None


# ---------------------------------------------------------------- 宠物
@bp.route("/pets")
def pets():
    status = request.args.get("status") or ""
    keyword = (request.args.get("q") or "").strip()

    where, args = ["1 = 1"], []
    if status in STATUSES:
        where.append("p.status = %s")
        args.append(status)
    if keyword:
        where.append("(p.pet_no LIKE %s OR p.pet_name LIKE %s OR b.breed_name LIKE %s)")
        args += [f"%{keyword}%"] * 3

    rows = db.query_all(
        "SELECT p.pet_id, p.pet_no, p.pet_name, p.price, p.status, p.gender,"
        "       p.intake_date, p.version, b.breed_name, b.species"
        "  FROM pet p JOIN breed b ON b.breed_id = p.breed_id"
        f" WHERE {' AND '.join(where)}"
        " ORDER BY FIELD(p.status, '在售', '已预订', '已售', '下架'), p.pet_id DESC"
        " LIMIT 200",
        args,
    )
    return render_template("admin_pets.html", rows=rows, status=status, keyword=keyword)


def _form_payload():
    form = request.form
    try:
        return {
            "breed_id": int(form.get("breed_id") or 0),
            "pet_name": (form.get("pet_name") or "").strip() or None,
            "gender": form.get("gender") or "公",
            "birth_date": form.get("birth_date") or None,
            "color": (form.get("color") or "").strip() or None,
            "price": form.get("price") or "0",
            "health_note": (form.get("health_note") or "").strip() or None,
            "status": form.get("status") or "在售",
            "intake_date": form.get("intake_date") or date.today().isoformat(),
        }
    except ValueError as exc:
        raise BizError("表单参数不合法") from exc


def _validate(payload):
    if payload["gender"] not in ("公", "母"):
        raise BizError("性别只能是 公 或 母")
    if payload["status"] not in STATUSES:
        raise BizError("状态不合法")
    try:
        price = float(payload["price"])
    except (TypeError, ValueError):
        raise BizError("价格必须是数字")
    if price < 0:
        raise BizError("价格不能为负数")
    payload["price"] = round(price, 2)
    if payload["birth_date"] and payload["birth_date"] > date.today().isoformat():
        raise BizError("出生日期不能晚于今天")
    return payload


@bp.route("/pets/new", methods=["GET", "POST"])
def pet_new():
    breeds = db.query_all("SELECT breed_id, breed_name, species FROM breed ORDER BY species, breed_id")

    if request.method == "POST":
        payload = _validate(_form_payload())
        with db.tx() as cur:
            cur.execute(
                "INSERT INTO pet (pet_no, breed_id, pet_name, gender, birth_date, color,"
                "                 price, health_note, status, intake_date)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    f"TMP-{uuid.uuid4().hex[:12]}", payload["breed_id"], payload["pet_name"],
                    payload["gender"], payload["birth_date"], payload["color"],
                    payload["price"], payload["health_note"], payload["status"],
                    payload["intake_date"],
                ),
            )
            pet_id = cur.lastrowid
            cur.execute(
                "UPDATE pet SET pet_no = CONCAT('PET-', YEAR(NOW()), '-', LPAD(pet_id, 4, '0'))"
                " WHERE pet_id = %s",
                (pet_id,),
            )
        flash("宠物已录入，别忘了上传图片并生成向量", "success")
        return redirect(url_for("admin.pets"))

    return render_template("pet_form.html", pet=None, breeds=breeds, today=date.today().isoformat())


@bp.route("/pets/<int:pet_id>/edit", methods=["GET", "POST"])
def pet_edit(pet_id):
    pet = db.query_one("SELECT * FROM pet WHERE pet_id = %s", (pet_id,))
    if not pet:
        raise NotFoundError("宠物不存在")
    breeds = db.query_all("SELECT breed_id, breed_name, species FROM breed ORDER BY species, breed_id")

    if request.method == "POST":
        payload = _validate(_form_payload())

        if current_user()["role"] != "admin" and float(payload["price"]) != float(pet["price"]):
            raise BizError("只有管理员可以调整售价")

        with db.tx() as cur:
            cur.execute(
                "UPDATE pet SET breed_id = %s, pet_name = %s, gender = %s, birth_date = %s,"
                "       color = %s, price = %s, health_note = %s, status = %s,"
                "       intake_date = %s, version = version + 1"
                " WHERE pet_id = %s AND version = %s",
                (
                    payload["breed_id"], payload["pet_name"], payload["gender"],
                    payload["birth_date"], payload["color"], payload["price"],
                    payload["health_note"], payload["status"], payload["intake_date"],
                    pet_id, pet["version"],
                ),
            )
            if cur.rowcount != 1:
                raise BizError("该记录已被他人修改，请刷新后重试")

        flash("保存成功", "success")
        return redirect(url_for("admin.pets"))

    return render_template("pet_form.html", pet=pet, breeds=breeds, today=date.today().isoformat())


@bp.route("/pets/<int:pet_id>/status", methods=["POST"])
@role_required("admin")
def pet_status(pet_id):
    target = request.form.get("status") or ""
    if target not in STATUSES:
        raise BizError("状态不合法")

    with db.tx() as cur:
        cur.execute(
            "UPDATE pet SET status = %s, version = version + 1 WHERE pet_id = %s",
            (target, pet_id),
        )
        if cur.rowcount != 1:
            raise NotFoundError("宠物不存在")

    flash(f"状态已改为「{target}」", "success")
    return redirect(url_for("admin.pets"))


# ---------------------------------------------------------------- 订单
@bp.route("/orders")
def orders():
    # 顺手清理超时未支付的订单，避免后台看到一堆“僵尸待支付”
    shop.expire_stale_orders()
    status = request.args.get("status") or ""
    where, args = ["1 = 1"], []
    if status in ("待支付", "已支付", "已完成", "已取消"):
        where.append("o.status = %s")
        args.append(status)

    rows = db.query_all(
        "SELECT o.order_id, o.order_no, o.amount, o.status, o.order_type,"
        "       o.created_at, o.paid_at,"
        "       c.customer_name, c.phone, p.pet_no, p.pet_name, b.breed_name"
        "  FROM pet_order o"
        "  JOIN customer c ON c.customer_id = o.customer_id"
        "  JOIN pet p      ON p.pet_id = o.pet_id"
        "  JOIN breed b    ON b.breed_id = p.breed_id"
        f" WHERE {' AND '.join(where)}"
        " ORDER BY o.created_at DESC LIMIT 200",
        args,
    )
    return render_template("admin_orders.html", rows=rows, status=status)


@bp.route("/orders/<int:order_id>/pay", methods=["POST"])
def order_pay(order_id):
    """确认收款：待支付 -> 已支付，宠物 -> 已售。"""
    with db.tx() as cur:
        cur.execute(
            "SELECT order_id, pet_id, status FROM pet_order WHERE order_id = %s FOR UPDATE",
            (order_id,),
        )
        order = cur.fetchone()
        if not order:
            raise NotFoundError("订单不存在")
        if order["status"] != "待支付":
            raise BizError("只有待支付的订单可以确认收款")

        cur.execute(
            "UPDATE pet_order SET status = '已支付', paid_at = NOW()"
            " WHERE order_id = %s AND status = '待支付'",
            (order_id,),
        )
        cur.execute(
            "UPDATE pet SET status = '已售', version = version + 1"
            " WHERE pet_id = %s AND status = '已预订'",
            (order["pet_id"],),
        )

    flash("已确认收款", "success")
    return redirect(url_for("admin.orders"))


@bp.route("/orders/<int:order_id>/complete", methods=["POST"])
def order_complete(order_id):
    with db.tx() as cur:
        cur.execute(
            "UPDATE pet_order SET status = '已完成', closed_at = NOW()"
            " WHERE order_id = %s AND status = '已支付'",
            (order_id,),
        )
        if cur.rowcount != 1:
            raise BizError("只有已支付的订单可以完成交付")

    flash("订单已完成", "success")
    return redirect(url_for("admin.orders"))


# ---------------------------------------------------------------- 统计
@bp.route("/stats")
@role_required("admin")
def stats():
    # 1) 品种维度：在售数量、均价、累计成交
    by_breed = db.query_all(
        "SELECT b.breed_name, b.species,"
        "       SUM(p.status = '在售')                    AS on_sale_cnt,"
        "       ROUND(AVG(CASE WHEN p.status = '在售' THEN p.price END), 2) AS avg_price,"
        "       COUNT(*)                                  AS total_cnt"
        "  FROM pet p JOIN breed b ON b.breed_id = p.breed_id"
        " GROUP BY b.breed_id, b.breed_name, b.species"
        " ORDER BY on_sale_cnt DESC, avg_price DESC"
    )
    # 2) 订单维度：状态汇总
    by_status = db.query_all(
        "SELECT status, COUNT(*) AS cnt, COALESCE(SUM(amount), 0) AS amount"
        "  FROM pet_order GROUP BY status"
    )
    # 3) 客户维度：消费 TOP 5（只统计已支付与已完成）
    top_customers = db.query_all(
        "SELECT c.customer_name, c.phone, COUNT(*) AS orders_cnt, SUM(o.amount) AS total_amount"
        "  FROM pet_order o JOIN customer c ON c.customer_id = o.customer_id"
        " WHERE o.status IN ('已支付', '已完成')"
        " GROUP BY c.customer_id, c.customer_name, c.phone"
        " ORDER BY total_amount DESC LIMIT 5"
    )
    return render_template(
        "stats.html", by_breed=by_breed, by_status=by_status, top_customers=top_customers
    )