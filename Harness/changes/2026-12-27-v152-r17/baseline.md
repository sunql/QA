# R17 · 基线（baseline / T01）

> **本轮增量**：QA-System V1.5.2 第 3 批增补 · R17（评测真值、证据锚点及争议清理）
> **分支**：`feat/v152-r17` ← `fe2fe77e`（= `origin/main`，含 V1.5.2 全部 20 包合并 + 第 15 次 CI 基线重算）
> **执行日期**：2026-12-27
> **任务书**：`docs/1220/QA_Harness_V1.5.2_R12-R18/A线/R17_评测真值、证据锚点及争议清理.md`

## 1. 实际 SHA 与环境

| 项 | 值 | 依据 |
|---|---|---|
| HEAD | `fe2fe77e0ed325085945ef8c921f41dd30149e36` | `git rev-parse HEAD` |
| 分支 / worktree | `feat/v152-r17` · `.worktrees/v152-r17`（未 rebase / 未 merge / 未 push） | `git branch --show-current` |
| 迁移头 | **0233 (head)**（本包零迁移） | `.venv/bin/alembic heads` |
| 测试库 | `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_r17`（**专用可销毁**；不碰 5433 `qa_metadata`） | 显式导出 `TEST_DATABASE_URL` |
| Neo4j（测试 conftest） | `bolt://localhost:7688` | `TEST_NEO4J_URI` |
| 证据环境（int-03） | `local-pg:qa_metadata_test_v152_a5@localhost` | int-03 `verification.md` §1 |
| 真实模型（int-03 证据） | 本地 `Qwen3.8-27B-4bit` @ `http://127.0.0.1:8888/v1`（回环） | `run-integrity.json` `modelRef` |
| 提示版本 | `fe709f79ca6f4905`（数据题，24 条）/ `b0b6366fe67dae16`（文档题，8 条） | `run-integrity.json` |
| Python | 3.12（`backend/.venv` 符号链接） | `.venv/bin/python --version` |
| 串行纪律 | 同机多线跑 pytest ⇒ 全部经 `python3 ~/.qa-tools/qa_pytest_lock.py` 加锁 | 本包实测 |

### 1.1 身份与输入（冻结清单见 `artifacts/freeze-manifest.json`）

| 输入 | 路径 | SHA-256 / 值 |
|---|---|---|
| 题库（40 题） | `backend/scripts/eval/fixtures/fusion/cases.jsonl` | `0e4dcf1cee53797367b03aaf429fbd0b45a0000100807e5e27b41da80845a649` |
| 名册 | `backend/scripts/eval/fixtures/fusion/roster.jsonl` | `287282b80175bf5a96e21ea4916425c1573b27d13c49799030b5ed0ebb4ae593` |
| 计划（160 行） | `backend/scripts/eval/fixtures/fusion/plans.jsonl` | `f49d308d5f9e2c76b4b3b33c1f9ae67648faaebaeb5a5fc5278f25ac0ccdfce8` |
| 检索金标 | `backend/scripts/eval/golden.json` | `58ce7af5adb1809823e1e655045f898721282cb5d332e6ca738295792ce34867` |
| 业务时点 | `as_of=2026-12-14`（工厂当地日）、`snapshot=snapshot=PROC-2026-12-14` | 题库存量 |
| R13 获准规则样本（只读参考） | `.worktrees/v152-r13/Harness/changes/2026-12-27-v152-r13/approved-rules.json` | `4ca3b5abbf94608e7cdb4277afab9b8f44d16f6dcb9898851c86017878ed1702`；`schemaVersion=v152-r13/1.0`；**`rules: []`** |
| int-03 归档 | `Harness/changes/2026-12-27-v152-int-03/` | 见 §3 |

### 1.2 代码同版本核对（复用证据有效性的前提）

