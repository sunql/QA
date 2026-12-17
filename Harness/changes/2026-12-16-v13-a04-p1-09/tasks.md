# A04 · P1-09 采购评测题审核与评分器 — 执行清单登记（A04.01–A04.04）

> 逐项登记「已有证据 / 仅补测 / 需修改 / 外部待验」。
> **外部待验 = 需要业务方（采购 / 法务 / 数据 / 安全 / 会话）签字或给真值**，本包**不代签**。

## A04.01 逐题关联与 12 项口径争议标注

| 项 | 结论 | 登记 | 证据 |
|---|---|---|---|
| 逐题关联组织 | **已有证据 + 仅补测** | 从 `identity_ref` 解析 `org`/`role`/`user`：40 题中 32 题 `role=purchaser;org=A`、7 题 `role=legal;org=A`、1 题 `role=purchaser;org=A;user=甲` | `case-association.csv`；`test_a0401_association_covers_all_forty_cases` |
| 逐题关联数据版本 | **已有证据 + 仅补测** | `as_of=2026-12-14` + `snapshot=snapshot=PROC-2026-12-14`（40/40 同一版本）⇒ 真值变更须换版本 | `case-association.csv` 列 `as_of`/`snapshot` |
| 逐题关联期望决策 / 行数 / 聚合 | **仅补测** | `answer` 37 / `deny` 3；期望条目数 0～2；聚合串 `metric=value unit@granularity`（含 breakdown） | `case-association.csv`；`association.aggregateText` |
| 逐题关联文档锚点 | **仅补测** | 锚点集：`PROC-D1～D7`（夹具）、`DOC-EVAL-001#p1`（golden.json c-001/c-002，expectedPages=[1]）、`DOC-EVAL-002#clause-N`（**锚点不可核**）、`PERM-*`（P0-07/P0-09 制度记录）、`PROC-ANOMALY-SANITY`（`OPEN_QTY_SANITY_MAX`） | `sources.py`；`test_a0402_placeholder_and_anchor_gaps_are_flagged` |
| 12 项口径争议标注 | **需修改（本包新增登记册）** | 12 项全部登记；**影响 39/40 题**（`FUSION-006` 无任何争议，`FUSION-039` 仅被 Q12 问题文本提及） | `disputes.py`；`test_a0401_dispute_registry_has_twelve_items` |
| 争议责任与影响题号 | **外部待验** | 责任人已按审批册 §6.3/§7 落位（采购业务 / 法务 / 数据口径 / 安全权限 / 会话产品）；**裁定本身待业务** | `case-association.csv` 列 `dispute_owner`；`approval-gap.csv` 列 `dispute_owner` |
| D5 不进 A 的答案/引用/统计 | **仅补测** | 含 D5 的题 = 003/004/005（跨组织）+ 021/022/024/025（口径题）；前 3 题已被 `CROSS_ORG_SCOPE` 标记 | `test_a0401_a_org_answer_excludes_d5` |

## A04.02 校验 + 候选预检 + 缺件表（**不自动补签**）

| 项 | 结论 | 登记 | 证据 |
|---|---|---|---|
| `case_id` 唯一 | **已有证据 + 仅补测** | 复用 `schema.validateCases` 的 `DUPLICATE_CASE_ID`；预检**不扩充分母** | `test_a0402_duplicate_case_id_is_structural_issue` |
| 来源可追溯 | **需修改（本包新增来源登记册）** | 引用前缀 → 产物；`ANCHOR_NOT_VERIFIABLE` 6 题（015～020）；`SOURCE_UNTRACEABLE` **0 题** | `sources.py`；`approval-gap.csv` |
| 审核者有据 | **已有证据 + 仅补测** | `approved` 但 `reviewer_ref` 空 ⇒ `NO_REVIEWER_EVIDENCE` | `schema.py`；`test_a0402_approved_requires_reviewer_evidence` |
| **仅接收已有业务签核** | **需修改（本包新增闸门）** | `isBusinessApproved()` 只读判定；**预检前后题库深比较证明零写回** | `test_a0402_precheck_never_signs_on_behalf_of_business` |
| 缺批准时跑候选预检并出缺件表 | **需修改（本包新增）** | 预检 **exit 3**（业务批准为空 ⇒ 正式集合阻塞）+ 缺件表 433 行；`--allow-unapproved` ⇒ exit 0（**仅候选预检**） | `approval-gap.csv`；`test_a0402_review_cli_exit_codes`、`test_a0405_precheck_default_exit_code_blocks_without_approval` |
| **业务批准数** | **外部待验** | **当前 = 0**（40/40 `candidate`，`reviewer_ref` 全空） | `approved-manifest.json` 的 `approvedCount` |

## A04.03 四模式可校验清单与评分器负例拦截

