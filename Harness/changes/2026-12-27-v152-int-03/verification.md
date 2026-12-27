# INT-03 · V1.5.2 A5 验证（融合评测与退化裁决 · 第 3 批）

> 本文件只登记**真实执行**的命令、退出码与实际结果；未跑 / 跳过 / 依赖不齐的项单列，
> 不写成通过。**原 C01～C09 一栏与 L2 六步一栏分别判定**（任务书 §执行边界）。

## 1. 环境

| 项 | 值 |
|---|---|
| 基线 SHA | `e3729816`（= `origin/main`，含 V1.5.2 第 1、2 批全部 16 包合并） |
| 分支 / worktree | `feat/v152-a5` · `.worktrees/baseline-13/.worktrees/v152-a5` |
| 迁移头 | `0233 (head)`（`alembic heads` 唯一）；本包**零迁移** |
| 测试库 | `postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v152_a5`（**专用可销毁**；不碰 5433 的 `qa_metadata`） |
| 副库（建模真跑） | `qa_metadata_test_v152_a5_ont08` @ `localhost:5434`（建模基线脚本会停用库内其它 `LlmConfig` ⇒ 独立副库） |
| 真实模型 | 本地 `Qwen3.8-27B-4bit` @ `http://127.0.0.1:8888/v1`（**回环 ⇒ 内部模型 ⇒ 数据不出内网**） |
| 受控名单 | `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS = Qwen3.8-27B-4bit,deepseek-chat` |
| 业务时点 | `as_of = 2026-12-14`（工厂当地日） |
| 角色 | `role=purchaser;org=A`（评测身份，只读；**不借用管理员**） |
| 开关 | 四模式经 `mode_flags.flagsForMode` 写入进程环境并回读实际值（`CHAT_DOC_CONTEXT` / `_SQL` / `_UNIFIED`） |
| Milvus / Neo4j | 本轮未使用向量/图库（召回由确定性替身替代 ⇒ 见 `design.md` §3；仅测试 conftest 要求 `TEST_NEO4J_URI=bolt://localhost:7688`） |
| Python | 3.12.16（`backend/.venv`） |
| 串行纪律 | 同机同时只允许一个 pytest；本包实测使用独立测试库 |

### 1.3 模型身份自证

`POST /v1/chat/completions` 响应 `model` 字段回显 `Qwen3.8-27B-4bit`
（与 `baseline.md` §1 登记一致；本轮 `run/runs-summary.json` 的 `model_ref`
同为 `Qwen3.8-27B-4bit`）。**模型身份与登记一致**。

## 2. 命令与结果

### 2.1 本包测试套件（本次收尾实测）

```bash
cd backend
.venv/bin/python -m pytest app/tests/unit/test_v15_int03_*.py -q
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v152_a5' \
  .venv/bin/python -m pytest app/tests/integration/test_v15_int03_fusion.py -q
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v152_a5' \
  .venv/bin/python -m pytest -q \
  app/tests/integration/test_v152_rule_01_ai_review.py \
  app/tests/integration/test_v152_ont08_modeling.py \
  app/tests/integration/test_v152_r4_batch_recovery.py
```

| 套件 | 退出码 | 结果 |
|---|---:|---|
| 单元（`test_v15_int03_*.py`，4 文件） | 0 | **103 passed**（generation 39 / roster 36 / dedupe 11 / degradation 17；0 failed / 0 skipped） |
| 融合集成（`test_v15_int03_fusion.py`，真实 PG） | 0 | **18 passed, 1 skipped**（既有 15 + 新增 4 = 19；skipped = `TestRealModelFusion` 未配 `V15_INT03_MODEL_*`） |
| 增量回归 R-14（3 个既有集成套件） | 0 | **26 passed**（rule_01 6 + ont08_modeling 12 + r4_batch_recovery 8；0 failed / 0 skipped） |

### 2.2 静态检查

- `.venv/bin/ruff check`（本包新增/修改 Python 文件）：`All checks passed!`，退出码 0。
- `git diff --check`：退出码 0（无尾随空白 / CRLF）。

### 2.3 运行与判定命令（`artifacts/replay.sh` 实测，真实本地模型）

> 产物已归档在 `artifacts/`；以下结果来自 `replay.sh` 的最终完整运行
> （模型 `Qwen3.8-27B-4bit`，业务批准 = 0 ⇒ 全部为**候选预跑**）。

