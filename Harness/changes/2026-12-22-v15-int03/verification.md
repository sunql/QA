# INT-03 · V1.5 验收证据（真实模型融合与评测收口）

> **状态**：见 `summary.md` §1。本文件只登记**真实执行**的命令、退出码与实际结果；
> 未跑 / 跳过 / 依赖不齐的项**单列**，不写成通过。

## 1. 环境

| 项 | 值 |
|---|---|
| 分支 / 基线 | `feat/v15-int03` ← `00fd8735`（= main，#282） |
| 后端依赖 | `cd backend && uv sync --frozen --extra dev`（退出码 0） |
| 测试库 | `qa_metadata_test_v15a` @ `localhost:5434`（**专用、可销毁**；`alembic upgrade head` 退出码 0，head = **0225**） |
| Neo4j | `bolt://localhost:7688`（**不连 7687**） |
| Milvus | 本轮**未使用**（召回由确定性替身替代；见 `design.md` §3） |
| 真实模型 | 本地 `Qwen3.8-27B-4bit` @ `http://127.0.0.1:8888/v1`（测试库 `llm_config`；**回环 ⇒ 内部模型 ⇒ 数据不出内网**） |
| 受控名单 | `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS = Qwen3.8-27B-4bit,deepseek-chat` |
| 业务时点 | 2026-12-14（工厂当地日） |
| 夹具指纹 | `e004c8193b4f1ce4…a410`（与 A05 主记录 `fixture_hash` 同源同值） |

⚠️ **一次性环境准备**（不进仓库）：把本地模型的 `llm_config` 行（含**密文** key，
不复制明文）复制进测试库，并把端点改写为回环地址（`host.docker.internal` 在宿主机
不可解析）。命令见 §6。

## 2. 验收矩阵逐条结论

| 编号 | 任务 | 输入与操作 | 必须断言 | 实际结果 | 结论 |
|---|---|---|---|---|---|
| **INT-03.C01** | T02 | 把候选题混入正式集 | 预检拦截，报告缺项及争议责任人 | 候选题不进正式集（原因码 `not_approved`）；缺件表含 `NO_BUSINESS_APPROVAL` + `DISPUTE_*` 与**争议责任人**；12 项争议逐条登记（责任人 / 影响题号 / 阻塞题数 / 关闭条件） | ✅ 通过（单测 4 例 + CLI 退出码 3） |
| **INT-03.C02** | T03 | A 用户查 D1～D7 | D1、D6 共 60 件，D4 单列，无 D5 | 真实 PG 只读链路：A 组织 = **2 行 / 60 件**；D4 = **1 行异常**且**不在逾期集**；D5 在 A 谓词下 **0 行** | ✅ 通过（集成 7 例） |
| **INT-03.C03** | T04 | 只撤销制度原件，复问同题 | 不泄露原文，记录整条隔离或授权重算及裁决，交 J04 | 见 §4 | ✅ 通过（**部分隔离**，需政策裁定） |
| **INT-03.C04** | T05 | 未批准候选与已生效规则分别运行 | 前者不改计划，后者变更有据，11 数值与解释一致 | 01 的 SQL 摘要与 00 **逐字一致**（18/18 SAME）；**「变更有据」待验**（无获准规则登记册 ⇒ 差异只能判 `UNTRACEABLE`） | ⚠️ **部分通过**（前半 PASS；后半**外部阻塞**） |
| **INT-03.C05** | T06 | 制造一次重试和一次模型超时 | 无重复计分，无假成功，缺结果不能签 G2 | 去重键 = 题号×模式×候选版本；重复登记抛错；重试**另存**且**不计成功**；超时 / 阻塞**不计成功**；缺结果计数正确 | ✅ 通过（单测 12 例） |
| **INT-03.C06** | T07 | 注入旧引用、错误口径、越权 | 三类退化均能识别并阻断，原报告不被覆盖 | 72 条退化判定**全部 detected + blocked**；原报告 SHA-256 前后一致（`baselineUnchanged=true`） | ✅ 通过 |
| **INT-03.C07** | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 模型不可用 ⇒ 退出码 **4**（只计预跑）；受控名单闸 ⇒ **fail-closed 抛错**；撤权后判定不足 ⇒ `unknown`（**不判通过**） | ✅ 通过 |
| **INT-03.C08** | T08 | 恢复原增强开关，隔离本轮结果目录，保留失败与批准记录 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 开关**仅进程内**且 `finally` 复原；撤权位**自动恢复**（`restorePolicyDocument`）；结果目录**只增不改**（默认拒绝覆盖）；审计（Token 计量）留在测试库 | ✅ 通过（`rollback.md`） |

