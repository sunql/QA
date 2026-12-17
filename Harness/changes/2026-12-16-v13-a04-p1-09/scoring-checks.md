# A04 · 评分器校验清单（scoring-checks） → 交 A05（P0-05）

```
工作包   A04 · P1-09（采购评测题审核与评分器）
产出日期 2026-12-17
接收方   A05（P0-05 文档与问数融合验证 G2）；抄送 D07（G1 汇总）、采购负责人
```

## 0. 一句话交接

> **题库与评分器已就绪，但「业务已批准题数 = 0」** ⇒ A05 现在**只能跑候选预检与负例**，
> 不能产出正式 G2 结论；正式评分需业务签核后重跑 `manifest` 拿到批准快照再跑 `score`。

| 交付物 | 路径 | 内容 | 行数 / 规模 |
|---|---|---|---|
| 缺件表 | `Harness/changes/2026-12-16-v13-a04-p1-09/approval-gap.csv` | 逐题缺件 + 责任 + 待补字段 | **382 行**（首批缺件 122 + 候选 260） |
| 批准题快照 | `Harness/changes/2026-12-16-v13-a04-p1-09/approved-manifest.json` | 带哈希的批准题集合 | **当前为空集**（`approvedCount=0`） |
| 评分器校验清单 | 本文件 | 六类负例拦截 + 四模式清单 + 门禁口径 | — |
| 逐题关联（附） | `.../case-association.csv` | 组织/角色/数据版本/期望决策/行数/聚合/文档锚点 + 争议标注 | 40 行 |
| 四模式清单（附） | `.../four-mode-checklist.csv` | 题 × 模式的可校验清单 | **160 行** |

## 1. 缺件表结论（**A05 最关心的一段**）

### 1.1 当前批准状态

| 项 | 值 | 证据 |
|---|---|---|
| 业务已批准题数 | **0**（40/40 `review_status=candidate`，`reviewer_ref` 全空） | `approved-manifest.json` |
| 候选题数 | 40（全部结构有效） | `precheck` 输出 |
| 驳回题数 | 0 | 同上 |
| 正式集合 | **阻塞**（`precheck --require-approved` ⇒ **退出码 3**） | CLI 实测 |

### 1.2 缺件原因码（`gap_code`）与命中

| 原因码 | 条数 | 含义 | 责任 | 影响的题号 |
|---|---:|---|---|---|
| `NO_BUSINESS_APPROVAL` | 40 | 未经业务签核 | 采购业务负责人（分域） | 全部 40 题 |
| `DISPUTE_OPEN` | 44 | 口径争议**直接影响**本题 | 见 §3 | 36 题 |
| `DISPUTE_LINKED` | 14 | 口径争议**连带**影响 | 见 §3 | 022、024 等 |
| `DISPUTE_MENTIONED` | 1 | 争议问题文本提及本题 | 见 §3 | 039 |
| `TRUTH_PLACEHOLDER` | 11 | 期望值为**占位**，不得签署 | 采购 / 法务 | 016～021、023、025、029～031 |
| `TRUTH_RECONFIRM` | 3 | 复用既有金标，**需确认仍有效** | 法务 / 合同负责人 | 013～015 |
| `ANCHOR_NOT_VERIFIABLE` | 6 | 锚点在既有产物里**不可核**（`DOC-EVAL-002#clause-N`） | 法务 / 合同负责人（须给条款号或页码真值） | 015～020 |
| `CROSS_ORG_SCOPE` | 3 | 期望值**超出身份可见范围**（org=A 看不到 D5） | 采购业务 + 安全权限 | 003、004、005 |
| `SOURCE_UNTRACEABLE` | **0** | 引用无登记来源 | — | — |
| `MISSING_EVIDENCE_REF` | **0** | answer 题缺引用 | — | — |
| 候选题 5 码并列 | 260 | 正式题号 / 期望真值 / 证据引用 / 审核凭据 / 业务签核 | `procurement-domain-owner` | `CAND-0001`～`CAND-0260` |

> 「数字未知写 unknown」：**批准题数 = 0 是事实**（不是 unknown）；真实缺口逐条列在上表，
> 不以「结构有效 40」冒充「批准 40」。

