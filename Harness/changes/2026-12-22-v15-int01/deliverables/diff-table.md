# INT-01 差异表（C4 编译 / ONT-04 实际 SQL / 统一服务 / 旧路径）

> 冻结样本：D1–D7 + PO06，固定日 `2026-12-14`，单位件（隔离测试夹具，非生产）。
> 比较基线：`00fd8735` 旧路径（`ENABLE_OBJECT_KNOWLEDGE=true`，统一开关空）。
> 开关两态：开（对应入口 id）vs 关（旧路径）。

## 1. 四列对照（Δ / T01）

| 列 | 本包证据 | 说明 |
|---|---|---|
| 解释计划 | 未在本包隔离样本生成 | 夹具为最小 `semantic_release` 行（仅验证版本语义），非完整 C4 manifest；生成合法编译计划需真实发布快照（交 C 线 INT-02 / 下游联调补）。**状态：待验（不代签）** |
| 实发 SQL 摘要 | 新旧两态**复用同一构建函数** `object_instance_query.buildControlledSummarySql / buildControlledExcludedSql / buildControlledCountSql / buildControlledLinesSql`（统一服务不另写 SQL 构形） | 结构等价；本包未单独落盘 SQL 文本哈希（避免泄漏物理列）。方言由 `SqlDialect.fromAdapter` 决定 |
| 行键 | 统一路径（开关开）实测：A 可查 4 行 `A:PO01:10` / `A:PO01:20` / `A:PO03:10` / `A:PO04:10`；A 逾期 2 行 `A:PO01:10` / `A:PO04:10`；A+甲 1 行 `A:PO01:10`；A+B 逾期 3 行 `B:PO01:10` / `A:PO01:10` / `A:PO04:10` | 与旧路径 `test_c08_per_entry_rollback_restores_old_path` 对照 rows 逐项相等 |
| 合计 | 开关两态一致：A 普通汇总 `overdueLines=2 overdueQty=60 openLines=4 openQty=120 missingDateLines=1 excludedRows=1 unit=件`；A甲 `1 / 30`；A+B `3 / 140`；D1 再收 30 后 A 逾期 `1 / 30`（D6）；等量调整后行集切到 D1、合计仍 `30` | 见 `verification.md` C02–C04/C09 |

## 2. 差异分类与处置

| 维度 | 差异 | 证据 / 处置 |
|---|---|---|
| **授权** | 旧路径与统一路径均先 `resolveObjectTableAccess`（对象头表资产授权，fail-closed 403），再经表/行/列/脱敏执行守卫；缓存键绑定身份指纹（请求作用域 / userId+roles） | 一致；`test_c07` 无授权 403 且响应无 total/rows；`test_t02_identity_isolated_cache_does_not_cross_users` 回归通过。统一路径权限版本不可读时绕过缓存但不越权 |
| **口径（采购未交/逾期/异常/单位）** | ONT-04 受控 SQL 与统一服务**同源**（同构建函数）；采购工具面（`pending_delivery_query` / `pending_delivery_sql`）仍是独立 SQL，尚未切统一服务 | ONT-04 两入口口径等价（两态 rows/summary 相等）。采购/Chat/App 面属于**未接入口**，口径收敛待后续批次；本包未修改 `pending_delivery_*` |
| **口径（缺绑定键）** | 旧路径与统一路径均返回 `UNAVAILABLE` + `BINDING_MISSING_ORG_KEY` / `BINDING_MISSING_STATUS`，不降级为全量/零值 | `test_c01`（统一路径）与既有 `test_c01_missing_org_binding_rejects_ambiguity` 一致。生产 THBI 实际键映射未知（`unknown`，待 DBA/业务核对） |
| **方言** | 统一服务复用 `SqlDialect`（Oracle / MySQL / PostgreSQL）与 `receiptAggregate`；本包仅在真实 PostgreSQL 实测 | PG 实测通过；Oracle/MySQL 运行未验（仅编译结构复用）⇒ 交 INT-06 三库对照，标 **待验** |
| **版本 / 快照** | 旧路径不消费语义版本（`semanticVersion=null`）；统一路径解析 ONT-03 `semantic_release`：仅 ACTIVE 参与，未钉住无 ACTIVE ⇒ 仍给受控数据但 `semanticVersion=null` + warning；**显式钉住**草稿/未激活 ⇒ `UNAVAILABLE` 拒绝降级（旧设计会静默退回当前 ACTIVE，本包已修正）；钉住 ACTIVE ⇒ 版本/发布号/`queryHash` 可追溯 | `test_c05`。与 C 线 INT-02 新版本切换流程的联合复验未做 ⇒ 待联调 |
| **缓存 / 数据新鲜度** | 旧路径缓存键不含行级数据戳（TTL 内数据变更可能返回旧行）；统一路径绑定行级 `dataStamp`（逐订单行+净收货摘要），补收/冲销/跨行等量调整都会使缓存失效；超上限或读取失败 ⇒ 绕过缓存 | `test_c04_c09` 证明统一路径 C09；**旧路径仍存在 TTL 内陈旧窗口**（登记为已知差异：回退时须清缓存，C09 保障需保持统一入口开启） |
| **错误处理** | 物料名 MDM 无命中 ⇒ 422（不静默丢过滤）；数据源停用/绑定失败 ⇒ `UNAVAILABLE`；执行异常 ⇒ `SOURCE_QUERY_FAILED` 不泄漏内部细节 | `test_c06` / `test_c07` |
| **响应契约** | 统一路径给 `InstanceListRead` 加性字段 `semanticVersion` / `semanticReleaseId` / `queryHash`；指标解释 `source="UNIFIED_SEMANTIC_QUERY"`；旧路径默认 null / `LEGACY_PENDING_DELIVERY_QUERY` | 加性扩展；旧路径逐字段不变（`test_c08`） |
| **生产现场** | 生产 ACTIVE 发布号、THBI 组织/状态键、真实 C4 编译计划、外部 REST/MCP 回执均未在本环境核对 | 明确登记 **unknown / 待验**；不得以模拟结果代签 G1–G5 |
