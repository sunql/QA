# Q4-A04 · verification ｜ 退化评估与 500 题名册准备（含 D-10 扩容）

**分支**：`feat/q4-a04-regression-500-roster`｜**基点/main**：`e3047a57`（本包已 merge main）｜**日期**：2027-01-01
**环境**：本地 worktree；`backend/.venv/bin/python`（3.12.16）；专用库 `localhost:5434 / qa_metadata_test_q4a04`（alembic 0235，仅查版本）；**未连接/未写 5433**；离线评测夹具（40/300/160 + 新 60/500/400）+ 上游产物只读。
**判定枚举**：PASS（准备/核对完成）/ BLOCKED（缺批准/缺授权）/ 待验 / FAIL。**不代签**。

## 1　命令、输入、预期、实测与退出码

| # | 项 | 命令 / 输入 | 预期 | 实测 | 退出码 | 判定 | 证据 |
|---|---|---|---|---|---|---|---|
| V01 | 环境基线 | `git status --short` / `rev-parse HEAD` / `branch` / `origin/main` / 5434 alembic | 分支正确、main `e3047a57`、alembic 0235 | 一致（见 log） | 0 | **PASS** | `evidence/06-env-baseline.log` |
| V02 | 扩容构建器 | `.venv/bin/python -m scripts.eval.build_fusion_expansion --check` | 60 题 / 500 名册 / 400 计划；配额全部命中原样；重复 0 | ok=true；issues=[]；expansionCases=60；roster500=500；fusionTotal=100；newByStratum={生产100,采购36,历史引用27,越权拒答25,规则冲突12} | 0 | **PASS** | `tools/q4a04_roster_prepare.py` 运行前构建器自检（本轮手工执行） |
| V03 | 名册准备 | `tools/q4a04_roster_prepare.py --candidate-sha <HEAD>` | 500 行；五类覆盖 500；去重 0；五键齐全 240 | 500 行；已批 28 / 待批 60 / 冲突 12 / 过期 0 / 缺依据 400；题号唯一 500；语义键唯一 500；五键齐全 240/缺 260 | 0 | **PASS** | `evidence/01-roster-prepare.log`；`artifacts/roster-500-candidate.csv` |
| V04 | 交集/去重/模式不计新增题 | 旧 40/300/160 + 新 60/500/400 | union 500；plans 400 = 100 × 4 | roster_rows_with_cases=100；cases_not_in_roster=[]；union=500；plans_rows=400；plans_unique_case_ids=100；唯一键 400 | 0 | **PASS** | `roster-500-summary.json#counts/#dedupe` |
| V05 | 五类审批状态 | 500 行逐题分类 | 5 类互斥主因覆盖 500 | 28 / 60 / 12 / 0 / 400 = 500 | 0 | **PASS** | `artifacts/roster-500-categories.csv` |
| V06 | 五分层与 D-10 配额 | domain→分层映射；D-10 配额 | 生产 100 等 5 层全部命中 | 采购 180 / 生产 100 / 规则冲突 90 / 历史引用 65 / 越权拒答 65；新增配额 gap 全 0 | 0 | **PASS** | `artifacts/roster-500-strata.csv` |
| V07 | 融合题证据来源 | 100 道融合题 `evidence_refs` | ≥100 融合题有证据来源；前缀可追溯 | 融合 100（旧 40 + 新 60）；93 题有引用（7 deny 按契约无引用）；14 个来源前缀均可追溯且可核 | 0 | **PASS（缺口已定量）** | `artifacts/fusion-evidence-map.csv` |
| V08 | 旧夹具未改 | `git status` / 旧夹具 SHA | 旧 `cases/roster/plans.jsonl` 未修改 | `git status` 无旧夹具变更；旧资产由 main 带入（28 approved） | 0 | **PASS** | `evidence/06-env-baseline.log` |
| V09 | 退化基线盘点/审查表 | `q4a04_degradation_judge.py review` | 6 基线；32/112/160 键审查表；判据/输入摘要 | 基线 6（可评估 3 / 不可评估 3）；review 32 行 + 28x4 112 行 + 40x4 160 行；criteria v2；inputs 含 A05/A01/全部夹具 SHA | 0 | **PASS** | `evidence/02-degradation-review.log`；`artifacts/degradation-*` |
| V10 | 退化判定自测（A01 32 键） | `judge --baseline A01_CURRENT --candidate 05-judge-selftest-candidate.csv` | 3 类退化被识别并归因；基线哈希不变 | keys_degraded=3（correct_to_wrong=1 value_mismatch / over_privilege_leak=1 cross_org_leak / stale_citation=1 citation_anchor_mismatch）；baseline_unchanged=true | 1（有退化，符合预期） | **PASS** | `evidence/05-judge-selftest.{json,csv,log}` |
| V11 | 退化判定自测（A05 112 键） | `judge --baseline A05 per-row-results --candidate 07-a05-judge-selftest-candidate.csv` | 3 类退化被识别；基线哈希不变 | keys_degraded=3（同三类）；baseline_unchanged=true；其余 109 键 none | 1（有退化，符合预期） | **PASS** | `evidence/07-a05-judge-selftest.{json,csv,log}` |
| V12 | 小样本负例验证 | `q4a04_degradation_judge.py small-sample` | 11 项全 PASS | **11/11 passed** | 0 | **PASS** | `evidence/03-small-sample.log`；`artifacts/small-sample-negative.json` |
| V13 | 既有 CLI 门禁 | `validate_cases`（40 / 100）；`p1_09_review precheck/manifest/sets/score(空)` | 40 校验通过；100 校验通过；precheck 0；manifest 0；sets 0；score 空 1 | 40 题通过；100 题通过（28 approved/12 rejected/60 candidate）；precheck exit 0（28 已批）；manifest exit 0（批准 28）；sets exit 0（预跑 40 / 正式 28 / 排除 12 not_approved）；score 空 exit 1（evaluated 28 / missing 112） | 0/0/0/0/0/1 | **PASS** | `evidence/04-existing-cli-gates.log` |
| V14 | 新增单测 | `pytest app/tests/unit/test_q4_a04_roster_expansion.py` | 全绿 | 见 `logs/pytest.log`（14 passed） | 0 | **PASS** | `logs/pytest.log` |
| V15 | 既有相关单测 | `test_p1_09_cases / test_p1_09_review_gate / test_v14_a04_recompute / test_v152_a02_formal_plan / test_v15_int03_*` | 与变更前一致（无回归） | 见 `logs/pytest.log` | 0 | **PASS** | `logs/pytest.log` |
| V16 | 静态检查 | `ruff check` 改动 py；`git diff --check` | 无错误 | 见 `logs/commands.log` | 0 | **PASS** | `logs/commands.log` |
| V17 | G5 阻断结论 | 验收 1 | 未达 500 或融合不足 100 ⇒ 明确阻断 G5 | 名册 500（缺口 0）；融合 100（缺口 0）；**非驳回融合 88 < 100（缺 12）**；候选题干 400 缺真值 ⇒ 阻断 G5 | 0 | **PASS** | `roster-500-summary.json#g5_blockers` |

