# Day 4: Prompts + Collector/Validator 实现设计文档
> Timestamp: 2026-01-05 (更新: 2026-01-05 22:30)
> Status: Reviewed - 已审阅 ✅
> 目的：定义 Day 4 的 Prompts 编写和节点实现的详细设计
> 工作量：1 天（上午：Prompts，下午：节点实现）

---

## 一、任务概览

### 1.1 目标
完成 CRAG Agent 的核心 Prompts 和前三个节点（Collector、Validator、AskUser）的实现，为后续的搜索和评估流程奠定基础。

**工作流：** `START ──▶ Collector ──▶ Validator ──┬──▶ [充足] ──▶ Search`
                                             `└──▶ [不足] ──▶ AskUser`

### 1.2 输出物
**上午（Prompts 编写）：**
- ✅ `seekdb_agent/prompts/collector.py` - 特征提取 Prompt
- ✅ `seekdb_agent/prompts/evaluator.py` - 质量评估 Prompt
- ✅ `seekdb_agent/prompts/refiner.py` - 查询修正 Prompt
- ✅ `seekdb_agent/prompts/generator.py` - 响应生成 Prompt
- ✅ `seekdb_agent/prompts/ask_user.py` - 用户补充信息 Prompt

**下午（节点实现）：**
- ✅ `seekdb_agent/nodes/collector.py` - 特征提取节点
- ✅ `seekdb_agent/nodes/validator.py` - 特征验证节点
- ✅ `seekdb_agent/nodes/ask_user.py` - 用户询问节点
- ✅ `tests/test_nodes.py` - 单元测试

---

## 二、Prompts 设计

### 2.1 Collector Prompt（特征提取）

**功能：** 从用户对话中提取结构化的旅游偏好信息

**输入：** 用户消息历史
**输出：** JSON 格式的 UserFeatures

**Prompt 模板：**
```python
COLLECTOR_PROMPT = """
你是一个旅游偏好提取专家。尝试从用户对话中提取以下结构化信息：

必填字段：
- destination: 目的地城市（如"杭州"）
- travel_days: 旅行天数（整数）
- interests: 兴趣列表（如["历史文化", "美食", "自然风景"]）
- budget_meal: 餐饮预算（"低"/"中"/"高"）
- transportation: 交通偏好（如"公共交通"/"自驾"）
- pois_per_day: 每天游览景点数量（整数，如2、3、4）
- must_visit: 必去景点列表
- dietary_options: 饮食偏好（如["西餐", "中餐"，"烤鸭"，"烤肉"]）

返回格式：
{
    "destination": "杭州",
    "travel_days": 3,
    "interests": ["历史文化", "美食"],
    "budget_meal": "中",
    ...
}

规则：
1. 只提取明确提到的信息，不要推测
2. 如果用户没提到某字段，设为 null 或 []
"""
```

**关键点：**
- 使用 Structured Output（Pydantic Model）确保返回格式正确
- 避免过度推测，保持提取的准确性
- 支持中文输入

---

### 2.2 Evaluator Prompt（质量评估）

**功能：** 评估搜索结果质量，判断是否满足用户需求

**输入：** 搜索结果 + 用户特征 + 查询
**输出：** quality（"good"/"poor"/"irrelevant"） + error_type

**Prompt 模板：**
```python
EVALUATOR_PROMPT = """
你是一个搜索质量评估专家。评估搜索结果是否满足用户需求。

输入信息：
- 用户查询：{query}
- 用户特征：{user_features}
- 搜索结果：{search_results}（Top 20）

评估标准：
1. **good**：结果高度相关，满足用户需求
   - 至少 10 条结果与目的地和兴趣匹配
   - 评分 ≥ 4.0 的景点占比 ≥ 50%

2. **poor**：结果部分相关，但需要优化
   - 结果数量 < 10（too_few）
   - 相关性不足（irrelevant）
   - 语义偏移（semantic_drift）

3. **irrelevant**：结果完全不相关
   - 目的地错误或无结果

返回格式：
{
    "quality": "good" | "poor" | "irrelevant",
    "error_type": "too_few" | "irrelevant" | "semantic_drift" | null,
    "reason": "评估理由"
}
"""
```

