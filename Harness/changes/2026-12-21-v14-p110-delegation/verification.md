# 变更：v14-p110-delegation · 验证（P1-10 委托授权接线）

## 1. 环境（隔离）

| 项 | 值 |
|---|---|
| PostgreSQL | `postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14deleg`（**未连 5433**；专用空库已 `alembic upgrade head` ⇒ head = **0223**） |
| Neo4j | `bolt://localhost:7688`（**未连 7687**；本包**不使用** Neo4j） |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v14deleg`；`MILVUS_URI=http://127.0.0.1:19531`（**死端口**；本包只读路径**不触达** Milvus/Neo4j/LLM） |
| pytest | 必须串行：`python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly ...` |
| 测试形态 | 真实 PostgreSQL + `buildTestApp` **完整 API 链路** + 真实数据库对象（**无** sqlite 内存库、**无**直接调 service 替代链路） |
| 迁移 | **零新增** ⇒ `alembic head` 仍 0223；**0225 未启用**（留给关系有效期线） |

## 2. 委托矩阵实测（真实 PG + 完整 API 链路）

文件：`backend/app/tests/integration/test_v14_p110_delegation.py`（**新增** integration 文件）

| 用例 | 断言要点 | 结果 |
|---|---|---|
| `test_c02_missingFinalUserOrDelegationExpired_rejected_noDomainExecution` | 匿名 / 仅 stub 头 ⇒ 403；过期凭据 ⇒ 401 `AUTH_EXPIRED`；**领域端口调用数 = 0** | ✅ |
| `test_c02_delegationNotEnabled_failsClosed_neverFallsBackToServiceAccount` | 委托未启用 ⇒ 403 `CLIENT_NOT_AUTHORIZED`（对外码与接线前逐字一致）；审计 `reasonCode=DELEGATION_NOT_ENABLED`；端口调用数 = 0 | ✅ |
| `test_c03_delegationAuthorizesByDbIdentity_only` | 授权身份 ⇒ 200（`appVersion=1`、事实回填、主体 `client_id=受托应用` / `user_id=最终用户`）；未授权身份 ⇒ 403 `APPLICATION_NOT_AUTHORIZED`；筛选越界 ⇒ 403；自报 `userId`/`roles`/`appVersion`/`sql` ⇒ 422；**越权路径端口调用数 = 0** | ✅ |
| `test_c03_authorizedButDomainPortUnbound_503_notFakeSuccess` | 授权通过但领域端口未绑定 ⇒ 503 `DOMAIN_PORT_UNBOUND`（**不伪造事实**） | ✅ |
| `test_c04_crossAppAccessAndRunIdSwap_rejected_withoutLeak` | 采购身份访问生产应用 ⇒ 403（不泄露存在性）；交换 runId ⇒ 统一 404 `RESOURCE_NOT_VISIBLE` | ✅ |
| `test_c08_grantRevoked_sameRunIdEvidence_denied` | 撤授权行后同一旧句柄证据查询 ⇒ 403；端口调用数不增 | ✅ |
| `test_c09_clientCredentialRevoked_bothEndsRejected_auditQueryable` | 撤销客户端凭据 ⇒ **REST 401 + MCP 401**（两端均拒）；审计可查（`actor=最终用户`、`clientId=受托应用`、无明文令牌；撤销后不再产生 ALLOW） | ✅ |
| `test_c12_disableClientA_clientBUnaffected_andVersionRollback` | 受托版本 1→2 命中当前发布版；回退到 1 后旧版本不再被解析；停客户端甲 ⇒ 403 `APP_DISABLED`，乙正常；旧凭据不恢复 | ✅ |

## 3. 既有套件补断言（回归全绿）

| 套件 | 本包补的断言 | 结果 |
|---|---|---|
| `test_v14_p110_open_api_mcp.py` | 默认 fail-closed 场景**委托决策审计留痕**（2 条 DENY；`clientId` / `userId` 分列；`actor` = 最终用户）；默认解析器已接线（`AiApplicationDelegationResolver` + `reasonCode=DELEGATION_NOT_ENABLED`） | ✅ |
| `test_v14_p110_external_tools.py` | 委托「客户端」与出站连接器「客户端」**类型分离**（`clientKind=ai_application` vs `actorKind=inbound_client`）；审计无明文令牌 | ✅ |
| `test_v14_p110_open_api_adapter.py`（unit） | 主体构造（客户端 vs 最终用户）/ 错误映射（P1-08 原因码 + 403-503）/ 凭据期限（只认服务端 `exp`）/ 未启用 fail-closed | ✅ |

