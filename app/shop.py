# -*- coding: utf-8 -*-
"""客户侧业务：浏览、以图搜入口、下单、取消、我的订单与预约。"""
import math
import secrets
from datetime import datetime

import pymysql
from flask import (
    Blueprint, current_app, flash, redirect, render_template, request, url_for
)

from . import db
from .errors import BizError, NotFoundError
from .security import current_user, is_staff, login_required

bp = Blueprint("shop", __name__)


# ---------------------------------------------------------------- 工具函数
def _paged_args():
    page = max(request.args.get("page", 1, type=int) or 1, 1)
    size = current_app.config["PAGE_SIZE"]
    return page, size, (page - 1) * size


def _order_no():
    return f"PO{datetime.now():%Y%m%d%H%M%S}{secrets.token_hex(2).upper()}"


# ---------------------------------------------------------------- 列表
@bp.route("/")
def index():
    page, size, offset = _paged_args()
    species = (request.args.get("species") or "").strip()
    breed_id = request.args.get("breed_id", type=int)
    price_min = request.args.get("price_min", type=float)
    price_max = request.args.get("price_max", type=float)
    keyword = (request.args.get("q") or "").strip()

    where = ["status = '在售'"]
    args = []
    if species in ("猫", "狗", "其他"):
        where.append("species = %s")
        args.append(species)
    if breed_id:
        where.append("breed_id = %s")
        args.append(breed_id)
    if price_min is not None:
        where.append("price >= %s")
        args.append(price_min)
    if price_max is not None:
        where.append("price <= %s")
        args.append(price_max)
    if keyword:
        where.append("(pet_name LIKE %s OR breed_name LIKE %s)")
        args += [f"%{keyword}%", f"%{keyword}%"]

    clause = " AND ".join(where)
    total = db.query_scalar(f"SELECT COUNT(*) AS c FROM v_pet_public WHERE {clause}", args, 0)
    pets = db.query_all(
        f"SELECT * FROM v_pet_public WHERE {clause}"
        " ORDER BY intake_date DESC, pet_id DESC LIMIT %s OFFSET %s",
        args + [size, offset],
    )
    breeds = db.query_all("SELECT breed_id, breed_name, species FROM breed ORDER BY species, breed_id")

    return render_template(
        "index.html",
        pets=pets,
        breeds=breeds,
        total=total,
        page=page,
        pages=max(math.ceil(total / size), 1),
        filters={
            "species": species,
            "breed_id": breed_id,
            "price_min": request.args.get("price_min", ""),
            "price_max": request.args.get("price_max", ""),
            "q": keyword,
        },
    )


@bp.route("/pet/<int:pet_id>")
def pet_detail(pet_id):
    pet = db.query_one(
        "SELECT p.*, b.breed_name, b.species, b.size_level, b.description AS breed_desc"
        "  FROM pet p JOIN breed b ON b.breed_id = p.breed_id"
        " WHERE p.pet_id = %s",
        (pet_id,),
    )
    if not pet:
        raise NotFoundError("宠物不存在")
    if pet["status"] == "下架" and not is_staff():
        raise NotFoundError("宠物不存在或已下架")

    images = db.query_all(
        "SELECT image_id, file_path, is_primary FROM pet_image"
        " WHERE pet_id = %s ORDER BY is_primary DESC, image_id",
        (pet_id,),
    )
    # 客户看不到健康备注与成本信息
    if not is_staff():
        pet.pop("health_note", None)

    return render_template("pet_detail.html", pet=pet, images=images)


