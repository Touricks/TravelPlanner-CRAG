# Retry & Fallback 策略设计
> Timestamp: 2026-01-03
> Status: Draft - 待审阅

## 1. 分层架构

```
┌─────────────────────────────────────────────────────────┐
│             技术层（API故障保护）                          │
├─────────────────────────────────────────────────────────┤
│ • tenacity retry装饰器 (每个LLM调用节点)                  │
│ • 处理: 网络超时、API错误、rate limit                     │
│ • 配置: max_retries=3, exponential backoff              │
└─────────────────────────────────────────────────────────┘
                         ↓ 调用成功
┌─────────────────────────────────────────────────────────┐
│           业务层（CRAG质量控制）                           │
├─────────────────────────────────────────────────────────┤
│ • Evaluator → QueryRefiner (max_retry=2)                │
│ • 处理: 搜索质量poor                                      │
│ • Fallback: 重试耗尽后触发                               │
└─────────────────────────────────────────────────────────┘
```

---

## 2. 技术层实现

### 2.1 使用tenacity处理API调用失败

```python
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log
)
import logging

logger = logging.getLogger(__name__)

# 定义需要重试的异常类型
RETRIABLE_EXCEPTIONS = (
    TimeoutError,
    ConnectionError,
    # OpenAI/Qwen特定异常（需根据实际SDK调整）
    # openai.APIConnectionError,
    # openai.RateLimitError,
)

# 重试装饰器配置
def llm_retry(func):
    """LLM调用的标准重试装饰器"""
    return retry(
        stop=stop_after_attempt(3),          # 最多3次尝试
        wait=wait_exponential(
            multiplier=1,                    # 基础延迟
            min=2,                           # 最小等待2秒
            max=10                           # 最大等待10秒
        ),
        retry=retry_if_exception_type(RETRIABLE_EXCEPTIONS),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True                         # 重试耗尽后抛出原异常
    )(func)
```

### 2.2 应用到LangGraph节点

```python
from langchain_openai import ChatOpenAI
from langchain.messages import SystemMessage, HumanMessage

# 初始化模型
qwen_plus = ChatOpenAI(
    model="qwen-plus",
    temperature=0.1,
    request_timeout=30  # 30秒超时
)

@llm_retry
def _call_llm_with_retry(messages: list) -> str:
    """带重试的LLM调用（可复用）"""
    response = qwen_plus.invoke(messages)
    return response.content

def collector_node(state: CRAGState) -> CRAGState:
    """特征提取节点（技术层保护）"""
    messages = [
        SystemMessage(content=COLLECTOR_PROMPT),
        *state["messages"]
    ]

    # 调用会自动重试API失败
    content = _call_llm_with_retry(messages)
    extracted_features = parse_features(content)

    return {
        **state,
        "user_features": extracted_features
    }

def evaluator_node(state: CRAGState) -> CRAGState:
    """质量评估节点（技术层保护）"""
    messages = [
        SystemMessage(content=EVALUATOR_PROMPT),
        HumanMessage(content=format_for_evaluation(state))
    ]

    # 自动重试
    content = _call_llm_with_retry(messages)
    quality = parse_quality(content)

    return {
        **state,
        "result_quality": quality["quality"],
        "error_type": quality.get("error_type")
    }
```

---

## 3. 业务层实现

### 3.1 QueryRefiner（业务逻辑重试）

```python
def query_refiner_node(state: CRAGState) -> CRAGState:
    """查询修正节点（业务层）"""
    # 检查重试次数（业务逻辑）
    if state["retry_count"] >= 2:
        # 不再修正，让条件边路由到Fallback
        return state

    # 构建refinement prompt
    messages = [
        SystemMessage(content=REFINER_PROMPT),
        HumanMessage(content=f"""
        原查询: {state['last_rag_query']}
        错误类型: {state['error_type']}
        已尝试查询: {state['tried_queries']}
        用户特征: {state['user_features']}

        请生成修正后的查询。
        """)
    ]

    # 调用LLM（有技术层重试保护）
    refined_query = _call_llm_with_retry(messages)

    return {
        **state,
        "refined_query": refined_query,
        "retry_count": state["retry_count"] + 1,
        "tried_queries": state["tried_queries"] + [refined_query]
    }
```

### 3.2 Fallback节点（两种策略）

#### 策略A：同模型 + 更强Prompt（推荐）

```python
def fallback_node(state: CRAGState) -> CRAGState:
    """Fallback节点 - 更强Prompt策略"""
    fallback_prompt = f"""
你是一个旅游规划专家。前面的搜索质量评估结果为poor，
已尝试{state['retry_count']}次优化查询均未达到预期质量。

**当前情况：**
- 用户需求：{format_user_features(state['user_features'])}
- 搜索结果：{len(state['search_results'])}条POI
- 尝试过的查询：{state['tried_queries']}
- 质量问题：{state['error_type']}

**任务：**
请基于现有搜索结果生成有帮助的旅游建议。如果结果不完全匹配用户需求：
1. 明确说明可能存在的限制
2. 基于现有POI给出替代建议
3. 提供额外的旅游建议（如调整预算、改变旅行日期等）

请生成自然、友好、有帮助的回复。
"""

    messages = [
        SystemMessage(content=fallback_prompt),
        *state["messages"]
    ]

    # 调用LLM（有技术层重试）
    response = _call_llm_with_retry(messages)

    return {
        **state,
        "fallback_triggered": True,
        "final_response": response
    }
```

#### 策略B：切换到更强模型（可选）

