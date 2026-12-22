# C4 下游统一语义查询契约（INT-01 · 冻结给下游 A / C / D）

- **契约版本**：`p1-04/c4/v1`（复用 C4 冻结版本号，不另立版本）
- **提供方**：B 线 · INT-01 统一语义查询服务
- **实现入口**：
  - 服务：`backend/app/services/unified_semantic_query.py`（`UnifiedQueryRequest` / `UnifiedQueryOutcome` / `runUnifiedQuery` / `unifiedQueryEnabled` / `UNIFIED_QUERY_ENTRIES`）
  - 已接 HTTP（开关默认关）：
    - `GET /api/v1/object-knowledge/workbench/{code}/instances`（`workbench_drilldown`）
    - `GET /api/v1/object-knowledge/workbench/{code}/metrics/{metricCode}`（`workbench_summary`）
- **样例**：`deliverables/c4-samples.json`（隔离测试夹具 D1–D7 实测值，**非生产数据**）
- **负责边界**：B 维护查询服务与口径；A/C/D 直接消费，禁止另写统计口径；外部调用由 D 线 INT-05 验收

---

## 1. 统一输入契约 `UnifiedQueryRequest`

| 字段 | 类型 | 默认 | 语义 |
|---|---|---|---|
| `objectCode` | string | 必填 | 业务对象 code（对象键；头类由服务端绑定解析） |
| `metricCode` | string \| null | null | KPI 目录码（指标编码；null = 仅实例明细） |
| `orgCodes` | string[] | [] | 组织范围（请求侧收窄；执行层仍受行权限约束） |
| `supplierKeys` | string[] | [] | 供应商码收窄 |
| `materialKeys` | string[] | [] | 物料码/名称（名称经 MDM 解析；解析不到 ⇒ 422） |
| `dateFrom` / `dateTo` | YYYY-MM-DD \| null | null | 显式时间窗，左闭右开，必须成对 |
| `monthsBack` | int | 12 | 未给显式时间窗时 `[today - N 月, today)`（1..36） |
| `minOverdueDays` | int \| null | null | 最小逾期天数 |
| `overdueOnly` | bool | false | 仅逾期行 |
| `offset` / `limit` | int | 0 / 20 | 稳定分页（limit 有上限） |
| `semanticVersion` | string \| null | null | 钉住语义发布版本号（仅 ACTIVE） |
| `releaseId` | int \| null | null | 钉住语义发布 id（仅 ACTIVE；与 version 同给须一致） |
| 服务端权威输入 | `user`、`today` | — | 身份/授权与业务时点由服务端提供；**请求体不可覆盖角色、组织授权、数据源** |

**统一七键**：对象键 `objectCode`、指标编码 `metricCode`、组织 `orgCodes`、时区/业务时点 `today`（工厂当地日期，测试固定 `2026-12-14`）、单位（逐行 `UNIT`，多单位不合计）、快照/语义发布号 `semanticVersion`/`releaseId`。

## 2. 统一输出契约 `UnifiedQueryOutcome`

| 字段 | 类型 | 说明 |
|---|---|---|
| `state` | `READY` / `EMPTY` / `UNAVAILABLE` | 有行 / 口径可用无行 / 不可用（**绝不返回全量或零值**） |
| `reason` / `detail` | string \| null | 不可用稳定原因码与人读说明 |
| `metricCode` | string \| null | 回显指标编码 |
| `contractVersion` | string | 恒 `p1-04/c4/v1` |
| `summaryRows` | row[] | 受控汇总原始行（一行一个 `UNIT`；`OPEN_QTY` / `OVERDUE_QTY` / `MISSING_DATE_LINES` / `EXCLUDED_ROWS` 等） |
| `excludedRows` | row[] | 异常行（`OPEN_QTY ≥ 1e6`）单列，不并入合计 |
| `countRows` / `lineRows` | row[] | 明细总数与当前页行（`withLines=true` 时） |
| `total` | int \| null | 明细总行数（独立于分页；不可用为 null） |
| `unit` / `mixedUnits` | string \| null / bool | 唯一贡献单位；多单位各自有量 ⇒ `unit=null` + `mixedUnits=true`，不跨单位加总 |
| `semanticVersion` / `semanticReleaseId` / `semanticManifestHash` / `semanticSchemaVersion` | — | 来自 ONT-03 `semantic_release`；取不到 ⇒ `semanticVersion=null` + `semanticReason`（不编造） |
| `semanticReason` | string \| null | C4 稳定原因码（如 `c4_release_unavailable` / `c4_release_inactive`） |
| `queryHash` | string | 规范化查询摘要（对象/指标/组织/过滤/时点/语义版本） |
| `dataStamp` | string \| null | 行级新鲜度戳（缓存键的一部分；不对外保证稳定） |
| `warnings` | string[] | 降级/不可用说明（如无 ACTIVE 发布时仍按受控只读口径结果） |

