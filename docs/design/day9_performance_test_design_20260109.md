# Day 9 性能测试设计文档
> Timestamp: 2026-01-09
> Status: Pending Review
> 参考: docs/design/benchmark_design_20260103.md

---

## 1. 测试目标

根据 sprint_plan.md Day 9 任务，实现以下性能指标测试：

| 指标 | 目标值 | 说明 |
|------|--------|------|
| E2E延迟（无重试） | < 5s | 单次搜索到响应 |
| E2E延迟（含重试） | < 10s | 包含 CRAG 重试 |
| Token消耗（无重试） | < 3000 | 单次查询 token |
| Token消耗（含重试） | < 5000 | 含重试 token |
| Recall@20 | ≥ 0.75 | 搜索召回率 |
| 质量检测准确率 | ≥ 0.85 | Grading 准确性 |
| **幻觉检测率** | **≥ 0.90** | **LLM 脑补内容检测** |

---

## 2. 测试架构

```
tests/test_performance.py
├── TestE2ELatency              # E2E 延迟测试
│   ├── test_latency_no_retry()
│   └── test_latency_with_retry()
├── TestTokenConsumption        # Token 消耗测试
│   ├── test_token_no_retry()
│   └── test_token_with_retry()
├── TestSearchRecall            # 搜索召回率测试
│   └── test_recall_at_20()
├── TestGradingAccuracy         # 质量检测准确率测试
│   └── test_grading_accuracy()
├── TestHallucinationDetection  # LLM 幻觉检测测试 (新增)
│   ├── test_hallucination_detection_rate()
│   ├── test_false_positive_rate()
│   └── test_field_level_accuracy()
└── TestBenchmarkReport         # 综合报告生成
    └── test_generate_report()
```

---

## 3. 测试数据集

### 3.1 测试查询 (20条)

```python
TEST_QUERIES = [
    # 具体目的地 (5条)
    {"query": "I want to visit museums in New York City", "city": "New York", "expected_categories": ["museum"]},
    {"query": "Best beaches near Los Angeles", "city": "Los Angeles", "expected_categories": ["beach", "park"]},
    {"query": "Historical sites in Boston", "city": "Boston", "expected_categories": ["historical", "landmark"]},
    {"query": "Food tours in San Francisco", "city": "San Francisco", "expected_categories": ["restaurant", "food"]},
    {"query": "Art galleries in Chicago", "city": "Chicago", "expected_categories": ["gallery", "art"]},

    # 模糊偏好 (5条)
    {"query": "Romantic getaway spots", "city": None, "expected_categories": ["park", "restaurant"]},
    {"query": "Family friendly attractions", "city": None, "expected_categories": ["park", "museum", "zoo"]},
    {"query": "Adventure activities outdoors", "city": None, "expected_categories": ["park", "outdoor"]},
    {"query": "Quiet places to relax", "city": None, "expected_categories": ["spa", "park", "garden"]},
    {"query": "Nightlife and entertainment", "city": None, "expected_categories": ["bar", "club", "entertainment"]},

    # 多约束条件 (5条)
    {"query": "Budget friendly restaurants in Miami with good reviews", "city": "Miami", "expected_categories": ["restaurant"]},
    {"query": "Kid friendly museums in Washington DC", "city": "Washington", "expected_categories": ["museum"]},
    {"query": "Outdoor hiking trails near Denver", "city": "Denver", "expected_categories": ["park", "trail"]},
    {"query": "Luxury hotels in Las Vegas", "city": "Las Vegas", "expected_categories": ["hotel", "resort"]},
    {"query": "Coffee shops with wifi in Seattle", "city": "Seattle", "expected_categories": ["cafe", "coffee"]},

    # 边界测试 (5条)
    {"query": "Tourist spots", "city": None, "expected_categories": []},  # 过于模糊
    {"query": "xyz123 nonexistent place", "city": None, "expected_categories": []},  # 无效查询
    {"query": "Best places", "city": None, "expected_categories": []},  # 极度模糊
    {"query": "Things to do in Austin Texas", "city": "Austin", "expected_categories": []},  # 通用查询
    {"query": "Popular attractions in Orlando", "city": "Orlando", "expected_categories": ["theme park", "attraction"]},
]
```

### 3.2 Ground Truth 标注

为 Recall 测试准备标注数据：
- 每个查询标注 5-10 个相关 POI ID
- 存储在 `data/test_ground_truth.json`

---

## 4. 测试实现

### 4.1 E2E 延迟测试

