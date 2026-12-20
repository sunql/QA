# ONT-06 缺口修复线 · 任务对照（tasks）

图例：`实际修改` = 生产代码/测试改动；`仅调整` = 只更新 ONT-06 缺口复现断言/归档。

| 编号 | 任务 | 分类 | 状态 / 落点 |
|---|---|---|---|
| **GF-01** | **C07** 撤权后 Copilot 会话详情 / Agent 运行详情按当前权限重验 | 实际修改（安全最高优先） | ✅ 完成：`policy_decision_recorder`（快照含 SQL）+ runner 持久化 `policyDependency` + 新增 `agent_run_visibility`（复用 `HistoryVisibility` / `assertSensitiveAccessCurrent`）+ `AgentOrchestrationRunService` 读路径隔离 + Copilot 权限拒绝上抛。对应 ONT-06 缺口 `evidence/revocation-gap.json` |
| **GF-02** | **C03/C04** 查询口径：来源→组织→订单行→行号净收货、扣冲销下限 0、关闭排除、无日期单列、绑定缺组织/状态 fail-closed | 实际修改 | ✅ 完成：`procurement_query_utils.resolveQueryBindingCapabilities` 共享能力判定 + `pending_delivery_query` 分组 JOIN/关闭谓词/无日期单列/UTC+异常 SQL + `procurement_analytics` 返回 `missingDateRows` + `seed_procurement_bindings` 能力校验。对应 `evidence/binding-gaps.json` / `reconciliation.csv` |
| **GF-03** | **C10** 同日结果缓存绑定数据新鲜度戳（补收后同参可见） | 实际修改 | ✅ 完成：`buildPendingDeliveryFreshnessSql` + `_readDataFreshnessStamp` + `_pendingCacheKey(data=...)`；直接同级探针保留缓存收益与跨身份隔离。对应 `evidence/cache-staleness.json` |
| **GF-04** | 同步更新 ONT-06 缺口复现用例到真值 + 补回归 | 仅调整 / 测试 | ✅ 完成：`test_v14_ont06_fixture_scope.py`（A=2行60 / A+B=3行140 / D4 单列 / D7 排除 / orgCode）；`test_v14_ont06_cache_revocation.py`（同日补收不清缓存可见；撤权后正常读取保留、收窄隔离、完全失权 403、步骤隔离）；`test_v14_ont06_fixture_truth.py`（剩余缺口仅 `UNIT_GROUPING`）；新增 `unit/test_agent_run_visibility.py`；更新受影响既有测试夹具/断言 |
| **GF-05** | ONT-06 归档/证据同步 | 仅调整（写明变更） | ✅ 完成：重新生成 `Harness/changes/2026-12-20-v14-ont06/evidence/{binding-gaps,cache-staleness,fixture-truth,reconciliation,revocation-gap,scope-switch-cache}`；`summary.md`/`verification.md`/`tasks.md`/`e-c-mapping.csv` 追加修复线更新注记（历史原文不改写） |
| **GF-06** | 新建修复归档六件套 | 归档 | ✅ 完成：`Harness/changes/2026-12-20-v14-ont06-fix/{baseline,design,tasks,verification,rollback,summary}.md` |
| **OUT-01** | 术语缺口 C11（T07/E10） | 真实阻塞（不在本线） | ⛔ 保持阻塞：P1-09 `approvedCount=0`、无候选确认流程；见 ONT-06 `gap-ticket.md`，不代签/不擅自发布 |
| **OUT-02** | 单位分组缺口 `UNIT_GROUPING` | 未关闭（登记） | ⛔ 保留在 `BINDING_GAPS`（无单位属性；本夹具全「件」不触发） |
| **OUT-03** | P1-08 页面/E2E、生产/Oracle 验证 | 真实阻塞 | ⛔ 未改：不部署、不触生产、不连接真实 Oracle；生产数字 `unknown` |

## 新增/修改文件与 CI 基线

- 新增生产模块：`backend/app/services/agent_run_visibility.py`（无迁移/无路由开关）。
- 新增生产模块：`backend/app/services/pending_delivery_sql.py`（纯 SQL 构形，从
  `pending_delivery_query` 拆分以控制文件规模；既有导入路径经 re-export 不变）。
- 新增 unit：`backend/app/tests/unit/test_agent_run_visibility.py`（unit 路径哈希分片，不需重算）。
- **未新增 integration 测试文件**（只修改既有 ONT-06 integration 文件与其支撑）⇒
  **本线无需重算 CI 基线**；ONT-06 原 3 个新增 integration 文件的重算义务不变。
- 未触碰 `config.py` / `main.py` / `_testapp.py` / 迁移。
