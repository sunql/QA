# 变更：v14-p110-delegation（P1-10 委托授权接线 · P1-10 ← P1-08）

- **日期**：2026-12-21
- **作者**：Claude（接线消费线执行）
- **Phase**：V1.4 · P1-10 委托授权接线（**W4 阻塞解除后的补做**）
- **工作区 / 分支**：`.worktrees/v14-deleg` / `fix/v14-p110-delegation`
- **基线**：`b0f71b71`（main；已 rebase origin/main）
- **提交**：`b8811539`（实现 + 测试）· 归档提交（本提交）
- **迁移版本**：**无新增**（head 仍 `0223`；**0225 未启用** —— 复用 P1-08 的 `0222` 表，
  不新建应用/授权/委托表 ⇒ 不建第二份权威表）
- **状态**：实现 + 隔离测试通过；**未 push / 未开 PR / 未合并 / 未部署**

## 1. 结论（三句话）

1. **W4 阻塞已解除**：P1-08 已合入 main（PR #270，迁移 0222）⇒ 开放 API 的委托授权
   从「未配置占位」接到 **P1-08 应用清单与授权**（`resolveApplication`），
   `UnconfiguredDelegationResolver` 降级为「未配置兜底」。
2. **委托链服务端解析**：客户端凭据 → 最终用户身份（DB 权威）→ 受托应用（路径 `appKey`）
   → 当前发布版本 → 受托范围；有效权限 = **当前身份 ∩ 应用授权 ∩ 清单角色策略 ∩ 受托范围 ∩ 应用资源**；
   客户端不得自报用户 / 角色 / 版本 / SQL / 工具地址。
3. **fail-closed 保持默认**：委托未启用 / 应用未发布 / 版本停用 / 撤权 ⇒ **403 或 503**，
   **不回落**服务账号、管理员或全域默认；对外码与接线前**逐字一致**（`CLIENT_NOT_AUTHORIZED`）。

## 2. W4 阻塞解除的依据

| 事实 | 证据 |
|---|---|
| W4 曾跳过「P1-10 委托授权 ← P1-08」 | `Harness/changes/2026-12-20-v14-wiring/summary.md` §1 W4 ⛔（理由：P1-08 未合入 main） |
| P1-08 已合入 main | `081c25c8 feat(p1-08) … (#270)`；迁移 `0222_ai_applications.py` |
| 权威契约已交接 | `2026-12-20-v14-p108/deliverables/p1-10-handoff.{md,json}`（本包**按它实现，未另造契约**） |
| 本包复用而非重建 | 应用/版本/授权行/身份/角色/组织全部取自 P1-08 与 P0-01 的既有表；**零新增表、零新增迁移** |

## 3. 复用的 P1-08 契约（逐条）

| P1-08 交接件条目 | 本包落点 |
|---|---|
| `appKey` / `appVersion` / `manifestDigest` / `hitType` / `organizationScope` 服务端解析 | `AiApplicationDelegationResolver` → `OpenApiPrincipal`（`app_id` / `app_version` / `manifest_digest` / `hit_type` / `allowed_organizations`） |
| 授权依据 = DB 身份 ∩ `ai_application_grant` ∩ `rolePolicy.allowedRoles` | 直接调用 `resolveApplication()`（不复制判定逻辑） |
| 错误映射码（`APPLICATION_NOT_AUTHORIZED` / `IDENTITY_UNTRUSTED` / `ORGANIZATION_OUT_OF_SCOPE` / `APP_DISABLED` / `APP_RETIRED` / `NO_ACTIVE_VERSION` / `VERSION_RETIRED` / `VERSION_RESOURCES_UNAVAILABLE`） | `failureFromDomainError()` **原样保留**原因码；HTTP 落 403 / 503（开放 API 口径，见 design §4） |
| 跨应用 `runId` / `sessionId` ⇒ 统一 404 不泄露存在性 | 沿用适配器既有判定（`RESOURCE_NOT_VISIBLE`） |
| 审计按 `appKey` / `versionNo` / `manifestDigest` 记录 | `audit_outbox` payload 三者齐备 + `clientId` / `userId` 分列 |
| 委托撤销后读取/恢复入口 ⇒ 403 | 每次请求重解析主体（撤权后同句柄证据 403） |

## 4. 授权交集口径（四要素）

| 要素 | 来源 | 不满足时 |
|---|---|---|
| 当前用户 | `users` / `user_roles` / `user_organizations`（DB 权威） | 403 `IDENTITY_UNTRUSTED` |
| 客户端授权 | `ai_application_grant`（ROLE/USER/ORG → READ） | 403 `APPLICATION_NOT_AUTHORIZED` |
| 角色策略 | 清单 `rolePolicy.allowedRoles` ∩ 身份角色 | 403 `APPLICATION_NOT_AUTHORIZED` |
| 受托范围 | `organization_scope` ∩ 身份组织（请求筛选只能收窄） | 403 `ORGANIZATION_OUT_OF_SCOPE` / `SCOPE_INSUFFICIENT` |
| 应用资源 | 清单引用资源当前可用（`validateManifest`） | 503 `VERSION_RESOURCES_UNAVAILABLE` |

## 5. fail-closed 分支清单

见 `design.md` §4（10 条分支，逐条有测试或既有断言覆盖）。
**关键不变量**：授权判定**先于**领域端口执行 ⇒ 拒绝路径**零业务执行**（断言：端口调用数 = 0）。

## 6. 审计事件

