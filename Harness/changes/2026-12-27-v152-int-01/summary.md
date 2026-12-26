# B1 · INT-01 统一查询与关联有效时点 · Summary（V1.5.2 第 1 批）

- **日期**：2026-12-27
- **分支 / 提交**：`feat/v152-b1` @ `8fcb18b1`（基线 `origin/main` `31f910ee`）；**未 push、未开 PR、未合并、未动生产**
- **任务书**：`docs/1220/QA_Harness_V1.5.2_18/B_数据与语义/B1_INT-01_统一查询与关联有效时点.md`（沿用旧主题证据 `Harness/changes/2026-12-22-v15-int01/`，本包新建增量归档）
- **迁移**：**无**（head 仍 `0232`）
- **最高优先交付（下游契约）**：
  - `deliverables/query-contract.json`（协议版本 `v152-int01-query-time-v1`、单服务、入参、逐入口接线、缓存隔离、拒绝样例、当前可用范围）
  - `deliverables/boundary-diff.csv`（同一关系五组边界 / 对象知识 / `entityKeys` / `related_entities` / 旧路径）
  - `deliverables/consumer-inventory.md`（消费者与旧开关兼容清单）
  - 其他：`baseline.md`、`design.md`、`tasks.md`、`verification.md`、`rollback.md`

## 1. 结论

| 判断 | 结论 | 说明 |
|---|---|---|
| **可合并** | 是（本地分支，待负责人推送/评审） | 代码提交 `8fcb18b1`；无迁移；默认开关全部关闭 ⇒ 默认行为不变；定向回归 62 passed、相邻回归通过；ruff / diff --check 通过；仅改既有测试文件（交 B5 重算汇总计数） |
| **可联调** | 是（隔离契约已冻结） | `query-contract.json` + `boundary-diff.csv` 可交 A1/B2/B3/D2；外部依赖未就绪部分保留待验 |
| **可验收** | 部分 | 隔离环境 C01/C02/C04/C05/C06/C07/C08/C09 通过证据齐；C03 工作台两入口通过，跨入口真实联调待 A1/D2；T04 完整 manifest 解释计划与 Oracle/MySQL 待验 |
| **可启用（生产）** | 否 | 未部署、未连生产、未签署；生产 THBI 映射与 ACTIVE 发布号 `unknown`；边界切换待 C1 及业务签认；新开关默认关 |

## 2. 已复用（不改写已有功能）

- `relation_validity.py` 左闭右开（`VALIDITY_END_IS_INCLUSIVE=False`）与 `Asia/Shanghai` 签署时区；`relation_access.resolveEffectiveRelations(validityAt=...)` 既有实现。
- `#288` 统一语义查询服务（工作台汇总/下钻、行级数据戳、逐入口开关、D1–D7 真值与 C01–C09 集成用例）——全部重跑，结论引用。
- `object_instance_query.py` / `pending_delivery_*` / C4 编译器 / 迁移目录：**未改**。

## 3. 实际修改（`8fcb18b1`）

1. **新增唯一时点服务** `backend/app/services/knowledge/validity_time.py`：`parseValidityAt`（naive 按业务时区 `Asia/Shanghai` 归一 UTC；非法 422）、`businessDateOf`、`resolveQueryTime`、`fixedRequestValidityAt`（执行上下文一次请求固定一次）、`requestValidityAt`（显式优先 / 逐入口开关 `KNOWLEDGE_RELATION_VALIDITY_ENTRIES` 默认空）、`QUERY_TIME_PROTOCOL_VERSION`。
2. **检索与关联判定**：`searchProcurementDocuments(validityAt=...)` → `resolveEffectiveRelations(validityAt=...)`，**同一份关系集合同时驱动 `entityKeys` 过滤与 `related_entities` 回填**；`None` 保持旧行为。
3. **全链路透传**：`UnifiedRequest` / `entry_adapter` / `retrieval_port_binding`（`EntryPortOptions`、`retrieveForPhase`、`cacheScope`、`retrieval.call.validityAt`）/ `retrieval_execution_port`（两阶段缓存 scope 隔离）/ `chat_document_context` / 采购文档检索 API / 对象知识 API（`/knowledge`、`/instances`、`/metrics` 的 `validityAt`）/ `object_knowledge_service`（判定时点 + 回显 `validityAt`）/ `object_instance_service` / `object_metric_service`。
4. **缓存隔离**：统一语义查询缓存键新增 `validityAt` 与解析后的 `semanticReleaseId`（已有 identity/orgCodes/semanticVersion/releaseId/today/dataStamp）；legacy 对象实例缓存新增 `releaseId` + `validityAt`；两阶段检索缓存新增 `cacheScope`（entry/身份/validityAt/effectiveAt/documentTypes 摘要，空则旧键逐字不变）；`queryHash` 纳入 `validityAt`。
5. **测试**（无新增测试文件）：2 个既有 integration 文件各 +1 节点（四组边界证据；`validityAt` API 参数/业务日/摘要/422），3 个既有 unit 文件新增节点（时点服务纯函数/逐入口开关、缓存隔离敏感度、检索端口透传与缓存分时、workbench 归一化开关）。

