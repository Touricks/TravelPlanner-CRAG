# search_results 字段未填充问题修复方案
> 创建时间: 2026-01-07
> 问题级别: 架构设计缺陷
> 影响范围: /test/search-crag 端点、Fallback Middleware

---

## 一、问题描述

### 1.1 现象

`/test/search-crag` 端点返回 `results: []`，但 `result_quality: "good"`：

```json
{
  "results": [],           // ← 空！
  "result_quality": "good", // ← 有值
  "retry_count": 0,
  "fallback_triggered": false
}
```

### 1.2 根本原因

`CRAGState.search_results` 字段**没有任何代码写入**：

```
search_pois 工具
    │
    │  hybrid_search() → list[POIResult]  ← 这里有数据
    │         ↓
    │  _format_results_for_llm(results)
    │         ↓
    └──→ return str  ← 返回字符串，POIResult 列表丢失！
              │
              ▼
    ToolMessage(content="Found 20 POIs:...")  ← 只有文本
              │
              ▼
    GradingMiddleware
        │
        └──→ _pending_grading = {
                "result_quality": "good",
                "last_rag_query": query,
                "error_type": None
             }
             ❌ 没有 search_results！
```

---

## 二、为什么测试没有发现问题

### 2.1 测试数据是手动构造的

```python
# tests/test_middleware.py:318-325
state: CRAGState = {
    "messages": [],
    "result_quality": "poor",
    "retry_count": 2,
    "fallback_triggered": False,
    "search_results": [],  # ← 手动设置，不是真实流程产生的
    "user_features": {"destination": "杭州"},
}
```

测试只验证**给定 state 后 Middleware 的行为**，不验证 **state 是如何产生的**。

### 2.2 测试覆盖盲区

| 测试类型 | 覆盖内容 | 缺失 |
|----------|----------|------|
| `test_middleware.py` | Middleware 触发条件、状态更新 | 不验证 search_results 来源 |
| `test_integration.py` | Graph 路由、节点流转 | 使用 mock，不执行真实搜索 |
| `test_agent_factory.py` | Agent 配置、Middleware 组合 | 不验证 invoke 返回值 |

### 2.3 端到端测试的 Mock 问题

```python
# tests/test_integration.py 中的测试
# 大部分使用 @patch 或 mock，不会真正执行 search_pois
# 所以不会发现 search_results 未填充的问题
```

### 2.4 缺失的测试场景

需要但没有的测试：
```python
def test_search_agent_populates_search_results():
    """验证 search_agent 执行后 state 包含 search_results"""
    agent = create_search_agent()
    state = {"messages": [HumanMessage(content="museums in NYC")]}
    result = agent.invoke(state)

    # 这个断言会失败！
    assert len(result.get("search_results", [])) > 0
```

---

## 三、修复方案

### 方案 A: 在 GradingMiddleware 中保存 search_results（推荐）

**修改文件**: `seekdb_agent/middleware/grading.py`

```python
# grading.py 修改

def wrap_tool_call(
    self,
    request: ToolCallRequest,
    handler: Callable[[ToolCallRequest], ToolMessage | Any],
) -> ToolMessage | Any:
    tool_name = request.tool_call.get("name", "")
    tool_args = request.tool_call.get("args", {})

    # 先执行工具
    result = handler(request)

    # 只评估 RAG 工具
    if tool_name == self.rag_tool_name and isinstance(result, ToolMessage):
        query = tool_args.get("query", "")
        doc_content = result.content

        # ===== 新增：解析搜索结果 =====
        search_results = self._parse_search_results(doc_content)

        try:
            grade_result = self.grader.invoke({...})
            is_relevant = grade_result.binary_score.lower() == "yes"

            self._pending_grading = {
                "last_rag_query": query,
                "result_quality": "good" if is_relevant else "poor",
                "error_type": None if is_relevant else "irrelevant",
                "search_results": search_results,  # ← 新增
            }
        except Exception:
            # 评估失败时仍保存搜索结果
            self._pending_grading = {
                "search_results": search_results,
            }

    return result

def _parse_search_results(self, content: str) -> list[dict]:
    """从 ToolMessage 内容解析 POI 列表（简化版）"""
    # 由于 search_pois 返回格式化文本，这里需要逆向解析
    # 或者采用方案 B/C 从源头保留结构化数据
    return []
```

