# D01 · V1.4 数据授权与调度身份复验 — 任务清单

任务书：`docs/1211/1214/QA_Harness_V1.4_W1-W4/D_本体与权限/D01_数据授权与调度身份复验_Harness_V1.4.md`
基线：`origin/main` = `55a8f2db`（V1.3 D01 已合入 `7a1e23cf`，**复用不重做**）

每项标注 **已有证据 / 仅补测 / 需修改 / 外部待验**。

## 1. 执行清单（任务书 §3）

| 编号 | 任务书要求 | 登记 | 本轮动作与落点 |
|---|---|---|---|
| **D01.01** | 从已授权测试源建**同名不同 Owner** 的表，列清数据源、库、模式、对象、用户的完整映射 | **仅补测 + 需修改（1 处生产）** | 夹具扩为**两组织 × 三角色 × 两数据源**：<br>· 同名不同 Owner：`PURCHASE.PURCHASE_ORDER` vs `FINANCE.PURCHASE_ORDER`（授权其一**不得**兑现另一个）→ `test_v14_d01_same_name_other_owner_is_mapped_separately`<br>· 同名跨源：`THBI` vs `THBI2`（一个源的授权**不得**兑现另一个源）→ `test_v14_d01_same_name_across_datasources_is_not_expanded`<br>· 跨组织：角色码按组织分叉 ⇒ `test_v14_d01_two_organizations_do_not_share_scope`<br>· 完整映射落盘 → `role-snapshot.json` / `role-snapshot.csv`（**→ A01 / D02**） |
| **D01.02** | 复用现有矩阵，核对 Oracle/MySQL/PG **实际标识规则**与**视图歧义**；记录用户、调度主体、组织权限版本及**解析来源** | **仅补测 + 需修改（1 处生产）** | 标识规则独立固化（纯函数层，可离线复跑）→ `test_v14_d01_asset_key_dialects.py`（28 例：方言折叠 / 引号语义 / 规范键可逆 / 脏值 / owner 感知抽取）。<br>**解析来源**是本轮**唯一生产改动**：三主体并集此前只留结果不留来源 ⇒ 新增 `EffectiveAssetAccess.grantSources`（资产键 → 兑现它的主体类型集合）+ `sourcesOf()`，见 `data_permission_asset_service.py`。<br>组织权限版本 → `role-snapshot.json` 的 `policyVersion` 列（每数据源上下文一条）。 |
| **D01.03** | 按**最小读取范围**盘点缺失身份与歧义资产，**只交分组数量与脱敏记录**；无环境交待验清单 | **仅补测（新增只读 CLI）** | 新增 `scripts/v14_d01_identity_inventory.py`（**只读**，不造数不清场 ⇒ 可指向只读副本）：<br>· 最小读取范围：只读 `agent_schedule` / `agent_definition` / `users` / `data_permission_grant` + `data_permission_asset_claim` / `schema_cache`，**不读任何业务库**<br>· 只交**分组数量**（`identity-inventory-summary.json` 的 `groupedCounts`）+ **脱敏记录**（`identity-inventory.csv`：schedule/agent/owner 全部哈希化）<br>· 「**空结果 ≠ 干净**」：盘点到 0 条时判 ``NOT_RECONCILED``（不判 PASS）→ `test_v14_d01_identity_inventory.py`<br>· 生产**待验清单** → `production-schedule-identity-steps.md`（生产数字**未知**，不写零） |
| **D01.04** | 联验**问答、模型上下文及目录统计**，异常时检查是否有未授权名称或摘要 | **仅补测** | 新增 `test_v14_d01_joint_surfaces.py`（6 例）三面联验：<br>· **目录统计**：`resolveObjectDirectoryScope` 口径下无权对象的 **code 不得进统计**（partial ⇒ 只见 PO/PO_LINE；none ⇒ 全空）<br>· **模型上下文**：召回层收窄后无权对象的 **`source_table` 名字不得进候选类**（名字本身是信息）<br>· **异常披露**：授权不可用 ⇒ 召回层**必须**披露 `acl_unavailable`（fail-open 是既有口径，**只登记不改**）<br>· **执行层兜底**：召回 fail-open 时执行层**仍拒绝**无权表（真边界在执行层）<br>· 三面口径**一致**（联验结论） |

## 2. 验收矩阵（任务书 §4）逐行结论

| 编号 | 判据 | 本轮落点 | 结论 |
|---|---|---|---|
| **D01-C01** | 跨源同名仅一项授权 ⇒ 只返回可见资产 | `test_v14_d01_same_name_across_datasources_is_not_expanded` + `..._same_name_other_owner_is_mapped_separately` | **PASS** |
| **D01-C02** | 调度身份缺失 ⇒ 不自动提升权限，审计可追溯 | V1.3 既有证据（`test_agent_scheduler_identity.py::test_schedule_skips_when_identity_unrestorable` + `p0_01_schedule_identity_audit`）**复用**；V1.4 只读盘点复验 | **PASS**（复用） |
| **D01-C03** | 解析歧义或异常 ⇒ 模型输入、引用、统计无额外对象 | `test_v14_d01_joint_surfaces.py`（三面）+ `test_v14_d01_asset_key_dialects.py`（歧义 fail-closed） | **PASS** |
| **D01-C04** | 缺真实源 ⇒ 该方言标待验，不能用 PG 推算 | Oracle **本机无实例（1521 未监听）** ⇒ 标**待验**，不填零；见 `verification.md` §5 | **外部待验** |

## 3. 原包回归边界（任务书 §4）

- 完整授权 **6** / 部分 **2** / 无权 **0** ⇒ `role-snapshot.json` 的
  `visibleCount` 逐格对齐（full=6 / partial=2 / none=0）；
- 数据源交叉与同名**不扩权** ⇒ D01.01 三条反证用例；
- **方言编译成功与真实执行分别记账** ⇒ 复用 V1.3 `dialect-execution.csv`（15 行），
  V1.4 未改方言路径 ⇒ **不重跑**（总控 §1「已有同版有效证据不重跑」）。

## 4. 与并行包的边界

| 边界 | 归属 | 本包动作 |
|---|---|---|
| 业务对象 API / 目录 | **D02** | 只提供角色快照夹具输入，**不改** D02 的文件 |
| 对象工作台（类与工作台） | **D03** | 只提供夹具输入，**不改** D03 的文件 |
| 召回层 fail-open 口径 | **D03 / D04** | **只登记**（`verification.md` §6），**不改** |
| 生产调度身份数 | **D07 登记** | 本包只给只读步骤，**不填生产数字** |

## 5. 未执行 / 待外部条件

| 项 | 原因 | 复跑命令 / 条件 |
|---|---|---|
| Oracle 真实执行（行/列） | 本机无实例（1521 未监听）；业务源只读且不外发 | 见 `verification.md` §5（沿用 V1.3 台账的 `rerunCommand` 列） |
| 生产调度身份核对（真实数） | 生产数**未知**；需维护窗口 + 只读副本 | `production-schedule-identity-steps.md` |
| 生产补录写操作 | 需审批 + 备份，不在 D01 范围 | `p0_01_schedule_identity_audit apply`（审批后） |
| 全量 unit 套件 | 已知 IO 挂起（不作门禁）⇒ 改用定向套件 | `backend/run_d01_tests.sh app/tests/unit/test_v14_d01_*.py` |
| CI 全量门禁与覆盖率 | 本包**未 push** | 合并后由 CI 跑（80% 门槛不变） |