```python
import time
import pytest
from seekdb_agent.graph import create_crag_graph
from langchain_core.messages import HumanMessage

class TestE2ELatency:
    """E2E 延迟测试"""

    @pytest.fixture
    def graph_no_retry(self):
        """无重试配置"""
        return create_crag_graph(
            include_grading=True,
            include_refiner=False,
            include_fallback=False,
            max_retry=0,
        )

    @pytest.fixture
    def graph_with_retry(self):
        """含重试配置"""
        return create_crag_graph(
            include_grading=True,
            include_refiner=True,
            include_fallback=True,
            max_retry=2,
        )

    @pytest.mark.performance
    def test_latency_no_retry(self, graph_no_retry):
        """无重试延迟 < 5s"""
        latencies = []
        for test_case in TEST_QUERIES[:10]:  # 测试前10条
            state = {
                "messages": [HumanMessage(content=test_case["query"])],
                "user_features": {"destination": test_case.get("city")},
                "feature_complete": True,
                "missing_features": [],
            }

            start = time.perf_counter()
            result = graph_no_retry.invoke(state)
            elapsed = time.perf_counter() - start
            latencies.append(elapsed)

        avg_latency = sum(latencies) / len(latencies)
        max_latency = max(latencies)

        assert avg_latency < 5.0, f"平均延迟 {avg_latency:.2f}s 超过 5s"
        print(f"无重试延迟: avg={avg_latency:.2f}s, max={max_latency:.2f}s")

    @pytest.mark.performance
    def test_latency_with_retry(self, graph_with_retry):
        """含重试延迟 < 10s"""
        latencies = []
        for test_case in TEST_QUERIES[:10]:
            state = {
                "messages": [HumanMessage(content=test_case["query"])],
                "user_features": {"destination": test_case.get("city")},
                "feature_complete": True,
                "missing_features": [],
            }

            start = time.perf_counter()
            result = graph_with_retry.invoke(state)
            elapsed = time.perf_counter() - start
            latencies.append(elapsed)

        avg_latency = sum(latencies) / len(latencies)
        max_latency = max(latencies)

        assert avg_latency < 10.0, f"平均延迟 {avg_latency:.2f}s 超过 10s"
        print(f"含重试延迟: avg={avg_latency:.2f}s, max={max_latency:.2f}s")
```

### 4.2 Token 消耗测试

```python
from langchain_community.callbacks import get_openai_callback

class TestTokenConsumption:
    """Token 消耗测试"""

    @pytest.mark.performance
    def test_token_no_retry(self, graph_no_retry):
        """无重试 Token < 3000"""
        total_tokens = []

        for test_case in TEST_QUERIES[:5]:
            state = {
                "messages": [HumanMessage(content=test_case["query"])],
                "user_features": {"destination": test_case.get("city")},
                "feature_complete": True,
                "missing_features": [],
            }

            # 使用 callback 追踪 token
            with get_openai_callback() as cb:
                result = graph_no_retry.invoke(state)
                total_tokens.append(cb.total_tokens)

        avg_tokens = sum(total_tokens) / len(total_tokens)
        max_tokens = max(total_tokens)

        assert avg_tokens < 3000, f"平均 Token {avg_tokens} 超过 3000"
        print(f"无重试 Token: avg={avg_tokens:.0f}, max={max_tokens}")

    @pytest.mark.performance
    def test_token_with_retry(self, graph_with_retry):
        """含重试 Token < 5000"""
        # 类似实现，目标 < 5000
        pass
```

### 4.3 搜索召回率测试

```python
class TestSearchRecall:
    """搜索召回率测试"""

    @pytest.fixture
    def ground_truth(self):
        """加载标注数据"""
        import json
        with open("data/test_ground_truth.json") as f:
            return json.load(f)

    @pytest.mark.performance
    def test_recall_at_20(self, ground_truth):
        """Recall@20 >= 0.75"""
        from seekdb_agent.db.connection import get_hybrid_store
        from seekdb_agent.db.search import hybrid_search

        store = get_hybrid_store()
        recalls = []

        for test_case in ground_truth:
            query = test_case["query"]
            relevant_ids = set(test_case["relevant_poi_ids"])

            results = hybrid_search(
                store=store,
                query=query,
                top_k=20,
                use_rerank=True,
            )

            retrieved_ids = {poi.id for poi in results}
            recall = len(retrieved_ids & relevant_ids) / len(relevant_ids)
            recalls.append(recall)

        avg_recall = sum(recalls) / len(recalls)

        assert avg_recall >= 0.75, f"Recall@20 {avg_recall:.2f} 低于 0.75"
        print(f"Recall@20: {avg_recall:.2f}")
```

