# Day 9 工作进度
> 日期: 2026-01-09
> 状态: In Progress
> 任务: 性能测试 + 优化

---

## 已完成工作

### 1. UserFeatures 重构：TypedDict → Pydantic

**背景：** Day 8 测试发现 `llm.with_structured_output()` 需要 Pydantic Model，而原 `UserFeatures` 是 TypedDict，导致需要额外的类型转换代码。

**改动文件：**

| 文件 | 改动内容 |
|------|----------|
| `seekdb_agent/state.py` | UserFeatures 改为 Pydantic BaseModel，使用 ConfigDict |
| `seekdb_agent/nodes/collector.py` | 删除转换代码，直接使用 UserFeatures |
| `seekdb_agent/nodes/validator.py` | 添加 `_get_features_dict()` 辅助函数 |
| `seekdb_agent/nodes/ask_user.py` | 适配 Pydantic，使用 `model_dump()` |
| `seekdb_agent/middleware/refiner.py` | 适配 Pydantic |
| `seekdb_agent/middleware/fallback.py` | 适配 Pydantic |
| `seekdb_agent/db/search.py` | 使用属性访问替代字典下标 |
| `tests/test_nodes.py` | 更新测试断言使用属性访问 |

**新 UserFeatures 定义：**
```python
class UserFeatures(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    destination: str | None = Field(default=None)
    interests: list[str] = Field(default_factory=list)
    travel_days: int | None = Field(default=None)
    budget_meal: str | None = Field(default=None)
    price_preference: str | None = Field(default=None)
    transportation: str | None = Field(default=None)
    pois_per_day: int | None = Field(default=None)
    must_visit: list[str] = Field(default_factory=list)
    dietary_options: list[str] = Field(default_factory=list)
```

**优势：**
- 消除 TypedDict ↔ Pydantic 转换层
- 支持 `llm.with_structured_output(UserFeatures)` 原生调用
- 运行时类型验证
- 更好的序列化支持 (`.model_dump()`)

---

### 2. Collector LLM 切换：Qwen → Gemini

**背景：** Day 8 测试发现 Qwen 的 `with_structured_output()` 幻觉严重，经常脑补用户未提供的信息。

**改动：**
- 文件: `seekdb_agent/nodes/collector.py`
- 旧 LLM: `ChatOpenAI` (Qwen via OpenAI 兼容协议)
- 新 LLM: `ChatGoogleGenerativeAI` (gemini-3-pro)
- 原 Qwen 实现已注释保留备用

```python
# 新实现
from langchain_google_genai import ChatGoogleGenerativeAI

def _get_llm() -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        model=os.getenv("GEMINI_MODEL", "gemini-3-pro"),
        google_api_key=api_key,
        temperature=0.0,
    )
```

---

### 3. 性能测试设计文档

**文件:** `docs/design/day9_performance_test_design_20260109.md`

**测试指标：**

| 指标 | 目标值 | 说明 |
|------|--------|------|
| E2E延迟（无重试） | < 5s | 单次搜索到响应 |
| E2E延迟（含重试） | < 10s | 包含 CRAG 重试 |
| Token消耗（无重试） | < 3000 | 单次查询 token |
| Token消耗（含重试） | < 5000 | 含重试 token |
| Recall@20 | ≥ 0.75 | 搜索召回率 |
| 质量检测准确率 | ≥ 0.85 | Grading 准确性 |
| **幻觉率** | **≤ 10%** | LLM 脑补字段比例 |
| **Validator 拦截率** | **≥ 80%** | 成功拦截幻觉比例 |
| **误报率** | **≤ 10%** | 错误标记比例 |

**测试架构：**
```
tests/test_performance.py
├── TestE2ELatency              # E2E 延迟测试
├── TestTokenConsumption        # Token 消耗测试
├── TestSearchRecall            # 搜索召回率测试
├── TestGradingAccuracy         # 质量检测准确率测试
├── TestHallucinationDetection  # LLM 幻觉检测测试 (新增)
└── TestBenchmarkReport         # 综合报告生成
```

---

## 测试结果

```bash
pytest tests/test_integration.py tests/test_agent_factory.py \
       tests/test_nodes.py tests/test_middleware.py -v

======================== 64 passed, 1 warning in 2.21s =========================
Coverage: 43%
```

**代码质量检查：**
```bash
black seekdb_agent/ tests/     # ✅ 47 files unchanged
ruff check seekdb_agent/ tests/ # ✅ All checks passed
mypy seekdb_agent/              # ✅ Success: no issues found
```

---

## 待完成工作

- [ ] 实现 `tests/test_performance.py` 性能测试代码
- [ ] 运行 Benchmark 测试并记录结果
- [ ] 数据库查询优化（如需要）
- [ ] LLM 调用优化（如需要）

---

## 遇到的问题

### 1. Pydantic Config 弃用警告
**问题：** `class Config:` 语法在 Pydantic V2 中已弃用
**解决：** 使用 `model_config = ConfigDict(...)` 替代

### 2. TypedDict 不支持 isinstance()
**问题：** mypy 报错 `Cannot use isinstance() with TypedDict type`
**解决：** 改用 Pydantic BaseModel 后问题消失

### 3. 测试使用字典下标访问
**问题：** 测试代码使用 `user_features["destination"]` 访问 Pydantic 属性
**解决：** 更新为 `user_features.destination` 属性访问

---

## 关键决策

1. **统一使用 Pydantic** - 消除类型转换，提高代码一致性
2. **切换到 Gemini** - 减少幻觉问题，待性能测试验证效果
3. **新增幻觉检测测试** - 量化评估 LLM 脑补问题

---

**最后更新:** 2026-01-09
