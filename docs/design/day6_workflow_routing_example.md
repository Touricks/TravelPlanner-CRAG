# Day 6: LangGraph 工作流路由示例
> Timestamp: 2026-01-05 23:50
> 目的：展示如何在 LangGraph 中集成冷启动问候和补充信息流程

---

## 一、完整工作流设计

### 1.1 工作流图

```
用户请求 → START
            ↓
      检测冷启动？
            ↓
    ┌───────┴───────┐
    ↓               ↓
  是（无消息）      否（有消息）
    ↓               ↓
 AskUser          Collector
 (问候语)         (提取特征)
    ↓               ↓
   END            Validator
                     ↓
              ┌──────┴──────┐
              ↓             ↓
        feature_complete   feature_complete
           = True          = False
              ↓             ↓
           Search        AskUser
           (搜索)        (补充信息)
              ↓             ↓
          Evaluator       END
              ↓
          Generator
              ↓
            END
```

---

## 二、路由函数实现

### 2.1 入口路由（冷启动检测）

```python
# seekdb_agent/graph.py

from langchain_core.messages import HumanMessage
from langgraph.graph import StateGraph, END

def route_start(state: CRAGState) -> str:
    """
    入口路由：检测是否为冷启动

    冷启动条件：没有用户消息（HumanMessage）

    Returns:
        - "ask_user" - 冷启动，发送问候语
        - "collector" - 正常流程，提取特征
    """
    messages = state.get("messages", [])

    # 检查是否有用户消息
    user_messages = [m for m in messages if isinstance(m, HumanMessage)]

    if len(user_messages) == 0:
        # 冷启动：没有用户消息
        return "ask_user"
    else:
        # 正常流程：有用户消息
        return "collector"


def route_after_validation(state: CRAGState) -> str:
    """
    Validator 后的路由：根据特征完整性决定下一步

    Returns:
        - "search" - 特征完整，开始搜索
        - "ask_user" - 特征不完整，询问用户
    """
    if not state.get("feature_complete", False):
        # 核心字段缺失，必须询问
        return "ask_user"
    elif len(state.get("missing_features", [])) > 0 and not state.get("optional_asked", False):
        # 可选字段缺失，且未询问过，温和提示一次
        return "ask_user"
    else:
        # 核心字段完整，可以开始搜索
        return "search"
```

---

## 三、工作流构建

### 3.1 完整 graph.py 示例

```python
# seekdb_agent/graph.py

from langgraph.graph import StateGraph, END

from seekdb_agent.nodes.ask_user import ask_user_node
from seekdb_agent.nodes.collector import collector_node
from seekdb_agent.nodes.validator import validator_node
from seekdb_agent.state import CRAGState


def create_workflow():
    """创建 CRAG 工作流"""

    # 1. 创建图
    workflow = StateGraph(CRAGState)

    # 2. 添加节点
    workflow.add_node("ask_user", ask_user_node)
    workflow.add_node("collector", collector_node)
    workflow.add_node("validator", validator_node)
    # workflow.add_node("search", search_node)  # Day 5 实现
    # workflow.add_node("evaluator", evaluator_node)  # Day 5 实现
    # workflow.add_node("generator", generator_node)  # Day 5 实现

    # 3. 设置入口点（带路由）
    workflow.set_conditional_entry_point(
        route_start,
        {
            "ask_user": "ask_user",    # 冷启动 → 问候
            "collector": "collector",  # 正常流程 → 提取特征
        },
    )

    # 4. 设置边
    # AskUser → END（等待用户回复）
    workflow.add_edge("ask_user", END)

    # Collector → Validator
    workflow.add_edge("collector", "validator")

    # Validator → 条件路由
    workflow.add_conditional_edges(
        "validator",
        route_after_validation,
        {
            "ask_user": "ask_user",  # 缺失字段 → 询问
            "search": END,           # 完整 → 搜索（Day 5 改为 "search"）
        },
    )

    # 5. 编译
    return workflow.compile()


# 创建工作流实例
app = create_workflow()
```

---

## 四、使用示例

### 4.1 场景 1：冷启动（首次对话）

```python
# 用户首次访问，没有消息
state = {
    "messages": []
}

# 调用工作流
result = app.invoke(state)

# 输出：
# {
#     "messages": [
#         AIMessage(content="您好！我是您的专属旅游顾问助手 ✈️\n\n我可以根据您的偏好...")
#     ]
# }
```

**工作流路径：**
```
START → route_start (检测冷启动) → ask_user (问候语) → END
```

### 4.2 场景 2：用户回复后（提取特征）

```python
# 用户回复问候语
state = {
    "messages": [
        AIMessage(content="您好！我是您的专属旅游顾问助手..."),
        HumanMessage(content="我想去杭州玩3天，喜欢历史文化和美食")
    ]
}

# 调用工作流
result = app.invoke(state)

# 工作流会：
# 1. route_start → "collector"（有用户消息）
# 2. collector_node → 提取特征
# 3. validator_node → 验证特征
# 4. route_after_validation → 判断是否需要补充信息
```

