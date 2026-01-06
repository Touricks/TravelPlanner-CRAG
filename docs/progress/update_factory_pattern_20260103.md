# 工厂模式架构更新总结
> 日期: 2026-01-03
> 原因: 提升测试便利性和middleware组合灵活性

---

## 更新原因

**问题：** 3个middleware打包在一个create_agent里，测试不便
- ❌ 无法隔离测试单个middleware
- ❌ Testing API无法灵活组合
- ❌ 调试困难

**解决方案：** 引入工厂模式

---

## 核心变更

### 1. 新增文件结构

```diff
seekdb_agent/
+├── agents/                      # NEW: Agent工厂
+│   └── search_agent.py          # create_search_agent()工厂函数
+├── tools/                       # NEW: LangChain Tools
+│   └── search.py                # search_pois工具
├── middleware/
│   ├── grading.py
│   ├── refiner.py
│   └── fallback.py
```

### 2. 工厂函数签名

```python
def create_search_agent(
    include_grading: bool = True,
    include_refiner: bool = True,
    include_fallback: bool = True,
    max_retry: int = 2,
) -> Agent:
    """工厂函数：按需组合middleware"""
    middleware = []
    if include_grading: middleware.append(DocumentGradingMiddleware(...))
    if include_refiner: middleware.append(QueryRefinerMiddleware(...))
    if include_fallback: middleware.append(FallbackMiddleware(...))

    return create_agent(..., middleware=middleware)
```

### 3. 使用场景

**生产环境（默认全功能）：**
```python
# graph.py
def search_agent_node(state):
    agent = create_search_agent()  # 默认全部启用
    return agent.invoke(state)
```

**Testing API（灵活组合）：**
```python
# /test/evaluate - 只评估质量
@app.post("/api/v1/test/evaluate")
async def test_evaluate(req):
    agent = create_search_agent(
        include_grading=True,
        include_refiner=False,
        include_fallback=False
    )
    return agent.invoke(...)

# /test/refine - 评估+修正，无fallback
@app.post("/api/v1/test/refine")
async def test_refine(req):
    agent = create_search_agent(
        include_grading=True,
        include_refiner=True,
        include_fallback=False,
        max_retry=1
    )
    return agent.invoke(...)
```

**调试（逐个启用）：**
```python
# 只测grading
agent = create_search_agent(include_grading=True, include_refiner=False, ...)

# 加上refiner
agent = create_search_agent(include_grading=True, include_refiner=True, ...)
```

---

## 文档更新清单

### ✅ implementation_roadmap_20260103.md

**Section 目录结构:**
- 添加 `agents/` 和 `tools/` 文件夹

**Section 1.5 LangGraph混合工作流构建:**
- 添加 `seekdb_agent/tools/search.py`（search_pois工具定义）
- 添加 `seekdb_agent/agents/search_agent.py`（工厂函数完整实现）
- 更新 `seekdb_agent/graph.py`（使用工厂函数）
- 更新任务清单：
  - 创建tools/search.py
  - 创建agents/search_agent.py
  - 测试工厂函数灵活性
  - 验证Testing API可以灵活组合

### ✅ sprint_plan.md

**Day 5 下午任务:**
- 添加：创建 `seekdb_agent/tools/search.py`
- 添加：创建 `seekdb_agent/agents/search_agent.py`（工厂函数）
- 更新输出物：create_search_agent工厂函数（关键）
- 添加工厂模式优势说明

**Day 6 上午任务:**
- 更新search_agent节点创建方式（使用工厂函数）
- 添加架构说明中的工厂函数支持测试场景示例

**Day 6 下午任务:**
- 添加：创建 `tests/test_agent_factory.py`（工厂函数测试）
- 添加4个测试场景验证middleware组合

---

## 架构优势对比

| 维度 | 原方案（打包） | 新方案（工厂） |
|------|---------------|---------------|
| **测试隔离** | ❌ 无法隔离 | ✅ 完全可控 |
| **Testing API** | ❌ 难实现 | ✅ 完美支持 |
| **调试便利** | ❌ 困难 | ✅ 容易 |
| **生产代码** | ⭐⭐⭐ 简洁 | ⭐⭐ 较简洁（多一层工厂） |
| **维护性** | ⭐⭐ 中等 | ⭐⭐⭐ 好（单一职责） |

---

## 实施影响

### Day 5增加的工作量
- 创建tools/search.py（+10分钟）
- 创建agents/search_agent.py（+30分钟）
- **总计：+40分钟**（在0.5天内可完成）

### Day 6增加的工作量
- 创建test_agent_factory.py（+30分钟）
- **总计：+30分钟**（在1天内可完成）

### 收益
- ✅ 满足所有Testing API需求（无需后期返工）
- ✅ 支持灵活调试（开发阶段省时）
- ✅ 代码可维护性提升

---

## 下一步

### 开发阶段（Day 5-6）
1. Day 5下午：实现工厂函数
2. Day 6上午：使用工厂函数构建Graph
3. Day 6下午：测试工厂函数灵活性

### 测试阶段（Day 9）
- 验证Testing API可以使用工厂函数
- 确认Benchmark所有测试场景可实现

### API开发阶段（Day 7-8）
- Testing API使用工厂函数灵活组合middleware
- Production API使用默认配置（全功能）

---

## 参考文档

- 详细分析：`docs/core/middleware_testing_analysis.md`
- 实施路线图：`docs/core/implementation_roadmap_20260103.md`
- Sprint计划：`docs/progress/sprint_plan.md`

---

**状态：** ✅ 文档已更新，准备开始实施
