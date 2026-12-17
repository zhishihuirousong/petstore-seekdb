# -*- coding: utf-8 -*-
"""认证：登录、注册、退出。

注册时同时创建 customer（业务档案）与 app_user（登录凭证），
两步必须在一个事务里完成，否则会出现“有账号没档案”的脏数据。
"""
import pymysql
from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from . import db
from .errors import BizError
from .security import current_user, hash_password, verify_password

bp = Blueprint("auth", __name__, url_prefix="/auth")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user():
        return redirect(url_for("shop.index"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""

        row = db.query_one(
            "SELECT user_id, password_hash, role, status FROM app_user WHERE username = %s",
            (username,),
        )
        # 用户不存在与口令错误给同一个提示，避免用户名枚举
        if not row or not verify_password(password, row["password_hash"]):
            flash("用户名或密码不正确", "danger")
            return render_template("login.html", username=username), 401
        if row["status"] != "正常":
            flash("账号已被禁用，请联系管理员", "danger")
            return render_template("login.html", username=username), 403

        session.clear()
        session["uid"] = row["user_id"]
        session.permanent = True

        with db.tx() as cur:
            cur.execute(
                "UPDATE app_user SET last_login_at = NOW() WHERE user_id = %s", (row["user_id"],)
            )

        nxt = request.args.get("next") or ""
        if nxt.startswith("/") and not nxt.startswith("//"):
            return redirect(nxt)
        return redirect(url_for("shop.index"))

    return render_template("login.html", username="")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm") or ""
        name = (request.form.get("customer_name") or "").strip()
        phone = (request.form.get("phone") or "").strip()

        if not (3 <= len(username) <= 30):
            raise BizError("用户名长度需在 3–30 个字符之间")
        if len(password) < 8:
            raise BizError("密码至少 8 位")
        if password != confirm:
            raise BizError("两次输入的密码不一致")
        if not name or not phone:
            raise BizError("姓名与手机号不能为空")

        try:
            with db.tx() as cur:
                cur.execute(
                    "INSERT INTO customer (customer_name, phone) VALUES (%s, %s)",
                    (name, phone),
                )
                customer_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO app_user (username, password_hash, role, customer_id)"
                    " VALUES (%s, %s, 'customer', %s)",
                    (username, hash_password(password), customer_id),
                )
                user_id = cur.lastrowid
        except pymysql.err.IntegrityError as exc:
            msg = "用户名已被占用" if "uk_username" in str(exc) else "该手机号已注册"
            raise BizError(msg) from exc

        session.clear()
        session["uid"] = user_id
        flash("注册成功，欢迎光临", "success")
        return redirect(url_for("shop.index"))

    return render_template("register.html")


@bp.route("/logout", methods=["POST", "GET"])
def logout():
    session.clear()
    flash("已退出登录", "info")
    return redirect(url_for("shop.index"))