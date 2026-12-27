# R19 · 语义识别率与 Oracle/MySQL 两库实机腿 · Summary（V1.5.2 第三批）

- **日期**：2026-12-27
- **分支 / 提交**：`feat/v152-r19` @ `560978b5`（基线 `fe2fe77e`；worktree `.worktrees/v152-r19`）；归档随 `docs(r19)` 提交；**未 push、未开 PR、未合并、未动生产**
- **任务书**：`docs/1220/QA_Harness_V1.5.2_R12-R18/B线/R19_语义识别率与两库实机腿.md`
- **复用旧归档**：`Harness/changes/2026-12-27-v152-int-06/`（只引用/复跑，不改写旧证据）
- **迁移 / 开关 / 生产代码**：**无 / 无 / 无**（head `0233` 单头）

## 1. 结论（分离判断）

| 判断 | 结论 | 说明 |
|---|---|---|
| **可合并** | 是（本地分支，待负责人推送/评审） | 零生产代码/零迁移/零开关；新增 1 个独立脚本 + 既有 unit 文件 +15 节点；定向 **40 passed + 15 passed**；ruff / diff --check 通过 |
| **可联调** | 是（输入/输出契约已冻结） | `handover-r19.md`（协议 `v152-r19-semantic-accuracy-v1`）：确认语义集 CSV 字段、拒绝规则、退出码、两库复跑命令；**回执待收** |
| **可验收** | **部分** | C01/C03/C07/C08/C09 本单侧通过；C02/C04/C05/C06 **待验**（缺确认语义集 + 缺两库获准隔离实例）；**不以编译级/PG 单库/合成样例充当通过** |
| **可启用（生产）** | 否 | 未部署、未连生产、未签署；**缺两库与确认语义集不得签 C06 / G3 通过** |

## 2. 本轮真增量（`560978b5`）

1. **度量实现（此前不存在）**：新增 `backend/scripts/int06_semantic_accuracy.py`（398 行，`--semantic-set` / `--emit-csv`）：
   - 分母只计 `approved`、有批准人、有独立真值的唯一题；空集/未批准/仅候选意图不进分母；
   - 输出 `semantic-accuracy.csv`：分母、识别题数、正确数、错误题数、错误题清单（`mismatch`/`unrecognized`）、排除题（`candidate_only`/`unapproved`）、识别率、与 95% 差距（百分点）、结论；
   - 缺必需列/缺字段/重复题号/未知类别/未知状态/approved 缺批准人/O- 冲突 ⇒ 整表拒收（exit 2），不静默跳过；
   - 分母 `unknown` ⇒ `result=unknown`（exit 3），不算 0、不算通过。
2. **测试（TDD）**：先写 15 个失败测试（RED：ImportError），实现后 **40 passed**（原 25 + 新 15）；合成样例明确标注，不冒充真实语义集。
3. **确认语义集盘点**：仓库无确认语义集（A5 名册批准 0 且为 R17 O 清单）⇒ 空集；正式 `semantic-accuracy.csv` 分母/识别率/差距=`unknown`（exit 3）。
4. **两库实机腿探测**：Oracle 127.0.0.1:1521 未监听（DPY-6005 exit 1）；MySQL 仅 `qa-mysql-demo` 8.0.46 无 `int06*` 库 ⇒ 两腿 `待验`；Oracle 11g 不适用项单列；45 行记录表（PG 15 PASS 复用 / Oracle 15 待验 / MySQL 15 待验）。
5. **未改原 15 场景对照逻辑与 PG 参照**：integration `test_v15_int_06_crossdb_snapshot.py` 复跑 **15 passed**。

## 3. 验收结论（C01–C09 一行版；详见 `tasks.md` / `verification.md`）

- **C01 通过**：`baseline.md` 记录基线 `fe2fe77e`、分支/worktree、环境、复用清单、差异表；起始工作区干净。
- **C02 待验（空集→unknown）；排除规则单测通过**：确认语义集为空 ⇒ 不进分母、`unknown` 原样记录，不算 0/不算通过。
- **C03 通过（实现侧）**：分母只计已确认语义唯一题；公式与合成样例逐行可复算；缺字段/重复题号/未知类别拒收。
- **C04 待验**：Oracle 无获准隔离实例（DPY-6005 exit 1）；11g 不适用项单列；未造数。
- **C05 待验**：MySQL 无获准隔离实例（仅演示源无 `int06` 库）；缺 DSN/未知方言退出码 2；Δ-04 待实机复验。
- **C06 待验（阻塞）**：缺三库（Oracle/MySQL）+ 确认语义集空 ⇒ 分母/错误题/识别率 `unknown`；不以编译级/PG/合成样例签通过。
- **C07 通过（本单无两库资源可释放）**：未申请/创建临时账号/库/快照；回收前后核查无残留 owner 数据；原 15 场景与 PG 参照不变。
- **C08 通过（本包侧）**：新增独立脚本（不调用即零影响）或 `git revert 560978b5`；原对照与证据保留；交 A5 / R18。
- **C09 通过（交接范围）**：交付物齐全（六件套 + `semantic-accuracy.csv` + `dialect-execution-record.csv` + `resource-release.md` + `handover-r19.md` + `deliverables/**`）；未实测项单列并指定复跑人。

