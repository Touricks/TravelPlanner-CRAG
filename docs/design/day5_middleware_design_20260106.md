# Day 5 设计文档：Middleware + 工厂函数
> 创建时间: 2026-01-06
> 状态: 待审阅

---

## 1. 目标

实现 LangChain v1 Middleware 架构，支持灵活组合的 CRAG 搜索代理。

**输出物:**
- `seekdb_agent/middleware/grading.py` - 质量评估
- `seekdb_agent/middleware/refiner.py` - 查询修正
- `seekdb_agent/middleware/fallback.py` - 兜底处理
- `seekdb_agent/tools/search.py` - search_pois 工具
- `seekdb_agent/agents/search_agent.py` - 工厂函数
- `seekdb_agent/nodes/generator.py` - 响应生成节点

---

## 2. 架构设计

### 2.1 Middleware 职责分离

| Middleware | Hook | 职责 |
|------------|------|------|
| **DocumentGradingMiddleware** | `wrap_tool_call` + `before_model` | 评估搜索结果质量 |
| **QueryRefinerMiddleware** | `before_model` | 检测 poor 质量，修正查询 |
| **FallbackMiddleware** | `before_model` | 重试耗尽时触发降级 |

### 2.2 执行流程

```
User Query → search_pois (Tool)
         ↓
   GradingMiddleware.wrap_tool_call → 评估结果
         ↓
   GradingMiddleware.before_model → 应用评估到 state
         ↓
   RefinerMiddleware.before_model → 如果 poor，修正查询
         ↓
   FallbackMiddleware.before_model → 如果重试耗尽，触发 fallback
         ↓
   Final Response
```

---

## 3. 核心代码设计

### 3.1 DocumentGradingMiddleware

```python
class DocumentGradingMiddleware(AgentMiddleware[CRAGState]):
    """评估 RAG 搜索结果质量"""

    def __init__(self, grader, rag_tool_name: str = "search_pois"):
        self.grader = grader
        self.rag_tool_name = rag_tool_name
        self._pending_grading: dict | None = None

    def before_model(self, state: CRAGState, runtime: Runtime) -> dict | None:
        """应用 pending 的评估结果"""
        if self._pending_grading:
            updates = self._pending_grading
            self._pending_grading = None
            return updates
        return None

    def wrap_tool_call(self, request: ToolCallRequest, handler) -> ToolMessage:
        """拦截工具调用，评估结果"""
        result = handler(request)

        if request.tool_call.get("name") == self.rag_tool_name:
            query = request.tool_call.get("args", {}).get("query", "")
            grade = self.grader.invoke({"question": query, "document": result.content})

            self._pending_grading = {
                "last_rag_query": query,
                "result_quality": "good" if grade.binary_score == "yes" else "poor",
                "error_type": None if grade.binary_score == "yes" else "irrelevant",
            }
        return result
```

### 3.2 QueryRefinerMiddleware

```python
class QueryRefinerMiddleware(AgentMiddleware[CRAGState]):
    """查询修正"""

    def __init__(self, refiner_llm, max_retry: int = 2):
        self.refiner_llm = refiner_llm
        self.max_retry = max_retry

    def before_model(self, state: CRAGState, runtime: Runtime) -> dict | None:
        quality = state.get("result_quality")
        retry_count = state.get("retry_count", 0)

        if quality == "poor" and retry_count < self.max_retry:
            refined = self._refine_query(state)
            return {
                "refined_query": refined,
                "retry_count": retry_count + 1,
                "tried_queries": state.get("tried_queries", []) + [refined],
            }
        return None
```

### 3.3 FallbackMiddleware

```python
class FallbackMiddleware(AgentMiddleware[CRAGState]):
    """重试耗尽后的降级处理"""

    def __init__(self, fallback_llm):
        self.fallback_llm = fallback_llm

    def before_model(self, state: CRAGState, runtime: Runtime) -> dict | None:
        quality = state.get("result_quality")
        retry_count = state.get("retry_count", 0)
        fallback_triggered = state.get("fallback_triggered", False)

        if quality == "poor" and retry_count >= 2 and not fallback_triggered:
            response = self._generate_fallback_response(state)
            return {"fallback_triggered": True, "final_response": response}
        return None
```