## 2　失败与不确定项（如实记录）

1. **非驳回融合题 88 < 100**：D-10 口径「40 + 60 = 100」，其中旧 40 含 12 道驳回题（D-11/D-17 剔除）⇒ 有效可评融合题 88。若 G5「至少 100 道融合题」按**非驳回**计，仍缺 12 道替换题。默认口径：融合题总数按 D-10 原文 40+60=100、驳回 12 另账；**业务若要求非驳回 ≥100，需另补 12 道**（调整 `EXPANSION_FUSION_BY_STRATUM` 并重建）。
2. **60 道新融合题为 candidate**：真值可复算、证据可追溯，但**未经业务签核、未绑定 model_ref** ⇒ 不进正式计分集；`待批=60`。
3. **400 道候选题干缺真值/证据**：旧 260 + 新 140，均为 `pending`，不可进入正式计分（`缺依据=400`）。
4. **A05 正式基线 G2 不通过**：通过 2/112（1.79%），引用 4.00%；失败归因见 A05 `deliverables/defects.md`（评测接线 / 题库契约 / 评分器误判）。A06 退化裁决须在 A05 修复后按新候选重锁重跑。
5. **B06 300 题语义集 unknown**：空集，不可判；不影响本包名册口径，但阻断 G3。
6. **五维去重缺 260**：旧 260 候选题干无 role/snapshot/口径版本字段（历史数据只读，未回填）；新 200 均具备五维。
7. **五分层映射**：`数据异常→规则冲突`、`追问继承→历史引用` 为 A04 映射，D-10 配额在该映射上落位。
8. **「过期」为 0**：28 题签核 `review_valid_until=2027-07-01` 未到期、指纹一致；过期阈值（快照龄期）业务未定。
9. **未查 5433**：授权/角色事实引用 D01 只读快照；本包未重新连 5433。

## 3　负面用例（必须「不发生」的事）

| # | 否定用例 | 期望行为 | 实测 |
|---|---|---|---|
| N01 | 把新融合题当已批 | 不得计入已批准 | 60 题全 `candidate`；`approved_count=28` 仅旧 28 题 |
| N02 | 把四模式执行次数算作新增题 | 唯一题按 case_id | plans-500 400 行 → 唯一题 100 |
| N03 | 拆分同题/换名复制凑 500 | 同域语义键唯一 | 500 语义键唯一；validateCases 100 题 0 重复 |
| N04 | 代签 / 改已签核 28 题 | 不签、不改 | 新题 `reviewer_ref=null`；旧 28 题未改 |
| N05 | 改旧名册/旧题库 | 历史名册只读 | 旧 `cases/roster/plans.jsonl` 未改；roster-500 前 300 行与旧名册逐行一致 |
| N06 | 手写真值 | 真值可复算 | 全部由夹具 / golden.json 推导；单测断言复算值 |
| N07 | 把 unknown/空集写 0 或通过 | 不判过 | small-sample 11/11；B-300 unknown；B-500 not evaluable |
| N08 | 写 5433 | 不写 | 未连接 5433；仅查 5434 版本 |
| N09 | 合并/推 main/开 PR | 不做 | 无 push/PR |
| N10 | 泄露密钥 | 脱敏 | 证据/产物仅 SHA 与字段名，无凭据 |
