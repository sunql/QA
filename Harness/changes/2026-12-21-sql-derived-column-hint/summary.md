# 变更：SQL 派生列（``AS`` 别名）不再要求「去本体维护属性」

- **日期**：2026-12-21　｜　**分支**：`fix/sql-derived-column-governance-hint`　｜　**基线**：`908ebc09`（main）
- **无迁移、无配置项、无开关**（`alembic heads` 保持 0225 单 head）

## 1. 问题（用户视角）

AIChatService 对话中，查询若用了 **自定义列名**（SQL 里 ``AS <别名>`` 产生的新列），
回答末尾的「治理优化」章节会提示：

> 以下字段缺少中文含义，请在「本体 → 属性管理」补充别名：逾期金额
> 以下数值字段未定义单位，请在本体属性中补充「单位」：逾期金额

**这是错的**：``AS`` 派生列在本体里**根本没有对应属性**（它是 SQL 计算出来的），
用户**无法**去维护一个不存在的属性；而且它的「定义」本来就写在 SQL 语句里 ——
**别名即中文名，应当直接使用**。

## 2. 根因

`field_display_resolver.resolveFieldDisplays` 的判定链是：
`本体属性别名 → plan 聚合别名 → 代码字典 → 都没有 ⇒ label=None`。

``AS`` 派生列走最后一档 ⇒ `label=None` ⇒
`missingFieldHints` 把它列入「缺中文名」（并因是数值列再列入「缺单位」）
⇒ `field_hint_text.composeFieldHintText` 拼出上面那段提示。

## 3. 修法

| 项 | 内容 |
|---|---|
| **识别派生列** | `_resolve` 里：本体属性**查无此列** ⇒ 该列是 SQL 派生列。<br>⚠️ 判定用 ``name not in labels``（``labels`` 的 key 是本体属性名集合）：<br>· 属性**存在**但**没维护别名** ⇒ key 在、值为 None ⇒ **不是**派生列 ⇒ **仍提示补别名**（治理不被废掉）；<br>· 属性**不存在** ⇒ 派生列。 |
| **直接使用别名** | 派生列的 `label` = **列名本身**，`source` = 新增 `SOURCE_SQL_ALIAS`，并置 `isDerived=True`。<br>⇒ 表头/图例直接显示别名；`displayMaps` 的 `columnLabels` 含它 ⇒ 维度表头不被改名规则误伤。 |
| **不提示无法执行的动作** | `missingFieldHints` 的「缺单位」清单**排除派生列**（它没有「本体属性单位」可维护）。<br>「缺中文名」无需额外处理：派生列 `label` 已非 None ⇒ 自然不进。 |

## 4. 测试

- **更新** `unit/test_field_display_resolver.py`：
  - `test_unresolved_column_is_none` → **`test_derived_column_uses_its_own_name`**（断言 label=列名 / source=`sql_alias` / isDerived=True）；
  - **新增** `test_property_without_alias_still_needs_governance`（属性存在但无别名 ⇒ 仍 `label=None` / `source=none` / `isDerived=False`）⇒ 治理提示未被整体废掉；
  - `test_feature_unit_by_exact_name`：特征名无本体属性 ⇒ 派生列 ⇒ label=列名。
- **新增** `unit/test_chart_output_zh_labels.py`：
  - `test_derived_column_needs_no_governance_action`（派生列不进缺名/缺单位两份清单）；
  - `test_derived_column_label_is_used_directly_in_table_header`（别名直接进 `columnLabels`）。
- 复跑：`test_chart_output_zh_labels.py` + `test_field_display_resolver.py` + `test_field_hint_text.py` + `integration/test_chat_stream_api.py` ⇒ **45 passed**（23.08s，exit 0）。

## 5. 边界（未做 / 待确认）

- **本体属性存在但没维护别名**的列：**仍**提示补别名（既有行为不变）—— 那是**真的**可以维护的属性。
- 未改 plan 聚合别名（`SOURCE_PLAN_ALIAS`）的既有语义；未改 `chart_service` / `chart_integration` 的调用契约。
- 前端无改动（提示文本的拼装在服务端 `field_hint_text`，契约不变）。
