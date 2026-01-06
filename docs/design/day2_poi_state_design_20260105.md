# Day 2 设计文档：POI数据迁移 + State定义
> 创建时间: 2026-01-05
> 状态: **已确认** - 使用Phase 1内置Embedding (384维)
> 依赖: Day 1 环境准备完成 ✅

---

## 1. 任务概览（已更新）

| 时段 | 任务 | 输出物 | 状态 |
|------|------|--------|------|
| 上午 | POI数据准备 | Google Maps API导入PostgreSQL | ✅ 已完成 |
| 上午 | **数据迁移** | PostgreSQL → OceanBase + Embedding (5925条) | ✅ 已完成 |
| 下午 | State与Schema | `state.py`, `db/connection.py`, `db/search.py` | ✅ 已完成 |

---

## 2. 数据迁移方案

### 2.1 源数据统计 (PostgreSQL)
| 指标 | 数值 |
|------|------|
| 总记录数 | **5,925 条** |
| 城市覆盖 | 250+ 城市 |
| 主分类数 | 15+ |

### 2.2 迁移脚本设计
```python
# scripts/migrate_pois_to_oceanbase.py
# 使用 langchain_oceanbase 内置Embedding (all-MiniLM-L6-v2, 384维)

# 步骤1: 从PostgreSQL读取数据
# 步骤2: 通过OceanbaseVectorStore.add_texts()自动生成Embedding
# 步骤3: 验证数据完整性
```

### 2.3 Embedding方案 (Phase 1 内置)
| 属性 | 值 |
|------|-----|
| 模型 | all-MiniLM-L6-v2 |
| 维度 | **384** |
| 配置 | `embedding_function=None` 或 `DefaultEmbeddingFunctionAdapter` |

### 2.4 OceanBase目标表 (由langchain自动创建)
```python
# langchain_oceanbase会自动创建表，无需手动建表
vector_store = OceanbaseVectorStore(
    connection_args=connection_args,
    table_name="pois",
    embedding_function=None,  # 使用内置embedding
    embedding_dim=384,
)
```

### 2.5 字段映射
| PostgreSQL (places) | OceanBase (metadata) | 说明 |
|---------------------|---------------------|------|
| id | id | str(uuid) |
| name | page_content | 主文本 |
| city, state | city, state | metadata |
| latitude, longitude | latitude, longitude | metadata |
| rating, reviews_count | rating, reviews_count | metadata |
| price_level (0-4) | price_level | 映射: 0→free, 1→low... |
| primary_category | primary_category | metadata |
| editorial_summary | 拼入page_content | 用于embedding |
| - | embedding | **自动生成** |

### 2.6 add_texts调用示例
```python
texts = [f"{row['name']}. {row['city']}, {row['state']}. "
         f"{row['primary_category']}. {row.get('editorial_summary', '')}"
         for row in rows]
metadatas = [{"id": str(row['id']), "city": row['city'], ...} for row in rows]

# 内置embedding自动生成，无需调用外部API
vector_store.add_texts(texts=texts, metadatas=metadatas)
```

### 2.7 批量处理策略
- **批次大小**: 100条/批
- **预计耗时**: ~2分钟（本地embedding，无API限流）

---

## 3. State定义设计

### 3.1 UserFeatures (用户特征)

```python
class UserFeatures(TypedDict):
    # 必填字段
    destination: Optional[str]           # 目的地城市
    interests: list[str]                 # 兴趣标签
    travel_days: Optional[int]           # 旅行天数
    budget_meal: Optional[str]           # 每餐预算 (low/medium/high)
    transportationOptions: Optional[str] # 通勤方式
    travelPaceOptions: Optional[str]     # 旅行节奏
    # 可选字段
    must_visit: list[str]               # 必去景点
    dietaryOptions: list[str]           # 餐饮偏好
```

### 3.2 POIResult (搜索结果)

```python
class POIResult(BaseModel):
    id: str
    name: str
    city: Optional[str]
    latitude: float
    longitude: float
    rating: Optional[float]
    reviews_count: Optional[int]
    price_level: Optional[str]
    primary_category: Optional[str]
    editorial_summary: Optional[str]
    score: float  # RRF融合分数
```

### 3.3 CRAGState (工作流状态)

```python
class CRAGState(TypedDict):
    # 对话
    messages: list[dict]
    last_rag_query: str
    # 特征
    user_features: UserFeatures
    feature_complete: bool
    missing_features: list[str]
    # 搜索
    search_results: list[POIResult]
    result_quality: Literal["good", "poor", "irrelevant"]
    # 重试
    error_type: Optional[Literal["too_few", "irrelevant", "semantic_drift", "not_found"]]
    refined_query: Optional[str]
    retry_count: int
    tried_queries: list[str]
    # 最终
    fallback_triggered: bool
    final_response: str
```

