# CRAG Travel Planner

基于Corrective RAG技术的智能旅游规划Agent

## 🚀 快速开始

### 1. 环境配置

```bash
# 1. 安装依赖
pip install langchain-oceanbase pymysql cryptography python-dotenv sqlalchemy

# 2. 启动OceanBase（Docker）
docker run -d \
  --name oceanbase \
  -p 2881:2881 \
  -e MODE=mini \
  -e OB_ROOT_PASSWORD=OceanBase123! \
  oceanbase/oceanbase-ce:latest

# 3. 配置环境变量
cp .env.example .env
# 编辑.env文件，填入API Keys

# 4. 初始化数据库
docker exec -i oceanbase mysql -h127.0.0.1 -P2881 -uroot -pOceanBase123! < scripts/init_db.sql

# 5. 测试连接
python test_db_connection.py
python test_llm_connection.py
```

### 2. API Keys获取

- **通义千问**: https://dashscope.aliyun.com/
- **Google Gemini**: https://makersuite.google.com/app/apikey
- **OpenAI**: https://platform.openai.com/api-keys

## 📁 项目结构

```
CRAG-travelplanner/
├── docs/
│   ├── design/              # 设计文档
│   ├── core/                # 技术栈和实施路线图
│   └── progress/            # 开发进度追踪
├── seekdb_agent/            # 主项目代码
│   ├── nodes/               # LangGraph节点
│   ├── middleware/          # LangChain Middleware
│   ├── agents/              # Agent工厂
│   ├── tools/               # LangChain Tools
│   ├── prompts/             # Prompt模板
│   ├── db/                  # 数据库查询层
│   └── api/                 # FastAPI服务
├── scripts/                 # 脚本工具
│   └── init_db.sql         # 数据库初始化
├── tests/                   # 测试用例
├── data/                    # 数据文件
├── .env.example            # 环境变量模板
└── README.md               # 本文件
```

## 🔧 技术栈

- **LLM**: 通义千问 (Qwen) + Gemini (Fallback)
- **向量数据库**: OceanBase + pyobvector
- **Agent框架**: LangGraph + LangChain v1
- **API服务**: FastAPI
- **Hybrid Search**: SeekDB内置功能

## 📖 文档

- [环境配置指南](docs/progress/env_setup_guide_20260103.md)
- [实施路线图](docs/core/implementation_roadmap_20260103.md)
- [Sprint计划](docs/progress/sprint_plan.md)

## 🛠️ 开发状态

当前阶段：**Phase 0 - 环境准备** ✅

- [x] OceanBase Docker部署
- [x] 依赖安装
- [x] 配置文件创建
- [x] 数据库Schema设计
- [ ] API Keys配置（待用户填写）
- [ ] 数据库初始化执行
- [ ] 测试数据导入

## 📝 License

MIT
