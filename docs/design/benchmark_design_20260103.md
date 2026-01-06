# CRAG-TravelPlanner Benchmark Design
> Timestamp: 2026-01-03
> Status: Reviewd

## 1. Benchmark Objectives

评估 CRAG Travel Agent 的三大核心能力：
1. **检索质量** - Hybrid Search 的精准度与召回率
2. **CRAG自纠正效果** - 质量评估与回退机制的有效性
3. **端到端性能** - 延迟、成本与用户满意度

---

## 2. Evaluation Dimensions

### 2.1 Retrieval Quality Metrics

| Metric | Description | Target |
|--------|-------------|--------|
| Recall@K | Top-K结果中相关POI比例 | ≥ 0.75 |
| Precision@K | 返回结果中相关比例 | ≥ 0.80 |
| MRR | Mean Reciprocal Rank | ≥ 0.70 |
| NDCG@10 | 排序质量评估 | ≥ 0.65 |

**Hybrid Search 对比实验:**
- Vector-only vs Full-text-only vs Hybrid (40/30/30)
- 不同权重配置对旅游场景的影响

### 2.2 CRAG Self-Correction Metrics

| Metric | Description | Target |
|--------|-------------|--------|
| Quality Detection Accuracy | 正确识别 good/poor/irrelevant | ≥ 0.85 |
| Fallback Trigger Rate | Gemini 回退触发频率 | 10-20% |
| Correction Improvement | 纠正后答案质量提升 | ≥ 20% |

### 2.3 Query Refinement Metrics

| Metric | Description | Target |
|--------|-------------|--------|
| Refinement Success Rate | 修正后检索质量提升比例 | ≥ 0.60 |
| Error Diagnosis Accuracy | 正确识别失败原因 | ≥ 0.80 |
| Avg Retry Count | 平均重试次数 | ≤ 1.5 |
| Refinement→Fallback Rate | 修正失败后触发Fallback | ≤ 40% |

**失败分类 Taxonomy:**
| Error Type | Refinement Strategy |
|------------|---------------------|
| 结果太少 (<3) | 放宽约束，扩大搜索范围 |
| 结果不相关 | 提取核心意图，重构 query |
| 语义理解偏差 | 切换 search mode |
| 地点不存在 | 模糊匹配/同义词替换 |

### 2.4 User Feature Extraction

| Metric | Description | Target |
|--------|-------------|--------|
| Feature Completeness | Required字段收集完整率 | ≥ 0.95 |
| Extraction Accuracy | 从自然语言提取偏好准确度 | ≥ 0.90 |
| Conversation Turns | 平均对话轮次收集完整信息 | ≤ 3 |

### 2.5 End-to-End Performance

| Metric | Description | Target |
|--------|-------------|--------|
| E2E Latency (no retry) | 无重试时查询到响应时间 | ≤ 30s  |
| E2E Latency (with retry) | 含重试时查询到响应时间 | ≤ 60s  |
| Token Cost (no retry) | 无重试时单次查询token消耗 | ≤ 3000 |
| Token Cost (with retry) | 含重试时单次查询token消耗 | ≤ 8000 |
| LLM-as-Judge Score | 自动化质量评估 (1-5) | ≥ 4.0  |

---

## 3. Test Dataset Design

### 3.1 Query Categories (共100条测试查询)

| Category | Count | Example |
|----------|-------|---------|
| 具体目的地 | 20 | "杭州西湖附近有什么好玩的？" |
| 模糊偏好 | 25 | "想找个安静的海边度假" |
| 多约束条件 | 25 | "3天2000预算，带老人的北京游" |
| 边界测试 | 15 | "外星球旅游推荐" (无效查询) |
| 多轮对话 | 15 | 需多轮交互收集完整信息 |

### 3.2 Ground Truth 标注

每条查询标注：
- **Relevant POIs**: 相关景点列表 (用于检索评估)
- **Expected Features**: 应提取的用户偏好
- **Quality Label**: 预期CRAG质量判断
- **Reference Answer**: 参考答案 (用于生成质量评估)

---

## 4. Benchmark Pipeline

```
┌───────────────────────────────────────────────────────┐
│                 Benchmark Runner                       │
├───────────────────────────────────────────────────────┤
│  1. Load Test Dataset                                 │
│  2. For each query:                                   │
│     ├─ Run Agent Pipeline                             │
│     ├─ Capture Intermediate States                    │
│     │   - extracted_features                          │
│     │   - search_results                              │
│     │   - quality_assessment                          │
│     │   - error_diagnosis (NEW)                       │
│     │   - refined_query (NEW)                         │
│     │   - retry_count (NEW)                           │
│     │   - fallback_triggered                          │
│     └─ Record final_response                          │
│  3. Compute Metrics                                   │
│  4. Generate Report                                   │
└───────────────────────────────────────────────────────┘

Agent Pipeline with Query Refinement:
┌─────────────────────────────────────────────────────────┐
│ Search → Evaluator → [poor] → QueryRefiner → Search    │
│                         ↓            ↓                  │
│                      [good]    [max_retry=2]            │
│                         ↓            ↓                  │
│                     Generate    Fallback (Gemini)       │
└─────────────────────────────────────────────────────────┘
```

---

## 5. Automated Evaluation Methods

### 5.1 Retrieval Evaluation
```python
# 使用标注的 relevant_pois 计算
recall = len(retrieved & relevant) / len(relevant)
precision = len(retrieved & relevant) / len(retrieved)
```

### 5.2 LLM-as-Judge (生成质量)
使用独立LLM评估生成答案：
- Relevance: 答案与查询相关性 (1-5)
- Completeness: 信息完整性 (1-5)
- Accuracy: 事实准确性 (1-5)
- Helpfulness: 实用性 (1-5)

### 5.3 Feature Extraction Evaluation
```python
# 对比提取特征与标注特征
accuracy = matched_features / total_expected_features
```

---

## 6. Baseline Comparisons

| System | Description |
|--------|-------------|
| Naive RAG | Vector search only, no CRAG |
| CRAG-Vector | CRAG + Vector search |
| CRAG-Hybrid | CRAG + Hybrid search (本系统) |
| Direct LLM | 无检索，纯LLM生成 |

---

## 7. Implementation Roadmap

### Phase 1: Dataset Preparation
- [ ] 创建100条测试查询
- [ ] 标注Ground Truth
- [ ] 构建POI测试数据库

### Phase 2: Metric Implementation
- [ ] 检索质量计算模块
- [ ] LLM-as-Judge评估模块
- [ ] 特征提取评估模块

### Phase 3: Benchmark Runner
- [ ] 状态捕获机制
- [ ] 批量测试执行
- [ ] 报告生成

### Phase 4: Baseline Systems
- [ ] 实现对比系统
- [ ] 运行对比实验
- [ ] 结果分析

---

## 8. Output Artifacts

1. **benchmark_results.json** - 原始测试结果
2. **metrics_report.md** - 指标汇总报告
3. **comparison_chart.png** - 系统对比可视化
4. **error_analysis.md** - 失败案例分析

---

## Review Checklist

- [ ] Metrics 覆盖全面？
- [ ] 测试数据量是否足够？
- [ ] 评估方法是否可行？
- [ ] 目标值设定是否合理？
