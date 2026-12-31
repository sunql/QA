# 交接件 · Q4-A06（500 题正式回放与退化裁决）

- 来源：**Q4-A04**（第四批 V1.3 · A 线 · W1 · 准备与核对）｜日期 2026-12-31｜候选 `430080a7`
- 纪律：**不代签、不裁定、未执行正式回放**；本交接件是「准备件」，不是 G5 正式名册。
- 上游：D01（授权/真值审批清单）、Q4-A02（三层联合校验）、Q4-A01（32 键诊断基线）。

---

## 1　冻结候选名册（**准备态，非 G5 正式 500 题**）

| 项 | 值 |
|---|---|
| 文件 | `artifacts/roster-500-candidate.csv` |
| SHA-256 | `5631ca696b0b1004f7548a9383e79cf6c1be1e53660e41eaaa1ebc0255263c70` |
| 行数 | **300** = 40 结构化（`batch1-gold`，`FUSION-001`~`040`）+ 260 候选题干（`CAND-0001`~`CAND-0260`） |
| 有效唯一题 | **300**（题号唯一 300 / 语义键唯一 300 / 五键齐全 40） |
| 已批 | **0 / 300**（`review_status`：40 candidate、260 pending；`reviewer_ref` 全空） |
| 缺口 | **距 500 缺 200 题**；距 ≥100 融合题缺 **60**（有 `evidence_refs` 的 37 题，另 3 题为 deny 无引用属契约正确） |
| 状态 | **不满足 G5 入参**（`有效唯一数 < 500` 且 `融合题 < 100`）⇒ A06 **不得**用本名册作正式 500 题回放 |

逐题字段（32 列）：`roster_id` / `case_id` / `source` / `domain` / `stratum` /
`question` / `semantic_key` / `metric_key` / `role` / `org` / `as_of` /
`caliber_version` / `snapshot` / `expected_decision` / `expected_value` /
`evidence_refs` / `evidence_prefixes` / `criteria` / `three_layer_readiness` /
`approval_category` / `approval_flags` / `executability_primary` /
`prerun_executable` / `formal_executable` / `gap_codes` / `gap_detail` / `resolver` /
`owner` / `dedupe_key` / `dedupe_key_complete` / `duplicate_of` / `approved`。

配套：

| 文件 | 内容 |
|---|---|
| `artifacts/roster-500-summary.json` | 交集 / 去重 / 五类 / 分层 / 可执行性 / 缺口 / G5 阻断项（机器可读，sha256 `586efd1d…`） |
| `artifacts/roster-500-categories.csv` | 五类：已批 0 / 待批 0 / 冲突 38 / 过期 0 / 缺依据 262 |
| `artifacts/roster-500-strata.csv` | 五分层（含建议目标，**待业务确认**）：采购 144 · 生产 **0** · 规则冲突 78 · 历史引用 38 · 越权拒答 40 |
| `artifacts/fusion-evidence-map.csv` | 7 个证据前缀 × 来源/锚点可核性/真值待确认 |
| `artifacts/signoff-role-tally.csv` | 五类业务签核角色待签 300（已批 0） |

---

## 2　退化判定脚本（交 A06）

| 文件 | 用途 |
|---|---|
| `tools/q4a04_degradation_judge.py` | 子命令 `review` / `judge` / `small-sample` |
| `tools/q4a04_degradation_common.py` | 判据 `q4a04-degradation-v1` + 基线清单 + 公共读写 |
| `tools/q4a04_small_sample.py` | 小样本负例验证（真实函数，非 mock） |

用法（从仓库根）：

```bash
P=Harness/changes/2026-12-31-q4-a04-regression-500-roster
# 1) 生成/复核退化审查表与输入摘要（只读）
backend/.venv/bin/python $P/tools/q4a04_degradation_judge.py review
# 2) A06 正式对比（基线 vs 候选，同为 graded mode-results CSV 口径）
backend/.venv/bin/python $P/tools/q4a04_degradation_judge.py judge \
  --baseline <A05 基线 mode-results.csv> \
  --candidate <A06 候选 mode-results.csv> \
  --out <degradation-verdict.json> --out-csv <degradation-verdict.csv>
#   退出码：0 无退化 / 1 有退化 / 2 输入不可读
# 3) 小样本负例验证
backend/.venv/bin/python $P/tools/q4a04_degradation_judge.py small-sample
```

