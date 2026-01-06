# CRAG + SeekDB Hybrid Search Agent 设计文档

**日期**: 2025-12-31
**项目**: 基于 OceanBase SeekDB 的 CRAG Travel Agent

---

## 1. 项目概述

### 1.1 目标
构建一个基于 CRAG (Corrective RAG) 和 Hybrid Search 的旅游推荐 Agent。

### 1.2 核心特性
1. **动态 AgentState** - 表格化提取用户特征，LLM 判定信息是否充足
2. **SeekDB Hybrid Search** - 内置 Full-text + Semantic + RRF 融合
3. **CRAG 质量评估** - LLM 评估结果质量，不满足则 Fallback 到更强模型

### 1.3 数据源
postgresql数据库，使用mcp访问

---

## 2. 技术选型

| 组件 | 选择        | 理由 |
|------|-----------|------|
| **数据库** | SeekDB    | 内置 Hybrid Search、AI 函数、轻量级 |
| **框架** | LangGraph | 状态机工作流，易于实现 CRAG |
| **主模型** | Qwen Plus | 现有配置，成本低 |
| **Fallback** | Gemini    | 可配置切换 |
| **语言** | 中英双语      | 支持中文对话 |

### 2.1 SeekDB 优势
- **一体化 Hybrid Search**: `DBMS_HYBRID_SEARCH.SEARCH`
- **内置 AI 函数**: `AI_EMBED`, `AI_RERANK`, `AI_COMPLETE`
- **内置 RRF 融合**: 无需手动实现

---

## 3. 架构设计

```
┌──────────────────────────────────────────────────────────────────┐
│                    LangGraph CRAG Workflow                        │
├──────────────────────────────────────────────────────────────────┤
│                                                                   │
│  START ──▶ Collector ──▶ Validator ──┬──▶ [充足] ──▶ Search      │
│                                      │                            │
│                                      └──▶ [不足] ──▶ AskUser      │
│                                                     ↓             │
│            ┌─────────────────────────────────── Loop ────┘        │
│            ▼                                                      │
│  Search ──▶ Evaluator ──┬──▶ [good] ──────────▶ Generate ──▶ END │
│     ▲                   │                                         │
│     │                   └──▶ [poor] ──▶ QueryRefiner ──┐          │
│     │                              ↓                    │          │
│     └────────────────── [retry < max] ◀────────────────┘          │
│                                    ↓                              │
│                          [retry >= max]                           │
│                                    ↓                              │
│                               Fallback ──▶ Generate ──▶ END      │
│                                                                   │
│  ┌──────────────────┐          ┌──────────────────────┐          │
│  │     SeekDB       │          │    QueryRefiner      │          │
│  │  Hybrid Search   │          │  - diagnose error    │          │
│  │ ┌──────┬───────┐ │          │  - refine query      │          │
│  │ │ FTS  │Vector │ │          │  - switch mode       │          │
│  │ └──┬───┴───┬───┘ │          │  - max_retry=2       │          │
│  │    └─ RRF ─┘     │          └──────────────────────┘          │
│  └──────────────────┘                                            │
└──────────────────────────────────────────────────────────────────┘
```

---

## 4. AgentState 定义

```python
class UserFeatures(TypedDict):
    destination: Optional[str]     # 必填：目的地
    interests: List[str]           # 必填：兴趣标签
    travel_days: Optional[int]     # 必填：旅行天数
    budget_meal: Optional[str]     # 必填：每餐预算
    transportationOptions: Optional[str] # 必填：通勤方式
    travelPaceOptions: Optional[str] # 必填：每天具体花在游玩景点上的预期时间/旅行节奏
    must_visit: List[str]          # 可选：必去景点
    dietaryOptions: List[str]      # 可选：必去的餐厅信息

class CRAGState(TypedDict):
    messages: List[dict]           # 对话历史
    last_rag_query: str            # 上一次query是什么(用于fallback)
    user_features: UserFeatures    # 提取的用户特征
    feature_complete: bool         # 特征是否充足
    missing_features: List[str]    # 缺失特征列表
    search_results: List[dict]     # SeekDB搜索结果
    result_quality: str            # "good" | "poor" | "irrelevant"
    # Query Refinement 相关
    error_type: str                # "too_few" | "irrelevant" | "semantic_drift" | "not_found"
    refined_query: str             # 修正后的查询
    retry_count: int               # 当前重试次数 (max=2)
    tried_queries: List[str]       # 已尝试的查询列表 (避免重复)
    fallback_triggered: bool       # 是否触发Fallback
    final_response: str            # 最终回复
```

---

## 5. SeekDB 数据库设计

### 5.1 表结构

```sql
CREATE TABLE pois (
    id VARCHAR(64) PRIMARY KEY,
    name VARCHAR(256) NOT NULL,
    city VARCHAR(128),
    state VARCHAR(64),
    latitude DECIMAL(10, 7),
    longitude DECIMAL(10, 7),
    rating DECIMAL(2, 1),
    reviews_count INT,
    price_level VARCHAR(32),
    primary_category VARCHAR(128),
    google_types JSON,
    editorial_summary TEXT,

    -- 向量嵌入 (1024维, Qwen text-embedding-v4)
    embedding VECTOR(1024),

    -- 全文索引
    FULLTEXT INDEX idx_fts(name, editorial_summary, primary_category),

    -- 向量索引 (HNSW)
    VECTOR INDEX idx_vec(embedding) WITH(
        DISTANCE=cosine,
        TYPE=hnsw,
        M=16,
        EF_CONSTRUCTION=200
    )
);
```

