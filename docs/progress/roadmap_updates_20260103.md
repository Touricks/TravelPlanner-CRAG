# Roadmap & Sprint Plan 更新总结
> 日期: 2026-01-03
> 原因: 发现SeekDB内置Hybrid Search + CRAG Middleware功能

---

## 关键发现

在查阅 `RAGdatabase/oceanbase/` 示例后发现：

1. **SeekDB已内置Hybrid Search** - 无需手动实现RRF融合算法
2. **LangChain v1 提供Middleware模式** - 更优雅的CRAG实现方式
3. **TFIDFEncoder可直接复用** - notebook中有完整实现

---

## 主要变更

### 1. 总体工作量减少

| 阶段 | 原预计 | 新预计 | 减少 |
|------|--------|--------|------|
| Phase 1核心开发 | 3-5天 | 2-3天 | -1~2天 |
| Day 3 Hybrid Search | 1天 | 0.5天 | -0.5天 |

**总工时节省：** 1-2天（约10-20%）

---

### 2. 项目目录结构调整

**新增文件夹：**
```
seekdb_agent/
├── middleware/           # NEW: LangChain v1 Middleware
│   ├── grading.py       # Document quality grading
│   ├── refiner.py       # Query refinement
│   └── fallback.py      # Fallback handling
├── db/
│   ├── sparse_encoder.py  # NEW: TF-IDF encoder (从notebook复用)
│   └── hybrid_search.py   # NEW: SeekDB封装
```

---

### 3. Day 3任务变更详情

#### 原计划（1天，手动实现）

```
全天：数据库查询层
├─ 实现 generate_embedding()
├─ 实现 hybrid_search() 核心逻辑
│  ├─ Semantic搜索（向量相似度）
│  ├─ Keyword搜索（全文检索）
│  └─ RRF融合算法  ← 复杂，需要大量时间
├─ 添加用户特征过滤
└─ 编写搜索功能测试
```

#### 新计划（0.5天，使用SeekDB）

```
上午（0.25天）：TF-IDF Encoder
├─ 从notebook复制TFIDFEncoder类  ← 代码复用
├─ 补充STOPWORDS列表
└─ 测试tokenize和encode

下午（0.25天）：SeekDB封装
├─ 创建 hybrid_search.py
├─ 实现 init_hybrid_store()
│  └─ include_sparse=True, include_fulltext=True
├─ 实现 hybrid_search()
│  └─ 直接调用 advanced_hybrid_search()  ← 一行代码！
├─ 配置权重预设（4种模式）
└─ 测试
```

**关键差异：**
- ❌ **不需要** 手动实现Vector/Keyword/Sparse三种搜索
- ❌ **不需要** 手动实现RRF融合算法
- ✅ **直接调用** SeekDB的 `advanced_hybrid_search()` 方法

---

### 4. 技术栈更新

**新增依赖：**
```toml
[project]
dependencies = [
    "langchain-oceanbase>=0.1.0",  # SeekDB支持
    # ... 其他依赖
]
```

**关键API：**
```python
from langchain_oceanbase.vectorstores import OceanbaseVectorStore

# 初始化（启用三种模态）
hybrid_store = OceanbaseVectorStore(
    include_sparse=True,      # TF-IDF关键词匹配
    include_fulltext=True,    # 精确短语搜索
)

# 搜索（自动RRF融合）
results = hybrid_store.advanced_hybrid_search(
    vector_query=query,
    sparse_query=tfidf_encoder.encode(query),
    fulltext_query=query,
    modality_weights={'vector': 0.4, 'sparse': 0.3, 'fulltext': 0.3},
    k=20
)
```

---

### 5. 架构决策：LangGraph + Middleware混合方案

#### 问题：LangGraph节点 vs Middleware

| 方案 | 优点 | 缺点 |
|------|------|------|
| 纯LangGraph节点 | 工作流可视化，状态机清晰 | 每个节点独立LLM调用，代码冗余 |
| 纯Middleware | 自动拦截，代码简洁 | 工作流隐式，难以可视化 |

#### 推荐：混合方案

```python
# LangGraph定义主流程
workflow = StateGraph(CRAGState)
workflow.add_node("collector", collector_node)
workflow.add_node("validator", validator_node)

# 关键节点使用create_agent（内部用middleware）
def search_evaluate_node(state):
    agent = create_agent(
        tools=[search_pois],
        middleware=[
            DocumentGradingMiddleware(grader),
            QueryRefinerMiddleware(refiner_llm),
            FallbackMiddleware(gemini),
        ]
    )
    return agent.invoke(state)

workflow.add_node("search_evaluate", search_evaluate_node)
```