**工作流路径（特征完整）：**
```
START → route_start → collector → validator → route_after_validation → search → END
```

**工作流路径（特征缺失）：**
```
START → route_start → collector → validator → route_after_validation → ask_user → END
```

### 4.3 场景 3：补充信息后（继续流程）

```python
# 用户补充缺失信息
state = {
    "messages": [
        AIMessage(content="您好！我是您的专属旅游顾问助手..."),
        HumanMessage(content="我想去杭州玩3天"),
        AIMessage(content="好的，为了给您推荐合适的景点，我还需要了解：\n1. 您对餐饮的预算..."),
        HumanMessage(content="餐饮预算中等，偏好公共交通，每天2-3个景点")
    ],
    "user_features": {
        "destination": "杭州",
        "travel_days": 3
    }
}

# 调用工作流
result = app.invoke(state)

# 工作流会重新提取特征，验证完整性，然后进入搜索
```

---

## 五、API 层集成

### 5.1 FastAPI 端点（Day 7-8）

```python
# seekdb_agent/api/main.py

from fastapi import FastAPI
from pydantic import BaseModel
from langchain_core.messages import HumanMessage, AIMessage

from seekdb_agent.graph import app as workflow_app

app = FastAPI()


class ChatRequest(BaseModel):
    session_id: str | None = None
    message: str


class ChatResponse(BaseModel):
    session_id: str
    message: str


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """
    聊天接口

    处理流程：
    1. 加载会话历史（从数据库/缓存）
    2. 添加用户消息
    3. 调用 LangGraph workflow
    4. 返回 AI 回复
    5. 保存会话历史
    """
    # 1. 加载会话历史
    if request.session_id:
        messages = load_session_history(request.session_id)
    else:
        messages = []  # 新会话，空消息 → 触发冷启动问候

    # 2. 添加用户消息（如果有）
    if request.message:
        messages.append(HumanMessage(content=request.message))

    # 3. 调用 LangGraph workflow
    state = {"messages": messages}
    result = workflow_app.invoke(state)

    # 4. 提取 AI 回复（最后一条 AIMessage）
    ai_messages = [m for m in result["messages"] if isinstance(m, AIMessage)]
    ai_reply = ai_messages[-1].content if ai_messages else "抱歉，出现了错误"

    # 5. 保存会话历史
    session_id = request.session_id or generate_session_id()
    save_session_history(session_id, result["messages"])

    return ChatResponse(
        session_id=session_id,
        message=ai_reply
    )
```

**关键点：**
- ✅ API 层不生成 Message，只负责调用 workflow
- ✅ workflow 内部处理所有逻辑（包括冷启动问候）
- ✅ API 层只负责格式转换（Message ↔ JSON）

---

## 六、测试用例

### 6.1 冷启动测试

```python
# tests/test_workflow_coldstart.py

from langchain_core.messages import AIMessage

from seekdb_agent.graph import app


def test_coldstart_greeting():
    """测试冷启动问候语"""
    # 空消息 → 触发冷启动
    state = {"messages": []}

    result = app.invoke(state)

    # 验证返回了问候语
    assert len(result["messages"]) == 1
    assert isinstance(result["messages"][0], AIMessage)
    assert "旅游顾问" in result["messages"][0].content or "欢迎" in result["messages"][0].content


def test_route_to_collector_with_user_message():
    """测试有用户消息时路由到 Collector"""
    from langchain_core.messages import HumanMessage

    state = {
        "messages": [HumanMessage(content="我想去杭州旅游")]
    }

    result = app.invoke(state)

    # 验证提取了特征
    assert "user_features" in result
    assert result["user_features"]["destination"] == "杭州"
```

---

## 七、总结

### 7.1 架构优势

**职责分离清晰：**
- **AskUser Node**：负责生成所有用户交互消息（问候 + 补充提问）
- **LangGraph Workflow**：负责路由和流程控制
- **API Layer**：只负责 HTTP 请求处理和格式转换

**LangGraph 自动处理：**
- ✅ 状态管理（State 在节点间传递）
- ✅ 消息合并（新消息自动添加到 messages）
- ✅ 流程控制（条件路由、循环等）

**API 层职责单一：**
- ✅ 接收 HTTP 请求
- ✅ 调用 workflow
- ✅ 返回 HTTP 响应
- ❌ 不生成 Message
- ❌ 不处理业务逻辑

### 7.2 实现步骤（Day 6）

1. ✅ 更新 `prompts/ask_user.py` - 添加 `GREETING_PROMPT`
2. ✅ 更新 `nodes/ask_user.py` - 支持冷启动检测
3. ⏳ 创建 `graph.py` - 定义工作流和路由
4. ⏳ 编写测试 - 验证冷启动和路由逻辑

---

**文档版本：** v1.0
**创建时间：** 2026-01-05 23:50
**状态：** 设计方案 ✅
