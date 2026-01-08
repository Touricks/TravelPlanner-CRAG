# Day 5 Middleware 单元测试进度报告
> Timestamp: 2026-01-06
> Status: In Progress

## 1. 测试设计依据

基于 `docs/design/benchmark_design_20260103.md` 第二节 Evaluation Dimensions：

| 指标类别 | 对应 Middleware | 目标值 |
|---------|----------------|--------|
| 2.2 Quality Detection Accuracy | grading.py | ≥ 0.85 |
| 2.2 Fallback Trigger Rate | fallback.py | 10-20% |
| 2.3 Refinement Success Rate | refiner.py | ≥ 0.60 |
| 2.3 Error Diagnosis Accuracy | refiner.py | ≥ 0.80 |
| 2.3 Avg Retry Count | refiner.py | ≤ 1.5 |

---

## 2. 已完成测试 (tests/test_middleware.py)

### 2.1 DocumentGradingMiddleware (4 tests)

| 测试用例 | 覆盖场景 | 状态 |
|---------|---------|------|
| `test_before_model_no_pending` | 无暂存结果返回 None | ✅ |
| `test_before_model_with_pending_good` | good 评估结果正确应用 | ✅ |
| `test_before_model_with_pending_poor` | poor 评估结果正确应用 | ✅ |
| `test_pending_cleared_after_apply` | 暂存清空避免重复应用 | ✅ |

### 2.2 QueryRefinerMiddleware (6 tests)

| 测试用例 | 覆盖场景 | 状态 |
|---------|---------|------|
| `test_trigger_condition_quality_poor` | 触发条件满足时正确修正 | ✅ |
| `test_no_trigger_when_quality_good` | quality=good 不触发 | ✅ |
| `test_no_trigger_when_max_retry_reached` | 达到 max_retry 不触发 | ✅ |
| `test_no_trigger_when_error_type_none` | error_type=None 不触发 | ✅ |
| `test_retry_count_increment` | retry_count 正确递增 | ✅ |
| `test_tried_queries_accumulation` | tried_queries 累积 | ✅ |

### 2.3 FallbackMiddleware (7 tests)

| 测试用例 | 覆盖场景 | 状态 |
|---------|---------|------|
| `test_trigger_condition_all_met` | 所有条件满足触发 fallback | ✅ |
| `test_no_trigger_when_quality_good` | quality=good 不触发 | ✅ |
| `test_no_trigger_when_retry_not_exhausted` | retry 未耗尽不触发 | ✅ |
| `test_no_trigger_when_already_triggered` | 已触发不重复 | ✅ |
| `test_format_existing_pois` | POI 格式化 | ✅ |
| `test_format_empty_pois` | 空 POI 处理 | ✅ |
| `test_fallback_includes_user_features` | 用户特征传入 | ✅ |

### 2.4 集成条件测试 (2 tests)

| 测试用例 | 覆盖场景 | 状态 |
|---------|---------|------|
| `test_refiner_to_fallback_transition` | Refiner→Fallback 转换 | ✅ |
| `test_first_retry_triggers_refiner_not_fallback` | 首次重试只触发 Refiner | ✅ |

---

## 3. 暂时无法单元测试的部分

### 3.1 wrap_tool_call Hook (grading.py)

**原因：** 需要真实的 `ToolCallRequest` 和 `ToolMessage` 对象，且依赖 LangGraph Runtime 内部机制。

**影响指标：** Quality Detection Accuracy

**建议方案：**
```
选项 A: 集成测试 - 构建完整 Agent 执行流程
选项 B: Mock ToolCallRequest - 需要深入了解 LangGraph 内部结构
选项 C: 端到端测试 - 在 Benchmark Phase 3 实现
```

**推荐：** 选项 C，在 Benchmark Pipeline 中统一验证

### 3.2 LLM 实际响应质量

**原因：** 单元测试使用 Mock，无法验证真实 LLM 输出质量。

**影响指标：**
- Refinement Success Rate
- Error Diagnosis Accuracy
- Correction Improvement

**建议方案：**
```
选项 A: 使用 LangSmith 追踪真实调用
选项 B: 创建 Golden Dataset 进行回归测试
选项 C: Benchmark Runner 批量评估
```

**推荐：** 在 Phase 2 Metric Implementation 中实现

### 3.3 Gemini 联网搜索能力

**原因：** Gemini 的联网搜索是外部能力，无法 Mock 验证。

**影响指标：** Fallback Trigger Rate, Correction Improvement

**建议方案：** 端到端测试 + 人工抽样评估

---

## 4. 测试覆盖率目标

| 模块 | 当前覆盖 | 目标覆盖 | 差距 |
|------|---------|---------|------|
| middleware/grading.py | ~40% | 80% | wrap_tool_call |
| middleware/refiner.py | ~70% | 90% | LLM 响应 |
| middleware/fallback.py | ~60% | 80% | Gemini 调用 |

---

## 5. 下一步行动

### 短期 (Day 5-6)
- [ ] 运行 `make check` 验证当前测试
- [ ] 补充 `tools/search.py` 单元测试
- [ ] 补充 `nodes/generator.py` 单元测试

### 中期 (Benchmark Phase 2)
- [ ] 实现检索质量计算模块
- [ ] 实现 LLM-as-Judge 评估模块
- [ ] 创建 Golden Dataset

### 长期 (Benchmark Phase 3)
- [ ] 状态捕获机制
- [ ] 批量测试执行
- [ ] wrap_tool_call 集成测试

---

## 6. 测试命令

```bash
# 运行 middleware 测试
pytest tests/test_middleware.py -v

# 运行全部测试并检查覆盖率
make check

# 仅运行特定测试类
pytest tests/test_middleware.py::TestQueryRefinerMiddleware -v
```