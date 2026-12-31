# Q4-A04 · verification ｜ 退化评估与 500 题名册准备

**候选**：`430080a773c2ac21b1ff8854958c957dfb823460`（= main = origin/main）｜ **分支**：`feat/q4-a04-regression-500-roster`
**环境**：本地 worktree；`backend/.venv/bin/python`（3.12.16）；专用库 `localhost:5434 / qa_metadata_test_q4a04`（alembic **0235**，仅查版本）；**未连接/未写 5433**；离线评测夹具（40/300/160）+ 上游 A01/A02/D01 只读产物。
**判定枚举**：**PASS（准备/核对完成）/ BLOCKED（缺批准/缺授权，非本包失败）/ 待验 / FAIL**。缺证一律记「待验」并给补验条件；**不代签**。

---

## 1　命令、输入、预期、实测与退出码

| # | 项 | 命令 / 输入 | 预期 | 实测 | 退出码 | 判定 | 证据 |
|---|---|---|---|---|---|---|---|
| V01 | 执行基线核对 | `git status --short` / `rev-parse HEAD` / `log -1` / `origin/main` / `gh pr list` / 5434 `alembic_version` | HEAD=`430080a7`，工作区仅本包目录，origin/main 同 SHA，无在途 PR，alembic 0235 | 全部一致（见 `evidence/06-env-baseline.log`） | 0 | **PASS** | `evidence/06-env-baseline.log` |
| V02 | 名册准备 | `tools/q4a04_roster_prepare.py --candidate-sha 430080a7…` | 产出 300 行逐题名册 + 汇总 + 五类 + 分层 + 证据映射 + 签核盘点；题号唯一 300 | 300 行 × 32 列；唯一题号 300；无重复；`approved_count=0` | 0 | **PASS** | `evidence/01-roster-prepare.log`；`artifacts/roster-500-candidate.csv` |
| V03 | 40/300/500 交集 | 输入 `cases.jsonl`(40) / `roster.jsonl`(300) / `plans.jsonl`(160) | 40 ⊂ 300；并集 300（不 340）；plans 160 行 = 40 题×4 模式 | `roster_rows_with_cases=40`、`cases_not_in_roster=[]`、`union=300`、`plans_unique_case_ids=40`、`plans_rows=160`；**仓库内无 500 题名册** | 0 | **PASS** | `artifacts/roster-500-summary.json#counts/#five_hundred_roster` |
| V04 | 去重（题号/语义/角色/口径版本/快照） | 同上 | 0 重复；五键齐全仅 40（260 缺字段） | 题号重复 0；语义键重复 0；五键齐全 40；五键重复 0；260 `dedupe_key_complete=no` | 0 | **PASS** | `roster-500-summary.json#dedupe`；`artifacts/roster-500-candidate.csv` |
| V05 | 五类审批状态 | 300 行逐题分类（规则见 `design.md` §2.2） | 5 类互斥主因覆盖 300 | 已批 0 / 待批 0 / 冲突 38 / 过期 0 / 缺依据 262 = **300** | 0 | **PASS** | `artifacts/roster-500-categories.csv` |
| V06 | 五分层 | domain→五分层映射 | 覆盖 300；暴露生产分层缺口 | 采购 144 · 生产 **0** · 规则冲突 78 · 历史引用 38 · 越权拒答 40 = **300**；建议缺口 200 | 0 | **PASS** | `artifacts/roster-500-strata.csv` |
| V07 | 融合题证据来源 | 40 结构化题 `evidence_refs` | 逐前缀列出产物/锚点可核性/真值待确认；给出 ≥100 缺口 | 7 前缀 / 50 引用 / 37 题有引用（3 deny 无引用属契约正确）；**融合 40 < 100，缺 60**（有证据引用口径缺 63）；260 候选题 0 引用 | 0 | **PASS（缺口已定量）** | `artifacts/fusion-evidence-map.csv`；`roster-500-summary.json#gaps` |
| V08 | 可执行性分级 | 与 A02 三层口径一致（`design.md` §2.4） | 现在能跑（候选预跑）/ 只差环境账号 / 缺业务批准 / 缺真实素材 | 候选预跑 **40**；正式可执行 **0**；只差环境/账号 **0**（全局项）；缺业务批准 **34**；缺真实素材 **266**；距 500 缺 **200** | 0 | **PASS** | `roster-500-summary.json#executability`；`roster-500-candidate.csv` 三列 |
| V09 | 三层齐备度（A02 同口径） | 读 A02 `roster-matrix.csv` + 260 候选题 | 严格 0；证据链齐备未获准 6；不齐备 294 | `EVIDENCE_CHAIN_OK_BUT_NOT_APPROVED=6`；`INCOMPLETE=294`（34+260）；严格 0 | 0 | **PASS** | `roster-500-summary.json#three_layer_readiness_tally` |
| V10 | 退化基线盘点与审查表 | `tools/q4a04_degradation_judge.py review` | 盘点 5 条基线；32 键审查表 + 160 键计划表；判据/输入摘要 | 基线 5（可评估 2 条均同一 32 键：CURRENT/RAW；不可评估 A05-40×4/300/500）；32 行审查表；160 行计划表（8 partial / 152 NOT_EVALUABLE）；原始答案 digest 32/32 | 0 | **PASS** | `evidence/02-degradation-review.log`；`artifacts/degradation-*.{csv,json}` |
| V11 | 退化状态读数核对 | 读 A01 `rescore-after-review-fix/mode-results.csv` | 评分器 30 pass / 2 fail；结果表 28 PASS / 4 FAIL；归因 none 28 / value_dimension 2 / runner_judge_divergence 2 | 完全一致 | 0 | **PASS** | `artifacts/degradation-review.csv` |
| V12 | 小样本负例验证 | `tools/q4a04_degradation_judge.py small-sample`（真实 `scripts.eval.fusion.*`，非 mock） | 9 项全 PASS | **9/9 passed**（重复键 5 类、空集 1、未批准 2、候选预跑不得判过 1） | 0 | **PASS** | `evidence/03-small-sample.log`；`artifacts/small-sample-negative.json` |
| V13 | 既有 CLI 门禁读数 | `p1_09_review precheck` / `manifest` / `sets` / `score`（空结果） | precheck 3；manifest 0；sets 0；score 3 | precheck exit **3**（结构有效 40、已批 0、缺件 473）；manifest exit **0**（已批 0、空集 hash `e3b0c442…`、待补 260、预跑 40、正式 0）；sets exit **0**（预跑 40、正式 0、排除 40 `not_approved`）；score exit **3**（official=true、evaluated=0、`EMPTY_DENOMINATOR`、gate 不通过） | 3/0/0/3 | **PASS** | `evidence/04-existing-cli-gates.log` |
| V14 | 退化判定脚本自测 | `judge --baseline A01-current --candidate <合成退化样本>` | 3 类退化被识别并归因；基线哈希不变 | `keys_degraded=3`：`V15-ORG-A#00` 正确→错（value_mismatch）· `V15-ORG-A#01` 越权（cross_org_leak）· `FUSION-013#10` 引用过期（citation_anchor_mismatch）；基线前后 sha 一致 `true`；同输入自比 0 退化（exit 0） | 1（有退化，符合预期） | **PASS** | `evidence/05-judge-selftest.{json,csv,log}`；合成候选输入留存 `evidence/05-judge-selftest-candidate.csv` |
| V15 | 签核角色盘点 | `artifacts/signoff-role-tally.csv` | 五类角色 300 待签、0 已批 | 采购 90 / 法务 60 / 安全 40 / 数据 72 / 会话 38 = 300；已批 0；QA 落账 300 | 0 | **PASS** | `artifacts/signoff-role-tally.csv` |
| V16 | D01 补签清单 | `deliverables/handoff-d01-signoff-checklist.csv` | 逐项含总数/已具备/已批准/责任/下一步/阻断等级/证据 | 15 行：硬阻断 13 / 待补 2；与 D01 A-01/A-02/A-03/A-04/A-08 对齐 | 0 | **PASS** | `deliverables/handoff-d01-signoff-checklist.csv` |
| V17 | A06 交接件 | `deliverables/handoff-a06-frozen-roster.md` | 名册+脚本+输入摘要+运行计划+边界 | 齐全；名册 SHA `5631ca69…`；明确「非 G5 500 题」 | 0 | **PASS** | `deliverables/handoff-a06-frozen-roster.md` |
| V18 | G5 阻断结论 | 验收 1 | 未达 500 或融合 <100 ⇒ 明确阻断 G5 | `g5_blockers` 6 条：有效唯一 300<500（缺 200）；融合 40<100（缺 60，有引用 37）；40 题 0/40 已签；260 候选无字段；生产 0 题；12 争议/11 占位 0 | 0 | **PASS** | `roster-500-summary.json#g5_blockers` |
| V19 | 只读与无副作用 | `git status --short`；夹具 SHA；`git diff --check` | 仅本包目录新增；题库/名册/计划 SHA 不变；无 whitespace 错误 | `?? Harness/changes/2026-12-31-q4-a04-regression-500-roster/`；三夹具 SHA 与基线一致（`0e4dcf1c…` / `287282b8…` / `f49d308d…`）；`git diff --check` exit 0 | 0 | **PASS** | `evidence/06-env-baseline.log` |
| V20 | 脱敏 | 扫描 `artifacts/ evidence/ deliverables/` | 无口令/密钥/token 明文 | 仅命中 SHA-256 与 `prompt_tokens`/`completion_tokens` 字段名；无凭据 | 0 | **PASS** | 本包扫描命令（见下） |

