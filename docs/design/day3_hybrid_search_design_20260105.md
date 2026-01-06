# Day 3 设计文档：TF-IDF Encoder + Hybrid Search

> 创建时间: 2026-01-05
> 状态: **待实现**
> 依赖: Day 2 POI数据迁移完成 ✅

---

## 1. 任务概览

| 时段 | 任务 | 输出物 | 状态 |
|------|------|--------|------|
| 上午 | TF-IDF Sparse Encoder | `seekdb_agent/db/sparse_encoder.py` | ⏳ |
| 下午 | Hybrid Search封装 | 更新 `seekdb_agent/db/search.py` | ⏳ |

---

## 2. Hybrid Search架构

### 2.1 三种搜索模式

| 模式 | 描述 | 适用场景 |
|------|------|----------|
| **Vector (Dense)** | 语义相似性 | "beach vacation" → 找海滩相关 |
| **Sparse (TF-IDF)** | 关键词重要性 | "Miami restaurant" → 精确匹配 |
| **Full-text** | 精确短语匹配 | "Item 1A Risk" → 原文定位 |

### 2.2 权重预设

```python
WEIGHT_PRESETS = {
    "balanced": {"vector": 0.4, "sparse": 0.3, "fulltext": 0.3},  # 通用
    "semantic": {"vector": 0.7, "sparse": 0.2, "fulltext": 0.1},  # 概念查询
    "keyword":  {"vector": 0.2, "sparse": 0.6, "fulltext": 0.2},  # 精确术语
    "exact":    {"vector": 0.1, "sparse": 0.2, "fulltext": 0.7},  # 短语匹配
}
```

---

## 3. TF-IDF Sparse Encoder设计

### 3.1 类结构

```python
class TFIDFEncoder:
    """基于词汇表的TF-IDF编码器，用于稀疏向量搜索"""

    def __init__(self, max_vocab_size: int = 100000):
        self.max_vocab_size = max_vocab_size
        self.vocab: dict[str, int] = {}    # term -> index
        self.idf: dict[str, float] = {}    # term -> idf score
        self.doc_count: int = 0

    def tokenize(self, text: str) -> list[str]:
        """分词并过滤停用词"""

    def fit(self, documents: list[str]) -> None:
        """从文档集构建词汇表和IDF分数"""

    def encode(self, text: str) -> dict[int, float]:
        """将文本编码为TF-IDF稀疏向量"""
```

### 3.2 停用词列表

使用英文常见停用词（约100个），包括:
- 冠词: the, a, an
- 介词: in, on, at, for, with
- 连词: and, or, but
- 代词: it, this, that, they
- 助动词: is, are, was, were, has, have

### 3.3 TF-IDF计算公式

```
TF(t, d) = count(t in d) / max(count in d)
IDF(t) = log(N / df(t)) + 1  (平滑处理)
TF-IDF = TF × IDF
```

---

## 4. Hybrid Search实现

### 4.1 核心API调用

```python
# 使用langchain_oceanbase内置的advanced_hybrid_search
results = hybrid_store.advanced_hybrid_search(
    vector_query=query_text,           # 向量查询
    sparse_query=tfidf_encoder.encode(query_text),  # 稀疏查询
    fulltext_query=query_text,         # 全文查询
    modality_weights=weights,          # 权重配置
    k=top_k                            # 返回数量
)
```

### 4.2 初始化Hybrid Store

```python
# 需要启用sparse和fulltext
hybrid_store = OceanbaseVectorStore(
    embedding_function=embeddings,
    table_name="pois",
    connection_args=connection_args,
    include_sparse=True,      # 启用稀疏向量
    include_fulltext=True,    # 启用全文索引
    embedding_dim=384,
)
```

### 4.3 数据添加流程

```python
# 步骤1: 添加文档+dense embedding+fulltext
ids = store.add_documents_with_fulltext(documents, fulltext_content)

# 步骤2: 添加sparse embedding
store.add_sparse_documents(documents, sparse_embeddings)
```

---

## 5. 文件清单

| 文件路径 | 描述 | 状态 |
|----------|------|------|
| `seekdb_agent/db/sparse_encoder.py` | TF-IDF编码器 | ⏳ |
| `seekdb_agent/db/search.py` | Hybrid Search封装 (更新) | ⏳ |
| `tests/test_hybrid_search.py` | 测试用例 | ⏳ |
| `scripts/rebuild_pois_with_hybrid.py` | POI重建脚本 | ⏳ |

---

## 6. 验收标准

### 6.1 TF-IDF Encoder测试

```python
def test_tfidf_encoder():
    encoder = TFIDFEncoder()
    encoder.fit(["Miami beach resort", "New York museum"])
    sparse = encoder.encode("beach vacation Miami")
    assert len(sparse) > 0
    assert all(isinstance(v, float) for v in sparse.values())
```

### 6.2 Hybrid Search测试

```python
def test_hybrid_search():
    results = hybrid_search(
        query="family beach vacation",
        user_features={"destination": "Tampa"},
        search_mode="balanced"
    )
    assert len(results) > 0
    assert all(isinstance(r, POIResult) for r in results)
```

---

## 7. 注意事项

1. **现有POI数据需要重建**: 当前pois表没有sparse和fulltext列
2. **词汇表大小**: OceanBase稀疏向量限制500K维度
3. **性能**: Hybrid Search延迟目标 < 300ms

---

**下一步:** 请审阅此设计文档，确认后开始实现代码。
