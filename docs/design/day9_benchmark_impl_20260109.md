# Day 9 Benchmark 测试实施文档
> Timestamp: 2026-01-09
> Status: Pending Review
> 基于: docs/design/day9_performance_test_design_20260109.md

---

## 1. 实施范围

根据设计文档，本次实施包含以下内容：

### 1.1 文件变更清单

| 文件 | 操作 | 说明 |
|------|------|------|
| `pyproject.toml` | 修改 | 添加 `performance` marker |
| `data/test_ground_truth.json` | 新建 | Recall 测试标注数据 |
| `tests/test_performance.py` | 新建 | 性能测试代码 |

### 1.2 测试类实现

```
tests/test_performance.py
├── TEST_QUERIES (20条测试查询)
├── HALLUCINATION_TEST_CASES (10条幻觉测试)
├── GRADING_TEST_CASES (10条评估测试)
├── TestE2ELatency
│   ├── test_latency_no_retry()     # 目标: <5s
│   └── test_latency_with_retry()   # 目标: <10s
├── TestSearchRecall
│   └── test_recall_at_20()         # 目标: ≥0.75
├── TestGradingAccuracy
│   └── test_grading_accuracy()     # 目标: ≥0.85
├── TestHallucinationDetection
│   ├── test_hallucination_rate()   # 目标: ≤10%
│   ├── test_validator_catch_rate() # 目标: ≥80%
│   └── test_false_positive_rate()  # 目标: ≤10%
└── TestBenchmarkReport
    └── test_generate_report()      # 综合报告
```

---

## 2. pyproject.toml 修改

添加 `performance` marker 到 pytest 配置：

```diff
 markers = [
     "slow: marks tests as slow (deselect with '-m \"not slow\"')",
     "integration: marks tests as integration tests",
     "unit: marks tests as unit tests",
+    "performance: marks tests as performance/benchmark tests",
 ]
```

---

## 3. test_ground_truth.json 设计

Ground Truth 数据用于 Recall@20 测试，格式：

```json
[
  {
    "query": "museums in New York City",
    "city": "New York",
    "relevant_poi_ids": ["poi_id_1", "poi_id_2", ...],
    "expected_categories": ["museum"]
  }
]
```

**数据来源策略:**
- 从现有 POI 数据库中选择相关 POI
- 每个查询标注 3-5 个相关 POI ID
- 初始版本使用 5 条核心查询测试

---

## 4. 核心测试实现

### 4.1 E2E 延迟测试

```python
@pytest.mark.performance
def test_latency_no_retry(self):
    """无重试延迟 < 5s"""
    graph = create_crag_graph(
        include_grading=True,
        include_refiner=False,
        include_fallback=False,
    )
    # 测试 5 条查询，计算平均延迟
    latencies = []
    for query in TEST_QUERIES[:5]:
        state = {"messages": [HumanMessage(content=query["query"])], ...}
        start = time.perf_counter()
        graph.invoke(state)
        latencies.append(time.perf_counter() - start)

    avg_latency = sum(latencies) / len(latencies)
    assert avg_latency < 5.0
```

### 4.2 幻觉检测测试

```python
@pytest.mark.performance
def test_hallucination_rate(self):
    """幻觉率 ≤ 10%"""
    total_checked = 0
    hallucinated = 0

    for case in HALLUCINATION_TEST_CASES:
        state = {"messages": [HumanMessage(content=case["query"])]}
        result = collector_node(state)
        features = result["user_features"]

        for field in case["should_be_none"]:
            total_checked += 1
            value = getattr(features, field, None)
            if not _is_empty(value):
                hallucinated += 1

    hallucination_rate = hallucinated / total_checked
    assert hallucination_rate <= 0.10
```

### 4.3 Recall@20 测试

```python
@pytest.mark.performance
def test_recall_at_20(self):
    """Recall@20 >= 0.75"""
    with open("data/test_ground_truth.json") as f:
        ground_truth = json.load(f)

    recalls = []
    for case in ground_truth:
        results = hybrid_search(query=case["query"], top_k=20)
        retrieved_ids = {poi.id for poi in results}
        relevant_ids = set(case["relevant_poi_ids"])
        recall = len(retrieved_ids & relevant_ids) / len(relevant_ids)
        recalls.append(recall)

    avg_recall = sum(recalls) / len(recalls)
    assert avg_recall >= 0.75
```

---

## 5. 测试数据

### 5.1 HALLUCINATION_TEST_CASES (精简版)

| Query | Expected | Should Be None |
|-------|----------|----------------|
| "I want to visit New York" | destination="New York" | travel_days, budget_meal, ... |
| "Planning a trip to LA for 5 days" | destination="LA", travel_days=5 | budget_meal, ... |
| "I like museums" | interests=["museums"] | destination, travel_days, ... |
| "Budget trip, public transit" | budget_meal="low", transportation="public" | travel_days, ... |
| "travel" | {} | 全部字段 |

### 5.2 GRADING_TEST_CASES (精简版)

| Query | Document | Expected |
|-------|----------|----------|
| "museums in NYC" | "Metropolitan Museum in New York..." | True |
| "beaches in LA" | "Santa Monica Beach is popular..." | True |
| "museums in NYC" | "Best pizza in Chicago..." | False |
| "hiking trails" | "Indoor shopping mall..." | False |

---

## 6. 运行方式

```bash
# 运行所有性能测试
pytest tests/test_performance.py -v -m performance

# 只运行幻觉检测
pytest tests/test_performance.py::TestHallucinationDetection -v

# 生成详细报告
pytest tests/test_performance.py -v --tb=short 2>&1 | tee benchmark_results.txt
```

---

## 7. 依赖确认

现有依赖已满足需求:
- pytest >= 7.4.0 ✅
- pytest-cov >= 4.1.0 ✅
- langchain/langgraph ✅

---

## 8. 实施顺序

1. **修改 pyproject.toml** - 添加 performance marker
2. **创建 data/test_ground_truth.json** - 初始化 5 条标注数据
3. **创建 tests/test_performance.py** - 实现所有测试类
4. **运行测试** - `pytest tests/test_performance.py -v -m performance`
5. **生成报告** - 更新 docs/progress/day9_benchmark_results.md

---

## 9. 预期输出

测试完成后生成报告:

```
=== Benchmark Results (2026-01-09) ===

| 指标 | 目标 | 实际 | 状态 |
|------|------|------|------|
| E2E延迟(无重试) | <5s | ?s | ? |
| E2E延迟(含重试) | <10s | ?s | ? |
| Recall@20 | ≥0.75 | ? | ? |
| 质量检测准确率 | ≥0.85 | ? | ? |
| 幻觉率 | ≤10% | ?% | ? |
| Validator拦截率 | ≥80% | ?% | ? |
| 误报率 | ≤10% | ?% | ? |
```

---

## Review Checklist

- [ ] 文件变更清单完整
- [ ] 测试数据设计合理
- [ ] 实现方案与设计文档一致
- [ ] 运行命令正确

---

**请审阅后确认，我将开始实施代码**