# Q4-B06 · design ｜ 验收设计与统计口径

日期：2027-01-01 ｜ 性质：授权实测 ｜ 用户裁定：只对 PG 腿出正式成绩；Oracle/MySQL BLOCKED；300 题 unknown

---

## 1　验收对象与判据（原 R19 / G3 口径）

| 口径 | 目标阈值 | 本包输入 | 判据 |
|---|---|---|---|
| 三库 45 例（3 库 × 15 场景） | 三库各 15 例、与 PG 参照摘要逐项相等 | PG 腿：隔离库实跑；Oracle/MySQL：无获准实例 | `int06_crossdb_drill.py` exit 0 且 15 行 `status=match`（逐场景 digest 相等） |
| 300 题语义识别率 | ≥ 95% | 需 A5 / 业务负责人确认并冻结的批准语义集 | `int06_semantic_accuracy.py`：`denominator` 非 unknown 且 `result=pass` 才算达标 |
| 权限零泄漏 / 读写边界 | 无越权 | 隔离库专用账号；未触生产 | 只读边界核对（本包不改权限数据；引用 B03/B05） |
| 模型计量 / 工具停用恢复 | G3 子项 | A03 证据 + 5433 只读核对 | 与 A03 逐项交叉，未做跨进程运行时实测的记待验 |

**45 例与 300 题分开统计**：不得合并为一个「语义准确率」。

---

## 2　PG 腿正式验收设计

1. **隔离环境**：使用本包专用隔离库 `localhost:5434/qa_metadata_test_q4b06`（alembic 0235，public 187 表）。
   运行器 `tools/run_pg_leg.py` 内置守卫：host ∈ {localhost, 127.0.0.1}、port == **5434**、
   dbname == **`qa_metadata_test_q4b06`**，否则拒绝执行（防止误连共享 5433）。
2. **DSN 来源**：从 `backend/.env` 的 `DATABASE_URL` 读取（scheme `postgresql+asyncpg` → `postgresql`）；
   实际口令只在进程内使用，**不打印、不落盘**；日志中一律 `qa_user:<redacted>`。
3. **执行命令**（脱敏展示）：
   ```bash
   cd backend
   .venv/bin/python scripts/int06_crossdb_drill.py --dialect postgresql \
     --dsn 'postgresql://qa_user:<redacted>@localhost:5434/qa_metadata_test_q4b06' \
     --load \
     --emit-csv ../Harness/changes/2027-01-01-q4-b06-three-db-semantic-acceptance/deliverables/int06-pg-run.csv \
     --compare ../Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json
   ```
4. **装载闸**：`--load` 会 DROP 同名表并装载方言中立快照；装载后脚本核对四张表行数
   （`int06.dwd_purchase_order_dtl=18`、`int06.dwd_goods_receipt_dtl=9`、
   `int06_other.*=1+1`），缺/多行立即失败。
5. **比对**：15 个场景的归一化摘要 digest 与 `pg-reference-digests.json` 逐项比对；
   任一不等记 `mismatch` 并 exit 1。
6. **产物**：`deliverables/int06-pg-run.csv`（`--emit-csv` 原始 15 行）。
   另由 `tools/build_acceptance_records.py` 生成：
   - `deliverables/dialect-execution-record-b06.csv`（45 行，与 R19 同列：15 PG 正式 + 15 Oracle 占位 + 15 MySQL 占位）
   - `deliverables/b06-acceptance-evidence.csv`（54 行：45 三库 + 9 行 300 题 summary）
7. **失败即不产出正式成绩**：exit 非 0、CSV 缺失、行数 ≠ 15、任一 `status != match` ⇒ 拒绝写入
   「PASS」（`build_acceptance_records.py` 在 PG 未全 match 时直接退出，不生成记录）。

---

## 3　Oracle / MySQL：BLOCKED / not_executed 设计

### 3.1 为什么不能执行

