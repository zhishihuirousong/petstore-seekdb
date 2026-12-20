# -*- coding: utf-8 -*-
"""口令哈希、会话用户与权限装饰器。

口令使用标准库 pbkdf2_hmac，不依赖第三方库：
    pbkdf2_sha256$260000$<salt_hex>$<hash_hex>
"""
import hashlib
import hmac
import secrets
from functools import wraps

from flask import flash, g, has_request_context, redirect, request, session, url_for

from . import db
from .errors import AuthError, ForbiddenError

ITERATIONS = 260_000
ALGO = "pbkdf2_sha256"


def hash_password(password: str) -> str:
    salt = secrets.token_hex(8)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS)
    return f"{ALGO}${ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt, expected = stored.split("$")
        if algo != ALGO:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt), int(iterations)
        )
        return hmac.compare_digest(digest.hex(), expected)
    except (ValueError, AttributeError):
        return False


def load_user():
    """把当前会话对应的账号读进 g，一个请求只查一次。

    缓存键用 request 对象的身份而不是 "user" in g：测试里整个用例复用同一个
    app_context 时，g 不会随请求清空，只按 key 判断会把上一个请求的用户带进来。
    """
    if not has_request_context():
        return None

    current = request._get_current_object()
    if g.get("_user_req") is current:
        return g.get("user")

    user = None
    uid = session.get("uid")
    if uid:
        user = db.query_one(
            "SELECT u.user_id, u.username, u.role, u.customer_id, u.status,"
            "       c.customer_name"
            "  FROM app_user u"
            "  LEFT JOIN customer c ON c.customer_id = u.customer_id"
            " WHERE u.user_id = %s",
            (uid,),
        )
        if user and user["status"] != "正常":
            user = None
            session.clear()

    g._user_req = current
    g.user = user
    return user


def current_user():
    return load_user()


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not load_user():
            if request.method == "POST" or request.path.startswith("/api/"):
                raise AuthError()
            flash("请先登录", "warning")
            return redirect(url_for("auth.login", next=request.full_path))
        return view(*args, **kwargs)

    return wrapper


def role_required(*roles):
    """角色白名单。权限判断在服务端，前端隐藏按钮只是体验优化。"""

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            user = load_user()
            if not user:
                if request.method == "POST":
                    raise AuthError()
                flash("请先登录", "warning")
                return redirect(url_for("auth.login", next=request.full_path))
            if user["role"] not in roles:
                raise ForbiddenError("当前角色无权执行该操作")
            return view(*args, **kwargs)

        return wrapper

    return decorator


def is_staff(user=None) -> bool:
    user = user or load_user()
    return bool(user) and user["role"] in ("clerk", "admin")