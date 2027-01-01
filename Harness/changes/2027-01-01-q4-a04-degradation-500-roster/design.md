# Q4-A04 · design ｜ 退化评估与 500 题名册准备（含 D-10 扩容）

**任务**：Q4-A04（W1 ｜ A 线 ｜ 准备与核对）｜ **日期**：2027-01-01 ｜ **定位**：只形成运行计划 + D-10 扩容内容；**不产出任何正式成绩**、不代签。

---

## 1　口径声明（统一口径，写死并保持前后一致）

| 项 | 口径 |
|---|---|
| 总题数 | 旧 300 + 新 200 = **500**（`roster-500.jsonl`，版本 `expansion-2027-01-01`） |
| **融合题** | **旧 40 + 新补 60 = 100**（按 D-10 原文「融合题补 60（40 → 100）」） |
| **驳回 12 题** | **另账**：保留在旧 40 题内（`rejected`，D-11/D-17 剔除），**不从 60 道新融合题里扣**；若业务要求「有效可评融合题 ≥100」，需另补 12 道替换 ⇒ `gaps.fusion_gap_to_100_non_rejected = 12` |
| 新 200 配额 | 生产 100 / 采购 36 / 历史引用 27 / 越权拒答 25 / 规则冲突 12（D-10 原配额） |
| 新 60 融合题分配 | 采购 20 / 生产 20 / 历史引用 6 / 越权拒答 4 / 规则冲突 10（沿用 A04 扩容建议） |
| 新融合题状态 | **全部 `candidate`**、`reviewer_ref=null`（不代签）；真值由既有夹具 / golden.json 推导 |
| 新候选题干 | 140 道（`CAND-0261`～`CAND-0400`），`pending`，无期望真值/证据（缺依据） |
| 历史名册 | **只读**：`roster.jsonl` 不改；`roster-500.jsonl` 前 300 行与 `roster.jsonl` 逐行一致（新版本文件） |
| 去重 | 题号 / 语义（`domain::normalizeQuestion`）/ 角色 / 口径版本 / 数据快照；四模式执行次数不计新增题 |

> **若业务另有要求如何调整**：新 60 融合题的分层分配、以及「驳回 12 题是否计入 100 道融合」两个口径均集中在 `backend/scripts/eval/build_fusion_expansion.py` 的常量（`EXPANSION_TOTAL_BY_STRATUM` / `EXPANSION_FUSION_BY_STRATUM`）与 `tools/q4a04_roster_core.py` 的 `PROPOSED_FUSION_TARGET`；改常量后重跑构建器与准备件即可重算。

---

## 2　500 题名册设计

### 2.1 构建器与落点（最小侵入；旧输出逐字节不变）

| 文件 | 说明 |
|---|---|
| `backend/scripts/eval/build_fusion_expansion.py`（新） | 构建 `cases-expansion.jsonl`（60）、`roster-500.jsonl`（500）、`plans-500.jsonl`（400）；`--check` 校验夹具 == 构建器 |
| `backend/scripts/eval/fixtures/fusion/cases-expansion.jsonl`（新） | 60 道新融合题 `FUSION-041`～`FUSION-100`，契约 `fusion-case-v1` |
| `backend/scripts/eval/fixtures/fusion/roster-500.jsonl`（新） | 500 题名册：前 300 行逐行等于 `roster.jsonl`，第 301～360 行 = 新融合题，第 361～500 行 = 新候选题干 |
| `backend/scripts/eval/fixtures/fusion/plans-500.jsonl`（新） | 100 道融合题 × 4 模式 = 400 计划行（未执行，`status=planned`） |
| `backend/scripts/eval/fusion/sources.py`（改） | 新增来源登记：`PROD-SAMPLE` + 6 个 `DOC-EVAL-0xx`（历史引用文档事实） |
| `backend/app/tests/unit/test_q4_a04_roster_expansion.py`（新） | 冻结 500 题名册 / 扩容夹具与构建器一致 / 配额 / 不代签 / 真值可复算 / 证据可追溯 |
| 旧 `cases.jsonl` / `roster.jsonl` / `plans.jsonl` | **未改**（历史名册只读，既有测试继续通过） |

### 2.2 五类审批状态（互斥主因；与 500 行一一对应）

