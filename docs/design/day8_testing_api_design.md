# Day 8: Testing API 设计文档
> 时间戳: 2026-01-07
> 状态: 设计中
> 前置: Day 7 ✅ 已完成 (FastAPI框架 + Session管理)

---

## 一、概述

Day 8 需要实现 6 个 Testing Endpoints，用于独立测试 CRAG Agent 的各个组件：

| 端点 | 功能 | 测试目标 |
|------|------|----------|
| POST /test/collect | 特征提取 | collector_node |
| POST /test/validate | 特征验证 | validator_node |
| POST /test/search-raw | 纯搜索 | hybrid_search |
| POST /test/evaluate | 质量评估 | DocumentGradingMiddleware |
| POST /test/refine | 查询修正 | QueryRefinerMiddleware |
| POST /test/search-crag | CRAG搜索 | create_search_agent |

---

## 二、API 设计

### 2.1 POST /test/collect - 特征提取测试

**用途**: 测试 collector_node 从用户消息提取结构化特征的能力

**请求体**:
```json
{
  "message": "我想去杭州玩3天，喜欢历史文化景点"
}
```

**响应体**:
```json
{
  "user_features": {
    "destination": "杭州",
    "travel_days": 3,
    "interests": ["历史", "文化"],
    "budget_meal": null,
    "transportation": null,
    "pois_per_day": null,
    "must_visit": [],
    "dietary_options": []
  },
  "extraction_success": true
}
```

**实现逻辑**:
1. 将 message 包装为 HumanMessage
2. 调用 collector_node({"messages": [HumanMessage(content=message)]})
3. 返回提取的 user_features

---

### 2.2 POST /test/validate - 特征验证测试

**用途**: 测试 validator_node 的两级字段分类验证逻辑

**请求体**:
```json
{
  "user_features": {
    "destination": "杭州",
    "travel_days": 3,
    "interests": ["历史"],
    "budget_meal": "medium",
    "transportation": "public",
    "pois_per_day": 4
  }
}
```

**响应体**:
```json
{
  "feature_complete": true,
  "missing_features": ["must_visit", "dietary_options"],
  "core_fields_status": {
    "destination": true,
    "travel_days": true,
    "interests": true,
    "budget_meal": true,
    "transportation": true,
    "pois_per_day": true
  }
}
```

**实现逻辑**:
1. 调用 validator_node({"user_features": user_features})
2. 额外计算 core_fields_status 供调试

---

### 2.3 POST /test/search-raw - 纯搜索测试

**用途**: 直接测试 hybrid_search 函数（无 CRAG 中间件）

**请求体**:
```json
{
  "query": "historical sites in New York",
  "mode": "balanced",
  "top_k": 10,
  "city": "New York",
  "use_rerank": true
}
```

**响应体**:
```json
{
  "results": [...],
  "total": 10,
  "search_mode": "balanced",
  "weights": {"vector": 0.4, "sparse": 0.3, "fulltext": 0.3},
  "rerank_applied": true
}
```

**实现逻辑**:
1. 调用 hybrid_search(store, query, mode=mode, top_k=top_k, use_rerank=use_rerank)
2. 返回原始搜索结果和配置信息

---

### 2.4 POST /test/evaluate - 质量评估测试

**用途**: 测试 DocumentGradingMiddleware 的文档相关性评估

**请求体**:
```json
{
  "query": "historical sites",
  "document": "The Statue of Liberty is a famous landmark in New York..."
}
```

**响应体**:
```json
{
  "binary_score": "yes",
  "reasoning": "文档包含历史景点相关信息",
  "is_relevant": true
}
```

**实现逻辑**:
1. 使用 create_grader(llm) 创建评估器
2. 调用 grader.invoke({"question": query, "document": document})
3. 返回评估结果

---

### 2.5 POST /test/refine - 查询修正测试

**用途**: 测试 QueryRefinerMiddleware 的查询优化能力

**请求体**:
```json
{
  "original_query": "good places",
  "error_type": "too_few",
  "interests": ["历史", "文化"],
  "destination": "杭州",
  "tried_queries": []
}
```

**响应体**:
```json
{
  "refined_query": "杭州历史文化景点推荐",
  "modification_reason": "扩大搜索范围，添加用户兴趣关键词"
}
```

**实现逻辑**:
1. 创建 QueryRefinerMiddleware 的 refiner chain
2. 调用 refiner_chain.invoke({...})
3. 返回修正后的查询

---

### 2.6 POST /test/search-crag - CRAG 搜索测试

**用途**: 测试完整 CRAG 搜索流程（可配置中间件）

