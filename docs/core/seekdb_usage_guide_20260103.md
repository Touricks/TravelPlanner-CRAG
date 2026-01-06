# SeekDB (OceanBase) 使用指南
> Timestamp: 2026-01-03
> Status: Draft
> 目的：说明如何使用SeekDB内置的Hybrid Search和CRAG功能

---

## 核心发现

根据RAGdatabase/oceanbase示例，**SeekDB已内置Hybrid Search功能**，我们可以直接使用，无需自己实现！

### 参考文档位置
```
/Users/carrick/gatech/Project/RAGdatabase/oceanbase/example/
├── 04-corrective-rag.ipynb       # CRAG实现示例
├── 05-hybrid-search.ipynb        # Hybrid Search示例
└── 06-data-in-data-out-rag.ipynb
```

---

## 1. SeekDB Hybrid Search 功能

### 1.1 三种搜索模式

| 模式 | 说明 | 最佳用途 | 示例 |
|------|------|----------|------|
| **Vector (Dense)** | 语义相似度（embeddings） | 概念匹配 | "AI" 找到 "machine learning" |
| **Sparse** | 关键词重要性（TF-IDF） | 词项匹配 | 高IDF词相关性 |
| **Full-text** | 精确短语和关键词搜索 | 精确查询 | "Nike revenue 2023" |

### 1.2 自动融合（RRF - Reciprocal Rank Fusion）

SeekDB的 `advanced_hybrid_search` 方法**自动融合**三种搜索结果：

```python
from langchain_oceanbase.vectorstores import OceanbaseVectorStore

# 初始化时启用所有三种模态
hybrid_store = OceanbaseVectorStore(
    embedding_function=embeddings,
    table_name="hybrid_search_demo",
    connection_args=connection_args,
    vidx_metric_type="l2",
    include_sparse=True,      # ✅ 启用sparse vector search
    include_fulltext=True,    # ✅ 启用full-text search
    drop_old=True,
    embedding_dim=embedding_dim,
)

# 使用内置的hybrid search（自动融合）
results = hybrid_store.advanced_hybrid_search(
    vector_query=query,
    sparse_query=tfidf_encoder.encode(query),
    fulltext_query=query,
    modality_weights={'vector': 0.4, 'sparse': 0.3, 'fulltext': 0.3},
    k=20
)
```

**关键优势：**
- ✅ 无需手动实现RRF融合算法
- ✅ 支持自定义权重配置
- ✅ 性能优化（数据库内融合）

---

## 2. TF-IDF Sparse Encoder实现

SeekDB需要我们提供sparse embeddings（TF-IDF向量），notebook中有完整实现：

### 2.1 核心代码（直接复用）

```python
import re
import math
from collections import Counter

# Stopwords（过滤常见词）
STOPWORDS = {
    'the', 'and', 'for', 'with', 'that', 'this', 'are', 'was', 'were', 'been',
    'has', 'have', 'had', 'its', 'our', 'their', 'from', 'which', 'may', 'can',
    # ... 完整列表见notebook
}

class TFIDFEncoder:
    """基于词汇表的TF-IDF编码器（OceanBase 500K维度限制内）"""

    def __init__(self, max_vocab_size=100000):
        self.max_vocab_size = max_vocab_size
        self.vocab = {}  # term -> index
        self.idf = {}    # term -> idf score
        self.doc_count = 0

    def tokenize(self, text):
        """分词和清洗"""
        words = re.findall(r'\b[a-zA-Z][a-zA-Z0-9]*\b', text.lower())
        return [w for w in words if w not in STOPWORDS and len(w) >= 2]

    def fit(self, documents):
        """构建词汇表和计算IDF"""
        self.doc_count = len(documents)
        doc_freq = Counter()

        # 统计文档频率
        for doc in documents:
            terms = set(self.tokenize(doc))
            for term in terms:
                doc_freq[term] += 1

        # 选择高频词汇
        top_terms = doc_freq.most_common(self.max_vocab_size)

        # 构建词汇表和计算IDF
        for idx, (term, df) in enumerate(top_terms):
            self.vocab[term] = idx
            # IDF = log(N / df) + 1 (smoothed)
            self.idf[term] = math.log(self.doc_count / df) + 1

    def encode(self, text):
        """编码文本为稀疏TF-IDF向量"""
        terms = self.tokenize(text)
        term_freq = Counter(terms)

        sparse_vec = {}
        for term, tf in term_freq.items():
            if term in self.vocab:
                idx = self.vocab[term]
                # TF-IDF = tf * idf (normalized by max tf)
                max_tf = max(term_freq.values()) if term_freq else 1
                tfidf = (tf / max_tf) * self.idf[term]
                sparse_vec[idx] = tfidf

        return sparse_vec
```

