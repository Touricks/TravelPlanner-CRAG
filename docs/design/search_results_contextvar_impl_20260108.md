# search_results 字段填充实现方案
> 创建时间: 2026-01-08
> 基于: search_results_fix_proposal.md 方案 C
> 状态: 待审阅

---

## 一、目标

解决 `/test/search-crag` 端点返回 `results: []` 但 `result_quality: "good"` 的问题。

**核心改动**：使用 `contextvars` 将 `search_pois` 产生的结构化数据传递到 `CRAGState.search_results`。

---

## 二、改动文件清单

| 文件 | 改动类型 | 说明 |
|------|----------|------|
| `seekdb_agent/tools/search.py` | 修改 | 添加 contextvars 暂存机制 |
| `seekdb_agent/middleware/grading.py` | 修改 | 从 contextvar 读取并写入 state |
| `tests/test_search_results_flow.py` | 新增 | 验证数据流完整性 |

---

## 三、具体实现

### 3.1 tools/search.py 改动

```python
# 新增导入
import contextvars
from typing import List, Dict, Any

# 新增：上下文变量（线程安全）
_last_search_results: contextvars.ContextVar[List[Dict[str, Any]]] = contextvars.ContextVar(
    "last_search_results", default=[]
)

def get_last_search_results() -> List[Dict[str, Any]]:
    """获取最近一次搜索的结构化结果"""
    return _last_search_results.get()

def clear_last_search_results() -> None:
    """清空暂存结果（可选，用于测试隔离）"""
    _last_search_results.set([])
```

```python
# 修改 search_pois 函数
@tool
def search_pois(query: str, search_mode: str = "balanced") -> str:
    """搜索 POI 数据库..."""
    store = get_hybrid_store()
    results = hybrid_search(store=store, query=query, search_mode=search_mode, top_k=20)

    # ===== 新增：暂存结构化结果 =====
    _last_search_results.set([poi.model_dump() for poi in results])

    return _format_results_for_llm(results)
```

### 3.2 middleware/grading.py 改动

```python
# 新增导入
from seekdb_agent.tools.search import get_last_search_results

# 修改 wrap_tool_call 方法
def wrap_tool_call(
    self,
    request: ToolCallRequest,
    handler: Callable[[ToolCallRequest], ToolMessage | Any],
) -> ToolMessage | Any:
    tool_name = request.tool_call.get("name", "")
    tool_args = request.tool_call.get("args", {})

    result = handler(request)

    if tool_name == self.rag_tool_name and isinstance(result, ToolMessage):
        query = tool_args.get("query", "")
        doc_content = result.content

        # ===== 新增：获取结构化搜索结果 =====
        search_results = get_last_search_results()

        try:
            grade_result = self.grader.invoke({
                "question": query,
                "document": doc_content[:2000],
            })

            if grade_result is None or not hasattr(grade_result, "binary_score"):
                # 评估失败时仍保存搜索结果
                self._pending_grading = {"search_results": search_results}
                return result

            is_relevant = grade_result.binary_score.lower() == "yes"

            self._pending_grading = {
                "last_rag_query": query,
                "result_quality": "good" if is_relevant else "poor",
                "error_type": None if is_relevant else "irrelevant",
                "search_results": search_results,  # ← 新增
            }

        except Exception:
            # 评估失败时仍保存搜索结果
            self._pending_grading = {"search_results": search_results}

    return result
```

---

## 四、数据流验证

修复后的数据流：

```
search_pois()
    │
    ├─→ hybrid_search() → List[POIResult]
    │         │
    │         ├─→ _last_search_results.set([...])  ← 暂存
    │         │
    │         └─→ _format_results_for_llm() → str
    │
    └─→ return str (ToolMessage.content)

GradingMiddleware.wrap_tool_call()
    │
    ├─→ handler(request) → ToolMessage
    │
    ├─→ get_last_search_results() → List[dict]  ← 读取
    │
    ├─→ grader.invoke() → GradeDocuments
    │
    └─→ _pending_grading = {
            "result_quality": "good",
            "search_results": [...],  ← 新增
        }

GradingMiddleware.before_model()
    │
    └─→ return _pending_grading → CRAGState 更新
```

---

## 五、测试用例

### 5.1 单元测试：contextvar 暂存

```python
def test_search_pois_stores_results_in_contextvar():
    """验证 search_pois 执行后 contextvar 被设置"""
    from seekdb_agent.tools.search import search_pois, get_last_search_results, clear_last_search_results

    clear_last_search_results()
    search_pois.invoke({"query": "museums in NYC"})

    results = get_last_search_results()
    assert len(results) > 0
    assert "name" in results[0]
```

### 5.2 集成测试：Middleware 写入 state

```python
def test_grading_middleware_saves_search_results():
    """验证 GradingMiddleware 将搜索结果写入 state"""
    agent = create_search_agent(include_grading=True)
    state = {"messages": [HumanMessage(content="museums in NYC")]}

    result = agent.invoke(state)

    assert "search_results" in result
    assert len(result["search_results"]) > 0
```

### 5.3 端到端测试：API 返回

```python
def test_search_crag_endpoint_returns_results():
    """验证 /test/search-crag 返回实际搜索结果"""
    response = client.post("/test/search-crag", json={
        "query": "museums in NYC",
        "include_grading": True
    })

    data = response.json()
    assert len(data["results"]) > 0
    assert data["result_quality"] in ["good", "poor"]
```

---

## 六、风险评估

| 风险 | 等级 | 缓解措施 |
|------|------|----------|
| contextvars 在异步环境下的行为 | 低 | Python 3.7+ 原生支持异步上下文 |
| 并发请求导致数据覆盖 | 低 | contextvars 是线程/协程隔离的 |
| 现有测试失败 | 中 | `make check` 验证 |

---

## 七、实施步骤

1. 修改 `tools/search.py` - 添加 contextvars
2. 修改 `middleware/grading.py` - 读取并写入 state
3. 新增 `tests/test_search_results_flow.py`
4. 运行 `make check` 验证

---

**文档版本**: v1.0
**行数统计**: ~150 行