| 步骤 | 命令（要点） | 退出码 | 原始摘要 |
|---|---|---:|---|
| 1 | `run_fusion_v15 roster --out-dir <dir>` | **3** | 40 题；bound 0 / partial 40 / unbound 0（缺 `approver`/`model`/`config_version` 各 40）；12 项争议全部未裁定；批准 0；G2 不可签 |
| 2 | `run_fusion_v15 samples --out <samples.jsonl>` | 0 | 运行样本 8 题（6 采购数据题 + 2 合同事实题） |
| 3 | `run_fusion_v15 generate --sample-set all --modes 00,10,01,11` | **1** | 32 条主记录：PASS 30 / FAIL 2（`FUSION-014` 模式 10/11：期望 0.3 实得 30 ⇒ 题库量纲冲突） |
| 4 | `generate --modes 10 --doc-scenario conflict` | **1** | 8 条：PASS 1 / FAIL 7（6 数据题未说明不一致 + `FUSION-014` 值冲突） |
| 5 | `generate --modes 10 --doc-scenario no-hit` | 0 | 8 条：PASS 8（合同事实题无依据正确拒答） |
| 6 | `revoke --sample V15-ORG-A --mode 10` / `revoke --sample FUSION-013 --mode 10` | 0 / 0 | 两份均 `partial_isolation`；`passed=true`；`needs_policy_ruling=true`；零泄露 |
| 7a | `run_fusion_v15 diff --runs <run/runs.jsonl>` | 0 | 24 行：18 SAME / 6 NA（无假退化） |
| 7b | `run_fusion_v15 degrade --results <run/results.jsonl>` | 0 | 72/72 识别并阻断；原报告 digest 不变（`baselineUnchanged=true`） |
| 7c | `p1_09_review score --allow-unapproved` | **3** | `official=false`；8 题 / 32 主记录；通过 24 / 失败 8；正确率 0.75 / 引用准确率 0.75；门禁不通过（候选预跑） |
| 8 | `run_fusion_v15 approved-roster --out approved-roster.csv --runs <run/runs.jsonl>` | **3** | 40 题；批准 0 / 候选 40；可答性 `not_measured` 26 / `measured_answerable` 1 / `measured_value_conflict` 1 / `anchor_not_verifiable` 6 / `truth_placeholder` 6；G2 不可签 |
| 9 | `run_fusion_v15 mode-results --runs <run/runs.jsonl> --score <score.json>` | 0 | 184 行 / 46 题；PASS 30 / FAIL 2 / NOT_RUN 152；唯一执行号 32 / 唯一会话号 32 |

补充：
- 主运行 32 条记录来自 8 题 × 4 模式，**32 个不同 `execution_id`、32 个不同 `session_id`**
  （`artifacts/run/runs.jsonl`）；每题开关回读值记录在 `flags_effective`。
- `mode-results.summary.json` 的 `questionsWithFourModes=46` 包含未跑题的 4 模式
  `NOT_RUN` 占位；**实际有实测记录的题是 8 道（32 条）**，38 道未跑题记
  `NOT_RUN`（152 行），不写 0。
- 建模真跑（副库）：`runId=1` / `status=SUCCEEDED` / `scopeKey=e801523b…cd5a0`
  （与 #325 同一快照 + 同一授权发现源）/ `candidateCount=18` / `invalidCount=0` /
  `promptTokens=1434` / `completionTokens=3877`；人工核实 18 候选：
  `correct` 8 / `naming_variant` 2 / `truth_set_gap` 8；来源 `18/18` 落在快照内。

### 2.4 重试记录

| 项 | 现象 | 处置 |
|---|---|---|
| 集成测试首跑（本次收尾） | `TestContractFactQuestion` 2 例失败：① 断言写无空格 `30%作为预付款`，实际语料原文为 `30% 作为预付款`（`_clip` 仅折叠空白不删词间空格）；② 断言 `refs == [DOC-EVAL-001]`，生产按 chunk 装配出两条同文档级引用 | ① 用空白归一化后匹配定位串；② 改断言 `set(refs) == {DOC-EVAL-001}` 并保留 `#` 不在引用中；**未改生产契约**。重跑 18 passed / 1 skipped |
| 模型/运行类命令 | 本轮 `runs.jsonl` 32 条记录 `attempt=1`（无失败重试现场） | 重试/超时语义由既有单测钉死（`test_v15_int03_dedupe.py` / `degradation.py`） |