# ---------------------------------------------------------------- 下单
@bp.route("/order/create", methods=["POST"])
@login_required
def order_create():
    user = current_user()
    if not user["customer_id"]:
        raise BizError("店员账号不参与购买，请使用客户账号")

    pet_id = request.form.get("pet_id", type=int)
    order_type = request.form.get("order_type") or "购买"
    if order_type not in ("购买", "领养"):
        raise BizError("订单类型不合法")
    if not pet_id:
        raise BizError("参数不完整")

    try:
        with db.tx() as cur:
            # 1) 锁住宠物行，把并发下单串行化
            cur.execute(
                "SELECT pet_id, pet_no, price, status FROM pet WHERE pet_id = %s FOR UPDATE",
                (pet_id,),
            )
            pet = cur.fetchone()
            if not pet:
                raise BizError("宠物不存在")
            if pet["status"] != "在售":
                raise BizError("该宠物已被预订或售出，请看看别的宠物")

            # 2) 同一客户对同一宠物的重复提交（幂等）
            cur.execute(
                "SELECT order_id FROM pet_order"
                " WHERE customer_id = %s AND pet_id = %s"
                "   AND status IN ('待支付', '已支付')",
                (user["customer_id"], pet_id),
            )
            if cur.fetchone():
                raise BizError("你已经下过这只宠物的订单，请到「我的订单」查看")

            # 3) 写订单（金额是此刻的价格快照）
            cur.execute(
                "INSERT INTO pet_order (order_no, customer_id, pet_id, order_type, amount, status)"
                " VALUES (%s, %s, %s, %s, %s, '待支付')",
                (_order_no(), user["customer_id"], pet_id, order_type, pet["price"]),
            )
            order_id = cur.lastrowid

            # 4) 修改宠物状态，条件里再校验一次前态
            cur.execute(
                "UPDATE pet SET status = '已预订', version = version + 1"
                " WHERE pet_id = %s AND status = '在售'",
                (pet_id,),
            )
            if cur.rowcount != 1:
                raise BizError("宠物状态已变化，请刷新后重试")
    except pymysql.err.IntegrityError as exc:
        # uk_active_pet 兜底：并发下第二个请求会撞唯一索引
        if "uk_active_pet" in str(exc):
            raise BizError("该宠物刚刚被他人下单了") from exc
        raise

    flash(f"下单成功，请在 {ORDER_TIMEOUT_MIN} 分钟内完成支付", "success")
    return redirect(url_for("shop.my_orders"))


@bp.route("/order/<int:order_id>/cancel", methods=["POST"])
@login_required
def order_cancel(order_id):
    user = current_user()
    if not user["customer_id"]:
        raise BizError("店员账号不能取消客户订单")

    with db.tx() as cur:
        cur.execute(
            "SELECT order_id, pet_id, status FROM pet_order"
            " WHERE order_id = %s AND customer_id = %s FOR UPDATE",
            (order_id, user["customer_id"]),
        )
        order = cur.fetchone()
        if not order:
            # 不区分“不存在”和“不是你的”，避免探测他人订单
            raise NotFoundError("订单不存在")
        if order["status"] != "待支付":
            raise BizError("只有待支付的订单可以取消")

        cur.execute(
            "UPDATE pet_order SET status = '已取消', closed_at = NOW()"
            " WHERE order_id = %s AND status = '待支付'",
            (order_id,),
        )
        # 释放宠物，回到在售
        cur.execute(
            "UPDATE pet SET status = '在售', version = version + 1"
            " WHERE pet_id = %s AND status = '已预订'",
            (order["pet_id"],),
        )

    flash("订单已取消", "info")
    return redirect(url_for("shop.my_orders"))


ORDER_TIMEOUT_MIN = 15


def expire_stale_orders():
    """超时未支付的订单自动取消，并把宠物放回在售。

    没有常驻定时任务，用「打开订单页时顺手清理」的懒执行方式：一条
    UPDATE ... JOIN 同时改订单与宠物，全程在一个事务里，不会留下
    「订单已取消但宠物还锁着」的中间态。
    """
    with db.tx() as cur:
        cur.execute(
            "UPDATE pet_order o JOIN pet p ON p.pet_id = o.pet_id"
            "   SET o.status = '已取消',"
            "       o.closed_at = NOW(),"
            "       p.status = '在售',"
            "       p.version = p.version + 1"
            " WHERE o.status = '待支付'"
            "   AND p.status = '已预订'"
            "   AND o.created_at < NOW() - INTERVAL %s MINUTE",
            (ORDER_TIMEOUT_MIN,),
        )
        return cur.rowcount