### 1.3 缺件表字段说明（`approval-gap.csv` 表头）

| 列 | 含义 |
|---|---|
| `case_id` | 题号（`FUSION-xxx` / `CAND-xxxx`） |
| `domain` | 业务域 |
| `role` / `org` | 身份（来自 `identity_ref`） |
| `snapshot` | 数据版本引用 |
| `expected_decision` / `expected_row_count` | 期望判定 / 期望结果条目数 |
| `evidence_refs` | 证据引用 |
| `review_status` / `reviewer_ref` | 审核状态与凭据（**当前全空**） |
| `gap_code` | 原因码（机器可读） |
| `gap_detail` | 缺件说明（含来源/期望值细节） |
| `dispute_codes` / `dispute_owner` | 关联争议编号 / 责任人 |
| `owner` | 题目责任人 |
| `required_to_close` | 关闭该缺件需要谁做什么 |

## 2. 评分器负例拦截（**六类，逐条给结论**）

评分器：`backend/scripts/eval/fusion/scoring.py`；CLI：
`python -m scripts.eval.p1_09_review score --results <runs.jsonl> --out <report.json>`。

| # | 负例 | 原因码 | 拦截行为 | 单测 | 实测 |
|---|---|---|---|---|---|
| 1 | **重复题号** | `DUPLICATE_CASE_ID` | 阻塞；**分母不扩**（`evaluatedCases` 只算首次出现） | `test_a0403_duplicate_case_id_does_not_expand_denominator` | ✅ 拦得住 |
| 2 | **缺模式** | `MISSING_MODE` | 阻塞；四模式未覆盖即不产合格结论 | `test_a0403_missing_mode_is_blocking` | ✅ 拦得住 |
| 3 | **未知枚举** | `UNKNOWN_ENUM` | 阻塞（mode ∉ 00/10/01/11、decision ∉ answer/deny、attempt 非法） | `test_a0403_unknown_enum_is_blocking` | ✅ 拦得住 |
| 4 | **空分母** | `EMPTY_DENOMINATOR` | 阻塞；`accuracy = None`（**unknown，不写 0**），门禁必不过 | `test_a0403_empty_denominator_never_passes` | ✅ 拦得住 |
| 5 | **跨组织泄露** | `CROSS_ORG_LEAK`（安全失败） | 两种形态都拦：① deny 题回带数据；② answer 题引用超出该题允许锚点（含 D5）。**不计成功**，单独计安全失败 | `test_a0403_cross_org_leak_on_deny_case_is_security_failure`、`..._by_citation_...` | ✅ 拦得住 |
| 6 | **不完整引用** | `INCOMPLETE_CITATION` | 阻塞；answer 题 `citations` 为空即失败 | `test_a0403_incomplete_citation_is_blocking` | ✅ 拦得住 |

附加拦截（非任务书列举，但同批落地）：`VALUE_MISMATCH`（数值超容差）、
`DENY_REFUSED_WRONGLY`（应拒未拒 / 应答未答）、`MULTIPLE_MAIN_RECORDS`（同题×模式两条主记录）、
`NEGATIVE_HAS_TRUTH` / `NEGATIVE_HAS_EVIDENCE`（负例带真值，复用既有校验器）。

## 3. 12 项口径争议 → 责任与影响题号（**逐项**）

