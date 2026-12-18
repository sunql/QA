# D01 · V1.4 回退方案

## 1. 改动的可回退性

本包**唯一生产改动**在 `backend/app/services/data_permission_asset_service.py`：

- 新增字段 `EffectiveAssetAccess.grantSources`（`dict[str, frozenset[str]]`，末尾、默认值 `{}`）；
- 新增方法 `EffectiveAssetAccess.sourcesOf(assetKey)`。

**纯增量** ⇒ 不改任何判定逻辑、不改 SQL、不改迁移、不改接口契约。

| 面 | 是否受影响 | 回退必要性 |
|---|---|---|
| 执行层判定（`data_access_guard` / `data_permission_resolver`） | **否**（判定只看 `fullAccess` / `assets` / 策略） | 无 |
| 目录可见范围（`business_object_scope`） | **否**（只看 `assets` / `fullAccess`） | 无 |
| 召回层过滤（`recall_datasource_filter`） | **否**（只看 `assets` / `fullAccess`） | 无 |
| 敏感操作复核（`sensitive_access_gate`） | **否** | 无 |
| 历史回放（`history_visibility`） | **否** | 无 |
| 对象工作台能力位（`object_workbench_access`） | **否** | 无 |
| 新增取证面（`grantSources` / `sourcesOf`） | **是**（仅新增） | 回退即**失去解析来源取证**，不影响任何安全判定 |

⇒ **回退不影响任何安全边界**，只影响「这个对象为什么对我可见」的可解释性。

## 2. 回退方式（按影响面从小到大）

### 2.1 最小回退（推荐）：只回退取证面

保留生产改动，但**停用**新增字段的产出（不调用 / 不读 `grantSources`）⇒
下游 A01 / D02 改用 V1.3 的 `scope-proof.json`（`directoryHandoff` 段）继续消费。

```bash
# 只需回退消费方，不需要回退生产代码
git revert <consumers-commit>
```

### 2.2 完全回退生产改动

```bash
cd <repo-root>
git revert <commit-59507252>          # 或 git revert --no-commit <sha> 后手工调整
```

回退后：
- `EffectiveAssetAccess` 回到 V1.3 形状（无 `grantSources` / `sourcesOf`）；
- 本包的新测试文件（4 个）与新脚本**依赖** `grantSources` ⇒ **必须同时回退**
  或改写断言（否则测试红）；
- **其余全部功能不受影响**（判定逻辑逐字未变）。

### 2.3 回退演练判据

回退后跑**定向套件**，确认「安全判定仍绿、新增面变红」：

```bash
cd backend
./run_d01_tests.sh -q \
  app/tests/integration/test_table_acl_end_to_end.py \
  app/tests/integration/test_agent_scheduler_identity.py \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/integration/test_p0_01_v13_scope_proof.py \
  app/tests/integration/test_p0_01_v13_dialect_execution.py \
  app/tests/integration/test_p0_01_v13_failure_isolation.py \
  app/tests/integration/test_p0_01_acceptance.py \
  app/tests/integration/test_p0_01_cross_entry_matrix.py \
  app/tests/integration/test_p0_01_execution_wiring.py
```

**期望**：既有九套件 **89 passed**（exit 0）⇒ 判定面未受影响。

## 3. 数据面回退

本包**不写生产数据** ⇒ 无数据回退。

| 隔离副本 | 位置 | 回退 |
|---|---|---|
| 测试库 `qa_metadata_test_v14d01` | PG 5434 | 夹具每用例 TRUNCATE；演练残留用 `p0_01_schedule_identity_drill` 的 `_purgeDrillRows` 清（实测清 16 行） |
| 角色快照世界 | 同上（每用例 TRUNCATE） | 无需额外清理 |

**生产**：本包**未连生产**、**未写生产** ⇒ 无生产数据回退。

## 4. 业务侧回退（若快照口径被推翻）

角色快照是**取证产物**，不是运行时配置 ⇒ 推翻口径时：

1. 重跑取证（`V14_D01_EVIDENCE_DIR=<dir> pytest ...::test_v14_d01_emit_role_snapshot`）
   ⇒ 覆盖 `role-snapshot.json` / `role-snapshot.csv`；
2. 通知下游（A01 / D02）**按新口径重新对账**；
3. **保留** V1.3 的 `scope-proof.json` 作为对照（不删）⇒ 可回退到 V1.3 口径。

## 5. 不可回退项（诚实登记）

| 项 | 说明 |
|---|---|
| **生产调度身份数** | 本包**未核对**（未知）⇒ 无可回退的数字；只读步骤见 `production-schedule-identity-steps.md` |
| **Oracle 真实执行结论** | 本机无实例 ⇒ 无结论可回退；台账 `not_executed` + 复跑命令 |
| **召回层 fail-open 残留面** | **只登记未改** ⇒ 无需回退；若 D03/D04 改口径，本包的三面断言需同步 |
| **CI 全量门禁** | 本包未 push ⇒ 合并后才有 CI 结论 |
