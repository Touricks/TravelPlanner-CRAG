# Day 5: search.py 增强设计
> Timestamp: 2026-01-06
> Status: **Approved**

## 1. 现状分析

### 1.1 当前 search.py 实现

```python
# 当前方法
def hybrid_search(store, query, ...):
    results = store.advanced_hybrid_search(...)  # ✅ 存在
    return poi_results
```

**现状：**
1. ✅ `advanced_hybrid_search` 方法存在（参考 05-hybrid-search.ipynb）
2. ❌ 缺少 **AI_RERANK** 提升检索质量
3. ❌ 未使用 **OceanBaseAIFunctions** 官方 API

### 1.2 官方样例关键特性 (06-data-in-data-out-rag.ipynb)

| 功能 | API | 用途 |
|-----|-----|-----|
| AI_EMBED | `ai_functions.ai_embed()` | 服务端 embedding |
| AI_RERANK | `ai_functions.ai_rerank()` | 结果重排序，提升相关性 |
| AI_COMPLETE | `ai_functions.ai_complete()` | 数据库内生成响应 |

---

## 2. 增强方案（已批准：Hybrid + Rerank 组合）

### 2.1 架构设计

```
┌──────────────────────────────────────────────────────────────────┐
│              Enhanced Search Pipeline (两阶段)                    │
├──────────────────────────────────────────────────────────────────┤
│  Query                                                            │
│    ↓                                                              │
│  Phase 1: advanced_hybrid_search (Vector + Sparse + Fulltext)    │
│    ↓ Top-K 候选 (k=top_k*2)                                       │
│  Phase 2: AI_RERANK (OceanBaseAIFunctions)                       │
│    ↓ Top-N 精选 (n=top_k)                                         │
│  POIResults                                                       │
└──────────────────────────────────────────────────────────────────┘
```

**优势：**
- Phase 1 (Hybrid Search): 多模态融合保证召回率
- Phase 2 (AI_RERANK): 深度语义匹配提升精准度

### 2.2 核心改动

#### A. 新增 OceanBaseAIFunctions 集成

```python
from langchain_oceanbase.ai_functions import OceanBaseAIFunctions

# 全局 AI Functions 客户端
_ai_functions: OceanBaseAIFunctions | None = None

def get_ai_functions() -> OceanBaseAIFunctions:
    """获取 AI Functions 客户端（延迟加载）"""
    global _ai_functions
    if _ai_functions is None:
        from seekdb_agent.db.connection import get_connection_args
        _ai_functions = OceanBaseAIFunctions(
            connection_args=get_connection_args()
        )
    return _ai_functions
```

#### B. 新增 Rerank 功能

```python
def rerank_results(
    query: str,
    documents: list[str],
    model_name: str = "bge-reranker",
    top_k: int = 10,
) -> list[dict]:
    """
    使用 AI_RERANK 对搜索结果重排序

    Returns:
        [{"document": str, "score": float, "rank": int}, ...]
    """
    ai = get_ai_functions()
    return ai.ai_rerank(
        query=query,
        documents=documents,
        model_name=model_name,
        top_k=top_k,
    )
```

#### C. 修改 hybrid_search 函数

```python
def hybrid_search(
    store: OceanbaseVectorStore,
    query: str,
    user_features: UserFeatures | None = None,
    search_mode: SearchMode = "balanced",
    top_k: int = 20,
    use_rerank: bool = True,  # 新增：是否使用 Rerank
    rerank_model: str = "bge-reranker",
) -> list[POIResult]:
    """
    执行 Hybrid Search + 可选 Rerank

    流程：
    1. Vector similarity_search 获取候选
    2. (可选) AI_RERANK 提升相关性
    3. 转换为 POIResult
    """
    # Step 1: Vector Search
    candidates = store.similarity_search(query, k=top_k * 2)

    # Step 2: Rerank (optional)
    if use_rerank and candidates:
        doc_texts = [doc.page_content for doc in candidates]
        reranked = rerank_results(query, doc_texts, rerank_model, top_k)
        # 按 rerank score 重新排序
        ...

    # Step 3: Convert to POIResult
    return poi_results
```

---

## 3. LLM-as-Judge 测试设计

### 3.1 评估维度 (基于 benchmark_design)

| 指标 | 计算方式 | 目标 |
|------|---------|------|
| Relevance | LLM 评分 (1-5) | ≥ 4.0 |
| Precision@K | 相关结果/返回结果 | ≥ 0.80 |
| NDCG@10 | 排序质量 | ≥ 0.65 |

### 3.2 测试用例设计

```python
# tests/test_search_quality.py

TEST_QUERIES = [
    {
        "query": "杭州西湖附近的景点",
        "expected_pois": ["西湖", "灵隐寺", "雷峰塔"],
        "expected_city": "杭州",
    },
    {
        "query": "北京历史文化景点",
        "expected_pois": ["故宫", "天坛", "颐和园"],
        "expected_city": "北京",
    },
]

def test_search_relevance_with_llm_judge():
    """使用 LLM-as-Judge 评估搜索结果相关性"""
    for case in TEST_QUERIES:
        results = hybrid_search(store, case["query"])
        score = llm_judge_relevance(case["query"], results)
        assert score >= 4.0
```

### 3.3 LLM-as-Judge Prompt

```python
JUDGE_PROMPT = """你是搜索结果质量评估专家。

**用户查询：** {query}

**搜索结果：**
{results}

请从以下维度评分 (1-5)：
1. **相关性**: 结果与查询的匹配程度
2. **完整性**: 是否覆盖用户需求
3. **准确性**: 信息是否正确

输出 JSON 格式：
{{"relevance": X, "completeness": X, "accuracy": X, "reasoning": "..."}}
"""
```

---

## 4. 实现步骤

### Phase 1: 基础增强 ✅ (2026-01-06 完成)
- [x] 添加 `get_ai_functions()` 工厂函数
- [x] 实现 `rerank_results()` 函数
- [x] 修改 `hybrid_search()` 支持 rerank
- [x] `make check` 验证通过 (39 tests passed)

### Phase 2: 测试验证 ✅ (2026-01-06 完成)
- [x] 创建 `tests/test_search_quality.py`
- [x] 实现 LLM-as-Judge 评估函数
- [x] 添加 Benchmark 测试用例
- [x] `make check` 验证通过 (47 passed, 2 skipped)

### Phase 3: 集成测试 ✅ (2026-01-06 完成)
- [x] Hybrid Search 数据库集成测试
- [x] Rerank Fallback 机制验证
- [x] `make check` 全部通过 (50 tests, 65% coverage)

**注意**: AI_RERANK 需要 OceanBase 4.4.1+ 或 SeekDB，当前 4.3.5.5 使用 Fallback

---

## 5. 依赖配置

### 5.1 环境变量 (.env)

```bash
# AI Functions 模型配置
RERANK_MODEL_NAME=bge-reranker
RERANK_PROVIDER_MODEL=BAAI/bge-reranker-v2-m3
```

### 5.2 模型端点初始化

需要在 OceanBase 中预先配置：
1. `bge-reranker` 模型
2. `rerank_endpoint` 端点

---

## 6. 风险与缓解

| 风险 | 缓解措施 |
|------|---------|
| AI Functions 未配置 | 添加 fallback 到纯 vector search |
| Rerank 延迟高 | 可配置关闭 rerank |
| 模型端点不可用 | 捕获异常，降级处理 |

---

## Review Checklist

- [ ] 方案是否符合官方样例最佳实践？
- [ ] 是否向后兼容现有代码？
- [ ] 测试覆盖是否充分？