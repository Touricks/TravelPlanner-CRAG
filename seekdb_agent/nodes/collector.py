"""
Collector Node - 特征提取节点
==============================
从用户消息中提取结构化的旅游偏好信息

设计模式：
- State中的messages已经是list[BaseMessage]，无需转换
- 直接使用state["messages"]，与SystemMessage组合
- LangChain自动处理消息类型
"""

import os
from typing import Any

from langchain_core.messages import SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import SecretStr
from tenacity import retry, stop_after_attempt, wait_exponential

from seekdb_agent.prompts.collector import COLLECTOR_PROMPT
from seekdb_agent.state import CRAGState, UserFeatures


def _get_llm() -> ChatOpenAI:
    """获取配置好的LLM实例"""
    api_key = os.getenv("QWEN_API_KEY")
    if not api_key:
        raise ValueError("QWEN_API_KEY environment variable is not set")

    return ChatOpenAI(
        model=os.getenv("QWEN_MODEL", "qwen-plus"),
        api_key=SecretStr(api_key),  # type: ignore[arg-type]
        base_url=os.getenv("QWEN_BASE_URL"),
        temperature=0.0,  # 特征提取需要确定性
    )


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    reraise=True,
)
def _extract_features_with_retry(messages) -> UserFeatures:
    """
    使用LLM提取特征，带重试机制

    Args:
        messages: LangChain消息对象列表

    Returns:
        UserFeatures: 提取的结构化特征

    Raises:
        Exception: LLM调用失败或解析失败
    """
    llm = _get_llm()

    # 使用 structured output 确保返回格式正确
    structured_llm = llm.with_structured_output(UserFeatures)

    # 调用 LLM
    result = structured_llm.invoke(messages)

    # 确保返回的是 UserFeatures 类型
    if isinstance(result, dict):
        return UserFeatures(**result)  # type: ignore[arg-type]
    return result  # type: ignore[no-any-return]


def collector_node(state: CRAGState) -> dict[str, Any]:
    """
    Collector节点：从用户消息中提取结构化特征

    LangGraph标准模式：
    - State继承自AgentState，messages自动是list[BaseMessage]
    - 无需任何格式转换，直接使用
    - 返回dict格式的更新，LangGraph自动合并

    输入（从state读取）：
        - messages: list[BaseMessage]  # 用户对话历史（自动类型）

    输出（更新到state）：
        - user_features: 提取的结构化用户特征

    工作流程：
        1. 构建包含COLLECTOR_PROMPT的消息列表
        2. 调用LLM进行特征提取（使用structured output）
        3. 返回提取的UserFeatures

    异常处理：
        - 使用 tenacity 进行重试（最多3次）
        - 如果所有重试失败，返回默认空特征
    """
    # 1. 构建消息列表 - 直接使用state中的BaseMessage对象
    messages = [
        SystemMessage(content=COLLECTOR_PROMPT),
        *state.get("messages", []),  # ← 已经是list[BaseMessage]，无需转换！
    ]

    # 2. 调用LLM提取特征（带重试）
    try:
        user_features = _extract_features_with_retry(messages)
    except Exception as e:
        # 重试全部失败，返回默认空特征
        print(f"[Collector] 特征提取失败: {e}")
        user_features = UserFeatures(
            destination=None,
            interests=[],
            travel_days=None,
            budget_meal=None,
            price_preference=None,
            transportation=None,
            pois_per_day=None,
            must_visit=[],
            dietary_options=[],
        )

    # 3. 返回更新的状态
    return {"user_features": user_features}
