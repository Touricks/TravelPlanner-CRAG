# CRAG Agent 实施路线图（已更新）
> Timestamp: 2026-01-03（更新：基于SeekDB内置功能优化）
> Status: Draft - 待审阅
> 目的：定义开发前准备工作与Agent开发任务清单
> **重要更新**：利用SeekDB内置Hybrid Search + CRAG middleware，减少开发工作量

---

## 目录结构

```
CRAG-travelplanner/
├── docs/
│   ├── design/           # 设计文档（已完成）
│   ├── core/             # 技术栈与实施文档（本文档）
│   └── progress/         # 进度追踪（待创建）
├── seekdb_agent/         # 主项目目录（待创建）
│   ├── __init__.py
│   ├── config.py
│   ├── state.py
│   ├── nodes/            # LangGraph节点（纯函数）
│   ├── middleware/       # LangChain v1 Middleware
│   │   ├── grading.py
│   │   ├── refiner.py
│   │   └── fallback.py
│   ├── agents/           # Agent工厂（NEW）
│   │   └── search_agent.py  # create_search_agent工厂函数
│   ├── tools/            # LangChain Tools（NEW）
│   │   └── search.py     # search_pois工具
│   ├── prompts/
│   ├── db/
│   │   ├── hybrid_search.py  # SeekDB Hybrid Search封装
│   │   └── sparse_encoder.py # TF-IDF Encoder
│   └── graph.py
├── tests/                # 测试目录（待创建）
├── scripts/              # 脚本目录（待创建）
├── .env.example          # 环境变量模板（待创建）
├── pyproject.toml        # 依赖管理（待创建）
└── README.md             # 项目说明（待更新）
```

---

## Phase 0: 环境准备（预计1-2天）

### 0.1 数据库部署

#### 选项A：本地Docker部署OceanBase
```bash
# 拉取OceanBase镜像
docker pull oceanbase/oceanbase-ce:latest

# 启动容器
docker run -d \
  --name oceanbase \
  -p 2881:2881 \
  -e MODE=mini \
  -e OB_ROOT_PASSWORD=your_password \
  oceanbase/oceanbase-ce:latest

# 验证连接
docker exec -it oceanbase mysql -h127.0.0.1 -P2881 -uroot -pyour_password
```

**任务清单：**
- [ ] 安装Docker Desktop
- [ ] 拉取OceanBase镜像
- [ ] 启动OceanBase容器
- [ ] 测试数据库连接
- [ ] 创建数据库 `CREATE DATABASE crag_travelplanner;`

#### 选项B：使用PostgreSQL（如已有环境）
```bash
# 使用MCP连接现有PostgreSQL
# 配置见 .mcp.json
```

**任务清单：**
- [ ] 确认PostgreSQL版本 ≥ 14
- [ ] 安装pgvector扩展 `CREATE EXTENSION vector;`
- [ ] 创建数据库 `CREATE DATABASE crag_travelplanner;`
- [ ] 配置MCP访问权限

---

### 0.2 数据库Schema初始化

**文件：** `scripts/init_db.sql`

```sql
-- POI主表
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

    -- 索引
    CONSTRAINT check_rating CHECK (rating >= 0 AND rating <= 5)
);

-- 全文索引（如果数据库支持）
CREATE INDEX idx_fts_name ON pois USING GIN (to_tsvector('english', name));
CREATE INDEX idx_fts_summary ON pois USING GIN (to_tsvector('english', editorial_summary));

-- 向量索引（PostgreSQL pgvector）
CREATE INDEX idx_vec ON pois USING ivfflat (embedding vector_cosine_ops)
WITH (lists = 100);

-- 地理位置索引
CREATE INDEX idx_location ON pois (city, state);
CREATE INDEX idx_category ON pois (primary_category);
```

**任务清单：**
- [ ] 创建 `scripts/init_db.sql`
- [ ] 执行SQL初始化Schema
- [ ] 验证表结构 `\d pois`
- [ ] 测试插入样例数据

---

### 0.3 POI数据准备与导入

**文件：** `scripts/import_pois.py`

```python
import pandas as pd
from sqlalchemy import create_engine
from openai import OpenAI  # 用于生成embeddings

# 配置
DATABASE_URL = "postgresql://user:pass@localhost:5432/crag_travelplanner"
EMBEDDING_MODEL = "text-embedding-v4"  # Qwen或OpenAI
POI_DATA_PATH = "data/pois.csv"

def generate_embedding(text: str) -> list[float]:
    """生成文本嵌入"""
    client = OpenAI(base_url="...", api_key="...")
    response = client.embeddings.create(
        model=EMBEDDING_MODEL,
        input=text
    )
    return response.data[0].embedding

def import_pois(csv_path: str):
    """导入POI数据"""
    df = pd.read_csv(csv_path)
    engine = create_engine(DATABASE_URL)

    # 为每个POI生成embedding
    df['embedding'] = df['editorial_summary'].apply(generate_embedding)

    # 批量插入
    df.to_sql('pois', engine, if_exists='append', index=False)
    print(f"Imported {len(df)} POIs")

if __name__ == "__main__":
    import_pois(POI_DATA_PATH)
```

**任务清单：**
- [ ] 准备POI数据CSV（至少100条测试数据）
- [ ] 创建 `scripts/import_pois.py`
- [ ] 配置Embedding API（Qwen或OpenAI）
- [ ] 执行数据导入
- [ ] 验证数据 `SELECT COUNT(*) FROM pois;`
- [ ] 测试向量查询 `SELECT * FROM pois ORDER BY embedding <-> '[...]' LIMIT 5;`