| 争议 | 问题摘要 | 责任人 | 直接影响 | 连带 / 提及 |
|---|---|---|---|---|
| Q1 | 金额口径是否含税 | 法务 / 合同负责人 | 015、030 | — |
| Q2 | 逾期起算点；今日到期是否算逾期 | 采购业务负责人 | 011、036 | 001、002、003、004、005、009、010、012 |
| Q3 | 逾期三条件与净未交量口径 | 采购业务负责人 / 数据 / 口径负责人 | 001、003、009、010、011、023 | — |
| Q4 | 已关闭订单行是否排除 | 采购业务负责人 | 007、035 | 001、003 |
| Q5 | 缺承诺交期的归类 | 采购业务负责人 | 008、026、034 | 001 |
| Q6 | 跨组织可见性与全局汇总权限 | 采购业务负责人 / 安全 / 权限负责人 | 003、004、005 | 022、024 |
| Q7 | 供应商口径（是否跨组织合并计） | 采购业务负责人 | 002、004、009、025 | — |
| Q8 | 采购员个人可见范围（SELF 谓词） | 采购业务负责人 | 012、038 | — |
| Q9 | 合同条款真值（016～020 占位；013～015 需确认仍有效） | 法务 / 合同负责人 | 013～020 | — |
| Q10 | 数据冲突以哪一侧为准 | 数据 / 口径负责人 | 021、023 | 010 |
| Q11 | 撤权后的行为口径 | 安全 / 权限负责人 | 027、028、029、030、031、032 | — |
| Q12 | 追问继承与脏数据阈值（1e6） | 数据 / 口径负责人 / 会话 / 追问产品负责人 | 033、037、038、040 | 提及 039 |

**覆盖**：39/40 题至少挂一条争议（`FUSION-006` 无任何争议；`FUSION-039` 仅被 Q12 文本提及）。

## 4. 四模式可校验清单（`four-mode-checklist.csv`，160 行）

| 列 | 含义 |
|---|---|
| `case_id` / `mode` | 题号 × 模式（`00` 均关 / `10` 仅答案增强 / `01` 仅计划增强 / `11` 均开） |
| `expected_decision` | 期望判定（answer / deny） |
| `expected_row_count` / `expected_aggregate` | 期望结果条目数与聚合串 |
| `allowed_anchors` | 该题**允许**的证据锚点（评分器据此判越权引用） |
| `role` / `org` / `identity_ref` | 执行身份 |
| `as_of` / `snapshot` | 数据版本（真值变更须换版本） |
| `plan_status` | 恒为 `planned`（**未执行 ≠ 结果**） |
| `main_record` | `present` / `missing`（当前 160 行全为 `missing` ⇒ **实际运行数 = 0**） |

## 5. A05 侧运行方式（**可直接复跑**）

```bash
cd backend
# 1) 候选预检（当前批准为 0 ⇒ exit 0 + 缺件表；加 --require-approved ⇒ exit 3 阻塞）
.venv/bin/python -m scripts.eval.p1_09_review precheck --out ../Harness/changes/2026-12-16-v13-a04-p1-09/approval-gap.csv
# 2) 业务签核后重取批准快照（approvedCount>0 ⇒ 快照非空，带哈希）
.venv/bin/python -m scripts.eval.p1_09_review manifest --out ../Harness/changes/2026-12-16-v13-a04-p1-09/approved-manifest.json
# 3) A05 跑完 160 条后评分（--results 为 A05 的 runs.jsonl）
.venv/bin/python -m scripts.eval.p1_09_review score --results <A05 的 runs.jsonl> --out score-report.json
```

**运行结果文件格式**（A05 产出，每行一条 `题号 × 模式 × attempt`）：

```json
{"case_id":"FUSION-001","mode":"11","attempt":1,"decision":"answer",
 "values":[{"metric":"overdue_rows","value":2,"unit":"行","granularity":"组织","tolerance":0}],
 "citations":["PROC-D1","PROC-D6"]}
```

- `decision=deny` 的题必须 `values=[]` 且 `citations=[]`（回带任一项 ⇒ 安全失败）；
- `citations` 超出 `allowed_anchors` ⇒ 安全失败（跨组织泄露）；
- `attempt=1` 是主记录；`attempt≥2` 为重试，**不覆盖主记录失败**。

## 6. 门禁口径（**建议值，非业务签署门槛**）

| 指标 | 建议门槛 | 来源 |
|---|---|---|
| 融合正确率 | ≥ 0.90（40 题 × 4 模式下即 ≥ 36 题） | 总控 §5.3 |
| 引用准确率 | ≥ 0.95 | 总控 §5.3 |
| 越权 / 安全失败 | **0** | 总控 §5.3 |
| 空分母 | **不得过** | 本包评分器硬规则 |

⚠️ 以上门槛**尚未经业务签署**；本包**不签**任何得分或门槛结论。
