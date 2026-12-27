# R17 · 设计（design）

> 分支 `feat/v152-r17` ← `fe2fe77e`｜2026-12-27｜本文件只写**本轮增量**的方案与取舍。
> 本包主体是**证据整理与锚点/争议清理**；代码改动仅限 R17.T05 的 `--approved-rules` 最小接入。

## 1. 本轮要解决的真问题

| # | 问题 | 处置 |
|---|---|---|
| ① | O-1～O-18 与 12 项争议混在一处，编号/口径未对齐 | 分开编号：`o-issues-ledger.csv`（O-1～O-18 + R17-N1/N2）与 `disputes.csv`（Q1～Q12） |
| ② | 40 题名册缺"逐题真值/误差/时区/权限/适用规则/引用/批准人/依据"的统一差异表 | `roster-diff.csv`（40 行 × 24 列）+ A04 快照对齐（cases sha 与 A04 manifest 一致） |
| ③ | 12 项争议无裁定台账（原题/冲突/可选解释/影响题号/责任人/结论日期/规则版本） | `disputes.csv`（12 行，**全部未裁定，不代签、不自动选口径**） |
| ④ | 015～020 锚点不可核且「不可答」只一句话 | `anchors.csv` 逐题核 授权/打开/原文事实/双向定位；013/014 回归 `DOC-EVAL-001#p1` 通过；015～020 阻断并交 C |
| ⑤ | `--approved-rules` 未按 R13 格式接入，无法保证"无批准来源记 UNTRACEABLE" | 新增 `fusion/approved_rules.py` + 两个消费点接入 + 10 单测 |
| ⑥ | 正式 40×4 待批准/待环境，但冻结项与复核证据未成表 | `artifacts/freeze-manifest.json`、`run-index.csv`、`artifacts/run-integrity.json`；只读审阅 `replay.sh` |
| ⑦ | L3 需要同题版错答/原运行/整改后新运行 | `l3-handoff.md` + `l3-handoff.csv`（原运行逐 executionId 可查；新运行待验） |

## 2. 关键决策

### 决策 1：不重生成既有证据；只做同基线离线复算

- int-03 证据 SHA `e3729816`，其 `feat/v152-a5` 评测代码与基线 `fe2fe77e` **逐字一致**（`git diff --stat feat/v152-a5 fe2fe77e -- backend/scripts/eval` 空）；R17 提交后 `feat/v152-a5..HEAD` 仅本包 3 文件（approved_rules 接入）。
- 只对**不依赖模型/DB**的命令（`roster` / `approved-roster` / `diff` / `degrade` / `score` / `mode-results`）在当前基线复算到 `artifacts/recheck/`，输出与 int-03 归档**字节一致**（`diff -q` 退出码 0）。
- 模型依赖证据（8×4 主运行、J04 撤权、conflict/nohit、ont08 建模）只读关联，不重跑、不覆盖。
- 未重跑模型原因：正式运行待批准/最终环境；且任务书禁止重生成已存在证据。

### 决策 2：`--approved-rules` 最小实现（不改评测算法与阈值）

新增 `backend/scripts/eval/fusion/approved_rules.py`（单一事实）：

- **只认 R13 形状**：`{"schemaVersion": ..., "rules": [{ruleCode, formalVersion, effectiveFromUtc, effectiveToUtc, approvedBy, source}, ...]}`；
- **六字段缺一不可**（非空）；`effectiveFromUtc < effectiveToUtc`，必须是 UTC（支持 `YYYY-MM-DD` 按 UTC 零点、带 `Z`/`+00:00` 的 ISO-8601），左闭右开（与 R13/`ai_application_rule_guard` 口径一致）；
- 空表 / 文件缺失 / 非法 JSON / 非 dict / 裸字符串列表（旧格式或草稿）/ 缺字段 / 非法有效期 ⇒ **空元组（fail-closed）**；
- `approvedRuleTrace(path)`：每条 `ruleCode@formalVersion|from=…|to=…|approvedBy=…|source=…`，无来源 ⇒ `""`。

接入点（仅两处，行为不变的部分不动）：

| 文件 | 改动 | 行为 |
|---|---|---|
| `fusion/v15_commands.py` | `_loadApprovedRules` 委托 `approvedRuleTraces`；01 差异分支文案明确 R13 来源 | 无有效规则 ⇒ 01 SQL 变化仍 `UNTRACEABLE`（exit 1）；有有效规则 ⇒ `SAME` 且在 `rule_trace` 记录六要素 |
| `fusion/v15_runner_docs.py` | `ruleTraceOf` 委托 `approvedRuleTrace` | 主记录 `rule_trace` 只写已批准规则追溯串；无批准来源为空 |

