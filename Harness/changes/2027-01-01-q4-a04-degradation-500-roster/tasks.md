# Q4-A04 · tasks ｜ 退化评估与 500 题名册准备（含 D-10 扩容）

**任务**：Q4-A04（W1 ｜ A 线 ｜ 准备与核对）｜ **分支**：`feat/q4-a04-regression-500-roster`｜**日期**：2027-01-01
**交付依赖**：D01（已合入）；**下游**：A06。

## 1　任务书步骤 → 执行

| # | 任务书要求 | 状态 | 产出 / 证据 | 结论 |
|---|---|---|---|---|
| 1 | 按题号/语义/角色/口径版本/数据快照去重，列已批/待批/冲突/过期/缺依据五类 | **完成** | `artifacts/roster-500-candidate.csv`（500 行 × 32 列）、`roster-500-categories.csv`、`roster-500-summary.json` | 500 唯一题；重复 0；五键齐全 240；**已批 28 / 待批 60 / 冲突 12 / 过期 0 / 缺依据 400** |
| 2 | 按采购/生产/规则冲突/历史引用/越权拒答分层，写明 ≥100 道融合题证据来源 | **完成** | `roster-500-strata.csv`、`fusion-evidence-map.csv`、`cases-expansion.jsonl` | 采购 180 / 生产 100 / 规则冲突 90 / 历史引用 65 / 越权拒答 65；**融合题 100**（旧 40 + 新 60），93 题有证据引用（7 deny 按契约无引用） |
| 3 | 固定基线及候选对比方式，退化审查表；对正确转错/引用过期/越权漏出逐项归因，保留原始答案 | **完成** | `degradation-baselines.csv`、`degradation-review.csv`（32）、`degradation-review-28x4.csv`（112）、`degradation-review-40x4.csv`（160）、`degradation-criteria.json`、`degradation-inputs.json`、`q4a04_degradation_judge.py` | 基线 6 条（可评估 3：A01-32 / A05-28x4 等）；正式基线 B-A05-28x4（112 键，G2 不通过）；自测 3/3 类退化被识别（A01 32 键 & A05 112 键各 1 次） |
| 4 | 小样本验证重复键、空集、未批准数据会被识别；只形成运行计划 | **完成（仅计划）** | `small-sample-negative.json`（11/11 通过） | 重复键/空集/未批准/候选预跑不判过/扩容候选不进正式集均被识别；正式 500 回放**未执行** |
| 验收 1 | 列出有效唯一数与缺口；未达 500 或融合不足 100 明确阻断正式 G5 | **完成** | `roster-500-summary.json#gaps/#g5_blockers` | 名册唯一 500（缺口 0）；融合 100（缺口 0）；**非驳回融合 88 < 100（缺 12）**；候选题干 400 缺真值 ⇒ **明确阻断正式 G5** |
| 验收 2 | 样本扩容有审批和版本；不能拆分同题或复制四模式凑数 | **完成** | `deliverables/approval-version-record.md`、`roster-500.jsonl`（版本 `expansion-2027-01-01`）、`roster-500-summary.json#dedupe` | D-10 授权（孙启琳 2027-01-01）；500 题语义键唯一、无四模式凑数（400 计划行 = 100 题 × 4）；历史名册只读 |
| 交接 1 | 给 A06 交冻结候选名册、退化判定脚本、输入摘要 | **完成** | `deliverables/handoff-a06-frozen-roster.md`；`roster-500.jsonl`；`roster-500-candidate.csv`；`degradation-inputs.json` | 500 行冻结候选名册（含 60 待批融合 + 400 缺依据题干）；A06 运行计划见交接件 |
| 交接 2 | 给 D01 交补签清单 | **完成** | `deliverables/handoff-d01-signoff-checklist.csv` | 逐项列缺什么/谁批/阻断等级/证据/下一步 |
| 回退 | 历史名册只读；新版按版本退回，保留审批记录 | **完成** | `rollback.md` | 旧 `cases/roster/plans.jsonl` 未改；新文件单独版本化；审批记录留存 |

## 2　D-10 扩容内容（本包补齐）

| 项 | 数量 | 落点 |
|---|---:|---|
| 新融合题（candidate，真值可复算） | 60（FUSION-041～100） | `backend/scripts/eval/fixtures/fusion/cases-expansion.jsonl` |
| 新候选题干（pending，无真值） | 140（CAND-0261～0400） | `roster-500.jsonl` |
| 新 200 题配额 | 生产 100 / 采购 36 / 历史引用 27 / 越权拒答 25 / 规则冲突 12 | `build_fusion_expansion.py` 常量 + 校验 |
| 新计划行 | 400（100 融合题 × 4 模式） | `plans-500.jsonl` |
| 新增来源登记 | `PROD-SAMPLE` + 6 个 `DOC-EVAL-0xx` | `scripts/eval/fusion/sources.py` |
| 新单测 | 14 用例 | `backend/app/tests/unit/test_q4_a04_roster_expansion.py` |

## 3　未完成 / 需下游承接（授权前置，非本包失败）

| 项 | 状态 | 责任角色 | 承接包 |
|---|---|---|---|
| 60 道新融合题业务签核 + 模型绑定 | 待业务（当前 candidate） | 五类业务签核角色 + QA 落账 | D01 / A06 |
| 400 道候选题干补真值/证据 | 待业务 + 素材 | 五类签核角色 + C 线 | D01 / D 总控 |
| 12 道驳回题替换或复评裁定 | 待业务 | 业务负责人 + 总控 | D01 / A06 |
| 正式基线修复（G2 通过） | 待 A05 回送缺陷修复后重跑 | A 线 | A05 |
| A06 500 题正式回放与退化裁决 | 待前置 | A 线 + 业务/安全 | A06（W5） |
| 五类业务签核角色平台身份（B03-ROLE） | 平台待建 | 平台管理员/安全负责人 | D01 / B03 |
| 获准模型端点（D03-MODEL）、评测身份（B03-CAND-VIS） | 待登记/指定 | 环境方 + A 线；业务建模人员 + C4 | D03 / B03 |