### 3.4 search_pois 工具

```python
@tool
def search_pois(query: str, search_mode: str = "balanced") -> str:
    """搜索 POI 数据库（Hybrid Search）

    Args:
        query: 搜索查询
        search_mode: balanced/semantic/keyword/exact
    """
    store = get_hybrid_store()
    results = hybrid_search(store, query, search_mode=search_mode)
    return format_results(results)
```

### 3.5 工厂函数 (关键)

```python
def create_search_agent(
    include_grading: bool = True,
    include_refiner: bool = True,
    include_fallback: bool = True,
    max_retry: int = 2,
) -> Agent:
    """创建可配置的搜索代理

    生产环境: agent = create_search_agent()  # 全功能
    测试环境: agent = create_search_agent(include_refiner=False)  # 按需组合
    """
    middleware = []

    if include_grading:
        middleware.append(DocumentGradingMiddleware(get_grader()))
    if include_refiner:
        middleware.append(QueryRefinerMiddleware(get_llm(), max_retry))
    if include_fallback:
        middleware.append(FallbackMiddleware(get_fallback_llm()))

    return create_agent(
        model=get_llm(),
        tools=[search_pois],
        middleware=middleware,
        state_schema=CRAGState,
    )
```

---

## 4. Generator 节点

```python
def generator_node(state: CRAGState) -> dict:
    """生成最终响应"""
    if state.get("final_response"):
        return {}  # 已有响应（fallback 生成）

    llm = get_llm()
    prompt = GENERATOR_PROMPT.format(
        user_features=state.get("user_features", {}),
        search_results=state.get("search_results", []),
    )
    response = llm.invoke(prompt)
    return {"final_response": response.content}
```

---

## 5. 文件结构

```
seekdb_agent/
├── middleware/
│   ├── __init__.py
│   ├── grading.py      # DocumentGradingMiddleware
│   ├── refiner.py      # QueryRefinerMiddleware
│   └── fallback.py     # FallbackMiddleware
├── tools/
│   ├── __init__.py
│   └── search.py       # search_pois 工具
├── agents/
│   ├── __init__.py
│   └── search_agent.py # create_search_agent 工厂
└── nodes/
    └── generator.py    # generator_node
```

---

## 6. 测试策略

### 6.1 Middleware 单元测试
```python
def test_grading_middleware_marks_good():
    middleware = DocumentGradingMiddleware(mock_grader)
    # 测试 wrap_tool_call 和 before_model 配合

def test_refiner_triggers_on_poor_quality():
    middleware = QueryRefinerMiddleware(mock_llm, max_retry=2)
    state = {"result_quality": "poor", "retry_count": 0}
    # 验证返回 refined_query
```

### 6.2 工厂函数测试
```python
def test_factory_grading_only():
    agent = create_search_agent(include_refiner=False, include_fallback=False)
    # 验证只有 grading middleware

def test_factory_full_stack():
    agent = create_search_agent()  # 默认全功能
    # 验证所有 middleware 都启用
```

---

## 7. 依赖关系

**新增依赖:**
- `langchain.agents.middleware.AgentMiddleware`
- `langchain.tools.tool_node.ToolCallRequest`
- `pydantic.BaseModel` (用于 Grader schema)

**现有依赖:**
- `seekdb_agent.db.search.hybrid_search`
- `seekdb_agent.prompts.evaluator.EVALUATOR_PROMPT`
- `seekdb_agent.prompts.refiner.REFINER_PROMPT`
- `seekdb_agent.state.CRAGState`

---

## 8. 实施顺序

1. ✅ 创建 `middleware/__init__.py`
2. ✅ 实现 `middleware/grading.py`
3. ✅ 实现 `middleware/refiner.py`
4. ✅ 实现 `middleware/fallback.py`
5. ✅ 创建 `tools/search.py`
6. ✅ 创建 `agents/search_agent.py`
7. ✅ 创建 `nodes/generator.py`
8. ✅ 编写单元测试
9. ✅ 运行 `make check`

---

**待审阅:** 请确认以上设计后再开始编码。