@bp.route("/my/orders")
@login_required
def my_orders():
    user = current_user()
    if not user["customer_id"]:
        flash("店员请到后台管理订单", "info")
        return redirect(url_for("admin.orders"))

    expire_stale_orders()
    orders = db.query_all(
        "SELECT o.order_id, o.order_no, o.order_type, o.amount, o.status,"
        "       o.created_at, o.paid_at, p.pet_no, p.pet_name,"
        "       b.breed_name,"
        "       (SELECT i.file_path FROM pet_image i"
        "         WHERE i.pet_id = p.pet_id AND i.is_primary = 1 LIMIT 1) AS cover_path"
        "  FROM pet_order o"
        "  JOIN pet p   ON p.pet_id = o.pet_id"
        "  JOIN breed b ON b.breed_id = p.breed_id"
        " WHERE o.customer_id = %s"
        " ORDER BY o.created_at DESC",
        (user["customer_id"],),
    )
    return render_template("my_orders.html", orders=orders)


# ---------------------------------------------------------------- 预约
@bp.route("/appointment", methods=["GET", "POST"])
@login_required
def appointment():
    user = current_user()
    if not user["customer_id"]:
        raise BizError("店员账号不参与预约")

    services = db.query_all("SELECT * FROM service_item ORDER BY service_id")

    if request.method == "POST":
        service_id = request.form.get("service_id", type=int)
        pet_id = request.form.get("pet_id", type=int)
        raw_time = request.form.get("appoint_time") or ""
        note = (request.form.get("note") or "").strip()[:255]

        try:
            appoint_time = datetime.strptime(raw_time, "%Y-%m-%dT%H:%M")
        except ValueError:
            raise BizError("请选择合法的预约时间")
        if appoint_time < datetime.now():
            raise BizError("预约时间必须晚于当前时间")

        try:
            with db.tx() as cur:
                cur.execute(
                    "SELECT service_id, duration_min FROM service_item WHERE service_id = %s",
                    (service_id,),
                )
                service = cur.fetchone()
                if not service:
                    raise BizError("服务项目不存在")

                if pet_id:
                    cur.execute(
                        "SELECT pet_id FROM pet WHERE pet_id = %s FOR UPDATE", (pet_id,)
                    )
                    if not cur.fetchone():
                        raise BizError("宠物不存在")
                    # 同一宠物时段不能重叠：按服务时长判断区间相交，
                    # 而不是只比较开始时间是否完全相同
                    #   existing.start < new.end  且  existing.end > new.start
                    cur.execute(
                        "SELECT appointment_id FROM appointment"
                        " WHERE pet_id = %s"
                        "   AND status IN ('待确认', '已确认')"
                        "   AND appoint_time < %s + INTERVAL %s MINUTE"
                        "   AND appoint_time + INTERVAL duration_min MINUTE > %s"
                        " FOR UPDATE",
                        (
                            pet_id,
                            appoint_time,
                            service["duration_min"],
                            appoint_time,
                        ),
                    )
                    if cur.fetchone():
                        raise BizError("该时段已被预约，请换一个时间")

                cur.execute(
                    "INSERT INTO appointment"
                    " (customer_id, pet_id, service_id, appoint_time, duration_min, note)"
                    " VALUES (%s, %s, %s, %s, %s, %s)",
                    (
                        user["customer_id"], pet_id or None, service_id,
                        appoint_time, service["duration_min"], note,
                    ),
                )
        except pymysql.err.IntegrityError as exc:
            raise BizError("预约提交失败，请稍后重试") from exc

        flash("预约已提交，到店后由店员确认", "success")
        return redirect(url_for("shop.my_appointments"))

    return render_template("appointment.html", services=services)


@bp.route("/my/appointments")
@login_required
def my_appointments():
    user = current_user()
    if not user["customer_id"]:
        raise BizError("店员账号不参与预约")

    rows = db.query_all(
        "SELECT a.appointment_id, a.appoint_time, a.duration_min, a.status, a.note,"
        "       s.service_name, s.price, p.pet_name"
        "  FROM appointment a"
        "  JOIN service_item s ON s.service_id = a.service_id"
        "  LEFT JOIN pet p ON p.pet_id = a.pet_id"
        " WHERE a.customer_id = %s"
        " ORDER BY a.appoint_time DESC",
        (user["customer_id"],),
    )
    return render_template("my_appointments.html", rows=rows)