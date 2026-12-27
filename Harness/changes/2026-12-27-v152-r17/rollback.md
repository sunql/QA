# R17 · 回退与移交（rollback / T08）

> 本包**只改评测层 3 个文件 + 1 个既有测试文件**；**未改题库、未改名册、未改业务答案、未改迁移、未触碰生产**。
> 归档目录 `Harness/changes/2026-12-27-v152-r17/` 独立于代码，回退代码不影响证据。

## 1. 回退项一览

| # | 回退项 | 影响面 | 回退方式 |
|---|---|---|---|
| R-1 | 新增 `backend/scripts/eval/fusion/approved_rules.py` | 仅被下面两处引用 | 删除文件 |
| R-2 | `backend/scripts/eval/fusion/v15_commands.py`：`_loadApprovedRules` 委托新模块；01 差异分支文案 | `diff` 命令；无批准来源仍 `UNTRACEABLE`（exit 1），有批准来源 `SAME` + `rule_trace` | `git checkout fe2fe77e -- backend/scripts/eval/fusion/v15_commands.py`（注意：会同时移除新模块引用，需一并回退 R-1） |
| R-3 | `backend/scripts/eval/fusion/v15_runner_docs.py`：`ruleTraceOf` 委托新模块 | `generate` 主记录 `rule_trace` | `git checkout fe2fe77e -- backend/scripts/eval/fusion/v15_runner_docs.py` |
| R-4 | `backend/app/tests/unit/test_v15_int03_roster.py`：+`TestApprovedRulesSource`（10 节点） | 仅测试 | `git checkout fe2fe77e -- backend/app/tests/unit/test_v15_int03_roster.py` |
| R-5 | 归档目录 `Harness/changes/2026-12-27-v152-r17/**` | 无运行时影响 | 保留（审计要求，**不回退**） |

**总回退**（代码回到基线，归档保留）：

```bash
cd <worktree>
git revert --no-edit 6f590c7b      # 或：git checkout fe2fe77e -- \
  # backend/scripts/eval/fusion/approved_rules.py \
  # backend/scripts/eval/fusion/v15_commands.py \
  # backend/scripts/eval/fusion/v15_runner_docs.py \
  # backend/app/tests/unit/test_v15_int03_roster.py
```

⚠️ 回退后：`--approved-rules` 回到旧的宽松解析（裸字符串列表也会被当已批准）⇒ 若 R13 已回填对象格式，`rule_trace` 会写成 Python dict repr。**R17.T05 的 UNTRACEABLE 保证需要本提交保留。**

## 2. 上一获准名册引用（未变 ⇒ 无需恢复）

| 项 | 当前引用 | SHA-256 | 本包是否改动 |
|---|---|---|---|
| 实际名册（approved-roster） | `Harness/changes/2026-12-27-v152-int-03/artifacts/approved-roster.csv` | `944b9bb99327a6c5d8ce13b6864b898d64d4a6ac4e0792962dfa9b4c7b0a9d9d` | ❌ 未改（R17 recheck 字节一致） |
| 题库 cases | `backend/scripts/eval/fixtures/fusion/cases.jsonl` | `0e4dcf1cee53797367b03aaf429fbd0b45a0000100807e5e27b41da80845a649` | ❌ 未改 |
| 名册 roster | `backend/scripts/eval/fixtures/fusion/roster.jsonl` | `287282b80175bf5a96e21ea4916425c1573b27d13c49799030b5ed0ebb4ae593` | ❌ 未改 |
| 计划 plans | `backend/scripts/eval/fixtures/fusion/plans.jsonl` | `f49d308d5f9e2c76b4b3b33c1f9ae67648faaebaeb5a5fc5278f25ac0ccdfce8` | ❌ 未改 |
| 检索金标 golden | `backend/scripts/eval/golden.json` | `58ce7af5adb1809823e1e655045f898721282cb5d332e6ca738295792ce34867` | ❌ 未改 |

> R17 **未产出新的获准名册**（批准 0）⇒ 上一获准名册引用保持 int-03 的 `approved-roster.csv`（40 行，批准 0，G2 不可签）。
> 若未来业务签核/裁定后产出新名册，应另立目录与版本，**不覆盖**本归档。

## 3. 无效评分的隔离与历史保留