| 项 | 值 |
|---|---|
| 表 / 服务 | `audit_outbox` / `OutboxService`（**既有体系，未新建**） |
| `event_type` | `open_api_delegation_created` |
| `entity_type` | `open_api_delegation` |
| `actor` | **最终用户**（DB 用户名；非真实身份记 `unknown`） |
| payload | `decision` / `reasonCode` / `actorKind=final_user` / `clientKind=ai_application` / `clientId` / `userId` / `appKey` / `appVersion` / `manifestDigest` / `effectiveRoles` / `authorizedOrganizations` / `requiredScope` / `requestId` |
| 明文令牌 | **不写入**（断言覆盖） |
| 写入时机 | **独立会话** ⇒ 请求最终 403/503 仍留痕；审计失败不回滚业务 |
| 与 T06 的关系 | 委托「客户端」与出站连接器「客户端」**类型分离**（`clientKind` vs `actorKind=inbound_client`），有断言钉住 |

## 7. 与既有 P1-10 套件的对应关系

| 既有套件 | 本包改动 |
|---|---|
| `test_v14_p110_open_api_mcp.py` | **补断言**：默认 fail-closed 的审计留痕（2 条 DENY + 用户/客户端分列）；默认解析器已接线（`AiApplicationDelegationResolver` + `reasonCode=DELEGATION_NOT_ENABLED`）。既有 C01/C05/T01/T04 断言**未改**（对外码逐字一致 ⇒ 仍绿） |
| `test_v14_p110_external_tools.py` | **补断言**：委托客户端与出站连接器客户端类型分离；既有 T06/C12 断言**未改** |
| `test_v14_p110_open_api_adapter.py`（unit） | **补单测**：主体构造（客户端 vs 最终用户）/ 错误映射（原因码与 403-503）/ 凭据期限（服务端 `exp`）/ 未启用 fail-closed |
| **新增** `test_v14_p110_delegation.py` | 委托矩阵 C02 / C03 / C04 / C08 / C09 / C12（真实 PG + 完整 API 链路 + 真实 P1-08 表） |
| **新增** `_v14_p110_delegation_support.py` | 委托夹具（**非** `test_` 前缀 ⇒ 不进 CI 分片） |

## 8. CI 面影响（⚠️ 需重算 CI 基线）

**新增 1 个 integration 测试文件** ⇒ 集成分片（排序后下标 mod 4）轮转 ⇒
`Harness/changes/2026-12-14-p0-06-batch1/baseline.csv` 的 `core-suite` 节点分布**需重算**：

| 新增文件 | 说明 |
|---|---|
| `backend/app/tests/integration/test_v14_p110_delegation.py` | 委托矩阵（8 例） |

- `backend/app/tests/integration/_v14_p110_delegation_support.py` 为**非** `test_` 前缀
  ⇒ 不参与分片轮转；
- 未新增 unit 文件（单测并入既有 `test_v14_p110_open_api_adapter.py`）⇒ unit 分片不变；
- 未新增 / 删除路由、未改 `app/main.py` / `app/tests/_testapp.py` / `app/config.py`
  ⇒ 路由面、配置面、开关两态表（`test_feature_flags_two_state.py`）**均不变**；
- 未新增迁移 ⇒ `alembic head` 仍为 **0223**（`alembic check` / drift 守卫不受影响）；
- **未**把新文件加入 `.github/ci-core-test-set.json` 的 `coreIntegrationTests`
  （改该文件 = 改判据，须 CODEOWNER 复核，本包不越界）。

按测试规范由 B03 在本批全部合入后统一重算一次；**本包不改分片清单**。

## 9. 真实阻塞（未做 / 未代签）

| 项 | 说明 |
|---|---|
| **T04 真实领域端口绑定** | `UnboundOpenApiDomainPort` ⇒ 503（本包范围外；阻塞于 P1-06 执行上下文 / A01-A03 入口）。授权**先于**端口执行，拒绝路径零业务执行 |
| **T07 三端联验（C06 / C07）** | 需 P1-09 正式批准样本（当前批准题 = **0**）+ 真实双应用环境 + ONT-06 采购真值；**未执行、未产生任何差异/真值回执** |
| **客户端级凭据体系** | 本包**不新建**「客户端 ID + 客户端密钥」（会变成第二份授权权威）。代价：客户端级撤销只能在**凭据（会话）级**表达；应用级撤销只影响开放 REST 面（MCP 面非应用作用域） |
| **P1-06 执行上下文** | 开放 API 的 `executionId` 仍来自领域端口返回值；P1-06 未合入 ⇒ 不在本包范围 |
| G1 / G2 / G3 | **未代签**；隔离结果**未计入** G3 |
| 生产 | **未部署**、未放行流量、未改生产配置 |

## 10. 提交与安全审查

- 提交：`b8811539`（实现 + 测试）· 归档提交（本提交）；均在本分支，**未 push / 未开 PR / 未合并**。
- 安全要点：客户端不得自报身份 / 角色 / 版本 / SQL / 工具地址（DTO `extra=forbid` ⇒ 422）；
  非真实身份（匿名 / stub 头）不是委托主体 ⇒ 403；委托未启用 / 应用停用 / 无版本 ⇒ 403 或 503；
  跨应用 runId 交换 ⇒ 统一 404 不泄露存在性；审计与日志**无明文令牌**；
  外部 MCP 只读白名单**零改动**；未新建审计体系、未新建授权表、未新建迁移。