## 4. 验收结论（C01–C09 一行版；详见 `tasks.md` / `verification.md`）

C01 通过（隔离；生产 `unknown`）· C02 通过（引用复用）· C03 **部分通过**（工作台两入口通过，跨入口联调待验）· C04 通过（统一路径）· C05 通过（隔离；真实 C1 切版待联调）· C06 通过（隔离 PG；Oracle/MySQL 待 B3）· C07 通过（引用复用）· C08 通过（隔离，范围限制）· C09 通过（统一路径）。

T02 四组边界证据通过：起点 `11:00:00Z` → `VERIFIED`/命中；终点前一刻 `12:59:59Z` → `VERIFIED`/命中；终点 `13:00:00Z` → `EXPIRED`/剔除；终点后 `13:00:01Z` → `EXPIRED`/剔除（左闭右开；业务时区 +8）。旧路径 `validityAt=None` 保持旧行为。

## 5. 剩余阻塞 / 待验与复跑条件

| # | 事项 | 责任方 | 复跑 / 关闭条件 |
|---|---|---|---|
| 1 | 完整 C4 manifest 下解释计划四列对照（解释计划/SQL 摘要/行键/合计） | B1 + C1/下游 | C1 交付真实发布快照后生成解释计划并对账；当前标 **待验** |
| 2 | 六入口（工作台/问答/采购工具/应用/REST·MCP）同快照真实联调与跨入口回退 | A1 / D1 / D2 / 业务 | 获 D1 身份与 A1/D2 入口后按 `query-contract.json` 重放；chat/app 数字查询仍走旧路径 |
| 3 | Oracle / MySQL 实跑 | B3 | 获准三库实例后按同一 `validityAt` 与快照执行对照 |
| 4 | 生产 THBI 组织/状态键、ACTIVE 发布号；边界切换默认开启 | 业务 / DBA / C1 | 只读核对生产配置并经业务签认；未签前 `KNOWLEDGE_RELATION_VALIDITY_ENTRIES` 保持空 |
| 5 | 旧语义查询路径缓存无行级 `dataStamp` | B 后续 / Ops | 回退时清缓存或等 TTL；C09 保障需统一入口开启（已登记） |
| 6 | 既有 integration 文件节点增加后的 CI 汇总计数 | B5（INT-08） | 冻结候选时按实际重算；本包不调分片、不降覆盖率 |
| 7 | G1–G5 签署 / 生产启用 | 各关口责任人 | 本包不触碰生产、不代签；数字未知一律 `unknown` |

## 6. 下游接收人与回执

| 接收包 | 交付物 | 回执状态 |
|---|---|---|
| A1（INT-04） | `query-contract.json`、`boundary-diff.csv`、`consumer-inventory.md`（`validityAt`/`queryHash`/`semanticVersion` 快照字段；采购 60→30、生产 110/150=73.33%） | **待回执** |
| B2（RULE-01） | 同上（同日同时点样例、禁止另写统计口径） | **待回执** |
| B3（INT-06） | 同上（三库对照沿用同一 `validityAt` 与快照；Oracle/MySQL 待验） | **待回执** |
| D2（INT-05） | 同上（外部 REST/MCP 经统一服务端口；客户端自报时点/组织不得直接生效） | **待回执** |
| C1（联动） | 关联有效期边界口径沿用其左闭右开定稿；边界切换默认开启待其签认 | 待回执 |