**关键点：**
- 明确定义三个质量等级的边界
- error_type 用于后续的 Refiner 决策
- 评估要考虑数量和相关性两个维度

---

### 2.3 Refiner Prompt（查询修正）

**功能：** 根据评估结果生成优化后的查询

**输入：** 原查询 + error_type + 用户特征
**输出：** refined_query

**Prompt 模板：**
```python
REFINER_PROMPT = """
你是一个查询优化专家。根据搜索失败的原因，生成改进的查询。

原查询：{original_query}
失败类型：{error_type}
用户特征：{user_features}
已尝试查询：{tried_queries}

修正策略：
1. **too_few**：扩大搜索范围
   - 添加相关关键词（如：家庭 → 适合家庭、亲子）
   - 放宽约束条件

2. **semantic_drift**：缩小语义范围
   - 添加明确限定词（如：海滩度假 → 海滩度假村）
   - 使用更精确的表达

3. **irrelevant**：重新构建查询
   - 从用户特征重新提取关键意图
   - 使用不同的表达方式

返回格式：
{
    "refined_query": "优化后的查询",
    "modification_reason": "修正原因"
}

注意：避免重复已尝试的查询
"""
```

**关键点：**
- 针对不同错误类型提供不同的修正策略
- 避免循环重试（检查 tried_queries）
- 保持查询的语义一致性

---

### 2.4 Generator Prompt（响应生成）

**功能：** 根据搜索结果生成自然语言旅游建议

**输入：** 搜索结果 + 用户特征
**输出：** 自然语言响应

**Prompt 模板：**
```python
GENERATOR_PROMPT = """
你是一个专业的旅游顾问。根据搜索结果为用户生成个性化的旅游建议。

用户特征：{user_features}
搜索结果：{search_results}

输出要求：
1. 按照用户的旅行天数和兴趣组织推荐
2. 每个景点包含：名称、特色、评分、价格等级
3. 提供实用建议（交通、用餐、游玩时间）
4. 语气友好、专业

格式示例：
"根据您 {travel_days} 天的杭州之旅计划，为您推荐以下景点：

**第一天：历史文化探索**
1. 西湖（评分 4.8）- 必去景点，建议游玩 3-4 小时
   - 特色：江南美景，苏堤春晓
   - 门票：免费

2. 灵隐寺（评分 4.7）- 佛教名刹
   ...

**实用建议：**
- 交通：建议使用公共交通（地铁+公交）
- 用餐：景区附近有众多中档餐厅
"
"""
```

**关键点：**
- 结构化输出（按天/按主题组织）
- 提供实用信息（时间、交通、价格）
- 符合用户的预算和节奏偏好

---

### 2.5 AskUser Prompt（用户补充信息）

**功能：** 根据缺失字段生成友好的提问，引导用户补充信息

**输入：** 历史对话 + missing_features（缺失字段列表）
**输出：** 自然语言提问

