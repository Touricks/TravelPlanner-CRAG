# CRAG TravelPlanner 架构文档

**生成时间**: 2026-01-09
**项目**: CRAG-travelplanner/seekdb_agent
**技术栈**: LangChain v1 + LangGraph + OceanBase Hybrid Search

---

## 1. 系统架构总览

```mermaid
%%{init: {"fontFamily": "monospace", "flowchart": {"curve": "basis"}}}%%
graph TB
    subgraph User["用户层"]
        INPUT([用户输入])
        OUTPUT([最终响应])
    end

    subgraph LangGraph["LangGraph 工作流"]
        ROUTE_START{route_start}
        ASK_USER[ask_user_node]
        COLLECTOR[collector_node]
        VALIDATOR[validator_node]
        ROUTE_VAL{route_after_validation}
        SEARCH_AGENT[search_agent]
        GENERATOR[generator_node]
    end

    subgraph SearchAgent["Search Agent 内部"]
        LLM{LLM Model}
        TOOL(search_pois)
        MW1[DocumentGradingMiddleware]
        MW2[QueryRefinerMiddleware]
        MW3[FallbackMiddleware]
    end

    subgraph Database["数据层"]
        OCEANBASE[(OceanBase<br/>Hybrid Search)]
        RERANK[AI_RERANK]
    end

    INPUT --> ROUTE_START
    ROUTE_START -->|冷启动| ASK_USER
    ROUTE_START -->|有消息| COLLECTOR
    ASK_USER --> OUTPUT
    COLLECTOR --> VALIDATOR
    VALIDATOR --> ROUTE_VAL
    ROUTE_VAL -->|特征缺失| ASK_USER
    ROUTE_VAL -->|特征完整| SEARCH_AGENT
    SEARCH_AGENT --> GENERATOR
    GENERATOR --> OUTPUT

    SEARCH_AGENT -.-> LLM
    LLM -->|action| TOOL
    TOOL -->|observation| LLM
    TOOL --> OCEANBASE
    OCEANBASE --> RERANK
    MW1 -.-> SEARCH_AGENT
    MW2 -.-> SEARCH_AGENT
    MW3 -.-> SEARCH_AGENT

    classDef userNode fill:#e1f5fe,stroke:#01579b,color:#01579b;
    classDef routeNode fill:#fff3e0,stroke:#e65100,color:#e65100;
    classDef nodeStyle fill:#e8f5e9,stroke:#2e7d32,color:#2e7d32;
    classDef agentStyle fill:#f3e5f5,stroke:#7b1fa2,color:#7b1fa2;
    classDef dbStyle fill:#fce4ec,stroke:#c2185b,color:#c2185b;
    classDef mwStyle fill:#fffde7,stroke:#f9a825,color:#f9a825;

    class INPUT,OUTPUT userNode;
    class ROUTE_START,ROUTE_VAL routeNode;
    class ASK_USER,COLLECTOR,VALIDATOR,GENERATOR nodeStyle;
    class SEARCH_AGENT,LLM,TOOL agentStyle;
    class OCEANBASE,RERANK dbStyle;
    class MW1,MW2,MW3 mwStyle;
```

---

## 2. LangGraph 工作流详解

```mermaid
%%{init: {"fontFamily": "monospace", "flowchart": {"curve": "basis"}}}%%
flowchart LR
    subgraph Entry["入口路由"]
        START((START))
        RS{route_start}
    end

    subgraph Nodes["纯函数节点"]
        AU[ask_user_node<br/>询问/问候用户]
        CO[collector_node<br/>提取用户特征]
        VA[validator_node<br/>验证特征完整性]
        GE[generator_node<br/>生成最终响应]
    end

    subgraph Agent["Agent节点"]
        SA[search_agent<br/>CRAG搜索代理]
    end

    subgraph Exit["出口"]
        END_NODE((END))
    end

    START --> RS
    RS -->|"len(user_msg)==0"| AU
    RS -->|"len(user_msg)>0"| CO
    AU --> END_NODE
    CO --> VA
    VA -->|feature_complete=False| AU
    VA -->|missing & !optional_asked| AU
    VA -->|feature_complete=True| SA
    SA --> GE
    GE --> END_NODE
```

---

## 3. Search Agent 内部结构 (ReAct Loop)

```mermaid
%%{init: {"fontFamily": "monospace", "flowchart": {"curve": "basis"}}}%%
graph TD
    subgraph SearchAgent["create_search_agent()"]
        INPUT([CRAGState])
        MODEL{LLM<br/>通义千问/GPT}
        TOOL(search_pois<br/>Hybrid Search Tool)
        OUTPUT([更新后的State])

        INPUT --> MODEL
        MODEL -->|"action: search_pois"| TOOL
        TOOL -->|"observation: POI列表"| MODEL
        MODEL -->|"finish"| OUTPUT
    end

    subgraph Middleware["Middleware Chain"]
        direction TB
        M1[DocumentGradingMiddleware<br/>评估搜索结果质量]
        M2[QueryRefinerMiddleware<br/>修正低质量查询]
        M3[FallbackMiddleware<br/>兜底生成策略]
        M1 --> M2 --> M3
    end

    Middleware -.->|wrap| SearchAgent
```

---

## 4. Middleware 处理流程

