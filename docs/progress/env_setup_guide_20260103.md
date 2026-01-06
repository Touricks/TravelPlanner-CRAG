# 环境配置指南 - OceanBase + .env
> 时间戳: 2026-01-03
> 状态: In Progress
> 目的: 配置开发环境（数据库 + LLM API）

---

## 1. 安装依赖包

### 1.1 Python依赖
```bash
# 安装OceanBase Python客户端
pip install pyoceanbase

# 安装LangChain OceanBase支持
pip install langchain-oceanbase

# 其他核心依赖
pip install langchain langgraph langchain-openai
pip install pydantic pydantic-settings python-dotenv
pip install sqlalchemy pandas numpy
```

---

## 2. OceanBase数据库配置

### 2.1 选项A：使用OceanBase Cloud（推荐）
**优势：** 无需本地部署，开箱即用，免费套餐支持开发测试

**步骤：**
1. 访问 https://www.oceanbase.com/free-trial
2. 注册账号并创建免费实例
3. 获取连接信息：
   - Host: `xxx.oceanbase.aliyuncs.com`
   - Port: `2881`
   - Database: `test`（或自定义）
   - User: `root@tenant_name`
   - Password: 设置的密码

### 2.2 选项B：本地Docker部署
```bash
# 拉取OceanBase镜像
docker pull oceanbase/oceanbase-ce:latest

# 启动容器（单机模式）
docker run -d \
  --name oceanbase \
  -p 2881:2881 \
  -e MODE=mini \
  -e OB_ROOT_PASSWORD=your_strong_password \
  -v ob_data:/root/ob \
  oceanbase/oceanbase-ce:latest

# 等待启动（约2-3分钟）
docker logs -f oceanbase

# 验证连接
docker exec -it oceanbase mysql -h127.0.0.1 -P2881 -uroot -pyour_strong_password
```

**本地连接信息：**
- Host: `127.0.0.1`
- Port: `2881`
- Database: `oceanbase`
- User: `root`
- Password: `your_strong_password`

---

## 3. 创建数据库

连接到OceanBase后，执行：

```sql
-- 创建专用数据库
CREATE DATABASE IF NOT EXISTS crag_travelplanner;

-- 使用数据库
USE crag_travelplanner;

-- 验证
SHOW DATABASES;
```

---

## 4. .env 配置文件

### 4.1 创建 .env.example（模板）
```bash
# ==================== LLM配置 ====================
# 通义千问API（主LLM）
QWEN_API_KEY=sk-xxxxxxxxxxxxxxxxxxxxxxxx
QWEN_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
QWEN_MODEL=qwen-plus

# Gemini API（Fallback LLM，可选）
GEMINI_API_KEY=AIzaSyxxxxxxxxxxxxxxxxxx
GEMINI_MODEL=gemini-1.5-pro

# ==================== 数据库配置 ====================
# OceanBase连接
DATABASE_HOST=127.0.0.1
DATABASE_PORT=2881
DATABASE_USER=root
DATABASE_PASSWORD=your_strong_password
DATABASE_NAME=crag_travelplanner

# SQLAlchemy连接URL（自动拼接，无需填写）
# 格式: mysql+pymysql://user:pass@host:port/dbname
DATABASE_URL=mysql+pymysql://${DATABASE_USER}:${DATABASE_PASSWORD}@${DATABASE_HOST}:${DATABASE_PORT}/${DATABASE_NAME}

# ==================== Embedding配置 ====================
# 向量嵌入模型
EMBEDDING_API_KEY=sk-xxxxxxxxxxxxxxxxxxxxxxxx
EMBEDDING_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
EMBEDDING_MODEL=text-embedding-v3
EMBEDDING_DIM=1024

# ==================== 应用配置 ====================
ENVIRONMENT=development
LOG_LEVEL=INFO
API_PORT=8000

# ==================== 可选：LangSmith追踪 ====================
LANGCHAIN_TRACING_V2=false
LANGCHAIN_ENDPOINT=https://api.smith.langchain.com
LANGCHAIN_API_KEY=ls__xxxxxxxxxxxxxxxx
LANGCHAIN_PROJECT=crag-travelplanner
```

### 4.2 实际配置步骤

**步骤1：获取通义千问API Key**
1. 访问 https://dashscope.aliyun.com/
2. 登录/注册阿里云账号
3. 进入"API-KEY管理"
4. 创建新的API Key
5. 复制API Key（以`sk-`开头）

**步骤2：（可选）获取Gemini API Key**
1. 访问 https://makersuite.google.com/app/apikey
2. 创建API Key
3. 复制API Key（以`AIzaSy`开头）

**步骤3：创建 .env 文件**
```bash
# 在项目根目录
cd CRAG-travelplanner
cp .env.example .env

# 编辑.env文件，填入实际凭证
# 注意：.env文件不应提交到Git
```

---

## 5. 验证配置

### 5.1 测试数据库连接
```python
# test_db_connection.py
import pymysql
from dotenv import load_dotenv
import os

load_dotenv()

try:
    conn = pymysql.connect(
        host=os.getenv('DATABASE_HOST'),
        port=int(os.getenv('DATABASE_PORT')),
        user=os.getenv('DATABASE_USER'),
        password=os.getenv('DATABASE_PASSWORD'),
        database=os.getenv('DATABASE_NAME')
    )
    print("✅ 数据库连接成功！")

    cursor = conn.cursor()
    cursor.execute("SELECT VERSION()")
    version = cursor.fetchone()
    print(f"OceanBase版本: {version[0]}")

    conn.close()
except Exception as e:
    print(f"❌ 数据库连接失败: {e}")
```

### 5.2 测试LLM连接
```python
# test_llm_connection.py
from langchain_openai import ChatOpenAI
from dotenv import load_dotenv
import os

load_dotenv()

try:
    llm = ChatOpenAI(
        model=os.getenv('QWEN_MODEL'),
        api_key=os.getenv('QWEN_API_KEY'),
        base_url=os.getenv('QWEN_BASE_URL'),
        temperature=0
    )

    response = llm.invoke("Hello, please respond with 'OK'")
    print("✅ LLM连接成功！")
    print(f"响应: {response.content}")

except Exception as e:
    print(f"❌ LLM连接失败: {e}")
```

---

## 6. 安全注意事项

### 6.1 保护敏感信息
```bash
# 确保.env不被提交到Git
echo ".env" >> .gitignore
echo "*.env" >> .gitignore
echo ".env.*" >> .gitignore
```

### 6.2 环境变量最佳实践
- ✅ 生产环境使用环境变量，不使用.env文件
- ✅ 定期轮换API密钥
- ✅ 使用强密码（数据库）
- ❌ 不在代码中硬编码凭证
- ❌ 不共享.env文件到公共渠道

---

## 7. 故障排查

### 问题1：OceanBase连接超时
**原因：** Docker容器未完全启动
**解决：** 等待2-3分钟，检查日志 `docker logs oceanbase`

### 问题2：通义千问API报错403
**原因：** API Key无效或未开通服务
**解决：**
1. 检查API Key是否正确
2. 确认已开通"通义千问"服务
3. 检查账户余额

### 问题3：pymysql导入错误
**原因：** 未安装MySQL客户端库
**解决：** `pip install pymysql cryptography`

---

## 8. 下一步

配置完成后，执行：
1. ✅ 运行 `test_db_connection.py` 验证数据库
2. ✅ 运行 `test_llm_connection.py` 验证LLM
3. ➡️ 进入下一阶段：创建数据库Schema（`scripts/init_db.sql`）

---

**文档状态：** 待审阅
**最后更新：** 2026-01-03