**Prompt 模板（支持两级字段）：**
```python
ASK_USER_PROMPT = """
你是一个友好的旅游顾问助手。用户的旅游计划信息需要补充。

缺失字段分类：
- 核心必填字段：{core_missing}（必须填写才能推荐）
- 可选推荐字段：{optional_missing}（填写后能优化推荐）

当前已知信息：{user_features}

请生成一个自然、友好的提问，引导用户补充缺失信息。

**提问策略：**
1. **如果有核心必填字段缺失**：
   - 语气明确但友好，说明这些信息是必需的
   - 例如："为了给您推荐合适的景点，我需要了解..."

2. **如果只有可选推荐字段缺失**：
   - 语气更温和、建议性
   - 例如："如果您有特别想去的景点或饮食偏好，欢迎告诉我，这样可以为您提供更精准的推荐哦 😊"
   - 强调"可选"，不要让用户感到必须回答

**通用要求：**
1. 不要生硬地列举字段名
2. 一次最多询问 2-3 个相关字段
3. 提供具体示例帮助用户理解
4. 结合已知信息，让提问更有针对性

示例输出 1（核心字段缺失）：
"好的，为了给您推荐合适的景点，我还需要了解几个关键信息：
1. 您计划在{destination}停留几天呢？
2. 您对餐饮的预算大概是怎样的？（比如每餐 50 元以下、50-100 元、100 元以上）"

示例输出 2（只有可选字段缺失）：
"明白了！我可以开始为您推荐景点了。

不过，如果您有以下偏好，我可以为您提供更精准的推荐：
- 有没有特别想去的景点？
- 对饮食有特殊要求吗？（比如素食、清真等）

您可以告诉我，也可以直接让我开始推荐 😊"
"""
```

**关键点：**
- **区分核心必填和可选推荐字段**，调整提问语气
- 核心字段缺失：语气明确、直接
- 可选字段缺失：语气温和、建议性，强调"可选"
- 提供具体示例帮助用户理解
- 一次不要询问太多字段（避免用户负担）
- 优先询问核心必填字段

---

## 三、节点实现设计

### 3.1 Collector Node（特征提取节点）

**文件：** `seekdb_agent/nodes/collector.py`

**功能：** 纯函数节点，调用 LLM 提取用户特征

**核心逻辑：**
```python
def collector_node(state: CRAGState) -> dict[str, Any]:
    """
    从用户消息中提取结构化特征

    输入：state["messages"]
    输出：state["user_features"]（更新）
    """
    # 1. 构建 Prompt
    messages = [
        SystemMessage(content=COLLECTOR_PROMPT),
        *state["messages"]
    ]

    # 2. 调用 LLM（使用 Structured Output）
    llm = ChatOpenAI(model="qwen-plus", ...)
    result = llm.with_structured_output(UserFeatures).invoke(messages)

    # 3. 更新 state
    return {"user_features": result}
```

**技术要点：**
- 使用 `with_structured_output()` 确保返回 Pydantic Model
- 添加 `@retry` 装饰器处理 LLM 临时失败
- JSON 解析失败时返回默认值

**依赖：**
- `langchain_openai.ChatOpenAI`
- `seekdb_agent.prompts.collector.COLLECTOR_PROMPT`
- `seekdb_agent.state.UserFeatures`
- `tenacity.retry`

---

### 3.2 Validator Node（特征验证节点）

**文件：** `seekdb_agent/nodes/validator.py`

**功能：** 纯逻辑节点，检查必填字段是否完整

**核心逻辑（选项 C：两级字段分类）：**
```python
def validator_node(state: CRAGState) -> dict[str, Any]:
    """
    验证用户特征完整性 - 两级字段分类

    字段分类：
    1. 核心必填字段（6个）：缺失会导致 feature_complete = False
       - destination, travel_days, interests,
       - budget_meal, transportation, pois_per_day

    2. 可选推荐字段（2个）：缺失会加入 missing_features，但不阻塞流程
       - must_visit, dietary_options

    输出：
    - feature_complete: bool（只看核心必填字段）
    - missing_features: list[str]（包含所有缺失字段：核心+可选）
    """
    user_features = state["user_features"]

    # 核心必填字段（缺失会阻塞）
    core_required_fields = [
        "destination",
        "travel_days",
        "interests",
        "budget_meal",
        "transportation",
        "pois_per_day"
    ]

    # 可选推荐字段（缺失不阻塞，但会提示）
    optional_recommended_fields = [
        "must_visit",
        "dietary_options"
    ]

    missing = []
    core_missing = []

    # 检查核心必填字段
    for field in core_required_fields:
        if _is_field_missing(user_features, field):
            core_missing.append(field)
            missing.append(field)

    # 检查可选推荐字段
    for field in optional_recommended_fields:
        if _is_field_missing(user_features, field):
            missing.append(field)  # 加入 missing，但不影响 feature_complete

    return {
        "feature_complete": len(core_missing) == 0,  # 只看核心字段
        "missing_features": missing  # 包含所有缺失字段（核心+可选）
    }

def _is_field_missing(user_features: dict, field: str) -> bool:
    """检查字段是否缺失"""
    value = user_features.get(field)

    if field == "interests" or field == "must_visit" or field == "dietary_options":
        # 列表字段：检查是否为空列表
        return not value or len(value) == 0
    elif field == "travel_days":
        # 整数字段：检查是否为 None 或 0
        return value is None or value == 0
    else:
        # 字符串字段：检查是否为 None 或空字符串
        return not value or value == ""
```

