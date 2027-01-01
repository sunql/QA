# Q4-B06 → A06 / D08　原始评分与 G3 判定依据

日期：2027-01-01 ｜ 执行 HEAD `f004db42`（K 候选 `e3255fdb`，INT-06 相关零差异）
任务：`Q4-B06 三库45例与300题正式语义验收`（授权实测）
用户裁定：**只对 PG 腿出正式成绩（15/45）；Oracle/MySQL 与 300 题如实记 BLOCKED / unknown；不得用 PG 替代、不得 mock、不得代签**

---

## 1　原始评分（分开统计，不合并）

### 1.1　三库 45 例（3 库 × 15 场景）

| 库 | 已执行 / 总例 | 通过 | 状态 | 退出码 | 依据 |
|---|---:|---:|---|---|---|
| **PostgreSQL** | 15 / 15 | **15** | **通过（正式）** | **0** | 隔离库 `qa_metadata_test_q4b06`（PG 16.14，alembic 0235）；`--load` 装载快照 18/9/1/1 后 15 场景 digest 与 `pg-reference-digests.json` **逐项相等**（`场景数：15；与参照不一致：0`） |
| **Oracle** | 0 / 15 | 0 | **BLOCKED / not_executed** | 未运行（dry-run 0） | 无获准隔离实例；无只读/装载账号；无 `INT06`/`INT06_OTHER` owner；11g 未裁定；THBI 为生产业务库且 DBA 角色 |
| **MySQL** | 0 / 15 | 0 | **BLOCKED / not_executed** | 未运行（dry-run 0） | 无获准隔离实例；无 `int06`/`int06_other` 库；只读账号无 CREATE/DROP 装载权；demo 口令未交付且不得替代 |
| **合计** | **15 / 45** | **15** | 其余 30 例阻断 | — | 不得以 PG 结果替代 Oracle/MySQL |

逐条证据：
- 45 行记录：`deliverables/dialect-execution-record-b06.csv`（15 PG + 15 Oracle 占位 + 15 MySQL 占位）
- 逐条证据表：`deliverables/b06-acceptance-evidence.csv`（三库 45 行 + 300 题 9 行 = 54 行）
- PG `--emit-csv` 原始输出：`deliverables/int06-pg-run.csv`（15 行 `status=match`）

### 1.2　300 题语义识别率

| 指标 | 值 | 判定 |
|---|---|---|
| 分母 `denominator` | **unknown**（唯一题数 0） | 空集 |
| 识别题数 `recognized` | unknown | — |
| 正确数 `correct` | unknown | — |
| 错误数 `errorCount` | unknown | — |
| 识别率 `accuracy` / `accuracyPercent` | unknown | — |
| 与 95% 差距 `gapTo95pp` | unknown | — |
| 结论 `result` | **unknown** | **不得算 0，不得算通过** |
| 退出码 | **3** | — |

依据：`deliverables/semantic-accuracy-300-unknown.csv`（脚本原始输出 9 行 summary）+ `evidence/03`。
缺口：**A5 / 业务负责人确认并冻结的 300 题批准语义集**（`A-07` / `B4/B05-300`）；
仓内仅有 R19 空清单（0 行）与 synthetic 合成样例（4 行，不冒充、不进入分母）。

### 1.3　语义 ≥95% 门槛

无 300 题分母 ⇒ **不可判**（既不能判通过，也不能判失败）。

### 1.4　模型计量与工具停用恢复（G3 子项，与 A03 交叉）

| 子项 | 现状 | 判定 |
|---|---|---|
| 计量记录点 | A03：37 条 LLM 调用路径均存在落库记录点；L4 失败轮 Token 漏记已修复（`_addFailedRoundUsage`，含测试，已在 K 候选树内） | 设施存在；本包只读核对代码与 5433 登记现状 |
| 模型端点获准 | 4 个 active 端点（deepseek-chat / Qwen3.8-27B-4bit / MiniMax-M3 / Qwen4-35B-A3B-4bit）**均无获准登记**；3/4 零单价；`MiniMax-M3` 不在受控白名单 | **待验（A03 U-1/U-2）** |
| 计量口径 | 四套 `cost_source` 口径（session 小写 / 编排大写 / wiki 无列 / modeling·discovery 表外） | **待验（A03 U-8）** |
| 本期计量样本 | 300 题未执行 ⇒ **无本期 300 题 LLM 调用计量样本** | **不可判** |
| 工具停用 | `agent_tool_config` 17 行（13 enabled / 4 disabled：`wiki_search`、`wiki_read`、`rule_evaluate`、`coverage_status`）；停用写时 `invalidate` + 执行前 `reload_one(populate_existing=True)` ⇒ 跨进程立即生效、fail-closed（409 / `AGENT_UNAVAILABLE`） | A03 代码级核对通过 |
| 工具恢复 | 无内置回滚；恢复 = 再 PUT `enabled=true`（version 递增）；`data_object` 改动重启被 seed 覆盖 | 引用 A03 |
| 工具停用跨进程运行时实测（A03 W-7） | **未做**（需改配置数据，本包授权面不含；责任 B06/D08） | **待验** |