| 项 | 处置 | 证据 |
|---|---|---|
| 候选集评分 | `official=false`；退出码 3；`score.json` 位于 `artifacts/recheck/`，**不在正式评分目录** | `artifacts/recheck/score.json` |
| 正式评分 | 未生成（批准 0 ⇒ 正式分母为空） | `verification.md` §3 C05/C06 |
| 历史记录 | int-03 全部产物只读引用，哈希未变（`runs.jsonl` `0d15dd2c…`、`mode-results.csv` `e33283c2…`、`score.json` `fd3399b1…`） | 本文件 §2 + `run-index.csv` |
| 失败/缺失保留 | 8×4 记录中 FAIL 2 条保留；38 题 NOT_RUN 以占位行保留（不写 0） | `artifacts/run-integrity.json`、`recheck/mode-results.csv` |
| 业务答案 | **零写入**（未改题库/名册/计划/业务表；未连 5433；未执行写工具） | `git status`、`baseline.md` §1 |
| 越权/泄露 | 本轮未发现；若发生 ⇒ 立即停止相关路径并保留审计（不回滚撤权） | `score.json` securityFailures=0；J04 零泄露 |

## 4. 运行期状态恢复

| 状态 | 本包是否改变 | 说明 |
|---|---|---|
| 增强开关（`CHAT_DOC_CONTEXT` / `_SQL` / `_UNIFIED`） | ❌ 未运行模型，未写进程环境 | 沿用 int-03 `finally` 复原语义 |
| 测试库 | 仅基线测试连接 `qa_metadata_test_v152_r17`（专用可销毁） | 可整体 DROP；**绝不动 5433 `qa_metadata`** |
| 模型配置 | 未触碰 | — |
| 文件系统 | 仅新增 `Harness/changes/2026-12-27-v152-r17/**` 与临时 `/tmp/r17-*` | 可删临时文件 |
| 迁移 | 零迁移（head 仍 `0233`） | — |

## 5. 回退演练判据（回退后必须保持一致）

| 用例 | 期望 |
|---|---|
| `backend/app/tests/unit/test_v15_int03_{generation,roster,dedupe,degradation}.py` | 回退后 **103 passed**（少 10 个新节点）；保留提交时为 113 passed |
| `backend/app/tests/integration/test_v15_int03_fusion.py` | **18 passed, 1 skipped** |
| `run_fusion_v15 diff --approved-rules <R13 空表>`（回退前） | 退出码 0；SAME 18 / NA 6；`rule_trace` 空 |
| `git diff --check` | 退出码 0 |
| 归档目录 | 不受代码回退影响，哈希不变 |

## 6. 不回退的东西

- ❌ 不回滚撤权（若发现越权/泄露 ⇒ 保留审计，**不回滚撤权**）；
- ❌ 不补造题目凑 160 条（批准不足不补造）；
- ❌ 不降门槛 / 不改阈值（`DEFAULT_THRESHOLDS` 0.90/0.95 保持建议值，未转为正式门槛）；
- ❌ 不代签 G1～G5、不代签 40 题、不代裁定 12 项争议。

## 7. 移交（R18 与业务）

| 对象 | 移交内容 | 路径 |
|---|---|---|
| **R18 总控** | 评测侧基线证据 + 正式 40×4 前置清单 + L2.06 技术状态（候选预跑，正式未跑）；`run-index.csv` 可直接定位原运行 | 本目录、`run-index.csv`、`scorecard.md` |
| **业务负责人** | 待签单：40 题签核 + 12 项争议裁定 + 获准规则登记 + 015～020 锚点确认 | `pending-signatures.md`、`pending-signatures.csv`、`disputes.csv` |
| **C 线** | 015～020 原件版本/锚点/授权缺口（不补造页码） | `anchors.csv`、`o-issues-ledger.csv` R17-N1 |
| **A04（题库）** | O-6 量纲互斥 / O-7 breakdown / O-8 单位词表 / O-9 模式期望 | `o-issues-ledger.csv`、`scorecard.md` |
| **A03 / C 线（引用）** | O-5 引用粒度（文档级 vs 页级） | `scorecard.md` §2.3 |
| **L3（D3/B4）** | 同题版错答、原运行、整改后新运行（待验）、唯一变化因素、不受影响题、模型变更单列 | `l3-handoff.md`、`l3-handoff.csv` |
| **B5** | 新增 10 个 unit 节点（既有文件）⇒ 判定是否重算 CI 基线 | `baseline.md` §6、`verification.md` §5 |
