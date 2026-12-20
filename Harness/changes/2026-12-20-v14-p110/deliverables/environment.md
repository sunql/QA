# P1-10 · 真实服务启动参数、依赖版本与隔离环境标识

## 依赖版本（本 worktree `backend/.venv` 实测）

| 组件 | 版本 |
|---|---|
| Python | 3.12.14 |
| FastAPI | 0.141.1 |
| FastMCP | 4.0.3 |
| Pydantic | 2.13.4 |
| SQLAlchemy | 2.0.51 |
| Alembic | 1.19.1 |
| httpx | 0.28.1 |
| MCP SDK | 随 FastMCP 4.0.3（`__version__` 未暴露 ⇒ unknown） |
| 迁移 head | `0220 (head)`（本包无迁移） |

## 隔离环境标识

| 项 | 值 |
|---|---|
| Worktree | `.worktrees/v14-p110`（分支 `feat/v14-p1-10`，基线 `e8a82983`） |
| PG | `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14p110` |
| Neo4j | `bolt://localhost:7688` |
| Milvus（逻辑库） | `MILVUS_TEST_DB_NAME=qa_v14p110`；测试用死端口 `MILVUS_URI=http://127.0.0.1:19531`（未使用真实 Milvus，未动 `default`） |
| 向量同步 | `WIKI_VECTOR_SYNC_ENABLED=0`（避免测试触发 embedding/Milvus） |
| 业务源 / 生产 | 未连接、未部署、未放行流量 |

## 测试启动参数（实际命令）

```bash
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14p110" \
TEST_NEO4J_URI="bolt://localhost:7688" \
MILVUS_TEST_DB_NAME="qa_v14p110" \
MILVUS_URI="http://127.0.0.1:19531" \
WIKI_VECTOR_SYNC_ENABLED=0 \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly --timeout=300 <suites...>
```

## 真实服务启动参数（T08 真实联调时使用；本次阻塞未启动）

- **后端真实 app**：`APP_ENV` / `AUTH_MODE=real` / `JWT_SECRET`（≥32 字节，由受控环境注入，勿用示例值）
  / `DATABASE_URL` 指向隔离库；`/mcp` 挂载于 ASGI 树末端（`POST /mcp/` 带尾斜杠）。
- **MCP**：streamable-http；`McpAuthMiddleware` 强制 Bearer；外部只读白名单 5 工具。
- **开放 REST**：`/api/v1/open/apps/{appId}/query` 与 `.../runs/{runId}/evidence`；委托 resolver 需 P1-08/P1-06 接入后启用（当前默认 403）。
- **客户端示例**：见 `client-examples.md`（退出码表）。