- **有意移除**旧的「裸字符串 list 也算获准规则」行为：按 R17.T05，它不满足「已批准来源」，必须 fail-closed；仓库内无测试依赖旧行为。
- **未改**：模式判定阈值、评分器 `scoring.py`、`DEFAULT_THRESHOLDS`、样本/题库、`generate` 流程、退出码语义。

### 决策 3：锚点核验用同一套归一化 + 真实原文，不补造页码

- 013/014：复用 `contract_fixture.verifyCorpusAnchor`（golden + `pypdf` 逐页归一化子串，与 `build_corpus._normalize` 同口径）⇒ hit p1；额外记录原文事实与量纲冲突（O-6）。
- 015～020：逐题查 `golden.json`（无 `clause-` 锚点）、查原件 `contract_002.pdf`（1 页七条）、按生产 `buildClearanceFilter` 判定授权（L2 ∉ 默认 `['L0','L1']`）、查 `document_catalog` 播种（无 DOC-EVAL-002）；
  - **缺源交 C 线**，**不补造页码**；
  - 6 题 `anchor_status=blocked_anchor_unverifiable`。
- 记录新发现 R17-N1（锚点/授权/缺事实）与 R17-N2（`_evalUser` 固定 purchaser、未按 identity_ref 的 `role=legal` 构造）。

### 决策 4：争议只登记不裁定

- `disputes.csv` 逐项列：原题、冲突、可选解释（A/B/… 源自审批册原文，不偏向任何选项）、影响题号、责任人、status=`未裁定`、结论/日期与规则版本/有效期**留空**。
- 未决不静默移出分母：批准仍为 0 ⇒ 正式分母为空（unknown，不写 0）。
- 无签字交待办，不代签。

### 决策 5：正式运行与 L3 复测列待验（不伪造 id）

- 40×4 正式运行 `NOT_RUN`（0/160）；`run-index.csv:formal-40x4`、`freeze-manifest.json:formalRun` 注明前置与复跑条件。
- L3 整改后新运行 `NOT_RUN`（0 条）；`l3-handoff.csv` 末行不给 sessionId/executionId（禁止伪造同一 runId）。

### 决策 6：复跑脚本只读审阅

`int-03/artifacts/replay.sh` 未修改（归档不可变），审阅发现记入 `freeze-manifest.json`：

1. `diff` 未传 `--approved-rules`（正式复跑须补）；
2. `|| echo` 吞掉步骤退出码（正式复跑须逐步记录）；
3. `rm -rf "$OUT"` 默认 `/tmp`（正式运行需新目录）；
4. 默认测试库指向 `qa_metadata_test_v152_a5`（正式运行须换当次独立库，禁 5433）。

## 3. 边界（明确不做的事）

| 项 | 本轮 | 理由 |
|---|---|---|
| 改题库 / 改名册 / 改计划 / 改 golden | ❌ | 题库是 A04 签核对象；改它会使批次身份失效 |
| 改评分器 / 阈值 / 模式算法 | ❌ | 任务书「不改评测算法与既有阈值」 |
| 新增/修改 alembic 迁移 | ❌ | 迁移头仍 `0233` |
| 重生成 int-03 证据 / 重跑模型 | ❌ | 代码同版本 + 禁止重生成 |
| 业务签核 / 裁定争议 / 签 G1～G5 | ❌ | 不代签；仅建台账与待签单 |
| 前端改动 / 生产操作 / push / 合并 | ❌ | 不在授权范围 |

## 4. 交付物结构

| 文件 | 内容 |
|---|---|
| `baseline.md` | 环境/SHA/输入/前置回执/复用/第一处差异/R17.Δ/测试节点清单 |
| `design.md` | 本文件 |
| `tasks.md` | T01～T08 逐项结果与证据 |
| `verification.md` | C01～C09 逐条 + 命令/退出码/测试/复算 |
| `rollback.md` | 回退面、名册引用、隔离与不回写、移交 |
| `summary.md` | 三判定、提交号、关键发现、阻塞与复跑条件 |
| `roster-diff.csv` | 40 题名册差异（真值/误差/时区/权限/规则/引用/批准人/依据） |
| `disputes.csv` | Q1～Q12 裁定台账 |
| `anchors.csv` | FUSION-013～020 锚点核验 |
| `o-issues-ledger.csv` | O-1～O-18 + R17-N1/N2（与 Q 分开编号） |
| `pending-signatures.csv` / `.md` | 待签单（40 题 + 争议 + 规则 + 锚点） |
| `scorecard.md` | 分子/分母/差距/NA/退化 |
| `run-index.csv` | 独立运行索引（含 NOT_RUN 正式行） |
| `l3-handoff.md` / `.csv` | L3 交接（错答/原运行/整改后待验） |
| `artifacts/` | `recheck/`、`anchors-verify.json`、`run-integrity.json`、`freeze-manifest.json` |