**数据源建议：**
- Google Places API（需付费）
- 开源POI数据集（OpenStreetMap, Yelp Dataset等）
- 自建测试数据（Faker生成）

---

### 0.4 LLM环境配置

**文件：** `.env.example`

```bash
# LLM配置
QWEN_API_KEY=sk-xxxxxxxxxxxxxxxx
QWEN_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
QWEN_MODEL=qwen-plus

# Fallback模型（可选）
GEMINI_API_KEY=AIzaSy...
GEMINI_MODEL=gemini-1.5-pro

# 数据库配置
DATABASE_URL=postgresql://user:pass@localhost:5432/crag_travelplanner

# Embedding配置
EMBEDDING_API_KEY=sk-xxxxxxxxxxxxxxxx
EMBEDDING_MODEL=text-embedding-v4
EMBEDDING_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1

# 环境
ENVIRONMENT=development
LOG_LEVEL=INFO
```

**文件：** `seekdb_agent/config.py`

```python
from pydantic_settings import BaseSettings
from functools import lru_cache

class Settings(BaseSettings):
    # LLM
    qwen_api_key: str
    qwen_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    qwen_model: str = "qwen-plus"

    # Fallback LLM（可选）
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-1.5-pro"

    # Database
    database_url: str

    # Embedding
    embedding_api_key: str
    embedding_model: str = "text-embedding-v4"
    embedding_base_url: str

    # App
    environment: str = "development"
    log_level: str = "INFO"

    class Config:
        env_file = ".env"

@lru_cache()
def get_settings() -> Settings:
    return Settings()
```

