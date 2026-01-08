"""
Generator Node
==============
根据搜索结果生成最终的旅游建议响应

职责：
- 将 POI 搜索结果转化为自然语言推荐
- 根据用户特征组织行程
- 生成结构化的旅游建议
"""

from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from tenacity import retry, stop_after_attempt, wait_exponential

from seekdb_agent.llm import create_llm
from seekdb_agent.prompts.generator import GENERATOR_PROMPT
from seekdb_agent.state import CRAGState, POIResult


def _get_llm() -> BaseChatModel:
    """获取 LLM 实例"""
    return create_llm(temperature=0.7)


def _format_search_results(results: list[POIResult]) -> str:
    """
    格式化搜索结果供 Generator 使用

    Args:
        results: POI 搜索结果列表

    Returns:
        格式化的 POI 文本
    """
    if not results:
        return "无搜索结果"

    lines = []
    for i, poi in enumerate(results, 1):
        line = f"{i}. {poi.name}"
        if poi.city:
            line += f" ({poi.city})"
        if poi.rating:
            line += f" - 评分: {poi.rating}"
        if poi.primary_category:
            line += f" - 类型: {poi.primary_category}"
        if poi.price_level:
            price_map = {1: "低", 2: "中", 3: "高", 4: "豪华"}
            line += f" - 价格: {price_map.get(poi.price_level, '未知')}"
        if poi.editorial_summary:
            line += f"\n   描述: {poi.editorial_summary[:100]}..."
        lines.append(line)

    return "\n".join(lines)


def _format_user_features(features: dict[str, Any]) -> str:
    """
    格式化用户特征供 Generator 使用

    Args:
        features: 用户特征字典

    Returns:
        格式化的用户特征文本
    """
    lines = []

    if features.get("destination"):
        lines.append(f"目的地: {features['destination']}")
    if features.get("travel_days"):
        lines.append(f"旅行天数: {features['travel_days']}天")
    if features.get("interests"):
        lines.append(f"兴趣偏好: {', '.join(features['interests'])}")
    if features.get("budget_meal"):
        lines.append(f"餐饮预算: {features['budget_meal']}")
    if features.get("transportation"):
        lines.append(f"交通方式: {features['transportation']}")
    if features.get("pois_per_day"):
        lines.append(f"每天景点数: {features['pois_per_day']}个")
    if features.get("must_visit"):
        lines.append(f"必去景点: {', '.join(features['must_visit'])}")
    if features.get("dietary_options"):
        lines.append(f"饮食偏好: {', '.join(features['dietary_options'])}")

    return "\n".join(lines) if lines else "未提供用户特征"


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
)
def generator_node(state: CRAGState) -> dict[str, Any]:
    """
    生成最终响应节点

    如果 state 中已有 final_response（由 Fallback 生成），则直接返回。
    否则根据 search_results 和 user_features 生成推荐。

    Args:
        state: 当前工作流状态

    Returns:
        包含 final_response 和 messages 的更新字典
    """
    # 如果已有响应（由 Fallback 生成），直接返回
    if state.get("final_response"):
        response = state["final_response"]
        return {
            "messages": [AIMessage(content=response)],
        }

    # 获取搜索结果和用户特征
    search_results = state.get("search_results", [])
    user_features = dict(state.get("user_features", {}))  # 转为普通 dict

    # 格式化输入
    formatted_results = _format_search_results(search_results)
    formatted_features = _format_user_features(user_features)

    # 构建 Prompt
    prompt = GENERATOR_PROMPT.format(
        user_features=formatted_features,
        search_results=formatted_results,
    )

    # 调用 LLM 生成响应
    llm = _get_llm()

    messages = [
        SystemMessage(content=prompt),
        HumanMessage(content="请根据以上信息为我生成旅游建议。"),
    ]

    llm_response = llm.invoke(messages)
    response_content = (
        str(llm_response.content) if hasattr(llm_response, "content") else str(llm_response)
    )

    return {
        "final_response": response_content,
        "messages": [AIMessage(content=response_content)],
    }