### 2.2 使用流程

```python
# 1. 初始化和训练
tfidf_encoder = TFIDFEncoder(max_vocab_size=100000)
tfidf_encoder.fit([doc.page_content for doc in demo_docs])

# 2. 生成sparse embeddings
sparse_embeddings = [
    tfidf_encoder.encode(doc.page_content)
    for doc in demo_docs
]

# 3. 添加到SeekDB
hybrid_store.add_documents_with_fulltext(
    documents=demo_docs,
    fulltext_content=fulltext_content,
)
hybrid_store.add_sparse_documents(
    documents=demo_docs,
    sparse_embeddings=sparse_embeddings,
)

# 4. 查询时编码
sparse_query = tfidf_encoder.encode(query_text)
results = hybrid_store.advanced_hybrid_search(
    vector_query=query_text,
    sparse_query=sparse_query,
    fulltext_query=query_text,
    modality_weights={'vector': 0.4, 'sparse': 0.3, 'fulltext': 0.3},
    k=20
)
```

---

## 3. CRAG实现（基于LangChain v1 Middleware）

SeekDB示例展示了两种CRAG实现风格：

### 3.1 Middleware Hooks对比

| Hook | 时机 | 返回值 |
|------|------|--------|
| `before_model` / `after_model` | 每次LLM调用前后 | `dict` 状态更新 |
| `wrap_model_call` | LLM调用包装 | 必须调用 `handler(request)` |
| `wrap_tool_call` | Tool调用包装 | 必须返回 `ToolMessage` |

### 3.2 Document Grading Middleware（质量评估）

```python
from langchain.agents.middleware import AgentMiddleware
from pydantic import BaseModel, Field

# 定义grading schema
class GradeDocuments(BaseModel):
    binary_score: str = Field(description="'yes' or 'no'")
    reasoning: str = Field(description="Brief explanation")

class DocumentGradingMiddleware(AgentMiddleware[CRAGState]):
    """评估RAG工具输出的相关性"""

    state_schema = CRAGState

    def __init__(self, grader, rag_tool_name: str = "search_pois"):
        self.grader = grader
        self.rag_tool_name = rag_tool_name
        self._pending_grading = None  # 临时存储grading结果

    def before_model(self, state, runtime) -> dict | None:
        """应用pending的grading结果到state"""
        if self._pending_grading is not None:
            updates = self._pending_grading
            self._pending_grading = None
            return updates
        return None

    def wrap_tool_call(self, request, handler) -> ToolMessage:
        """拦截tool调用，评估结果"""
        tool_name = request.tool_call.get("name", "")
        result = handler(request)  # 先执行tool

        # 只评估RAG tool
        if tool_name == self.rag_tool_name:
            query = request.tool_call.get("args", {}).get("query", "")

            # 评估文档相关性
            grade_result = self.grader.invoke({
                "question": query,
                "document": result.content[:2000]
            })

            is_relevant = grade_result.binary_score.lower() == "yes"

            # 存储结果（将在下次before_model应用）
            self._pending_grading = {
                "last_rag_query": query,
                "result_quality": "good" if is_relevant else "poor",
                "error_type": None if is_relevant else "irrelevant",
            }

        return result
```

### 3.3 Query Refiner Middleware（查询修正）

对应我们设计中的QueryRefiner节点：

```python
class QueryRefinerMiddleware(AgentMiddleware[CRAGState]):
    """基于错误类型修正查询"""

    state_schema = CRAGState

    def __init__(self, refiner_llm, max_retry=2):
        self.refiner_llm = refiner_llm
        self.max_retry = max_retry

    def before_model(self, state, runtime) -> dict | None:
        """在RAG quality为poor时修正查询"""
        quality = state.get("result_quality")
        retry_count = state.get("retry_count", 0)
        error_type = state.get("error_type")

        # 判断是否需要修正
        should_refine = (
            quality == "poor" and
            retry_count < self.max_retry and
            error_type is not None
        )

        if should_refine:
            original_query = state.get("last_rag_query")

            # 调用LLM修正查询
            refined_query = self.refiner_llm.invoke([
                SystemMessage(content=REFINER_PROMPT),
                HumanMessage(content=f"""
                Original: {original_query}
                Error: {error_type}
                Tried: {state.get('tried_queries', [])}
                """)
            ]).content

            return {
                "refined_query": refined_query,
                "retry_count": retry_count + 1,
                "tried_queries": state.get("tried_queries", []) + [refined_query],
            }

        return None
```