**任务清单：**
- [ ] 注册Qwen API账号 (https://dashscope.aliyun.com)
- [ ] 获取API Key
- [ ] 创建 `.env` 文件（复制自 `.env.example`）
- [ ] 填写API凭证
- [ ] 创建 `seekdb_agent/config.py`
- [ ] 测试LLM连接
```python
from langchain_openai import ChatOpenAI
from seekdb_agent.config import get_settings

settings = get_settings()
llm = ChatOpenAI(
    model=settings.qwen_model,
    api_key=settings.qwen_api_key,
    base_url=settings.qwen_base_url
)
response = llm.invoke("Hello")
print(response.content)
```

---

### 0.5 项目依赖配置

**文件：** `pyproject.toml`

```toml
[project]
name = "crag-travelplanner"
version = "0.1.0"
description = "CRAG-based Travel Planning Agent with Hybrid Search"
requires-python = ">=3.11"
dependencies = [
    # LangChain生态
    "langgraph>=0.2.0",
    "langchain>=1.0.0",
    "langchain-openai>=0.1.0",

    # 数据库
    "sqlalchemy>=2.0.0",
    "psycopg2-binary>=2.9.0",  # PostgreSQL
    "pgvector>=0.2.0",         # Vector扩展

    # 工具库
    "pydantic>=2.0.0",
    "pydantic-settings>=2.0.0",
    "python-dotenv>=1.0.0",
    "tenacity>=8.0.0",         # 重试

    # API服务
    "fastapi>=0.110.0",
    "uvicorn>=0.27.0",

    # 数据处理
    "pandas>=2.0.0",
    "numpy>=1.24.0",

    # 监控
    "langsmith>=0.1.0",        # 可选：LLM追踪
]

[project.optional-dependencies]
dev = [
    "pytest>=7.4.0",
    "pytest-asyncio>=0.21.0",
    "httpx>=0.25.0",           # FastAPI测试
    "black>=23.0.0",
    "ruff>=0.1.0",
    "mypy>=1.7.0",
]

[build-system]
requires = ["setuptools>=68.0"]
build-backend = "setuptools.build_meta"

[tool.ruff]
line-length = 100
target-version = "py311"

[tool.black]
line-length = 100
target-version = ['py311']

[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"
```

**任务清单：**
- [ ] 创建 `pyproject.toml`
- [ ] 安装依赖 `pip install -e .`
- [ ] 安装开发依赖 `pip install -e ".[dev]"`
- [ ] 验证安装 `python -c "import langgraph; print(langgraph.__version__)"`

---

### 0.6 CI/CD配置

**文件：** `.github/workflows/test.yml`

```yaml
name: Tests

on:
  push:
    branches: [ main, develop ]
  pull_request:
    branches: [ main ]

jobs:
  test:
    runs-on: ubuntu-latest

    services:
      postgres:
        image: pgvector/pgvector:pg16
        env:
          POSTGRES_PASSWORD: postgres
          POSTGRES_DB: test_db
        options: >-
          --health-cmd pg_isready
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5
        ports:
          - 5432:5432

    steps:
      - uses: actions/checkout@v3

      - name: Set up Python
        uses: actions/setup-python@v4
        with:
          python-version: '3.11'
          cache: 'pip'

      - name: Install dependencies
        run: |
          pip install -e ".[dev]"

      - name: Run tests
        env:
          DATABASE_URL: postgresql://postgres:postgres@localhost:5432/test_db
          QWEN_API_KEY: ${{ secrets.QWEN_API_KEY }}
        run: |
          pytest tests/ -v --cov=seekdb_agent --cov-report=xml

      - name: Upload coverage
        uses: codecov/codecov-action@v3
        with:
          file: ./coverage.xml
```

**任务清单：**
- [ ] 创建 `.github/workflows/test.yml`
- [ ] 在GitHub Secrets中添加 `QWEN_API_KEY`
- [ ] 推送代码触发CI
- [ ] 验证测试通过

---

## Phase 1: 核心组件开发（预计2-3天，优化后）

**重要更新：** 利用SeekDB内置Hybrid Search和LangChain v1 Middleware模式，工作量从3-5天减少到2-3天

### 1.1 State定义

**文件：** `seekdb_agent/state.py`

```python
from typing import TypedDict, Literal, Optional
from pydantic import BaseModel

# 类型定义（对齐设计文档）
SearchMode = Literal["semantic", "keyword", "hybrid"]
QualityLevel = Literal["good", "poor", "irrelevant"]
ErrorType = Literal["too_few", "irrelevant", "semantic_drift", "not_found"]

class UserFeatures(TypedDict):
    """用户特征（对齐设计文档）"""
    destination: Optional[str]
    interests: list[str]
    travel_days: Optional[int]
    budget_meal: Optional[str]
    transportationOptions: Optional[str]
    travelPaceOptions: Optional[str]
    must_visit: list[str]
    dietaryOptions: list[str]

class POIResult(BaseModel):
    """SeekDB搜索结果"""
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

class CRAGState(TypedDict):
    """CRAG工作流状态"""
    messages: list[dict]
    last_rag_query: str
    user_features: UserFeatures
    feature_complete: bool
    missing_features: list[str]
    search_results: list[POIResult]
    result_quality: QualityLevel
    # Query Refinement
    error_type: Optional[ErrorType]
    refined_query: Optional[str]
    retry_count: int
    tried_queries: list[str]
    # 最终状态
    fallback_triggered: bool
    final_response: str
```

**任务清单：**
- [ ] 创建 `seekdb_agent/state.py`
- [ ] 定义所有类型和State Schema
- [ ] 编写State验证测试

---

### 1.2 TF-IDF Sparse Encoder（从notebook复用）

**⚠️ 重要更新：** 使用SeekDB内置Hybrid Search，无需手动实现RRF融合！

**文件：** `seekdb_agent/db/sparse_encoder.py`

```python
import re
import math
from collections import Counter

# 停用词（过滤常见词）
STOPWORDS = {
    'the', 'and', 'for', 'with', 'that', 'this', 'are', 'was', 'were', 'been',
    'has', 'have', 'had', 'its', 'our', 'their', 'from', 'which', 'may', 'can',
    # ... 完整列表见 RAGdatabase/oceanbase/example/05-hybrid-search.ipynb
}

class TFIDFEncoder:
    """基于词汇表的TF-IDF编码器（OceanBase 500K维度限制内）

    来源：RAGdatabase/oceanbase/example/05-hybrid-search.ipynb
    """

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

        for doc in documents:
            terms = set(self.tokenize(doc))
            for term in terms:
                doc_freq[term] += 1

        top_terms = doc_freq.most_common(self.max_vocab_size)

        for idx, (term, df) in enumerate(top_terms):
            self.vocab[term] = idx
            self.idf[term] = math.log(self.doc_count / df) + 1

    def encode(self, text):
        """编码文本为稀疏TF-IDF向量"""
        terms = self.tokenize(text)
        term_freq = Counter(terms)

        sparse_vec = {}
        for term, tf in term_freq.items():
            if term in self.vocab:
                idx = self.vocab[term]
                max_tf = max(term_freq.values()) if term_freq else 1
                tfidf = (tf / max_tf) * self.idf[term]
                sparse_vec[idx] = tfidf

        return sparse_vec
```

**文件：** `seekdb_agent/db/hybrid_search.py`

```python
from langchain_oceanbase.vectorstores import OceanbaseVectorStore
from seekdb_agent.config import get_settings
from seekdb_agent.state import POIResult
from seekdb_agent.db.sparse_encoder import TFIDFEncoder

settings = get_settings()

# 全局TF-IDF编码器（在数据导入后fit）
tfidf_encoder = None

def init_hybrid_store(embeddings, tfidf_encoder_instance):
    """初始化Hybrid Search Vector Store（启用三种模态）"""
    global tfidf_encoder
    tfidf_encoder = tfidf_encoder_instance

    connection_args = {
        "host": settings.database_host,
        "port": settings.database_port,
        "user": settings.database_user,
        "password": settings.database_password,
        "db_name": settings.database_name,
    }

    hybrid_store = OceanbaseVectorStore(
        embedding_function=embeddings,
        table_name="pois_hybrid",
        connection_args=connection_args,
        vidx_metric_type="l2",
        include_sparse=True,      # ✅ 启用sparse vector (TF-IDF)
        include_fulltext=True,    # ✅ 启用full-text search
        drop_old=False,
        embedding_dim=1024,        # Qwen text-embedding-v4
    )

    return hybrid_store

def hybrid_search(
    hybrid_store: OceanbaseVectorStore,
    query: str,
    user_features: dict,
    search_mode: str = "balanced",
    top_k: int = 20
) -> list[POIResult]:
    """
    使用SeekDB内置Hybrid Search（自动RRF融合）

    Args:
        hybrid_store: OceanbaseVectorStore实例
        query: 搜索查询
        user_features: 用户特征
        search_mode: 搜索模式（balanced/semantic/keyword/exact）
        top_k: 返回结果数量
    """
    # 权重配置（基于notebook示例）
    weight_presets = {
        "balanced": {'vector': 0.4, 'sparse': 0.3, 'fulltext': 0.3},
        "semantic": {'vector': 0.7, 'sparse': 0.2, 'fulltext': 0.1},
        "keyword": {'vector': 0.2, 'sparse': 0.6, 'fulltext': 0.2},
        "exact": {'vector': 0.1, 'sparse': 0.2, 'fulltext': 0.7},
    }

    weights = weight_presets.get(search_mode, weight_presets["balanced"])

    # 生成sparse query vector
    sparse_query = tfidf_encoder.encode(query)

    # 调用SeekDB内置Hybrid Search（自动融合）
    results = hybrid_store.advanced_hybrid_search(
        vector_query=query,
        sparse_query=sparse_query,
        fulltext_query=query,
        modality_weights=weights,
        k=top_k
    )

    # 转换为POIResult
    return [POIResult(
        id=doc.metadata.get('id'),
        name=doc.metadata.get('name'),
        city=doc.metadata.get('city'),
        latitude=doc.metadata.get('latitude'),
        longitude=doc.metadata.get('longitude'),
        rating=doc.metadata.get('rating'),
        reviews_count=doc.metadata.get('reviews_count'),
        price_level=doc.metadata.get('price_level'),
        primary_category=doc.metadata.get('primary_category'),
        editorial_summary=doc.page_content,
        score=doc.metadata.get('score', 0.0),
    ) for doc in results]
```

**任务清单：**
- [ ] 从notebook复制TFIDFEncoder到 `sparse_encoder.py`
- [ ] 创建 `hybrid_search.py`（封装SeekDB）
- [ ] 在数据导入后训练TF-IDF encoder
- [ ] 测试三种搜索模式（balanced/semantic/keyword）
- [ ] 验证权重配置效果

**工作量：** 0.5天（原1天，减少50%）

---

### 1.3 Prompts管理

**文件：** `seekdb_agent/prompts/collector.py`

```python
COLLECTOR_PROMPT = """
你是一个旅游偏好提取专家。从用户对话中提取以下结构化信息：

**必填字段：**
- destination: 目的地城市
- interests: 兴趣标签（如：美食、历史、自然、购物等）
- travel_days: 旅行天数
- budget_meal: 每餐预算范围（如：低、中、高）
- transportationOptions: 通勤方式（如：公共交通、自驾、步行等）
- travelPaceOptions: 旅行节奏（如：悠闲、适中、紧凑）

**可选字段：**
- must_visit: 必去景点列表
- dietaryOptions: 餐饮偏好（如：素食、清真等）

请以JSON格式返回提取的信息。如果某字段未提及，使用null。

**示例输出：**
```json
{
    "destination": "杭州",
    "interests": ["美食", "历史", "自然"],
    "travel_days": 3,
    "budget_meal": "中",
    "transportationOptions": "公共交通",
    "travelPaceOptions": "适中",
    "must_visit": ["西湖", "灵隐寺"],
    "dietaryOptions": []
}
```
"""
```

**文件：** `seekdb_agent/prompts/evaluator.py`

```python
EVALUATOR_PROMPT = """
你是一个搜索质量评估专家。评估搜索结果是否满足用户需求。

**输入：**
- 用户特征
- 搜索查询
- 搜索结果列表

**评估标准：**
1. **good**: 结果相关且充分覆盖需求（>70% confidence）
   - 数量充足（≥5条）
   - 类型多样化
   - 高度相关

2. **poor**: 部分相关但不完整
   - 数量不足（<3条）→ error_type: "too_few"
   - 相关性低（<50%）→ error_type: "irrelevant"
   - 语义偏移 → error_type: "semantic_drift"

3. **irrelevant**: 完全不相关
   - 无匹配结果 → error_type: "not_found"

**输出JSON格式：**
```json
{
    "quality": "good" | "poor" | "irrelevant",
    "error_type": "too_few" | "irrelevant" | "semantic_drift" | "not_found" | null,
    "confidence": 0.85,
    "reasoning": "结果数量充足且高度相关..."
}
```
"""
```

**文件：** `seekdb_agent/prompts/refiner.py`

```python
REFINER_PROMPT = """
你是一个查询优化专家。基于搜索失败的原因，修正查询以提升结果质量。

**修正策略：**

1. **too_few** (结果太少)：
   - 放宽约束条件
   - 扩大搜索范围
   - 使用更通用的关键词

2. **irrelevant** (不相关)：
   - 提取核心意图
   - 重构查询
   - 添加关键约束

3. **semantic_drift** (语义偏移)：
   - 切换搜索模式
   - 使用同义词
   - 简化查询

4. **not_found** (无结果)：
   - 模糊匹配
   - 同义词替换
   - 放宽地理范围

**输入：**
- 原查询
- 错误类型
- 已尝试查询列表
- 用户特征

**输出：**修正后的查询（纯文本，不要JSON）

**示例：**
原查询: "杭州西湖附近的米其林餐厅"
错误: too_few
修正: "杭州高端餐厅推荐"
"""
```

**任务清单：**
- [ ] 创建 `seekdb_agent/prompts/` 目录
- [ ] 编写 `collector.py`
- [ ] 编写 `evaluator.py`
- [ ] 编写 `refiner.py`
- [ ] 编写 `generator.py` (Response Generation)
- [ ] 测试Prompt效果

---

### 1.4 节点与Middleware实现（混合架构）

**🔄 架构决策：** LangGraph纯函数节点 + LangChain v1 Middleware

**纯函数节点（3个）：**
1. Collector - 特征提取
2. Validator - 特征验证
3. Generator - 响应生成

**Middleware（3个）：**
1. DocumentGradingMiddleware - 质量评估
2. QueryRefinerMiddleware - 查询修正
3. FallbackMiddleware - 兜底处理

---

#### 1.4.1 纯函数节点实现

**文件：** `seekdb_agent/nodes/collector.py`

```python
from langchain_openai import ChatOpenAI
from langchain.messages import SystemMessage
from seekdb_agent.state import CRAGState, UserFeatures
from seekdb_agent.prompts.collector import COLLECTOR_PROMPT
from seekdb_agent.config import get_settings
from tenacity import retry, stop_after_attempt, wait_exponential
import json

settings = get_settings()
llm = ChatOpenAI(
    model=settings.qwen_model,
    api_key=settings.qwen_api_key,
    base_url=settings.qwen_base_url,
    temperature=0.1
)

@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=10))
def _call_llm(messages):
    return llm.invoke(messages).content

def collector_node(state: CRAGState) -> CRAGState:
    """特征提取节点"""
    messages = [
        SystemMessage(content=COLLECTOR_PROMPT),
        *state["messages"]
    ]

    response = _call_llm(messages)

    # 解析JSON响应
    try:
        features = json.loads(response)
    except json.JSONDecodeError:
        # Fallback: 提取代码块中的JSON
        import re
        json_match = re.search(r'```json\n(.*?)\n```', response, re.DOTALL)
        if json_match:
            features = json.loads(json_match.group(1))
        else:
            raise ValueError("Failed to parse LLM response as JSON")

    return {
        **state,
        "user_features": UserFeatures(**features)
    }
```

**文件：** `seekdb_agent/nodes/validator.py`

```python
from seekdb_agent.state import CRAGState

REQUIRED_FIELDS = [
    "destination",
    "interests",
    "travel_days",
    "budget_meal",
    "transportationOptions",
    "travelPaceOptions"
]

def validator_node(state: CRAGState) -> CRAGState:
    """特征验证节点（纯逻辑，无LLM调用）"""
    features = state["user_features"]
    missing = []

    for field in REQUIRED_FIELDS:
        value = features.get(field)
        if value is None or (isinstance(value, list) and len(value) == 0):
            missing.append(field)

    return {
        **state,
        "feature_complete": len(missing) == 0,
        "missing_features": missing
    }
```

#### 1.4.2 Middleware实现（基于notebook示例）

**文件：** `seekdb_agent/middleware/grading.py`

```python
from langchain.agents.middleware import AgentMiddleware
from langchain.tools.tool_node import ToolCallRequest
from langchain_core.messages import ToolMessage
from seekdb_agent.state import CRAGState

class DocumentGradingMiddleware(AgentMiddleware[CRAGState]):
    """评估搜索结果质量（wrap_tool_call拦截）

    来源：RAGdatabase/oceanbase/example/04-corrective-rag.ipynb
    """

    state_schema = CRAGState

    def __init__(self, grader, rag_tool_name: str = "search_pois"):
        self.grader = grader
        self.rag_tool_name = rag_tool_name
        self._pending_grading = None

    def before_model(self, state, runtime) -> dict | None:
        """应用pending grading结果"""
        if self._pending_grading is not None:
            updates = self._pending_grading
            self._pending_grading = None
            return updates
        return None

    def wrap_tool_call(self, request: ToolCallRequest, handler) -> ToolMessage:
        """拦截tool调用，评估质量"""
        result = handler(request)  # 先执行tool

        if request.tool_call.get("name") == self.rag_tool_name:
            query = request.tool_call.get("args", {}).get("query", "")

            # 评估质量
            grade_result = self.grader.invoke({
                "question": query,
                "document": result.content[:2000]
            })

            is_relevant = grade_result.binary_score.lower() == "yes"

            # 存储结果（下次before_model应用）
            self._pending_grading = {
                "last_rag_query": query,
                "result_quality": "good" if is_relevant else "poor",
                "error_type": None if is_relevant else "irrelevant",
            }

        return result
```

**文件：** `seekdb_agent/middleware/refiner.py`（类似结构，检测poor质量触发）

**文件：** `seekdb_agent/middleware/fallback.py`（类似结构，重试耗尽触发）

**详细实现参考：** `docs/core/seekdb_usage_guide_20260103.md` Section 3

---

**任务清单：**

**纯函数节点：**
- [ ] 实现 `collector_node()` - 特征提取
- [ ] 实现 `validator_node()` - 特征验证（纯逻辑）
- [ ] 实现 `generator_node()` - 响应生成
- [ ] 创建 `@tool def search_pois(...)` - 搜索工具

**Middleware：**
- [ ] 从notebook复制并改造 `DocumentGradingMiddleware`
- [ ] 实现 `QueryRefinerMiddleware` - 基于error_type修正查询
- [ ] 实现 `FallbackMiddleware` - 重试耗尽后触发
- [ ] 创建grader（structured output）

**测试：**
- [ ] 单元测试纯函数节点
- [ ] 单元测试Middleware（可独立测试）
- [ ] 集成测试整个workflow

---

### 1.5 LangGraph混合工作流构建

**🔄 混合架构：** LangGraph主流程 + create_agent包装Middleware

**文件：** `seekdb_agent/tools/search.py`

```python
from langchain.tools import tool
from seekdb_agent.db.hybrid_search import hybrid_search

@tool
def search_pois(query: str, search_mode: str = "balanced") -> str:
    """搜索POI数据库（Hybrid Search）

    Args:
        query: 搜索查询
        search_mode: 搜索模式（balanced/semantic/keyword/exact）
    """
    results = hybrid_search(
        hybrid_store,
        query=query,
        user_features={},  # 从state获取
        search_mode=search_mode,
        top_k=20
    )

    # 格式化结果
    formatted = []
    for poi in results:
        formatted.append(f"{poi.name} ({poi.city}) - {poi.editorial_summary}")

    return "\n\n".join(formatted)
```

**文件：** `seekdb_agent/agents/search_agent.py`（工厂函数）

```python
from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
from seekdb_agent.middleware.grading import DocumentGradingMiddleware
from seekdb_agent.middleware.refiner import QueryRefinerMiddleware
from seekdb_agent.middleware.fallback import FallbackMiddleware
from seekdb_agent.tools.search import search_pois
from seekdb_agent.state import CRAGState
from seekdb_agent.config import get_settings

settings = get_settings()

def create_search_agent(
    include_grading: bool = True,
    include_refiner: bool = True,
    include_fallback: bool = True,
    max_retry: int = 2,
):
    """
    创建搜索代理（工厂模式，支持灵活组合middleware）

    Args:
        include_grading: 是否启用质量评估
        include_refiner: 是否启用查询修正
        include_fallback: 是否启用fallback
        max_retry: 最大重试次数

    Returns:
        配置好的Agent实例

    使用场景：
        # 生产环境：全功能
        agent = create_search_agent()

        # 测试：只评估质量（Testing API /test/evaluate）
        agent = create_search_agent(
            include_grading=True,
            include_refiner=False,
            include_fallback=False
        )

        # 测试：评估+修正，无fallback（Testing API /test/refine）
        agent = create_search_agent(
            include_grading=True,
            include_refiner=True,
            include_fallback=False,
            max_retry=1
        )
    """
    llm = ChatOpenAI(model=settings.qwen_model, ...)
    middleware = []

    if include_grading:
        from seekdb_agent.prompts.evaluator import create_grader
        grader = create_grader(llm)
        middleware.append(
            DocumentGradingMiddleware(
                grader=grader,
                rag_tool_name="search_pois"
            )
        )

    if include_refiner:
        middleware.append(
            QueryRefinerMiddleware(
                refiner_llm=llm,
                max_retry=max_retry
            )
        )

    if include_fallback:
        gemini = ChatOpenAI(model="gemini-1.5-pro", ...)
        middleware.append(
            FallbackMiddleware(fallback_llm=gemini)
        )

    return create_agent(
        model=llm,
        tools=[search_pois],
        middleware=middleware,
        state_schema=CRAGState,
        system_prompt="You are a travel recommendation assistant...",
    )
```

**文件：** `seekdb_agent/graph.py`

```python
from langgraph.graph import StateGraph
from seekdb_agent.state import CRAGState
from seekdb_agent.nodes.collector import collector_node
from seekdb_agent.nodes.validator import validator_node
from seekdb_agent.nodes.generator import generator_node
from seekdb_agent.agents.search_agent import create_search_agent

# 创建search_agent节点（使用工厂函数）
def search_agent_node(state: CRAGState) -> CRAGState:
    """搜索代理节点（使用默认配置：全功能）"""
    agent = create_search_agent()  # 默认全部启用
    result = agent.invoke(state)

    return {
        **state,
        **result,  # 合并middleware更新的状态
    }

def create_crag_graph():
    """创建混合架构CRAG工作流图"""
    workflow = StateGraph(CRAGState)

    # 添加节点（纯函数 + agent）
    workflow.add_node("collector", collector_node)        # 纯函数
    workflow.add_node("validator", validator_node)        # 纯函数
    workflow.add_node("search_agent", search_agent_node)  # agent（内含middleware）
    workflow.add_node("generator", generator_node)        # 纯函数

    # 定义边（简化流程）
    workflow.add_edge("collector", "validator")

    # 条件边：验证后决策
    def route_after_validation(state: CRAGState) -> str:
        return "search_agent" if state["feature_complete"] else "ask_user"

    workflow.add_conditional_edges("validator", route_after_validation)
    workflow.add_edge("search_agent", "generator")  # middleware已处理所有重试逻辑

    workflow.set_entry_point("collector")

    return workflow.compile()

# 导出编译好的图
crag_graph = create_crag_graph()
```

**架构说明：**

```
外层LangGraph（可视化工作流）:
┌──────────────────────────────────────────┐
│ collector → validator → search_agent → generator │
└──────────────────────────────────────────┘

search_agent内部（Middleware自动处理）:
┌─────────────────────────────────────────┐
│ search_pois tool                        │
│    ↓                                    │
│ DocumentGradingMiddleware.wrap_tool_call│
│    ├─ quality: good → 继续              │
│    └─ quality: poor ↓                   │
│ QueryRefinerMiddleware.before_model     │
│    ├─ retry < 2 → 修正查询，重新search   │
│    └─ retry ≥ 2 ↓                       │
│ FallbackMiddleware.before_model         │
│    └─ 使用更强策略生成                   │
└─────────────────────────────────────────┘
```

**优势：**
1. ✅ LangGraph工作流简化（4个节点 vs 原7个节点）
2. ✅ CRAG逻辑封装在middleware（关注点分离）
3. ✅ 可视化清晰（主流程一目了然）
4. ✅ Middleware可独立测试

**任务清单：**
- [ ] 创建 `seekdb_agent/tools/search.py` - 定义 `search_pois` 工具
- [ ] 创建 `seekdb_agent/agents/search_agent.py` - 实现 `create_search_agent()` 工厂函数
- [ ] 创建 `seekdb_agent/graph.py` - 实现混合工作流
- [ ] 实现 `search_agent_node()`（使用工厂函数，默认全功能）
- [ ] 实现 `create_crag_graph()`（4节点简化架构）
- [ ] 测试图的编译
- [ ] 测试工厂函数的灵活性（不同middleware组合）
- [ ] 测试端到端流程
- [ ] 可视化图结构（简化后更清晰）

**工厂模式优势验证：**
- [ ] 验证生产环境（默认配置）工作正常
- [ ] 验证Testing API可以灵活组合middleware
- [ ] 验证可以逐个启用middleware进行调试

---

## Phase 2: API服务开发（预计2-3天）

### 2.1 FastAPI应用结构

**文件：** `seekdb_agent/api/main.py`

```python
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from seekdb_agent.api.routers import chat, search, test
from seekdb_agent.config import get_settings

settings = get_settings()

app = FastAPI(
    title="CRAG Agent Service",
    version="1.0.0",
    description="Corrective RAG for travel recommendations"
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 路由
app.include_router(chat.router, prefix="/api/v1", tags=["chat"])
app.include_router(search.router, prefix="/api/v1", tags=["search"])
app.include_router(test.router, prefix="/api/v1/test", tags=["testing"])

@app.get("/api/v1/health")
async def health():
    return {"status": "healthy", "version": "1.0.0"}
```

**文件：** `seekdb_agent/api/schemas.py`

```python
from pydantic import BaseModel
from typing import Optional, Literal
from seekdb_agent.state import UserFeatures, POIResult, QualityLevel, ErrorType

class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str

class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    user_features: Optional[UserFeatures] = None
    session_id: Optional[str] = None

class ChatResponse(BaseModel):
    session_id: str
    state: dict  # CRAGState序列化
    reply: str
    latency_ms: int
    token_usage: int

class SearchRequest(BaseModel):
    query: str
    user_features: UserFeatures
    search_mode: Literal["semantic", "keyword", "hybrid"] = "hybrid"
    top_k: int = 20
    enable_refinement: bool = True
    max_retry: int = 2

class SearchResponse(BaseModel):
    request_id: str
    results: list[POIResult]
    quality: QualityLevel
    error_type: Optional[ErrorType] = None
    refined_query: Optional[str] = None
    retry_count: int
    fallback_triggered: bool
    latency_ms: int
    token_usage: int
```

**任务清单：**
- [ ] 创建 `seekdb_agent/api/` 目录
- [ ] 实现 `main.py`
- [ ] 实现 `schemas.py`（对齐接口设计文档）
- [ ] 实现 `/chat` endpoint
- [ ] 实现 `/search` endpoint
- [ ] 实现所有Testing API endpoints
- [ ] 测试API响应

---

### 2.2 Testing API实现

**文件：** `seekdb_agent/api/routers/test.py`

```python
from fastapi import APIRouter, HTTPException
from seekdb_agent.nodes.collector import collector_node
from seekdb_agent.nodes.evaluator import evaluator_node
from seekdb_agent.api.schemas import *
import time

router = APIRouter()

@router.post("/collect", response_model=CollectResponse)
async def test_collect(req: CollectRequest):
    """测试特征提取节点"""
    start = time.time()

    state = {
        "messages": [{"role": m.role, "content": m.content} for m in req.messages],
        "user_features": req.current_features or {}
    }

    result = collector_node(state)

    return CollectResponse(
        extracted_features=result["user_features"],
        extraction_confidence={},  # TODO: 实现置信度
        latency_ms=int((time.time() - start) * 1000),
        token_usage=0  # TODO: 追踪token
    )

@router.post("/evaluate", response_model=EvaluateResponse)
async def test_evaluate(req: EvaluateRequest):
    """测试质量评估节点"""
    start = time.time()

    state = {
        "search_results": req.search_results,
        "user_features": req.user_features,
        "last_rag_query": req.query
    }

    result = evaluator_node(state)

    return EvaluateResponse(
        quality=result["result_quality"],
        confidence=0.0,  # TODO: 从评估中提取
        error_type=result.get("error_type"),
        reasoning="",  # TODO: 记录评估理由
        latency_ms=int((time.time() - start) * 1000),
        token_usage=0
    )

# ... 其他测试端点
```

**任务清单：**
- [ ] 实现 `/test/collect`
- [ ] 实现 `/test/validate`
- [ ] 实现 `/test/search-raw`
- [ ] 实现 `/test/evaluate`
- [ ] 实现 `/test/refine`
- [ ] 实现 `/test/search-crag`
- [ ] 编写API测试用例

---

## Phase 3: 测试与优化（预计2-3天）

### 3.1 单元测试

**文件：** `tests/test_nodes.py`

```python
import pytest
from seekdb_agent.nodes.collector import collector_node
from seekdb_agent.nodes.validator import validator_node

def test_collector_extracts_features():
    """测试特征提取"""
    state = {
        "messages": [
            {"role": "user", "content": "我想去杭州玩3天，预算中等"}
        ],
        "user_features": {}
    }

    result = collector_node(state)

    assert result["user_features"]["destination"] == "杭州"
    assert result["user_features"]["travel_days"] == 3
    assert result["user_features"]["budget_meal"] == "中"

def test_validator_detects_missing_fields():
    """测试缺失字段检测"""
    state = {
        "user_features": {
            "destination": "杭州",
            "interests": [],
            "travel_days": None
        }
    }

    result = validator_node(state)

    assert result["feature_complete"] == False
    assert "travel_days" in result["missing_features"]
```

**任务清单：**
- [ ] 编写节点单元测试
- [ ] 编写数据库查询测试
- [ ] 编写Prompt测试
- [ ] 达到 ≥80% 代码覆盖率

---

### 3.2 集成测试

**文件：** `tests/test_integration.py`

```python
import pytest
from seekdb_agent.graph import crag_graph

@pytest.mark.asyncio
async def test_e2e_happy_path():
    """测试端到端流程（质量good）"""
    initial_state = {
        "messages": [
            {"role": "user", "content": "推荐杭州3天旅游，喜欢美食和历史"}
        ],
        "user_features": {},
        "retry_count": 0,
        "tried_queries": [],
        "fallback_triggered": False
    }

    result = await crag_graph.ainvoke(initial_state)

    assert result["feature_complete"] == True
    assert len(result["search_results"]) > 0
    assert result["final_response"] != ""

@pytest.mark.asyncio
async def test_e2e_with_refinement():
    """测试查询修正流程"""
    # TODO: 模拟quality: poor场景
    pass
```

**任务清单：**
- [ ] 编写端到端测试
- [ ] 测试重试逻辑
- [ ] 测试Fallback触发
- [ ] 测试边界情况

---

### 3.3 性能测试与优化

**文件：** `tests/test_performance.py`

```python
import pytest
import time
from seekdb_agent.graph import crag_graph

@pytest.mark.benchmark
def test_latency_without_retry():
    """测试无重试场景延迟"""
    state = {...}  # quality: good场景

    start = time.time()
    result = crag_graph.invoke(state)
    latency = time.time() - start

    assert latency < 5.0, f"Latency {latency}s exceeds 5s target"

@pytest.mark.benchmark
def test_latency_with_retry():
    """测试含重试场景延迟"""
    state = {...}  # quality: poor场景

    start = time.time()
    result = crag_graph.invoke(state)
    latency = time.time() - start

    assert latency < 10.0, f"Latency {latency}s exceeds 10s target"
```

**任务清单：**
- [ ] 编写性能测试
- [ ] 优化数据库查询（索引、查询计划）
- [ ] 优化LLM调用（批处理、缓存）
- [ ] 验证Benchmark目标达成

---

## Phase 4: 部署与监控（预计1-2天）

### 4.1 Docker部署

**文件：** `Dockerfile`

```dockerfile
FROM python:3.11-slim

WORKDIR /app

# 安装依赖
COPY pyproject.toml .
RUN pip install --no-cache-dir -e .

# 复制代码
COPY seekdb_agent/ ./seekdb_agent/
COPY scripts/ ./scripts/

# 暴露端口
EXPOSE 8000

# 启动命令
CMD ["uvicorn", "seekdb_agent.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

**文件：** `docker-compose.yml`

```yaml
version: '3.8'

services:
  postgres:
    image: pgvector/pgvector:pg16
    environment:
      POSTGRES_PASSWORD: ${DB_PASSWORD}
      POSTGRES_DB: crag_travelplanner
    ports:
      - "5432:5432"
    volumes:
      - postgres_data:/var/lib/postgresql/data

  crag-agent:
    build: .
    ports:
      - "8000:8000"
    env_file:
      - .env
    depends_on:
      - postgres

volumes:
  postgres_data:
```

**任务清单：**
- [ ] 创建 `Dockerfile`
- [ ] 创建 `docker-compose.yml`
- [ ] 测试容器构建
- [ ] 测试容器运行
- [ ] 配置生产环境变量

---

### 4.2 监控与日志

**文件：** `seekdb_agent/monitoring.py`

```python
import logging
from langsmith import Client

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)

