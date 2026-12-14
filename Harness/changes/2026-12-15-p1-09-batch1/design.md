# P1-09 V1.2 设计（增量 · 唯一改动归属）

## 1. 改动清单（全部新增，无既有代码改动）

| 文件 | 内容 |
|---|---|
| `backend/scripts/eval/fusion/__init__.py` | 题库包说明（离线纪律） |
| `backend/scripts/eval/fusion/schema.py` | 题目契约 `fusion-case-v1`（必填字段、状态词表、四模式编号）+ **离线校验**（`validateCases` / `validateCase` / `normalizeQuestion`）+ 计划行构造 |
| `backend/scripts/eval/fusion/procurement_fixture.py` | 采购 D1～D7 **模拟夹具** + 确定性聚合（`aggregateOverdue`）—— 真值唯一来源 |
| `backend/scripts/eval/build_fusion_cases.py` | 题库文件生成器（cases / roster / plans），生成前自校验 |
| `backend/scripts/eval/validate_cases.py` | **离线校验器 CLI**（只读；退出码 0/1/2；报告含行号与原因码） |
| `backend/scripts/eval/fixtures/fusion/{cases,roster,plans}.jsonl` | 生成产物（40 / 300 / 160 行） |
| `backend/app/tests/unit/test_p1_09_cases.py` | 21 条单测（X01–X08 + 夹具边界 + CLI 正负例） |

**无迁移、无 DB 写入、无接口变更、无模型调用。**

## 2. 契约（`fusion-case-v1`）

必填：`case_id`（`FUSION-###`）、`domain`、`question`、`as_of`（`YYYY-MM-DD`）、
`identity_ref`、`snapshot`、`expected_rows`、`evidence_refs`、`expected_decision`
（`answer`/`deny`）、`review_status`（`candidate`/`approved`/`rejected`）、`owner`。

条件必填：`review_status=approved` ⇒ **必须有 `reviewer_ref`**（审核凭据）。

`expected_rows[]` 元素必填：`metric`、`value`、`unit`、`granularity`（+ `tolerance` 可选）。

四模式：`00` 基线 / `10` 仅答案增强 / `01` 仅计划增强 / `11` 两者（第一位答案、第二位计划）。

## 3. 校验规则（拒绝 ⇒ 退出码 1 + 行号 + 原因码）

| 原因码 | 触发 |
|---|---|
| `MISSING_FIELD` | 缺任一必填字段 |
| `BAD_CASE_ID` / `BAD_AS_OF` / `BAD_DECISION` / `BAD_STATUS` | 格式/取值非法 |
| `DUPLICATE_CASE_ID` | 题号重复 |
| `DUPLICATE_QUESTION` | 同域 + 规范化问题文本重复（换名复制） |
| `NO_REVIEW_EVIDENCE` | 已批准但缺 `reviewer_ref` |
| `NEGATIVE_HAS_TRUTH` / `NEGATIVE_HAS_EVIDENCE` | 负例（deny）携带期望值/证据引用 |
| `INCOMPLETE_EXPECTED_ROW` | 期望值缺 `unit`/`granularity` 等 |
| `COUNT_MISMATCH` | 有效题目数 ≠ `--expected-count` |
| `PLAN_DUPLICATE` / `PLAN_BAD_MODE` / `PLAN_UNKNOWN_CASE` | 计划行重复 / 模式非法 / 引用未知题号 |
| `ROSTER_DUPLICATE_ID` / `ROSTER_MISSING_BATCH1` / `ROSTER_NO_REVIEW_EVIDENCE` | 名册重复 / 缺首批 40 题 / 已批准无凭据 |

## 4. 关键纪律

1. **不得改写数字**：期望值只来自 `procurement_fixture`（D1～D7 逐字采用任务书）
   或明确的「待补真值」占位（`review_status=candidate`）。
2. **负例不带真值**：`expected_decision=deny` ⇒ `expected_rows`/`evidence_refs` 必须为空
   （「应被拒绝」本身就是期望）。
3. **候选不冒充已批准**：40 题全部 `candidate` ⇒ 已批准数 **0**（真实缺口，见交接物）。
4. **计划 ≠ 结果**：160 行全部 `status=planned`。
5. **只读**：校验器只 `open(..., 'r')`；不导入、不 purge、不 seed、不触发模型调用。
6. **旧格式兼容**：A5 `golden.json`（`id`/`expectedDocuments`/`negative`）保持可读，
   不迁移进融合题库。

## 5. 采购夹具口径（X06）

逾期三条件：未关闭 ∧ 承诺交期 < 2026-12-14 ∧ 净未交量 > 0；
净收货 = 收货 − 冲销；净未交 = 订量 − 净收货。

| 聚合 | 行数 | 件数 | 依据 |
|---|---:|---:|---|
| A 组织可见 | 2 | 60 | D1(30) + D6(30) |
| 供应商甲（A 可见部分） | 1 | 30 | D1；D5 属 B 组织对 A 不可见 |
| A + B 合计 | 3 | 140 | D1 + D5(80) + D6 |

边界：结清（D3）、单列异常（缺交期 D4）、已关闭排除（D7）、今日不逾期（D2）、
冲销（D6 净收货 50 ⇒ 净未交 30）。