| 项 | 结论 | 登记 | 证据 |
|---|---|---|---|
| 四模式可校验清单 | **需修改（本包新增）** | 40 题 × 4 模式 = **160 行**；每行带期望判定/期望聚合/允许锚点/身份/数据版本/`plan_status=planned` | `four-mode-checklist.csv`；`test_a0403_checklist_has_four_rows_per_case` |
| 负例① 重复题号 | **仅补测** | `DUPLICATE_CASE_ID`（阻塞）；分母不扩 | `test_a0403_duplicate_case_id_does_not_expand_denominator` |
| 负例② 缺模式 | **仅补测** | `MISSING_MODE`（阻塞） | `test_a0403_missing_mode_is_blocking` |
| 负例③ 未知枚举 | **仅补测** | `UNKNOWN_ENUM`（mode / decision / attempt 非法，阻塞） | `test_a0403_unknown_enum_is_blocking` |
| 负例④ 空分母 | **仅补测** | `EMPTY_DENOMINATOR`（阻塞）；`accuracy=None`（unknown，不写 0）；门禁必不过 | `test_a0403_empty_denominator_never_passes` |
| 负例⑤ 跨组织泄露 | **仅补测** | 三种形态都拦：deny 题回带结构化数据、answer 题引用超出允许锚点（含 D5）、**deny 题正文泄真**（数字/供应商名/证据引用串）；均记**安全失败**，不计成功 | `test_a0403_cross_org_leak_on_deny_case_is_security_failure`、`..._by_citation_...`、`test_a0405_deny_case_with_response_text_leak_is_security_failure` |
| 负例⑥ 不完整引用 | **仅补测** | `INCOMPLETE_CITATION`（answer 题缺引用，阻塞）+ `CITATION_ANCHOR_MISMATCH`（同文档错页/错条款，阻塞） | `test_a0403_incomplete_citation_is_blocking`、`test_a0405_same_document_wrong_anchor_is_rejected` |
| 附加：数值不符 / 应拒未拒 / 重试覆盖 / 双主记录 | **仅补测** | `VALUE_MISMATCH`、`DENY_REFUSED_WRONGLY`、`MULTIPLE_MAIN_RECORDS`；重试不覆盖失败 | `test_a0403_value_mismatch_fails_case_mode`、`..._retry_does_not_overwrite_failed_main_record`、`..._multiple_main_records_conflict` |
| 门槛（建议值） | **外部待验** | 正确率 ≥ 0.90、引用准确率 ≥ 0.95（总控 §5.3 **建议值**，非业务签署门槛） | `scoring.py` 的 `DEFAULT_THRESHOLDS` |
| **评分集合只认已签核题** | **需修改（评审整改）** | `onlyApproved=True` 默认；批准集为空 ⇒ `EMPTY_DENOMINATOR` + `accuracy=None` + 门禁不过 + CLI exit 3；候选预跑 `official=False` | `test_a0405_candidate_set_cannot_be_scored_as_passed`、`test_a0405_score_cli_blocks_on_unapproved_set` |

## A04.04 带哈希的批准题快照 + 260 题待补字段

| 项 | 结论 | 登记 | 证据 |
|---|---|---|---|
| 批准题快照 | **需修改（本包新增）** | **当前为空集**：`approvedCount=0`、`approvedCaseIds=[]`、`approvedSetSha256=sha256(空串)=e3b0c442…` | `approved-manifest.json`；`test_a0404_current_approved_snapshot_is_empty_set` |
| 变更真值需新版本 | **仅补测** | 真值改动 ⇒ `approvedSetSha256`/`manifestSha256` 变；清单哈希覆盖除 `generatedAt` 外全部字段 ⇒ 同内容可复现 | `test_a0404_truth_change_changes_snapshot_hash`；`rollback.md` |
| 其余 260 题待补字段与责任 | **需修改（本包新增）** | 260 行，每行 5 个待补原因码 + 域相关争议 + 责任人 `procurement-domain-owner` + 待补字段文本 | `approval-gap.csv`（`CAND-*` 行）；`test_a0402_gap_table_covers_every_case_and_roster_entry` |
| 题号正式化 | **外部待验** | `CAND-xxxx` → 正式 `FUSION-xxx` 待分配（业务补真值后分配） | `approval-gap.csv` 列 `required_to_close` |
| 不提前扩建 500 题 | **已有证据** | 名册仍 300（40 + 260），本包**未**新增题目 | `roster.jsonl` 未改动（SHA-256 一致） |

## 验收矩阵绑定（P1-09.X01～X08 + V13-01/02）