# LangSmith追踪（可选）
langsmith_client = Client()

def log_node_execution(node_name: str, state: dict, duration_ms: int):
    """记录节点执行"""
    logger.info(f"Node: {node_name}, Duration: {duration_ms}ms")
    # 可添加更多监控逻辑
```

**任务清单：**
- [ ] 配置日志记录
- [ ] 集成LangSmith追踪（可选）
- [ ] 设置性能指标收集
- [ ] 配置告警规则

---

## 总结：任务清单总览

### 开发前准备（Phase 0）
- [ ] 数据库部署
- [ ] Schema初始化
- [ ] POI数据导入
- [ ] LLM环境配置
- [ ] 项目依赖安装
- [ ] CI/CD配置

### 核心开发（Phase 1）
- [ ] State定义
- [ ] 数据库查询层
- [ ] Prompts管理
- [ ] 7个节点实现
- [ ] LangGraph工作流

### API开发（Phase 2）
- [ ] FastAPI应用
- [ ] Production API
- [ ] Testing API
- [ ] API测试

### 测试优化（Phase 3）
- [ ] 单元测试
- [ ] 集成测试
- [ ] 性能测试
- [ ] Benchmark验证

### 部署监控（Phase 4）
- [ ] Docker配置
- [ ] 生产部署
- [ ] 监控配置

---

**预计总工时：** 8-12天（单人全职）

**关键里程碑：**
1. Day 2: 环境准备完成
2. Day 5: 核心节点完成
3. Day 8: API服务完成
4. Day 10: 测试通过
5. Day 12: 生产部署

**下一步：** 创建 `docs/progress/sprint_plan.md` 追踪实际进度
