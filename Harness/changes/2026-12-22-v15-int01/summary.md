# 变更：v15-int01（INT-01 统一语义查询 C4 下游贯通）

- **日期**：2026-12-22
- **作者**：Claude（V1.5 B 线 · 数据与语义执行体）
- **分支 / worktree**：`feat/v15-int01` @ `.worktrees/v15-b`，基线 `00fd8735`
- **状态**：**隔离环境可交接 / 可验收（范围内）**；**不可启用生产**（开关默认关、未部署、未签署）；生产相关全部标 `unknown`
- **迁移**：**无**（head 仍 `0225`；未占用 `0226`）
- **任务书**：`docs/1220/QA_Harness_V1.5.1/B_数据与语义/INT-01_统一语义查询C4下游贯通.md`
- **契约与样例（最高优先交付）**：`deliverables/c4-contract.md`、`deliverables/c4-samples.json`
- **消费者清单 / 差异表 / 回退步骤**：`deliverables/consumer-inventory.md`、`deliverables/diff-table.md`、`rollback.md`

## 1. 交付摘要

1. **统一语义查询服务**：补齐上一轮落盘模块（修复 `_unitOf`、缓存键补 `withLines`/`metricCode`/`releaseId`、补 `queryHash`/`metricCode`、显式钉住无效发布改为拒绝降级、行级数据摘要缓存）。
2. **配置**：新增逐入口开关 `UNIFIED_SEMANTIC_QUERY_ENTRIES`（默认空 ⇒ 全旧路径）。
3. **先接 ONT-04 两入口**（开关默认关）：
   - `workbench_drilldown` → `listInstances` 走统一服务；
   - `workbench_summary` → `explainMetric` 走统一服务；
   - 两入口加可选 `semanticVersion`/`releaseId` 查询参数；`InstanceListRead` 加性版本/摘要字段。
4. **真实 PG + 完整 API 链路测试**：新增 9 条集成用例 + 4 条单测，覆盖 C01–C09（含缺键不可用、D1–D7 真值、A甲 30 / A+B 140、补收与跨行等量调整、草稿拒绝、混合单位不合计、权限与依赖不可用、逐入口回退）。
5. **未修改**：`object_instance_query.py`、`pending_delivery_query.py`、`pending_delivery_sql.py`、`baseline.csv`、迁移目录、其它线契约。

## 2. 验证结论（隔离环境）

- `26 passed, 1 warning in 32.16s`（退出码 0，真实 PG `qa_metadata_test_v15b`）：新增单测 4 + 新增集成 9 + `test_v14_ont04_instances.py` 9 + `test_v14_wiring_ont04_c4.py` 4。
- `11 passed, 1 warning in 13.49s`（退出码 0）：`test_v14_ont06_fixture_scope.py` + `test_v14_p104_contract_api.py`。
- `ruff check` 通过；`git diff --check` 退出码 0。
- 期间修复一处测试导入顺序敏感：`object_metric_service` 改为动态调用 `object_instance_service._today()`，保证既有冻结时钟夹具两态一致。
- 详细节点与 C01–C09 回填见 `verification.md`。

## 3. 真实阻塞 / 未覆盖（登记）

| # | 阻塞 | 责任方 | 复跑 / 关闭条件 |
|---|---|---|---|
| 1 | `chat` / `ai_application` / `procurement_pending` / `external_rest` 入口仅保留 id，**未接线**（仍走各自旧路径） | B（后续批次）+ A（INT-04/CHAT-01）+ D（INT-05） | 按 `c4-contract.md` 接适配层并补真实链路回归；外部真实调用由 INT-05 验收一次 |
| 2 | 隔离样本未生成合法 C4 **编译计划**（无完整 manifest 发布快照）；四列对照中解释计划列待补 | C 线 INT-02 / 下游联调 | 用真实已发布版本快照生成解释计划并与实发 SQL/行键/合计四列对账 |
| 3 | Oracle / MySQL 运行未验证（仅 PostgreSQL 实测；SQL 结构复用 `SqlDialect`） | B 线 INT-06 | 获准三库只读实例后按同一快照执行对照 |
| 4 | 生产 THBI 组织键 / 状态键映射、生产 ACTIVE 发布号未知 | DBA / 业务负责人 / D 线核对 | 只读核对生产配置与映射并经业务签字；未确认前保持默认关闭，不代签 G1–G5 |
| 5 | 旧路径（开关关）缓存键**不含行级数据戳** ⇒ TTL 内跨行等量调整可能返回旧行（C09 仅在统一入口开启时保证） | Ops 回退流程 / B 后续 | 回退时清缓存或等 TTL；后续评估给旧路径补行级戳（本包未改旧路径行为） |
| 6 | 新增 integration 文件需重算 CI 基线 | INT-08 | `app/tests/integration/test_v15_int_01_unified_semantic_query.py`（1 个新增 integration 文件）；unit 新增 1 个按哈希分片无需重算，已列出 |
| 7 | 生产启用、G1–G5 签署 | 各关口责任人 | 本包不触碰生产、不代签；数字未知一律 `unknown` |

## 4. 交接

- **INT-06**：统一查询契约 + 方言复用点（`SqlDialect`）；可用 `deliverables/c4-contract.md` + `c4-samples.json` 准备三库同快照对照。
- **INT-03 / INT-04**：用 `semanticVersion`/`semanticReleaseId`/`queryHash` 作为执行记录快照字段；应用/问答接入前不得另写统计口径。
- **RULE-01**：指标编码 `metricCode` 与统一结果 DTO 已固定。
- **INT-05（D）**：外部 REST/MCP 消费同一服务端口（`external_rest` 占位）；真实调用由 D 验收。