```python
# 初始化Gemini（仅在需要时）
gemini = ChatOpenAI(
    model="gemini-1.5-pro",
    temperature=0.2
)

@llm_retry  # 同样需要技术层保护
def _call_gemini_with_retry(messages: list) -> str:
    """Gemini调用（带重试）"""
    response = gemini.invoke(messages)
    return response.content

def fallback_node_with_gemini(state: CRAGState) -> CRAGState:
    """Fallback节点 - 切换模型策略"""
    messages = [
        SystemMessage(content=FALLBACK_PROMPT),
        HumanMessage(content=format_fallback_context(state))
    ]

    # 显式调用Gemini
    response = _call_gemini_with_retry(messages)

    return {
        **state,
        "fallback_triggered": True,
        "final_response": response
    }
```

---

## 4. LangGraph集成

```python
from langgraph.graph import StateGraph

# 构建workflow
workflow = StateGraph(CRAGState)

# 添加节点（每个节点内部已有技术层重试）
workflow.add_node("collector", collector_node)
workflow.add_node("validator", validator_node)
workflow.add_node("search", search_node)
workflow.add_node("evaluator", evaluator_node)
workflow.add_node("refiner", query_refiner_node)
workflow.add_node("fallback", fallback_node)  # 或 fallback_node_with_gemini
workflow.add_node("generator", generator_node)

# 添加边（业务逻辑路由）
workflow.add_edge("collector", "validator")
workflow.add_conditional_edges(
    "validator",
    lambda s: "search" if s["feature_complete"] else "ask_user"
)
workflow.add_edge("search", "evaluator")

# 关键路由：基于质量评估
def route_after_evaluation(state: CRAGState) -> str:
    """业务逻辑：评估后的路由决策"""
    if state["result_quality"] == "good":
        return "generator"
    else:
        return "refiner"

workflow.add_conditional_edges("evaluator", route_after_evaluation)

# 关键路由：Refiner后的重试或Fallback
def route_after_refiner(state: CRAGState) -> str:
    """业务逻辑：重试或fallback决策"""
    if state["retry_count"] < 2:
        return "search"  # 继续重试
    else:
        return "fallback"  # 触发fallback

workflow.add_conditional_edges("refiner", route_after_refiner)

workflow.add_edge("fallback", "generator")
workflow.set_entry_point("collector")

# 编译
graph = workflow.compile()
```

---

## 5. 错误处理流程图

```
┌─────────────────────────────────────────────────────────┐
│                   API调用（任意节点）                      │
└────────────────────┬────────────────────────────────────┘
                     │
                     ├─ 成功 ─────────────────┐
                     │                        │
                     ├─ API失败（网络/超时）   │
                     │     ↓                  │
                     │   [tenacity重试]       │
                     │     ├─ 重试成功 ────────┤
                     │     └─ 3次失败 → 抛异常  │
                     │                        │
                     ▼                        ▼
              ┌──────────────────────────────────┐
              │       业务逻辑判断                │
              └────────┬─────────────────────────┘
                       │
                       ├─ Quality: Good → Generator
                       │
                       └─ Quality: Poor → Refiner
                              ↓
                         ┌─────────┐
                         │ Retry<2 │ → Search (重试)
                         └─────────┘
                              ↓
                         ┌─────────┐
                         │ Retry≥2 │ → Fallback
                         └─────────┘
```

---

## 6. 性能指标

### 成功场景
```
无API故障 + 质量good:
  Collector (1 LLM call) → Validator (0) → Search (0)
  → Evaluator (1 LLM call) → Generator (1 LLM call)
  = 3 LLM calls, ~600ms
```

### 重试1次场景
```
无API故障 + 质量poor + 重试1次成功:
  ... → Evaluator (1) → Refiner (1) → Search (0)
  → Evaluator (1) → Generator (1)
  = 5 LLM calls, ~1000ms
```

### Fallback场景
```
无API故障 + 质量poor + 重试2次失败:
  ... → Evaluator (1) → Refiner (1) → Search → Evaluator (1)
  → Refiner (1) → Fallback (1) → Generator (1)
  = 7 LLM calls, ~1400ms
```

### API故障场景（技术层重试）
```
API临时故障（第2次调用成功）:
  Collector调用失败 → tenacity重试（2s延迟）→ 成功
  额外延迟: +2s
  总延迟: ~800ms（正常） + 2000ms（重试延迟） = ~2800ms
```

---

## 7. 配置建议

### 开发环境
```python
# 更宽松的重试配置（方便调试）
@retry(
    stop=stop_after_attempt(2),  # 只重试1次
    wait=wait_fixed(1),           # 固定1秒等待
    reraise=True
)
```

### 生产环境
```python
# 标准配置（平衡可靠性和延迟）
@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    retry=retry_if_exception_type(RETRIABLE_EXCEPTIONS),
    reraise=True
)

# QueryRefiner业务重试
max_retry = 2  # 最多2次query修正

# Fallback策略
# 方案A（推荐）: 同模型 + 更强Prompt
# 方案B（可选）: 切换到Gemini（成本更高）
```

---

## 8. 监控指标

建议追踪以下指标：

```python
# 技术层
- api_retry_count: API调用重试次数
- api_failure_rate: API最终失败率
- avg_retry_latency: 重试导致的平均延迟

# 业务层
- query_refinement_rate: 触发QueryRefiner的比例
- refinement_success_rate: Refiner后质量提升的比例
- fallback_trigger_rate: 触发Fallback的比例
- avg_retry_before_fallback: 平均重试次数

# 端到端
- e2e_latency_p50/p95/p99: 端到端延迟分布
- llm_call_count_avg: 平均LLM调用次数
```

---

## Review Checklist
- [ ] 技术层和业务层职责是否清晰？
- [ ] tenacity配置是否合理？
- [ ] Fallback策略选择（Prompt vs Gemini）？
- [ ] 监控指标是否完善？
