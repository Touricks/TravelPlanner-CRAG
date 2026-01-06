# CRAG Agent 框架选型对比分析
> Timestamp: 2026-01-03
> Status: Draft - 待审阅

## 1. 方案对比

### 方案A：Subagent 模式（不推荐）
```python
# 为每个节点创建独立Agent
collector_agent = create_agent(model, tools=[], system_prompt="...")
validator_agent = create_agent(model, tools=[], system_prompt="...")
search_agent = create_agent(model, tools=[seekdb_search], system_prompt="...")
# ... 7个独立agents

main_agent = create_agent(
    model,
    tools=[collector_agent, validator_agent, search_agent, ...]
)
```

**复杂度分析：**
- **Model Calls**: 15-20+ calls per request（远超benchmark 5s目标）
- **实现复杂度**: ⭐⭐⭐⭐⭐ 极高
  - 主Agent需要复杂的tool routing逻辑
  - 状态在7个Agent之间传递需要序列化/反序列化
  - 错误处理需要跨Agent传播
- **维护成本**: ⭐⭐⭐⭐⭐ 极高
  - 每个Agent独立配置（model, prompt, tools）
  - CRAGState schema变更需同步7个Agent
- **性能**: ⭐ 差
  - 无法并行（严格顺序流程）
  - 每个subagent invocation都是独立的LLM调用

**适用场景（根据langchain文档）：**
- ✅ 分布式团队开发
- ✅ 需要并行执行的多领域任务
- ❌ **不适合严格顺序的状态机工作流**

---

### 方案B：LangGraph Custom Workflow（推荐）
```python
from langgraph.graph import StateGraph
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(model="qwen-plus")

# 每个节点是一个函数，而非完整Agent
def collector_node(state: CRAGState) -> CRAGState:
    """特征提取节点"""
    messages = state["messages"]

    # 使用LLM提取特征（单次调用）
    response = llm.invoke([
        SystemMessage(content=COLLECTOR_PROMPT),
        *messages
    ])

    extracted_features = parse_features(response)
    return {
        **state,
        "user_features": extracted_features
    }

def validator_node(state: CRAGState) -> CRAGState:
    """特征验证节点（无LLM调用，纯逻辑）"""
    features = state["user_features"]
    missing = check_completeness(features)

    return {
        **state,
        "feature_complete": len(missing) == 0,
        "missing_features": missing
    }

def search_node(state: CRAGState) -> CRAGState:
    """搜索节点（调用SeekDB）"""
    query = build_query(state["user_features"])
    results = seekdb_hybrid_search(query)

    return {
        **state,
        "search_results": results
    }

def evaluator_node(state: CRAGState) -> CRAGState:
    """质量评估节点（LLM调用）"""
    response = llm.invoke([
        SystemMessage(content=EVALUATOR_PROMPT),
        HumanMessage(content=format_for_evaluation(state))
    ])

    quality_assessment = parse_quality(response)
    return {
        **state,
        "result_quality": quality_assessment["quality"],
        "error_type": quality_assessment.get("error_type")
    }

def query_refiner_node(state: CRAGState) -> CRAGState:
    """查询修正节点（LLM调用）"""
    response = llm.invoke([
        SystemMessage(content=REFINER_PROMPT),
        HumanMessage(content=format_for_refinement(state))
    ])

    refined_query = response.content
    return {
        **state,
        "refined_query": refined_query,
        "retry_count": state["retry_count"] + 1,
        "tried_queries": state["tried_queries"] + [refined_query]
    }

# 构建LangGraph工作流
workflow = StateGraph(CRAGState)

# 添加节点
workflow.add_node("collector", collector_node)
workflow.add_node("validator", validator_node)
workflow.add_node("search", search_node)
workflow.add_node("evaluator", evaluator_node)
workflow.add_node("refiner", query_refiner_node)
workflow.add_node("generator", generator_node)

# 添加边（定义流程）
workflow.add_edge("collector", "validator")
workflow.add_conditional_edges(
    "validator",
    lambda s: "search" if s["feature_complete"] else "ask_user"
)
workflow.add_edge("search", "evaluator")
workflow.add_conditional_edges(
    "evaluator",
    route_after_evaluation  # good→generator, poor→refiner
)
workflow.add_conditional_edges(
    "refiner",
    lambda s: "search" if s["retry_count"] < 2 else "fallback"
)

workflow.set_entry_point("collector")
graph = workflow.compile()
```

