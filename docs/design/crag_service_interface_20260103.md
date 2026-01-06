# CRAG Agent Service Interface Design
> Timestamp: 2026-01-03 (Revised)
> Status: Draft - Pending Review
> Architecture: Microservice (Option B)
> Source of Truth: crag_seekdb_agent_design_20251231.md

## 1. Service Overview

```
┌─────────────────────┐         ┌─────────────────────┐
│  Trip Planner       │  HTTP   │  CRAG Agent Service │
│  Backend (Java)     │ ──────▶ │  (FastAPI/Python)   │
│                     │         │                     │
│  ┌───────────────┐  │         │  ┌───────────────┐  │
│  │ Adapter Layer │  │         │  │ Original      │  │
│  │ (DTO转换)     │  │         │  │ Domain Model  │  │
│  └───────────────┘  │         │  └───────────────┘  │
└─────────────────────┘         └──────────┬──────────┘
                                           │
                                           ▼
                                ┌─────────────────────┐
                                │  SeekDB (OceanBase) │
                                └─────────────────────┘
```

**设计原则：** CRAG Service 严格遵循原设计稿 Schema，Java Backend 负责 DTO 转换。

**Base URL:** `http://crag-agent:8000/api/v1`

---

## 2. API Endpoints

### 2.1 Production API (对外暴露)

| Method | Endpoint | Description | 对应节点 |
|--------|----------|-------------|----------|
| POST | `/chat` | 完整对话流程 | Collector→Validator→Search→Evaluator→Generator |
| POST | `/search` | 直接搜索 (含 CRAG + Refinement) | Search→Evaluator→[Refiner]→Generator |
| GET | `/health` | 健康检查 | - |

### 2.2 Testing API (Benchmark 专用)

| Method | Endpoint | Description | Benchmark 用途 |
|--------|----------|-------------|----------------|
| POST | `/test/collect` | 特征提取 | Feature Extraction Accuracy |
| POST | `/test/validate` | 特征验证 | Feature Completeness |
| POST | `/test/search-raw` | 纯搜索 (无 CRAG) | Retrieval Quality (Recall, Precision) |
| POST | `/test/evaluate` | 质量评估 | Quality Detection Accuracy |
| POST | `/test/refine` | Query Refinement | Refinement Success Rate |
| POST | `/test/search-crag` | 搜索 + CRAG (无重试) | CRAG Effectiveness |

---

## 3. Schemas (严格对齐原设计稿)

### 3.1 Core Types

```python
from pydantic import BaseModel
from typing import Literal, Optional
from datetime import datetime

# 原设计稿定义的枚举
SearchMode = Literal["semantic", "keyword", "hybrid"]
QualityLevel = Literal["good", "poor", "irrelevant"]
ErrorType = Literal["too_few", "irrelevant", "semantic_drift", "not_found"]
```

### 3.2 UserFeatures (原设计稿 Section 4)

```python
class UserFeatures(BaseModel):
    """严格对齐 crag_seekdb_agent_design_20251231.md Section 4"""
    # 必填字段
    destination: Optional[str] = None           # 目的地
    interests: list[str] = []                   # 兴趣标签
    travel_days: Optional[int] = None           # 旅行天数
    budget_meal: Optional[str] = None           # 每餐预算
    transportationOptions: Optional[str] = None # 通勤方式
    travelPaceOptions: Optional[str] = None     # 旅行节奏
    # 可选字段
    must_visit: list[str] = []                  # 必去景点
    dietaryOptions: list[str] = []              # 餐厅信息
```

### 3.3 CRAGState (原设计稿 Section 4)

```python
class POIResult(BaseModel):
    """SeekDB 搜索结果"""
    id: str
    name: str
    city: Optional[str] = None
    latitude: float
    longitude: float
    rating: Optional[float] = None
    reviews_count: Optional[int] = None
    price_level: Optional[str] = None
    primary_category: Optional[str] = None
    editorial_summary: Optional[str] = None
    score: float                                # RRF 融合分数

class CRAGState(BaseModel):
    """严格对齐 crag_seekdb_agent_design_20251231.md Section 4"""
    messages: list[dict] = []                   # 对话历史
    last_rag_query: str = ""                    # 上一次 query
    user_features: UserFeatures                 # 提取的用户特征
    feature_complete: bool = False              # 特征是否充足
    missing_features: list[str] = []            # 缺失特征列表
    search_results: list[POIResult] = []        # SeekDB 搜索结果
    result_quality: QualityLevel = "poor"       # 质量评估
    # Query Refinement 相关
    error_type: Optional[ErrorType] = None
    refined_query: Optional[str] = None
    retry_count: int = 0
    tried_queries: list[str] = []
    # 最终状态
    fallback_triggered: bool = False
    final_response: str = ""
```

---

## 4. API Request/Response

### 4.1 Chat API (完整对话流程)

```python
class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str

class ChatRequest(BaseModel):
    messages: list[ChatMessage]               # 对话历史
    user_features: Optional[UserFeatures] = None  # 可选：预填充特征
    session_id: Optional[str] = None          # 多轮对话 session

class ChatResponse(BaseModel):
    session_id: str
    state: CRAGState                          # 完整状态暴露
    reply: str                                # Agent 回复文本
    # 性能指标 (Benchmark 用)
    latency_ms: int
    token_usage: int
```