---

## 4. 数据库连接层设计

### 4.1 connection.py 结构

```python
# seekdb_agent/db/connection.py
from sqlalchemy import create_engine
from langchain_oceanbase.vectorstores import OceanbaseVectorStore

def get_db_engine():
    """获取数据库引擎"""
    return create_engine(
        f"mysql+pymysql://{user}@{host}:{port}/{db_name}"
    )

def get_oceanbase_connection_args() -> dict:
    """获取OceanBase连接参数"""
    return {
        "host": settings.database_host,
        "port": settings.database_port,
        "user": settings.database_user,
        "password": settings.database_password,
        "db_name": "crag_travelplanner",
    }
```

### 4.2 OceanBase特殊配置

```python
# 用户格式: root@test (用户名@租户名)
DATABASE_USER = "root@test"
DATABASE_PORT = 2881
```

---

## 5. Hybrid Search骨架设计

### 5.1 search.py 结构

```python
# seekdb_agent/db/search.py
from langchain_oceanbase.vectorstores import OceanbaseVectorStore

# 搜索模式权重预设
WEIGHT_PRESETS = {
    "balanced": {"vector": 0.4, "sparse": 0.3, "fulltext": 0.3},
    "semantic": {"vector": 0.7, "sparse": 0.2, "fulltext": 0.1},
    "keyword":  {"vector": 0.2, "sparse": 0.6, "fulltext": 0.2},
    "exact":    {"vector": 0.1, "sparse": 0.2, "fulltext": 0.7},
}

def hybrid_search(
    store: OceanbaseVectorStore,
    query: str,
    user_features: dict,
    search_mode: str = "balanced",
    top_k: int = 20
) -> list[POIResult]:
    """执行Hybrid Search（SeekDB内置RRF融合）"""
    pass  # Day 3实现
```

### 5.2 依赖关系

```
Day 2 (今日)           Day 3 (明日)
┌──────────────┐      ┌──────────────────────┐
│ state.py     │      │ sparse_encoder.py    │
│ connection.py│ ───▶ │ hybrid_search.py     │
│ search.py骨架│      │ (完整实现)           │
└──────────────┘      └──────────────────────┘
```

---

## 6. 文件清单

| 文件路径 | 描述 | 状态 |
|----------|------|------|
| `scripts/migrate_pois_to_oceanbase.py` | POI数据迁移脚本 | ✅ 已创建 |
| `scripts/merge_poi_exports.py` | MCP导出数据合并 | ✅ 已创建 |
| `data/pois_export.json` | 导出的POI数据 (5925条) | ✅ 已创建 |
| `seekdb_agent/__init__.py` | 主包初始化 | ✅ 已创建 |
| `seekdb_agent/state.py` | State定义 | ✅ 已创建 |
| `seekdb_agent/db/__init__.py` | DB包初始化 | ✅ 已创建 |
| `seekdb_agent/db/connection.py` | 数据库连接 | ✅ 已创建 |
| `seekdb_agent/db/search.py` | Hybrid Search骨架 | ✅ 已创建 |

---

## 7. 验收标准

### 7.1 POI数据迁移

```bash
# 检查OceanBase POI数量（应与PostgreSQL一致）
docker exec oceanbase obclient -h127.0.0.1 -P2881 -uroot@test -Dcrag_travelplanner \
  -e "SELECT COUNT(*) FROM pois;"
# 期望: 5925

# 检查embedding不为空
docker exec oceanbase obclient -h127.0.0.1 -P2881 -uroot@test -Dcrag_travelplanner \
  -e "SELECT name, city FROM pois WHERE embedding IS NOT NULL LIMIT 3;"
# 期望: 有数据返回
```

### 7.2 向量查询测试

```python
# 测试向量相似性查询
results = store.similarity_search("beach vacation", k=5)
assert len(results) > 0
assert "beach" in results[0].page_content.lower() or "Miami" in results[0].metadata["city"]
```

### 7.3 代码质量

```bash
make check
# 期望: 所有检查通过
```

---

## 8. 风险与缓解

| 风险 | 影响 | 缓解措施 |
|------|------|----------|
| Embedding API限流 | 中 | 批量请求 + 重试机制 |
| 数据质量不均 | 低 | 模板+随机组合，保证多样性 |
| 连接配置错误 | 中 | 复用Day 1测试脚本验证 |

---

**下一步:** 请审阅此设计文档，确认后我将开始实现代码。