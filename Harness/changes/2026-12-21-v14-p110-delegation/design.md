# 变更：v14-p110-delegation · 设计（P1-10 委托授权接线）

## 1. 委托链（服务端解析，调用方不得自报任何一环）

```text
客户端凭据(Bearer 会话：authenticateBearer 验签 + 会话未吊销 + 账号启用)
  → 最终用户身份(DB：users / user_roles / user_organizations)
  → 受托应用(ai_application.app_key = 路径 appId)
  → 当前发布版本(ai_application_version：PUBLISHED / 灰度命中)
  → 客户端授权(ai_application_grant ∩ 清单 rolePolicy.allowedRoles ∩ 身份角色)
  → 受托范围(ai_application.organization_scope ∩ 身份组织)
  → 应用资源(清单引用的语义发布/对象/指标/知识/工具/模型/评测报告当前可用)
```

**客户端（client）= 受托应用**（`ai_application.app_key`）；**最终用户（user）= DB 用户名**。
两者在主体（`OpenApiPrincipal.client_id` / `.user_id`）与审计（`payload.clientId` /
`payload.userId`，`actor` = 最终用户）里**分列** ⇒ 事后可回答「这次调用是谁发起的」。

> **为什么客户端不再另建一套凭据体系**：P1-08 的 `ai_application_grant` 已经是
> 「应用 → 主体（ROLE/USER/ORG）」的**唯一权威授权表**；再另立一份「客户端凭据 →
  受托应用 → 最终用户」的授权表就是**第二份权威表**（任务书明令禁止）。因此委托的
> **授权依据**全部取自 P1-08 的表，本包**只读**、零新增表、零新增迁移。

## 2. 四要素交集（任务书 T03 口径）

| 要素 | 实现 | 权威来源 |
|---|---|---|
| 当前用户 | `resolveIdentity()`（`ai_application_resolution`） | `users` / `user_roles` / `user_organizations`（拒绝前端自报 `roles`/`organization`/`userId`） |
| 客户端授权 | `resolveApplication()` 内的 `_grantMatches()` | `ai_application_grant`（ROLE / USER / ORG → READ） |
| 受托范围 | `_authorizedOrganizations()` | `ai_application.organization_scope` ∩ 身份组织（请求侧 `organizationCodes` 只能**收窄**，越界 ⇒ 403） |
| 应用资源 | `_assertResourcesAvailable()` → `validateManifest()` | 清单引用的语义发布 / 对象 / 指标 / 知识快照 / 工具 / 模型 / 评测报告当前可用 |

**有效权限 = 四要素交集**；任一环不满足 ⇒ 拒绝（授权先于领域端口执行 ⇒ 拒绝路径零业务执行）。

## 3. 版本钉住

- 受托版本由**服务端**解析（`version.version_no` ⇒ `OpenApiPrincipal.app_version`），
  清单摘要随主体携带（`manifest_digest`）⇒ 审计可对账 `appKey/versionNo/manifestDigest`
  （P1-08 交接件 §4 的要求）；
- 调用方**不得**自报 `appVersion` / `roles` / `userId` / `sql` / `toolUrl`
  ⇒ DTO `extra="forbid"` ⇒ 422 `INVALID_ARGUMENT`；
- 灰度受众命中 ⇒ `hitType=GRAY`；否则稳定发布版 `hitType=STABLE`。

## 4. fail-closed 分支清单（**一律拒绝，绝不回落**）

| 分支 | HTTP | 对外 `details.code` | 内部审计 `reasonCode` |
|---|---|---|---|
| 委托未启用（`ENABLE_AI_APPLICATIONS` 关） | 403 | `CLIENT_NOT_AUTHORIZED`（与接线前**逐字一致**） | `DELEGATION_NOT_ENABLED` |
| 缺最终用户 / 非真实身份（stub 头、匿名） | 403 | `SCOPE_INSUFFICIENT`（既有认证协议） | `IDENTITY_UNTRUSTED` |
| 凭据到期 | 401 | `AUTH_EXPIRED`（既有认证协议） | —（未进委托层） |
| 应用不存在 / 未授权 / 角色策略不匹配 | 403 | `APPLICATION_NOT_AUTHORIZED` | 同左 |
| 组织超出受托范围 | 403 | `ORGANIZATION_OUT_OF_SCOPE` | 同左 |
| 应用停用 / 退役 | 403 | `APP_DISABLED` / `APP_RETIRED` | 同左 |
| 版本退役 | 403 | `VERSION_RETIRED` | 同左 |
| 尚无可用发布版本 | 503 | `NO_ACTIVE_VERSION`（可重试） | 同左 |
| 清单引用资源当前不可用 | 503 | `VERSION_RESOURCES_UNAVAILABLE`（可重试） | 同左 |
| 领域端口未绑定 | 503 | `DOMAIN_PORT_UNBOUND` | —（授权已通过） |

