# Middleware组合方式与测试便利性分析
> 日期: 2026-01-03
> 问题: 3个middleware装在一个create_agent里，方便测试吗？

---

## 当前设计（全部打包）

```python
def search_agent_node(state):
    agent = create_agent(
        tools=[search_pois],
        middleware=[
            DocumentGradingMiddleware(grader),      # 评估
            QueryRefinerMiddleware(llm),             # 修正
            FallbackMiddleware(gemini),              # 兜底
        ],
    )
    return agent.invoke(state)
```

---

## 测试便利性分析

### ✅ 优点

**1. 单元测试Middleware本身（可以独立测试）**
```python
# 测试DocumentGradingMiddleware
def test_grading_middleware():
    grader = create_grader(llm)
    middleware = DocumentGradingMiddleware(grader)

    # 模拟request和handler
    request = ToolCallRequest(...)
    handler = lambda r: ToolMessage(content="mock results")

    result = middleware.wrap_tool_call(request, handler)

    # 验证grading逻辑
    assert middleware._pending_grading["result_quality"] == "good"
```

**2. 端到端测试（黑盒测试）**
```python
def test_search_agent_e2e():
    state = {"messages": [...], "user_features": {...}}
    result = search_agent_node(state)

    # 验证最终结果
    assert result["final_response"] != ""
```

### ❌ 缺点（测试隔离困难）

**问题1: 无法单独测试某个middleware的效果**

```python
# ❌ 想测试：只有grading，不要refiner和fallback
# 当前设计做不到！因为3个middleware都绑在一起

def test_only_grading():
    # 无法创建只有grading的agent
    # 必须包含全部3个middleware
    pass
```

**问题2: Benchmark测试需求冲突**

回顾我们的Testing API设计（`crag_service_interface_20260103.md`）：

| Endpoint | 需要的功能 | 当前设计能实现吗 |
|----------|-----------|-----------------|
| `/test/evaluate` | 只评估质量，不修正 | ❌ 会触发refiner |
| `/test/refine` | 只修正查询，不fallback | ❌ 会触发fallback |
| `/test/search-crag` | search+评估，无重试 | ❌ 会自动重试 |

**问题3: 调试困难**

```python
# 调试场景：Fallback总是被触发，想知道是grading还是refiner的问题
# 当前设计：必须同时调试3个middleware，难以定位问题
```

---

## 改进方案对比

### 方案A：保持打包（当前设计）

**代码：**
```python
# 只有一种agent配置
def search_agent_node(state):
    agent = create_agent(..., middleware=[grading, refiner, fallback])
    return agent.invoke(state)
```

**测试策略：**
- ✅ Middleware单元测试（独立测试每个middleware类）
- ❌ 无法隔离测试middleware组合效果
- ❌ Testing API难以实现

---

### 方案B：工厂模式（推荐）

**代码：**
```python
def create_search_agent(
    include_grading: bool = True,
    include_refiner: bool = True,
    include_fallback: bool = True,
    max_retry: int = 2
):
    """工厂函数：根据需求组合middleware"""
    middleware = []

    if include_grading:
        middleware.append(DocumentGradingMiddleware(grader))
    if include_refiner:
        middleware.append(QueryRefinerMiddleware(llm, max_retry))
    if include_fallback:
        middleware.append(FallbackMiddleware(gemini))

    return create_agent(
        model=llm,
        tools=[search_pois],
        middleware=middleware,
        state_schema=CRAGState,
    )

# 生产环境：全功能
def search_agent_node(state):
    agent = create_search_agent()  # 默认全部启用
    return agent.invoke(state)

# Testing API：灵活组合
@app.post("/api/v1/test/evaluate")
async def test_evaluate(req: EvaluateRequest):
    # 只启用grading，不要refiner和fallback
    agent = create_search_agent(
        include_grading=True,
        include_refiner=False,
        include_fallback=False
    )
    result = agent.invoke(...)
    return result

@app.post("/api/v1/test/refine")
async def test_refine(req: RefineRequest):
    # 只启用refiner
    agent = create_search_agent(
        include_grading=False,
        include_refiner=True,
        include_fallback=False
    )
    result = agent.invoke(...)
    return result

@app.post("/api/v1/test/search-crag")
async def test_search_crag(req: SearchCRAGRequest):
    # 启用grading，但max_retry=0（无重试）
    agent = create_search_agent(
        include_grading=True,
        include_refiner=False,  # 不重试
        include_fallback=False,
        max_retry=0
    )
    result = agent.invoke(...)
    return result
```

