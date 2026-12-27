# R19 · Oracle 11g 不适用项单列（T04 验收要求）

- **日期**：2026-12-27
- **依据**：`backend/app/services/procurement_query_utils.py::SqlDialect.tail` —— Oracle 分页使用
  `OFFSET m ROWS FETCH FIRST n ROWS ONLY`（Oracle **12c+** 的 `row_limiting_clause`）。
- **Oracle 11g 不支持**该子句 ⇒ 含分页的受控明细场景在 11g **不适用**（编译/执行均不成立）。

## 1. 受影响场景（15 场景中）

| 场景 | 是否使用分页子句 | 11g 判定 | 说明 |
|---|---|---|---|
| `lines_Z_page1`（limit=2, offset=0） | 是（`FETCH FIRST`） | **不适用** | 需 12c+；11g 需另写 `ROWNUM` 分支 |
| `lines_Z_page2`（limit=2, offset=2） | 是（`OFFSET … FETCH`） | **不适用** | 同上 |
| `lines_Z_page3`（limit=2, offset=4） | 是（`OFFSET … FETCH`） | **不适用** | 同上 |
| `lines_Z_page4`（limit=2, offset=6） | 是（`OFFSET … FETCH`） | **不适用** | 同上 |
| 其余 11 场景（汇总/计数/明细无分页/时区/影子等） | 否（无分页子句） | 未验证（无 11g 实例） | 仍属 `待验`，不得据此判通过 |

## 2. 裁定状态与责任

| 项 | 内容 |
|---|---|
| 裁定状态 | **未获批准豁免**；仅登记为「Oracle 11g 不适用项」，**不算通过**、不代签 |
| 若需支持 11g | 另开 `ROWNUM` 方言分支并补 11g 实机对照（本轮不做；任务书明确记为单列项） |
| 本轮 Oracle 目标版本 | 沿用 INT-06：Oracle 12c+（当前仍无获准实例 ⇒ 全部 15 场景 `待验`） |
| 责任人 | 发布负责人（裁定是否支持 11g）+ DBA（提供实例）；B3 复跑 |
| 复跑条件 | 获准 Oracle 12c+ 隔离实例到位后按 `int06_crossdb_drill.py --load --compare …` 跑 15 场景；若改以 11g 为目标，先由发布负责人裁定并另实现分页分支 |
