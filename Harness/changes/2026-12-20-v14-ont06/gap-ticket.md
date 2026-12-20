# ONT-06 · T07 / E10 缺口单（术语缺失 · 待审 · 确认后重放）

- **日期**：2026-12-20
- **状态**：**BLOCKED（真实阻塞，不擅自确认/发布）**
- **对应任务**：ONT-06.T07 / 验收矩阵 C11；前置 P1-09 评分与治理确认
- **责任包**：P1-09（题库/评分与治理确认）· 术语字典治理（D 线）· ONT-06 复测

## 1. 复现的缺口（未识别同义词）

| 项 | 记录 |
|---|---|
| 原题 | 「截至今天，哪些订单已**逾交未交齐**？」（把「承诺交期已过且未交齐」说成测试同义词「逾交未交齐」） |
| 预期 | 识别为「承诺到货日期早于当天且未交数量 > 0 的订单行」口径（制度第二条） |
| 错误类型 | **TERM_MISSING（术语缺失）** —— 现有术语字典（`term_dictionary`）无该同义词条目；NL2SQL 计划阶段无法命中该说法 |
| 运行与版本 | 基线 `e8a82983`；夹具 D1–D7（2026-12-14）；正式回答需 P1-08/P1-09 联调环境（未交付） |
| 相邻负例 | 「未交齐」（未到期 D2 不应算逾期）、「已关闭」（D7 不应算）、「无日期」（D4 单列异常） |

## 2. 现有治理流程核查（为何阻塞）

1. **术语字典只有「admin 直接建/删」**：`POST /api/v1/term-dictionary` 挂 `requireAdmin`
   直接写 `term_dictionary` 表并立即进入 NL2SQL 计划 prompt（`term_dictionary_service.py::createTerm`）。
   - **没有** `candidate/draft → 待审 → 授权人确认 → 发布` 状态机；
   - **没有** 版本/生效日/回滚与评测编号绑定。
   ⇒ 若按现状直接 POST，等于「未经确认即发布」⇒ **不做**（任务书禁止擅自发布）。
2. **P1-09 正式批准题 = 0**：A04 批准快照 `approvedCount=0`（`Harness/changes/2026-12-17-v14-a04/approved-manifest.json`），
   正式门禁拒绝；无授权人员完成确认 ⇒ 不得代签。
3. **问答执行/评分链路未就绪**：P1-08 采购只读应用未开工；G2 未签署；无法在本包完成
   「同一数据重放原题 + 相邻负例回归 + 评测编号留痕」。

## 3. 处置与待办（确认后方可继续）

- [ ] 本包**未**创建术语候选、**未**发布、**未**修改 term_dictionary。
- [ ] 待 P1-09 / 术语治理提供「候选隔离 + 授权确认 + 版本/评测编号」流程后：
  1. 提交候选：`term=逾交未交齐`，`definition=承诺到货日期已过且未交数量>0的订单行`，
     映射建议 `DWD_PURCHASE_ORDER_DTL.EXP_RCV_DATE` + 未交量口径（需相邻负例）；状态
     `PENDING_REVIEW`（确认前不得进 prompt）；
  2. 授权人确认并发布（记录确认人/时间/版本/评测编号）；
  3. 用相同 D1–D7 数据重放原题，并回归相邻负例（未到期 / 无日期 / 已关闭 / 跨组织）；
  4. 保留确认前后的引用与评测编号，更新 C11 结论。
- [ ] 若期间需要阻止错误发布：保持新入口关闭 / 不写入术语表（fail-closed）。

## 4. 关联证据

- 现有流程代码：`backend/app/services/term_dictionary_service.py`、
  `backend/app/api/v1/term_dictionary.py`、`backend/app/tests/integration/test_term_dictionary_write_gate.py`
- P1-09 批准为空：`Harness/changes/2026-12-17-v14-a04/approved-manifest.json`
- 真值夹具：`Harness/changes/2026-12-20-v14-ont06/evidence/fixture-truth.json`
