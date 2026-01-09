"""
Fallback Middleware
===================
重试耗尽后使用 Google Gemini 联网搜索兜底

设计要点：
- 将已搜索的 POI 作为 context 传入
- 提供完整的用户特征信息
- Gemini 可以：1) 利用现有 POI；2) 联网补充

Hook 机制：
- before_model: 检测 retry_count >= max_retry，触发 Gemini 生成
"""

from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.runtime import Runtime

from seekdb_agent.llm import create_fallback_llm
from seekdb_agent.state import CRAGState, POIResult

# Fallback Prompt - 包含完整用户特征
FALLBACK_PROMPT = """你是专业旅游顾问。数据库搜索遇到困难，请结合已有信息和联网搜索能力提供建议。

**已搜索到的 POI（供参考）：**
{existing_pois}

**用户完整需求：**
- 目的地: {destination}
- 旅行天数: {travel_days}天
- 兴趣偏好: {interests}
- 餐饮预算: {budget_meal}
- 交通方式: {transportation}
- 每天景点数: {pois_per_day}个
- 必去景点: {must_visit}
- 饮食偏好: {dietary_options}

**要求：**
1. 如果已有 POI 中有符合需求的，优先推荐
2. 通过联网搜索补充更多符合用户偏好的景点
3. 按照用户的天数和每天景点数组织行程
4. 考虑用户的预算和交通偏好
5. 输出格式参考已有 POI 的信息结构"""


class FallbackMiddleware(AgentMiddleware[CRAGState]):
    """
    Fallback Middleware - 使用 Gemini 联网搜索

    职责：
    - 检测 retry_count >= max_retry
    - 将已搜索 POI + 完整用户特征传入 Gemini
    - 生成最终响应（结合数据库结果 + 联网信息）

    触发条件：
    - result_quality == "poor"
    - retry_count >= 2
    - fallback_triggered == False
    """

    state_schema = CRAGState

    def __init__(
        self,
        fallback_llm: BaseChatModel | None = None,
        max_retry: int = 2,
    ):
        """
        初始化 Middleware

        Args:
            fallback_llm: Fallback LLM（推荐 Gemini）
            max_retry: 触发 fallback 的重试阈值
        """
        self.fallback_llm = fallback_llm or self._create_gemini()
        self.max_retry = max_retry

    def _create_gemini(self) -> BaseChatModel:
        """
        创建 Fallback LLM 实例

        优先级由 LLM_FALLBACK_PROVIDER 环境变量控制，
        默认优先 Gemini，然后 OpenAI，最后回退到 Qwen
        """
        return create_fallback_llm(temperature=0.7)

    def before_model(
        self,
        state: CRAGState,
        runtime: Runtime,
    ) -> dict[str, Any] | None:
        """
        在 LLM 调用前检查是否需要触发 fallback

        触发条件：
        - quality == "poor"
        - retry_count >= max_retry
        - fallback_triggered == False
        """
        quality = state.get("result_quality")
        retry_count = state.get("retry_count", 0)
        fallback_triggered = state.get("fallback_triggered", False)

        should_fallback = (
            quality == "poor" and retry_count >= self.max_retry and not fallback_triggered
        )

        if should_fallback:
            response = self._generate_with_fallback(state)
            return {
                "fallback_triggered": True,
                "final_response": response,
            }

        return None

    def _generate_with_fallback(self, state: CRAGState) -> str:
        """
        使用 Fallback LLM 生成响应

        Args:
            state: 当前状态

        Returns:
            生成的响应文本
        """
        # 获取已搜索的 POI
        search_results = state.get("search_results", [])
        existing_pois = self._format_existing_pois(search_results)

        # 获取用户特征并转为字典
        user_features = state.get("user_features")
        if user_features is None:
            uf: dict[str, Any] = {}
        elif hasattr(user_features, "model_dump"):
            uf = user_features.model_dump()
        else:
            uf = dict(user_features)

        # 构建 prompt
        prompt = FALLBACK_PROMPT.format(
            existing_pois=existing_pois or "无",
            destination=uf.get("destination") or "未知",
            travel_days=uf.get("travel_days") or "未指定",
            interests=", ".join(uf.get("interests", [])) or "未指定",
            budget_meal=uf.get("budget_meal") or "未指定",
            transportation=uf.get("transportation") or "未指定",
            pois_per_day=uf.get("pois_per_day") or "未指定",
            must_visit=", ".join(uf.get("must_visit", [])) or "无",
            dietary_options=", ".join(uf.get("dietary_options", [])) or "无",
        )

        # 获取原始用户查询
        messages = state.get("messages", [])
        user_query = ""
        for msg in messages:
            if hasattr(msg, "type") and msg.type == "human":
                content = msg.content
                user_query = str(content) if isinstance(content, str) else str(content)
                break

        try:
            response = self.fallback_llm.invoke(
                [
                    SystemMessage(content=prompt),
                    HumanMessage(content=f"请为我推荐旅游景点：{user_query}"),
                ]
            )
            # 处理响应类型
            if hasattr(response, "content"):
                return str(response.content)
            return str(response)
        except Exception as e:
            return f"抱歉，搜索遇到困难。请尝试重新描述您的需求。错误信息：{e!s}"

    def _format_existing_pois(self, results: list[POIResult]) -> str:
        """
        格式化已搜索的 POI 供 Fallback LLM 参考

        Args:
            results: POI 搜索结果列表

        Returns:
            格式化的 POI 文本
        """
        if not results:
            return ""

        lines = []
        for poi in results[:10]:  # 最多传入 10 个
            line = f"- {poi.name}"
            if poi.city:
                line += f" ({poi.city})"
            if poi.primary_category:
                line += f": {poi.primary_category}"
            if poi.rating:
                line += f", 评分 {poi.rating}"
            lines.append(line)

        return "\n".join(lines)
