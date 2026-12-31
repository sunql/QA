# Q4-A04 · tasks ｜ 退化评估与 500 题名册准备

**任务**：Q4-A04（W1 ｜ A 线 ｜ 准备与核对）｜ **候选**：`430080a7` ｜ **日期**：2026-12-31
**交付依赖**：D01（已合入，复用）；**下游**：A06。

---

## 1　任务书步骤 → 本包执行

| # | 任务书要求 | 状态 | 产出 / 证据 | 结论 |
|---|---|---|---|---|
| 1 | 按题号、语义、角色、口径版本及数据快照去重，列已批、待批、冲突、过期、缺依据五类 | **完成** | `artifacts/roster-500-candidate.csv`（300 行 × 32 列）、`roster-500-categories.csv`、`roster-500-summary.json#dedupe/#categories` | 唯一题 300（40 结构 + 260 题干）；重复 0；五键齐全 40；五类：已批 0 / 待批 0 / 冲突 38 / 过期 0 / 缺依据 262 |
| 2 | 按采购、生产、规则冲突、历史引用、越权拒答分层，明确至少 100 道融合题的证据来源 | **完成（有缺口）** | `artifacts/roster-500-strata.csv`、`fusion-evidence-map.csv` | 采购 144 · **生产 0** · 规则冲突 78 · 历史引用 38 · 越权拒答 40；融合结构化 40（37 有证据引用），**距 100 缺 60** |
| 3 | 固定当前基线及候选对比方式，形成退化审查表；对由正确转错、引用过期、越权漏出逐项归因，保留原始答案 | **完成（当前仅 A01 32 键可评估）** | `artifacts/degradation-baselines.csv`、`degradation-review.csv`（32 键）、`degradation-review-40x4.csv`（160 键）、`degradation-criteria.json`、`degradation-inputs.json`、`tools/q4a04_degradation_judge.py` | 可评估=32 键（评分器 30/2；结果表 28/4）；不可评估=A05 40×4(160)/300/500；当前无候选退化；原始答案 digest 32/32 |
| 4 | 以小样本验证重复键、空集和未批准数据会被识别；只形成运行计划 | **完成（仅计划）** | `artifacts/small-sample-negative.json`（9/9 通过）、`evidence/05-judge-selftest.*`、`deliverables/handoff-a06-frozen-roster.md` §4 | 重复键/空集/未批准均被识别；候选预跑永不判过；正式回放**未执行** |
| 验收 1 | 列出有效唯一数和缺口，未达 500 或融合不足 100 明确阻断正式 G5 | **完成** | `roster-500-summary.json#gaps/#g5_blockers` | 有效唯一 **300 < 500**（缺 200）；融合结构化 **40 < 100**（缺 60）⇒ **明确阻断正式 G5** |
| 验收 2 | 样本扩容有审批和版本，不能拆分同题或复制四模式凑数 | **完成（缺口已列）** | `roster-500-summary.json#counts`、`#dedupe`、`handoff-d01-signoff-checklist.csv` | 模式 160 行 = 40 题 × 4（唯一题 40）；200 新题**未获批未具备**；建议目标标注 `PROPOSED_PENDING_BUSINESS_APPROVAL`；去重键待书面确认（A04-DEDUP） |
| 交接 1 | 给 A06 交冻结候选名册、退化判定脚本及输入摘要 | **完成** | `deliverables/handoff-a06-frozen-roster.md`；`artifacts/roster-500-candidate.csv`（sha256 `5631ca69…`）；`tools/q4a04_degradation_judge.py`；`artifacts/degradation-inputs.json` | 名册为「候选冻结（准备态）」，非 G5 正式 500；A06 前置见交接件 §4 |
| 交接 2 | 给 D01 交补签清单 | **完成** | `deliverables/handoff-d01-signoff-checklist.csv`（15 项：硬阻断 13 / 待补 2） | 含 40/11/12/260/500/融合 100/生产/锚点/L2/模型/量纲/快照/去重/角色 |
| 回退 | 历史名册只读，新版按版本退回，保留审批记录 | **完成** | `rollback.md` | 名册/题库未改；只读快照 + 哈希；旧版按版本保留 |

---

## 2　上游依赖与复用边界

| 上游 | 复用内容 | 本包是否重做 |
|---|---|---|
| **Q4-D01**（已合入） | 40 题 0/40、12 争议 0/12、11 占位 0/11、300 unknown、500 0/500、真实角色仅 admin/user、`l3_acl=0`、`business_rule_set=0` | 不重查 5433；引用其产物并标注 |
| **Q4-A02**（已合入） | 40 题三层齐备度（6 证据链齐备未获准 / 34 不齐备）、14 条不一致、量纲 4 条、引用召回 14 键、规则层 API 链路 | 直接读 `roster-matrix.csv` 作三层口径；不重跑 |
| **Q4-A01**（已合入） | 32 键诊断读数两套口径（评分器 30/2 vs 结果表 28/4）、原始 32 条答案、归因标签 | 只读引用；作为当前唯一可评估基线 |
| 历史 R17 / R19 / R18 | `pending-signatures.csv`（40 行）、`disputes.csv`（12 项）、`semantic-accuracy.csv`（300 unknown）、`G1-G5.md`（500 题未具备） | 只读引用 |

---

## 3　开发范围核对（是否改代码）

- **未发现需要修改产品代码的明确缺陷** ⇒ **本包不改产品代码、测试代码、CI、迁移、题库、金标、判据**。
- 只读复核到的既有口径（非缺陷，不改）：
  - `scripts/eval/fusion/degradation.py`：`_EXPECTED_CODES[stale_citation] = "CROSS_ORG_LEAK"` 与 docstring 的 `CITATION_ANCHOR_MISMATCH` 看似不一致，但为**已登记口径**（允许锚点不带定位时旧文档号落在允许集合外 ⇒ 由 `CROSS_ORG_LEAK` 拦下；带定位时走 `CITATION_ANCHOR_MISMATCH`），既有单测 `test_v15_int03_degradation.py::test_anchoredAllowedAnchorYieldsAnchorMismatchCode` 明确断言 `stale.expectedCode == "CROSS_ORG_LEAK"` ⇒ **不是缺陷**，不改。
  - 重复键/空集/未批准拦截函数均实测有效（`small-sample-negative.json` 9/9 通过）⇒ 不需要新增闸门。
- 本包新增的只是**离线准备/评估脚本**（`tools/` 下，不落在 `backend/app/tests/` 与 CI 面内）与证据产物。

---

## 4　未完成 / 需下游承接（不是本包失败，是授权前置）

| 项 | 状态 | 责任角色 | 承接包 |
|---|---|---|---|
| 40 题签核 0/40、11 占位、12 争议 | 待业务 | 五类业务签核角色 + QA 落账 | D01 / A05 |
| 260 候选题补真值/证据/身份/快照/口径版本 | 待业务 + 素材 | 五类签核角色 + C 线（原件） | D01 / D 总控 |
| 补 200 题（含生产 100、融合 ≥60） | 待业务 + 总控 | 业务负责人 + D 总控 | D 总控 / A04 续办 |
| A05 40×4 正式基线 | 待执行 | A 线 | A05（W4） |
| 500 题正式回放 + 退化裁决 | 待 A05/B06/签核 | A 线 + 业务/安全 | A06（W5） |
| 五类业务签核角色平台身份（B03-ROLE） | 平台待建 | 平台管理员/安全负责人 + 业务负责人 | D01 / B03 |
| 获准模型端点（D03-MODEL）、评测身份（B03-CAND-VIS） | 待登记/指定 | 环境方 + A 线；业务建模人员 + C4 | D03 / B03 |
