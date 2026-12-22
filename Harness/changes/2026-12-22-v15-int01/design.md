# INT-01 统一语义查询 C4 下游贯通 · Design

## 1. 目标与边界

把 C4（`p1-04/c4/v1`）下游取数收敛为**一个统一语义查询服务**，先接 ONT-04 汇总（指标解释）与实例下钻两个入口；其它入口（采购工具 / 问答 / AI 应用 / REST·MCP）保留入口 id，后续按同一契约接入。

**不改**：`object_instance_query.py`、`pending_delivery_query.py`、`pending_delivery_sql.py`、C4 编译器、A/C/D 线契约；不触碰生产；不代签 G1–G5。

## 2. 统一服务契约（`backend/app/services/unified_semantic_query.py`）

### 2.1 入参 `UnifiedQueryRequest`（不可变）

| 键 | 字段 | 统一含义 |
|---|---|---|
| 对象键 | `objectCode` | 业务对象 code（头类由服务端绑定解析，不信任请求体） |
| 指标编码 | `metricCode` | KPI 目录码（`None` = 仅实例明细）；进入 `queryHash` / 缓存键 / 结果 |
| 组织 | `orgCodes` / `supplierKeys` / `materialKeys` | 请求侧收窄；执行层仍受表/行权限守卫 |
| 时区 / 业务时点 | `today`（调用方注入，测试固定 `2026-12-14`） | 窗口 `[today - monthsBack, today)` 与逾期天数基准 |
| 单位 | 逐行 `UNIT`（绑定能力解析） | 汇总一行一个单位；多单位贡献 ⇒ `unit=None` + `mixedUnits=True`，不跨单位加总 |
| 时间窗 | `dateFrom` / `dateTo` / `monthsBack` / `minOverdueDays` / `overdueOnly` | 左闭右开；显式窗优先 |
| 快照 / 语义发布号 | `semanticVersion` / `releaseId` | 钉住 ONT-03 `semantic_release`；仅 ACTIVE；两者同给须指向同一发布 |

### 2.2 结果 `UnifiedQueryOutcome`（不可变）

- **状态分离**：`READY`（有行可用）/ `EMPTY`（口径可用但无行）/ `UNAVAILABLE`（口径或依赖不可用，带稳定 `reason` + `detail`，**绝不返回全量或零值**）。
- **统一字段**：`summaryRows` / `excludedRows` / `countRows` / `lineRows` / `total` / `unit` / `mixedUnits` / `metricCode` / `semanticVersion` / `semanticReleaseId` / `semanticManifestHash` / `semanticSchemaVersion` / `semanticReason` / `queryHash` / `contractVersion`（`p1-04/c4/v1`）/ `dataStamp` / `warnings`。
- **失败语义**：
  - 绑定缺组织 / 状态 / 来源 / 单位键 ⇒ `UNAVAILABLE` + `BINDING_MISSING_*`（一次判定不遮蔽，沿用 #269/#277 判定实现）；
  - 数据源停用 / 不可用 ⇒ `UNAVAILABLE`（`BINDING_UNAVAILABLE` 或 `DATASOURCE_UNAVAILABLE`）；
  - 未钉住且无 ACTIVE 语义发布 ⇒ 仍执行受控只读口径，但 `semanticVersion=None` + `warnings` 明示 `c4_release_unavailable`（不编造版本号）；
  - **显式钉住**的发布不可用（草稿 / 未激活 / 不存在 / 完整性失败）⇒ `UNAVAILABLE` + C4 原因码，**拒绝降级**到当前 ACTIVE；
  - 物料名在 MDM 无命中 ⇒ `ValidationError`（422），不静默丢掉过滤条件。

### 2.3 缓存与行级新鲜度戳（C04 / C09）

- 缓存键绑定：`kind`、对象、指标、身份指纹（请求作用域 / userId+roles）、过滤、分页、`today`、`withLines`、`policyVersion`、`semanticVersion`/`releaseId`、**行级数据摘要 `dataStamp`**。
- `dataStamp` 由窗口内逐订单行 + 净收货（按组织/单位/来源分组关联）排序后取 SHA-256 前 32 位；超过 `MAX_DIGEST_ROWS=20000` 或读取失败 ⇒ 不产出数据戳 ⇒ 本次**绕过缓存**（不降级成总量戳）。
- 因此「D1 再收 30」或「跨行等量调整（总量不变、行集改变）」都会使缓存键变化，不返回旧行。

### 2.4 逐入口开关

`UNIFIED_SEMANTIC_QUERY_ENTRIES`（逗号分隔，默认空）→ `unifiedQueryEnabled(entry)`；入口 id：

`workbench_summary` / `workbench_drilldown` / `procurement_pending` / `chat` / `ai_application` / `external_rest`。

本包仅接线前两个 ONT-04 入口；其余为空操作占位，等下批消费者接同一服务。

## 3. ONT-04 接线（开关默认关）

| 入口 | 触发开关 | 路径 | 响应映射 |
|---|---|---|---|
| 实例下钻 `GET /api/v1/object-knowledge/workbench/{code}/instances` | `workbench_drilldown` | `object_instance_service.listInstances` → `_listInstancesUnified` → `runUnifiedQuery(kind="instances", withLines=True)` | 复用 `_mapSummary` / `_enrich` / `_mapLineRow` / `_mapExcluded`；新增加性字段 `semanticVersion` / `semanticReleaseId` / `queryHash`（默认 null） |
| 指标汇总 `GET .../metrics/{code}` | `workbench_summary` | `object_metric_service.explainMetric` → `_explainMetricUnified` → `runUnifiedQuery(kind="metric", withLines=False)` | 保留既有 C4 语义层投影；`source="UNIFIED_SEMANTIC_QUERY"`；版本/汇总/异常行来自统一结果 |

- 两入口均新增可选查询参数 `semanticVersion` / `releaseId`（加性；旧路径忽略）。
- 开关关闭 ⇒ 走既有旧路径，逐字段行为不变（除加性字段默认 null 外）。
- 修复 `object_metric_service` 引用 `_today` 的方式：改为调用 `object_instance_service._today()`，避免模块导入顺序导致测试冻结时钟失效（既有测试夹具只 patch `object_instance_service._today`）。

## 4. 迁移

无。全部复用既有表与列；无迁移头变更。