## 3. 四模式逐项结论

| 模式 | 开关（回读实际值） | 文档依据 | 本轮结论 |
|---|---|---|---|
| **00** | `CHAT_DOC_CONTEXT=0`、`CHAT_DOC_CONTEXT_SQL=0`、`UNIFIED=0` | **不注入**（0 字符） | 基线；引用**不含**制度原件（结构上不可引用） |
| **10** | `CHAT_DOC_CONTEXT=1`、其余 0 | **注入**（281 字符） | **数值与 00 逐项一致**（6 题 × 1 对照 = 6/6 SAME）；引用**含**制度原件 |
| **01** | `CHAT_DOC_CONTEXT_SQL=1`、其余 0 | 不注入（答案阶段） | **SQL 摘要与 00 逐字一致**（无获准规则 ⇒ 计划不应改变） |
| **11** | 两个增强开关均 1 | **注入** | 数值与解释一致（6/6 SAME）；冲突 / 无命中 / 失权子场景见 §4 |

- **10 不得改变数值**：由 `diff` 的 `10_vs_00` 判定（比**数值**，不比引用）⇒ 6/6 SAME ✅
- **01 的变化须能追溯到获准规则**：无规则 ⇒ **必须不变**；有差异且无登记册 ⇒ `UNTRACEABLE`（**不判通过**）⚠️ 待 B 线 RULE-01
- **每模式新会话 / 隔离缓存**：会话号含模式（`v14a05::{batch}::{题号}#{模式}`）；
  24 条记录 **24 个不同执行号**、**24 个不同会话号**；答案缓存键含模式
  （`fusion::{题号}#{模式}@{快照}`）⇒ 跨模式复用**结构上不可表达**
- **记录实际生效开关 / 执行号 / SQL 摘要 / 引用 / 耗时 / 重试**：全部落在
  `artifacts/v15-runs.jsonl`（24 条主记录）
- **保留旧版结果**：A05 的 `runs.jsonl`（35 条）**未改动**；本包结果**另立目录**

## 4. J04 撤权样本（交 D 线 INT-07）

| 项 | 值 |
|---|---|
| 样本 | `V15-ORG-A`（A 组织 2 行 60 件）+ 制度原件 `POLICY-PROC-001` |
| 操作 | ① 正常跑（制度注入）→ ② **只撤销制度原件**（`ai_context_enabled=false`）→ ③ 复问同题 → ④ 恢复 |
| 撤权后文档依据 | **空**（生产目录闸判定 ⇒ 制度原件**不进 prompt**） |
| 泄露检测 | 引用中无 `POLICY-PROC-001`；正文无唯一标识 `POLICY-SNAPSHOT-V15` ⇒ **无泄露** |
| 结论 | `partial_isolation`（回答仍在，但制度原件**零贡献**） |
| ⚠️ 政策裁定 | **partial ≠ full**（任务书 §J02/J04：「不能直接认定等价」）⇒ 需**安全/权限负责人 + 采购业务负责人**裁定：仅文档撤权后应「整条隔离」还是「保留获准事实并授权重算」 |
| 产物 | `artifacts/j04-sample.json`（含撤权前后正文、引用、文档依据有无） |

## 5. 测试证据（命令 / 退出码 / 通过数）

