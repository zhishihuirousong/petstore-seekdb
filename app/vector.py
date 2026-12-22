# -*- coding: utf-8 -*-
"""图像向量：CLIP 编码 + SeekDB 集合读写。

设计原则：
* 向量集合只保存“定位信息”（pet_id / pet_no）与少量过滤字段，
  价格、状态一律回业务表读取，避免业务数据变化后检索结果失真；
* CLIP 与 pyseekdb 都是可选依赖，缺任何一个都不影响业务系统运行，
  只是智能检索不可用 —— 调用方需要捕获 VectorUnavailable。
"""
import threading

from flask import current_app

_lock = threading.Lock()
_state = {"model": None, "processor": None, "client": None, "collection": None}


class VectorUnavailable(RuntimeError):
    """依赖或服务未就绪。"""


# ---------------------------------------------------------------- CLIP
def _load_model():
    if _state["model"] is not None:
        return _state["model"], _state["processor"]

    with _lock:
        if _state["model"] is None:
            try:
                from transformers import ChineseCLIPModel, ChineseCLIPProcessor
            except ImportError as exc:  # pragma: no cover
                raise VectorUnavailable(
                    "未安装图像编码依赖，请执行 pip install -r requirements-vector.txt"
                ) from exc

            name = current_app.config["CLIP_MODEL"]
            processor = ChineseCLIPProcessor.from_pretrained(name)
            model = ChineseCLIPModel.from_pretrained(name)
            model.eval()
            _state["processor"] = processor
            _state["model"] = model

    return _state["model"], _state["processor"]


def _to_vector(features):
    """把模型输出统一成一维 float 列表。

    transformers 5.x 的 get_image_features / get_text_features 返回的是
    BaseModelOutputWithPooling（pooler_output 已经是投影到 512 维的向量），
    而更早的版本直接返回 Tensor，这里两种都兼容。
    """
    if not hasattr(features, "detach"):
        for attr in ("image_embeds", "text_embeds", "pooler_output"):
            value = getattr(features, attr, None)
            if value is not None:
                features = value
                break
        else:
            features = getattr(features, "last_hidden_state")[:, 0]
    return features.detach().reshape(-1).tolist()


def _l2_normalize(vec):
    # 有些 transformers 版本返回的是 [[...]] 这样的嵌套列表，先摊平再归一化
    if vec and isinstance(vec[0], (list, tuple)):
        flat = []
        for row in vec:
            flat.extend(row)
        vec = flat
    norm = sum(v * v for v in vec) ** 0.5 or 1.0
    return [v / norm for v in vec]


def encode_image(path):
    """图片 -> 512 维归一化向量。"""
    import torch
    from PIL import Image

    model, processor = _load_model()
    image = Image.open(path).convert("RGB")
    inputs = processor(images=image, return_tensors="pt")
    with torch.no_grad():
        features = model.get_image_features(**inputs)
    # 统一按一维取：不同版本的返回形状可能是 (1, 512) 或 (1, 1, 512)，
    # transformers 5.x 还可能返回对象而不是张量
    return _l2_normalize(_to_vector(features))


def encode_text(text):
    """文本 -> 同一向量空间，供“用一句话找宠物”扩展使用。"""
    import torch

    model, processor = _load_model()
    inputs = processor(text=[text], return_tensors="pt", padding=True)
    with torch.no_grad():
        features = model.get_text_features(**inputs)
    return _l2_normalize(_to_vector(features))


# ---------------------------------------------------------------- SeekDB
def collection():
    if _state["collection"] is not None:
        return _state["collection"]

    try:
        import pyseekdb
        from pyseekdb import HNSWConfiguration
    except ImportError as exc:  # pragma: no cover
        raise VectorUnavailable("未安装 pyseekdb，请执行 pip install -r requirements.txt") from exc

    cfg = current_app.config
    try:
        client = pyseekdb.Client(
            host=cfg["DB_HOST"],
            port=cfg["DB_PORT"],
            database=cfg["DB_NAME"],
            user=cfg["DB_USER"],
            password=cfg["DB_PASSWORD"],
        )
        # 我们自己用 CLIP 算向量，所以必须关掉 SDK 自带的 embedding function，
        # 并把维度显式声明成 512 —— 否则默认是 384 维的 DefaultEmbeddingFunction，
        # 写入 CLIP 向量时会直接报维度不匹配。
        col = client.get_or_create_collection(
            name=cfg["VECTOR_COLLECTION"],
            configuration=HNSWConfiguration(dimension=int(cfg["VECTOR_DIM"]), distance="cosine"),
            embedding_function=None,
        )
    except Exception as exc:  # 连接失败、集合不可用
        raise VectorUnavailable(f"SeekDB 不可用：{exc}") from exc

    _state["client"] = client
    _state["collection"] = col
    return col


def upsert(ids, embeddings, metadatas):
    """写入或覆盖一条向量。pyseekdb 不同版本方法名略有差异，这里做兼容。"""
    col = collection()
    fn = getattr(col, "upsert", None) or getattr(col, "add", None)
    if fn is None:  # pragma: no cover
        raise VectorUnavailable("当前 pyseekdb 版本不支持 upsert")
    return fn(ids=ids, embeddings=embeddings, metadatas=metadatas)


def delete(ids):
    col = collection()
    return col.delete(ids=ids)


def refresh_index():
    """seekdb V1.3.0+ 的 HNSW 索引默认异步维护，批量写入后调一次让结果尽快可见。"""
    col = collection()
    fn = getattr(col, "refresh_index", None)
    if fn is None:  # pragma: no cover
        return
    try:
        fn()
    except Exception:  # pragma: no cover
        pass


def count():
    col = collection()
    try:
        return col.count()
    except Exception:  # pragma: no cover
        return None


def search(embedding, n_results=20, where=None):
    """返回 [(pet_id, 相似度)]，相似度 = 1 - 余弦距离。"""
    col = collection()
    res = col.query(
        query_embeddings=[embedding],
        n_results=n_results,
        where=where,
        include=["metadatas", "distances"],
    )
    ids = res.get("ids", [[]])[0]
    distances = (res.get("distances") or [[None] * len(ids)])[0]
    metadatas = (res.get("metadatas") or [[None] * len(ids)])[0]

    # 集合主键是 image_id（一只宠物可能有多张图），业务键 pet_id 存在 metadata 里。
    # 早先直接 int(主键) 当 pet_id 用，种子数据恰好 pet_id==image_id 时看不出问题。
    best = {}
    for raw_id, dist, meta in zip(ids, distances, metadatas):
        pet_id = None
        if isinstance(meta, dict) and meta.get("pet_id") is not None:
            try:
                pet_id = int(meta["pet_id"])
            except (TypeError, ValueError):
                pet_id = None
        if pet_id is None:
            try:
                pet_id = int(raw_id)
            except (TypeError, ValueError):
                continue
        score = None if dist is None else round(1.0 - float(dist), 4)
        prev = best.get(pet_id)
        if prev is None or (score is not None and (prev is None or score > prev)):
            best[pet_id] = score
    return sorted(best.items(), key=lambda kv: (-(kv[1] or 0.0), kv[0]))