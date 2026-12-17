# -*- coding: utf-8 -*-
"""应用配置。所有敏感项都从环境变量读取，仓库里只放 .env.example。"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def load_dotenv(path=None):
    """极简 .env 解析（避免为一个功能引入 python-dotenv 依赖）。"""
    path = Path(path) if path else BASE_DIR / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def env(key, default=None):
    return os.environ.get(key, default)


def env_int(key, default):
    try:
        return int(os.environ.get(key, default))
    except (TypeError, ValueError):
        return default


load_dotenv()


class Config:
    # ---- Flask ----
    SECRET_KEY = env("SECRET_KEY", "dev-only-secret-change-me")
    JSON_AS_ASCII = False

    # ---- 业务库（SeekDB 服务器模式，MySQL 协议）----
    DB_HOST = env("DB_HOST", "127.0.0.1")
    DB_PORT = env_int("DB_PORT", 2881)
    DB_USER = env("DB_USER", "root")
    DB_PASSWORD = env("DB_PASSWORD", "")
    DB_NAME = env("DB_NAME", "petstore")

    # ---- 文件上传 ----
    UPLOAD_DIR = BASE_DIR / "app" / "static" / "uploads"
    UPLOAD_SUBDIR = "pets"
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024      # 单张图片 5 MB
    ALLOWED_EXT = {"jpg", "jpeg", "png", "webp"}

    # ---- 智能检索 ----
    CLIP_MODEL = env("CLIP_MODEL", "OFA-Sys/chinese-clip-vit-base-patch16")
    VECTOR_COLLECTION = env("VECTOR_COLLECTION", "pet_image_vec")
    VECTOR_DIM = env_int("VECTOR_DIM", 512)
    VECTOR_TOP_K = env_int("VECTOR_TOP_K", 20)
    VECTOR_MIN_SCORE = float(env("VECTOR_MIN_SCORE", "0.55"))

    # ---- 业务规则 ----
    PAGE_SIZE = env_int("PAGE_SIZE", 12)