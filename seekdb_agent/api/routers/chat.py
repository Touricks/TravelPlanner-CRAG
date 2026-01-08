"""
Chat API Router
===============
对话接口 - 调用 LangGraph 工作流

POST /api/v1/chat - 对话接口
"""

import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from langchain_core.messages import AIMessage, HumanMessage

from seekdb_agent.api.schemas import ChatRequest, ChatResponse
from seekdb_agent.db.session import (
    generate_session_id,
    load_session_history,
    save_session_history,
)
from seekdb_agent.graph import app as crag_graph

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    """
    对话接口

    处理流程：
    1. 加载/创建会话
    2. 添加用户消息（如果有）
    3. 调用 LangGraph 工作流
    4. 提取 AI 回复
    5. 保存会话历史

    Args:
        request: ChatRequest 包含 session_id 和 message

    Returns:
        ChatResponse 包含 AI 回复和会话信息

    Raises:
        HTTPException: 工作流执行失败时抛出 500 错误
    """
    try:
        # 1. 加载/创建会话
        session_id = request.session_id or generate_session_id()

        if request.session_id:
            messages = load_session_history(request.session_id)
        else:
            messages = []  # 新会话，空消息 → 触发冷启动问候

        # 2. 添加用户消息（如果有内容）
        if request.message:
            messages.append(HumanMessage(content=request.message))

        # 3. 调用 LangGraph 工作流
        state: dict[str, Any] = {"messages": messages}
        result = crag_graph.invoke(state)

        # 4. 提取 AI 回复
        result_messages = result.get("messages", [])
        ai_messages = [m for m in result_messages if isinstance(m, AIMessage)]

        if ai_messages:
            ai_reply = str(ai_messages[-1].content)
        else:
            ai_reply = "抱歉，我暂时无法回复。"

        # 5. 提取用户特征
        user_features = result.get("user_features")
        if user_features:
            # 转换 TypedDict 为普通 dict
            user_features = dict(user_features)

        feature_complete = result.get("feature_complete")

        # 6. 保存会话历史
        save_session_history(
            session_id=session_id,
            messages=result_messages,
            user_features=user_features,
        )

        return ChatResponse(
            session_id=session_id,
            message=ai_reply,
            user_features=user_features,
            feature_complete=feature_complete,
        )

    except Exception as e:
        logger.exception("Chat API error")
        raise HTTPException(
            status_code=500,
            detail=f"对话处理失败: {e!s}",
        ) from e