- `git diff --stat feat/v152-a5 fe2fe77e -- backend/scripts/eval` = **空**（int-03 证据生成分支 `feat/v152-a5` 的评测代码与基线 `fe2fe77e` 逐字一致）。
- R17 提交后 `git diff --stat feat/v152-a5 HEAD -- backend/scripts/eval` 仅含本包的 3 个文件（`approved_rules.py` 新增 + `v15_commands.py` / `v15_runner_docs.py` 两个接入点），无其他评测代码改动。
- `git diff --stat e3729816..HEAD` 的差异来自 #330（int-03 合入）本身；证据记录 SHA `e3729816` 是 `feat/v152-a5` 的分支基点。
- int-03 归档文件从未被修改（R17 只读引用；纯文件复算写入 R17 自己的 `artifacts/recheck/`）。
- R17 代码差异仅在 `backend/scripts/eval/fusion/{approved_rules.py(新增),v15_commands.py,v15_runner_docs.py}` 与一个既有测试文件（+10 节点）。

## 2. 前置回执（状态回读）

| 项 | 状态 | 依据 |
|---|---|---|
| 业务批准 | **0 / 40**（全部 `review_status=candidate`、`reviewer_ref` 空） | `recheck/approved-roster.summary.json`、`recheck/roster/roster-binding.csv` |
| 12 项口径争议 | **12 / 12 未裁定** | `disputes.csv`、`recheck/roster/roster-disputes.csv` |
| 获准规则登记 | **空表** `rules: []`（R13 尚未批准发布任何正式规则） | R13 `approved-rules.json`（sha 见 §1.1） |
| R13 交付状态 | 分支 `feat/v152-r13`（`269ffb09` / `47683428` / `29331db2`），**未合入**基线 `fe2fe77e` | `git branch --contains` |
| R15 / R16 | 不在本 worktree 基线；正式运行前置 | 总控 §2 波次 |
| int-03 真实 8×4 记录 | 32 条（8 题 × 4 模式；PASS 30 / FAIL 2） | `artifacts/run-integrity.json` |
| int-03 退化反例 | 72/72 识别并阻断（digest 不变） | `recheck/degradation.summary.json` |
| int-03 名册 | 40 题，批准 0，G2 不可签（退出码 3） | `recheck/approved-roster.summary.json` |
| 015～020 原件锚点 | `DOC-EVAL-002#clause-N` 不在 `golden.json`；原件 `contract_002.pdf` 1 页七条；L2 未授权 | `anchors.csv`、`artifacts/anchors-verify.json` |

## 3. 复用证据（已满足且证据有效 ⇒ 只关联，不重生成）

| 证据 | 路径 | 关联方式 |
|---|---|---|
| 32 条主记录（8×4 候选预跑） | `int-03/artifacts/run/runs.jsonl` | 只读校验（`run-integrity.json`）；纯文件复算输出与归档逐字一致 |
| 模式对照 / 评分 / 结果表 / 名册 | `int-03/artifacts/{mode-diff.csv,score.json,mode-results.csv,approved-roster.csv}` | R17 复算字节相同（`diff -q` 退出码 0） |
| 三类退化（72 条） | `int-03/artifacts/degradation.csv` + `run/results.jsonl` | R17 复算（`recheck/degradation.csv`）：72/72、digest `c1c80349e2ffdc61…` 不变 |
| 撤权探针 J04 | `int-03/artifacts/j04-{policy,contract}.json` | 只读引用（代码同版本；无模型重跑） |
| 冲突 / 无命中场景 | `int-03/artifacts/{conflict,nohit}/` | 只读引用（代码同版本；无模型重跑） |
| 建模真跑（L2.01） | `int-03/artifacts/ont08/` | 只读引用（本包不改建模） |
| 复跑脚本 | `int-03/artifacts/replay.sh` | 只读审阅（发现见 `freeze-manifest.json` `replayScriptReview`；未修改） |

## 4. 第一处与预期不符