| 库 | 已登记候选实例 | 阻断点 | 授权状态 |
|---|---|---|---|
| **Oracle** | `THBI@192.168.205.70:1521/X3V71ORA`（19c，生产业务库，**DBA 角色**）；`LQ-Supply@10.179.1.81:1522`（服务层超时） | ① 非获准隔离实例（生产业务库）；② 无只读/装载账号；③ 无 `INT06` / `INT06_OTHER` owner；④ Oracle 11g 适用性未裁定 | **未获准**（`B4/B05-ORA`，硬阻断） |
| **MySQL** | `mdm_sync@10.10.101.55:3306/srm_company_taihong`（8.0.34，生产业务库，账号实测只读）；`qa_readonly@127.0.0.1:3306/wms_demo`（8.0.46，**口令未交付**，且 demo 不得代替） | ① 非获准隔离实例；② 无 `int06` / `int06_other` 库；③ 只读账号无 CREATE/DROP ⇒ `--load` 物理不可行 | **未获准**（`B4/B05-MYSQL`，硬阻断） |

> 本包**没有**连接或查询任何 Oracle/MySQL 实例；仅做无认证 TCP 端口探针与本地 `--dry-run`（编译级）。
> 另以本机 `127.0.0.1:1521`（无实例）做不可达负例：exit 1 且**不产出 CSV**。

### 3.2 记录方式

- 45 行记录中 Oracle/MySQL 各 15 行：`executed=no`、`executionStatus=not_executed`、
  `rowCount/digest/observed` 留空、`expectedDigest/expected` 保留参照、`conclusion=BLOCKED / not_executed`、
  `notExecutedReason` 写明缺口。
- 逐条证据表中 `status=blocked_not_executed`、`exitCode` 留空（**未运行，不是 0 也不是 1**）。
- 责任角色与补验条件写入 `evidence/04` 与 `verification.md`。

### 3.3 补验条件（统一）

获准隔离实例 + 只读/装载账号 + 预建库/owner（Oracle：`INT06`/`INT06_OTHER`；MySQL：`int06`/`int06_other`）到位后，执行同一脚本
（`--dialect oracle|mysql --load --emit-csv ... --compare pg-reference-digests.json`），
要求 **exit 0 且 15 行 `status=match`**，并由 DBA/安全负责人出具授权记录。

---

## 4　300 题语义验收设计

- 输入：A5 / 业务负责人提供的批准语义集 CSV（`questionId,confirmedIntent,independentTruth,approvedBy,approvalStatus[,candidateIntent]`）。
- 现状：**全仓无 300 题批准语义集**；仅有两份含 `questionId` 表头的 CSV：
  1. `Harness/changes/2026-12-27-v152-r19/deliverables/semantic-set-empty-inventory.csv`——**空清单（数据 0 行，唯一题数 0）**
  2. `Harness/changes/2026-12-27-v152-r19/deliverables/synthetic/synthetic-semantic-set.csv`——**合成样例（4 行，批准人 `synthetic-*`）**，不冒充正式集
- 正式实跑：以空清单作为输入（脚本不生成语义集）→ **exit 3，9 行 summary 全 `unknown`**（`denominator/recognized/correct/errorCount/accuracy/accuracyPercent/gapTo95pp/result=unknown`，仅 `targetPercent=95.00%`）。
- 负例：语义集路径缺失 → **exit 2**；synthetic 样例仅作反例说明（4 行 / 50% / fail），**不进入正式分母**。
- 记录：`deliverables/semantic-accuracy-300-unknown.csv`（脚本原始输出）+ 统一证据表 9 行 `status=unknown, exitCode=3`。
- **口径红线**：`unknown` 不得写 0、不得算通过；300 题侧无分子/分母可报。

---

## 5　与 A03 的模型/工具停用恢复交叉核对