**复杂度分析：**
- **Model Calls**: 3-5 calls per request（符合benchmark）
  - Collector: 1 call
  - Validator: 0 calls（纯逻辑）
  - Search: 0 calls（数据库查询）
  - Evaluator: 1 call
  - Refiner: 0-2 calls（按需重试）
  - Generator: 1 call
- **实现复杂度**: ⭐⭐ 低
  - 每个节点是简单的Python函数
  - LangGraph自动处理状态流转
  - 条件路由清晰可读
- **维护成本**: ⭐⭐ 低
  - 统一的LLM实例（易于切换模型）
  - 集中的Prompt管理（prompts/目录）
  - CRAGState schema在一处定义
- **性能**: ⭐⭐⭐⭐⭐ 优
  - 最少的LLM调用次数
  - 快速的函数级节点执行
  - 支持流式输出（StreamingMode）

**适用场景：**
- ✅ 严格的状态机工作流
- ✅ 需要条件路由和循环（重试）
- ✅ 性能敏感（延迟/成本）
- ✅ 独立节点测试需求

---

## 2. 详细对比表

| 维度 | Subagent 模式 | LangGraph Workflow |
|------|--------------|-------------------|
| **性能** |
| Model Calls/Request | 15-20+ | 3-5 |
| 延迟（无重试） | >10s | <5s ✅ |
| Token消耗 | ~8000 | ~3000 ✅ |
| **开发复杂度** |
| 节点实现 | 完整Agent配置 | 简单Python函数 |
| 状态管理 | Agent间序列化 | LangGraph自动管理 |
| 条件路由 | 主Agent tool routing | 内置conditional_edges |
| 重试循环 | 手动实现 | 图循环边 |
| **测试** |
| 单元测试 | Mock Agent调用 | 直接测试函数 |
| 节点隔离测试 | 困难（需mock主Agent） | 简单（独立函数） |
| Benchmark集成 | 需暴露内部Agent | 直接调用节点函数 |
| **可维护性** |
| Prompt管理 | 分散在7个Agent | 集中在prompts/目录 |
| Schema变更 | 同步7个Agent | 修改1处TypedDict |
| 模型切换 | 修改7处配置 | 修改1处llm实例 |
| **文档支持** |
| LangChain官方推荐 | ❌ 不适合顺序流程 | ✅ Custom Workflow |
| 社区最佳实践 | 少（多用于并行） | 多（CRAG典型模式） |

---

## 3. 性能估算

### 方案A（Subagent）单次请求
```
Main Agent识别需求               →  1 call  (200ms)
├─ 调用Collector Subagent        →  2 calls (400ms)
├─ 调用Validator Subagent        →  2 calls (400ms)
├─ 调用Search Subagent           →  2 calls (400ms)
├─ 调用Evaluator Subagent        →  2 calls (400ms)
├─ 调用Refiner Subagent (假设1次) →  2 calls (400ms)
├─ 调用Search Subagent (重试)    →  2 calls (400ms)
├─ 调用Evaluator Subagent (重试) →  2 calls (400ms)
└─ 调用Generator Subagent        →  2 calls (400ms)
                      总计: 17 calls, ~3400ms (仅LLM时间)
                      + 网络/序列化开销 → 预计 >5000ms
```

### 方案B（LangGraph）单次请求
```
Collector Node                   →  1 call  (200ms)
Validator Node                   →  0 calls (10ms, 纯逻辑)
Search Node                      →  0 calls (50ms, 数据库)
Evaluator Node                   →  1 call  (200ms)
Refiner Node (假设1次)            →  1 call  (200ms)
Search Node (重试)               →  0 calls (50ms)
Evaluator Node (重试)            →  1 call  (200ms)
Generator Node                   →  1 call  (200ms)
                      总计: 5 calls, ~1110ms ✅
```

---

## 4. 架构示意图