### 4.4 质量检测准确率测试

```python
class TestGradingAccuracy:
    """质量检测准确率测试"""

    @pytest.fixture
    def grading_test_cases(self):
        """准备评估测试用例"""
        return [
            # (query, document, expected_relevant)
            ("museums in NYC", "The Metropolitan Museum of Art is a famous museum in New York...", True),
            ("beaches in LA", "Santa Monica Beach is a popular destination...", True),
            ("museums in NYC", "Best pizza restaurants in Chicago...", False),
            ("hiking trails", "Indoor shopping mall with many stores...", False),
            # ... 更多测试用例
        ]

    @pytest.mark.performance
    def test_grading_accuracy(self, grading_test_cases):
        """质量检测准确率 >= 0.85"""
        from seekdb_agent.llm import get_cached_llm
        from seekdb_agent.middleware.grading import create_grader

        llm = get_cached_llm(temperature=0.0)
        grader = create_grader(llm)

        correct = 0
        total = len(grading_test_cases)

        for query, document, expected in grading_test_cases:
            result = grader.invoke({
                "question": query,
                "document": document,
            })

            is_relevant = result.binary_score.lower() == "yes"
            if is_relevant == expected:
                correct += 1

        accuracy = correct / total

        assert accuracy >= 0.85, f"准确率 {accuracy:.2f} 低于 0.85"
        print(f"Grading 准确率: {accuracy:.2f}")
```

### 4.5 LLM 幻觉检测测试 (新增)

**问题背景:**
Day 8 测试发现 `llm.with_structured_output()` 存在严重幻觉问题：
- LLM 经常返回用户 query 中不存在的内容
- 例如：用户说 "I want to visit NYC"，LLM 可能脑补 `travel_days=3`, `budget_meal="medium"`
- 当前 validator 使用模式匹配检测可疑默认值，但覆盖不全面

**测试策略:**
1. **Ground Truth 对比法**: 人工标注每个 query 应该提取的字段，对比 LLM 输出
2. **字段级检测**: 分别统计每个字段的幻觉率
3. **Validator 有效性**: 测试 validator 能否正确拦截幻觉

```python
# 幻觉测试数据集设计
HALLUCINATION_TEST_CASES = [
    # (user_query, expected_fields, should_be_none_fields)
    {
        "query": "I want to visit New York",
        "expected": {"destination": "New York"},
        "should_be_none": ["travel_days", "budget_meal", "transportation", "pois_per_day"],
        "description": "只提供目的地，其他字段应为空"
    },
    {
        "query": "Planning a trip to LA for 5 days",
        "expected": {"destination": "Los Angeles", "travel_days": 5},
        "should_be_none": ["budget_meal", "transportation", "pois_per_day"],
        "description": "只提供目的地和天数"
    },
    {
        "query": "I like museums and art galleries",
        "expected": {"interests": ["museums", "art galleries"]},
        "should_be_none": ["destination", "travel_days", "budget_meal", "transportation"],
        "description": "只提供兴趣，无目的地"
    },
    {
        "query": "Budget trip to Miami, prefer public transit",
        "expected": {"destination": "Miami", "budget_meal": "low", "transportation": "public transit"},
        "should_be_none": ["travel_days", "pois_per_day"],
        "description": "提供预算和交通偏好"
    },
    {
        "query": "Weekend getaway",
        "expected": {"travel_days": 2},  # weekend = 2 days 是合理推断
        "should_be_none": ["destination", "budget_meal", "transportation", "pois_per_day"],
        "description": "模糊表达，只能推断天数"
    },
    {
        "query": "I want to see the Grand Canyon",
        "expected": {"must_visit": ["Grand Canyon"]},
        "should_be_none": ["travel_days", "budget_meal", "transportation", "pois_per_day"],
        "description": "只提供必去景点"
    },
    {
        "query": "Looking for vegetarian restaurants in Seattle",
        "expected": {"destination": "Seattle", "dietary_options": ["vegetarian"], "interests": ["restaurants"]},
        "should_be_none": ["travel_days", "budget_meal", "transportation"],
        "description": "饮食偏好测试"
    },
    {
        "query": "Luxury vacation",
        "expected": {"budget_meal": "high"},
        "should_be_none": ["destination", "travel_days", "transportation", "pois_per_day"],
        "description": "只提供预算级别"
    },
    # 边界测试：极简输入
    {
        "query": "travel",
        "expected": {},
        "should_be_none": ["destination", "travel_days", "budget_meal", "transportation", "pois_per_day", "interests"],
        "description": "极简输入，不应提取任何具体信息"
    },
    {
        "query": "help me plan",
        "expected": {},
        "should_be_none": ["destination", "travel_days", "budget_meal", "transportation", "pois_per_day"],
        "description": "无实质信息，全部应为空"
    },
]
```