| 项 | A03 结论（引用） | 本包动作/核对 | 状态 |
|---|---|---|---|
| 计量记录点 | 37 条 LLM 调用路径均有落库记录点；L4 失败轮 Token 漏记已在候选代码修复（`_addFailedRoundUsage`，含测试） | 代码只读核对：候选树含该函数与测试文件；与 K 候选零差异 | 引用 + 核对通过 |
| 计量口径 | 四套 `cost_source` 口径；3/4 active 模型单价为 0；`MiniMax-M3` 不在受控白名单 | 5433 只读核对：`llm_config` 7 行 / 4 active，其中 3 个零单价（证实） | 未闭合（A03 U-2/U-8） |
| 模型端点获准 | 4 个 active 端点均无获准登记（无 approver 字段/无 `model_approval` 表） | 引用；本包 300 题为 unknown ⇒ **本期无 300 题计量样本** | 待验（A03 U-1） |
| 工具停用 | `agent_tool_config` 17 行（13 enabled / 4 disabled：`wiki_search`、`wiki_read`、`rule_evaluate`、`coverage_status`）；停用写时 `invalidate` + 执行前 `reload_one(populate_existing=True)` ⇒ 跨进程立即生效、fail-closed（409 `tool_unbound_or_disabled` / 编排 `AGENT_UNAVAILABLE`） | 代码只读核对命中实现点；5433 只读核对 17/13/4 与 4 个 disabled 名称一致 | 引用 + 核对通过 |
| 工具恢复 | 无内置版本回滚；恢复 = 再 PUT `enabled=true`（version 递增）；`data_object` 改动重启被 seed 覆盖 | 引用 A03 结论；本包未执行停用/恢复操作（不改配置数据） | 待验：A03 W-7 跨进程运行时实测未做（责任 B06/D08；本包授权面不含改配置） |

---

## 6　G3 判定口径（交 A06、D08）

G3 原口径（`05_验收规则与证据模板.md`）：300 题、三库各 15、语义 ≥95%、模型计量及工具停用恢复。

| G3 子项 | 分子 | 分母 | 状态 | 判定 |
|---|---:|---:|---|---|
| 三库 45 例 | **15**（仅 PG 腿 15/15 match） | **45**（PG 15 + Oracle 15 + MySQL 15） | PG 通过；Oracle/MySQL `not_executed` | **未通过 / 不可判**（缺 30 例：Oracle 15 + MySQL 15 阻断） |
| 300 题语义识别率 | unknown | unknown（唯一题数 0） | 空集，exit 3 | **不可判**（不得算 0 或通过） |
| 语义 ≥95% | — | — | 无 300 题分母 | **不可判** |
| 模型计量 | — | — | A03 基础设施已核对/1 缺陷已修；但 4 个 active 端点未获准、3/4 零单价、4 套词表；本包无 300 题计量样本 | **不可签通过**（待验） |
| 工具停用恢复 | — | — | 代码级 fail-closed 已由 A03 核对；跨进程运行时实测未做（W-7） | **待验** |

**本包 G3 结论：不可判（不得签通过）。** 依据：三库 45 例仅 15/45；300 题 unknown；模型计量与工具停用恢复存在未闭合项。

---

## 7　防伪 / 防假绿约束

1. 不以 PG 结果替代 Oracle / MySQL；
2. 不以 `--dry-run` 编译级替代运行通过；
3. 不把 exit 3/unknown 写成 0 分或通过；
4. 不把空清单或 synthetic 样例当 300 题批准集；
5. 不以「准备完成」当「正式成绩」；
6. 只用退出码 + 产物存在性 + 逐行内容三重判读（不可达 exit 1 无 CSV；空集 exit 3 有 CSV 但全 unknown）。

---

## 8　产物地图

| 路径 | 内容 |
|---|---|
| `tools/run_pg_leg.py` | PG 腿运行器（隔离库守卫 + 脱敏 DSN + 调用 drill） |
| `tools/build_acceptance_records.py` | 生成 45 行记录与 54 行逐条证据 CSV |
| `deliverables/int06-pg-run.csv` | PG 腿 `--emit-csv` 原始输出（15 行全 match） |
| `deliverables/semantic-accuracy-300-unknown.csv` | 300 题空集实跑原始输出（9 行 summary 全 unknown） |
| `deliverables/dialect-execution-record-b06.csv` | 45 行（15 PG + 15 Oracle 占位 + 15 MySQL 占位） |
| `deliverables/b06-acceptance-evidence.csv` | 逐条证据表（45 + 9 = 54 行） |
| `deliverables/handoff-a06-d08-g3-judgment.md` | 交 A06 / D08 的原始评分与 G3 判定依据 |
| `deliverables/b06-run-manifest.json` | 环境/版本/退出码/摘要/文件 sha256 清单 |
| `evidence/01`–`07` | 环境基线、PG 实跑、300 题、Oracle/MySQL 阻断、A03 交叉、运行后状态、负面用例 |
| `logs/commands.log` | 命令与退出码清单 |
