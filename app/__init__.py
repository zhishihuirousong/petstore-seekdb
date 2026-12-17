# -*- coding: utf-8 -*-
"""应用工厂。

    flask --app app run --debug
"""
import datetime

from flask import Flask, jsonify, render_template, request

from . import admin, auth, db, search, shop
from .errors import BizError
from .security import current_user


def _wants_json() -> bool:
    if request.path.startswith("/api/"):
        return True
    best = request.accept_mimetypes.best
    return (
        best == "application/json"
        and request.accept_mimetypes[best] > request.accept_mimetypes["text/html"]
    )


def create_app(config_object=None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_object or "config.Config")
    app.json.ensure_ascii = False

    db.init_app(app)

    app.register_blueprint(auth.bp)
    app.register_blueprint(shop.bp)
    app.register_blueprint(admin.bp)
    app.register_blueprint(search.bp)

    # ---------------------------------------------------------- 模板上下文
    @app.context_processor
    def inject_globals():
        return {"user": current_user(), "today": datetime.date.today()}

    @app.template_filter("yuan")
    def _yuan(value):
        if value is None:
            return "—"
        return f"¥{float(value):,.0f}"

    @app.template_filter("dt")
    def _dt(value, fmt="%Y-%m-%d %H:%M"):
        return value.strftime(fmt) if value else "—"

    # ---------------------------------------------------------- 错误处理
    @app.errorhandler(BizError)
    def handle_biz(exc: BizError):
        if _wants_json():
            return jsonify(code=exc.code, message=exc.message), exc.http
        return render_template("error.html", code=exc.http, message=exc.message), exc.http

    @app.errorhandler(404)
    def handle_404(exc):
        if _wants_json():
            return jsonify(code="NOT_FOUND", message="页面不存在"), 404
        return render_template("error.html", code=404, message="页面不存在"), 404

    @app.errorhandler(500)
    def handle_500(exc):  # pragma: no cover
        app.logger.exception("未处理异常: %s", exc)
        if _wants_json():
            return jsonify(code="INTERNAL", message="服务器内部错误"), 500
        return render_template("error.html", code=500, message="服务器内部错误"), 500

    # ---------------------------------------------------------- 健康检查
    @app.get("/healthz")
    def healthz():
        """给部署脚本 / 验收用：确认 Web 与数据库都活着。"""
        try:
            db.query_scalar("SELECT 1 AS ok")
        except Exception as exc:  # noqa: BLE001
            return jsonify(status="degraded", db=str(exc)), 503
        return jsonify(status="ok")

    return app