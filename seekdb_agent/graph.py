"""
CRAG TravelPlanner Graph
========================
LangGraph 工作流定义 - 整合所有节点和中间件

工作流程:
1. route_start: 检测冷启动 → ask_user(问候) 或 collector(提取特征)
2. collector → validator: 提取并验证用户特征
3. route_after_validation: 特征缺失 → ask_user(补充) 或 search_agent(搜索)
4. search_agent: 执行搜索（内部包含 Grading/Refiner/Fallback 中间件）
5. generator: 生成最终响应

使用示例:
    from seekdb_agent.graph import app, create_crag_graph
    from langchain_core.messages import HumanMessage

    # 使用预编译的 app
    result = app.invoke({"messages": [HumanMessage(content="我想去杭州玩3天")]})

    # 或创建自定义配置的 graph
    custom_graph = create_crag_graph(include_fallback=False)
    result = custom_graph.invoke({"messages": [HumanMessage(content="...")]})
"""

from typing import Any

from langchain_core.messages import HumanMessage
from langgraph.graph import END, StateGraph

from seekdb_agent.agents.search_agent import create_search_agent
from seekdb_agent.nodes import (
    ask_user_node,
    collector_node,
    generator_node,
    validator_node,
)
from seekdb_agent.state import CRAGState


def route_start(state: CRAGState) -> str:
    """
    入口路由：检测冷启动

    判断逻辑：
    - 无用户消息 → 冷启动 → ask_user(发送问候语)
    - 有用户消息 → 正常流程 → collector(提取特征)

    Args:
        state: 当前工作流状态

    Returns:
        下一个节点名称: "ask_user" 或 "collector"
    """
    messages = state.get("messages", [])
    user_messages = [m for m in messages if isinstance(m, HumanMessage)]
    return "ask_user" if len(user_messages) == 0 else "collector"


def route_after_validation(state: CRAGState) -> str:
    """
    验证后路由：判断特征完整性

    判断逻辑：
    1. 核心字段缺失 → ask_user(补充核心信息)
    2. 核心完整但可选字段缺失且未询问 → ask_user(询问可选信息)
    3. 特征完整 → search_agent(执行搜索)

    Args:
        state: 当前工作流状态

    Returns:
        下一个节点名称: "ask_user" 或 "search_agent"
    """
    feature_complete = state.get("feature_complete", False)
    missing_features = state.get("missing_features", [])
    optional_asked = state.get("optional_asked", False)

    if not feature_complete:
        return "ask_user"

    if len(missing_features) > 0 and not optional_asked:
        return "ask_user"

    return "search_agent"


def create_search_agent_node(
    include_grading: bool = True,
    include_refiner: bool = True,
    include_fallback: bool = True,
    max_retry: int = 2,
) -> Any:
    """
    创建 search_agent 节点函数

    包装 create_search_agent 工厂函数，使其适配 LangGraph 节点接口。
    支持配置中间件组合。

    Args:
        include_grading: 是否启用质量评估
        include_refiner: 是否启用查询修正
        include_fallback: 是否启用 Fallback
        max_retry: 最大重试次数

    Returns:
        节点函数
    """
    agent = create_search_agent(
        include_grading=include_grading,
        include_refiner=include_refiner,
        include_fallback=include_fallback,
        max_retry=max_retry,
    )

    def search_agent_node(state: CRAGState) -> dict[str, Any]:
        """
        搜索代理节点

        执行 POI 搜索，内部包含：
        - DocumentGradingMiddleware: 评估搜索结果质量
        - QueryRefinerMiddleware: 修正低质量查询
        - FallbackMiddleware: 兜底生成

        Args:
            state: 当前工作流状态

        Returns:
            状态更新字典
        """
        result = agent.invoke(state)
        return dict(result) if hasattr(result, "items") else result

    return search_agent_node


def create_crag_graph(
    include_grading: bool = True,
    include_refiner: bool = True,
    include_fallback: bool = True,
    max_retry: int = 2,
) -> Any:
    """
    创建 CRAG 工作流

    构建完整的 LangGraph StateGraph，包含：
    - 4个纯函数节点: collector, validator, ask_user, generator
    - 1个 Agent 节点: search_agent (可配置中间件)
    - 条件路由: route_start, route_after_validation

    Args:
        include_grading: 是否启用质量评估 Middleware
        include_refiner: 是否启用查询修正 Middleware
        include_fallback: 是否启用 Fallback Middleware
        max_retry: 最大重试次数

    Returns:
        编译后的 LangGraph 应用

    Examples:
        # 生产环境（全功能）
        app = create_crag_graph()

        # 测试环境（无 Fallback）
        app = create_crag_graph(include_fallback=False)

        # 调试环境（只评估，不修正）
        app = create_crag_graph(include_refiner=False, include_fallback=False)
    """
    workflow = StateGraph(CRAGState)

    search_agent_node = create_search_agent_node(
        include_grading=include_grading,
        include_refiner=include_refiner,
        include_fallback=include_fallback,
        max_retry=max_retry,
    )

    workflow.add_node("ask_user", ask_user_node)
    workflow.add_node("collector", collector_node)
    workflow.add_node("validator", validator_node)
    workflow.add_node("search_agent", search_agent_node)
    workflow.add_node("generator", generator_node)

    workflow.set_conditional_entry_point(
        route_start,
        {"ask_user": "ask_user", "collector": "collector"},
    )

    workflow.add_edge("ask_user", END)
    workflow.add_edge("collector", "validator")

    workflow.add_conditional_edges(
        "validator",
        route_after_validation,
        {"ask_user": "ask_user", "search_agent": "search_agent"},
    )

    workflow.add_edge("search_agent", "generator")
    workflow.add_edge("generator", END)

    return workflow.compile()


app = create_crag_graph()

__all__ = [
    "app",
    "create_crag_graph",
    "route_start",
    "route_after_validation",
]
