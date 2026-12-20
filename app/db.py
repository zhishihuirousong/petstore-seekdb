# -*- coding: utf-8 -*-
"""数据库访问层：连接、事务、查询助手。

约定：
* 读操作走 read()/query_all()/query_one()，不显式提交；
* 写操作必须包在 tx() 里，异常自动回滚；
* 所有 SQL 都使用参数化占位符 %s，禁止字符串拼接。
"""
from contextlib import contextmanager

import pymysql
from flask import current_app, g
from pymysql.cursors import DictCursor

from .errors import BizError


def connect():
    cfg = current_app.config
    return pymysql.connect(
        host=cfg["DB_HOST"],
        port=cfg["DB_PORT"],
        user=cfg["DB_USER"],
        password=cfg["DB_PASSWORD"],
        database=cfg["DB_NAME"],
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
        connect_timeout=5,
    )


def get_db():
    """每个请求复用一个连接，便于在同一事务里做多次操作。"""
    if "db" not in g:
        try:
            g.db = connect()
        except pymysql.MySQLError as exc:
            raise BizError(f"数据库连接失败：{exc}", http=503) from exc
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_app(app):
    app.teardown_appcontext(close_db)


@contextmanager
def read():
    with get_db().cursor() as cur:
        yield cur


@contextmanager
def tx():
    """事务上下文：正常提交，异常回滚。"""
    conn = get_db()
    cur = conn.cursor()
    try:
        yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


def query_all(sql, args=None):
    with read() as cur:
        cur.execute(sql, args or ())
        return list(cur.fetchall())


def query_one(sql, args=None):
    with read() as cur:
        cur.execute(sql, args or ())
        return cur.fetchone()


def query_scalar(sql, args=None, default=None):
    row = query_one(sql, args)
    if not row:
        return default
    return next(iter(row.values()))