```mermaid
%%{init: {"fontFamily": "monospace", "flowchart": {"curve": "basis"}}}%%
flowchart TB
    subgraph Grading["DocumentGradingMiddleware"]
        G1[拦截 search_pois 结果]
        G2{评估质量}
        G3[result_quality=good]
        G4[result_quality=poor<br/>error_type=too_few/irrelevant]
        G1 --> G2
        G2 -->|">=8条 & 相关"| G3
        G2 -->|"<8条 | 不相关"| G4
    end

    subgraph Refiner["QueryRefinerMiddleware"]
        R1{检查 result_quality}
        R2[LLM 重构查询]
        R3[retry_count++]
        R4[继续执行]
        R1 -->|poor & retry<max| R2
        R2 --> R3
        R3 --> R4
        R1 -->|good| R4
    end

    subgraph Fallback["FallbackMiddleware"]
        F1{检查 retry 耗尽}
        F2[Fallback LLM<br/>Gemini/OpenAI]
        F3[生成兜底响应]
        F4[fallback_triggered=True]
        F1 -->|"retry>=max & poor"| F2
        F2 --> F3
        F3 --> F4
    end

    Grading --> Refiner --> Fallback
```

---

## 5. 数据层: Hybrid Search 两阶段检索

```mermaid
%%{init: {"fontFamily": "monospace", "flowchart": {"curve": "basis"}}}%%
flowchart LR
    subgraph Phase1["Phase 1: Hybrid Search"]
        Q[查询文本]
        V[Vector Search<br/>语义相似度]
        S[Sparse Search<br/>TF-IDF关键词]
        F[Fulltext Search<br/>精确匹配]
        RRF[RRF Fusion<br/>分数融合]
        Q --> V & S & F
        V & S & F --> RRF
    end

    subgraph Phase2["Phase 2: AI Rerank"]
        CAND[候选结果 2*k]
        RERANK[OceanBase AI_RERANK<br/>bge-reranker]
        TOP[Top-k 结果]
        CAND --> RERANK --> TOP
    end

    subgraph Weights["搜索模式权重"]
        W1["balanced: V40% S30% F30%"]
        W2["semantic: V70% S20% F10%"]
        W3["keyword: V20% S60% F20%"]
        W4["exact: V10% S20% F70%"]
    end

    RRF --> CAND
    Weights -.-> Phase1
```

---

## 6. 状态定义 (CRAGState)

```mermaid
%%{init: {"fontFamily": "monospace"}}%%
classDiagram
    class AgentState {
        +messages: list~BaseMessage~
    }

    class CRAGState {
        +last_rag_query: str
        +user_features: UserFeatures
        +feature_complete: bool
        +missing_features: list~str~
        +search_results: list~POIResult~
        +result_quality: good|poor|irrelevant
        +error_type: too_few|irrelevant|semantic_drift
        +refined_query: str
        +retry_count: int
        +tried_queries: list~str~
        +fallback_triggered: bool
        +final_response: str
        +optional_asked: bool
    }

    class UserFeatures {
        +destination: str
        +interests: list~str~
        +travel_days: int
        +budget_meal: str
        +transportation: str
        +pois_per_day: int
        +must_visit: list~str~
        +dietary_options: list~str~
    }

    class POIResult {
        +id: str
        +name: str
        +city: str
        +rating: float
        +price_level: int
        +primary_category: str
        +editorial_summary: str
        +score: float
    }

    AgentState <|-- CRAGState
    CRAGState --> UserFeatures
    CRAGState --> POIResult
```

---

## 7. 目录结构

```
seekdb_agent/
├── __init__.py
├── graph.py              # LangGraph 工作流定义
├── state.py              # CRAGState, UserFeatures, POIResult
├── nodes/
│   ├── __init__.py
│   ├── collector.py      # 特征提取节点
│   ├── validator.py      # 特征验证节点
│   ├── ask_user.py       # 用户交互节点
│   └── generator.py      # 响应生成节点
├── agents/
│   └── search_agent.py   # CRAG搜索代理工厂
├── middleware/
│   ├── __init__.py
│   ├── grading.py        # 文档质量评估
│   ├── refiner.py        # 查询修正
│   └── fallback.py       # 兜底策略
├── tools/
│   └── search.py         # search_pois Tool
├── db/
│   ├── connection.py     # OceanBase 连接
│   ├── search.py         # Hybrid Search 核心逻辑
│   ├── sparse_encoder.py # TF-IDF 编码器
│   └── session.py        # 数据库会话
├── prompts/
│   ├── collector.py      # Collector Prompt
│   ├── generator.py      # Generator Prompt
│   ├── evaluator.py      # Grading Prompt
│   ├── refiner.py        # Refiner Prompt
│   └── ask_user.py       # AskUser Prompt
├── llm/
│   └── factory.py        # LLM 工厂 (Qwen/OpenAI/Gemini)
└── api/
    ├── main.py           # FastAPI 入口
    ├── schemas.py        # API Schema
    └── routers/          # API 路由
```

---

## 8. 技术栈总结

| 层级 | 技术 | 说明 |
|------|------|------|
| **工作流** | LangGraph StateGraph | 有状态图执行引擎 |
| **Agent** | LangChain create_agent | ReAct 循环 + Middleware |
| **LLM** | 通义千问 / OpenAI / Gemini | 多模型支持 + Fallback |
| **检索** | OceanBase Hybrid Search | Vector + Sparse + Fulltext |
| **重排** | OceanBase AI_RERANK | bge-reranker 模型 |
| **状态** | TypedDict + Pydantic | 类型安全 + 序列化 |
| **API** | FastAPI | RESTful 接口 |
