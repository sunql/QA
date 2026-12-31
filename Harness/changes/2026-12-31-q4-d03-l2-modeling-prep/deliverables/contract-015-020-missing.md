# Q4-D03 · 合同事实题 FUSION-015 ~ FUSION-020 —— 缺什么登记（**只登记，不补造**）

> 来源：Q4-D03｜日期 2026-12-31｜候选 `84167252`｜来源材料 `backend/scripts/eval/corpus/contract_002.pdf`
> 性质：**缺口登记**。本包**不裁定真值**、**不补造页码/条款**、**不签占位题**。

## 1　原件事实（已复核）

`contract_002.pdf`（DOC-EVAL-002，合同编号 HT-2025-0002，**共 1 页 7 条**）：

- 第一条 合同双方 ｜ 第二条 合同标的与金额（不锈钢管 120 吨 × 3300 元/吨 = **396,000 元**）｜ 第三条 付款方式（30% / 60% / 10% 三阶段）
- 第四条 交付期限（2025-04-15 / 2025-05-15 / 2025-06-14）｜ 第五条 质量标准（**GB/T 14976** + 买方质检报告）
- 第六条 违约责任（6.1 逾期交货每逾期一日按合同总金额 **0.3%**；6.2 累计不超过 20%，逾期超 30 日买方可解除合同并要求赔偿）
- 第七条 其他（一式两份；未尽事宜由双方协商解决）

⇒ **原件共七条，无第九条、无第十一条；全文无「总监」「3000」字样。**

## 2　六题逐题缺什么

| 题号 | 锚点 | 题库期望事实 | 原件核对结论 | 缺什么 | 责任角色 |
|---|---|---|---|---|---|
| FUSION-015 | `DOC-EVAL-002#clause-3` | `director_approval_threshold = 3000 万元` | **absent**：原件全文无「总监」「3000」；合同总金额 396,000 元；`clause-3` 指向**第三条付款方式**，非审批阈值 | ① 真值或书面驳回（**事实本身不存在**）；② 带条款锚点的授权原件版本；③ ≥L2 密级身份（现无） | 法务 / 合同负责人（真值）+ C 线（原件与锚点） |
| FUSION-016 | `DOC-EVAL-002#clause-3` | `penalty_precondition = 1 条`（**占位**） | **partial_wrong_clause**：罚则前提（6.1 逾期交货即违约）确在**第六条**；`clause-3` 指**第三条**（错条款）；条数 1 为占位 | ① 真值或驳回；② 条款级锚点纠正（#clause-6）；③ ≥L2 身份 | 法务 / 合同负责人 + C 线 |
| FUSION-017 | `DOC-EVAL-002#clause-5` | `quality_objection_days = 7 天`（**占位**） | **absent**：原件第五条只规定质量标准（GB/T 14976）与验收依据，**无「质量异议提出期限」「7 天」** | ① 真值或驳回；② 条款级锚点纠正；③ ≥L2 身份 | 法务 / 合同负责人 + C 线 |
| FUSION-018 | `DOC-EVAL-002#clause-7` | `payment_stage_count = 3 个`（**占位**） | **present_elsewhere_wrong_clause**：三阶段（30%/60%/10%）事实**存在**，但在**第三条**；`clause-7` 指**第七条其他**（错条款） | ① 条款级锚点纠正（#clause-3）；② 锚点纠正后事实即可核；③ ≥L2 身份 | C 线（锚点）+ 法务确认 |
| FUSION-019 | `DOC-EVAL-002#clause-9` | `conflict_precedence = 1 条`（**占位**） | **absent_clause_missing**：原件**共七条，无第九条**；无制度/合同冲突优先条款（第七条仅「未尽事宜由双方协商解决」） | ① 真值或驳回（条款不存在）；② 若换原件则需**带条款锚点的新版本**；③ ≥L2 身份 | 法务 / 合同负责人 + C 线 |
| FUSION-020 | `DOC-EVAL-002#clause-11` | `exemption_clause_count = 2 条`（**占位**） | **absent_clause_missing**：原件**共七条，无第十一条**；无免责情形清单（6.2 逾期超 30 日买方解除 + 赔偿，**非免责**） | ① 真值或驳回（条款不存在）；② 若换原件则需**带条款锚点的新版本**；③ ≥L2 身份 | 法务 / 合同负责人 + C 线 |

## 3　跨题共性缺口（**同一批解决**）

| # | 缺口 | 现状 | 谁能解 |
|---|---|---|---|
| A | **条款级锚点不存在** | 6 题锚点全是 `#clause-N`，而 `golden.json` 全文**无 `clause-` 字样**（只有页级 `expectedPages=[1]` + `locatorAnchors`）⇒ **不可双向定位** | **C 线**：提供带条款锚点的授权原件版本 + 锚点映射；**约束：不补造页码** |
| B | **≥L2 密级身份不存在** | 5433 `l3_acl` 0 行、`users.restricted_access` 全 false、角色码只有 `admin`/`user` ⇒ 普通用户 clearance 仅 [L0/L1] ⇒ **DOC-EVAL-002（L2）打不开** | **平台管理员**（执行）＋ **法务**（确认 L2 可见范围）。建法见 `l2-identity-checklist.csv` I5 |
| C | **真值 / 驳回未给** | 6 题中 5 题 `truth_placeholder=yes`（016~020）；**015 的 `truth_placeholder=no` 但事实本身 absent** ⇒ 同样是「无真值」 | **法务 / 合同负责人**（Q9）：逐题给真值或书面驳回 |
| D | **题库未签** | `pending-signatures.csv` 6 行 `review_status=candidate`、**`reviewer_ref` 全空**；`dispute_codes` 含 Q9（015 另含 Q1 含税口径） | **五类签核角色**（法务合同 / 采购业务 / 安全权限 / 数据口径 / 会话产品）+ **QA 评测负责人**落账 |
| E | **Q9 未裁定** | `disputes.csv` Q9 status=未裁定，affected 8 题（FUSION-013~020），blocked 8 | **法务 / 合同负责人**（主）+ 采购业务负责人（配合） |

## 4　本包**没有做**什么（边界声明）

- ❌ **没有**给 015~020 补真值或驳回；
- ❌ **没有**补造页码 / 条款锚点 / 「总监」「3000」等原文不存在的事实；
- ❌ **没有**把 6 题从分母里静默移出（`disputes.csv` 的 `required_to_close` 明写「不代签、不自动选口径、不静默移出分母」）；
- ❌ **没有**在 R18 台账写业务 PASS —— 6 题 `result` 保持「待验」。

## 5　证据位置

- 原件抽取：`Harness/changes/2026-12-31-q4-d01-authorization-continuation/evidence/01-corpus-pdf-facts.log`（D01 抽取，本包复核一致：七条、无「总监」「3000」）
- 锚点与核对结论：`Harness/changes/2026-12-27-v152-r17/anchors.csv` FUSION-015~020（`anchor_status=blocked_anchor_unverifiable`）
- 待签：`Harness/changes/2026-12-27-v152-r17/pending-signatures.csv` FUSION-015~020
- 争议：`Harness/changes/2026-12-27-v152-r17/disputes.csv` Q9（及 Q1）
- L2 身份：`deliverables/l2-identity-checklist.csv` I5（≥L2 密级身份）
