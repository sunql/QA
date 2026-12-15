# 本地发版与定向复跑实测（V1.2 批次 1）

> 2026-12-15 · 环境：开发机本地栈（`docker/docker-compose.yml`）· PostgreSQL 5433 · Milvus 真实实例 ·
> 独立测试 Neo4j 7688 · 生产库**未接触**（无生产迁移、无生产回填、无生产推送）。

## 1. 发版产物与自证

| 项 | 值 |
|---|---|
| 后端镜像 | `qa-system-backend:latest` = `sha256:2d6fc133ea61`（arm64 本地构建） |
| 前端镜像 | `qa-system-frontend:latest`，bundle `index-CtWo3FTN.js` |
| worker 镜像名对齐 | `qa-system-backend:latest` → `docker tag` → **`qa-backend:offline`**（`document-worker` 的实际引用名） |
| 编排 worker | compose 由 `build:` 派生镜像名 ⇒ 额外 `docker tag qa-system-backend:latest qa-system-agent-orchestration-worker:latest` |

**镜像 ID 一致性**（三个容器都跑同一份后端代码）：

| 容器 | 镜像 ID |
|---|---|
| `qa-backend` | `sha256:2d6fc133ea61…` |
| `qa-agent-orchestration-worker` | `sha256:2d6fc133ea61…` |
| `qa-document-worker` | `sha256:2d6fc133ea61…` |

**运行态自检**

| 探针 | 结果 |
|---|---|
| `GET /api/v1/health` | 200（★路径是 `/api/v1/health`，`/health` 返 404） |
| `alembic current` | `0213 (head)` |
| 镜像内模块/标记自检 | 通过（`deriveObjectScope` / `stepDependencyScope` / `recheckExportDelivery` / `_ownershipMatches` 均在） |
| 镜像内离线题库校验器 | `scripts.eval.validate_cases` → 题目总数 40 / 结构有效 40 ⇒ 通过 |

> ⚠️ 漏 `docker tag` 的后果：`document-worker` 仍跑旧镜像 ⇒ 编排类功能出现「假超时」
> （DB / 网络 / SQL / 绑定全正常，极难自查）。换镜像必须 backend + 两个 worker 一起 recreate。

## 2. 端点冒烟（真实 JWT）

**账号纪律**：`admin` 口令非默认值 ⇒ **不重置他人口令**，新建专用冒烟账号 `smoke_v12`
（`users` + `user_roles` → `admin` 角色）用于本次验证。

| 探针 | 结果 | 说明 |
|---|---|---|
| `POST /api/v1/auth/login` | 200，拿到 JWT | 冒烟账号登录 |
| `GET /api/v1/business-objects` | 200，返回业务对象目录（`AR` 到货单等） | ONT-01 目录 |
| `GET /api/v1/business-objects/{code}` | 200 | ONT-01 详情 |
| `GET /api/v1/data-permissions?datasourceId=1` | 200 | 授权清单 |
| `GET /api/v1/data-permissions/effective?datasourceId=1` | 200 | 有效权限视图 |
| `GET /api/v1/data-permissions/effective`（缺参） | 422 | 路由已注册（参数校验） |
| `GET /api/v1/sessions/{id}/messages` | 200 | 历史读取 |
| `POST /api/v1/sessions/{id}/fork`（**本人**会话） | 200，`copiedMessages=2` | P0-09 T03 复制 |
| `POST /api/v1/sessions/{id}/fork`（**他人**会话） | **403**「会话不存在或不属于当前用户」 | 归属守卫（复制口径比读更严） |
| `POST /api/v1/sessions/{id}/export.pdf`（本人） | 200，响应体 `%PDF-1.4` | P0-09 交付前复核链在路径上 |
| `POST /api/v1/sessions/{id}/export.pdf`（他人，admin 读口径） | 200 | 读口径允许管理员排障读 ⇒ 与既有设计一致，非回归 |

## 3. 新增 10 个验收套件的本地定向复跑

```bash
cd backend
TEST_DATABASE_URL='postgresql+asyncpg://…@localhost:5433/qa_metadata_test' \
TEST_NEO4J_URI='bolt://localhost:7688' \
  .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p0_02_acceptance.py \
  app/tests/integration/test_p0_02_batch1_recheck.py \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/integration/test_p0_09_t02_visible_history.py \
  app/tests/integration/test_p0_09_batch1_recheck.py \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/integration/test_p103_t02_legacy_baseline.py \
  app/tests/integration/test_p103_t04_claim_evidence_binding.py \
  app/tests/integration/test_p103_t04_execution_link.py \
  app/tests/integration/test_p103_t04_ontology_tool_version.py
```

**结果**：`1 failed, 85 passed in 697.03s (0:11:37)`

唯一失败项 `test_p0_02_acceptance.py::test_c04_flush_timeout_without_data_marks_run_failed`
= **既有本地不稳定项**（涉及真实 Milvus collection 与 flush 超时路径，单跑会挂住 ~10 分钟）：
P0-02 归档 `baseline.md` / `verification.md §5` 记录的**改动前基线同样是它红**
（`1 failed, 11 passed`，失败项相同），CI 上该用例为绿。**本批未修改该路径**，故如实记为
「既有不稳定项」，未做「已修复」表述。

## 4. 本地跑 integration 的环境契约（易踩）

```bash
TEST_DATABASE_URL='postgresql+asyncpg://…@localhost:5433/qa_metadata_test' \
TEST_NEO4J_URI='bolt://localhost:7688' \
  .venv/bin/python -m pytest ...
```

- `TEST_DATABASE_URL` 缺失 ⇒ **每个测试一条 ERROR**（不是 FAILED）⇒ 极像回归，先看装配错误；
- `TEST_NEO4J_URI` 缺失或指向 **7687（生产端口）** ⇒ 守卫 fail-fast，同款 ERROR 形态；
  本地需要另起独立实例：

```bash
docker run -d --name qa-neo4j-test -p 7688:7687 -p 7475:7474 \
  -e NEO4J_AUTH="neo4j/$NEO4J_PASSWORD" -e NEO4J_PLUGINS='["apoc"]' \
  neo4j:5.23-community
```

- 本地活的是 **5433**（`_pg_support` 注释里的 5434 无监听）。
- 测试库是**跨会话共享**的 ⇒ 并发跑 pytest 会出现 FK/事务类假红；失败集不落在改动附近时先怀疑并发写库。