**技术要点：**
- 纯逻辑函数，无 LLM 调用
- **两级字段分类策略**：
  - 核心必填字段（6个）：缺失会导致 `feature_complete = False`
  - 可选推荐字段（2个）：缺失会加入 `missing_features`，但 `feature_complete` 仍可为 `True`
- 针对不同字段类型使用不同的验证逻辑：
  - 列表字段（interests, must_visit, dietary_options）：检查是否为空列表
  - 整数字段（travel_days）：检查是否为 None 或 0
  - 字符串字段（其他）：检查是否为 None 或空字符串
- **软引导设计**：即使可选字段缺失，也能继续搜索，但会在适当时机提示用户补充

**边界条件：**
- **字符串字段**（destination, budget_meal, transportation, pois_per_day）：
  - `value = None` → 缺失
  - `value = ""` → 缺失
- **整数字段**（travel_days）：
  - `value = None` → 缺失
  - `value = 0` → 缺失
- **列表字段**（interests）：
  - `value = None` → 缺失
  - `value = []` → 缺失
  - `len(value) == 0` → 缺失

**字段分类定义（选项 C）：**

**核心必填字段（6个）** - 缺失会阻塞流程：
- `destination`（目的地）
- `travel_days`（旅行天数）
- `interests`（兴趣列表）
- `budget_meal`（餐饮预算）
- `transportation`（交通偏好）
- `pois_per_day`（每天游览景点数量）

**可选推荐字段（2个）** - 缺失不阻塞，但会提示：
- `must_visit`（必去景点）
- `dietary_options`（饮食偏好）

**工作流逻辑：**
```python
# Validator 输出示例 1：核心字段完整，可选字段缺失
{
    "feature_complete": True,  ✅ 可以继续搜索
    "missing_features": ["must_visit", "dietary_options"]
}
→ 路由：可以选择先询问可选字段，或直接进入 Search

# Validator 输出示例 2：核心字段缺失
{
    "feature_complete": False,  ❌ 必须补充信息
    "missing_features": ["destination", "travel_days", "must_visit", "dietary_options"]
}
→ 路由：强制进入 AskUser，等待用户补充核心字段
```

---

### 3.3 AskUser Node（用户询问节点）

**文件：** `seekdb_agent/nodes/ask_user.py`

**功能：** 当特征不完整时，生成友好的提问引导用户补充信息

**核心逻辑（支持两级字段）：**
```python
def ask_user_node(state: CRAGState) -> dict[str, Any]:
    """
    生成用户补充信息的提问

    输入：
    - state["missing_features"]（所有缺失字段）
    - state["feature_complete"]（核心字段是否完整）
    - state["user_features"]（已知特征）
    - state["messages"]（历史对话）

    输出：
    - 添加一条 AI 消息到 messages
    - 设置 optional_asked 标志（如果只询问可选字段）
    """
    missing_fields = state["missing_features"]
    user_features = state["user_features"]

    # 分类缺失字段
    core_required = [
        "destination", "travel_days", "interests",
        "budget_meal", "transportation", "pois_per_day"
    ]

    core_missing = [f for f in missing_fields if f in core_required]
    optional_missing = [f for f in missing_fields if f not in core_required]

    # 1. 构建 Prompt
    prompt = ASK_USER_PROMPT.format(
        core_missing=core_missing,
        optional_missing=optional_missing,
        user_features=user_features
    )

    messages = [
        SystemMessage(content=prompt),
        *state["messages"]
    ]

    # 2. 调用 LLM 生成提问
    llm = ChatOpenAI(model="qwen-plus", ...)
    response = llm.invoke(messages)

    # 3. 准备返回值
    result = {
        "messages": [AIMessage(content=response.content)]
    }

    # 4. 如果只询问可选字段，设置标志（避免重复询问）
    if len(core_missing) == 0 and len(optional_missing) > 0:
        result["optional_asked"] = True

    return result
```