---

## 2　G3 判定

**G3 本包结论：不可判（不得签通过）。**

| 子项 | 结论 |
|---|---|
| 三库各 15 例 | **未通过**（仅 PG 15/45；Oracle 0/15、MySQL 0/15 `not_executed`） |
| 300 题语义识别率 | **不可判**（unknown；exit 3） |
| 语义 ≥95% | **不可判**（无分母） |
| 模型计量 | **不可签通过**（端点未获准、零单价、词表未统一、无本期样本） |
| 工具停用恢复 | **待验**（代码级通过；跨进程运行时实测未做） |

⇒ **G3 不可判**（依据：三库仅 15/45，300 题 unknown，模型计量与工具停用恢复存在未闭合项）。

---

## 3　闭口条件（谁能解 / 需要什么）

| # | 缺口 | 责任角色 | 补验条件 |
|---|---|---|---|
| 1 | Oracle 15 例 | DBA + 发布负责人 + 安全/业务负责人 | 获准隔离实例 + 只读/装载账号 + `INT06`/`INT06_OTHER` owner（+ 11g 裁定）；实跑 exit 0 且 15 行 match |
| 2 | MySQL 15 例 | DBA + 安全负责人 | 获准隔离实例 + `int06`/`int06_other` 库 + 可 CREATE/DROP 装载账号；实跑 exit 0 且 15 行 match |
| 3 | 300 题语义集 | A5 + 业务负责人 | 提供并冻结 300 题批准语义集；重跑 `semantic_accuracy.py`，`denominator` 非 unknown 且 `result=pass`（≥95%） |
| 4 | PG 正式参照源书面确认（B4/B05-PG） | 业务负责人 + 发布负责人 | 书面确认参照口径（本次按用户裁定以隔离库 + INT-06 参照摘要出 PG 腿正式成绩） |
| 5 | 模型端点获准 / 零单价 / 词表 | 环境方 + A 线 + 模型成本责任方 | 获准登记位与批文；补齐单价；统一 `cost_source` |
| 6 | 工具停用跨进程运行时实测（A03 W-7） | B06 / D08 | 获准环境停用+恢复实测（旧会话/缓存不可绕过；409/`AGENT_UNAVAILABLE`；恢复后可用） |

---

## 4　证据索引

| 证据 | 路径 |
|---|---|
| 环境基线（git / 版本 / 参照 sha256） | `…/2027-01-01-q4-b06-three-db-semantic-acceptance/evidence/01-env-baseline.log` |
| PG 腿实跑（命令/输出/exit 0） | `…/evidence/02-pg-leg-run.log` |
| 300 题空集（exit 3 / unknown） | `…/evidence/03-semantic-300-unknown.log` |
| Oracle/MySQL BLOCKED（探针/dry-run/负例/缺口） | `…/evidence/04-oracle-mysql-blocked.log` |
| A03 模型/工具停用恢复交叉 | `…/evidence/05-a03-model-tool-crosscheck.log` |
| 运行后状态与 5433 零写入 | `…/evidence/06-post-run-state.log` |
| 负面用例（exit 2） | `…/evidence/07-negative-cases.log` |
| 45 行记录 / 54 行证据表 / 原始 CSV | `…/deliverables/dialect-execution-record-b06.csv`、`b06-acceptance-evidence.csv`、`int06-pg-run.csv`、`semantic-accuracy-300-unknown.csv` |
| 运行清单（版本/退出码/sha256） | `…/deliverables/b06-run-manifest.json` |

---

## 5　签署边界

本件为 **Q4-B06 原始评分与判定依据**，不代签任何关口（G1–G5）。G3 由 A06（语义/质量）与 D08（联合验收）依据本件与各自复核作出正式裁决。