### 4.2 Search API (直接搜索)

```python
class SearchRequest(BaseModel):
    query: str                                # 搜索查询
    user_features: UserFeatures               # 必须提供完整特征
    search_mode: SearchMode = "hybrid"
    top_k: int = 20
    enable_refinement: bool = True
    max_retry: int = 2

class SearchResponse(BaseModel):
    request_id: str
    results: list[POIResult]
    quality: QualityLevel
    # Refinement 状态
    error_type: Optional[ErrorType] = None
    refined_query: Optional[str] = None
    retry_count: int = 0
    fallback_triggered: bool = False
    # 性能指标
    latency_ms: int
    token_usage: int
```

### 4.3 Refine API (手动触发)

```python
class RefineRequest(BaseModel):
    original_query: str
    error_type: ErrorType
    search_results: list[POIResult]
    user_features: UserFeatures

class RefineResponse(BaseModel):
    refined_query: str
    suggested_mode: SearchMode
    explanation: str
```

---

## 5. Testing API Schemas

### 5.1 Feature Collection

```python
class CollectRequest(BaseModel):
    messages: list[ChatMessage]               # 对话历史
    current_features: Optional[UserFeatures] = None  # 已有特征

class CollectResponse(BaseModel):
    extracted_features: UserFeatures          # 提取的特征
    extraction_confidence: dict[str, float]   # 每个字段的置信度
    latency_ms: int
    token_usage: int
```

### 5.2 Feature Validation

```python
class ValidateRequest(BaseModel):
    user_features: UserFeatures

class ValidateResponse(BaseModel):
    feature_complete: bool                    # 特征是否充足
    missing_features: list[str]               # 缺失字段
    completeness_score: float                 # 完整度分数 (0-1)
```

### 5.3 Raw Search (无 CRAG)

```python
class SearchRawRequest(BaseModel):
    query: str
    user_features: UserFeatures
    search_mode: SearchMode = "hybrid"
    top_k: int = 20

class SearchRawResponse(BaseModel):
    request_id: str
    results: list[POIResult]
    search_mode_used: SearchMode
    latency_ms: int
```

### 5.4 Quality Evaluation

```python
class EvaluateRequest(BaseModel):
    query: str
    search_results: list[POIResult]
    user_features: UserFeatures

class EvaluateResponse(BaseModel):
    quality: QualityLevel                     # good/poor/irrelevant
    confidence: float                         # 置信度 (0-1)
    error_type: Optional[ErrorType] = None    # poor 时的错误分类
    reasoning: str                            # 评估理由
    latency_ms: int
    token_usage: int
```

### 5.5 Query Refinement (测试)

```python
class RefineTestRequest(BaseModel):
    original_query: str
    error_type: ErrorType
    search_results: list[POIResult]
    user_features: UserFeatures
    tried_queries: list[str] = []

class RefineTestResponse(BaseModel):
    refined_query: str
    refinement_strategy: str                  # 使用的修正策略
    suggested_mode: SearchMode
    explanation: str
    latency_ms: int
    token_usage: int
```

### 5.6 Search with CRAG (无重试)

```python
class SearchCRAGRequest(BaseModel):
    query: str
    user_features: UserFeatures
    search_mode: SearchMode = "hybrid"
    top_k: int = 20

class SearchCRAGResponse(BaseModel):
    request_id: str
    results: list[POIResult]
    quality: QualityLevel
    error_type: Optional[ErrorType] = None
    # 性能指标
    search_latency_ms: int                    # 搜索耗时
    evaluation_latency_ms: int                # 评估耗时
    total_latency_ms: int
    token_usage: int
```

---

## 6. Error Handling

```python
class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Optional[dict] = None

class ErrorResponse(BaseModel):
    request_id: str
    error: ErrorDetail
```

| Code | HTTP | Description |
|------|------|-------------|
| `INVALID_REQUEST` | 400 | 请求参数无效 |
| `FEATURE_INCOMPLETE` | 400 | 必填特征缺失 (Search API) |
| `SEEKDB_ERROR` | 500 | 数据库连接/查询失败 |
| `LLM_ERROR` | 502 | LLM API 调用失败 |
| `REFINEMENT_EXHAUSTED` | 200 | 重试耗尽，quality=poor |

---

## 7. Benchmark Testing Workflows

### 7.1 Retrieval Quality (Section 2.1)

```
测试 Recall@K, Precision@K, MRR, NDCG:
─────────────────────────────────────
1. 准备测试集 (query + relevant_pois)
2. POST /test/search-raw
3. 计算 Recall = len(retrieved ∩ relevant) / len(relevant)
4. 对比不同 search_mode (semantic/keyword/hybrid)
```

### 7.2 CRAG Self-Correction (Section 2.2)

```
测试 Quality Detection Accuracy:
─────────────────────────────────────
1. POST /test/search-raw → 获取结果
2. POST /test/evaluate → 获取 quality 判断
3. 对比 predicted_quality vs ground_truth_quality

测试 Fallback Trigger Rate:
─────────────────────────────────────
1. 运行完整 POST /search (含重试)
2. 统计 fallback_triggered 比例
```

