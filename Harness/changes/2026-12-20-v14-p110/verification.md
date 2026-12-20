# P1-10 · 验证记录（命令与证据路径）

环境：真实 PostgreSQL `qa_metadata_test_v14p110` @5434（Alembic `upgrade head`，head `0220`）
+ 完整 API 链路（`pgApiClient` / 真实 `app.main.app`）+ 真实数据库对象；Neo4j `bolt://localhost:7688`；
Milvus 未使用（死端口 `19531`，`WIKI_VECTOR_SYNC_ENABLED=0`）；**无 sqlite 内存库**。
pytest 经 `python3 /tmp/qa_pytest_lock.py` 串行（同机多线）。

## 1. 起始基线（改动前）

```bash
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14p110" \
TEST_NEO4J_URI="bolt://localhost:7688" MILVUS_TEST_DB_NAME="qa_v14p110" \
MILVUS_URI="http://127.0.0.1:19531" WIKI_VECTOR_SYNC_ENABLED=0 \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly --timeout=300 \
  app/tests/integration/test_mcp_auth.py \
  app/tests/integration/test_mcp_server.py \
  app/tests/unit/test_v13_a02_execution_context.py \
  app/tests/unit/test_agent_runtime_service.py
```
结果：**80 passed in 43.22s**（退出码 0）。

## 2. 最终回归（任务书 §5 起始回归 + 新增 P1-10 套件）

套件清单（10 文件）：
```
app/tests/integration/test_mcp_auth.py
app/tests/integration/test_mcp_server.py
app/tests/unit/test_v13_a02_execution_context.py
app/tests/unit/test_agent_runtime_service.py
app/tests/unit/test_v14_p110_examples.py                (新)
app/tests/unit/test_v14_p110_external_tools.py          (新)
app/tests/unit/test_v14_p110_open_api_adapter.py        (新)
app/tests/unit/test_v14_p110_open_api_contract.py       (新)
app/tests/integration/test_v14_p110_external_tools.py   (新)
app/tests/integration/test_v14_p110_open_api_mcp.py     (新)
```

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly --collect-only <10 suites>
# 130 tests collected in 0.91s (rc=0)

python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly --timeout=300 <10 suites>
# 130 passed in 59.30s (rc=0)
```
- 130 = 既有 4 套件 80 + 本包 50 个新测试节点；**0 failed / 0 skipped**。
- 新增套件单独复跑（48 例一次、27 例补测一次）均全绿；完整回归以 130 passed 为准。

## 3. 受影响既有守卫回归

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly --timeout=300 \
  app/tests/integration/test_route_auth_guard.py \
  app/tests/integration/test_app_wiring.py \
  app/tests/unit/test_v14_d09_route_dedup.py
# 19 passed in 12.08s (rc=0)
```
（新增开放路由挂载于 `main.py` 与 `tests/_testapp.py` 同位置，依赖 `mustChangePasswordGuard`/
`rateLimitDep`/`getDataAccessScope` ⇒ 含 `getCurrentUser` 生效依赖；路由表无重复；健康检查仍在 MCP
Mount 之前。）

## 4. 静态检查与对账脚本

```bash
.venv/bin/python -m ruff check <本包全部新增/修改的 14 个 python 文件>
# All checks passed!（既有 mcp_server 历史 import 告警除外：非本次引入，未顺手扩大 diff）

git diff --check
# 无输出（干净）

.venv/bin/python -m scripts.v14_p110_open_api_inventory \
  --out-dir Harness/changes/2026-12-20-v14-p110/deliverables
# [inventory] rows=481 mcpTools=10 externalAllowed=['wiki_graph_communities','wiki_graph_insights','wiki_read','wiki_search','wiki_status']  (rc=0)
```
产物：
- `deliverables/open-api-map.csv`（481 行）、`deliverables/open-api-map.json`、`deliverables/openapi.json`
- `deliverables/error-and-scope-table.md`、`deliverables/audit-index.md`、`deliverables/three-end-result.json`、
  `deliverables/client-examples.md`、`deliverables/environment.md`