### 3.4 Fallback Middleware（兜底处理）

当重试耗尽时触发：

```python
class FallbackMiddleware(AgentMiddleware[CRAGState]):
    """重试耗尽后使用更强模型或策略"""

    state_schema = CRAGState

    def __init__(self, fallback_llm):
        self.fallback_llm = fallback_llm

    def before_model(self, state, runtime) -> dict | None:
        """检查是否需要fallback"""
        quality = state.get("result_quality")
        retry_count = state.get("retry_count", 0)
        fallback_triggered = state.get("fallback_triggered", False)

        should_fallback = (
            quality == "poor" and
            retry_count >= 2 and
            not fallback_triggered
        )

        if should_fallback:
            # 使用更强Prompt或更强模型生成
            response = self.fallback_llm.invoke([
                SystemMessage(content=FALLBACK_PROMPT),
                HumanMessage(content=format_fallback_context(state))
            ])

            return {
                "fallback_triggered": True,
                "final_response": response.content,
            }

        return None
```

---

## 4. 完整工作流（LangChain v1）

### 4.1 创建Agent

```python
from langchain.agents import create_agent

# 定义search tool
@tool
def search_pois(query: str, search_mode: str = "balanced") -> str:
    """搜索POI数据库（Hybrid Search）"""
    sparse_query = tfidf_encoder.encode(query)

    # 权重配置
    weights = {
        "balanced": {'vector': 0.4, 'sparse': 0.3, 'fulltext': 0.3},
        "semantic": {'vector': 0.7, 'sparse': 0.2, 'fulltext': 0.1},
        "keyword": {'vector': 0.2, 'sparse': 0.6, 'fulltext': 0.2},
    }

    results = hybrid_store.advanced_hybrid_search(
        vector_query=query,
        sparse_query=sparse_query,
        fulltext_query=query,
        modality_weights=weights.get(search_mode, weights["balanced"]),
        k=20
    )

    return format_results(results)

# 创建Agent
agent = create_agent(
    model=chat_model,
    tools=[search_pois],
    middleware=[
        DocumentGradingMiddleware(grader=grader),
        QueryRefinerMiddleware(refiner_llm=chat_model),
        FallbackMiddleware(fallback_llm=gemini_model),
    ],
    state_schema=CRAGState,
    system_prompt=SYSTEM_PROMPT,
)

# 调用
result = agent.invoke({
    "messages": [{"role": "user", "content": "推荐杭州3天美食游"}],
    "retry_count": 0,
    "tried_queries": [],
    "fallback_triggered": False,
})
```

### 4.2 完整工作流

```mermaid
graph TD;
    A[User Query] --> B[search_pois Tool];
    B --> C[DocumentGradingMiddleware.wrap_tool_call];
    C --> D{Quality?};
    D -->|Good| E[Generate Response];
    D -->|Poor| F[QueryRefinerMiddleware.before_model];
    F --> G{Retry < 2?};
    G -->|Yes| B;
    G -->|No| H[FallbackMiddleware.before_model];
    H --> E;
```

---

## 5. 对实施路线图的影响

### 修改建议

#### Day 3: Hybrid Search实现 → **简化为TF-IDF Encoder + SeekDB配置**

**原计划（需要手动实现）：**
- ❌ 实现Semantic搜索
- ❌ 实现Keyword搜索
- ❌ 实现RRF融合算法

**新计划（直接使用SeekDB）：**
- ✅ 复制TFIDFEncoder类（从notebook）
- ✅ 配置OceanbaseVectorStore（启用sparse + fulltext）
- ✅ 测试 `advanced_hybrid_search` 方法
- ✅ 调优权重配置

**工作量减少：** 从1天 → 0.5天

#### Day 5-6: 节点实现 → **使用Middleware替代部分节点**