> **口径说明**：P1-08 交接件把 `APP_DISABLED` / `NO_ACTIVE_VERSION` 映射为 **409**
> —— 那是 P1-08 **自身管理面**的协议；开放 API 面沿用 P1-10 的七类统一分类，
> 委托类失败一律 **403 / 503**（任务书「403 或 503 拒绝」），不引入第 8 类。
> **未知写 `unknown` 不写 0**：无发布版本 ⇒ 503 `NO_ACTIVE_VERSION`（**不写 0**）。

## 5. 审计（复用既有 `audit_outbox` / `OutboxService`，不新建审计体系）

| 项 | 取值 |
|---|---|
| `event_type` | `open_api_delegation_created` |
| `entity_type` | `open_api_delegation` |
| `actor` | **最终用户**（DB 用户名；审计可追溯性底线，非空） |
| `payload.actorKind` | `final_user` |
| `payload.clientKind` | `ai_application` |
| `payload.clientId` | **客户端** = 受托应用 `app_key` |
| `payload.userId` | **最终用户** = DB 用户名 |
| `payload.decision` | `ALLOW` / `DENY` |
| `payload.reasonCode` | 拒绝原因码（细于对外码） |
| `payload.appKey` / `appVersion` / `manifestDigest` / `effectiveRoles` / `authorizedOrganizations` / `requiredScope` / `requestId` | 决策上下文 |
| 明文令牌 | **不写入**（断言覆盖） |

- 审计走**独立会话**（`getSessionFactory()`）⇒ 请求最终 403/503 时审计行**仍落地**；
- 审计失败**不回滚业务**（仅 `logger.warning`）。

## 6. 外部 MCP 面（**不放松白名单**）

- `mcp_external_guard` **一字未改**：外部面仍只暴露 5 个只读工具；
- 委托只影响**身份绑定**：外部 MCP 的身份 = `McpAuthMiddleware` → `authenticateBearer`
  ⇒ 同一套服务端校验（签名 / 会话未吊销 / **账号启用**），**不回退** stdio 环境身份；
- MCP 面**不是应用作用域**（工具是 Wiki 只读工具，不是应用工具）⇒
  「撤销某应用对某用户的授权」不波及 MCP 工具；**客户端凭据级撤销**才两端同拒（C09）。

## 7. 改动清单

### 新增

| 文件 | 说明 |
|---|---|
| `backend/app/services/open_api_delegation.py` | 真实委托解析器 + 错误映射 + 委托决策审计 |
| `backend/app/tests/integration/test_v14_p110_delegation.py` | **新增 integration 文件**（委托矩阵 C02/C03/C04/C08/C09/C12） |
| `backend/app/tests/integration/_v14_p110_delegation_support.py` | 委托夹具（**非** `test_` 前缀 ⇒ 不进 CI 分片） |

### 修改

| 文件 | 说明 |
|---|---|
| `backend/app/services/open_api_adapter.py` | `OpenApiPrincipal` 加性补 3 个字段（`manifest_digest` / `effective_roles` / `hit_type`）；文档同步 |
| `backend/app/services/open_api_errors.py` | `OpenApiFailure` 加性补 `reasonCode`（对外 `details.code` 不变） |
| `backend/app/api/v1/open_api.py` | 默认解析器换成真实解析器；主体解析处写委托决策审计（ALLOW / DENY） |
| `backend/app/tests/integration/test_v14_p110_open_api_mcp.py` | 补断言：默认 fail-closed 的**审计**留痕 + 默认解析器已接线 |
| `backend/app/tests/integration/test_v14_p110_external_tools.py` | 补断言：委托「客户端」与出站连接器「客户端」**类型分离** |
| `backend/app/tests/unit/test_v14_p110_open_api_adapter.py` | 补单测：主体构造 / 错误映射 / 凭据期限 / fail-closed |

### 未改（有意）

`backend/app/services/mcp_external_guard.py` · `backend/app/api/mcp_auth.py` ·
`backend/app/services/ai_application_*.py`（P1-08 侧只读复用）· `backend/app/main.py` ·
`backend/app/tests/_testapp.py` · 任何迁移文件。

## 8. 取舍与已知缺口（如实登记）

| 项 | 说明 |
|---|---|
| **客户端凭据 = 最终用户的 Bearer 会话** | 没有另建「客户端 ID + 客户端密钥」体系（会变成第二份授权权威）。代价：**客户端级撤销**只能在「凭据（会话）级」表达；应用级撤销（停用/撤授权）只影响开放 REST 面（MCP 面非应用作用域）。 |
| **真实领域端口仍未绑定** | `UnboundOpenApiDomainPort` ⇒ 503（本包范围外；阻塞于 P1-06 / A01-A03）。授权**先于**端口执行，拒绝路径零业务执行。 |
| **三端联验（T07 / C06 / C07）仍阻塞** | 需 P1-09 正式批准样本（P1-09 当前批准题 = 0）+ 真实双应用环境；**未执行、未代签 G1/G2/G3**。 |
| **P1-06 执行上下文** | 开放 API 的 `executionId` 仍来自领域端口返回值；P1-06 未合入 ⇒ 不在本包接线范围。 |
| 采购面 | 仅 P1-08 的**脱敏只读**数据集；无催交 / 发送 / ERP 写回。 |
