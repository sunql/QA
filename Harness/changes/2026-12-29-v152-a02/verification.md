# A02 · 验证（verification）

> 环境：2026-12-29 · worktree `.worktrees/a02` · 分支 `feat/a02-fusion-roster-runner` · 基线 `d3d6731a`
> 纯离线：**未连 DB、未调模型、未生产写入**；单 pytest 经 `~/.qa-tools/qa_pytest_lock.py`。
> 本 worktree 无独立 `.venv`，沿用主检出 `backend/.venv/bin/python`（3.12）；下列命令从 `backend/` 执行。

```bash
VENV=/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/backend/.venv/bin/python
```

## 1. 单测（A02 计划闸门）

| 项 | 值 |
|---|---|
| 命令 | `python3 ~/.qa-tools/qa_pytest_lock.py $VENV -m pytest app/tests/unit/test_v152_a02_formal_plan.py -q` |
| 退出码 | `0` |
| 结果 | **43 passed**, 1 warning（pymilvus pkg_resources 弃用提示，与本包无关） |
| 原始日志 | `artifacts/pytest-a02.log` |

覆盖：160 唯一键干跑、计划文件逐键比对、未批准/重复/缺身份/缺快照/缺版本/缺模型版本/空规则集/缺锚点/
不可追溯来源、三类口径分离、统一开关冻结、目录覆盖拒绝、不代签纪律、产物形态。

## 2. 干跑（三类口径分别出目录、分别出统计）

原产物：`artifacts/dry-run/`；复验日志：`artifacts/reverify-console.log`（8 条命令逐条记退出码）。

| # | 口径 | 关键参数 | 退出码 | 题数 / 键数 | 产物 |
|---|---|---|---:|---|---|
| 1 | `formal40` | `--approved-rules ../Harness/changes/2026-12-27-v152-r13/approved-rules.json --candidate-version d3d6731a --model-ref Qwen3.8-27B-4bit --unified 0 --today 2026-12-29` | **3** | 40 / **160 唯一** | `artifacts/dry-run/formal40/`（`plan-keys.jsonl` 160 行、`plan-rows.jsonl` 160 行、`plan-blockers.csv` 141 条、`plan-summary.json`） |
| 2 | `diagnostic8` | 内置 8 题（6 采购数据 + 2 合同事实），不比对 plans | **3** | 8 / 32 唯一 | `artifacts/dry-run/diagnostic8/` |
| 3 | `explore` | `--plans ... --unified 1 --experiment-note "统一语义开关 1 新参数探索（非正式）"` | **3** | 40 / 160 唯一 | `artifacts/dry-run/explore/`（`official=false`） |

命令（以 formal40 为例）：

```bash
cd <worktree>/backend
$VENV -m scripts.eval.run_fusion_v15 --today 2026-12-29 \
  plan --profile formal40 \
  --out-dir ../Harness/changes/2026-12-29-v152-a02/artifacts/dry-run/formal40 \
  --plans scripts/eval/fixtures/fusion/plans.jsonl \
  --approved-rules ../Harness/changes/2026-12-27-v152-r13/approved-rules.json \
  --candidate-version d3d6731a --model-ref Qwen3.8-27B-4bit --unified 0
```

- formal40 计划本体 **成立**（`plan_integrity_ok=true`）；`refuse 0 / block 141`；阻断分布：
  `APPROVAL_INCOMPLETE×1, DISPUTE_OPEN×44, DISPUTE_LINKED×14, TRUTH_PENDING×51,
  CROSS_ORG_SCOPE×3, TRUTH_RECONFIRM×3, ANCHOR_NOT_VERIFIABLE×12, TRUTH_PLACEHOLDER×11,
  DISPUTE_MENTIONED×1, APPROVED_RULES_EMPTY×1`。
- 退出码 3 = **业务未签认**（业务批准 0/40 ⇒ 正式分母为空 ⇒ 不得计正式成绩）。**技术准备 PASS，业务签认 BLOCKED。**
- 160 键唯一性：`unique_key_count=160`，`case_count=40`，每题为 `{00,10,01,11}` 四键；复验 `/tmp` 输出同样 160 unique / 160。
- `mode_flags` 冻结：`00(0,0,0) / 10(1,0,0) / 01(0,1,0) / 11(1,1,0)`，`CHAT_DOC_CONTEXT_UNIFIED=0`。

## 3. 非法输入阻断（反例）

原产物：`artifacts/illegal/` + `artifacts/illegal-input-console.log`；复验：`artifacts/reverify-console.log`。

| 反例 | 构造（均基于 40 题题库副本） | 退出码 | 阻断码（摘要） | 产物 |
|---|---|---:|---|---|
| 未批准 | 原题库（`review_status=candidate`、`reviewer_ref` 空） | **3** | `APPROVAL_INCOMPLETE` + 争议/真值/锚点 block | `artifacts/illegal/unapproved/`（keys 照出 160） |
| 重复 | 41 行（`cases[0]` 追加一次） | **2** | `DUPLICATE_CASE_ID×1`、`DUPLICATE_PLAN_KEY×4` | `artifacts/illegal/duplicate/`（**不出键**） |
| 缺身份 | `cases[0].identity_ref=""` | **2** | `MISSING_IDENTITY` | `artifacts/illegal/no-identity/`（不出键） |
| 缺锚点 | `cases[0].evidence_refs=[]`（answer 题） | **2** | `MISSING_ANCHOR_REF`（另有 `MISSING_EVIDENCE_REF`） | `artifacts/illegal/no-anchor/`（不出键） |
| 空规则集（路径缺失） | 省略 `--approved-rules` | **2** | `APPROVED_RULES_PATH_MISSING` | `artifacts/illegal/empty-rules/` |
| 空规则集（R13 空表） | 指向 R13 `approved-rules.json`（`rules: []`） | 3（含于 formal40 干跑） | `APPROVED_RULES_EMPTY`（block） | `artifacts/dry-run/formal40/` |
| 覆盖既有目录 | 向已有 `plan-summary.json` 的目录再跑（无 `--resume`） | **2** | `RUN_DIR_NOT_EMPTY`；**目录零改动** | `artifacts/illegal-input-console.log` 反例 6 |
| 统一语义开关未冻结 | 正式口径 `--unified 1` | **2** | `UNIFIED_SWITCH_NOT_FROZEN` | `artifacts/illegal/unified-not-frozen/` |