**优势：**
- ✅ 生产环境：全功能（默认参数）
- ✅ 测试环境：灵活组合
- ✅ 满足Benchmark所有需求
- ✅ 调试容易（可逐个启用middleware定位问题）

---

### 方案C：多个Agent节点

**代码：**
```python
# 为不同场景创建不同的agent节点
def search_with_grading_node(state):
    agent = create_agent(..., middleware=[DocumentGradingMiddleware(grader)])
    return agent.invoke(state)

def search_with_refiner_node(state):
    agent = create_agent(..., middleware=[
        DocumentGradingMiddleware(grader),
        QueryRefinerMiddleware(llm),
    ])
    return agent.invoke(state)

def search_full_node(state):
    agent = create_agent(..., middleware=[grading, refiner, fallback])
    return agent.invoke(state)
```

**缺点：**
- ❌ 代码重复（多个相似的节点函数）
- ❌ 维护成本高
- ⚠️ 比方案B更啰嗦

---

## 详细对比表

| 维度 | 方案A（打包） | 方案B（工厂） | 方案C（多节点） |
|------|--------------|--------------|----------------|
| **生产代码简洁性** | ⭐⭐⭐ 最简洁 | ⭐⭐ 较简洁 | ⭐ 重复代码多 |
| **测试隔离性** | ❌ 无法隔离 | ✅ 完全可控 | ✅ 可控 |
| **Testing API支持** | ❌ 难以实现 | ✅ 完美支持 | ✅ 支持但啰嗦 |
| **调试便利性** | ❌ 困难 | ✅ 容易 | ⭐⭐ 较容易 |
| **代码维护性** | ⭐⭐⭐ 好 | ⭐⭐⭐ 好 | ⭐ 差（重复） |
| **性能开销** | ✅ 无额外开销 | ✅ 工厂调用可忽略 | ✅ 无额外开销 |

---

## 推荐方案：方案B（工厂模式）

### 实现示例

**文件：** `seekdb_agent/agents/search_agent.py`

```python
from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
from seekdb_agent.middleware.grading import DocumentGradingMiddleware
from seekdb_agent.middleware.refiner import QueryRefinerMiddleware
from seekdb_agent.middleware.fallback import FallbackMiddleware
from seekdb_agent.tools.search import search_pois
from seekdb_agent.state import CRAGState
from seekdb_agent.config import get_settings

settings = get_settings()

# 全局LLM实例
_llm = None
_grader = None
_gemini = None

def get_llm():
    global _llm
    if _llm is None:
        _llm = ChatOpenAI(model=settings.qwen_model, ...)
    return _llm

def get_grader():
    global _grader
    if _grader is None:
        from seekdb_agent.prompts.evaluator import create_grader
        _grader = create_grader(get_llm())
    return _grader

def get_gemini():
    global _gemini
    if _gemini is None:
        _gemini = ChatOpenAI(model="gemini-1.5-pro", ...)
    return _gemini

def create_search_agent(
    include_grading: bool = True,
    include_refiner: bool = True,
    include_fallback: bool = True,
    max_retry: int = 2,
    state_schema = CRAGState,
):
    """
    创建搜索代理（可配置middleware组合）

    Args:
        include_grading: 是否启用质量评估
        include_refiner: 是否启用查询修正
        include_fallback: 是否启用fallback
        max_retry: 最大重试次数（refiner相关）
        state_schema: State schema

    Returns:
        配置好的Agent实例

    Examples:
        # 生产环境：全功能
        agent = create_search_agent()

        # 测试：只评估质量
        agent = create_search_agent(
            include_grading=True,
            include_refiner=False,
            include_fallback=False
        )

        # 测试：评估但不重试
        agent = create_search_agent(
            include_grading=True,
            include_refiner=False,
            max_retry=0
        )
    """
    middleware = []

    if include_grading:
        middleware.append(
            DocumentGradingMiddleware(
                grader=get_grader(),
                rag_tool_name="search_pois"
            )
        )

    if include_refiner:
        middleware.append(
            QueryRefinerMiddleware(
                refiner_llm=get_llm(),
                max_retry=max_retry
            )
        )

    if include_fallback:
        middleware.append(
            FallbackMiddleware(
                fallback_llm=get_gemini()
            )
        )

    return create_agent(
        model=get_llm(),
        tools=[search_pois],
        middleware=middleware,
        state_schema=state_schema,
        system_prompt="You are a travel recommendation assistant...",
    )
```

### 使用示例