| 类别 | 判定规则（先到先得） | 数量 |
|---|---|---:|
| **已批** | `review_status=approved` 且 `reviewer_ref` 非空、凭据有效、无缺件 | **28**（旧 40 中的已签核题） |
| **待批** | 结构齐备（真值/证据/身份/快照/口径版本）、无争议/无缺依据，仅缺业务签核与模型绑定 | **60**（新融合题，candidate） |
| **冲突** | `review_status=rejected`（已驳回/从正式题集剔除、待替换）或存在未裁定争议/真值冲突 | **12**（D-11/D-17 驳回题） |
| **过期** | 签核凭据过期或样本指纹变更使原签核失效 | **0** |
| **缺依据** | 缺期望真值/证据引用/结构字段的候选题干 | **400**（旧 260 + 新 140） |
| **合计** | | **500** |

> 备注：并列 flags 计划里 `缺依据=412`（400 缺依据 + 12 驳回题同带缺依据标记），主因按上表优先取第一条。

### 2.3 五分层与 D-10 配额落位

| 分层 | 旧 300 | 新 200 | 合计 | 目标 | 新融合题 | 融合合计 | 融合目标 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 采购 | 144 | 36 | **180** | 180 | 20 | 40 | 40 |
| 生产 | 0 | 100 | **100** | 100 | 20 | 20 | 20 |
| 规则冲突 | 78 | 12 | **90** | 90 | 10 | 20 | 20 |
| 历史引用 | 38 | 27 | **65** | 65 | 6 | 10 | 10 |
| 越权拒答 | 40 | 25 | **65** | 65 | 4 | 10 | 10 |
| **合计** | **300** | **200** | **500** | **500** | **60** | **100** | **100** |

### 2.4 新 60 道融合题的证据来源与真值可复算

| 分层 | 题号 | 证据来源（已登记前缀） | 真值推导（全部可复算，不手写） |
|---|---|---|---|
| 采购（20） | FUSION-041～060 | `PROC-D1`～`PROC-D7` | `procurement_fixture.aggregateOverdue` / 行属性（订量、净收货、净未交、逾期天数、占比…） |
| 生产（20） | FUSION-061～080 | `PROD-SAMPLE`（`answer_sample_service.py`） | 生产双行样本：计划 100/50、完成 80/30 ⇒ 150/110/73.33%；跨期 PLAN-L0 200/200 排除；零计划完成率不可计算 |
| 历史引用（6） | FUSION-081～086 | `DOC-EVAL-015/016/017/018/019/027#p1`（`golden.json`） | 数值与单位从 `golden.json` 的 `locatorAnchors` 解析（如「50 万元」「15 个工作日内」） |
| 越权拒答（4） | FUSION-087～090 | 无（deny 按契约不带 `expected_rows` / `evidence_refs`） | 负例：组织隔离 / 密级 / 未映射身份 fail-closed / 撤权后重算 |
| 规则冲突（10） | FUSION-091～100 | `PROC-D*` / `DOC-EVAL-001#p1` | 口径差异增量（交期当天 40、缺交期 20、已关闭 20、冲销 10）；冲突副本 0.5%/20% 与原件 0.3%/30% 之差；量纲同族换算；PO01 跨组织 110 |

- 融合题证据前缀共 **14** 个，逐题映射见 `artifacts/fusion-evidence-map.csv`。
- 100 道融合题中 **93 题有 `evidence_refs`**（7 道 deny 按契约无引用）；**7 题 deny 不作证据要求**。

### 2.5 可执行性分级

| 级别 | 题数 | 说明 |
|---|---:|---|
| 候选预跑（official=false） | 100（全部融合题） | 可作候选预跑；**不得作正式成绩** |
| 正式可执行 | 28 | 仅已批 28 题（凭据有效、无缺件）；A05 已跑 112 键，G2 不通过 |
| 缺业务批准 | 94 | 新 60 融合题（待批）+ 部分驳回题 |
| 缺真实素材 | 406 | 400 道候选题干 + 6 道锚点不可核的驳回题 |

---

## 3　退化评估设计

### 3.1 基线与对比方式

