# -*- coding: utf-8 -*-
"""运维脚本：建库、初始化数据、构建向量索引、自检。

    python manage.py initdb      # 建库 + 建表
    python manage.py seed        # 灌入测试数据
    python manage.py reset       # initdb + seed
    python manage.py vectors     # 把宠物图片编码进 SeekDB（可选，需要 requirements-vector.txt）
    python manage.py check       # 连通性与行数自检
    python manage.py run         # 开发服务器
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# Windows 控制台默认 GBK，打不出 ✓ 这类字符，统一切到 UTF-8
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001 - 老版本解释器或已被重定向
        pass

import pymysql
from pymysql.constants import CLIENT

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402

SQL_DIR = ROOT / "sql"


def connect(with_db: bool = True):
    kwargs = dict(
        host=Config.DB_HOST,
        port=Config.DB_PORT,
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
        charset="utf8mb4",
        autocommit=True,
        client_flag=CLIENT.MULTI_STATEMENTS,
        connect_timeout=8,
    )
    if with_db:
        kwargs["database"] = Config.DB_NAME
    return pymysql.connect(**kwargs)


def run_sql_file(conn, path: Path):
    sql = path.read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(sql)
        # 多语句执行会留下多个结果集，必须逐个消费掉
        while cur.nextset():
            pass
    print(f"  ✓ {path.name}")


def cmd_initdb(_args):
    name = Config.DB_NAME
    if not re.fullmatch(r"[A-Za-z0-9_]+", name):
        raise SystemExit(f"库名不合法：{name}")

    conn = connect(with_db=False)
    with conn.cursor() as cur:
        cur.execute(
            f"CREATE DATABASE IF NOT EXISTS `{name}`"
            " DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci"
        )
    conn.close()
    print(f"库 {name} 就绪")

    conn = connect()
    run_sql_file(conn, SQL_DIR / "01_schema.sql")
    conn.close()
    print("建表完成")


def cmd_seed(_args):
    conn = connect()
    run_sql_file(conn, SQL_DIR / "02_seed.sql")
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM pet")
        pets = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM pet_image")
        images = cur.fetchone()[0]
    conn.close()
    print(f"测试数据完成：{pets} 只宠物 / {images} 张图片")
    print("演示账号：admin/Admin@123, clerk01/Clerk@123, cust01/Cust@123")


def cmd_reset(args):
    cmd_initdb(args)
    cmd_seed(args)


def cmd_vectors(args):
    """把待编码 / 失败的图片写进 SeekDB 向量集合。"""
    from app import create_app, db
    from app import vector

    app = create_app()
    with app.app_context():
        rows = db.query_all(
            "SELECT i.image_id, i.pet_id, i.file_path, p.breed_id"
            "  FROM pet_image i JOIN pet p ON p.pet_id = i.pet_id"
            + ("" if args.force else " WHERE i.embed_status <> '已编码'")
        )
        if not rows:
            print("没有需要编码的图片（加 --force 可强制重建）")
            return

        ok = failed = 0
        for row in rows:
            path = Path(Config.UPLOAD_DIR) / row["file_path"]
            if not path.exists():
                print(f"  ! 文件缺失，跳过 image_id={row['image_id']} {row['file_path']}")
                failed += 1
                continue
            try:
                embedding = vector.encode_image(str(path))
                vector.upsert(
                    ids=[str(row["image_id"])],
                    embeddings=[embedding],
                    metadatas=[{
                        "pet_id": row["pet_id"],
                        "image_id": row["image_id"],
                        # 只放“不会随时间变化”的属性：品种。
                        # 价格与在售状态是会变的，一律留到回表时从业务表读，
                        # 这样下单、改价之后不必回写向量库也不会检索出错。
                        "breed_id": row["breed_id"],
                        "file_path": row["file_path"],
                    }],
                )
                with db.tx() as cur:
                    cur.execute(
                        "UPDATE pet_image SET embed_status = '已编码' WHERE image_id = %s",
                        (row["image_id"],),
                    )
                ok += 1
                print(f"  ✓ image_id={row['image_id']} pet_id={row['pet_id']}")
            except vector.VectorUnavailable as exc:
                raise SystemExit(f"向量服务不可用：{exc}")
            except Exception as exc:  # noqa: BLE001
                failed += 1
                print(f"  ✗ image_id={row['image_id']} 失败：{exc}")
                with db.tx() as cur:
                    cur.execute(
                        "UPDATE pet_image SET embed_status = '失败' WHERE image_id = %s",
                        (row["image_id"],),
                    )

        print(f"完成：成功 {ok}，失败 {failed}")
        try:
            vector.refresh_index()
            print(f"集合内向量总数：{vector.count()}")
        except vector.VectorUnavailable as exc:
            print(f"（无法读取集合计数：{exc}）")


def cmd_check(_args):
    conn = connect()
    with conn.cursor() as cur:
        cur.execute("SELECT VERSION()")
        print("服务端版本：", cur.fetchone()[0])
        for table in ("breed", "pet", "pet_image", "customer", "app_user",
                      "pet_order", "service_item", "appointment"):
            cur.execute(f"SELECT COUNT(*) FROM {table}")
            print(f"  {table:<12} {cur.fetchone()[0]:>4} 行")
        cur.execute(
            "SELECT COUNT(*) FROM pet_order o JOIN pet p ON p.pet_id = o.pet_id"
            " WHERE (o.status = '待支付' AND p.status <> '已预订')"
            "    OR (o.status IN ('已支付','已完成') AND p.status <> '已售')"
        )
        bad = cur.fetchone()[0]
    conn.close()
    print("订单与宠物状态一致性检查：" + ("通过" if bad == 0 else f"发现 {bad} 条不一致"))


def cmd_run(args):
    from app import create_app

    create_app().run(host=args.host, port=args.port, debug=args.debug)


def main():
    parser = argparse.ArgumentParser(description="智能宠物店管理系统 · 运维脚本")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("initdb", help="建库 + 建表").set_defaults(func=cmd_initdb)
    sub.add_parser("seed", help="灌入测试数据").set_defaults(func=cmd_seed)
    sub.add_parser("reset", help="重建库并灌数据").set_defaults(func=cmd_reset)
    sub.add_parser("check", help="连通性与数据自检").set_defaults(func=cmd_check)

    p_vec = sub.add_parser("vectors", help="构建图像向量索引")
    p_vec.add_argument("--force", action="store_true", help="忽略 embed_status，全部重算")
    p_vec.set_defaults(func=cmd_vectors)

    p_run = sub.add_parser("run", help="启动开发服务器")
    p_run.add_argument("--host", default="127.0.0.1")
    p_run.add_argument("--port", type=int, default=5000)
    p_run.add_argument("--debug", action="store_true")
    p_run.set_defaults(func=cmd_run)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()