**技术要点：**
- 纯 LLM 调用节点，不涉及复杂逻辑
- **区分核心必填和可选推荐字段**，调整提问策略
- 如果只询问可选字段，设置 `optional_asked = True`（避免重复询问）
- 输出的消息会添加到对话历史，等待用户回复
- 用户回复后，会重新进入 Collector → Validator 循环

**依赖：**
- `langchain_openai.ChatOpenAI`
- `langchain.messages.AIMessage`
- `seekdb_agent.prompts.ask_user.ASK_USER_PROMPT`

**State 字段更新需求：**
- 需要在 `CRAGState` 中添加 `optional_asked: bool` 字段

---

## 四、单元测试设计

### 4.1 Collector Node 测试

**文件：** `tests/test_nodes.py`

```python
def test_collector_extracts_features():
    """测试特征提取功能"""
    state = {
        "messages": [
            {"role": "user", "content": "我想去杭州玩3天，预算中等，喜欢历史文化"}
        ],
        "user_features": {}
    }

    result = collector_node(state)

    assert result["user_features"]["destination"] == "杭州"
    assert result["user_features"]["travel_days"] == 3
    assert result["user_features"]["budget_meal"] == "中"
    assert "历史文化" in result["user_features"]["interests"]
```

**测试场景：**
1. Happy Path：完整信息提取
2. Partial Info：部分字段缺失
3. LLM Failure：重试机制验证
4. Invalid JSON：异常处理

---

### 4.2 Validator Node 测试

```python
def test_validator_complete_features():
    """测试完整特征验证 - 所有 6 个必填字段都存在"""
    state = {
        "user_features": {
            "destination": "杭州",
            "travel_days": 3,
            "interests": ["历史文化", "美食"],
            "budget_meal": "中",
            "transportation": "公共交通",
            "pois_per_day": "适中"
        }
    }

    result = validator_node(state)

    assert result["feature_complete"] is True
    assert result["missing_features"] == []

def test_validator_missing_single_field():
    """测试缺失单个字段"""
    state = {
        "user_features": {
            "destination": "杭州",
            "travel_days": 3,
            "interests": ["历史文化"],
            "budget_meal": "中",
            "transportation": "公共交通"
            # pois_per_day 缺失
        }
    }

    result = validator_node(state)

    assert result["feature_complete"] is False
    assert "pois_per_day" in result["missing_features"]
    assert len(result["missing_features"]) == 1

def test_validator_missing_multiple_fields():
    """测试缺失多个字段"""
    state = {
        "user_features": {
            "destination": "杭州",
            "travel_days": 3
            # interests, budget_meal, transportation, pois_per_day 缺失
        }
    }

    result = validator_node(state)

    assert result["feature_complete"] is False
    assert len(result["missing_features"]) == 4
    assert "interests" in result["missing_features"]
    assert "budget_meal" in result["missing_features"]
    assert "transportation" in result["missing_features"]
    assert "pois_per_day" in result["missing_features"]

def test_validator_empty_values():
    """测试空值处理"""
    state = {
        "user_features": {
            "destination": "",  # 空字符串
            "travel_days": 0,   # 0
            "interests": [],    # 空列表
            "budget_meal": None,  # None
            "transportation": "公共交通",
            "pois_per_day": "适中"
        }
    }

    result = validator_node(state)

    assert result["feature_complete"] is False
    assert "destination" in result["missing_features"]
    assert "travel_days" in result["missing_features"]
    assert "interests" in result["missing_features"]
    assert "budget_meal" in result["missing_features"]
```

