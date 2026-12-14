# P1-09 V1.2 验证记录

环境：**纯离线**（无 DB / 无 Milvus / 无模型调用）。命令从 `backend/` 运行。

## 1. 单测

```bash
cd backend
.venv/bin/python -m pytest -q -p no:randomly app/tests/unit/test_p1_09_cases.py
→ 21 passed in 11.14s (exit 0)
```

## 2. 校验器 CLI（正例）

```bash
.venv/bin/python -m scripts.eval.validate_cases \
  --input scripts/eval/fixtures/fusion/cases.jsonl --expected-count 40 \
  --plans scripts/eval/fixtures/fusion/plans.jsonl \
  --roster scripts/eval/fixtures/fusion/roster.jsonl
→ exit 0

题库契约版本：fusion-case-v1
题目总数：40；结构有效：40
按审核状态：{'candidate': 40}
按域：{'采购数据': 12, '采购条款': 8, '数据冲突': 6, '权限撤权': 6, '数据异常': 4, '追问继承': 4}
结论：通过
```

## 3. 校验器 CLI（负例：注入缺陷）

| 注入 | 期望 | 实测 |
|---|---|---|
| 同题号重复 | `DUPLICATE_CASE_ID`（含首次行号） | ✅ line 2 |
| 缺 `snapshot` | `MISSING_FIELD` | ✅ line 3 |
| 负例带 `expected_rows` | `NEGATIVE_HAS_TRUTH` + `NEGATIVE_HAS_EVIDENCE` | ✅ line 4 |
| 题目数不符 | `COUNT_MISMATCH` | ✅（`--expected-count` 不匹配时） |
| 输入文件不存在 | 退出码 2 | ✅ |

（自动化：`test_validator_cli_reports_injected_defects` / `test_validator_cli_refuses_missing_file`）

## 4. 验收矩阵（X01–X08）

| 编号 | 用例节点 | 实测 |
|---|---|---|
| X01 重复 ID / 换名复制 | `test_x01_duplicate_case_id_is_reported`、`test_x01_renamed_copy_in_same_domain_is_reported` | PASS（重复题不扩充分母：validCount=1） |
| X02 缺身份 / 快照 / 时间 | `test_x02_missing_required_field_blocks_case`、`test_x02_bad_as_of_format_is_reported` | PASS |
| X03 40 题 × 4 模式 | `test_x03_forty_cases_produce_160_unique_plan_rows` | PASS（160 唯一行，全部 `planned`） |
| X04 待审 / 驳回不计批准 | `test_x04_pending_and_rejected_not_counted_as_approved`、`test_x04_approved_without_reviewer_is_rejected` | PASS（已批准 0） |
| X05 负例带真值 | `test_x05_negative_case_with_truth_is_security_failure` | PASS |
| X06 采购 D1～D7 聚合 | `test_x06_procurement_aggregation_matches_expected`、`test_x06_fixture_edge_cases` | PASS（A 2 行 60 件 / 甲 1 行 30 件 / A+B 3 行 140 件；边界五项逐项） |
| X07 300 题去重 | `test_x07_roster_contains_batch1_once_and_dedupes` | PASS（300 题号唯一、题目唯一；首批 40 全在内） |
| X08 旧记录仍可读 | `test_x08_legacy_golden_still_readable`、`test_x08_validator_reads_legacy_shaped_file` | PASS |

## 5. 生成产物自证

```bash
.venv/bin/python -m scripts.eval.build_fusion_cases
→ {"cases": 40, "roster": 300, "plans": 160, "modes": ["00","10","01","11"],
   "byStatus": {"candidate": 40},
   "byDomain": {...}}
```

- `test_cases_file_on_disk_matches_builder` 断言**仓库内 jsonl 与生成器输出一致**
  （防手改漂移）。
- 摘要哈希（交 P0-05 / ONT-06）：见 `handoff-p0-05-ont-06.json`
  （cases / roster / plans 各自 SHA-256 前 16 位）。

## 6. 覆盖率与检查

| 检查 | 结果 |
|---|---|
| 定向覆盖率（`--cov-fail-under=0`，`scripts.eval.fusion.*` + 校验器） | 见下 |
| `ruff check`（改动文件） | 见提交记录 |
| `git diff --check` | exit 0 |

## 7. 未执行 / 待核

| 项 | 原因 | 关联 |
|---|---|---|
| **业务确认（40 题批准）** | 需采购/业务确认 D1～D7 与条款题真值 ⇒ **已批准 0 题** | T03/T07 |
| 真实评分与门槛判定 | 需各入口可复跑（G3/G5） | T08 |
| 260 条候选题真值 | 登记责任人与缺失输入，未凑数 | T04 |
| CI 全量门禁 | 本包未 push | — |
