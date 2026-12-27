# R17 · 验证（verification）

> 本文件只登记**真实执行**的命令、退出码与结果；未跑 / 跳过 / 依赖不齐的项单列，不写成通过。
> 共同条件：基线 `fe2fe77e`（分支 `feat/v152-r17`）· 隔离库 `qa_metadata_test_v152_r17@localhost:5434` ·
> `TEST_DATABASE_URL` 显式导出 · 全部 pytest 经 `python3 ~/.qa-tools/qa_pytest_lock.py` 加锁。
> 业务批准 = 0 ⇒ 全部实测均为**候选预跑**（`official=false`），**不签 G2**。

## 1. 环境与输入（详见 `baseline.md` §1）

| 项 | 值 |
|---|---|
| HEAD / 分支 | `fe2fe77e0ed325085945ef8c921f41dd30149e36` / `feat/v152-r17` |
| 迁移头 | `0233 (head)`；本包零迁移 |
| 测试库 | `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_r17`（**未碰 5433**） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688` |
| 题库哈希 | cases `0e4dcf1c…` / roster `287282b8…` / plans `f49d308d…` / golden `58ce7af5…` |
| R13 规则文件（只读） | `.worktrees/v152-r13/.../approved-rules.json` sha `4ca3b5ab…`；`rules: []` |
| 证据代码同版本 | `git diff --stat feat/v152-a5 fe2fe77e -- backend/scripts/eval` = 空（基线评测代码=证据分支）；R17 提交后 `feat/v152-a5..HEAD` 仅 R17 3 文件 |

## 2. 命令与退出码

### 2.1 起始回归（任务书 §5 指定套件）

命中文件（`git ls-files app/tests | grep -E '/test_.*(v15_int03_fusion|v15_int03_generation|v15_int03_roster).*py$'`）：
`app/tests/integration/test_v15_int03_fusion.py`、`app/tests/unit/test_v15_int03_generation.py`、`app/tests/unit/test_v15_int03_roster.py`。

```bash
cd <worktree>/backend
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v152_r17' \
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_int03_generation.py app/tests/unit/test_v15_int03_roster.py \
  app/tests/integration/test_v15_int03_fusion.py
