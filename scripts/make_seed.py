# -*- coding: utf-8 -*-
"""生成种子数据：sql/02_seed.sql + 示例占位图。

之所以用脚本而不是手写 SQL：
1) 16 张占位图需要真实的 SHA-256 才能与 pet_image.file_hash 对齐；
2) 口令哈希必须是合法的 pbkdf2 串，手写容易出错。

用法：python scripts/make_seed.py
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
IMG_DIR = ROOT / "app" / "static" / "uploads" / "seed"
SQL_PATH = ROOT / "sql" / "02_seed.sql"
FONT_PATH = "C:/Windows/Fonts/msyh.ttc"

ITERATIONS = 260_000

# ---------------------------------------------------------------- 数据定义
BREEDS = [
    # (breed_id, name, species, size, care, desc)
    (1, "英国短毛猫", "猫", "小型", 2, "圆脸厚毛、性格温和，适合公寓饲养；掉毛较多需常梳。"),
    (2, "布偶猫", "猫", "中型", 3, "蓝眼长毛、性格粘人，需每日梳毛并注意肠胃。"),
    (3, "中华田园猫", "猫", "小型", 1, "体质强健、适应力强，是性价比最高的家养猫。"),
    (4, "金毛寻回犬", "狗", "大型", 2, "温顺亲人、服从性好，需要每天充足运动。"),
    (5, "柯基犬", "狗", "小型", 2, "短腿长身、活泼爱叫，注意保护腰椎、控制体重。"),
    (6, "比熊犬", "狗", "小型", 3, "白色卷毛、几乎不掉毛，但需定期美容修剪。"),
    (7, "拉布拉多寻回犬", "狗", "大型", 2, "嗅觉灵敏、性格稳定，常被选作工作犬。"),
    (8, "荷兰垂耳兔", "其他", "小型", 2, "安静温顺，怕热，需控温并保证干草供应。"),
]

PETS = [
    # (pet_id, name, breed_id, gender, birth, color, price, status, intake, health)
    (1, "蓝胖", 1, "公", "2025-04-12", "蓝灰", 3800, "在售", "2026-09-20", "已完成两针疫苗，轻微泪痕"),
    (2, "银月", 1, "母", "2025-06-01", "银白渐变", 4200, "在售", "2026-09-25", "疫苗齐全，性格安静"),
    (3, "海苔", 2, "母", "2025-03-18", "海豹双色", 8800, "在售", "2026-10-02", "血统证书齐全，眼睛无分泌物"),
    (4, "蓝莓", 2, "公", "2025-05-09", "蓝双色", 7600, "已预订", "2026-10-08", "已绝育，需控制体重"),
    (5, "小橘", 3, "公", "2025-08-15", "橘白", 800, "在售", "2026-10-12", "已驱虫，亲人不怕生"),
    (6, "奶牛", 3, "母", "2025-07-20", "黑白", 600, "在售", "2026-10-15", "已驱虫，略有应激需适应期"),
    (7, "大黄", 4, "公", "2024-11-05", "金黄", 4500, "已售", "2026-09-10", "髋关节正常，已训练坐下"),
    (8, "金妹", 4, "母", "2025-01-22", "浅金", 4800, "在售", "2026-10-20", "疫苗齐全，性格活泼"),
    (9, "短腿", 5, "公", "2025-02-14", "三色", 5200, "在售", "2026-10-22", "腰椎 X 光正常"),
    (10, "布丁", 5, "母", "2025-04-30", "黄白", 5600, "已预订", "2026-10-25", "轻微泪痕，已用药"),
    (11, "棉花", 6, "母", "2025-06-18", "纯白", 3600, "在售", "2026-11-01", "已美容，耳道清洁"),
    (12, "汤圆", 6, "公", "2025-05-25", "纯白", 3400, "已售", "2026-10-05", "已绝育，皮肤无异常"),
    (13, "阿布", 7, "公", "2024-12-12", "米白", 5800, "在售", "2026-11-05", "服从性训练已完成基础科目"),
    (14, "黑豆", 7, "母", "2025-03-03", "黑", 6000, "在售", "2026-11-08", "疫苗齐全，需大量运动"),
    (15, "雪球", 8, "母", "2025-09-09", "白", 480, "在售", "2026-11-12", "已适应干草，牙齿正常"),
    (16, "灰灰", 8, "公", "2025-08-08", "灰", 520, "下架", "2026-11-15", "轻微腹泻，观察中暂不展示"),
]

CUSTOMERS = [
    # (customer_id, name, phone, gender, level)
    (1, "张伟", "13800000001", "男", 3),
    (2, "李娜", "13800000002", "女", 2),
    (3, "王强", "13800000003", "男", 5),
    (4, "刘敏", "13800000004", "女", 1),
    (5, "陈晨", "13800000005", "女", 4),
    (6, "赵磊", "13800000006", "男", 2),
]

# (username, password, role, customer_id)
USERS = [
    ("admin", "Admin@123", "admin", None),
    ("clerk01", "Clerk@123", "clerk", None),
    ("cust01", "Cust@123", "customer", 1),
    ("cust02", "Cust@123", "customer", 2),
    ("cust03", "Cust@123", "customer", 3),
    ("cust04", "Cust@123", "customer", 4),
    ("cust05", "Cust@123", "customer", 5),
    ("cust06", "Cust@123", "customer", 6),
]

SERVICES = [
    (1, "基础洗护", 128, 60, "洗澡、吹干、基础梳毛"),
    (2, "精致美容", 268, 120, "洗护 + 造型修剪 + 指甲护理"),
    (3, "宠物寄养（每日）", 80, 1440, "含两餐与两次遛放"),
    (4, "健康体检", 198, 45, "体温、口腔、皮肤与基础血液检查"),
    (5, "上门喂养", 60, 30, "喂食换水、清理猫砂，可拍视频反馈"),
    (6, "训犬体验课", 300, 90, "一对一随行、定点如厕训练"),
]

APPOINTMENTS = [
    # (id, customer_id, pet_id, service_id, time, duration, status, note)
    (1, 1, 1, 1, "2026-12-18 10:00:00", 60, "待确认", "猫咪怕吹风，请调低风速"),
    (2, 2, 3, 2, "2026-12-19 14:30:00", 120, "已确认", "需要修剪脚底毛"),
    (3, 3, None, 3, "2026-12-20 09:00:00", 1440, "待确认", "出差三天，自带猫粮"),
    (4, 4, 12, 4, "2026-12-16 15:00:00", 45, "已完成", "常规体检"),
]

# (id, order_no, customer_id, pet_id, type, amount, status, created, paid, closed)
ORDERS = [
    (1, "PO20261214093001", 1, 4, "购买", 7600, "待支付",
     "2026-12-14 09:30:00", None, None),
    (2, "PO20261215081202", 2, 10, "购买", 5600, "待支付",
     "2026-12-15 08:12:00", None, None),
    (3, "PO20261120103003", 3, 7, "购买", 4500, "已完成",
     "2026-11-20 10:30:00", "2026-11-20 11:05:00", "2026-11-21 16:20:00"),
    (4, "PO20261205141504", 4, 12, "购买", 3400, "已支付",
     "2026-12-05 14:15:00", "2026-12-05 14:40:00", None),
    (5, "PO20261211092005", 5, 16, "购买", 520, "已取消",
     "2026-12-11 09:20:00", None, "2026-12-11 10:02:00"),
    (6, "PO20261212175006", 6, 5, "购买", 800, "已取消",
     "2026-12-12 17:50:00", None, "2026-12-12 18:15:00"),
]

# 占位图配色（背景, 前景）
PALETTE = [
    ((238, 242, 246), (15, 118, 110)),
    ((253, 246, 236), (194, 65, 12)),
    ((233, 245, 240), (13, 148, 136)),
    ((245, 238, 248), (109, 40, 217)),
    ((255, 243, 240), (190, 24, 93)),
    ((240, 244, 255), (30, 64, 175)),
]


def password_hash(username: str, password: str) -> str:
    """与 app/security.py:hash_password 完全一致的格式，但盐固定，保证可重现。"""
    salt = hashlib.sha256(f"petstore:{username}".encode()).hexdigest()[:16]
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt}${digest.hex()}"


def make_image(pet_id: int, pet_no: str, name: str, breed: str) -> tuple[str, str]:
    """画一张 600x450 的占位图，返回 (相对路径, sha256)。"""
    bg, fg = PALETTE[pet_id % len(PALETTE)]
    img = Image.new("RGB", (600, 450), bg)
    draw = ImageDraw.Draw(img)

    # 渐变底色：从上到下把前景色调成很淡的一层
    for y in range(450):
        alpha = int(18 * (1 - y / 450))
        color = tuple(int(bg[i] * (1 - alpha / 255) + fg[i] * alpha / 255) for i in range(3))
        draw.line([(0, y), (600, y)], fill=color)

    draw.ellipse((360, 200, 620, 460), fill=tuple(int(bg[i] * 0.92) for i in range(3)))

    try:
        font_title = ImageFont.truetype(FONT_PATH, 52, index=0)
        font_sub = ImageFont.truetype(FONT_PATH, 26, index=0)
        font_small = ImageFont.truetype(FONT_PATH, 20, index=0)
    except OSError:  # 非 Windows 环境退化为英文
        font_title = font_sub = font_small = ImageFont.load_default()
        name, breed = pet_no, "sample image"

    draw.text((48, 60), name, font=font_title, fill=fg)
    draw.text((48, 132), breed, font=font_sub, fill=tuple(int(c * 0.75) for c in fg))
    draw.text((48, 400), f"{pet_no} · 示例占位图", font=font_small, fill=(120, 126, 134))
    draw.text((48, 360), "DEMO PHOTO", font=font_small, fill=(160, 166, 172))

    IMG_DIR.mkdir(parents=True, exist_ok=True)
    path = IMG_DIR / f"pet-{pet_id:02d}.png"
    img.save(path, optimize=True)

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return f"seed/{path.name}", digest


def sql_str(value):
    if value is None:
        return "NULL"
    text = str(value).replace("\\", "\\\\").replace("'", "''")
    return f"'{text}'"


def build() -> str:
    out: list[str] = []
    add = out.append

    add("-- =====================================================================")
    add("--  智能宠物店管理系统 · 初始化数据（由 scripts/make_seed.py 生成，请勿手改）")
    add("--  演示口令：admin/Admin@123  clerk01/Clerk@123  cust01~cust06/Cust@123")
    add("-- =====================================================================")
    add("")
    add("SET NAMES utf8mb4;")
    add("SET FOREIGN_KEY_CHECKS = 0;")
    for table in ("appointment", "pet_order", "app_user", "pet_image",
                  "customer", "pet", "service_item", "breed"):
        add(f"TRUNCATE TABLE {table};")
    add("SET FOREIGN_KEY_CHECKS = 1;")
    add("")
    add("-- 下面 8 张表的写入放在同一个事务里：要么全部生效，要么全部回滚，")
    add("-- 避免中途失败留下“有宠物没图片”“有订单没客户”的半成品数据。")
    add("START TRANSACTION;")
    add("")

    add("-- 1. 品种")
    add("INSERT INTO breed (breed_id, breed_name, species, size_level, care_level, description) VALUES")
    rows = [
        f"  ({bid}, {sql_str(name)}, {sql_str(sp)}, {sql_str(size)}, {care}, {sql_str(desc)})"
        for bid, name, sp, size, care, desc in BREEDS
    ]
    add(",\n".join(rows) + ";")
    add("")

    add("-- 2. 宠物（status 与订单状态保持业务一致）")
    add("INSERT INTO pet (pet_id, pet_no, breed_id, pet_name, gender, birth_date, color,"
        " price, health_note, status, intake_date) VALUES")
    rows = [
        f"  ({pid}, {sql_str(f'PET-2026-{pid:04d}')}, {bid}, {sql_str(name)}, {sql_str(gender)},"
        f" {sql_str(birth)}, {sql_str(color)}, {price}, {sql_str(health)}, {sql_str(status)},"
        f" {sql_str(intake)})"
        for pid, name, bid, gender, birth, color, price, status, intake, health in PETS
    ]
    add(",\n".join(rows) + ";")
    add("")

    add("-- 3. 宠物图片（每只一张主图；file_hash 与磁盘文件一致，便于判断是否需重新编码）")
    add("INSERT INTO pet_image (pet_id, file_path, file_hash, is_primary, embed_status) VALUES")
    breed_name = {b[0]: b[1] for b in BREEDS}
    rows = []
    for pid, name, bid, *_ in PETS:
        rel, digest = make_image(pid, f"PET-2026-{pid:04d}", name, breed_name[bid])
        rows.append(f"  ({pid}, {sql_str(rel)}, {sql_str(digest)}, 1, '待编码')")
    add(",\n".join(rows) + ";")
    add("")

    add("-- 4. 客户")
    add("INSERT INTO customer (customer_id, customer_name, phone, gender, member_level) VALUES")
    rows = [f"  ({cid}, {sql_str(n)}, {sql_str(p)}, {sql_str(g)}, {lv})" for cid, n, p, g, lv in CUSTOMERS]
    add(",\n".join(rows) + ";")
    add("")

    add("-- 5. 账号（口令为 pbkdf2_sha256 哈希，不存明文）")
    add("INSERT INTO app_user (username, password_hash, role, customer_id) VALUES")
    rows = [
        f"  ({sql_str(u)}, {sql_str(password_hash(u, p))}, {sql_str(r)},"
        f" {cid if cid is not None else 'NULL'})"
        for u, p, r, cid in USERS
    ]
    add(",\n".join(rows) + ";")
    add("")

    add("-- 6. 服务项目")
    add("INSERT INTO service_item (service_id, service_name, price, duration_min, description) VALUES")
    rows = [f"  ({sid}, {sql_str(n)}, {p}, {d}, {sql_str(desc)})" for sid, n, p, d, desc in SERVICES]
    add(",\n".join(rows) + ";")
    add("")

    add("-- 7. 订单（active_pet_id 由生成列自动维护，这里不写）")
    add("INSERT INTO pet_order (order_id, order_no, customer_id, pet_id, order_type, amount,"
        " status, created_at, paid_at, closed_at) VALUES")
    rows = []
    for oid, no, cid, pid, t, amt, st, created, paid, closed in ORDERS:
        # 待支付订单必须“刚刚下单”，否则演示时一打开订单页就会被 15 分钟
        # 超时回收规则判定为过期，直接变成已取消，没法演示收款流程。
        if st == "待支付":
            created_sql = f"NOW() - INTERVAL {4 + oid} MINUTE"
        else:
            created_sql = sql_str(created)
        rows.append(
            f"  ({oid}, {sql_str(no)}, {cid}, {pid}, {sql_str(t)}, {amt}, {sql_str(st)},"
            f" {created_sql}, {sql_str(paid)}, {sql_str(closed)})"
        )
    add(",\n".join(rows) + ";")
    add("")

    add("-- 8. 预约")
    add("INSERT INTO appointment (appointment_id, customer_id, pet_id, service_id,"
        " appoint_time, duration_min, status, note) VALUES")
    rows = [
        f"  ({aid}, {cid}, {pid if pid is not None else 'NULL'}, {sid}, {sql_str(t)},"
        f" {dur}, {sql_str(st)}, {sql_str(note)})"
        for aid, cid, pid, sid, t, dur, st, note in APPOINTMENTS
    ]
    add(",\n".join(rows) + ";")
    add("")

    add("COMMIT;")
    add("")
    add("-- 9. 自检：订单状态与宠物状态是否一致（应全部为 0 行）")
    add("SELECT o.order_no, o.status AS order_status, p.status AS pet_status")
    add("  FROM pet_order o JOIN pet p ON p.pet_id = o.pet_id")
    add(" WHERE (o.status = '待支付'  AND p.status <> '已预订')")
    add("    OR (o.status IN ('已支付', '已完成') AND p.status <> '已售');")
    add("")
    return "\n".join(out)


def main():
    SQL_PATH.write_text(build(), encoding="utf-8")
    print(f"已生成 {SQL_PATH} 与 {len(PETS)} 张占位图 -> {IMG_DIR}")


if __name__ == "__main__":
    main()