脱敏扫描命令（只读）：

```bash
grep -rniE "api_key|password|secret|token=|[A-Za-z0-9_-]{32,}" <pkg>/artifacts <pkg>/evidence <pkg>/deliverables
```

---

## 2　失败与不确定项（如实记录；缺证记「待验」）

1. **500 题名册不存在**：仓库内无 500 题名册文件；现有最大名册 300 行。**缺 200 题未编造**。补验条件：业务 + D 总控提供 200 道新题（含生产域、≥60 融合证据来源）并冻结版本。
2. **融合题口径未书面确认**：本包以「结构化 40 题（`cases.jsonl`）」为融合题；260 候选题干属同一题库域但缺真值/证据 ⇒ 未计入。若业务把 260 题干也承认为融合候选，证据来源仍为 0（无 `evidence_refs`），≥100 的缺口口径会从 60 变 63（按有引用计）。补验条件：业务确认融合题定义与证据来源要求。
3. **五分层映射含 A04 提议**：`数据异常 → 规则冲突` 为建议映射；`生产` 分层 0 题；建议目标（500 总 / 100 融合）**非已批准口径**。补验条件：业务确认分层及目标分配。
4. **逐题口径版本字段缺失**：40 题仅全局 `contract=fusion-case-v1` + 文件指纹；260 题无。去重键中「口径版本」只能记全局版本。补验条件：业务书面确认去重键（A04-DEDUP）。
5. **「过期」当前 0 的口径依赖**：40 题 `as_of=2026-12-14` 距 2026-12-31 已 17 天，但快照有效期阈值未定义 ⇒ 不判过期。补验条件：业务给出有效期规则。
6. **退化基线不足**：当前仅 A01 32 键诊断（`official=false`，8 题×4 模式）；**A05 正式 40×4（160 键）未跑、业务签核 0/40 ⇒ 正式计分集为空**。补验条件：A05 完成后锁定正式基线；A06 才能签 G5 退化裁决。
7. **A01 两套读数的选择**：本包退化判定以**评分器口径**为主（30 pass / 2 fail），结果表（28 PASS / 4 FAIL）作辅助；`FUSION-014#10/#11` 的 `runner_judge_divergence` 单列、不重复计退化。若业务采用结果表口径，需在 A06 前书面确认。
8. **`degradation.py` 既存口径（非缺陷）**：`stale_citation` 在允许锚点不带定位时由 `CROSS_ORG_LEAK` 拦下（带定位时走 `CITATION_ANCHOR_MISMATCH`），既有单测已钉死 ⇒ 本包**不改**；若 A06 要求两类退化在原因码层分开，需单独立项（不属本包）。
9. **未查 5433**：授权/角色/规则事实引用 D01 2026-12-31 只读快照（同事务日），本包未重新连 5433。补验条件：如需当期复核，由 D01/B03 重跑只读快照。
10. **业务签核角色平台身份缺失**（D01 B03-ROLE）：`roles` 仅 admin/user，五类签核角色无可登录身份 ⇒ 纸面签核无法平台留痕。本包**不代建角色、不用 admin 顶替**，记「待建角色」。
11. **命名纪律**：`q4a04_degradation_judge.py` 复用 `scoring._citationStatus` 私有函数以保持与评分器同口径；若评分器重构该私有函数，脚本会显式报错（不静默）。补验条件：评分器版本升版时同步跑 `small-sample` + `judge` 自测。