| 节点 | 原计划 | 新方案 |
|------|--------|--------|
| Collector | Python函数 | ✅ 保持（无middleware替代） |
| Validator | Python函数 | ✅ 保持（纯逻辑） |
| Search | Python函数 | ✅ 改为Tool（配合middleware） |
| Evaluator | Python函数 | ✅ **改为DocumentGradingMiddleware** |
| Refiner | Python函数 | ✅ **改为QueryRefinerMiddleware** |
| Fallback | Python函数 | ✅ **改为FallbackMiddleware** |
| Generator | Python函数 | ✅ 保持（LLM生成） |

**优势：**
- 更清晰的关注点分离
- 可组合的middleware
- 易于测试和调试

---

## 6. 技术债务：LangGraph vs Middleware

### 6.1 架构冲突

**问题：** 我们原设计使用 **LangGraph节点**，但SeekDB示例使用 **LangChain v1 Middleware**

| 方案 | 优点 | 缺点 |
|------|------|------|
| **LangGraph节点** | 工作流可视化，状态机清晰 | 每个节点独立LLM调用 |
| **Middleware** | 自动拦截，代码简洁 | 工作流隐式，难以可视化 |

### 6.2 混合方案（推荐）

**最佳实践：** LangGraph构建主流程，Middleware处理横切关注点

```python
from langgraph.graph import StateGraph

# LangGraph定义主流程
workflow = StateGraph(CRAGState)

# 节点使用create_agent（内部用middleware）
def search_and_evaluate_node(state: CRAGState) -> CRAGState:
    """组合Search + Evaluator（使用middleware）"""
    agent = create_agent(
        model=chat_model,
        tools=[search_pois],
        middleware=[DocumentGradingMiddleware(grader)],
        state_schema=CRAGState,
    )

    result = agent.invoke({"messages": state["messages"]})
    return {**state, **result}

# LangGraph添加节点
workflow.add_node("collector", collector_node)       # 纯函数
workflow.add_node("validator", validator_node)       # 纯函数
workflow.add_node("search_evaluate", search_and_evaluate_node)  # 含middleware
workflow.add_node("refiner", refiner_node)          # Middleware或函数
workflow.add_node("fallback", fallback_node)        # Middleware或函数
workflow.add_node("generator", generator_node)       # 纯函数

# 添加条件边
workflow.add_conditional_edges(
    "validator",
    lambda s: "search_evaluate" if s["feature_complete"] else "ask_user"
)
workflow.add_conditional_edges(
    "search_evaluate",
    lambda s: "generator" if s["result_quality"] == "good" else "refiner"
)

graph = workflow.compile()
```

**优势：**
- ✅ 保留LangGraph可视化
- ✅ 利用Middleware自动拦截
- ✅ 灵活组合

---

## 7. 快速开始检查清单

### Phase 0 更新

- [ ] 使用OceanBase而非PostgreSQL（或保持PostgreSQL + pgvector）
- [ ] 初始化时启用 `include_sparse=True, include_fulltext=True`
- [ ] 复制TFIDFEncoder类到 `seekdb_agent/db/sparse_encoder.py`
- [ ] 准备POI数据时生成sparse embeddings

### Phase 1 更新

- [ ] 创建 `seekdb_agent/db/hybrid_search.py`（封装advanced_hybrid_search）
- [ ] 创建 `seekdb_agent/middleware/grading.py`（DocumentGradingMiddleware）
- [ ] 创建 `seekdb_agent/middleware/refiner.py`（QueryRefinerMiddleware）
- [ ] 创建 `seekdb_agent/middleware/fallback.py`（FallbackMiddleware）
- [ ] 决定：纯LangGraph vs 混合方案 vs 纯Middleware

### 测试验证

- [ ] 测试Hybrid Search三种权重配置
- [ ] 测试Document Grading准确率
- [ ] 测试Query Refinement效果
- [ ] 测试Fallback触发条件

---

## 8. 参考资源

- **Notebook示例**: `/Users/carrick/gatech/Project/RAGdatabase/oceanbase/example/`
- **LangChain Middleware文档**: https://python.langchain.com/docs/how_to/custom_middleware/
- **OceanBase SeekDB**: https://github.com/oceanbase/langchain-oceanbase

---

## Review Checklist

- [ ] 是否理解SeekDB内置Hybrid Search功能？
- [ ] 是否理解TF-IDF Encoder实现？
- [ ] 是否理解Middleware vs LangGraph节点的差异？
- [ ] 是否需要调整实施路线图？
- [ ] 混合方案是否可行？