**生产环境（LangGraph节点）：**
```python
from seekdb_agent.agents.search_agent import create_search_agent

def search_agent_node(state: CRAGState) -> CRAGState:
    """搜索代理节点（全功能）"""
    agent = create_search_agent()  # 默认全部启用
    result = agent.invoke(state)
    return {**state, **result}
```

**Testing API：**
```python
from seekdb_agent.agents.search_agent import create_search_agent

@app.post("/api/v1/test/evaluate")
async def test_evaluate(req: EvaluateRequest):
    """测试质量评估（只启用grading）"""
    agent = create_search_agent(
        include_grading=True,
        include_refiner=False,
        include_fallback=False
    )

    state = {
        "query": req.query,
        "search_results": req.search_results,
        "user_features": req.user_features,
    }

    result = agent.invoke(state)

    return EvaluateResponse(
        quality=result["result_quality"],
        error_type=result.get("error_type"),
        ...
    )

@app.post("/api/v1/test/refine")
async def test_refine(req: RefineRequest):
    """测试查询修正（只启用refiner，不要fallback）"""
    agent = create_search_agent(
        include_grading=True,   # 需要先评估才知道要不要refine
        include_refiner=True,
        include_fallback=False,  # 不要fallback
        max_retry=1              # 只修正一次
    )

    result = agent.invoke(...)
    return RefineResponse(...)

@app.post("/api/v1/test/search-crag")
async def test_search_crag(req: SearchCRAGRequest):
    """测试CRAG（search+评估，无重试）"""
    agent = create_search_agent(
        include_grading=True,
        include_refiner=False,   # 不重试
        include_fallback=False,
        max_retry=0
    )

    result = agent.invoke(...)
    return SearchCRAGResponse(...)
```

**单元测试：**
```python
def test_grading_only():
    """测试：只有grading时的行为"""
    agent = create_search_agent(
        include_grading=True,
        include_refiner=False,
        include_fallback=False
    )

    state = {...}
    result = agent.invoke(state)

    # 验证：有quality评估，但不会重试
    assert "result_quality" in result
    assert result["retry_count"] == 0

def test_grading_plus_refiner():
    """测试：grading + refiner，无fallback"""
    agent = create_search_agent(
        include_grading=True,
        include_refiner=True,
        include_fallback=False,
        max_retry=2
    )

    state = {...}
    result = agent.invoke(state)

    # 验证：可以重试，但不会触发fallback
    assert result["retry_count"] <= 2
    assert result["fallback_triggered"] == False
```

---

## 对实施路线图的影响

### 更新建议

**文件：** `implementation_roadmap_20260103.md`

需要在Section 1.5添加工厂函数：

```python
# 添加到graph.py之前
from seekdb_agent.agents.search_agent import create_search_agent

# LangGraph节点使用默认配置
def search_agent_node(state: CRAGState) -> CRAGState:
    agent = create_search_agent()  # 全功能
    return agent.invoke(state)
```

**文件：** `seekdb_agent/` 目录结构更新

```diff
seekdb_agent/
├── middleware/          # Middleware定义
│   ├── grading.py
│   ├── refiner.py
│   └── fallback.py
+├── agents/              # NEW: Agent工厂
+│   └── search_agent.py  # create_search_agent工厂函数
├── tools/               # NEW: Tool定义
│   └── search.py        # search_pois工具
```

---

## 总结

### 问题回答

**问：3个middleware装在一个create_agent里，方便测试吗？**

**答：不方便！** 原因：
1. ❌ 无法隔离测试单个middleware效果
2. ❌ Testing API无法实现（需要灵活组合）
3. ❌ 调试困难（问题定位需要逐个排查）

### 解决方案

**推荐：工厂模式（方案B）**

**优势：**
- ✅ 生产环境简洁（默认全功能）
- ✅ 测试灵活（按需组合middleware）
- ✅ 满足Benchmark所有测试需求
- ✅ 调试容易（逐个启用定位问题）

**实现要点：**
```python
def create_search_agent(
    include_grading=True,
    include_refiner=True,
    include_fallback=True,
    max_retry=2
):
    middleware = []
    if include_grading: middleware.append(...)
    if include_refiner: middleware.append(...)
    if include_fallback: middleware.append(...)
    return create_agent(..., middleware=middleware)
```

**下一步：**
- [ ] 创建 `seekdb_agent/agents/search_agent.py`（工厂函数）
- [ ] 更新 `graph.py` 使用工厂函数
- [ ] 更新 Testing API 使用灵活配置
- [ ] 更新 `implementation_roadmap` 反映这个设计

---

**是否需要我更新roadmap和sprint_plan以反映工厂模式设计？**