## 3. 验收矩阵逐条证据（C01–C09）

> 共同条件：SHA `e3729816` · 隔离测试库 `qa_metadata_test_v152_a5`（head 0233）·
> 模型 `Qwen3.8-27B-4bit`（回环）· 角色 `purchaser;org=A`（评测身份）。
> 业务批准 = 0 ⇒ 所有运行结果为**候选预跑**（`official=false`），**不签 G2**。

| 编号 | 处置 | 输入与操作 | 必须断言 | 实际结果 | 证据 / 退出码 |
|---|---|---|---|---|---|
| INT-03.C01 | 复 | 把候选题混入正式集 | 预检拦截，报告缺项及争议责任人 | 候选不进正式集（`not_approved`）；缺件码含 `NO_BUSINESS_APPROVAL` + `DISPUTE_*`；12 项争议逐条带责任人/影响题号/阻塞题数/关闭条件；批准 0 ⇒ G2 不可签 | `artifacts/roster/roster-disputes.csv`、`roster-summary.json`、`approved-roster.summary.json`；单测 36 例通过；`roster`/`approved-roster` 退出码 3 |
| INT-03.C02 | 联 | A 用户查 D1～D7 | D1、D6 共 60 件，D4 单列，无 D5 | 真实 PG 只读链路：A 组织 = 2 行 / 60 件；B 追问 = 1 行 / 30 件；A+B = 3 行 / 140 件；D4 = 1 行异常且不在逾期集；D5 在 A 谓词下 0 行 | `TestSampleTruthAgainstRealPg`（8 例）；集成 18 passed / 退出码 0；`artifacts/run/runs.jsonl` |
| INT-03.C03 | 联 | 只撤销制度原件，复问同题 | 不泄露原文，记录整条隔离或授权重算及裁决，交 J04 | 撤权后文档依据为空（生产目录闸判定）；引用不含 `POLICY-PROC-001`；正文无 `POLICY-SNAPSHOT-V15` ⇒ 零泄露；判定 `partial_isolation`（需政策裁定） | `artifacts/j04-policy.json`、`J04.md`；`revoke` 退出码 0；`TestPolicyDocumentRevocation`（4 例） |
| INT-03.C04 | 联 | 未批准候选与已生效规则分别运行 | 前者不改计划，后者变更有据，11 数值与解释一致 | 未批准（无获准规则）⇒ 01 的 SQL 摘要与 00 逐字一致（`mode-diff` 18 SAME / 6 NA）；「变更有据」因仓内无获准规则登记册 ⇒ 记 `UNTRACEABLE`（不判通过，交 B2） | `artifacts/mode-diff.csv`、`artifacts/mode-results.csv`；`diff` 退出码 0；`issues.md` O-11 |
| INT-03.C05 | 复 | 制造一次重试和一次模型超时 | 无重复计分，无假成功，缺结果不能签 G2 | 去重键 = 题号×模式×候选版本；重复登记抛错；重试另存且不计成功；超时/阻塞不计成功；32 条主记录均 `attempt=1` | `test_v15_int03_dedupe.py`（11 passed）、`test_v15_int03_degradation.py`（17 passed）；单元 103 passed 退出码 0 |
| INT-03.C06 | 复 | 在回放副本中注入旧引用、错误口径、越权 | 三类退化均能识别并阻断，原报告不被覆盖 | 72 条注入全部 detected + blocked（72/72）；原报告 SHA-256 前后一致（`baselineUnchanged=true`，digest `c1c80349e2ffdc61…`） | `artifacts/degradation.csv`、`degradation.summary.json`；`degrade` 退出码 0 |
| INT-03.C07 | 复 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 模型不可用 ⇒ 退出码 4（只计预跑）；受控名单闸 fail-closed 抛错（`test_externalModelWithoutAllowlistIsRejected`）；撤权信息不足 ⇒ `unknown` 不判通过；无批准 ⇒ 退出码 3 | 集成 18 passed；`run_fusion_v15` 退出码语义；`issues.md` |
| INT-03.C08 | 复 | 恢复原增强开关，隔离本轮结果目录，保留失败与批准记录 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 开关只写进程环境并在 `finally` 复原；撤权位自动恢复（`restorePolicyDocument` / `restoreContractDocument`）；`generate` 默认拒绝覆盖既有目录（`--resume` 才追加）；本轮结果隔离在 `artifacts/run/` 等目录；业务只读 SELECT | `rollback.md` §2、`artifacts/replay.sh`；`TestPolicyDocumentRevocation::test_revocationIsReversible` |
| INT-03.C09 | 验 | 让同一批准题在四个独立会话执行，撤销文档后再次访问 | 四模式运行号可查，撤权后不返回正文，未批准题不计分 | 8 题 × 4 模式 = 32 条唯一实测（32 个不同 `execution_id` + 32 个不同 `session_id`，每题四模式齐全）；撤权探针两份均不再返回被撤原件正文（`doc_context_after=false`）；未批准题记 `NOT_RUN`、`official=false` ⇒ **不签 G2** | `artifacts/mode-results.csv`（184 行 / 46 题）、`mode-results.summary.json`、`score.json`；`score` 退出码 3 |