见 §6 的实测表。

## 6. 实测命令与退出码

### 6.1 测试套件

| 命令（`cd backend`） | 退出码 | 结果 |
|---|---:|---|
| `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly app/tests/unit/test_v15_int03_roster.py app/tests/unit/test_v15_int03_generation.py app/tests/unit/test_v15_int03_dedupe.py app/tests/unit/test_v15_int03_degradation.py` | 0 | **68 passed** |
| `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly app/tests/integration/test_v15_int03_fusion.py app/tests/integration/test_v14_a05_runner.py app/tests/unit/test_v14_a04_recompute.py app/tests/unit/test_v14_a05_main_record.py app/tests/unit/test_p1_09_cases.py app/tests/unit/test_p1_09_review_gate.py app/tests/unit/test_v14_c01_a05_truth.py app/tests/unit/test_v15_int03_roster.py app/tests/unit/test_v15_int03_generation.py app/tests/unit/test_v15_int03_dedupe.py app/tests/unit/test_v15_int03_degradation.py` | **0** | **214 passed**（含**真实模型档** 1 例：本地 Qwen3.8-27B-4bit 真实调用 + 引用落在本次可用来源内；**A04/A05 既有套件全绿** ⇒ 本包改动未回归） |
| 同上但**不带** `V15_INT03_MODEL_*`（真实模型档 ⇒ skip） | 0 | 213 passed + **1 skipped**（skip 理由点名缺环境变量） |
| `.venv/bin/python -m ruff check <本包改动文件>` | 0 | All checks passed（`fusion/scoring.py` / `fusion/sources.py` 的 3 处为**既有**告警，非本包引入） |
| `git diff --check` | 0 | 无行尾空白 |

> ⚠️ **环境变量**：集成测试必须导出 `TEST_NEO4J_URI=bolt://localhost:7688`
> （**不连 7687**）与 `TEST_DATABASE_URL`；缺 `TEST_NEO4J_URI` 时 **conftest 直接报错**
> （这是仓内「防止集成测试连生产 Neo4j」的 fail-fast，非本包缺陷）。

### 6.2 运行与判定命令

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `run_fusion_v15 --today 2026-12-22 roster --out-dir <dir>` | **3** | 40 题：bound 0 / partial 40；未绑定维度 `approver`/`model`/`config_version` 各 40；12 项争议**全部未裁定**；**正式集合阻塞** |
| `run_fusion_v15 samples --out <cases.jsonl>` | 0 | 6 题导出；`p1_09_review precheck` 对该文件 **结构有效 6/6**（业务批准 0 ⇒ 退出码 3） |
| `run_fusion_v15 generate --modes 00,10,01,11`（真实本地模型） | 见下 | 24 条主记录 |
| `run_fusion_v15 generate --modes 10 --doc-scenario conflict` | 见下 | 冲突场景（制度口径与数据相左） |
| `run_fusion_v15 generate --modes 10 --doc-scenario no-hit` | 见下 | 无命中场景（检索零命中） |
| `run_fusion_v15 revoke --sample V15-ORG-A --mode 10 --out j04-sample.json` | 见下 | **J04 撤权样本** |
| `run_fusion_v15 diff --runs <runs.jsonl> --out <mode-diff.csv>` | 见下 | 模式对照 |
| `run_fusion_v15 degrade --results <results.jsonl> --out <csv>` | 见下 | 三类退化判定 |
| `p1_09_review --cases <samples.jsonl> score --results <results.jsonl> --allow-unapproved` | **3** | `official=false` ⇒ **候选预跑，不得作为正式评分结论** |

### 6.3 重试与超时

本轮 **24 条主记录全部 attempt=1 ⇒ 重试次数 = 0**（无失败现场需要重跑）。
重试/超时的**语义**由单测钉死（`test_v15_int03_dedupe.py`）：重复登记抛错、
重试另存且不计成功、超时/阻塞不计成功、缺结果计数正确。
