"""
Hybrid Search Module
====================
OceanBase Hybrid Search完整实现
"""

from pathlib import Path
from typing import Any, Literal

from langchain_oceanbase.vectorstores import OceanbaseVectorStore

from seekdb_agent.db.sparse_encoder import TFIDFEncoder
from seekdb_agent.state import POIResult, UserFeatures

# 全局TF-IDF编码器（延迟加载）
_tfidf_encoder: TFIDFEncoder | None = None

# 搜索模式权重预设
WEIGHT_PRESETS: dict[str, dict[str, float]] = {
    "balanced": {"vector": 0.4, "sparse": 0.3, "fulltext": 0.3},
    "semantic": {"vector": 0.7, "sparse": 0.2, "fulltext": 0.1},
    "keyword": {"vector": 0.2, "sparse": 0.6, "fulltext": 0.2},
    "exact": {"vector": 0.1, "sparse": 0.2, "fulltext": 0.7},
}

SearchMode = Literal["balanced", "semantic", "keyword", "exact"]


def get_tfidf_encoder() -> TFIDFEncoder:
    """
    获取TF-IDF编码器（延迟加载）
    从数据导出文件训练，确保与数据库中的词汇表一致
    """
    global _tfidf_encoder

    if _tfidf_encoder is None:
        import json

        # 加载POI数据
        data_file = Path(__file__).parent.parent.parent / "data" / "pois_export.json"
        with open(data_file) as f:
            pois = json.load(f)

        # 准备文本（与迁移脚本保持一致）
        texts = []
        for poi in pois:
            parts = [poi["name"]]
            if poi.get("city"):
                parts.append(f"{poi['city']}, {poi.get('state', '')}")
            if poi.get("primary_category"):
                parts.append(poi["primary_category"])
            if poi.get("editorial_summary"):
                parts.append(poi["editorial_summary"])
            texts.append(". ".join(filter(None, parts)))

        # 训练TF-IDF
        _tfidf_encoder = TFIDFEncoder(max_vocab_size=100000)
        _tfidf_encoder.fit(texts)

    return _tfidf_encoder


def hybrid_search(
    store: OceanbaseVectorStore,
    query: str,
    user_features: UserFeatures | None = None,
    search_mode: SearchMode = "balanced",
    top_k: int = 20,
) -> list[POIResult]:
    """
    执行Hybrid Search（Vector + Sparse + Fulltext）

    Args:
        store: OceanBase VectorStore实例（需启用hybrid search）
        query: 搜索查询文本
        user_features: 用户特征（用于过滤）
        search_mode: 搜索模式 (balanced/semantic/keyword/exact)
        top_k: 返回结果数量

    Returns:
        POIResult列表，按相关性排序
    """
    # 获取搜索权重
    weights = get_search_weights(search_mode)

    # 获取TF-IDF编码器并编码查询
    encoder = get_tfidf_encoder()
    sparse_query = encoder.encode(query)

    # 执行Hybrid Search
    results = store.advanced_hybrid_search(
        vector_query=query,
        sparse_query=sparse_query,
        fulltext_query=query,
        modality_weights=weights,
        k=top_k,
    )

    # 转换为POIResult
    poi_results = []
    for i, doc in enumerate(results):
        metadata = doc.metadata
        poi = POIResult(
            id=metadata.get("id", f"poi_{i}"),
            name=metadata.get("name", "Unknown"),
            city=metadata.get("city"),
            state=metadata.get("state"),
            latitude=metadata.get("latitude"),
            longitude=metadata.get("longitude"),
            rating=metadata.get("rating"),
            reviews_count=metadata.get("reviews_count"),
            price_level=metadata.get("price_level"),
            primary_category=metadata.get("primary_category"),
            editorial_summary=doc.page_content[:200] if doc.page_content else None,
            score=1.0 / (i + 1),  # RRF排名分数
        )
        poi_results.append(poi)

    return poi_results


def build_filter_conditions(user_features: UserFeatures) -> dict | None:
    """
    根据用户特征构建过滤条件

    Args:
        user_features: 用户特征

    Returns:
        过滤条件字典（用于OceanBase查询）
    """
    # TODO: Day 3 实现过滤条件构建
    conditions: dict[str, Any] = {}

    if user_features.get("destination"):
        conditions["city"] = user_features["destination"]

    budget = user_features.get("budget_meal")
    if budget:
        # 映射预算到价格等级
        budget_map: dict[str, list[str]] = {
            "low": ["free", "low"],
            "medium": ["low", "medium"],
            "high": ["medium", "high", "luxury"],
        }
        conditions["price_levels"] = budget_map.get(budget, [])

    return conditions if conditions else None


def get_search_weights(mode: SearchMode) -> dict[str, float]:
    """获取搜索模式对应的权重"""
    return WEIGHT_PRESETS.get(mode, WEIGHT_PRESETS["balanced"])