**缺点**: 需要从格式化文本逆向解析 POI，复杂且容易出错。

---

### 方案 B: 修改 search_pois 工具，同时返回结构化数据（更优）

**修改文件**: `seekdb_agent/tools/search.py`

```python
# 方案 B: 使用 Tool 的 artifact 功能

from langchain_core.tools import ToolException

@tool(response_format="content_and_artifact")
def search_pois(query: str, search_mode: str = "balanced") -> tuple[str, list[dict]]:
    """搜索 POI 数据库

    Returns:
        tuple: (格式化文本供 LLM, 结构化 POI 列表供 state)
    """
    store = get_hybrid_store()
    results = hybrid_search(store=store, query=query, search_mode=search_mode, top_k=20)

    # 返回两份数据
    text_for_llm = _format_results_for_llm(results)
    structured_data = [poi.model_dump() for poi in results]

    return text_for_llm, structured_data
```

然后在 GradingMiddleware 中提取 artifact：
```python
# grading.py
if tool_name == self.rag_tool_name:
    if hasattr(result, "artifact"):
        self._pending_grading["search_results"] = result.artifact
```

---

### 方案 C: 使用全局/上下文变量暂存结果

**修改文件**: `seekdb_agent/tools/search.py` + `seekdb_agent/middleware/grading.py`

```python
# tools/search.py
import contextvars

# 上下文变量，线程安全
_last_search_results: contextvars.ContextVar[list] = contextvars.ContextVar(
    "last_search_results", default=[]
)

@tool
def search_pois(query: str, search_mode: str = "balanced") -> str:
    store = get_hybrid_store()
    results = hybrid_search(...)

    # 暂存结构化结果
    _last_search_results.set([poi.model_dump() for poi in results])

    return _format_results_for_llm(results)

def get_last_search_results() -> list:
    return _last_search_results.get()
```

```python
# grading.py
from seekdb_agent.tools.search import get_last_search_results

def wrap_tool_call(self, request, handler):
    result = handler(request)

    if tool_name == self.rag_tool_name:
        # 从上下文获取结构化结果
        search_results = get_last_search_results()
        self._pending_grading["search_results"] = search_results

    return result
```

---

## 四、推荐方案

### 推荐: 方案 C（上下文变量）

**理由**:
1. **改动最小**: 只需修改 tools/search.py 和 grading.py
2. **不改变工具签名**: search_pois 仍返回 str，不影响现有测试
3. **线程安全**: contextvars 是 Python 推荐的线程本地存储方案
4. **无需解析文本**: 直接保存 POIResult 对象

---

## 五、需要补充的测试

```python
# tests/test_search_results_flow.py (新文件)

def test_search_results_populated_after_tool_call():
    """验证工具调用后 search_results 被填充"""
    from seekdb_agent.tools.search import search_pois, get_last_search_results

    # 执行搜索
    result_text = search_pois.invoke({"query": "museums in NYC"})

    # 验证上下文变量被设置
    results = get_last_search_results()
    assert len(results) > 0
    assert "name" in results[0]


def test_grading_middleware_saves_search_results():
    """验证 GradingMiddleware 保存搜索结果到 state"""
    # 需要完整的 Agent 调用测试
    agent = create_search_agent(include_grading=True, include_refiner=False)
    state = {"messages": [HumanMessage(content="museums in NYC")]}

    result = agent.invoke(state)

    # 新增断言
    assert "search_results" in result
    assert len(result["search_results"]) > 0


def test_search_crag_endpoint_returns_results():
    """验证 /test/search-crag 返回实际搜索结果"""
    response = client.post("/test/search-crag", json={
        "query": "museums in NYC",
        "include_grading": True
    })

    data = response.json()
    assert len(data["results"]) > 0  # 现在会失败，修复后应该通过
```

---

## 六、实施计划

| 步骤 | 文件 | 改动 |
|------|------|------|
| 1 | `tools/search.py` | 添加 contextvars 暂存搜索结果 |
| 2 | `middleware/grading.py` | 在 wrap_tool_call 中获取并保存 search_results |
| 3 | `tests/test_search_results_flow.py` | 新增测试验证数据流 |
| 4 | 运行 `make check` | 确保所有测试通过 |

---

**文档版本**: v1.0
**创建时间**: 2026-01-07