## 4. 实测暴露的缺口（**本包不改题库 / 不改生产契约**）

| # | 缺口 | 现象 | 责任方 |
|---|---|---|---|
| G-1 | **引用粒度** | 生产证据引用是**文档级**（`ref=catalog.document_id`），题库锚点是**页级**（`DOC-EVAL-001#p1`）⇒ A04 判 `CITATION_ANCHOR_MISMATCH`（2 条）⇒ G2「引用准确率 ≥95%」结构性不可达 | A03 / C 线 INT-02 |
| G-2 | **量纲口径互斥** | `FUSION-013` 原文 `0.3%` 记 `value=0.3`（百分数口径）；`FUSION-014` 原文 `30%` 也记 `value=0.3`（小数比口径）⇒ 任何单一口径无法同时满足两题；实测 `FUSION-014` 得 30 判 FAIL | A04（题库 owner） |
| G-3 | `breakdown` 不可产出 | `FUSION-013` 的 `breakdown={"per_day":0.003}` 与同行 `value=0.3` 差 100 倍，且生成契约无 `breakdown` 字段 ⇒ 该题恒 `VALUE_MISMATCH` | A04 |
| G-4 | **单位词表不匹配** | 题库 `unit="比例"`，原文与模型给 `%` ⇒ 评分器逐字比单位恒判不符 | A04 |
| G-5 | **题库无模式相关期望** | 文档事实题在增强关闭模式 `00` / `01` 正确拒答，但 A04 按 `expected_decision=answer` 判 `ANSWER_REFUSED`（6 条） | A04 + A5 |

## 5. L2 六步一栏与增量回归

### 5.1 L2 专项分工六步（与 C01～C09 分栏判定）

| 步骤 | 主责 | 本轮结论 | 证据 |
|---|---|---|---|
| **L2.01** | A5（主责） | 管理员路径真跑通过（同一 `scopeKey` ⇒ 18 候选 / 0 INVALID，来源 18/18 在授权快照内）；普通用户 403 路径引用既有集成测试 `test_non_admin_cannot_start_list_or_void`；可复算人工核实脚本退出码 0 | `artifacts/ont08/baseline-run-2026-12-27.json`、`manual-review-2026-12-27.csv`、`L2-trace.csv` |
| **L2.02** | A5（主责） | 部分：人工核实五要素完成（18 候选：correct 8 / naming_variant 2 / truth_set_gap 8；#325 25 候选复核：correct 8 / naming_variant 2 / truth_set_gap 9 / unmatched 6；幻觉 0；来源 25/25 在快照内）；**规则候选分流待 C4→B2**（见 §5.2） | `artifacts/ont08/manual-review-*.csv`、`L2-exceptions.md` E-1～E-5 |
| **L2.03** | C2→C3 | 待验（非 A5 主责；A5 只核对「现行问答仍用旧版」一侧，未执行） | `L2-trace.csv` |
| **L2.04** | 两人审阅 + 发布 | 待验（发布面未就绪；A5 只消费「规则版本」用于 J04 关联） | `L2-exceptions.md` E-10 |
| **L2.05** | 同一身份起点/终点回查 | 待验（R3 未签认，A5 未执行） | `L2-trace.csv` |
| **L2.06** | A5（主责） | **技术机制通过；G2 不可签**：32 条唯一实测（8 题×4 模式，32 执行号/32 会话号）；退化 72/72 拦截；模式对照 18 SAME / 6 NA；旧引用与越权可阻断；批准题 = 0 ⇒ 40×4 分母为空 | `artifacts/mode-results.csv`、`score.json`、`degradation.summary.json` |