补充反例（单测覆盖）：缺快照 `MISSING_SNAPSHOT`、缺候选版本 `VERSION_UNDECLARED`、
缺模型版本 `MODEL_REF_UNDECLARED`、引用无登记来源 `SOURCE_UNTRACEABLE`、
锚点不可核 `ANCHOR_NOT_VERIFIABLE`（block，退出码 3）。

## 4. 名册 / 状态表复核

| 项 | 实测 | 证据 |
|---|---|---|
| 名册 40 行 × 26 列 | 40 题全覆盖；`pre_run_ran=是` 仅 FUSION-013/014 | `roster-map.csv` |
| 占位 | 11 行全部 `BLOCKED` | `placeholders-status.csv` |
| 争议 | 12 行：10 `待业务确认` + 2 `BLOCKED`（Q1 数据域缺金额/锚点；Q9 锚点不可核+占位） | `disputes-status.csv` |
| 问题追踪 | 23 行（O-1～O-18 + R17-N1/N2 + A02-N1/N2/N3），均含 `task_id` / `test_case` | `o-issues-tracking.csv` |
| 生成器重放 | `roster-map.csv` / `placeholders-status.csv` 两次生成字节一致；`disputes-status.csv` 为本次新增两列 | `tools/build_roster_map.py` |
| 输入未被改 | 题库/名册/计划/金标 SHA 与 R17 `freeze-manifest.json` 逐字一致 | `baseline.md` §2 |

## 5. 逐项验收登记

| 验收项 | 实测值/结果 | 证据路径 | 状态 |
|---|---|---|---|
| 干跑生成 160 个唯一计划键 | 40 题 × 4 模式 = 160 唯一键，计划本体成立 | `artifacts/dry-run/formal40/plan-keys.jsonl` | **PASS** |
| 未批准阻断 | 退出码 3，`APPROVAL_INCOMPLETE` | `artifacts/illegal/unapproved/` | **PASS** |
| 重复阻断 | 退出码 2，`DUPLICATE_CASE_ID` + `DUPLICATE_PLAN_KEY` | `artifacts/illegal/duplicate/` | **PASS** |
| 缺身份阻断 | 退出码 2，`MISSING_IDENTITY` | `artifacts/illegal/no-identity/` | **PASS** |
| 空规则集阻断 | 退出码 2（路径缺失）/ 3（R13 空表） | `artifacts/illegal/empty-rules/`、`artifacts/dry-run/formal40/` | **PASS** |
| 缺锚点阻断 | 退出码 2（引用空）/ 3（锚点不可核） | `artifacts/illegal/no-anchor/`、`artifacts/dry-run/formal40/` | **PASS** |
| 不覆盖旧证据 | 退出码 2 且目录零改动 | `artifacts/illegal-input-console.log` 反例 6 | **PASS** |
| 四组开关 + 统一语义开关冻结 0 | `plan-summary.json.mode_flags` | `artifacts/dry-run/formal40/plan-summary.json` | **PASS** |
| 三类口径分别出目录与统计 | diagnostic8 / formal40 / explore 各自目录，非正式口径 `official=false` | `artifacts/dry-run/**` | **PASS** |
| 不复用 int-03 `replay.sh` | 未改动；plan 闸门取代；A02-N2 登记 | `o-issues-tracking.csv`、R17 `freeze-manifest.json` | **PASS** |
| 名册/争议/占位/O 追踪表 | 40 / 12 / 11 / 23 行 | `roster-map.csv`、`disputes-status.csv`、`placeholders-status.csv`、`o-issues-tracking.csv` | **PASS** |
| 业务签认（批准人/时间/范围/规则/真值版本） | 批准 0/40；12 争议 0 裁定；11 占位 0 签 | `disputes-status.csv`、`placeholders-status.csv` | **BLOCKED**（等 D01 授权 / D03 签认，A02 不代签） |
| 正式 40×4 运行与成绩 | 0 / 160 条记录 | R17 `freeze-manifest.json`；A02 不执行 | **NOT_RUN**（等业务签认；A04 正式跑） |
| A03 执行接线（40×4 逐键执行） | `generate` 仍只产 8 题 | `o-issues-tracking.csv` A02-N1 | **分派 A03** |

## 6. 未做 / 明确不越线

- 未代签任何题、未裁定任何争议、未改写任何期望值或分母；
- 未调用模型、未连 DB、未写 5433、未跑正式 40×4；
- 未改 `cases.jsonl` / `roster.jsonl` / `plans.jsonl` / `golden.json` / R17 归档 / `replay.sh`；
- 正式驱动 `generate` 的 40×4 执行接线留 A03；`/tmp` 复验目录不属于交付证据。