### 方案B推荐架构
```
┌─────────────────────────────────────────────────────────────────┐
│                    LangGraph Workflow                            │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌──────────┐   ┌──────────┐   ┌─────────┐   ┌──────────┐      │
│  │Collector │──▶│Validator │──▶│ Search  │──▶│Evaluator │      │
│  │ (func)   │   │ (func)   │   │ (func)  │   │ (func)   │      │
│  └──────────┘   └──────────┘   └─────────┘   └─────┬────┘      │
│       │              │              ▲               │           │
│    1 LLM          0 LLM         0 LLM           1 LLM          │
│      call          call           call           call          │
│                     │                               │           │
│                     │         ┌──────────┐          │           │
│                     │         │  Refiner │◀─────────┤           │
│                     │         │  (func)  │          │           │
│                     │         └─────┬────┘          │           │
│                     │            1 LLM              │           │
│                     │             call              │           │
│                     │               │               │           │
│                     │         [retry_count < 2]     │           │
│                     │               │               │           │
│                     │               └───────────────┘           │
│                     │                                           │
│                     │         [retry_count >= 2]               │
│                     │               ↓                           │
│                     │         ┌──────────┐                      │
│                     │         │ Fallback │                      │
│                     │         │  (func)  │                      │
│                     │         └─────┬────┘                      │
│                     │            1 LLM                          │
│                     │             call                          │
│                     │               │                           │
│                     └───────────────┴──────────────┐            │
│                                                    │            │
│                                              ┌─────▼─────┐      │
│                                              │ Generator │      │
│                                              │  (func)   │      │
│                                              └───────────┘      │
│                                                 1 LLM           │
│                                                  call           │
│                                                                 │
│  共享资源：                                                      │
│  ┌─────────────────────────────────────────────────────┐       │
│  │ • llm: ChatOpenAI(model="qwen-plus")                │       │
│  │ • prompts/: 集中的Prompt模板                         │       │
│  │ • CRAGState: 统一的State Schema (TypedDict)         │       │
│  └─────────────────────────────────────────────────────┘       │
└─────────────────────────────────────────────────────────────────┘
```

---

## 5. 实施建议

### 推荐技术栈
```python
# 核心依赖
langgraph>=0.2.0          # 状态机工作流
langchain>=1.0.0          # LLM抽象层
langchain-openai>=0.1.0   # Qwen模型支持
pydantic>=2.0.0           # State Schema验证

# 可选优化
langsmith                 # 可观测性（追踪每个节点）
```

### 项目结构
```
seekdb_agent/
├── state.py              # CRAGState TypedDict定义
├── nodes/
│   ├── collector.py      # def collector_node(state) -> state
│   ├── validator.py      # def validator_node(state) -> state
│   ├── search.py         # def search_node(state) -> state
│   ├── evaluator.py      # def evaluator_node(state) -> state
│   ├── refiner.py        # def refiner_node(state) -> state
│   └── generator.py      # def generator_node(state) -> state
├── prompts/
│   ├── collector.py      # COLLECTOR_PROMPT = "..."
│   ├── evaluator.py      # EVALUATOR_PROMPT = "..."
│   └── refiner.py        # REFINER_PROMPT = "..."
├── graph.py              # LangGraph workflow构建
└── db/
    └── search.py         # seekdb_hybrid_search()
```

### 节点设计原则
1. **输入输出一致性**: 所有节点 `(CRAGState) -> CRAGState`
2. **单一职责**: 每个节点只做一件事
3. **无副作用**: 节点函数无全局状态修改（数据库查询除外）
4. **可测试性**: 每个节点可独立单元测试

---

## 6. 与Benchmark集成

LangGraph方案完美契合Testing API设计：

```python
# /test/collect - 测试Collector节点
@app.post("/api/v1/test/collect")
async def test_collect(req: CollectRequest):
    state = {"messages": req.messages, ...}
    result = collector_node(state)  # 直接调用节点函数
    return {
        "extracted_features": result["user_features"],
        "latency_ms": ...,
    }

# /test/evaluate - 测试Evaluator节点
@app.post("/api/v1/test/evaluate")
async def test_evaluate(req: EvaluateRequest):
    state = {
        "search_results": req.search_results,
        "user_features": req.user_features,
        ...
    }
    result = evaluator_node(state)  # 直接调用
    return {
        "quality": result["result_quality"],
        "error_type": result.get("error_type"),
    }
```

**优势：**
- 无需Mock Agent
- 性能指标精准（单节点时间）
- 易于构造测试场景

---

## 7. 决策建议

**强烈推荐方案B（LangGraph Workflow）理由：**

1. **性能达标**: 3-5 calls符合benchmark目标（5s延迟，3000 tokens）
2. **架构清晰**: 状态机图直观对应设计文档的workflow diagram
3. **易于调试**: LangSmith可视化追踪每个节点
4. **测试友好**: 每个节点独立测试，Testing API实现简单
5. **官方推荐**: LangChain文档明确指出Custom Workflow适合状态机场景

**何时考虑Subagent？**
- 需要真正的分布式开发（不同团队独立部署Agent）
- 需要并行执行多个独立任务
- 不关心延迟和成本

**当前项目不满足以上条件，方案B是最优选择。**

---

## Review Checklist
- [ ] 性能估算是否合理？
- [ ] LangGraph架构是否覆盖所有节点？
- [ ] 与Benchmark设计是否一致？
- [ ] 是否需要补充其他对比维度？