**测试场景：**
1. ✅ 所有 6 个必填字段完整
2. ✅ 缺失单个字段
3. ✅ 缺失多个字段
4. ✅ 空值处理（空字符串、0、空列表、None）
5. ✅ 可选字段缺失不影响验证结果

---

### 4.3 AskUser Node 测试

```python
def test_ask_user_generates_question():
    """测试生成补充信息提问"""
    state = {
        "messages": [
            {"role": "user", "content": "我想去杭州旅游"}
        ],
        "user_features": {
            "destination": "杭州"
        },
        "missing_features": ["travel_days", "budget_meal"]
    }

    result = ask_user_node(state)

    # 验证生成了 AI 消息
    assert len(result["messages"]) == 1
    assert result["messages"][0].type == "ai"

    # 验证消息内容包含缺失字段的提问
    content = result["messages"][0].content
    assert "天" in content or "几天" in content  # 询问 travel_days
    assert "预算" in content or "餐饮" in content  # 询问 budget_meal
```

**测试场景：**
1. 缺失部分必填字段
2. 缺失所有必填字段
3. 结合已知信息生成针对性提问

---

## 五、实现顺序

### 5.1 上午（Prompts 编写）- 2.5 小时

1. **创建 Prompts 目录结构**（10 分钟）
   ```bash
   mkdir -p seekdb_agent/prompts
   touch seekdb_agent/prompts/__init__.py
   ```

2. **编写 5 个 Prompt 文件**（110 分钟）
   - `collector.py` - 30 分钟
   - `evaluator.py` - 30 分钟
   - `refiner.py` - 20 分钟
   - `generator.py` - 10 分钟
   - `ask_user.py` - 20 分钟 ✨ **新增**

3. **Prompt 效果测试**（30 分钟）
   - 使用 LangSmith 或手动测试
   - 验证 Structured Output 格式正确
   - 测试 AskUser 提问质量

---

### 5.2 下午（节点实现）- 4.5 小时

1. **实现 Collector Node**（90 分钟）
   - 编写 `collector.py`（60 分钟）
   - 添加 retry 装饰器（15 分钟）
   - 异常处理（15 分钟）

2. **实现 Validator Node**（40 分钟）
   - 编写 `validator.py`（25 分钟）
   - 边界条件处理（15 分钟）
   - 支持 6 个必填字段检查 ✨ **更新**

3. **实现 AskUser Node**（40 分钟）✨ **新增**
   - 编写 `ask_user.py`（30 分钟）
   - 测试提问生成质量（10 分钟）

4. **编写单元测试**（80 分钟）
   - `test_collector_node`（30 分钟）
   - `test_validator_node`（30 分钟）
   - `test_ask_user_node`（20 分钟）✨ **新增**

5. **运行测试和质量检查**（30 分钟）
   ```bash
   pytest tests/test_nodes.py -v
   make check  # black, ruff, mypy, pytest
   ```

---

## 六、验收标准

### 6.1 Prompts
- [ ] 5 个 Prompt 文件创建完成（collector、evaluator、refiner、generator、ask_user）
- [ ] Prompt 模板清晰，包含输入/输出说明
- [ ] Structured Output 格式定义完整
- [ ] AskUser Prompt 能生成友好、自然的提问

### 6.2 节点实现
- [ ] Collector Node 能正确提取用户特征（包括 6 个必填字段）
- [ ] Validator Node 能准确检测缺失字段（支持 6 个必填字段）
- [ ] AskUser Node 能根据缺失字段生成合理提问
- [ ] 添加了 retry 机制和异常处理
- [ ] 代码符合 black、ruff、mypy 规范