### 7.3 Query Refinement (Section 2.3)

```
测试 Refinement Success Rate:
─────────────────────────────────────
1. POST /test/search-raw (query_v1) → quality: poor
2. POST /test/evaluate → 获取 error_type
3. POST /test/refine → 生成 query_v2
4. POST /test/search-raw (query_v2) → quality_after
5. 计算提升: quality_after > quality_before

测试 Error Diagnosis Accuracy:
─────────────────────────────────────
1. 标注错误类型 (too_few, irrelevant, ...)
2. POST /test/evaluate
3. 对比 predicted_error_type vs ground_truth
```

### 7.4 Feature Extraction (Section 2.4)

```
测试 Extraction Accuracy:
─────────────────────────────────────
1. 准备对话 messages + expected_features
2. POST /test/collect
3. 计算 accuracy = matched_fields / total_fields

测试 Feature Completeness:
─────────────────────────────────────
1. POST /test/validate
2. 检查 feature_complete == True
3. 验证 missing_features 是否准确
```

### 7.5 End-to-End Performance (Section 2.5)

```
测试 E2E Latency & Token Cost:
─────────────────────────────────────
场景 1: 无重试
  POST /test/search-crag
  验证: total_latency_ms ≤ 5000, token_usage ≤ 3000

场景 2: 含重试
  POST /search (enable_refinement=True)
  验证: latency_ms ≤ 10000, token_usage ≤ 5000

场景 3: 完整对话
  POST /chat
  验证: E2E latency, token cost
```

---

## 8. Java Backend Adapter (转换层)

Java 后端负责 DTO 转换，CRAG Service 不感知后端数据结构：

```java
// Java Adapter 示例
public class CragAdapter {

    public UserFeatures toUserFeatures(CreateItineraryRequest req) {
        return UserFeatures.builder()
            .destination(req.getDestinationCity())
            .interests(mapCategories(req.getPreferredCategories()))
            .travelDays(computeDays(req.getStartDate(), req.getEndDate()))
            .budgetMeal(deriveBudget(req.getBudgetLimitCents()))
            .transportationOptions(req.getTravelMode().name())
            .travelPaceOptions(req.getTravelPace().name())
            .build();
    }

    public PlaceDTO toPlaceDTO(POIResult poi) {
        return PlaceDTO.builder()
            .id(poi.getId())
            .name(poi.getName())
            .location(new GeoPoint(poi.getLatitude(), poi.getLongitude()))
            .address(poi.getCity())
            .description(poi.getEditorialSummary())
            .build();
    }
}
```

---

## 9. FastAPI Implementation

```python
from fastapi import FastAPI

app = FastAPI(
    title="CRAG Agent Service",
    version="1.0.0",
    description="Corrective RAG for travel recommendations"
)

# Production API
@app.post("/api/v1/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
    """完整对话流程: Collector → Validator → Search → Evaluator → Generator"""
    ...

@app.post("/api/v1/search", response_model=SearchResponse)
async def search(req: SearchRequest) -> SearchResponse:
    """直接搜索 (含 CRAG + Refinement): Search → Evaluator → [Refiner] → Generator"""
    ...

@app.get("/api/v1/health")
async def health():
    return {"status": "healthy", "version": "1.0.0"}

# Testing API (Benchmark)
@app.post("/api/v1/test/collect", response_model=CollectResponse)
async def test_collect(req: CollectRequest) -> CollectResponse:
    """特征提取 (Collector 节点)"""
    ...

@app.post("/api/v1/test/validate", response_model=ValidateResponse)
async def test_validate(req: ValidateRequest) -> ValidateResponse:
    """特征验证 (Validator 节点)"""
    ...

@app.post("/api/v1/test/search-raw", response_model=SearchRawResponse)
async def test_search_raw(req: SearchRawRequest) -> SearchRawResponse:
    """纯搜索 (无 CRAG，仅 SeekDB Hybrid Search)"""
    ...

@app.post("/api/v1/test/evaluate", response_model=EvaluateResponse)
async def test_evaluate(req: EvaluateRequest) -> EvaluateResponse:
    """质量评估 (Evaluator 节点)"""
    ...

@app.post("/api/v1/test/refine", response_model=RefineTestResponse)
async def test_refine(req: RefineTestRequest) -> RefineTestResponse:
    """Query Refinement (QueryRefiner 节点)"""
    ...

@app.post("/api/v1/test/search-crag", response_model=SearchCRAGResponse)
async def test_search_crag(req: SearchCRAGRequest) -> SearchCRAGResponse:
    """搜索 + CRAG 质量评估 (无重试)"""
    ...
```

## Review Checklist

- [ ] UserFeatures 与原设计稿一致？
- [ ] CRAGState 完整暴露？
- [ ] POIResult 与 SeekDB schema 对齐？
- [ ] 性能指标满足 Benchmark 需求？
- [ ] Testing API 覆盖所有 Benchmark 维度？
- [ ] 各节点可独立测试？
