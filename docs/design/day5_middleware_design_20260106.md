# Day 5 设计文档：Middleware + 工厂函数
> 创建时间: 2026-01-06 | 状态: 待审阅

---

## 1. 目标与输出物

| 文件 | 职责 |
|------|------|
| `middleware/grading.py` | 质量评估 |
| `middleware/refiner.py` | 查询修正 |
| `middleware/fallback.py` | **Gemini 联网搜索兜底** |
| `tools/search.py` | **包装 db/search.py 为 @tool** |
| `agents/search_agent.py` | 工厂函数 |
| `nodes/generator.py` | 响应生成 |

---

## 2. 关键设计决策

**Q1: tools/search.py vs db/search.py?**
- `db/search.py`: `hybrid_search()` 核心逻辑（Day 3 已完成）
- `tools/search.py`: 包装为 `@tool search_pois()`，使 Agent 可调用

**Q2: Fallback 如何实现?**
- 使用 **Google Gemini**（联网搜索能力）
- 将**已搜索 POI 作为 context** 传入 system prompt
- Gemini 利用: a) 现有 POI; b) 联网补充

---

## 3. 执行流程

```
search_pois (@tool) → GradingMiddleware → RefinerMiddleware → FallbackMiddleware
                              ↓                   ↓                    ↓
                       评估质量         poor→修正查询      重试耗尽→Gemini+POI
```

---

## 4. 核心代码

### 4.1 search_pois（包装 db/search.py）

```python
from langchain.tools import tool
from seekdb_agent.db.connection import get_hybrid_store
from seekdb_agent.db.search import hybrid_search

@tool
def search_pois(query: str, search_mode: str = "balanced") -> str:
    """搜索 POI (Hybrid Search: Vector + Sparse + Fulltext)"""
    store = get_hybrid_store()
    results = hybrid_search(store, query, search_mode=search_mode, top_k=20)
    return _format_results_for_llm(results)
```

### 4.2 DocumentGradingMiddleware

```python
class DocumentGradingMiddleware(AgentMiddleware[CRAGState]):
    def __init__(self, grader, rag_tool_name: str = "search_pois"):
        self.grader = grader
        self.rag_tool_name = rag_tool_name
        self._pending_grading: dict | None = None

    def wrap_tool_call(self, request, handler) -> ToolMessage:
        result = handler(request)
        if request.tool_call.get("name") == self.rag_tool_name:
            grade = self.grader.invoke(...)
            self._pending_grading = {"result_quality": "good" if grade.binary_score == "yes" else "poor"}
        return result

    def before_model(self, state, runtime) -> dict | None:
        if self._pending_grading:
            updates = self._pending_grading
            self._pending_grading = None
            return updates
        return None
```

### 4.3 QueryRefinerMiddleware

```python
class QueryRefinerMiddleware(AgentMiddleware[CRAGState]):
    def __init__(self, refiner_llm, max_retry: int = 2):
        self.refiner_llm = refiner_llm
        self.max_retry = max_retry

    def before_model(self, state, runtime) -> dict | None:
        if state.get("result_quality") == "poor" and state.get("retry_count", 0) < self.max_retry:
            refined = self._refine_query(state)
            return {"refined_query": refined, "retry_count": state.get("retry_count", 0) + 1}
        return None
```

### 4.4 FallbackMiddleware（Gemini 联网）

```python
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
4. 考虑用户的预算和交通偏好"""

class FallbackMiddleware(AgentMiddleware[CRAGState]):
    def __init__(self, fallback_llm=None):
        self.fallback_llm = fallback_llm or ChatGoogleGenerativeAI(model="gemini-1.5-flash")

    def before_model(self, state, runtime) -> dict | None:
        if (state.get("result_quality") == "poor" and
            state.get("retry_count", 0) >= 2 and
            not state.get("fallback_triggered")):
            response = self._generate_with_gemini(state)
            return {"fallback_triggered": True, "final_response": response}
        return None

    def _generate_with_gemini(self, state) -> str:
        pois = state.get("search_results", [])
        existing_pois = "\n".join([f"- {p.name} ({p.city}): {p.primary_category}" for p in pois[:10]])
        uf = state.get("user_features", {})

        prompt = FALLBACK_PROMPT.format(
            existing_pois=existing_pois or "无",
            destination=uf.get("destination", "未知"),
            travel_days=uf.get("travel_days", "未指定"),
            interests=", ".join(uf.get("interests", [])) or "未指定",
            budget_meal=uf.get("budget_meal", "未指定"),
            transportation=uf.get("transportation", "未指定"),
            pois_per_day=uf.get("pois_per_day", "未指定"),
            must_visit=", ".join(uf.get("must_visit", [])) or "无",
            dietary_options=", ".join(uf.get("dietary_options", [])) or "无",
        )
        return self.fallback_llm.invoke(prompt).content
```

### 4.5 工厂函数

```python
def create_search_agent(
    include_grading: bool = True,
    include_refiner: bool = True,
    include_fallback: bool = True,
    max_retry: int = 2,
) -> Agent:
    """生产: create_search_agent() | 测试: create_search_agent(include_refiner=False)"""
    middleware = []
    if include_grading: middleware.append(DocumentGradingMiddleware(get_grader()))
    if include_refiner: middleware.append(QueryRefinerMiddleware(get_llm(), max_retry))
    if include_fallback: middleware.append(FallbackMiddleware())
    return create_agent(model=get_llm(), tools=[search_pois], middleware=middleware)
```

---

## 5. 依赖

**新增:** `langchain-google-genai` (Gemini)

**现有:** `seekdb_agent.db.search.hybrid_search`, `seekdb_agent.prompts.*`

---

## 6. 实施顺序

1. `middleware/__init__.py` + `grading.py`
2. `middleware/refiner.py`
3. `middleware/fallback.py`
4. `tools/search.py`
5. `agents/search_agent.py`
6. `nodes/generator.py`
7. 单元测试 + `make check`

---

**待审阅:** 请确认后开始编码。