## 4. 交付物清单

| 文件 | 内容 |
|---|---|
| `baseline.md` | 基线 / 环境 / 复用 / C01–C09 差异表 / 明确不做 |
| `design.md` | 语义集输入契约、度量公式、拒收规则、退出码、输出 CSV、脚本结构、TDD 策略、两库与 11g |
| `tasks.md` | T01–T08 状态 + C01–C09 矩阵 + 测试节点变化（交 B5） |
| `verification.md` | 实测命令/退出码、语义集盘点、两库探测、C01–C09 结论 |
| `rollback.md` | 可回退清单、回退步骤、移交、不可逆项 |
| `summary.md` | 本文件 |
| `semantic-accuracy.csv` | **正式输出（真实输入=空）**：分母/识别题数/错误题/识别率/95% 差距/结论 = `unknown` |
| `dialect-execution-record.csv` | 45 行（3 方言 × 15 场景）：PG 15 PASS（复用）/ Oracle 15 待验 / MySQL 15 待验 |
| `resource-release.md` | T07 资源释放前后核查与两库复跑回收步骤 |
| `oracle-11g-not-applicable.md` | Oracle 11g 不适用项单列与裁定责任人 |
| `handover-r19.md` | 交 A5 / R18 / B5 / DBA 的契约与复跑命令（协议 `v152-r19-semantic-accuracy-v1`） |
| `deliverables/` | `semantic-accuracy-help.txt`、`oracle-connect-failure.txt`、`mysql-demo-probe.txt`、`semantic-accuracy-empty-inventory.log`、`semantic-set-empty-inventory.csv`、`synthetic/**` |

## 5. 剩余阻塞 / 待验与复跑条件

| # | 事项 | 责任方 | 复跑 / 关闭条件 |
|---|---|---|---|
| 1 | **确认语义集**（C02/C06） | A5 / 业务负责人 | 按 `handover-r19.md` §2 交付 CSV（独立题号 `S-xx`、确认意图/语义类别、独立真值、批准人、批准状态）后运行 `.venv/bin/python scripts/int06_semantic_accuracy.py --semantic-set <csv> --emit-csv <path>`；取得 `pass/fail` 与逐题错误清单，重算分母/识别率/95% 差距 |
| 2 | **Oracle 获准隔离实例**（C04/C06/G3） | DBA / 业务负责人 | 提供隔离实例 + 只读/装载账号 + `INT06`/`INT06_OTHER` owner；按 `handover-r19.md` §3.2 跑 15 场景并逐项对齐 PG 参照；回收按 `resource-release.md` §3 |
| 3 | **MySQL 获准隔离实例**（C05/C06/G3） | DBA / 业务负责人 | 提供隔离实例 + 只读/装载账号 + `int06`/`int06_other` 库（不得用演示源）；验证 Δ-04 提交修复（装载后读回 15 行）+ Δ-03 DSN 解析 |
| 4 | **Oracle 11g 是否支持**（C04 单列） | 发布负责人 | 裁定是否需支持 11g；若需要则另开 `ROWNUM` 分页分支并补 11g 实机对照 |
| 5 | **C06 / G3 综合判定** | A5 + D（R18） | 上列 1+2+3 齐全后合并结论；缺任一项维持待验，不得代签 |
| 6 | **测试节点基线变化** | B5 | 既有 unit 文件 25 → 40（+15，无新文件/无新分片）；冻结候选时按实际重算 |
| 7 | **跨包回执** | 接收方（A5 / R18 / B5 / DBA） | 收到成功/拒绝回执后回填本文件 §6 |

**缺件单列（不降级验收标准）**：①缺确认语义集（A5 / 业务负责人）；②缺两库获准隔离实例与账号/owner（DBA / 业务负责人）；③缺 Oracle 11g 适用性裁定（发布负责人）。

## 6. 下游接收人与回执

| 接收方 | 交付物 | 回执状态 |
|---|---|---|
| **A5 / 业务负责人** | `handover-r19.md` §2 语义集契约、`semantic-accuracy.csv`、`deliverables/synthetic/**` | 已交，**待回执** |
| **R18 / D（G3）** | `dialect-execution-record.csv`（PG 15 PASS 复用 / 两库 30 行待验）、`summary.md` §3（C06 待验）、`oracle-11g-not-applicable.md` | 已交，**待回执** |
| **B5（CI 基线）** | `tasks.md` §3（既有 unit 25 → 40，+15；无新增测试文件） | 已登记，**待重算** |
| **DBA / 发布负责人** | `resource-release.md` §3 复跑/回收条件、`oracle-11g-not-applicable.md` | 已交，**待回执** |