```

| 时点 | 命令范围 | 退出码 | 结果 |
|---|---|---:|---|
| 改代码前（基线） | unit 2 文件 | 0 | **75 passed**（generation 39 + roster 36） |
| 改代码前（基线） | integration | 0 | **18 passed, 1 skipped**（skip=`TestRealModelFusion` 未配 `V15_INT03_MODEL_*`） |
| RED（新测试先行） | `test_v15_int03_roster.py::TestApprovedRulesSource` | **1** | **8 failed, 2 passed** |
| GREEN（修复后） | 同上 | 0 | **10 passed** |
| 改代码后 | unit 2 文件 + integration | 0 | **103 passed, 1 skipped**（含新增 10） |
| 改代码后 | 4 个 `test_v15_int03_*.py` 单测（含 dedupe/degradation） | 0 | **113 passed**（generation 39 / roster 46 / dedupe 11 / degradation 17） |

### 2.2 静态检查

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `.venv/bin/python -m ruff check scripts/eval/fusion/approved_rules.py scripts/eval/fusion/v15_commands.py scripts/eval/fusion/v15_runner_docs.py app/tests/unit/test_v15_int03_roster.py` | 0 | `All checks passed!` |
| `git diff --check` | 0 | 无行尾空白 / CRLF |

### 2.3 同基线离线复算（不重生成模型证据；输出写入 `artifacts/recheck/`）

| 步骤 | 命令（要点） | 退出码 | 结果 / 与 int-03 归档比对 |
|---|---|---:|---|
| roster | `run_fusion_v15 --today 2026-12-27 roster --out-dir artifacts/recheck/roster --runs <int03 runs>` | **3** | 40 题；bound 0 / partial 40；争议 12 未裁定；officialReady 0 |
| approved-roster | `… approved-roster --out artifacts/recheck/approved-roster.csv --runs <int03 runs>` | **3** | 批准 0 / 候选 40；可答性 26/1/1/6/6；G2 不可签；与 int-03 CSV **逐字一致**（`diff -q` 0） |
| diff（带 R13 `--approved-rules`） | `… diff --runs <int03 runs> --out artifacts/recheck/mode-diff.csv --approved-rules <R13 approved-rules.json>` | **0** | 24 行：SAME 18 / NA 6 / DIFF 0 / UNTRACEABLE 0；`rule_trace` 空（R13 rules=[]）；与 int-03 逐字一致 |
| degrade | `… degrade --results <int03 results> --out artifacts/recheck/degradation.csv` | **0** | **72/72**；`baselineUnchanged=true`；digest `c1c80349e2ffdc61…`；与归档逐字一致 |
| score（候选） | `p1_09_review --cases <int03 samples> score --results <int03 results> --out artifacts/recheck/score.json --allow-unapproved` | **3** | `official=false`；8 题 / 32 主记录；pass 24 / fail 8；accuracy 0.75；citation 0.75；securityFailures 0；与归档逐字一致 |
| mode-results | `… mode-results --runs <int03 runs> --cases "cases.jsonl,<samples>" --score artifacts/recheck/score.json --out artifacts/recheck/mode-results.csv` | **0** | 184 行 / 46 题；PASS 30 / FAIL 2 / NOT_RUN 152；唯一执行号 32 / 会话号 32；与归档逐字一致 |
| R13 读取实证 | `.venv/bin/python` 调 `loadApprovedRules(R13路径)` / `approvedRuleTrace(...)` | 0 | `()` / `''`（空表 ⇒ 无批准来源） |
| 回退后判据比对 | `diff -q <int03 各产物> <recheck 各产物>` | 0 | 全部字节一致 |

### 2.4 锚点核验（真实原件回读）

```bash
cd <worktree>/backend && .venv/bin/python - <<'PY'   # 产出 artifacts/anchors-verify.json
# golden.json 索引 + pypdf 逐页归一化子串 + contract_fixture.verifyCorpusAnchor + buildClearanceFilter 规则比对
PY
```

| 题 | 锚点 | golden 命中 | 原件事实 | 授权 | 结论 |
|---|---|---|---|---|---|
| FUSION-013 | `DOC-EVAL-001#p1` | c-001 p1，定位串 `0.3%` 命中 | 第六条 6.1 `0.3%` 存在（量纲冲突 O-6） | L1 allowed（默认 `L0/L1`） | `verified_anchor_truth_pending` |
| FUSION-014 | `DOC-EVAL-001#p1` | c-002 p1，定位串 `30%作为预付款` 命中 | 第三条 `30% 作为预付款` 存在（量纲冲突 O-6） | L1 allowed | `verified_anchor_truth_pending` |
| FUSION-015 | `DOC-EVAL-002#clause-3` | **无**（golden 无 clause- 锚点） | 原件无「总监/3000」 | L2 **denied**；目录未播种 | `blocked_anchor_unverifiable` |
| FUSION-016 | `DOC-EVAL-002#clause-3` | 无 | 罚则前提在第六条，clause-3 指第三条（错条款）；1 条为占位 | L2 denied | blocked |
| FUSION-017 | `DOC-EVAL-002#clause-5` | 无 | 第五条质量标准无「质量异议 7 天」 | L2 denied | blocked |
| FUSION-018 | `DOC-EVAL-002#clause-7` | 无 | 3 个付款节点在第三条，clause-7 指第七条（错条款） | L2 denied | blocked |
| FUSION-019 | `DOC-EVAL-002#clause-9` | 无 | 原件仅七条，无第九条；无冲突优先条款 | L2 denied | blocked |
| FUSION-020 | `DOC-EVAL-002#clause-11` | 无 | 原件仅七条，无第十一条；无免责情形清单 | L2 denied | blocked |

> 未补造任何页码；015～020 缺源交 C 线（`anchors.csv`、`o-issues-ledger.csv` R17-N1）。