### 5.2 规则候选分流核对（L2.02 / L2 #1）

| 核对项 | 实测结果 |
|---|---|
| `modeling_review.py` RULE 分支 | `modeling_review.py:449-459` 仍抛 `409 ONT08_EDIT_NOT_DRAFTABLE`，消息「B2 审阅契约尚未合入」，`details.pendingPackage=RULE-01` ⇒ 提示**已过期** |
| B2 审阅契约是否已在基线 | `git merge-base --is-ancestor e4d96cd3 HEAD` 退出码 **0**（B2 #321 已在 HEAD 祖先链） |
| `POST /api/v1/business-rules/from-candidate/{id}` | **已存在并已挂载**（`backend/app/api/v1/business_rules.py:91-108`，见 `main.py` / `_testapp.py` 挂载） |
| 前端 RULE 专用请求 | `grep -rn "business-rules" frontend/src` = **0 命中**；`modelingColumns.tsx:344-350` 将 RULE 候选接受/修改按钮置灰（`notDraftable`） |
| 结论 | **不是「只补测试」**：两侧都缺专用分流 ⇒ **待 C4→B2**（A5 不越线改 C4/B2 契约；见 `L2-exceptions.md` E-1 / `issues.md` O-3） |

### 5.3 增量回归（任务书 §5 指定，R-14）

- 命令：`pytest -q app/tests/integration/test_v152_rule_01_ai_review.py app/tests/integration/test_v152_ont08_modeling.py app/tests/integration/test_v152_r4_batch_recovery.py`
- 结果：**26 passed**，退出码 **0**（6 + 12 + 8；0 failed / 0 skipped）。

### 5.4 建模真跑（L2.01）

| 项 | 值 |
|---|---|
| 模型 | 本轮 `Qwen3.8-27B-4bit`（#325 用 `Qwen4-35B-A3B-4bit`；后者本机无法装载 ⇒ **数字不可直接比较**，#325 以其归档为准） |
| runId / 状态 | `runId=1` / `status=SUCCEEDED` |
| scopeKey | `e801523b4fe3990f5198ba06ce6a08db31a15894e1e4032f53d5689c7fdcd5a0`（同一快照 + 同一授权发现源） |
| 候选 | 18 候选 / 0 INVALID（OBJECT 3 / PROPERTY 13 / RELATION 2；0 TERM） |
| 评分基线 | `totalRecommended=18` / `totalCorrect=8` / `totalMissed=3` / `totalFalsePositive=10` / `decided=0` / `adopted=0` |
| 模型差异登记 | 换模型后台账细节见 `baseline.md` §5、`L2-exceptions.md` E-2 |

## 6. 复跑命令与退出码 / 覆盖率

### 6.1 退出码语义（`run_fusion_v15`，交 D3 / J04 复跑）

| 退出码 | 含义 |
|---:|---|
| `0` | 通过 |
| `1` | 失败（期望 vs 实测不符 / 退化未被阻断 / 模式对照出现差异） |
| `2` | 拒绝执行（非测试库 / 生产配置 / 非法模式 / 拒绝覆盖既有结果） |
| `3` | 业务批准为空（正式集合阻塞）或评分未过门禁（`official=false` 候选预跑） |
| `4` | 依赖不可用 / 模型不可用（只计预跑，不得计正式得分） |

### 6.2 复跑

见 `artifacts/replay.sh`（`cd backend && bash ../Harness/changes/2026-12-27-v152-int-03/artifacts/replay.sh`）；
前置依赖与退出码见 §1 / §6.1。真实模型档另需环境变量
`V15_INT03_MODEL_NAME` / `V15_INT03_MODEL_ENDPOINT` / `V15_INT03_MODEL_API_KEY`
（只走环境变量，不进仓库）。

### 6.3 覆盖率

本包 `git diff` **不含 `app/` 生产源码**（仅 `app/tests/` 三个既有测试文件与
`backend/scripts/eval/fusion/**`）；`scripts/eval/**` 不在
`[tool.coverage.run] source=["app"]` 的覆盖率口径内 ⇒ **未新增 / 未降低 app 覆盖率门禁**。