**请求体**:
```json
{
  "query": "推荐杭州的历史景点",
  "user_features": {
    "destination": "杭州",
    "interests": ["历史"]
  },
  "include_grading": true,
  "include_refiner": true,
  "include_fallback": false,
  "max_retry": 1
}
```

**响应体**:
```json
{
  "results": [...],
  "result_quality": "good",
  "retry_count": 0,
  "fallback_triggered": false,
  "refined_query": null
}
```

**实现逻辑**:
1. 使用 create_search_agent() 创建配置化 agent
2. 构建 CRAGState 并调用 agent.invoke()
3. 返回搜索结果和中间件状态

---

## 三、文件修改清单

### 3.1 新建文件

| 文件 | 行数估计 | 说明 |
|------|----------|------|
| `api/routers/test.py` | ~200 | 6个测试端点实现 |

### 3.2 修改文件

| 文件 | 修改内容 |
|------|----------|
| `api/schemas.py` | 添加 6 组 Request/Response 模型 (~100行) |
| `api/main.py` | 注册 test router (~5行) |

---

## 四、Pydantic Schema 设计

```python
# ===== Test Collect =====
class TestCollectRequest(BaseModel):
    message: str = Field(description="用户消息")

class TestCollectResponse(BaseModel):
    user_features: dict[str, Any]
    extraction_success: bool

# ===== Test Validate =====
class TestValidateRequest(BaseModel):
    user_features: dict[str, Any]

class TestValidateResponse(BaseModel):
    feature_complete: bool
    missing_features: list[str]
    core_fields_status: dict[str, bool]

# ===== Test Search Raw =====
class TestSearchRawRequest(BaseModel):
    query: str
    mode: Literal["balanced", "semantic", "keyword", "exact"] = "balanced"
    top_k: int = Field(default=10, ge=1, le=100)
    city: str | None = None
    use_rerank: bool = True

class TestSearchRawResponse(BaseModel):
    results: list[POIResultSchema]
    total: int
    search_mode: str
    weights: dict[str, float]
    rerank_applied: bool

# ===== Test Evaluate =====
class TestEvaluateRequest(BaseModel):
    query: str
    document: str

class TestEvaluateResponse(BaseModel):
    binary_score: str
    reasoning: str
    is_relevant: bool

# ===== Test Refine =====
class TestRefineRequest(BaseModel):
    original_query: str
    error_type: Literal["too_few", "semantic_drift", "irrelevant"]
    interests: list[str] = []
    destination: str = ""
    tried_queries: list[str] = []

class TestRefineResponse(BaseModel):
    refined_query: str
    modification_reason: str

# ===== Test Search CRAG =====
class TestSearchCRAGRequest(BaseModel):
    query: str
    user_features: dict[str, Any] | None = None
    include_grading: bool = True
    include_refiner: bool = True
    include_fallback: bool = False
    max_retry: int = 1

class TestSearchCRAGResponse(BaseModel):
    results: list[POIResultSchema]
    result_quality: str | None
    retry_count: int
    fallback_triggered: bool
    refined_query: str | None
```

---

## 五、依赖关系

```
seekdb_agent/
├── nodes/
│   ├── collector.py  → /test/collect
│   └── validator.py  → /test/validate
├── db/
│   └── search.py     → /test/search-raw
├── middleware/
│   ├── grading.py    → /test/evaluate
│   └── refiner.py    → /test/refine
└── agents/
    └── search_agent.py → /test/search-crag
```

---

## 六、验证清单

```bash
# 启动服务
uvicorn seekdb_agent.api.main:app --reload --port 8000

# 测试各端点
curl -X POST http://localhost:8000/test/collect \
  -H "Content-Type: application/json" \
  -d '{"message": "I want to visit NYC for 3 days"}'

curl -X POST http://localhost:8000/test/validate \
  -H "Content-Type: application/json" \
  -d '{"user_features": {"destination": "NYC", "travel_days": 3}}'

curl -X POST http://localhost:8000/test/search-raw \
  -H "Content-Type: application/json" \
  -d '{"query": "museums in NYC", "mode": "balanced", "top_k": 5}'

curl -X POST http://localhost:8000/test/evaluate \
  -H "Content-Type: application/json" \
  -d '{"query": "historical sites", "document": "The Met is a famous museum..."}'

curl -X POST http://localhost:8000/test/refine \
  -H "Content-Type: application/json" \
  -d '{"original_query": "good places", "error_type": "too_few", "destination": "NYC"}'

curl -X POST http://localhost:8000/test/search-crag \
  -H "Content-Type: application/json" \
  -d '{"query": "NYC museums", "include_fallback": false}'
```

---

**文档版本:** v1.0
**创建时间:** 2026-01-07
