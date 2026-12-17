# -*- coding: utf-8 -*-
"""测试夹具：数据库连不上时，依赖数据库的用例自动跳过。"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402


@pytest.fixture(scope="session")
def app():
    application = create_app()
    application.config.update(TESTING=True)
    return application


@pytest.fixture()
def client(app):
    return app.test_client()


def _db_ready(application) -> bool:
    from app import db

    try:
        with application.app_context():
            db.query_scalar("SELECT 1")
        return True
    except Exception:  # 连接失败、库不存在
        return False


@pytest.fixture()
def require_db(app):
    """需要真实数据库的用例：没起来就跳过，而不是报错。"""
    if not _db_ready(app):
        pytest.skip("未连接 SeekDB（docker run -p 2881:2881 oceanbase/seekdb），跳过")


@pytest.fixture()
def db_ctx(app, require_db):
    with app.app_context():
        yield