**优势：**
- ✅ 保留LangGraph可视化
- ✅ 利用Middleware自动拦截
- ✅ 灵活组合

---

## 具体文件变更

### `implementation_roadmap_20260103.md`

**标题变更：**
```diff
- # CRAG Agent 实施路线图
+ # CRAG Agent 实施路线图（已更新）
+ > **重要更新**：利用SeekDB内置Hybrid Search + CRAG middleware
```

**Phase 1标题变更：**
```diff
- ## Phase 1: 核心组件开发（预计3-5天）
+ ## Phase 1: 核心组件开发（预计2-3天，优化后）
+ **重要更新：** 利用SeekDB内置Hybrid Search，工作量减少
```

**Section 1.2完全重写：**
```diff
- ### 1.2 数据库查询层
-   - 手动实现hybrid_search()
-   - 手动实现RRF融合
+ ### 1.2 TF-IDF Sparse Encoder（从notebook复用）
+   - ⚠️ 使用SeekDB内置Hybrid Search
+   - 复制TFIDFEncoder类
+   - 封装advanced_hybrid_search()
+   - 工作量：0.5天（原1天，减少50%）
```

### `sprint_plan.md`

**Day 3变更：**
```diff
- ### Day 3: Hybrid Search实现 (2026-01-06)
- #### 全天：数据库查询层
+ ### Day 3: TF-IDF Encoder + SeekDB配置 (2026-01-06)
+ ⚠️ 重要更新：使用SeekDB内置Hybrid Search，工作量减少50% → 0.5天
+ #### 上午：TF-IDF Sparse Encoder（0.25天）
+ #### 下午：SeekDB Hybrid Search封装（0.25天）
```

**进度追踪表变更：**
```diff
- | Day 3 | Hybrid Search | 1天 | - | ⬜ | - |
+ | Day 3 | TF-IDF + SeekDB配置 | 0.5天 | - | ⬜ | - |
```

---

## 后续待办

### 立即行动

- [ ] 阅读 `RAGdatabase/oceanbase/example/05-hybrid-search.ipynb`
- [ ] 阅读 `RAGdatabase/oceanbase/example/04-corrective-rag.ipynb`
- [ ] 阅读 `docs/core/seekdb_usage_guide_20260103.md`（已创建）

### 开发准备（Day 3执行）

- [ ] 复制TFIDFEncoder类到项目
- [ ] 测试SeekDB advanced_hybrid_search API
- [ ] 决定：纯LangGraph vs 混合方案

### 架构决策待确认

**问题：** 是否使用LangGraph + Middleware混合方案？

| 选项 | 描述 | 工作量 |
|------|------|--------|
| A. 纯LangGraph节点 | 所有节点都是Python函数 | 中等（按原计划） |
| B. 混合方案（推荐） | 主流程用LangGraph，关键节点用create_agent+middleware | 中等偏低 |
| C. 纯Middleware | 完全使用create_agent | 低（但失去可视化） |

**建议：** 选择方案B（混合），理由：
1. 保留LangGraph可视化优势
2. 利用Middleware简化CRAG逻辑
3. 最佳工程实践（关注点分离）

---

## 风险与缓解

### 新增风险

| 风险 | 影响 | 概率 | 缓解措施 |
|------|------|------|----------|
| SeekDB API不稳定 | 中 | 低 | 提前测试，准备降级方案（手动实现） |
| Middleware学习曲线 | 中 | 中 | 先阅读示例notebook，理解模式 |
| 混合架构复杂性 | 低 | 低 | 清晰划分职责，文档化决策 |

### 降低的风险

- ✅ RRF融合实现错误 → SeekDB内置，已验证
- ✅ 性能调优困难 → SeekDB数据库内优化
- ✅ 代码维护成本 → 复用notebook代码

---

## 总结

### 核心价值

通过利用SeekDB内置功能：
1. **减少开发时间** - 0.5天节省（Day 3）
2. **降低维护成本** - 无需维护RRF融合算法
3. **提升性能** - 数据库内优化的Hybrid Search
4. **代码复用** - TFIDFEncoder直接从notebook复制

### 下一步

1. ✅ 已更新 `implementation_roadmap_20260103.md`
2. ✅ 已更新 `sprint_plan.md`
3. ✅ 已创建 `seekdb_usage_guide_20260103.md`
4. ⏳ 待确认：混合架构方案
5. ⏳ 待执行：Day 3任务

**准备就绪，可以开始Phase 0环境准备！** 🚀
