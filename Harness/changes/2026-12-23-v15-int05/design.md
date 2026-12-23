# INT-05 设计（design）：开放 REST/MCP 真实授权与调用

## 1. 目标与边界

**目标**：让「获准客户端」在**真实授权**下拿到与内部入口**同源**的只读业务结果，
并让 REST / MCP 两个外部面**拒绝语义一致**。

**边界（硬约束）**

| 约束 | 落实 |
|---|---|
| 采购只读，禁止催交/审批/任务创建/发送/ERP-SRM 写入 | 开放面只调 `AiApplicationRuntimeService` 的只读查询与取证；**无任何写工具入口** |
| 不代签、不伪造回执 | 成功路径只在**隔离夹具 + 真实代码路径**下验；**未在真实授权环境验收**（见 `verification.md`） |
| 入站客户端 ≠ 出站连接器 | 沿用 `external_tool_governance` 的 `DIRECTION_INBOUND_CLIENT` / `DIRECTION_OUTBOUND_CONNECTOR` 类型隔离，**零改动** |
| 出站只允许批准目标、无目标保持关闭 | `ConnectorRegistry` 默认空 ⇒ fail-closed；本包只补断言 |
| 新增开关默认关 | `ENABLE_OPEN_API_DOMAIN_PORT` 默认 `False` |
| 迁移单 head、可逆 | 本包**零迁移**；回退 = 关开关（无数据副作用） |

## 2. 授权链（四要素交集，服务端解析）

```
Bearer 凭据 ──authenticateBearer──▶ 最终用户（DB 权威：users/user_roles/user_organizations）
   → 受托应用（ai_application.app_key = 路径 appId）
   → 当前发布版本（ai_application_version：PUBLISHED / 灰度命中）
   → 客户端授权（ai_application_grant ∩ 清单 rolePolicy.allowedRoles ∩ 身份角色）
   → 受托范围（ai_application.organization_scope ∩ 身份组织）
   → 应用资源（清单引用资源当前可用性）
```

- **入口重验**：`_resolvePrincipal`（REST）/ `_resolvePrincipal`（MCP）——**每次请求**重新解析。
- **执行期重验**：开放面只读端口内部调用 `AiApplicationRuntimeService.runQuery` /
  `getRunEvidence`，二者**再次**走 `resolveApplication` ⇒ 撤权 / 停用 / 换版 /
  灰度撤出在**下一次调用**即生效（不复用入口结论）。
- **取证重验**：`getRunEvidence` 校验运行归属（`app_key` + `principal`）⇒
  跨应用 / 交换 runId 一律 404（不泄露存在性）。
- **筛选只能收窄**：`_checkFilterScope` 在**端口调用之前**拒绝越界组织；
  端口内部 `_resolveOrganizations` 再校验一次。

## 3. 端口装配（默认拒绝）

```python
# backend/app/api/v1/open_api.py
def getOpenApiDomainPort() -> OpenApiDomainPort:
    return buildOpenApiDomainPort()

# backend/app/services/open_api_domain_port.py
def buildOpenApiDomainPort():
    if not openApiDomainPortEnabled():      # ENABLE_OPEN_API_DOMAIN_PORT and ENABLE_AI_APPLICATIONS
        return UnboundOpenApiDomainPort()   # 503 DOMAIN_PORT_UNBOUND（默认拒绝）
    return AiApplicationOpenApiDomainPort()
```

**为什么开关判定放在 `open_api_adapter.py`**：只读守卫（`mcp_external_guard.py`）
与领域端口模块都要用同一份判定 ⇒ 放在**轻量**模块里，避免出现第二份「开关口径」。

## 4. 三端同源（关键设计）

```
内部入口 ─┐
REST 面  ─┼─▶ AiApplicationRuntimeService.runQuery / getRunEvidence
MCP 面   ─┘        （INT-04 #291 的统一只读业务服务）
```

- 内部入口：`app/api/v1/ai_applications.py` → `AiApplicationRuntimeService`
- REST 面：`OpenApiReadOnlyAdapter` → `AiApplicationOpenApiDomainPort` → 同一服务
- MCP 面：`mcp_app_tools` → **同一** `OpenApiReadOnlyAdapter` → 同一端口 → 同一服务

⇒ **行键 / 指标 / 数值 / 单位 / 引用版本 / 应用版本**天然一致；
本包只做**一致性断言**，**不另写第二套口径**。

### 4.1 事实映射（内部结果 → 开放面事实）

| 引擎 `kind` | 事实粒度 | 行键 | 指标 | 数值 | 单位 |
|---|---|---|---|---|---|
| `OVERDUE_OPEN_LINES` | 每个逾期未交行 1 条 | `row.rowKey`（数据集行键，如 `A:PO01:10`） | `OVERDUE_OPEN_QTY` | `row.openQty` | `row.unit`（件） |
| `RATIO_AGGREGATE` | 1 条聚合事实 | `aggregate:` + 证据行键集合 | 清单 `metricCode` | `result.value` | `%`（见下） |