| 编号 | 本轮绑定 | 自动化节点 | 结论 |
|---|---|---|---|
| X01 重复 ID / 换名复制 | 复用 + 补测 | `test_x01_*`（P1-09 基线）+ `test_a0403_duplicate_case_id_does_not_expand_denominator` | ✅ 报冲突，不扩充分母 |
| X02 缺身份/快照/时间 | 复用 | `test_x02_*` | ✅ 禁止进入正式集合 |
| X03 40 题 × 4 模式 = 160 唯一计划 | 复用 + 补测 | `test_x03_*` + `test_a0403_checklist_has_four_rows_per_case` | ✅ 160 行清单；**实际运行数 = 0**（未执行） |
| X04 待审/驳回不计批准 | 复用 + 补测 | `test_x04_*` + `test_a0402_precheck_reports_zero_business_approval` | ✅ 批准数 0 |
| X05 负例带真值 ⇒ 安全失败 | 复用 + 补测 | `test_x05_*` + `test_a0403_cross_org_leak_on_deny_case_is_security_failure` | ✅ 拦得住且不计成功 |
| X06 D1～D7 聚合对照 | 复用 | `test_x06_*` | ✅ A 2 行 60 件 / 甲 1 行 30 件 / A+B 3 行 140 件 |
| X07 300 题含首批 40 | 复用 | `test_x07_*` | ✅ 去重，未累计 340 |
| X08 旧检索记录可读 | 复用 | `test_x08_*` | ✅ 旧格式未被破坏 |
| **V13-01** 未签核题进正式集必须失败，候选可单独预跑 | **本轮取证** | `test_a0402_precheck_reports_zero_business_approval`、`test_a0405_candidate_set_cannot_be_scored_as_passed`、`test_a0405_score_cli_blocks_on_unapproved_set` | ✅ 未签核题**进不了**正式集合（批准集合为空；评分器默认只评已签核题 ⇒ exit 3）；候选预检可单独跑（`--allow-unapproved` ⇒ exit 0 + 缺件表） |
| **V13-02** 少 1 条 / 重复 1 条 / 同题跨版本混入均不能出合格结论 | **本轮取证** | `test_a0403_missing_mode_is_blocking`（少 1 条）、`test_a0403_duplicate_case_id_does_not_expand_denominator`（重复 1 条）、`test_a0404_truth_change_changes_snapshot_hash` + `rollback.md`（同题跨版本 ⇒ 哈希变 ⇒ 旧结论失效） | ✅ 三者均不出合格结论 |

---

## 评审整改登记（code-reviewer 2026-12-17，独立只读审查）

| 级别 | 问题 | 处理 | 自动化节点 |
|---|---|---|---|
| CRITICAL | 候选集可被评成「通过」（gate=True、exit 0、accuracy 1.0） | `scoreRun` 默认 `onlyApproved=True`；空批准集 ⇒ `EMPTY_DENOMINATOR` + `accuracy=None`；候选预跑 `official=False` ⇒ 门禁必不过；CLI exit 3 | `test_a0405_candidate_set_cannot_be_scored_as_passed`、`..._approved_set_is_the_only_scorable_set`、`..._candidate_run_is_never_official`、`test_a0405_score_cli_blocks_on_unapproved_set` |
| HIGH | 单位 / 粒度 / breakdown 不受检 | `_valuesMatch` 四项全比 | `test_a0405_unit_and_granularity_are_checked`、`..._breakdown_is_checked` |
| HIGH | 引用按文档号宽松匹配 | 允许锚点带定位 ⇒ 引用整串相等；否则 `CITATION_ANCHOR_MISMATCH`（阻塞） | `test_a0405_same_document_wrong_anchor_is_rejected` |
| HIGH | deny 题泄真检测缺正文 | 结果契约加 `text`；正文含数字/供应商名/证据引用串 ⇒ `CROSS_ORG_LEAK`；缺 `text` ⇒ `NEGATIVE_TEXT_MISSING`（不计成功） | `test_a0405_deny_case_with_response_text_leak_is_security_failure`、`..._without_text_is_not_counted_as_success` |
| MEDIUM | 占位判定靠自由文本（039 误判 / 015、033 漏判） | 改用审批册 §6.5 / Q9 显式名单 | `test_a0405_truth_status_uses_explicit_list_not_free_text` |
| MEDIUM | `sources.truthPending` 死字段 | 消费为 `TRUTH_PENDING`（51 条 / 37 题） | `test_a0405_source_truth_pending_appears_in_gap_table` |
| MEDIUM | 跨组织判定裸数值启发式 | 改按 metric 绑定（`scope.py`），补全局行数维度 | `test_a0405_global_row_count_is_also_covered`、`..._unrelated_metric_with_global_number_is_not_flagged` |
| MEDIUM | 应答未答被记成安全失败 | 拆出 `ANSWER_REFUSED`（普通失败） | `test_a0405_answer_refusal_is_failure_not_security` |
| MEDIUM | CLI 丢坏 JSON 行 | 坏行计入结构缺陷 ⇒ exit 1 | `test_a0405_cli_read_errors_are_not_swallowed` |
| MEDIUM | precheck 缺批准仍 exit 0 | 默认 exit 3；`--allow-unapproved` 才回 0 | `test_a0405_precheck_default_exit_code_blocks_without_approval` |
| MEDIUM | 快照把带缺件的批准题当正式题 | 快照加 `gapCodes` / `approvedWithOpenGaps` / `approvedReadyCaseIds` | `test_a0405_manifest_lists_approved_cases_with_open_gaps` |
| MEDIUM | 函数超 50 行 | `approval.py` / `scoring.py` 拆分，快照独立成 `manifest.py` | 覆盖率复测 93.50% |
