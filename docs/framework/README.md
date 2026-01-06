# CRAG Agent 开发文档索引
> 创建时间: 2026-01-03
> 目的：快速定位开发所需的关键文档

---

## 📋 文档层级结构

```
docs/
├── design/              # 设计文档（已完成，只读参考）
├── core/                # 核心技术文档（开发必读）
├── progress/            # 进度追踪（动态更新）
└── framework/           # 本索引
errorlog/ # 存储llm出错时的修复方案
```

---

## 🔥 开发必读文档（按优先级）

### 1. 立即开始前必读

| 文档 | 路径 | 用途 | 何时查阅 |
|------|------|------|---------|
| **Sprint计划** | `docs/progress/sprint_plan.md` | 每日任务清单 | 每天开始工作前 |
| **实施路线图** | `docs/core/implementation_roadmap_20260103.md` | 完整技术实现指南 | 开始每个Phase前 |

### 2. 技术参考文档

| 文档 | 路径 | 用途 | 何时查阅 |
|------|------|------|---------|
| **SeekDB使用指南** | `docs/core/seekdb_usage_guide_20260103.md` | SeekDB Hybrid Search和TF-IDF Encoder | Day 3实现时 |
| **Middleware测试分析** | `docs/core/middleware_testing_analysis.md` | 工厂模式和测试策略 | Day 5-6实现时 |
| **接口设计** | `docs/design/crag_service_interface_20260103.md` | FastAPI接口规范 | Day 7-8 API开发时 |

### 3. 设计参考（只读）

| 文档 | 路径 | 用途 |
|------|------|------|
| **Agent设计** | `docs/design/crag_seekdb_agent_design_20251231.md` | 原始架构设计 |
| **Benchmark设计** | `docs/design/benchmark_design_20260103.md` | 测试指标定义 |
| **框架对比** | `docs/design/framework_comparison_20260103.md` | LangGraph vs Middleware决策 |
| **Retry/Fallback策略** | `docs/design/retry_fallback_strategy_20260103.md` | 技术层vs业务层重试 |

### 4. 历史记录（可选）

| 文档 | 路径 | 用途 |
|------|------|------|
| 变更记录 | `docs/progress/roadmap_updates_20260103.md` | 记录SeekDB发现后的调整 |
| 工厂模式更新 | `docs/progress/update_factory_pattern_20260103.md` | 工厂模式决策记录 |

---

## 🚀 开发工作流

### Phase 0: 环境准备（Day 1-2）

**查阅文档：**
1. `sprint_plan.md` → Day 1-2任务
2. `implementation_roadmap.md` → Section 0.1-0.6

**关键输出：**
- 数据库部署
- LLM环境配置
- POI数据导入

---

### Phase 1: 核心开发（Day 3-6）

#### Day 3: TF-IDF + SeekDB

**查阅文档：**
1. ✅ `sprint_plan.md` → Day 3任务
2. ✅ `seekdb_usage_guide.md` → Section 2（TF-IDF Encoder）
3. ✅ `implementation_roadmap.md` → Section 1.2
4. 参考：`RAGdatabase/oceanbase/example/05-hybrid-search.ipynb`

**关键输出：**
- `seekdb_agent/db/sparse_encoder.py`
- `seekdb_agent/db/hybrid_search.py`

#### Day 4: Prompts + Collector/Validator

**查阅文档：**
1. ✅ `sprint_plan.md` → Day 4任务
2. ✅ `implementation_roadmap.md` → Section 1.3-1.4.1

**关键输出：**
- `seekdb_agent/prompts/*.py`
- `seekdb_agent/nodes/collector.py`
- `seekdb_agent/nodes/validator.py`

#### Day 5: Middleware + 剩余节点

**查阅文档：**
1. ✅ `sprint_plan.md` → Day 5任务
2. ✅ `middleware_testing_analysis.md` → Section "推荐方案B"
3. ✅ `implementation_roadmap.md` → Section 1.4.2（Middleware实现）
4. ✅ `seekdb_usage_guide.md` → Section 3（CRAG Middleware）
5. 参考：`RAGdatabase/oceanbase/example/04-corrective-rag.ipynb`

**关键输出：**
- `seekdb_agent/middleware/grading.py`
- `seekdb_agent/middleware/refiner.py`
- `seekdb_agent/middleware/fallback.py`
- `seekdb_agent/agents/search_agent.py`（工厂函数）
- `seekdb_agent/tools/search.py`

#### Day 6: LangGraph混合工作流

**查阅文档：**
1. ✅ `sprint_plan.md` → Day 6任务
2. ✅ `implementation_roadmap.md` → Section 1.5
3. ✅ `middleware_testing_analysis.md` → 使用示例

**关键输出：**
- `seekdb_agent/graph.py`
- `tests/test_integration.py`
- `tests/test_agent_factory.py`

---

### Phase 2: API服务（Day 7-8）

#### Day 7-8: FastAPI