**比率单位口径**：引擎 `result["unit"]` 是**聚合单位**（「件」），而 `value` 是
**比率**（73.33）⇒ 直接把「件」当比率单位是**错标**。本包按引擎**自己的展示
口径**推导：`displayText` 以 `%` 结尾 ⇒ 单位为百分比，否则沿用聚合单位。
**不新造口径**，只按引擎输出解释。

### 4.2 引用映射

内部 `result["citations"]`（`citationId/documentId/versionId/locator`）→
开放面 `OpenCitation(documentId, versionId, locator)`。事实携带引用，
适配器按 `(document_id, version_id, locator)` 去重后汇总到响应顶层。

### 4.3 主体携带 DB 权威主键（加性）

`OpenApiPrincipal` 新增 `db_user_id: int | None = None`（默认空 ⇒ 既有构造点
逐字不变），由 `buildPrincipal` 从 `resolved.identity.dbUserId` 填充。
端口用它构造内部服务所需的 `CurrentUser` ⇒ 内部服务**再次**从 DB 解析角色/组织
（DB 权威），**不是**把入口结论透传下去。

## 5. MCP 面设计

### 5.1 工具注册（事实）

`app_query` / `app_evidence` **始终注册**（工具注册是事实，且默认开关下调用会被
拒绝）⇒ `mcp.list_tools()` 从 10 变 12。既有契约 `len(MCP_TOOL_SPECS) == 10`
**不动**（Wiki 工具面与开放面工具面**分表登记**：`MCP_TOOL_SPECS` /
`OPEN_APP_MCP_TOOL_SPECS`）。

### 5.2 外部可见性（策略）

| 工具 | 内部 / stdio | 外部 HTTP（`/mcp/`） |
|---|---|---|
| Wiki 只读 5 个 | 可见 | 可见 |
| Wiki 预览 3 个 / 写 2 个 | 可见 | **不可见且不可调**（既有守卫） |
| `app_query` / `app_evidence` | 可见（调用走同一 fail-closed 校验） | **默认不可见不可调**；`ENABLE_OPEN_API_DOMAIN_PORT` 开 ⇒ 放行 |

放行判定：`isAllowedForExternal(tool) = isExternalMcpToolAllowed(tool) or isOpenAppToolAllowed(tool)`；
后者要求「已登记 **且** 端口开关已开」⇒ **fail-closed**。

### 5.3 MCP 工具的身份口径

- 身份只从 `app/api/mcp_auth.py` 的**逐请求** scope 取（`getMcpCurrentUser`）；
  HTTP 面缺身份 ⇒ `RuntimeError` ⇒ 映射 403 `IDENTITY_UNTRUSTED`（**不回退**
  stdio 环境身份 / anonymous）。
- 要求 `isRealIdentity`（`jti` 非空 ⇒ Bearer 验签过）⇒ **stdio 进程身份不能
  走委托面**（与 REST 面同一口径）。
- 业务拒绝 ⇒ `ToolError`（`result.isError=true`），与握手失败（HTTP 401/403）
  区分——沿用 `open_api_errors.toMcpToolError`。

## 6. 筛选契约增补（加性）

`OpenQueryFilters` 增补 4 个**全部可选**字段：`period` / `site_code` / `unit` /
`as_of_date`。

**为什么必须补**：内部 `AiApplicationQueryFilters` 本就带 `period/site_code/unit`，
而比率型应用（`RATIO_AGGREGATE`，清单 `requiredParameters=[period,siteCode,unit]`）
**没有这三个维度就根本无法查询** ⇒ 开放面此前**生产应用不可达**。增补后开放面与
内部面使用**同一组维度名** ⇒ 三端口径对得上。

`extra="forbid"` 保持 ⇒ 调用方自报 `userId/roles/appVersion/sql` 仍然 422。

## 7. 出站连接器（T06）

**不重写**：沿用 `external_tool_governance`（P1-10 已实现：批准目标 / 版本精确
锁定 / 凭据按应用隔离 / 禁用即失效缓存 / 每次决策落 `audit_outbox`）。
本包只补**验收级断言**（未批准目标、跨应用凭据、已禁用连接器 ⇒ 零外部调用、
审计无明文秘密、类型不可混用）。

## 8. 明确不做（本包不越界）

- 不改 A/B/C 线的契约（应用/问答页面、查询/指标/规则、本体/文档版本）。
- 不新增数据库表/列（零迁移）。
- 不触碰生产；不代签 G1–G5（G4 由 A、D 共同交付，本包只交 D 侧证据）。
- 不代改 `baseline.csv`。