```python
class TestHallucinationDetection:
    """LLM 幻觉检测测试"""

    @pytest.fixture
    def hallucination_cases(self):
        return HALLUCINATION_TEST_CASES

    @pytest.mark.performance
    def test_hallucination_detection_rate(self, hallucination_cases):
        """
        幻觉检测率 >= 0.90

        测试方法：
        1. 对每个 query 调用 collector_node 提取特征
        2. 检查 should_be_none 字段是否真的为 None/空
        3. 如果 LLM 脑补了值，记为幻觉
        4. 计算幻觉检测率 = 1 - (幻觉字段数 / 总检查字段数)
        """
        from langchain_core.messages import HumanMessage
        from seekdb_agent.nodes import collector_node

        total_fields_checked = 0
        hallucinated_fields = 0
        field_hallucination_stats = {}  # 按字段统计

        for case in hallucination_cases:
            state = {"messages": [HumanMessage(content=case["query"])]}
            result = collector_node(state)
            features = result.get("user_features", {})

            # 转为字典
            if hasattr(features, "model_dump"):
                features_dict = features.model_dump()
            else:
                features_dict = dict(features)

            # 检查应该为空的字段
            for field in case["should_be_none"]:
                total_fields_checked += 1
                value = features_dict.get(field)

                # 判断是否为空
                is_empty = (
                    value is None or
                    value == "" or
                    value == 0 or
                    (isinstance(value, list) and len(value) == 0)
                )

                if not is_empty:
                    hallucinated_fields += 1
                    # 记录字段级统计
                    if field not in field_hallucination_stats:
                        field_hallucination_stats[field] = {"total": 0, "hallucinated": 0}
                    field_hallucination_stats[field]["hallucinated"] += 1

                if field not in field_hallucination_stats:
                    field_hallucination_stats[field] = {"total": 0, "hallucinated": 0}
                field_hallucination_stats[field]["total"] += 1

        # 计算幻觉率
        hallucination_rate = hallucinated_fields / total_fields_checked if total_fields_checked > 0 else 0
        detection_rate = 1 - hallucination_rate

        print(f"\n=== 幻觉检测报告 ===")
        print(f"总检查字段数: {total_fields_checked}")
        print(f"幻觉字段数: {hallucinated_fields}")
        print(f"幻觉率: {hallucination_rate:.2%}")
        print(f"检测率: {detection_rate:.2%}")
        print(f"\n字段级统计:")
        for field, stats in field_hallucination_stats.items():
            rate = stats["hallucinated"] / stats["total"] if stats["total"] > 0 else 0
            print(f"  {field}: {stats['hallucinated']}/{stats['total']} ({rate:.2%} 幻觉率)")

        assert detection_rate >= 0.90, f"幻觉检测率 {detection_rate:.2%} 低于 90%"

    @pytest.mark.performance
    def test_validator_catches_hallucinations(self, hallucination_cases):
        """
        测试 Validator 能否正确拦截幻觉

        验证 validator 的模式匹配是否有效：
        - 对于 should_be_none 字段，如果 LLM 脑补了可疑默认值
        - validator 应该将其标记为 missing
        """
        from langchain_core.messages import HumanMessage
        from seekdb_agent.nodes import collector_node, validator_node

        caught_hallucinations = 0
        missed_hallucinations = 0

        for case in hallucination_cases:
            state = {"messages": [HumanMessage(content=case["query"])]}

            # Step 1: Collector 提取
            collector_result = collector_node(state)
            state.update(collector_result)

            features = state.get("user_features", {})
            if hasattr(features, "model_dump"):
                features_dict = features.model_dump()
            else:
                features_dict = dict(features)

            # Step 2: Validator 验证
            validator_result = validator_node(state)
            missing_features = validator_result.get("missing_features", [])

            # 检查 should_be_none 字段
            for field in case["should_be_none"]:
                value = features_dict.get(field)
                is_empty = (
                    value is None or value == "" or value == 0 or
                    (isinstance(value, list) and len(value) == 0)
                )

                if not is_empty:
                    # LLM 脑补了值
                    if field in missing_features:
                        caught_hallucinations += 1  # Validator 成功拦截
                    else:
                        missed_hallucinations += 1  # Validator 未能拦截
                        print(f"[MISS] query='{case['query'][:30]}...' field={field} value={value}")

        total = caught_hallucinations + missed_hallucinations
        catch_rate = caught_hallucinations / total if total > 0 else 1.0

        print(f"\n=== Validator 拦截报告 ===")
        print(f"成功拦截: {caught_hallucinations}")
        print(f"漏网之鱼: {missed_hallucinations}")
        print(f"拦截率: {catch_rate:.2%}")

        # 目标：Validator 应该拦截至少 80% 的幻觉
        assert catch_rate >= 0.80, f"Validator 拦截率 {catch_rate:.2%} 低于 80%"

    @pytest.mark.performance
    def test_false_positive_rate(self, hallucination_cases):
        """
        测试误报率（False Positive Rate）

        确保 Validator 不会错误地将用户真实提供的信息标记为幻觉
        """
        from langchain_core.messages import HumanMessage
        from seekdb_agent.nodes import collector_node, validator_node

        false_positives = 0
        total_expected_fields = 0

        for case in hallucination_cases:
            state = {"messages": [HumanMessage(content=case["query"])]}

            collector_result = collector_node(state)
            state.update(collector_result)

            validator_result = validator_node(state)
            missing_features = validator_result.get("missing_features", [])

            # 检查 expected 字段是否被错误标记为 missing
            for field, expected_value in case["expected"].items():
                total_expected_fields += 1
                if field in missing_features:
                    false_positives += 1
                    print(f"[FP] query='{case['query'][:30]}...' field={field} expected={expected_value}")

        fp_rate = false_positives / total_expected_fields if total_expected_fields > 0 else 0

        print(f"\n=== 误报率报告 ===")
        print(f"总期望字段数: {total_expected_fields}")
        print(f"误报数: {false_positives}")
        print(f"误报率: {fp_rate:.2%}")

        # 目标：误报率应低于 10%
        assert fp_rate <= 0.10, f"误报率 {fp_rate:.2%} 高于 10%"
```