**查阅文档：**
1. ✅ `sprint_plan.md` → Day 7-8任务
2. ✅ `crag_service_interface_20260103.md` → 所有API定义
3. ✅ `implementation_roadmap.md` → Section 2.1-2.2
4. ✅ `middleware_testing_analysis.md` → Testing API使用工厂函数

**关键输出：**
- `seekdb_agent/api/main.py`
- `seekdb_agent/api/schemas.py`
- `seekdb_agent/api/routers/chat.py`
- `seekdb_agent/api/routers/search.py`
- `seekdb_agent/api/routers/test.py`（6个testing endpoints）

---

### Phase 3: 测试优化（Day 9）

**查阅文档：**
1. ✅ `sprint_plan.md` → Day 9任务
2. ✅ `benchmark_design_20260103.md` → 所有指标定义
3. ✅ `implementation_roadmap.md` → Section 3

**关键输出：**
- 性能测试验证Benchmark目标
- 优化搜索和LLM调用

---

### Phase 4: 部署（Day 10）

**查阅文档：**
1. ✅ `sprint_plan.md` → Day 10任务
2. ✅ `implementation_roadmap.md` → Section 4

**关键输出：**
- Docker配置
- CI/CD配置

---

## 📚 外部参考（RAGdatabase）

### OceanBase示例（必读）

| 文件 | 用途 | 何时查阅 |
|------|------|---------|
| `RAGdatabase/oceanbase/example/05-hybrid-search.ipynb` | TF-IDF Encoder实现 | Day 3 |
| `RAGdatabase/oceanbase/example/04-corrective-rag.ipynb` | CRAG Middleware实现 | Day 5 |

### LangChain文档

| 文件 | 用途 | 何时查阅 |
|------|------|---------|
| `RAGdatabase/langchain/agents.md` | Agent基础 | Day 5-6 |
| `RAGdatabase/langchain/builtin_middleware.md` | Middleware模式 | Day 5 |
| `RAGdatabase/langchain/structured_output.md` | Grader实现 | Day 5 |

---

## 🔍 快速查找指南

### 我想找...

**架构图**
- 完整流程：`crag_seekdb_agent_design_20251231.md` Section 3
- 混合架构：`implementation_roadmap.md` Section 1.5

**代码示例**
- TF-IDF Encoder：`seekdb_usage_guide.md` Section 2.1
- Middleware：`seekdb_usage_guide.md` Section 3.2-3.4
- 工厂函数：`middleware_testing_analysis.md` Section "方案B"
- API Schemas：`crag_service_interface_20260103.md` Section 3-5

**测试方法**
- 单元测试：`sprint_plan.md` 每个Day的测试清单
- 集成测试：`sprint_plan.md` Day 6下午
- Benchmark：`benchmark_design_20260103.md` Section 4-7
- 工厂函数测试：`middleware_testing_analysis.md` "单元测试"部分

**性能目标**
- E2E延迟：`benchmark_design_20260103.md` Section 2.5
- Hybrid Search：`implementation_roadmap.md` Section 1.2任务清单

**环境配置**
- 数据库：`implementation_roadmap.md` Section 0.1-0.2
- LLM：`implementation_roadmap.md` Section 0.4
- 依赖：`implementation_roadmap.md` Section 0.5

---

## 💡 使用建议

### 每日工作流程

1. **早上开始**
   - 打开 `sprint_plan.md`
   - 查看当天任务清单
   - 确认输出物要求

2. **开始实现**
   - 查阅 `implementation_roadmap.md` 对应Section
   - 参考 `seekdb_usage_guide.md` 或 `middleware_testing_analysis.md`
   - 复制代码示例（从notebook或文档）

3. **遇到问题**
   - 架构问题 → `crag_seekdb_agent_design_20251231.md`
   - 接口问题 → `crag_service_interface_20260103.md`
   - 测试问题 → `middleware_testing_analysis.md`

4. **完成任务**
   - 更新 `sprint_plan.md` 勾选checkbox
   - 填写每日总结

---

## 🎯 关键决策记录

| 决策 | 文档 | 章节 |
|------|------|------|
| 使用SeekDB内置功能 | `roadmap_updates_20260103.md` | Section 2 |
| 采用混合架构 | `framework_comparison_20260103.md` | Section 3 |
| 工厂模式设计 | `middleware_testing_analysis.md` | Section "方案B" |
| 分层Retry策略 | `retry_fallback_strategy_20260103.md` | Section 1 |

---

## 📌 重要提示

1. **优先级顺序：**
   - Sprint计划 > 实施路线图 > 使用指南 > 设计文档

2. **代码复用原则：**
   - TF-IDF Encoder：直接从 `05-hybrid-search.ipynb` 复制
   - Middleware：参考 `04-corrective-rag.ipynb` 改造
   - 不要重新发明轮子

3. **文档更新：**
   - 只更新 `sprint_plan.md`（每日进度）
   - 其他文档为只读参考

4. **压缩后的工作流：**
   - 本文档作为入口
   - 按需查阅具体技术文档
   - 减少上下文切换

---

**准备开始Phase 0！** 🚀

下一步：查阅 `sprint_plan.md` Day 1任务，开始环境准备。