---

## 3　负面用例（本包必须「不发生」的事）

| # | 否定用例 | 期望行为 | 实测 |
|---|---|---|---|
| N01 | 把候选题当「已批」 | 不得计入已批准 | `approved_count=0`；`approved` 列 300 行全 `no`；正式集 0（V13） |
| N02 | 把四模式执行次数算作新增题 | 唯一题按 case_id | plans 160 行 → 唯一题 40（V03） |
| N03 | 编造 200 道缺题凑 500 | 不得造题号/题干/真值 | 名册 300 行；`five_hundred_roster.status=NOT_PRESENT`（V03/V18） |
| N04 | 把 `unknown`/空集写 0 或通过 | `accuracy=None`、不判过 | `EMPTY_DENOMINATOR` + `accuracy=None` + `gate=False`（V12/V13） |
| N05 | 代签 / 用 admin 顶替业务签核 | 不签、不建角色 | 补签清单 0 已批；角色盘点标注 BLOCKED；`A04-ROLE` 记待建角色 |
| N06 | 改题库/金标/判据/CI/产品代码 | 不改 | 夹具 SHA 不变；`git status` 仅本包目录（V19） |
| N07 | 写 5433 共享库 | 只读或不动 | **未连接 5433**；仅查 5434 版本（V01） |
| N08 | 用 mock 替代真实验收 | 用真实函数 | `small-sample` 用 `scripts.eval.fusion.*` 真实函数（V12）；未造数据 |
| N09 | 把基线既有失败当作候选退化 | 只比较同键基线 vs 候选 | 无候选结果时 0 退化；`baseline_known_fail`/`report_layer_divergence` 单列（V10/V11） |
| N10 | 把不可评估的 40×4 写成可评估 | 显式 `NOT_EVALUABLE` | 160 行中 152 行 `no`、8 行 `partial（诊断基线，非正式）`（V10） |
| N11 | 把「记录存在」写成「已批准」 | 规则/角色/语义发布仅存在 | 引用 D01 的「仅存在 ≠ 已批准」；本包未把 semantic_release 等算批准 |
| N12 | 泄露口令/密钥 | 脱敏 | 扫描仅命中 SHA/字段名（V20） |
| N13 | 合并 / 推 main / 开 PR | 不做 | 无 git push / PR 操作 |

