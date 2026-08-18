# RAG 智能问答服务

基于 FastAPI + PGVector + Redis 的 RAG（检索增强生成）智能问答服务。

## 项目结构

```
now_project/
├── main.py              # FastAPI 服务入口
├── requirements.txt     # Python 依赖
├── Dockerfile           # 镜像构建文件
├── docker-compose.yaml  # 多服务编排
└── .gitignore           # Git 忽略规则
```

## 技术栈

| 组件 | 技术 | 说明 |
|------|------|------|
| Web 框架 | FastAPI | 高性能异步 Web 框架 |
| 向量数据库 | PGVector (PostgreSQL 16) | 存储文档向量，支持相似度检索 |
| 缓存 | Redis 7 | 缓存查询结果，加速响应 |
| 容器化 | Docker + Docker Compose | 一键部署 |

## 快速开始

### 环境要求

- Python 3.11+
- Docker & Docker Compose

### 1. 克隆仓库

```bash
git clone https://github.com/你的用户名/仓库名.git
cd 仓库名
```

### 2. 一键启动

```bash
docker compose up -d
```

启动后访问：

- API 文档：http://localhost:8000/docs
- 健康检查：http://localhost:8000/

### 3. 本地开发（不依赖 Docker 构建 API 镜像）

```bash
# 启动 PGVector 和 Redis
docker compose up -d db redis

# 安装依赖
pip install -r requirements.txt

# 启动服务
uvicorn main:app --reload --port 8000
```

## API 接口

### 健康检查

```
GET /
```

响应示例：

```json
{
  "message": "RAG 服务运行中",
  "database": "postgresql://user:pass@db:5432/ragdb",
  "redis": "redis://redis:6379"
}
```

### RAG 查询

```
POST /rag/query
```

请求体：

```json
{
  "question": "年假怎么申请？",
  "top_k": 5,
  "user_id": "user_001"
}
```

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| question | string | 是 | 用户问题 |
| top_k | int | 否 | 返回文档数量，默认 5 |
| user_id | string | 否 | 用户标识 |

响应示例：

```json
{
  "question": "年假怎么申请？",
  "answer": "这是关于「年假怎么申请？」的答案",
  "sources": ["制度文档A.pdf", "员工手册B.pdf"]
}
```

### 文档详情查询

```
POST /detail/query
```

请求和响应格式同上，返回更精准的单文档来源。

## 测试接口

```bash
# 使用 curl
curl -X POST http://localhost:8000/rag/query \
  -H "Content-Type: application/json" \
  -d '{"question": "年假怎么申请？", "top_k": 3}'
```

## 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| DATABASE_URL | postgresql://user:pass@localhost:5432/ragdb | PGVector 连接地址 |
| REDIS_URL | redis://localhost:6379 | Redis 连接地址 |

## Docker Compose 服务

| 服务 | 端口 | 说明 |
|------|------|------|
| api | 8000 | FastAPI 服务 |
| db | 5432 | PGVector 向量数据库 |
| redis | 6379 | Redis 缓存 |

## 常用命令

```bash
# 启动服务
docker compose up -d

# 查看日志
docker compose logs -f

# 重启 API
docker compose restart api

# 停止服务
docker compose down
```

## License

MIT