## 4. 回归命令与结果

```bash
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14deleg" \
TEST_NEO4J_URI="bolt://localhost:7688" MILVUS_TEST_DB_NAME="qa_v14deleg" \
MILVUS_URI="http://127.0.0.1:19531" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_p110_delegation.py \
  app/tests/integration/test_v14_p110_open_api_mcp.py \
  app/tests/integration/test_v14_p110_external_tools.py \
  app/tests/unit/test_v14_p110_open_api_adapter.py \
  app/tests/unit/test_v14_p110_open_api_contract.py \
  app/tests/unit/test_v14_p110_external_tools.py \
  app/tests/unit/test_v14_p110_examples.py \
  app/tests/unit/test_feature_flags_two_state.py \
  app/tests/unit/test_v14_d09_route_dedup.py \
  app/tests/unit/test_orm_schema_ssot.py \
  app/tests/integration/test_route_auth_guard.py \
  app/tests/integration/test_app_wiring.py \
  app/tests/integration/test_v14_p108_runtime.py \
  app/tests/integration/test_v14_p108_management.py
```

结果：**127 passed in 107.47s（0 failed / 0 skipped）**（14 个文件：委托矩阵 8 + 既有 P1-10 集成/单测 + 路由守卫 + ORM-SSOT + 开关两态 + P1-08 运行面/管理面）。

最终代码态复跑（委托矩阵 + 三个被改动的既有套件）：**41 passed in 36.46s（0 failed / 0 skipped）**。

> 覆盖说明：既有 P1-10 单测（契约 / 连接器 / 示例）、路由鉴权守卫、路由去重守卫、
> ORM-SSOT 守卫、开关两态守卫、P1-08 运行面与管理面（**未被本包改动，但被本包接线依赖**）。

## 5. 静态检查

| 检查 | 结果 |
|---|---|
| `ruff check`（新增/修改的 8 个 python 文件） | ✅ All checks passed |
| `git diff --check` | ✅ 干净（无 CRLF / 尾随空白） |
| `alembic heads` | 单一 head **0223**（未新增迁移） |
| 路由面 | 未新增/删除路由（`test_route_auth_guard.py` / `test_app_wiring.py` / `test_v14_d09_route_dedup.py` 全绿） |
| 开关面 | 未新增 `ENABLE_*`（复用 `ENABLE_AI_APPLICATIONS`）⇒ `test_feature_flags_two_state.py` 全绿 |

## 6. CI 基线（⚠️ 需重算）

- **新增 1 个 integration 测试文件**：`backend/app/tests/integration/test_v14_p110_delegation.py`
  ⇒ 集成分片（排序后下标 mod 4）轮转 ⇒ `Harness/changes/2026-12-14-p0-06-batch1/baseline.csv`
  的 `core-suite` 节点分布**需重算**（由 B03 在本批全部合入后统一重算一次，本包不改分片清单）；
- `backend/app/tests/integration/_v14_p110_delegation_support.py` 为**非** `test_` 前缀 ⇒ 不参与分片；
- 未新增 unit 文件（单测并入既有文件）⇒ unit 分片不变；
- 未新增迁移 ⇒ alembic 相关守卫不受影响；
- **未**把新文件加入 `.github/ci-core-test-set.json` 的 `coreIntegrationTests`
  （改该文件 = 改判据，须 CODEOWNER 复核，本包不越界）。

## 7. 未验证 / 未执行（如实登记）

| 项 | 原因 |
|---|---|
| 真实领域端口执行（T04 完整） | 端口未绑定（阻塞于 P1-06 / A01-A03）；本包只验证**授权先于端口执行** |
| 三端联验（T07 / C06 / C07） | 需 P1-09 正式批准样本（当前 = 0）+ 真实双应用环境；**未执行** |
| 生产环境验证 | **未部署**、未放行流量；所有验证在隔离专用库完成 |
| G1 / G2 / G3 | **未代签**；隔离结果**未计入** G3 |
