# D01 · 隔离环境运行手册（runbook）

> 命令均在本 worktree 根 `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/d01` 执行。
> **口令/密钥只经环境变量注入**；严禁写入仓库、证据、命令行日志。

## 1. 隔离端口/库（本包独占，禁止越过）

| 资源 | D01 取值 | 说明 |
|---|---|---|
| 前端 | `http://localhost:5181`（vite，仅 `[::1]` 监听，用 `localhost` 访问） | `/api` 代理到 18001 |
| 后端 | `http://127.0.0.1:18001` | worktree 源码 `uvicorn app.main:app` |
| 元数据库 | PG `localhost:5434 / qa_metadata_test_d01` | alembic head `0234`，186 表 |
| Milvus | `http://localhost:19530` 逻辑库 `qa_d01`（集合 `ontology_embeddings`） | 空集合，隔离库 |
| MinIO | `localhost:9000` bucket `qa-knowledge-sources`（只读探针） | 共享实例上的既有桶，**不写** |
| Neo4j | `bolt://localhost:7688`（`qa-neo4j-test`） | 非共享 7687 |
| MySQL demo | `127.0.0.1:3306 / wms_demo`，用户 `qa_readonly`（只 SELECT） | 库侧只读，写探针被拒 1142 |
| **禁止** | `5173/8000/5433 qa_metadata` 写；`5180/18000/qa_metadata_test_ui06`；`dev12`；`dev1820`；生产 | 他人/共享资源 |

## 2. 环境变量（名字，不含值）

`/tmp/qa_d01/d01.env`（权限 0600，仓外，已 gitignore 外）：`DATABASE_URL`、`TEST_DATABASE_URL`、
`D01_SHARED_PG_URL`、`D01_METADATA_URL`、`D01_BASE_URL`、`D01_FRONTEND_PORT`、`D01_BACKEND_PORT`、
`D01_DB_NAME`、`D01_PG_PORT`、`MILVUS_URI`、`MILVUS_DB_NAME`、`MILVUS_COLLECTION`、`MINIO_ENDPOINT`、
`MINIO_ROOT_USER`、`MINIO_ROOT_PASSWORD`、`NEO4J_URI`、`NEO4J_USER`、`NEO4J_PASSWORD`、
`SECRET_KEY`（d01 隔离库自身）、`SEED_ADMIN_PASSWORD`、`D01_ADMIN_PASSWORD`、`D01_PW_*`（6 身份）、
`D01_MYSQL_RO_USER/PASSWORD/HOST/PORT/SCHEMA`、`APP_ENV`、`AUTH_MODE=real`、`AUTH_STUB_ENABLED=0`、
`ENABLE_NAV_CENTERS=true`、`WIKI_VECTOR_SYNC_ENABLED=false`、`LOG_LEVEL`、`CORS_ORIGINS`。

```bash
set -a; source /tmp/qa_d01/d01.env; set +a
# 仅“业务数据源连通性探针”需用 5433 元库密文的共享 SECRET_KEY（经环境变量临时覆盖，不落盘）
# export SECRET_KEY="$(grep -E '^SECRET_KEY=' <主仓>/docker/.env | tail -1 | cut -d= -f2-)"
```

## 3. 启动/停止隔离环境

```bash
# 后端（18001，worktree 源码）
cd backend && ../backend/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 18001
# 前端（5181）；worktree 的 node_modules 为指向主仓的软链（仓库约定，.gitignore 已覆盖）
cd frontend && ln -sfn <主仓>/frontend/node_modules node_modules
NAV_UI_BACKEND_URL=http://127.0.0.1:18001 NAV_UI_WEB_PORT=5181 \
  npx vite dev --config e2e/vite.nav-ui-real.config.ts --port 5181 --strictPort
# 健康检查（勿用系统代理）
curl -s http://127.0.0.1:18001/api/v1/health
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:5181/
```
停止：按端口精确 kill 18001/5181 对应进程（不要 kill 8000/5173/18000/5180）。

## 4. 可复跑工具与判据

工具位于 `Harness/changes/2026-12-29-v10-d01/tools/`（在 worktree 根运行，`PYTHONPATH=backend`）。

| 工具 | 命令 | 成功判据 |
|---|---|---|
| 环境探针（只读） | `backend/.venv/bin/python tools/env_probe.py --out evidence/env-probe.json --with-business-datasources` | 退出码 0；`summary.failed=0`（8 项） |
| 环境清单（只读） | `backend/.venv/bin/python tools/capture_inventory.py --out deliverables/environment-inventory.json --env-probe evidence/env-probe.json --role-verification deliverables/role-verification.json` | 退出码 0；`errors=[]` |
| 身份开通（幂等） | `backend/.venv/bin/python tools/provision_identities.py --base-url http://127.0.0.1:18001 --out deliverables/identity-matrix.json` | 退出码 0；6/6 PASS（已存在不改口令） |
| 数据源登记 | `backend/.venv/bin/python tools/provision_datasource.py --base-url http://127.0.0.1:18001 --out deliverables/datasource-matrix.json` | 退出码 0；introspect PASS、角色授权 PASS |
| 角色/撤权实测 | `backend/.venv/bin/python tools/verify_identity_matrix.py --base-url http://127.0.0.1:18001 --datasource-id 1 --grants-file deliverables/datasource-matrix.json --out-json deliverables/role-verification.json --out-csv deliverables/role-matrix.csv` | 退出码 0；14/14 PASS（测试后自动回滚到基线） |
| 审批清单 | `python3 tools/build_approval_checklist.py --repo-root . --out-csv deliverables/approval-checklist.csv --out-json deliverables/approval-register.json` | 退出码 0；统计输出 |
| 索引/hooks | `python3 tools/build_evidence_index.py --repo-root . --out-index deliverables/evidence-index.csv --out-hooks deliverables/r18-ledger-hooks.csv` | 退出码 0；索引与 54 行 hooks |

## 5. 注意事项

- **代理**：本机存在系统代理，Python `urllib` 访问 `localhost` 会走代理报 502；工具已显式禁用代理
  （`ProxyHandler({})`）。手工 curl 可用 `--noproxy '*'`。
- **Milvus 逻辑库**：`MILVUS_DB_NAME=qa_d01` 必须存在（已创建）；若重建环境先用 pymilvus
  `create_database('qa_d01')`（写隔离库，勿碰 default）。
- **5433 只读**：不得对其执行任何写/迁移；只用只读连接读 `alembic_version`。
- **pytest**：本包未跑 pytest；如后续跑测试，本机同一时刻只允许一个 pytest：
  `python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest ...`。
- **秘密**：任何证据/日志不得出现明文口令/token；新增工具沿用环境变量注入与脱敏（`env_probe._redact`）。
- **审批**：真实批准前不得把任何 A-01～A-15 项标 PASS；正式实测缺口标 BLOCKED 并写责任人（见 `approval-checklist.csv`）。
