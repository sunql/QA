# R19 · 语义识别率与 Oracle/MySQL 两库实机腿 · Tasks（T01～T08 / C01–C09）

- **代码提交**：`560978b5`（基线 `fe2fe77e`；分支 `feat/v152-r19`）；归档 `docs(r19)` 提交
- **迁移**：无（head `0233` 单头）；**开关**：零新增 / 零修改；**生产代码**：零改动
- 证据详见 `verification.md`、`semantic-accuracy.csv`、`dialect-execution-record.csv`、`resource-release.md`

## 1. 分步实施清单

| 任务 | 状态 | 内容与证据 |
|---|---|---|
| R19.T01 固定基线 | **通过** | `baseline.md`：基线 `fe2fe77e`、分支/worktree、环境、复用证据、差异表（C01–C09 处置）、旧归档引用、迁移 head `0233`、起始工作区干净 |
| R19.T02 盘点确认语义集 | **待验（外部阻塞）** | 仓库内无 A5 / 业务负责人提供的确认语义集；A5 `approved-roster.csv` 为 R17 O 清单且批准 0（40 题 `candidate`）⇒ 确认语义集 = **空**；空集不进分母、`unknown` 原样记录（正式 `semantic-accuracy.csv` 分母/识别率/差距=`unknown`，exit 3）；盘点记录见 `verification.md` §2。供应人：A5 / 业务负责人 |
| R19.T03 补度量实现 | **通过（实现侧）** | 新增 `backend/scripts/int06_semantic_accuracy.py`（`--semantic-set` / `--emit-csv`；输出分母、识别题数、错误题清单、识别率、95% 差距）；先写失败测试（RED：ImportError）再实现，既有 unit 文件 25→**40** 节点；拒收缺列/缺字段/重复题号/未知类别/未知状态/approved 缺批准人/O- 冲突；不改 15 场景对照逻辑 |
| R19.T04 Oracle 实机腿 | **待验（外部阻塞）** | 实测探测 `127.0.0.1:1521` 未监听，`DPY-6005 Connection refused`，exit 1，无 CSV（`deliverables/oracle-connect-failure.txt`）；`dialect-execution-record.csv` Oracle 15 行 `待验`；Oracle 11g 不适用项单列 `oracle-11g-not-applicable.md`；缺实例不造数 |
| R19.T05 MySQL 实机腿 | **待验（外部阻塞）** | 实测 `3306` 仅 `qa-mysql-demo` MySQL 8.0.46，可见库无 `int06`/`int06_other`（`deliverables/mysql-demo-probe.txt`），非获准隔离实例 ⇒ 不执行 `--load`；MySQL 15 行 `待验`；缺 DSN/未知方言退出码 2 沿用原脚本并单测覆盖；Δ-04 提交修复待实机复验 |
| R19.T06 综合判定 C06 | **待验（阻塞）** | 三项合并条件：三库齐全（缺 Oracle/MySQL）+ 确认语义集（空）+ 度量输出（实现就绪但输入空 ⇒ 全 `unknown`）⇒ **C06 待验**；未以编译级/PG 单库/合成样例充当通过 |
| R19.T07 资源释放 | **通过（本单无两库资源可释放）** | 未申请/未创建任何 Oracle/MySQL 临时账号、临时库、本地快照；回收前后核查：1521 无监听、MySQL 演示库无 `int06*`、PG 测试库仅 `public` 无 `int06` schema 残留、无 `/tmp` 产物；见 `resource-release.md` |
| R19.T08 回退与移交 | **通过（本包侧）** | 新增独立脚本，可停用（不调用即零影响）或 `git revert 560978b5`；原 15 场景对照与 PG 参照未改（integration 15 passed）；`rollback.md`；移交 A5 / R18，见 `handover-r19.md` |

## 2. 验收矩阵（C01–C09 逐行）