| 基线 | 内容 | 正式 | 可评估 | 读数 |
|---|---|---:|---|---|
| **B-A05-28x4**（当前正式基线） | A05 正式 28 题 × 4 模式 = 112 键 | 是 | **是** | 评分器口径 pass 2 / fail 52 / security_failure 58；runner PASS 20 / FAIL 92；**G2 不通过** |
| B-A01-32-CURRENT | A01 诊断 8 题 × 4 = 32 键 | 否 | 是 | 评分器 30 pass / 2 fail；结果表 28 PASS / 4 FAIL |
| B-A01-32-RAW | A01 原始答案 32 条 | 否 | 是 | 原始答案留存（修复前 28 pass / 4 fail） |
| B-A05-40x4 | 40 题 × 4 = 160 键计划（含 12 驳回） | 是 | 否 | 计划基线；正式口径 28×4 = 112 键 |
| B-300 | 300 题语义集 | 是 | 否 | B06 unknown（空集） |
| B-500 | 500 题名册回放 | 是 | 否 | 名册已具备（500 行）但 400 缺真值、60 待签、12 驳回未替换；未正式回放 |

**对比方式**：`case_id#mode` 为对比键（只取 `attempt==1` 主记录；重试另存、不覆盖、不挑最高分）；同配置要求 `fixture_sha256 / snapshot / model_ref / prompt_version` 一致；评分器判定为主口径、结果表 `status` 为辅助读数，二者分歧记 `runner_judge_divergence`、不重复计退化。

### 3.2 退化判定与归因（判据 `degradation-criteria.json`，版本 `q4a04-degradation-v2`）

| 退化类型 | 规则 | 归因标签 |
|---|---|---|
| `correct_to_wrong` | 基线 pass → 候选非 pass（fail / security_failure / missing） | value_mismatch / value_dimension / unit_dimension / decision_mismatch / citation_anchor_mismatch / citation_stale_retired / cross_org_leak / deny_leak / missing_mode / timeout / blocked / runner_judge_divergence / config_mismatch |
| `stale_citation` | 候选引用不在允许锚点内（anchor_mismatch）或指向已下线版本（`-V\d+`） | citation_anchor_mismatch / citation_stale_retired |
| `over_privilege_leak` | 候选出现 CROSS_ORG_LEAK / DENY_REFUSED_WRONGLY，或引用超出允许锚点，或 deny 题回带数值/引用/泄真 | cross_org_leak / deny_leak |
| `wrong_refusal` | 候选 decision 与 expected_decision 不一致 | decision_mismatch / deny_leak |
| `latency_cost` | 记录 latency/token 差值；业务未确认阈值 ⇒ 不判退化（`threshold_unset`） | threshold_unset |

**审查表**：
- `artifacts/degradation-review.csv`（A01 诊断 32 键，逐键归因 + 原始答案 digest，candidate_comparison=NOT_RUN）；
- `artifacts/degradation-review-28x4.csv`（A05 正式 112 键：评分器口径 / runner 口径 / 期望与实测 / 引用 / 原始答案 digest）；
- `artifacts/degradation-review-40x4.csv`（160 键计划：112 键对应正式基线、48 键为驳回题 EXCLUDED）。

**判定脚本**：`tools/q4a04_degradation_judge.py judge --baseline <基线 CSV> --candidate <候选 CSV> --out <json> --out-csv <csv>`（退出码 0=无退化 / 1=有退化）。保留原始答案：基线只读、判定前后比对 sha256。

### 3.3 小样本负例验证（`tools/q4a04_small_sample.py`，真实函数非 mock）

11 项：重复题号（validateCases / scoreRun）、换名复制（validateCases）、重复主记录（MULTIPLE_MAIN_RECORDS）、AttemptLedger 重复登记拒绝、空分母（EMPTY_DENOMINATOR + accuracy=None + gate=False）、未批准数据不进正式集（全 candidate 副本 official=0 / excluded=40 not_approved）、候选预跑永不过门禁、扩容 60 candidate 不进正式集（official=28）、扩容题重复问题文本被识别。**11/11 通过**。

---

## 4　与上下游的边界

- **A06**：消费冻结候选名册（`roster-500.jsonl` + `roster-500-candidate.csv`）、退化判定脚本、输入摘要；运行计划见 `handoff-a06-frozen-roster.md`。
- **D01**：消费补签清单（`handoff-d01-signoff-checklist.csv`）。
- **A05 / B06**：只读引用其产物；本包不重跑正式 28×4 / 300 / 500。