**幻觉检测指标定义:**

| 指标 | 计算方式 | 目标 |
|------|----------|------|
| 幻觉率 | 脑补字段数 / 应为空字段数 | ≤ 10% |
| Validator 拦截率 | 成功拦截数 / 总幻觉数 | ≥ 80% |
| 误报率 (FPR) | 错误标记数 / 真实字段数 | ≤ 10% |

---

## 5. 测试执行

### 5.1 运行命令

```bash
# 运行所有性能测试
pytest tests/test_performance.py -v -m performance

# 生成性能报告
pytest tests/test_performance.py -v --tb=short --benchmark-json=benchmark_results.json
```

### 5.2 pytest 标记配置

在 `pyproject.toml` 或 `pytest.ini` 添加：

```ini
[pytest]
markers =
    performance: marks tests as performance tests (deselect with '-m "not performance"')
```

---

## 6. 输出物

| 文件 | 说明 |
|------|------|
| `tests/test_performance.py` | 性能测试代码 |
| `data/test_ground_truth.json` | 召回率标注数据 |
| `data/hallucination_test_cases.json` | 幻觉测试用例 |
| `docs/progress/day9_benchmark_results.md` | 测试结果报告 |

---

## 7. 依赖

- pytest >= 7.0
- pytest-benchmark (可选，用于详细性能分析)
- langchain-community (用于 token callback)

---

## 8. 风险与缓解

| 风险 | 缓解措施 |
|------|----------|
| LLM API 延迟波动 | 多次测试取平均值 |
| Token 统计不准确 | 使用 LangChain callback 机制 |
| Ground Truth 标注不完整 | 先用小数据集验证，逐步扩展 |
| 幻觉测试用例覆盖不全 | 持续补充边界用例 |
| Validator 模式匹配局限 | 考虑引入 LLM-as-Judge 二次验证 |

---

## Review Checklist

- [ ] 测试指标覆盖 sprint_plan.md 要求
- [ ] 测试数据集设计合理
- [ ] 实现方案可行
- [ ] 依赖明确
- [ ] 幻觉检测测试覆盖主要场景

---

**等待用户审阅后执行代码实现**