| 编号 | 检查项 | 结论 | 证据（节点 / 文件） |
|---|---|---|---|
| R19.C01 | 基线 | **通过** | `baseline.md`（实际 SHA `fe2fe77e`、分支 `feat/v152-r19`、worktree、环境注册、复用清单、C01–C09 差异表）；`git status --short` 起始干净 |
| R19.C02 | 盘点语义集 | **待验（空集 → unknown，不计 0/通过）**；工具侧排除规则已测 | 盘点记录 `verification.md` §2；单测 `test_v15_int_06_dialect_equivalence.py::test_semantic_accuracy_empty_set_is_unknown_not_zero`、`::test_semantic_accuracy_excludes_unapproved_and_candidate_only`、`::test_semantic_accuracy_candidate_only_excluded_even_if_approved`、`::test_semantic_accuracy_all_excluded_is_unknown`；正式 `semantic-accuracy.csv`（全 `unknown`，exit 3） |
| R19.C03 | 补度量实现 | **通过（实现侧）** | 脚本 `backend/scripts/int06_semantic_accuracy.py`；单测：`::test_semantic_accuracy_excludes_unapproved_and_candidate_only`、`::test_semantic_accuracy_pass_threshold_and_formula_recomputable`、`::test_semantic_accuracy_unrecognized_counts_as_error`、`::test_semantic_accuracy_rejects_missing_required_column`、`::test_semantic_accuracy_rejects_missing_field_value`、`::test_semantic_accuracy_rejects_duplicate_question_id`、`::test_semantic_accuracy_rejects_unknown_category`、`::test_semantic_accuracy_rejects_unknown_approval_status`、`::test_semantic_accuracy_rejects_approved_without_approver`、`::test_semantic_accuracy_rejects_r17_namespace_collision`、`::test_semantic_accuracy_missing_file_is_config_error`、`::test_semantic_accuracy_requires_semantic_set_argument`；合成样例逐行可复算 `deliverables/synthetic/synthetic-semantic-{set,accuracy}.csv` |
| R19.C04 | Oracle 实机腿 | **待验（缺获准隔离实例）** | `deliverables/oracle-connect-failure.txt`（DPY-6005，exit 1，无 CSV）；`dialect-execution-record.csv` Oracle 15 行 `待验`；`oracle-11g-not-applicable.md`（11g 无 OFFSET/FETCH，单列）；未造数 |
| R19.C05 | MySQL 实机腿 | **待验（缺获准隔离实例）** | `deliverables/mysql-demo-probe.txt`（仅演示源 8.0.46，无 `int06` 库）；`dialect-execution-record.csv` MySQL 15 行 `待验`；缺 DSN/未知方言退出码 2：`unit::test_drill_requires_dsn_for_run_mode`、`::test_drill_rejects_unknown_env_dialect`；Δ-04 待实例复验 |
| R19.C06 | 综合判定 C06 | **待验（阻塞）** | 缺 Oracle/MySQL 实例 + 确认语义集为空 ⇒ 分母/识别率/错误题 `unknown`；正式 `semantic-accuracy.csv` `result=unknown`（exit 3）；未以编译级/PG/合成样例签通过 |
| R19.C07 | 资源释放 | **通过（本单未占有两库资源）** | `resource-release.md`：前后核查端口/演示库/测试库 schema；无临时账号/库/快照残留；原 15 场景与 PG 参照不变（`integration test_v15_int_06_crossdb_snapshot.py` 15 passed） |
| R19.C08 | 回退 | **通过（本包侧）** | `rollback.md`：关闭/停用新脚本或 `git revert 560978b5`；原 15 场景对照与 PG 参照未改；保留证据；交 A5 / R18 |
| R19.C09 | 交接 | **通过（交接范围）**；未实测项单列 | 六件套 + `semantic-accuracy.csv` + `dialect-execution-record.csv` + `resource-release.md` + `handover-r19.md` + `deliverables/**`；未实测项（两库实机 + 真实语义集）在 `summary.md` §5 单列并指定复跑人 |

## 3. 新增 / 修改测试节点（交 B5）

**未新增测试文件**（不触发 CI 分片重算）；修改既有文件：

| 文件 | 变化 | 新增节点 |
|---|---|---|
| `backend/app/tests/unit/test_v15_int_06_dialect_equivalence.py` | 25 → **40** 节点（+15） | `test_semantic_accuracy_requires_semantic_set_argument`、`test_semantic_accuracy_empty_set_is_unknown_not_zero`、`test_semantic_accuracy_excludes_unapproved_and_candidate_only`、`test_semantic_accuracy_candidate_only_excluded_even_if_approved`、`test_semantic_accuracy_unrecognized_counts_as_error`、`test_semantic_accuracy_pass_threshold_and_formula_recomputable`、`test_semantic_accuracy_all_excluded_is_unknown`、`test_semantic_accuracy_rejects_missing_required_column`、`test_semantic_accuracy_rejects_missing_field_value`、`test_semantic_accuracy_rejects_duplicate_question_id`、`test_semantic_accuracy_rejects_unknown_category`、`test_semantic_accuracy_rejects_unknown_approval_status`、`test_semantic_accuracy_rejects_approved_without_approver`、`test_semantic_accuracy_rejects_r17_namespace_collision`、`test_semantic_accuracy_missing_file_is_config_error` |
| `backend/scripts/int06_semantic_accuracy.py` | 新增脚本（非测试） | `loadSemanticSet` / `evaluateSemanticSet` / `writeAccuracyCsv` / `main` |

> 既有 unit 文件节点数 25 → 40 会使后端 job 汇总计数变化，交 B5 冻结候选时按实际重算；本包不调分片、不改覆盖率、未改 `baseline.csv`。
