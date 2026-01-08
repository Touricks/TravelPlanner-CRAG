# CRAG TravelPlanner API 使用指南
> 创建时间: 2026-01-07
> 版本: v1.0
> 适用于: Day 8 完成后的 API 服务

---

## 一、快速开始

### 1.1 环境准备

```bash
# 1. 确保 OceanBase 数据库运行中
docker ps | grep oceanbase

# 2. 确保环境变量配置
cp .env.example .env
# 编辑 .env 填写 QWEN_API_KEY 等

# 3. 安装依赖
pip install -e .
```

### 1.2 启动服务

```bash
# 开发模式（热重载）
uvicorn seekdb_agent.api.main:app --reload --port 8000

# 生产模式
uvicorn seekdb_agent.api.main:app --host 0.0.0.0 --port 8000 --workers 4
```

### 1.3 验证服务

```bash
curl http://localhost:8000/health
# 预期输出: {"status":"healthy","version":"1.0.0"}
```

### 1.4 API 文档

- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

---

## 二、Production API

### 2.1 POST /api/v1/chat - 对话接口

**功能**: 与 CRAG Agent 进行多轮对话

#### 冷启动（新会话）

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"message": ""}'
```

**响应**:
```json
{
  "session_id": "uuid-xxx",
  "message": "您好！我是您的旅游规划助手...",
  "user_features": null,
  "feature_complete": null
}
```

#### 正常对话

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{
    "session_id": "uuid-xxx",
    "message": "I want to visit New York for 3 days, I love history and museums"
  }'
```

**响应**:
```json
{
  "session_id": "uuid-xxx",
  "message": "Great! To plan your NYC trip, I need a few more details...",
  "user_features": {
    "destination": "New York",
    "travel_days": 3,
    "interests": ["history", "museums"]
  },
  "feature_complete": false
}
```

#### 完整对话流程

```bash
# 1. 开始新对话
SESSION=$(curl -s -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"message": ""}' | jq -r '.session_id')

# 2. 发送需求
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d "{\"session_id\": \"$SESSION\", \"message\": \"I want to visit NYC for 3 days\"}"

# 3. 补充信息
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d "{\"session_id\": \"$SESSION\", \"message\": \"Medium budget, prefer public transport, 4 places per day\"}"
```

---

### 2.2 POST /api/v1/search - 搜索接口

**功能**: 直接调用 Hybrid Search 搜索 POI

```bash
curl -X POST http://localhost:8000/api/v1/search \
  -H "Content-Type: application/json" \
  -d '{
    "query": "museums in New York",
    "mode": "balanced",
    "top_k": 10,
    "city": "New York"
  }'
```

**参数说明**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| query | string | 必填 | 搜索查询 |
| mode | string | "balanced" | 搜索模式: balanced/semantic/keyword/exact |
| top_k | int | 20 | 返回结果数量 (1-100) |
| city | string | null | 城市过滤 |

**搜索模式权重**:

| 模式 | Vector | Sparse | Fulltext | 适用场景 |
|------|--------|--------|----------|----------|
| balanced | 0.4 | 0.3 | 0.3 | 通用搜索 |
| semantic | 0.7 | 0.2 | 0.1 | 语义理解优先 |
| keyword | 0.2 | 0.6 | 0.2 | 关键词匹配 |
| exact | 0.1 | 0.2 | 0.7 | 精确名称匹配 |

---

## 三、Testing API

用于独立测试 CRAG Agent 各组件。

### 3.1 POST /test/collect - 特征提取测试

**功能**: 测试 collector_node 从用户消息提取结构化特征

```bash
curl -X POST http://localhost:8000/test/collect \
  -H "Content-Type: application/json" \
  -d '{"message": "I want to visit NYC for 3 days, I love history"}'
```

**响应**:
```json
{
  "user_features": {
    "destination": "New York City",
    "travel_days": 3,
    "interests": ["history"],
    "budget_meal": null,
    "transportation": null,
    "pois_per_day": null
  },
  "extraction_success": true
}
```

---

### 3.2 POST /test/validate - 特征验证测试

**功能**: 测试 validator_node 的两级字段分类验证

```bash
curl -X POST http://localhost:8000/test/validate \
  -H "Content-Type: application/json" \
  -d '{
    "user_features": {
      "destination": "NYC",
      "travel_days": 3,
      "interests": ["history"],
      "budget_meal": "medium",
      "transportation": "public",
      "pois_per_day": 4
    }
  }'
```

**响应**:
```json
{
  "feature_complete": true,
  "missing_features": ["must_visit", "dietary_options"],
  "core_fields_status": {
    "destination": true,
    "travel_days": true,
    "interests": true,
    "budget_meal": true,
    "transportation": true,
    "pois_per_day": true
  }
}
```

**字段分类**:
- **核心必填 (6个)**: destination, travel_days, interests, budget_meal, transportation, pois_per_day
- **可选推荐 (2个)**: must_visit, dietary_options

---

### 3.3 POST /test/search-raw - 纯搜索测试

**功能**: 直接测试 hybrid_search 函数（无 CRAG 中间件）