### 5.2 Hybrid Search 查询

```sql
-- 使用 SeekDB 内置 Hybrid Search
CALL DBMS_HYBRID_SEARCH.SEARCH(
    table_name => 'pois',
    query => 'family friendly beach activities',
    vector_column => 'embedding',
    text_columns => ['name', 'editorial_summary'],
    top_k => 20,
    rerank_strategy => 'rrf',  -- Reciprocal Rank Fusion
    filters => { 'city': 'Tampa' }
);
```

### 5.3 AI 函数使用

```sql
-- 生成嵌入
SELECT AI_EMBED('family beach vacation', model => 'qwen-embed');

-- 重排序
SELECT AI_RERANK(query, candidates, model => 'bge-reranker');

-- LLM补全
SELECT AI_COMPLETE(prompt, model => 'qwen-plus');
```

---

## 6. 节点实现要点

### 6.1 Feature Collector
- 从用户消息提取结构化特征
- 增量更新 `user_features`
- 使用 JSON 输出格式

### 6.2 Feature Validator
- 必填项检查
- 输出缺失特征列表

### 6.3 Hybrid Search (SeekDB)
- 调用 `DBMS_HYBRID_SEARCH.SEARCH`
- 应用城市/预算等过滤条件
- 返回 Top-20 结果

### 6.4 CRAG Evaluator
评估标准:
- **good**: 结果相关且覆盖需求 (>70% confidence)
- **poor**: 部分相关但不完整
- **irrelevant**: 完全不相关

### 6.5 Query Refiner (NEW)
基于错误类型修正查询，优先于 Fallback 执行：

| Error Type | 诊断条件 | 修正策略 |
|------------|----------|----------|
| `too_few` | len(results) < 3 | 放宽约束，移除次要条件 |
| `irrelevant` | 评估分数 < 0.5 | 提取核心意图，重构 query |
| `semantic_drift` | 语义偏移 | 切换 search mode (semantic↔keyword) |
| `not_found` | 地点不存在 | 模糊匹配/同义词替换 |

**控制逻辑:**
- `max_retry = 2`
- 记录 `tried_queries` 避免循环
- 超过重试次数 → Fallback

### 6.6 Fallback
- 仅在 QueryRefiner 失败后触发
- 使用 Gemini 重新生成
- 结合已有搜索结果综合生成回复

---

## 7. 文件结构

```
seekdb_agent/                    # 新项目目录
├── pyproject.toml
├── .env.example
├── README.md
├── seekdb_agent/
│   ├── __init__.py
│   ├── config.py               # 模型/数据库配置
│   ├── state.py                # CRAGState 定义
│   ├── db/
│   │   ├── __init__.py
│   │   ├── connection.py       # SeekDB 连接
│   │   ├── schema.py           # 表结构定义
│   │   └── search.py           # Hybrid Search 封装
│   ├── nodes/
│   │   ├── __init__.py
│   │   ├── collector.py        # 特征收集
│   │   ├── validator.py        # 特征验证
│   │   ├── search.py           # 搜索节点
│   │   ├── evaluator.py        # CRAG 评估
│   │   ├── refiner.py          # Query Refinement (NEW)
│   │   ├── generator.py        # 响应生成
│   │   └── fallback.py         # Fallback 处理
│   ├── prompts/
│   │   ├── __init__.py
│   │   ├── extraction.py       # 特征提取 Prompt
│   │   ├── validation.py       # 验证 Prompt
│   │   └── evaluation.py       # CRAG 评估 Prompt
│   └── graph.py                # LangGraph 工作流
├── scripts/
│   ├── init_db.py              # 初始化 SeekDB
│   └── import_data.py          # 导入 POI 数据
└── tests/
    ├── test_search.py
    └── test_graph.py
```

---

## 8. 依赖

```toml
[project]
dependencies = [
    "pyseekdb>=1.0.0",
    "langgraph>=0.2.0",
    "langchain-openai>=0.1.0",
    "langchain-anthropic>=0.2.0",
    "python-dotenv>=1.0.0",
]
```

---

## 9. 实施步骤

| 步骤 | 任务 | 输出 |
|------|------|------|
| 1 | 创建项目结构 | `seekdb_agent/` 目录 |
| 2 | 配置 SeekDB 连接 | `db/connection.py` |
| 3 | 创建表结构 & 导入数据 | `scripts/init_db.py` |
| 4 | 实现 Hybrid Search | `db/search.py` |
| 5 | 定义 State | `state.py` |
| 6 | 实现各节点 | `nodes/*.py` |
| 7 | 实现 Query Refiner | `nodes/refiner.py` |
| 8 | 构建 LangGraph (含重试循环) | `graph.py` |
| 9 | 配置 Fallback | `nodes/fallback.py` |
| 10 | 端到端测试 | `tests/` |

---

## 10. 参考资源

- [SeekDB GitHub](https://github.com/oceanbase/seekdb)
- [SeekDB 文档](https://www.oceanbase.ai/docs/v1.0.0/)
- [LangGraph 文档](https://langchain-ai.github.io/langgraph/)
- [CRAG 论文](https://arxiv.org/abs/2401.15884)
