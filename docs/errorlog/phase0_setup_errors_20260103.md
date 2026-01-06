# Phase 0 环境配置错误日志
> 日期: 2026-01-03
> 阶段: Phase 0 - 环境准备
> 状态: 已解决

---

## 错误 #1: OceanBase数据库连接被拒绝

### 错误信息
```
❌ 连接失败（OperationalError）:
   错误码: 1045
   错误信息: Access denied for user 'root'@'xxx.xxx.xxx.xxx' (using password: YES)
```

### 错误原因
OceanBase使用**租户（Tenant）**概念，连接时必须使用 `用户名@租户名` 格式。Docker部署的OceanBase默认创建了 `test` 租户。

### 解决方案
修改 `.env` 配置：
```bash
# 错误
DATABASE_USER=root

# 正确
DATABASE_USER=root@test
DATABASE_PASSWORD=              # Docker默认无密码
DATABASE_NAME=oceanbase
```

### 验证
```bash
python tests/test_db_connection.py
# 输出: ✅ 数据库连接成功！
```

---

## 错误 #2: 向量索引创建失败

### 错误信息
```sql
ERROR 1235 (0A000) at line 68: create index on vector or array column is not supported
```

### 错误原因
OceanBase不支持在向量列上使用标准 `CREATE INDEX` 语句。向量索引由 `langchain-oceanbase` 自动管理。

### 解决方案
从 `scripts/init_db.sql` 移除手动创建向量索引：
```sql
-- 错误（已移除）
CREATE INDEX idx_pois_embedding ON pois (embedding);

-- 正确（添加注释说明）
-- 向量索引由langchain-oceanbase自动创建
```

---

## 错误 #3: Embedding API调用失败

### 错误信息
```
❌ Embedding API连接失败: BadRequestError
   Error code: 400 - InvalidParameter: contents is neither str nor list of str.
```

### 错误原因
`langchain_openai.OpenAIEmbeddings` 不兼容通义千问API的接口格式。

#### 接口差异
| 项目 | OpenAI | 通义千问 |
|------|--------|---------|
| 输入参数 | `input: str` | `input: {texts: [str]}` |
| 响应格式 | `data[].embedding` | `output.embeddings[].embedding` |

### 解决方案
创建直接API调用测试（`tests/test_embedding_direct.py`）：
```python
payload = {
    "model": "text-embedding-v4",
    "input": {"texts": ["测试文本"]}  # ✅ 正确格式
}
response = requests.post(url, headers=headers, json=payload)
```

### 验证结果
```bash
python tests/test_embedding_direct.py
# ✅ Embedding API连接成功！
# 📊 向量维度: 1024
```

### 配置更新
```bash
# .env
EMBEDDING_MODEL=text-embedding-v4  # ✅ 推荐
```

---

## 错误 #4: 依赖冲突警告

### 警告信息
```
langchain-google-genai 2.1.10 requires langchain-core<0.4.0,>=0.3.75,
but you have langchain-core 1.2.6 which is incompatible.
```

### 影响评估
- 影响级别：**低**
- ✅ 通义千问正常
- ✅ OceanBase正常
- ⚠️  Gemini可能受影响

### 解决方案
当前可忽略，如需使用Gemini则：
```bash
# 方案1: 降级
pip install langchain-core==0.3.75

# 方案2: 卸载（如不用Gemini）
pip uninstall langchain-google-genai
```

---

## 总结

### 已解决错误
| 错误类型 | 影响 | 状态 |
|---------|------|------|
| 数据库连接 | 高 | ✅ 已解决 |
| 向量索引 | 中 | ✅ 已解决 |
| API兼容性 | 中 | ✅ 已解决 |
| 依赖冲突 | 低 | ⚠️  已缓解 |

### 关键经验
1. OceanBase必须使用 `用户名@租户名` 格式
2. 向量索引由langchain-oceanbase自动管理
3. 不同LLM API格式可能不兼容，需直接测试
4. 依赖版本需要仔细管理

### 预防措施
- [ ] 优先使用官方文档推荐配置
- [ ] 每个集成点编写独立测试
- [ ] 使用固定版本依赖

---

**最后更新:** 2026-01-03
**版本:** v1.0