```bash
curl -X POST http://localhost:8000/test/search-raw \
  -H "Content-Type: application/json" \
  -d '{
    "query": "museums in New York",
    "mode": "balanced",
    "top_k": 5,
    "use_rerank": true
  }'
```

**响应**:
```json
{
  "results": [
    {
      "id": "xxx",
      "name": "American Museum of Natural History",
      "city": "New York",
      "rating": 4.6,
      "primary_category": "Museums",
      "score": 1.0
    }
  ],
  "total": 5,
  "search_mode": "balanced",
  "weights": {"vector": 0.4, "sparse": 0.3, "fulltext": 0.3},
  "rerank_applied": true
}
```

---

### 3.4 POST /test/evaluate - 质量评估测试

**功能**: 测试 DocumentGradingMiddleware 的文档相关性评估

```bash
curl -X POST http://localhost:8000/test/evaluate \
  -H "Content-Type: application/json" \
  -d '{
    "query": "historical sites in NYC",
    "document": "The Statue of Liberty is a famous landmark..."
  }'
```

**响应**:
```json
{
  "binary_score": "yes",
  "reasoning": "文档包含历史景点相关信息",
  "is_relevant": true
}
```

---

### 3.5 POST /test/refine - 查询修正测试

**功能**: 测试 QueryRefinerMiddleware 的查询优化能力

```bash
curl -X POST http://localhost:8000/test/refine \
  -H "Content-Type: application/json" \
  -d '{
    "original_query": "good places",
    "error_type": "too_few",
    "interests": ["history", "culture"],
    "destination": "New York"
  }'
```

**参数说明**:

| error_type | 说明 |
|------------|------|
| too_few | 结果太少，需扩大搜索范围 |
| semantic_drift | 语义偏移，需添加限定词 |
| irrelevant | 不相关，需重新构建查询 |

**响应**:
```json
{
  "refined_query": "historical landmarks and cultural sites in New York City",
  "modification_reason": "扩大搜索范围，添加用户兴趣关键词"
}
```

---

### 3.6 POST /test/search-crag - CRAG 搜索测试

**功能**: 测试完整 CRAG 搜索流程（可配置中间件）

```bash
curl -X POST http://localhost:8000/test/search-crag \
  -H "Content-Type: application/json" \
  -d '{
    "query": "recommend museums in New York",
    "user_features": {
      "destination": "New York",
      "interests": ["history", "art"]
    },
    "include_grading": true,
    "include_refiner": true,
    "include_fallback": false,
    "max_retry": 1
  }'
```

**中间件配置**:

| 参数 | 默认值 | 说明 |
|------|--------|------|
| include_grading | true | 启用质量评估 |
| include_refiner | true | 启用查询修正 |
| include_fallback | false | 启用 Gemini 兜底 |
| max_retry | 1 | 最大重试次数 |

**响应**:
```json
{
  "results": [...],
  "result_quality": "good",
  "retry_count": 0,
  "fallback_triggered": false,
  "refined_query": null
}
```

---

## 四、LangGraph 工作流路径

```
路径 1: 冷启动 (message = "")
START → ask_user → END
        (问候语)

路径 2: 特征不完整
START → collector → validator → ask_user → END
        (提取)      (验证失败)   (追问)

路径 3: 特征完整 → 搜索
START → collector → validator → search_agent → generator → END
        (提取)      (验证通过)   (搜索+评估)   (生成回复)
```

---

## 五、代码质量检查

```bash
# 运行完整检查 (格式化 + lint + 类型检查 + 测试)
make check

# 单独运行测试
pytest tests/ -v

# 查看测试覆盖率
pytest tests/ --cov=seekdb_agent --cov-report=html
open htmlcov/index.html
```

---

## 六、常见问题

### Q1: 服务启动失败

```bash
# 检查端口占用
lsof -i :8000

# 检查数据库连接
python -c "from seekdb_agent.db.connection import get_hybrid_store; print('OK')"
```

### Q2: 搜索无结果

```bash
# 检查数据库 POI 数量
docker exec oceanbase obclient -h127.0.0.1 -P2881 -uroot@test -Dcrag_travelplanner \
  -e "SELECT COUNT(*) FROM langchain_pg_embedding;"
```

### Q3: LLM 调用失败

```bash
# 检查 API Key
echo $QWEN_API_KEY

# 测试 LLM 连接
python tests/test_llm_connection.py
```

---

## 七、API 端点汇总

| 端点 | 方法 | 功能 | 标签 |
|------|------|------|------|
| `/health` | GET | 健康检查 | health |
| `/api/v1/chat` | POST | 对话接口 | chat |
| `/api/v1/search` | POST | 搜索接口 | search |
| `/test/collect` | POST | 特征提取测试 | testing |
| `/test/validate` | POST | 特征验证测试 | testing |
| `/test/search-raw` | POST | 纯搜索测试 | testing |
| `/test/evaluate` | POST | 质量评估测试 | testing |
| `/test/refine` | POST | 查询修正测试 | testing |
| `/test/search-crag` | POST | CRAG搜索测试 | testing |

---

**文档版本:** v1.0
**最后更新:** 2026-01-07
