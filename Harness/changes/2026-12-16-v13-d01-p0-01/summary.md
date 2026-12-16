# D01 · P0-01 授权范围与调度身份复核 — V1.3 汇总

## 工作包信息

```
工作包  D01 · P0-01 授权范围与调度身份复核（派单 D_本体与模型权限 / W1–2）
基线    origin/main 3271b723
分支    feat/v13-d01-p0-01（工作区 .worktrees/v13-d01；**未 push**）
提交    60d1ca6c（D01.01）+ c7b7433e（D01.02 / D01.03 / D01.04）
性质    **复验 + 取证**；未发现需改生产代码的缺陷 ⇒ 生产代码零改动
结论    契约与证据可交接；生产调度核对 / Oracle 真实执行 / 生产放行 **未执行**（条件不足）
```

## 逐项结论

| 编号 | 登记 | 结论一句话 |
|---|---|---|
| **D01.01** 授权范围复验 | 仅补测 | 真实授权行下复跑全权 6 / 两对象 2 / 无权 0，**全部与冻结夹具逐字一致**；同名异 owner 与异 database **均不扩权**（各有反证） |
| **D01.02** 三方言对照 | 仅补测 + 外部待验 | 3 方言 × 5 场景 = 15 行台账，**编译与真实执行分列记账**；PG/MySQL 真跑（行数+列名），Oracle **未执行 + 原因 + 复跑命令**（不填零） |
| **D01.03** 调度身份 | 仅补测 | 隔离副本：active 4（ok 1 / 缺失 1 / 失效 1 / 冲突 1，**pending 2 ⇒ BLOCK**）、inactive 2；总数对账成立；资产歧义 2；生产只给只读步骤，**生产数未知不写零** |
| **D01.04** 失败隔离 | 仅补测 | 权限系统异常 ⇒ 生成 **0 行且未连业务库**、重排 **必须披露 + 执行层仍拒绝**、导出 **不交付字节**（`recheckExportDelivery` 此前零覆盖，本轮补 4 条） |

## 实际改动文件（全部为**新增**）

| 文件 | 改动 |
|---|---|
| `backend/app/tests/_p001_v13_support.py`（新） | D01 共享夹具：真实数据源/目录/主体/资产授权/业务表；对象→资产键推导；证据落盘 |
| `backend/app/tests/integration/test_p0_01_v13_scope_proof.py`（新） | D01.01 / V13-01（8 例） |
| `backend/app/tests/integration/test_p0_01_v13_dialect_execution.py`（新） | D01.02 / V13-02（3 例 + 15 行台账） |
| `backend/app/tests/integration/test_p0_01_v13_failure_isolation.py`（新） | D01.04（7 例） |
| `backend/scripts/p0_01_schedule_identity_drill.py`（新） | D01.03：隔离副本演练 CLI + 生产只读步骤 |
| `Harness/changes/2026-12-16-v13-d01-p0-01/**`（新） | 本档案 + 专项交付物 + 证据日志 |

**未改任何生产代码**（`data_permission_*` / `data_access_guard` / `data_query_rewrite` /
`business_db_pool` / `sensitive_access_gate` / `export_delivery_recheck` /
`recall_datasource_filter` / 两个既有 CLI 逐字未动 ⇒ 拒绝策略未动）。

## 测试结果（串行，同机只跑一个 pytest）

| 集合 | 结果 | 退出码 |
|---|---|---|
| 起始套件（任务书 §5） | **27 passed** | 0 |
| P0-01 九套件 | **93 passed** | 0 |
| 本轮新增三套件 | **18 passed** | 0 |
| 合跑 | **111 passed** | 0 |
| P0-07 / P0-08 相关回归 | **20 passed** | 0 |
| 回退演练（撤回本包新增文件后） | **30 passed** | 0 |
| `ruff check` / `git diff --check` | All checks passed / exit 0 | 0 |

## 专项交付物（→ D02 / D05 / D07）