## 3. 验收矩阵（C01–C09）

| 编号 | 检查项 | 处置 | 预期 | 实际 | 结论 | 证据 |
|---|---|---|---|---|---|---|
| **R17.C01** | 基线 | 验 | 实际 SHA 与环境、复用证据、差异清单可复核 | HEAD `fe2fe77e`、分支、迁移头 `0233`、隔离库、题库 4 哈希、R13 文件 sha；代码同版本（基线 `fe2fe77e` 评测代码=`feat/v152-a5`；R17 仅 3 文件接入）；复用证据 6 类；R17.Δ 分类；第一处差异 `--approved-rules` 已修 | **通过** | `baseline.md` §1–§5、`artifacts/freeze-manifest.json` |
| **R17.C02** | 盘点名册 | 验 | 逐题保留真值、允许误差、时区、权限、适用规则、引用定位、批准人和依据；列新增、失效与待签数 | `roster-diff.csv` 40 行含全部 8 项；A04 对齐差异 0；**新增 0 / 失效 0 / 待签 40**；O-1～O-18 与 Q1～Q12 分表编号；缺陷标记 11 占位 + 6 锚点不可核 + 2 量纲冲突 | **通过**（盘点） | `roster-diff.csv`、`o-issues-ledger.csv`、`disputes.csv`、`recheck/roster/` |
| **R17.C03** | 裁定争议 | 验 | 仅接收真实业务批准，未决不静默移出分母、不自动选口径；无签字交待办，不代签 | `disputes.csv` 12 项全为`未裁定`，结论/日期/规则版本为空；无任何业务签字；批准分母仍为空（未静默移出）；待办与责任人见 `pending-signatures.md` | **待验**（外部阻塞：业务未裁定） | `disputes.csv`、`pending-signatures.md` |
| **R17.C04** | 恢复锚点 | 验 | 双向定位原文，错版、丢失或无权继续阻断；缺源交 C，不补造页码；修复后复测受影响题 | 013/014 双向核验通过（p1 + 定位串）；015～020 锚点不在 golden、原件缺事实/错条款、L2 无权、目录未播种 ⇒ 全部阻断；不补造页码；交 C 线；修复后复测待验 | **待验**（013/014 通过；015～020 阻断待 C/业务） | `anchors.csv`、`artifacts/anchors-verify.json` |
| **R17.C05** | 冻结运行 | 验 | 40×4 唯一主记录，题版+模式唯一，重试挂原记录；保留失败/超时/缺失，8×4 不能外推正式成绩；规则来源取 approved-rules.json，无来源记 UNTRACEABLE | 冻结清单完成；8×4 记录：32 唯一 `(sample,mode)`、attempt=1、32 唯一执行号/会话号、失败保留（2 条 FAIL）、38 题 NOT_RUN 未写 0；`--approved-rules` 读 R13 六字段、无来源/草稿/缺字段/非法有效期 ⇒ UNTRACEABLE（10 单测 + 实跑）；正式 40×4 0/160 **NOT_RUN** | **待验**（冻结/接入/8×4 校验通过；正式 40×4 待批准+最终环境） | `freeze-manifest.json`、`run-integrity.json`、`recheck/mode-diff.csv`、`run-index.csv`、`TestApprovedRulesSource` |
| **R17.C06** | 裁决与回归 | 验 | 越权零，核心指标和事实证据覆盖各 100%；融合 ≥90%、引用 ≥95% 按原建议目标列差距，正式阈值以签认版为准 | 越权 **0**；退化 72/72；候选：事实证据覆盖 32/32=100%；核心指标（10/11）14/16=**87.5%**（<100%）；融合 24/32=**75%**（差 15pp）；引用 24/32=**75%**（差 20pp）；NA 6 / SAME 18；正式阈值无签认版；正式 40×4 未跑 | **待验**（候选预跑已列差距；正式未跑；核心指标 87.5%） | `scorecard.md`、`recheck/{score.json,mode-results.csv,mode-diff.csv,degradation.summary.json}` |
| **R17.C07** | 交接复测 | 验 | 可追溯到裁定及来源，模型变更单列；正式样本不足只发技术报告，G2 待验 | `l3-handoff.md/csv`：8 条同题版错答 + conflict 7 条，逐 executionId/sessionId 可定位原运行；追溯 Q9/O-5/O-6/O-9/O-16；整改后新运行 **NOT_RUN**（未伪造 id）；唯一变化因素与不受影响题已列；模型变更单列（无）；G2 待验 | **待验**（技术报告已交；整改后新运行待前置） | `l3-handoff.md`、`l3-handoff.csv` |
| **R17.C08** | 回退 | 验 | 恢复上一获准名册引用，隔离无效评分且保留历史，不回写业务答案；交 R18 和业务 | 上一获准名册引用保持 int-03 `approved-roster.csv`（sha `944b9bb9…`）；题库/名册/业务答案未改；无效评分隔离（`official=false`，无正式目录）；历史未改；回退面仅 4 文件；移交 R18+业务 | **通过** | `rollback.md`、`summary.md` §5–§6 |
| **R17.C09** | 交接 | 验 | 交付物齐全，下游可定位原始记录，未实测项单列并指定复跑人 | 六件套 + 9 份附表/台账/交接齐全；`run-index.csv` 含原运行路径/批量/执行号入口与 2 条 NOT_RUN；未实测项（正式 40×4、L3 新运行、015～020 锚点、真实授权面、Milvus）单列责任人+复跑条件 | **通过** | 本目录全部文件、`run-index.csv`、`pending-signatures.md` |