## 5. 失败 / 修复 / 回归留痕（TDD 证据）

| # | 失败/缺陷 | 复现 | 修复 | 回归 |
|---|---|---|---|---|
| 1 | 外部 HTTP `tools/list` 原本暴露 10 个工具（含 2 个 Wiki 写工具） | 既有 `test_mcp_auth.py` 原断言 `wiki_update_dimension in toolNames`；T05 完成判据要求不可见 | 新增 `ExternalMcpReadOnlyGuard` 中间件（仅外部 HTTP 过滤/调用拒绝；stdio/内部保持 10 工具） | `test_mcp_auth.py` 更新断言 + `test_c05_externalToolsList_excludesWikiWriteTools_andDirectCallDenied`（外部清单==5 只读；直接点名 `isError=true`；DB 写入 0）→ 通过 |
| 2 | 有状态 MCP 会话身份来自 initialize 的 ContextVar 快照（跨请求换 Bearer / 撤销后不可靠） | 代码审查 fastmcp 4.0.3 `serve_loop` 后台 task + `mcpCurrentUser` ContextVar | `McpAuthMiddleware` 将本次请求用户写入 ASGI `scope`；`resolveCurrentMcpUser()` 从 `get_http_request().scope` 逐请求读取；缺身份 fail-closed | `test_c05_externalTool_list_allowsReadOnly_andPerRequestIdentity`：同会话 alice→bob 返回 bob；`MCP_USER_ID` 环境身份不回退；撤销会话后同会话 401 |
| 3 | 开放 REST `OpenApiRoute` 捕获 `Exception` 误吞 `HTTPException`（过期凭据 401 响应形状变成 `ErrorResponse`，`detail` 为 null） | 新增集成测试 `test_c01_*` 首次运行失败：`expired.json()["detail"]["code"]` TypeError | 在 `OpenApiRoute` 显式 `except HTTPException: raise`（保留既有认证协议 401 detail 形状；`RateLimitExceeded` 继续上抛给 429 处理器） | 重跑 `test_v14_p110_open_api_mcp.py` 9 passed；最终 130 passed |
| 4 | T01 初始状态下开放 REST 操作未挂载会触发对账违规 `开放操作未挂载` | 脚本设计对账规则 + 挂载前运行 | T04 路由挂载到 `main.py`/`_testapp.py` 后重跑脚本 → rows=481、violations=[] | `test_t01_inventory_matchesRealAppRoutesAndToolRegistry` → 通过 |
| 5 | T02 反例守卫（缺引用/范围扩大/拒绝包装成功空集） | `test_v14_p110_open_api_contract.py` 显式构造三类反例并断言 `ContractViolation` | 对照器实现差异码 `MISSING_CITATION` / `SCOPE_EXPANSION` / `REFUSAL_AS_SUCCESS_EMPTY` | 14 例全绿 |

## 6. 每个 C 编号 → 测试节点绑定