| 文件 | 内容 | 消费方 |
|---|---|---|
| `scope-proof.json` | 三组期望（full 6 / two 2 / none 0）+ 每组的主体、资产键、**授权时点**、可见集合 + `directoryHandoff`（**目录稳定键** + 三组期望） | **D02**（目录接口）、D05、D07 |
| `asset-check.csv` | 逐条资产键台账（数据源/库/owner/表/完整键/主体/写入时点/**兑现的对象**/实测可见集合/结论） | D02、D05、D07 |
| `identity-audit.csv` | 逐条调度身份台账（调度 id/agent/owner/启用状态/状态（有效·缺失·失效·冲突）/是否待补录） | **D05**（撤权/补录）、D07 |
| `dialect-execution.csv` / `.json` | 3 方言 × 5 场景，编译与执行**分列**记账 | D07 |
| `evidence/identity-audit-summary.json` | 计数 + 总数对账 + 资产歧义 + 生产「未核对」声明 | D07 |
| `production-schedule-identity-steps.md` | 生产**只读**核对步骤（不给生产数字） | 发布负责人 |

## 复用（不重建权限服务）

`deriveObjectScope` · `canonicalAssetKey` / `parseAssetKeyReference` / `foldIdentifier` ·
`buildAssetCatalog` / `loadDatasourceAssetCatalog` / `defaultOwnerFor` ·
`resolveEffectiveAssets` · `assertTablesAllowed` · `injectRowPredicates` /
`restrictProjectedColumns` / `applyColumnMasks` · `business_db_pool`（PG/MySQL/Oracle 三适配器）·
`assertSensitiveAccessCurrent` · `recheckExportDelivery` · `applyTableAclRecallFilter` ·
`p0_01_schedule_identity_audit._audit` · `p0_01_asset_key_backfill._buildPlan` ·
`scope-fixtures.json`（`p0-01-scope-v1`）。

## 未解除阻塞 / 待决

1. **Oracle 真实执行**：本机无实例（1521 未监听）⇒ 执行列 `not_executed`；
   复跑命令见 `dialect-execution.csv` 的 `rerunCommand` 列。**不填零**。
2. **生产调度身份核对**：生产启用任务缺身份的真实数量**未知**；
   须在维护窗口按 `production-schedule-identity-steps.md` 取只读证据；
   门槛 `byActive.active.pending == 0`（隔离副本为 2 ⇒ BLOCK）。
3. **生产补录写操作**：`apply` 需单独审批 + 备份，不在本包范围。
4. **生产灰度 / 流量切换**：本包只做隔离演练，未做、未建议。
5. **召回层 fail-open 残留面**：权限系统异常时召回层**不**收窄候选类
   （既有纵深第二层口径）⇒ 未授权类名可能进 LLM 上下文；**只登记，不改**
   （属 D03/D04 召回层口径）。
6. **MySQL 侧「同名异 owner 的物理存在表」未证**：演示库无同名表；
   该证明在 PostgreSQL 侧成立。
7. **CI 全量门禁与覆盖率**：本包未 push；合并后由 CI 跑（80% 门槛不变）。
8. **PR #221**：仍在 CI；本包与其改动面**零交集**，未移植其代码；若 #221 后续
   触及 `data_access_guard` / `business_db_pool`，需重跑本包三套件。

## 逐项判定

| 判定项 | 结论 | 依据 |
|---|---|---|
| **能否交接** | ✅ **可交接** | 契约（稳定键 + 三组期望）+ 三份专项台账 + 可复跑记录齐备；下游 D02/D05/D07 可直接消费 |
| **能否验收** | ⚠️ **部分可验收** | D01.01 / D01.03 / D01.04 证据充分可验收；**D01.02 的 Oracle 真实执行未做**（无实例）⇒ 该子项只能按「编译层已验、执行层外部待验」验收 |
| **是否可启用** | ❌ **不可启用** | 生产调度身份数**未知**、生产灰度未做、Oracle 执行未对照；且本包**不涉及**生产开关切换建议 |
