# -*- coding: utf-8 -*-
"""以图搜宠物：上传图片 -> CLIP 编码 -> SeekDB 向量检索 -> 回表复核。

两层过滤：
1) 向量层只下推“不会变化”的属性（品种），用于快速缩小候选集；
2) 价格与在售状态是会变的业务数据，不在向量库里存副本，
   一律回表用 v_pet_public + status = '在售' 复核并过滤。
   这样下单、改价之后向量库无需同步，也不存在“搜到已售宠物”的窗口期。
"""
import base64
import uuid
from pathlib import Path

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from . import db, vector
from .errors import BizError
from .security import current_user

bp = Blueprint("search", __name__, url_prefix="/search")


def _save_upload(file_storage):
    """保存并校验图片，返回 (Path, 原始字节)。"""
    cfg = current_app.config
    filename = (file_storage.filename or "").strip()
    ext = Path(filename).suffix.lower().lstrip(".")
    if ext not in cfg["ALLOWED_EXT"]:
        raise BizError("只支持 jpg / png / webp 格式的图片")

    data = file_storage.read()
    if not data:
        raise BizError("上传的文件为空")
    if len(data) > cfg["MAX_CONTENT_LENGTH"]:
        raise BizError("图片不能超过 5 MB")

    # 用真实的图片解码校验，避免改扩展名绕过
    try:
        from PIL import Image
        import io

        Image.open(io.BytesIO(data)).verify()
    except Exception as exc:
        raise BizError("文件不是有效的图片") from exc

    tmp_dir = Path(cfg["UPLOAD_DIR"]) / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    path = tmp_dir / f"{uuid.uuid4().hex}.{ext}"
    path.write_bytes(data)
    return path, data


@bp.route("/", methods=["GET"])
def index():
    try:
        count = vector.count()
        ready, reason = True, ""
    except vector.VectorUnavailable as exc:
        count, ready, reason = None, False, str(exc)

    return render_template("search.html", results=None, count=count, ready=ready, reason=reason)


@bp.route("/", methods=["POST"])
def search():
    upload = request.files.get("image")
    if not upload or not upload.filename:
        raise BizError("请选择一张图片")

    path, data = _save_upload(upload)
    mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}[
        path.suffix.lstrip(".").lower()
    ]
    preview = f"data:{mime};base64,{base64.b64encode(data).decode()}"

    where = None
    breed_id = request.form.get("breed_id", type=int)
    price_max = request.form.get("price_max", type=float)
    if breed_id:
        where = {"breed_id": {"$eq": breed_id}}

    try:
        embedding = vector.encode_image(str(path))
        hits = vector.search(
            embedding,
            n_results=current_app.config["VECTOR_TOP_K"],
            where=where,
        )
    except vector.VectorUnavailable as exc:
        flash(f"智能检索暂不可用：{exc}", "warning")
        return redirect(url_for("search.index"))
    finally:
        path.unlink(missing_ok=True)

    if not hits:
        return render_template(
            "search.html", results=[], count=None, ready=True, reason="",
            preview=preview, min_score=current_app.config["VECTOR_MIN_SCORE"],
        )

    scores = {}
    for pet_id, score in hits:
        # 一只宠物可能有多张图片，取其中最像的那张
        if score is not None and score > scores.get(pet_id, -1.0):
            scores[pet_id] = score

    ids = list(scores)
    placeholders = ",".join(["%s"] * len(ids))
    sql = (
        "SELECT * FROM v_pet_public"
        f" WHERE pet_id IN ({placeholders}) AND status = '在售'"
    )
    params = list(ids)
    if price_max is not None:
        sql += " AND price <= %s"
        params.append(price_max)
    rows = db.query_all(sql, params)
    # 回表结果按向量相似度重新排序：向量决定“像不像”，业务表决定“能不能买”
    rows.sort(key=lambda r: scores.get(r["pet_id"], 0), reverse=True)
    # 低于相似度阈值的直接丢掉：宁可说“没找到”，也不要把不相干的宠物推给客户
    threshold = current_app.config["VECTOR_MIN_SCORE"]
    rows = [r for r in rows if (scores.get(r["pet_id"]) or 0.0) >= threshold]
    for row in rows:
        row["score"] = scores.get(row["pet_id"])

    return render_template(
        "search.html",
        results=rows,
        count=None,
        ready=True,
        reason="",
        preview=preview,
        min_score=current_app.config["VECTOR_MIN_SCORE"],
        breeds=db.query_all("SELECT breed_id, breed_name FROM breed ORDER BY breed_id"),
    )