## 3. 稳定原因码（失败语义）

| 场景 | 状态 | reason（示例） | 行为 |
|---|---|---|---|
| 缺组织键 / 缺状态键 / 缺来源键 / 缺单位 | `UNAVAILABLE` | `BINDING_MISSING_ORG_KEY` / `BINDING_MISSING_STATUS` / `BINDING_MISSING_SOURCE_KEY` / `BINDING_MISSING_UNIT` | 不查、不给零值；同时缺多项在 details/gaps 中不遮蔽 |
| 数据源停用 / 绑定不可用 | `UNAVAILABLE` | `BINDING_UNAVAILABLE` / `DATASOURCE_UNAVAILABLE` | 同上 |
| 头类未绑定 / 对象来源不支持受控查询 | `UNAVAILABLE` | `NO_BINDING` / `OBJECT_SOURCE_NOT_SUPPORTED` | 同上 |
| 执行失败 | `UNAVAILABLE` | `SOURCE_QUERY_FAILED` | 不泄漏内部/连接细节 |
| 未钉住且无 ACTIVE 发布 | `READY`/`EMPTY` + `semanticVersion=null` | `semanticReason=c4_release_unavailable` + warning | 受控只读口径仍返回，但明确语义版本未知 |
| **显式钉住**草稿/未激活/不存在/损坏发布 | `UNAVAILABLE` | `c4_release_inactive` / `c4_release_not_found` / `c4_release_integrity_failed` 等 | **拒绝降级**，不退回当前 ACTIVE |
| 权限不足 | HTTP 403 | `OBJECT_INSTANCE_FORBIDDEN` / 表/列/行权限码 | 不返回 total/rows/summary |
| 非法输入（物料名无命中、时间窗非法、越界） | HTTP 422 | `ValidationError` | 不静默丢过滤条件 |

## 4. HTTP 响应加性字段（ONT-04）

- `InstanceListRead` 新增：`semanticVersion`、`semanticReleaseId`、`queryHash`（默认 null；旧路径逐字段不变）。
- `MetricExplanationRead` 既有 `semanticVersion` 现可为 ACTIVE 发布版本；统一入口下 `source="UNIFIED_SEMANTIC_QUERY"`。
- 两入口新增可选查询参数 `semanticVersion` / `releaseId`（加性）。

## 5. 下游消费约束（A / C / D）

1. 同权同快照下，各已接入口返回相同业务行、数值、单位与语义版本；**不得**在页面/应用层二次汇总或自行加总跨单位数量。
2. 以 `state` 区分「无数据」与「不可用」；`UNAVAILABLE` 必须向用户展示原因，不得显示为 0。
3. `queryHash` + `semanticVersion`/`semanticReleaseId` 用于执行记录、审计与复验。
4. 外部 REST/MCP（D 线 INT-05）：经统一服务端口消费，不得另写查询口径；客户端自报组织/角色/版本不得直接生效。
5. 本契约未包含生产 THBI 映射、生产 ACTIVE 发布号（`unknown`，待现场核对/业务签字）。