**第一处（代码接入缺口，已修）**：任务书 R17.T05 要求 `--approved-rules` 必须取 R13 交付的 `approved-rules.json`（规则号、正式版、生效起止 UTC、批准人、来源），无批准来源时规则相关变化记 `UNTRACEABLE`。实核：
- `v15_commands._loadApprovedRules` 仅把 `payload["rules"]`（或裸 list）逐项 `str()`，**不校验**六字段/有效期；裸字符串草稿（如旧格式 `["RULE-DRAFT-001"]`）会被当成已批准来源；
- `v15_runner_docs.ruleTraceOf` 同样的宽松解析；
- 若 R13 未来按格式回填对象，`str(dict)` 会把 Python repr 写进 `rule_trace`，且**无法区分草稿/未批准**。
- 处置：新增 `fusion/approved_rules.py`（fail-closed 校验 R13 六字段 + 生效期左闭右开 UTC），两个消费点统一接入；10 条失败测试先行 → 修复后全绿（见 `verification.md` §2）。

**第二处（外部阻塞，已登记未修）**：015～020 的锚点 `DOC-EVAL-002#clause-N` 在 `golden.json` 不存在（golden 仅有页级锚点）；`DOC-EVAL-002` 原件 `contract_002.pdf` 仅 1 页七条，且：
- 015「总监审批 3000 万」、017「质量异议 7 天」、019「冲突优先」、020「免责 2 条」在原件中**不存在**；
- 016/018 事实在原件别处或错条款（016 在第六条 vs 锚点 clause-3；018 在第三条 vs 锚点 clause-7）；
- `DOC-EVAL-002` 密级 L2，默认授权 `['L0','L1']` 不含 L2；且 `document_catalog` 未播种该文档。
- 处置：`anchors.csv` 逐题记录；**不补造页码**；交 C 线 + 法务/合同负责人（Q9）。详见 R17-N1。

**第三处（外部阻塞，已登记）**：业务签认 0/40、12 项争议未裁定、R13 获准规则为空 ⇒ 正式 40×4 运行与 G2 不可执行（待验）。

## 5. R17.Δ 差异分类

| 类 | 条目 | 处置 |
|---|---|---|
| **复用** | int-03 8×4 记录 / 72 退化反例 / 名册 / 评分（代码同版本）；A04 题库与审批册/争议登记册 | 只读关联 + 同基线复算 |
| **缺实现** | `--approved-rules` R13 格式读取与批准来源校验（缺失） | ✅ 本包最小实现 + 10 单测（已提交 `6f590c7b`） |
| **缺证** | 正式 40×4 唯一主记录；015～020 锚点核验；L3 整改后新运行；当前 SHA 的模型级证据（代码同版本 ⇒ 复用有效）；真实授权面撤权 | 已补可补：锚点表、复算、R13 接入；其余列待验 |
| **外部阻塞** | 40 题业务批准、12 项裁定、R13 已批准规则回填、R15/R16 有效版本、最终环境、O-5 页级引用、D1 真实授权面、Milvus 真实召回 | 保留待办 + 责任人 + 复跑条件（`pending-signatures.md`、`o-issues-ledger.csv`） |

## 6. 新增测试文件 / 节点清单（交 B5）

| 项 | 类型 | 说明 |
|---|---|---|
| `backend/app/tests/unit/test_v15_int03_roster.py` | **既有文件 +10 节点** | 新增 `TestApprovedRulesSource`（10 用例）；文件节点 36 → 46 |
| `backend/scripts/eval/fusion/approved_rules.py` | **新增源码**（非测试） | 不计入测试节点；不在 `app/` 覆盖率口径（`scripts/eval/**`） |
| 集成测试文件 | **无新增** | `test_v15_int03_fusion.py` 节点数不变（18 passed / 1 skipped） |

⇒ **无新增测试文件**；**新增 10 个 unit 节点** ⇒ 请 B5 判定是否需重算 CI 基线。
