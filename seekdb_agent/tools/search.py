"""
Search POI Tool
===============
包装 db/search.py 的 hybrid_search 为 LangChain @tool

关系说明：
db/search.py     →  hybrid_search() 核心逻辑（Day 3 已完成）
       ↓
tools/search.py  →  @tool search_pois() 包装层（Day 5）
       ↓
LangChain Agent  →  可发现并调用 search_pois
"""

import contextvars
from typing import Any

from langchain.tools import tool

from seekdb_agent.db.connection import get_hybrid_store
from seekdb_agent.db.search import hybrid_search
from seekdb_agent.state import POIResult

# 上下文变量：暂存最近一次搜索的结构化结果（线程/协程安全）
# 注意：default=None 避免可变默认值问题（ruff B039）
_last_search_results: contextvars.ContextVar[list[dict[str, Any]] | None] = contextvars.ContextVar(
    "last_search_results", default=None
)


def get_last_search_results() -> list[dict[str, Any]]:
    """获取最近一次搜索的结构化结果"""
    result = _last_search_results.get()
    return result if result is not None else []


def clear_last_search_results() -> None:
    """清空暂存结果（用于测试隔离）"""
    _last_search_results.set(None)


@tool
def search_pois(query: str, search_mode: str = "balanced") -> str:
    """搜索 POI 数据库（Hybrid Search: Vector + Sparse + Fulltext）

    使用 OceanBase Hybrid Search 搜索旅游景点、餐厅、酒店等 POI。
    支持语义搜索、关键词搜索和精确匹配的混合模式。

    Args:
        query: 搜索查询文本（如 "beach vacation Tampa", "历史文化景点"）
        search_mode: 搜索模式，可选值：
            - balanced: 通用查询 (40% vector, 30% sparse, 30% fulltext)
            - semantic: 概念搜索，适合模糊描述 (70% vector)
            - keyword: 关键词搜索，适合特定词汇 (60% sparse)
            - exact: 精确匹配，适合名称搜索 (70% fulltext)

    Returns:
        格式化的 POI 列表（供 LLM 阅读）

    Examples:
        >>> search_pois("beach vacation Tampa")
        "Found 20 POIs:\\n1. Clearwater Beach..."

        >>> search_pois("杭州西湖", search_mode="exact")
        "Found 5 POIs:\\n1. West Lake..."
    """
    # 获取 Hybrid Store
    store = get_hybrid_store()

    # 执行 Hybrid Search
    results = hybrid_search(
        store=store,
        query=query,
        search_mode=search_mode,  # type: ignore[arg-type]
        top_k=20,
    )

    # 暂存结构化结果（供 GradingMiddleware 读取写入 state）
    _last_search_results.set([poi.model_dump() for poi in results])

    # 格式化结果供 LLM 阅读
    return _format_results_for_llm(results)


def _format_results_for_llm(results: list[POIResult]) -> str:
    """
    格式化搜索结果供 LLM 阅读

    Args:
        results: POI 搜索结果列表

    Returns:
        格式化的文本，易于 LLM 理解和引用
    """
    if not results:
        return "No POIs found matching the query."

    lines = [f"Found {len(results)} POIs:\n"]

    for i, poi in enumerate(results, 1):
        # 基本信息
        lines.append(f"{i}. {poi.name}")

        # 位置
        if poi.city or poi.state:
            location = ", ".join(filter(None, [poi.city, poi.state]))
            lines.append(f"   Location: {location}")

        # 评分
        if poi.rating is not None:
            reviews = f" ({poi.reviews_count} reviews)" if poi.reviews_count else ""
            lines.append(f"   Rating: {poi.rating}{reviews}")

        # 分类
        if poi.primary_category:
            lines.append(f"   Category: {poi.primary_category}")

        # 价格
        if poi.price_level is not None:
            price_map = {1: "$", 2: "$$", 3: "$$$", 4: "$$$$"}
            price_str = price_map.get(poi.price_level, str(poi.price_level))
            lines.append(f"   Price: {price_str}")

        # 描述
        if poi.editorial_summary:
            summary = poi.editorial_summary[:150]
            if len(poi.editorial_summary) > 150:
                summary += "..."
            lines.append(f"   Description: {summary}")

        lines.append("")  # 空行分隔

    return "\n".join(lines)
