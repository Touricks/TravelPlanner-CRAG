# Day 3 Hybrid Search 错误日志

> 创建时间: 2026-01-05
> 状态: ✅ 已解决 (2026-01-09)

---

## 问题概述

尝试为POI表启用Hybrid Search（Vector + Sparse + Fulltext）时遇到多个问题。

---

## 错误1: OceanBase权限问题

**现象:**
```
Access denied for user 'root'@'%' to database 'oceanbase'
```

**原因:**
- `.env`中`DATABASE_NAME=oceanbase`配置错误，应为`crag_travelplanner`
- langchain_oceanbase在创建SPARSEVECTOR索引时需要访问oceanbase系统数据库

**解决:**
```bash
# 修复.env
DATABASE_NAME=crag_travelplanner
```

**状态:** ✅ 已解决

---

## 错误2: HuggingFaceEmbeddings与sparse/fulltext不兼容

**现象:**
使用`HuggingFaceEmbeddings` + `include_sparse=True` + `include_fulltext=True`时表创建失败

**原因:**
langchain_oceanbase内部逻辑在使用外部embedding函数时尝试访问oceanbase系统数据库

**临时方案:**
```python
# Step 1: 用None创建表结构（成功）
OceanbaseVectorStore(
    embedding_function=None,  # 使用内置
    include_sparse=True,
    include_fulltext=True,
    drop_old=True,
)

# Step 2: 用外部embedding重新连接
store = OceanbaseVectorStore(
    embedding_function=embeddings,
    drop_old=False,  # 不删除表
)
```

**状态:** ✅ 表创建成功

---

## 错误3: 阿里云Embedding API格式不兼容

**现象:**
```
openai.BadRequestError: contents is neither str nor list of str
```

**原因:**
`langchain_openai.OpenAIEmbeddings`不能直接用于阿里云DashScope API

**解决方案:**
创建自定义`DashScopeEmbeddings`类：

```python
from openai import OpenAI
from langchain_core.embeddings import Embeddings

class DashScopeEmbeddings(Embeddings):
    def __init__(self, model: str = "text-embedding-v4"):
        self.model = model
        self.client = OpenAI(
            api_key=os.getenv("EMBEDDING_API_KEY"),
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        )

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        embeddings = []
        for text in texts:
            response = self.client.embeddings.create(model=self.model, input=text)
            embeddings.append(response.data[0].embedding)
        return embeddings

    def embed_query(self, text: str) -> list[float]:
        response = self.client.embeddings.create(model=self.model, input=text)
        return response.data[0].embedding
```

**状态:** ✅ 已完成

---

## 已完成的工作

1. ✅ TF-IDF Sparse Encoder (`seekdb_agent/db/sparse_encoder.py`)
2. ✅ 迁移脚本 (`scripts/migrate_pg_to_oceanbase_hybrid.py`)
3. ✅ 修复`.env`中的DATABASE_NAME
4. ✅ 创建DashScopeEmbeddings类

---

## 下一步 (✅ 已全部完成)

1. ✅ 运行迁移脚本完成POI数据导入（1024维 + Sparse + Fulltext）
2. ✅ 更新`seekdb_agent/db/search.py`实现完整的Hybrid Search
3. ✅ 更新`seekdb_agent/db/connection.py`使用DashScopeEmbeddings
4. ✅ 编写测试用例
5. ✅ 运行`make check`

---

## 关键配置

```bash
# .env
DATABASE_NAME=crag_travelplanner  # 不是oceanbase！
EMBEDDING_MODEL=text-embedding-v4
EMBEDDING_DIM=1024
EMBEDDING_API_KEY=sk-xxx
```

---

## 相关文件

- `scripts/migrate_pg_to_oceanbase_hybrid.py` - 迁移脚本（含DashScopeEmbeddings）
- `seekdb_agent/db/sparse_encoder.py` - TF-IDF编码器
- `docs/design/day3_hybrid_search_design_20260105.md` - 设计文档