---

## 4　每包提交记录（05 表）

| 任务/条款 | 实际 SHA 与镜像 | 角色/数据/规则版本 | 命令、输入及预期 | 实际与退出码 | 证据链接 | 结论、责任人及复验条件 |
|---|---|---|---|---|---|---|
| Q4-A04 / 步骤 1（去重+五类） | `430080a7`（无镜像/无迁移） | 300 题名册（`roster.jsonl` `287282b8…`）；角色 5 类签核角色未建；规则 0 获准 | `q4a04_roster_prepare.py`；预期 300 行、0 重复、五类覆盖 300 | 300 行；重复 0；五键齐全 40；已批 0 / 待批 0 / 冲突 38 / 过期 0 / 缺依据 262；exit 0 | `artifacts/roster-500-candidate.csv`、`roster-500-categories.csv`、`evidence/01-roster-prepare.log` | **PASS（准备）**；已批需五类签核角色（待建）；复验条件：签核回写后重跑 |
| Q4-A04 / 步骤 2（分层+融合证据） | 同上 | 同上 | 同上；预期覆盖 300、给出融合缺口 | 采购 144 / 生产 0 / 规则冲突 78 / 历史引用 38 / 越权拒答 40；融合结构化 40、有引用 37、缺 60；exit 0 | `roster-500-strata.csv`、`fusion-evidence-map.csv` | **PASS（缺口已定量）**；业务补 200 题与 ≥60 融合证据来源；复验条件：新名册版本冻结后 |
| Q4-A04 / 步骤 3（退化评估） | 同上 | A01 32 键（8 题×4 模式，`official=false`） | `q4a04_degradation_judge.py review`；预期 5 基线、32 审查、160 计划 | 基线 5（可评估仅 A01 32 键）；审查 32；计划 160（8 partial/152 no）；原始答案 digest 32/32；exit 0 | `degradation-*.csv/json`、`evidence/02-degradation-review.log` | **PASS（准备）**；正式基线待 A05 40×4；复验条件：A05 结果锁定后跑 `judge` |
| Q4-A04 / 步骤 4（小样本负例） | 同上 | 40 题夹具 + 合成小样本 | `small-sample`；预期 9 项全过 | 9/9 passed；exit 0 | `small-sample-negative.json`、`evidence/03-small-sample.log` | **PASS**；复验条件：评分器升版时重跑 |
| Q4-A04 / 验收 1（G5 阻断） | 同上 | 300 题名册 | 校验有效唯一数与融合数 | 有效唯一 300 < 500（缺 200）；融合 40 < 100（缺 60）⇒ 阻断 G5；`g5_blockers` 6 条 | `roster-500-summary.json#g5_blockers` | **PASS（明确阻断 G5）**；责任人：业务 + D 总控 + 五类签核角色 |
| Q4-A04 / 验收 2（扩容审批与版本） | 同上 | 同上 | 校验无重复题/无四模式凑数/版本 | 模式 160=40×4；200 新题未获批未具备；建议目标待业务确认；去重键待书面确认 | `roster-500-summary.json#counts/#dedupe`；`handoff-d01-signoff-checklist.csv` | **PASS（缺口已列）**；复验条件：业务确认去重键与扩容审批 |
| Q4-A04 / 交接 A06 | 同上 | 候选名册 300 行；退化脚本；输入摘要 | 核对交接件与哈希 | 交接件齐全；名册 SHA `5631ca69…`；输入摘要 SHA `e9ba02d3…` | `deliverables/handoff-a06-frozen-roster.md`、`artifacts/degradation-inputs.json` | **PASS（交接准备态）**；A06 需先满足 §4 前置 |
| Q4-A04 / 交接 D01 | 同上 | 15 项补签清单 | 核对项数/状态 | 15 行：硬阻断 13 / 待补 2 | `deliverables/handoff-d01-signoff-checklist.csv` | **PASS（交接）**；D01 汇总回写 |

**上游依据**：Q4-A01（32 键诊断 + 原始答案）、Q4-A02（三层联合校验 / 40 题矩阵 / 14 不一致）、Q4-D01（审批与授权快照 / 补签清单）、R17（40 题待签/争议/锚点）、R19（300 unknown）、R18（G1–G5 阻断）。
**已复用成果**：上述产物只读引用，未重做、未改写。
**改动文件**：仅本包目录（`Harness/changes/2026-12-31-q4-a04-regression-500-roster/`）；无产品代码/测试/CI/迁移/题库改动。
**独立回退方式**：见 `rollback.md`（删除本包目录即回退；历史名册只读，新版按版本退回）。
**受影响下游**：Q4-A06（消费冻结候选名册/退化脚本/输入摘要）、Q4-D01（消费补签清单）、Q4-A05（参考 40 题/32 键读数口径）。
