# R19 · 回退与移交（R19.T08 / C08）

- **日期**：2026-12-27
- **代码提交**：`560978b5`（基线 `fe2fe77e`；分支 `feat/v152-r19`）
- **生产回退面**：**无**（零生产代码改动、零迁移、零新增开关、零路由/配置/数据变更）
- **原 15 场景与 PG 参照**：**未改**（`backend/scripts/int06_crossdb_drill.py`、`backend/app/tests/int06/**`、`pg-reference-digests.json` 均未修改；回归 15 passed）

## 1. 本包改动的可回退清单

| 类别 | 文件 | 回退动作 | 风险 / 影响 |
|---|---|---|---|
| 度量脚本（新增工具） | `backend/scripts/int06_semantic_accuracy.py` | `git revert 560978b5`；或**直接停用**（不调用该脚本即零影响；无任何生产/测试依赖它） | 低：回退后失去语义识别率度量实现 ⇒ C03 回到缺实现，但 15 场景对照不受影响 |
| 单元测试（追加） | `backend/app/tests/unit/test_v15_int_06_dialect_equivalence.py`（25 → 40 节点，+15） | 同上 | 低：回退后 15 个语义度量节点消失；原 25 节点保留 |
| 归档 / 证据（新增） | `Harness/changes/2026-12-27-v152-r19/**` | 保留或删除归档目录；**建议保留历史证据并标注回退状态** | 无生产影响 |
| 迁移 | — | **无迁移**（head 仍 `0233` 单头） | 无 |
| 开关 | — | **无新增开关** | 无 |
| 生产数据 / schema | — | **未触碰** | 无 |

## 2. 停止与回退步骤（如度量口径需撤回或修正）

| 步 | 动作 | 判据 |
|---|---|---|
| 1 | 停止把 `semantic-accuracy.csv` 用作 C06 证据；在归档标注该输出被撤回/待修正 | 不再引用旧结论 |
| 2 | 不调用 `int06_semantic_accuracy.py`（或 `git revert 560978b5` 回退脚本与 15 个新单测） | 原 25 + 15 节点测试按回退后基线运行 |
| 3 | 复核原 15 场景对照与 PG 参照未被影响：`pytest -q app/tests/integration/test_v15_int_06_crossdb_snapshot.py` | 15 passed；`pg-reference-digests.json` 与 `backend/app/tests/int06/scenarios.py` 摘要逐项一致 |
| 4 | 保留历史证据（含 `deliverables/oracle-connect-failure.txt`、`mysql-demo-probe.txt`、`deliverables/synthetic/**`）；不得删除他包历史 | 归档仍可审计 |

## 3. 迁移 / 移交

- **语义集输入契约**（`design.md` §2）与**输出契约**（§4）交 **A5 / 业务负责人**：确认语义集到位后按 `handover-r19.md` 复跑真实度量；
- **G3「三库」证据**交 **R18 / D**：PG 15 行 PASS 复用 + Oracle/MySQL 30 行待验（缺获准隔离实例）；C06 维持待验，**不得签通过**；
- **两库复跑**交 **DBA / 业务负责人**（供实例与账号）+ **B3**（复跑回填 `dialect-execution-record.csv` 与 `semantic-accuracy.csv`）；
- **测试节点变化**交 **B5**：既有 unit 文件 25 → 40（+15），未新增测试文件、不改分片。

## 4. 不可回退 / 不可逆项

| 项 | 说明 |
|---|---|
| 归档证据 | 历史证据不篡改；回退代码后归档保留并标注 |
| 生产 | **本包未触碰**：无生产 schema/迁移/开关/数据变更 ⇒ 无生产回退面 |
| 两库临时资源 | **本轮未创建**任何两库账号/库/schema ⇒ 无可回退资源（见 `resource-release.md`） |