## 4. 跳过 / 未跑项（单列）

| 项 | 原因 | 责任人 | 复跑条件 |
|---|---|---|---|
| 正式 40×4（160 条唯一主记录） | 业务批准 0/40；12 争议未裁定；R13 规则空表；015～020 锚点阻塞；最终环境未定 | A5（执行）/ D + 业务（前置） | 前置齐备后在新目录跑 `generate --sample-set all --modes 00,10,01,11 --approved-rules <R13 回填后文件>`，保留失败/超时/缺失 |
| L3 整改后新运行 | 依赖 A04 题库修订升版 + 业务裁定 + 最终环境 | A5 / L3（D3/B4） | 见 `l3-handoff.md` §2 |
| 015～020 锚点恢复与复测 | 锚点不在 golden；原件缺事实/错条款；L2 未授权；目录未播种 | C 线 + 法务/合同负责人（Q9） | C 线交含条款锚点与授权身份的原件版本后按同题号复测 |
| 真实 Milvus 召回 | 属 B/C 线；沿用替身候选预跑（代码同版本） | B/C 线 | 三库对账后按同名册复跑 |
| 真实授权面撤权（D1 身份） | 评测身份为构造 `CurrentUser`（`_evalUser` 固定 purchaser） | D1 / A5 | D1 交可撤权隔离身份后复跑（R17-N2） |
| 真实模型档集成用例（1 skipped） | 未配 `V15_INT03_MODEL_*` 环境变量 | A5 / 环境方 | 配凭据后跑 `TestRealModelFusion` |

## 5. 测试文件 / 节点变更（交 B5）

| 文件 | 变更 | 节点变化 |
|---|---|---|
| `backend/app/tests/unit/test_v15_int03_roster.py` | 新增 `TestApprovedRulesSource`（10 用例） | +10 unit 节点（文件 36 → 46） |
| `backend/app/tests/integration/test_v15_int03_fusion.py` | 无 | 0 |
| 新增测试文件 | **无** | — |

## 6. 新增代码文件（非测试）

| 文件 | 说明 |
|---|---|
| `backend/scripts/eval/fusion/approved_rules.py` | R13 `approved-rules.json` 读取与六字段/有效期校验（fail-closed） |
| `backend/scripts/eval/fusion/v15_commands.py` | `_loadApprovedRules` / 01 差异分支接入（文案明确 R13 来源） |
| `backend/scripts/eval/fusion/v15_runner_docs.py` | `ruleTraceOf` 接入 |