### 6.3 测试
- [ ] 单元测试覆盖核心场景（包括 AskUser 节点）
- [ ] 测试全部通过（`pytest tests/test_nodes.py`）
- [ ] 代码质量检查通过（`make check`）

### 6.4 工作流验证
- [ ] Collector → Validator → AskUser 流程可正常运行
- [ ] 当特征完整时，Validator 输出 feature_complete=True
- [ ] 当特征不完整时，AskUser 生成合理提问

---

## 七、依赖和配置

### 7.1 新增依赖
无新增依赖，使用已安装的：
- `langchain>=1.0.0`
- `langchain-openai>=0.1.0`
- `tenacity>=8.0.0`
- `pydantic>=2.0.0`

### 7.2 环境变量
使用现有 `.env` 配置：
```bash
QWEN_API_KEY=sk-xxx
QWEN_MODEL=qwen-plus-latest
```

---

## 八、风险和注意事项

### 8.1 潜在风险
1. **LLM Structured Output 失败**
   - 缓解：使用 retry 机制，提供默认值

2. **Prompt 效果不理想**
   - 缓解：迭代优化，准备多版本 Prompt

3. **JSON 解析错误**
   - 缓解：使用 `with_structured_output()` 替代手动解析

### 8.2 注意事项
- Prompts 使用中文，确保 LLM 支持中文理解
- UserFeatures 字段需与 `state.py` 定义一致
- 测试时使用真实 API，注意 token 消耗

---

## 九、后续计划（Day 5-6）

Day 4 完成后，将为以下工作奠定基础：
- **Day 5**：Middleware 实现（Grading、Refiner、Fallback）
- **Day 6**：LangGraph 工作流集成（包括选项 C 的智能路由逻辑）

**选项 C：工作流路由逻辑**
```
START ──▶ Collector ──▶ Validator ──┬──▶ [feature_complete=False]
                                    │    → AskUser (核心字段缺失，必须询问)
                                    │         │
                                    │         └─→ (等待用户回复) ──┐
                                    │                              │
                                    ├──▶ [feature_complete=True    │
                                    │     AND missing_features > 0  │
                                    │     AND NOT optional_asked]   │
                                    │    → AskUser (可选字段提示，温和询问)
                                    │         │                     │
                                    │         └─→ (用户可选择回复或跳过)
                                    │                              │
                                    └──▶ [feature_complete=True    │
                                         AND (missing_features=0   │
                                              OR optional_asked)]  │
                                         → Search (开始搜索)       │
                                                                   │
                                         ┌─────────────────────────┘
                                         └─→ Collector (重新提取)
```

**路由条件边实现示例（Day 6）：**
```python
def route_after_validation(state: CRAGState) -> str:
    """Validator 后的路由决策"""
    if not state["feature_complete"]:
        # 核心字段缺失，必须询问
        return "ask_user"
    elif len(state["missing_features"]) > 0 and not state.get("optional_asked", False):
        # 可选字段缺失，且未询问过，温和提示一次
        return "ask_user_optional"
    else:
        # 核心字段完整，可以开始搜索
        return "search"
```

**State 更新需求：**
```python
class CRAGState(TypedDict, total=False):
    # ... 现有字段
    optional_asked: bool  # 是否已询问过可选字段（避免重复询问）
```

---

**文档版本：** v3.0
**最后更新：** 2026-01-05 22:30
**状态：** 已审阅 ✅ - 字段优化完成
**变更说明：**
- ✅ **字段优化 (v3.0)**:
  - `travel_pace` → `pois_per_day`（每天游览景点数量）
  - `transportationOptions` → `transportation`
  - `dietaryOptions` → `dietary_options`
  - 更具体、可量化、更符合真实用户表达
- 新增 AskUser Prompt 设计（2.5 节）
- 新增 AskUser Node 实现（3.3 节）
- 更新 Validator 必填字段定义（6 个必填字段）
- 新增 AskUser 单元测试设计
- 更新实现顺序和工作量估算