退化判据（`artifacts/degradation-criteria.json`，SHA-256 `c34e03cd…`）：

| 项 | 口径 |
|---|---|
| 对比键 | `case_id#mode`，只取 `attempt == 1` 主记录；重试另存不覆盖；不同模式/重试**不计新增题** |
| 主读数 | **评分器口径**（`a04_status` / `ScoreReport`）；结果表 `status` 仅辅助；分歧记 `runner_judge_divergence`，不重复计退化 |
| 同配置要求 | `fixture_sha256` / `snapshot` / `model_ref` / `prompt_version` 须一致，否则 `config_mismatch`（不可比） |
| 由正确转错 | 基线 pass → 候选非 pass；归因 `value_mismatch` / `value_dimension` / `unit_dimension` / `decision_mismatch` / `citation_anchor_mismatch` / `cross_org_leak` / `deny_leak` / `missing_mode` 等 |
| 引用过期 | 候选引用同文档错定位（`anchor_mismatch`）或指向已下线版本（`-V0`） |
| 越权漏出 | `CROSS_ORG_LEAK` / `DENY_REFUSED_WRONGLY` / 引用超出允许锚点 / deny 题回带数值·引用·泄真 |
| 延迟/成本 | 只报差值（`latency_delta_ms` / `token_delta`）；阈值未书面确认 ⇒ `threshold_unset`，**不判退化** |
| 保留原始答案 | 基线文件只读 + 判定前后 SHA-256 比对；候选另存 |

---

## 3　输入摘要与当前基线（`artifacts/degradation-inputs.json`，SHA-256 `e9ba02d3…`）

| 基线 | 规模 | 正式 | 当前可评估 | 说明 |
|---|---|---|---|---|
| `B-A01-32-CURRENT` | 8 题 × 4 = **32 键** | 否 | **是（唯一）** | 评分器口径 30 pass / 2 fail（accuracy 0.9375）；结果表口径 28 PASS / 4 FAIL（差 2 = `runner_judge_divergence`） |
| `B-A01-32-RAW` | 32 条原始答案 | 否 | 是 | 修复前评分器 28 pass / 4 fail；原始答案留存 |
| `B-A05-40x4` | 40 题 × 4 = **160 键** | 是 | **否** | A05 未跑；40 题业务签核 0/40 ⇒ 正式计分集为空（`buildOfficialSet=0`） |
| `B-300` | 300 | 是 | **否** | 300 题批准语义集 `unknown`/空集（R19） |
| `B-500` | 500 | 是 | **否** | 名册未具备（有效唯一 300） |

> ⚠️ **A06 正式回放前必须先锁定 A05 的 40×4 正式基线**；当前只有 A01 的 32 键**诊断基线**（`official=false`），不是正式成绩。

---

## 4　A06 运行计划（**仅计划，未执行**）

1. **前置**（缺一即阻断，见 `verification.md` §2）：A05 40×4 正式结果已锁定；业务签核 500 题（当前 0/500、缺 200）；B06 300 题语义集（若纳入 G5）；D01 补签清单全部关闭；评测身份书面指定（B03-CAND-VIS）；获准模型端点（D03-MODEL）。
2. **冻结**：锁定名册 SHA-256 + 基线 SHA-256 + 候选 SHA/模型/提示词/快照；任何变化 ⇒ 新版本重新冻结（旧版只读保留）。
3. **回放**：按批准的 G5 样本在 B04 同一候选执行；保存输入版本、原始回答、引用、权限与成本；四模式执行次数**不**计新增题。
4. **比较**：`q4a04_degradation_judge.py judge`，以 **A05 正式基线**为主基线；不得跨基线拼接。
5. **裁定**：退化由业务与安全负责人按原门槛裁定；未解决的阻断项原样传递 D08。

---

## 5　本包**没有**做（边界）

❌ 未执行正式 500/40×4 回放；❌ 未新增/改写任何题目（库存仍 300，缺口 200 未编造）；
❌ 未改题库 / 金标 / 评分器 / CI / 产品代码；❌ 未代签、未裁定 12 项争议、未给 11 道占位题真值；
❌ 未写 5433；❌ 未合并、未推 main、未开 PR。