| 编号 | 状态 | 测试节点 |
|---|---|---|
| C01 | 通过 | `app/tests/integration/test_v14_p110_open_api_mcp.py::test_c01_restAndMcp_rejectMissingAndExpiredCredentials_noDomainExecution` |
| C02 | 部分（契约单测） | `app/tests/unit/test_v14_p110_open_api_adapter.py::test_c02_missingFinalUserOrExpiredDelegation_rejected_noServiceAccountFallback`、`::test_principalValidation_rejectsBeforePortCall` |
| C03 | 部分 | `app/tests/integration/test_v14_p110_open_api_mcp.py::test_t04_invalidParamsAndScopeExpansion_rejectedBeforeDomainExecution`、`::test_c01_restAndMcp_rejectMissingAndExpiredCredentials_noDomainExecution` |
| C04 | 部分 | `::test_t04_crossAppRunIdAndRevokedEvidence_rejected`、`::test_t04_defaultFailClosed_neverFallsBackToAdminOrServiceAccount`；`test_v14_p110_open_api_adapter.py::test_crossAppAppIdMismatch_isResourceNotVisible_noPortCall` |
| C05 | 通过 | `::test_c05_externalToolsList_excludesWikiWriteTools_andDirectCallDenied`、`::test_c05_externalTool_list_allowsReadOnly_andPerRequestIdentity` |
| C06 | 阻塞（真实） | 未执行（P1-09 样本 + 真实双应用 + ONT-06 真值）；对照器单测见下 |
| C07 | 阻塞（真实） | 未执行（P1-08 生产计划应用真值/演练数据签署） |
| C08 | 阻塞（真实） | 未做真实双应用旧句柄联验；适配器重鉴权单测 `test_evidence_revalidatesPrincipalEachCall` + 撤销后 401 见 `test_t04_crossAppRunIdAndRevokedEvidence_rejected` |
| C09 | 部分 | `::test_c05_externalTool_list_allowsReadOnly_andPerRequestIdentity`（MCP 会话保持 + 用户会话撤销后 401）；客户端撤销阻塞 P1-08/P1-06 |
| C10 | 部分（隔离连接器通过） | `app/tests/integration/test_v14_p110_external_tools.py::test_t06_invokeSuccess_andUnregisteredTarget_zeroCalls_andAudit`、`::test_t06_versionLock_crossAppCaller_andCrossAppCredential_zeroCalls`、`::test_t06_disableInvalidatesCache_revocationAuditable_oldCacheCannotBypass`；单元 `test_v14_p110_external_tools.py::test_registry_disable_invalidatesCache_andOldVersionNotRestored`、`::test_vault_credentialsIsolatedPerApplication_andRevoked` |
| C11 | 部分 | `::test_t04_invalidParamsAndScopeExpansion_rejectedBeforeDomainExecution`、`::test_t04_timeoutAndDependencyErrorClassification_noLeak`；`test_v14_p110_open_api_adapter.py::test_queryTimeout_mapsToTimeoutCategory_noRetry`；`test_v14_p110_open_api_contract.py::test_errorClassification_rateLimitedAndConflictPreserveStatus` |
| C12 | 部分（连接器侧） | `app/tests/integration/test_v14_p110_external_tools.py::test_c12_disableAppA_keepsAppBUnrelated_andCredentialRevokeNotRestored`；客户端侧阻塞 P1-08/部署 |

T01/T02/T04/T05/T06 其余绑定见 `tasks.md`。

## 7. 覆盖率与未执行项

- 覆盖率：沿用仓库既有门槛（≥80%）；按测试规范**未自行跑全量覆盖率/全量 unit 套件**
  （CI 分片给出）。新增纯逻辑模块（registry/errors/normalizer/adapter/connector）分支均有用例覆盖。
- 未执行（真实阻塞，不写 0）：真实委托客户端联调（T03）、双应用三端联验（T07/C06/C07）、
  真实外部连接器（T06 生产目标）、真实服务启动/回退演练（T08 完整）、生产部署。
- 提交：`e60f36c9`、`c97d2024`、`76d4d6d2`、`7303468c`、`7cddec27`、`5f78a44e`（未 push / 未开 PR）。

## 8. CI 基线（⚠️ 需重算）

新增 **2 个 integration 测试文件**：
1. `backend/app/tests/integration/test_v14_p110_open_api_mcp.py`
2. `backend/app/tests/integration/test_v14_p110_external_tools.py`

> 共享支撑 `backend/app/tests/integration/_v14_p110_support.py` 非 `test_*.py`，不参与分片清单。
> integration 分片按「排序后下标 mod 4」切 ⇒ 本包新增 2 文件使后续文件下标 +2、分片归属轮转
> ⇒ **需重算 CI 基线**（`baseline.csv`），按测试规范由 B03 在当批全部合入后统一重算一次；
> 本包**不**单独改分片清单。4 个 `unit/` 新文件用路径 sha256 分片 ⇒ 不需重算。
