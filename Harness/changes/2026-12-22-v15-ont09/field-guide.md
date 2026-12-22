# ONT-09 模板字段说明（field guide，`ont-template/v1`）

模板 = 版本化 JSON（规范模型）+ Excel 投影（同一模型，可往返等价转换）。
稳定编码锚定对象：类 `code` ⇔ `ontology_class.class_name`；属性 `(classCode, code)` ⇔
`(class_name, property_name)`；模板**不携带数据库 id**。

## 1. 元数据（JSON 顶层 / Excel `Meta` 表）

| 字段 | 必填 | 说明 | Excel 写法 |
|---|---|---|---|
| `schemaVersion` | 是 | 仅支持 `ont-template/v1`；未知版本报 `UNKNOWN_VERSION` | `Meta` 行 `schemaVersion` |
| `templateCode` | 是 | 模板编码（内置：`procurement` / `supplier` / `material`） | `Meta` 行 `templateCode` |
| `templateName` | 否 | 展示名 | `Meta` 行 `templateName` |
| `templateVersion` | 是 | 模板版本（内置 `1.0.0`） | `Meta` 行 `templateVersion` |
| `description` | 否 | 说明 | `Meta` 行 `description` |

## 2. `Classes` 表 / `classes[]`

| 字段 | 必填 | 类型/约束 | 映射 |
|---|---|---|---|
| `code` | 是 | 稳定编码：`^[A-Za-z_][A-Za-z0-9_]*$`，≤100 | `ontology_class.class_name` |
| `alias` | 否 | 字符串 ≤100 | `class_alias` |
| `description` | 否 | 文本 | `description` |
| `sourceTable` | 否 | ≤100（物理表映射） | `source_table` |
| `objectType` | 否 | `Master` / `Transaction` / `Reference` / `Event` | `object_type` |
| `parentCode` | 否 | 父类 `code`（必须存在于模板或既有本体；环报 `CYCLIC_INHERITANCE`；支持乱序） | `parent_class_id` |
| `responsibleDepartment` | 否 | ≤100（责任部门标识，如 `procurement`） | `responsible_department` |
| `responsibleUser` | 否 | ≤100（责任人标识） | `responsible_user` |

> `object_owner` 是 ACL 归属列，**不在模板中**（由服务端按创建者部门派生，避免导出泄漏与越权）。

## 3. `Properties` 表 / `properties[]`

| 字段 | 必填 | 类型/约束 | 映射 |
|---|---|---|---|
| `classCode` | 是 | 所属类 `code`（须存在；缺失报 `MISSING_REFERENCE`） | `class_id` |
| `code` | 是 | 属性稳定编码（同类内唯一，重复报 `DUPLICATE_CODE`） | `property_name` |
| `alias` | 否 | ≤100 | `property_alias` |
| `description` | 否 | ≤500 | `description` |
| `dataType` | 是 | `STRING` / `INT` / `DECIMAL` / `DATETIME` / `BOOLEAN` | `data_type` |
| `isPrimaryKey` | 否 | 布尔（JSON 省略 = 未指定；Excel 空 = 未指定） | `is_primary_key` |
| `isForeignKey` | 否 | 布尔 | `is_foreign_key` |
| `refClassCode` | 否 | 被引用类 `code`（须存在） | `ref_class_id` |
| `sourceColumn` | 否 | ≤100（物理列映射） | `source_column` |
| `unit` | 否 | ≤50（计量单位） | `unit` |
| `businessAliases` | 否 | 数组 ≤20 项、单项 ≤100；Excel 用 `;` 分隔 | `business_aliases` |
| `constraints.notNull` | 否 | 布尔；Excel 列 `notNull` | `is_not_null` |
| `constraints.min` | 否 | ≤50 字符；Excel 列 `minValue` | `min_value` |
| `constraints.max` | 否 | ≤50 字符；Excel 列 `maxValue` | `max_value` |
| `constraints.pattern` | 否 | 合法正则，≤255；Excel 列 `regexPattern` | `regex_pattern` |
| `constraints.allowedValues` | 否 | 数组 ≤50 项、不含单引号；Excel 列 `allowedValues`（`;` 分隔） | `allowed_values` |

约束校验：`pattern` 必须可编译；`allowedValues` 不许含单引号；`min`/`max` 均可解析为数值时要求
`min ≤ max`；违反报 `INVALID_CONSTRAINT`（定位到字段/列 + 修复提示）。

## 4. `Joins` 表 / `joins[]`

| 字段 | 必填 | 说明 | 映射 |
|---|---|---|---|
| `code` | 否 | 展示用编码（身份键为两端类 + 列配对；导入后 `join_key` 由 `makeJoinKey` 生成） | — |
| `sourceClassCode` | 是 | 源类 `code` | `source_class_id` |
| `sourceColumns` | 是 | 源列列表（`;` 分隔；与 targetColumns 等长，否则 `INVALID_FIELD`） | `source_columns` |
| `targetClassCode` | 是 | 目标类 `code` | `target_class_id` |
| `targetColumns` | 是 | 目标列列表 | `target_columns` |
| `joinType` | 否 | 默认 `INNER`，≤10 | `join_type` |
| `relationType` | 否 | 默认 `foreign_key`，≤20 | `relation_type` |
| `description` | 否 | ≤1000 | `description` |

## 5. `Relations` 表 / `relations[]`

| 字段 | 必填 | 说明 | 映射 |
|---|---|---|---|
| `code` | 否 | 展示用编码（身份键为 `(sourceClassCode, targetClassCode, relationType)` 三元组） | — |
| `sourceClassCode` | 是 | 源类 `code` | `source_class_id` |
| `targetClassCode` | 是 | 目标类 `code`（不可与源类相同 → `SELF_RELATION`） | `target_class_id` |
| `relationType` | 是 | `SUPPLIES` / `CONTAINS` / `GENERATES` / `INSPECTED_BY` / `GENERATED` / `RELATED_TO` | `relation_type` |
| `description` | 否 | ≤1000 | `description` |

## 6. Excel 表头速查

- `Meta`: `key,value`
- `Classes`: `code,alias,description,sourceTable,objectType,parentCode,responsibleDepartment,responsibleUser`
- `Properties`: `classCode,code,alias,description,dataType,isPrimaryKey,isForeignKey,refClassCode,sourceColumn,unit,businessAliases,notNull,minValue,maxValue,regexPattern,allowedValues`
- `Joins`: `code,sourceClassCode,sourceColumns,targetClassCode,targetColumns,joinType,relationType,description`
- `Relations`: `code,sourceClassCode,targetClassCode,relationType,description`

必填列：`Classes.code`；`Properties.(classCode,code,dataType)`；
`Joins.(sourceClassCode,sourceColumns,targetClassCode,targetColumns)`；
`Relations.(sourceClassCode,targetClassCode,relationType)`。
布尔列填 `true/false`（兼容 `1/0`、`yes/no`、`是/否`，或留空）。

## 7. 错误码与修复方向

| code | 含义 | 定位 | 修复方向 |
|---|---|---|---|
| `UNKNOWN_VERSION` | `schemaVersion` 缺失/不支持 | JSON `schemaVersion` / Meta | 填 `ont-template/v1` |
| `MISSING_REQUIRED_FIELD` | 必填字段/元数据缺失 | 行/列/路径 | 按 `fixHint` 补齐 |
| `MISSING_REQUIRED_COLUMN` | Excel 缺必填列 | sheet/row=1/column | 补回该列表头 |
| `MISSING_SHEET` | 缺 `Meta`/`Classes` 表 | sheet | 补回工作表 |
| `INVALID_FIELD` | 类型/取值非法（含布尔、列表、objectType） | 字段/列 | 按提示改为合法值 |
| `INVALID_CODE` | 稳定编码格式非法 | 字段/列 | 字母/下划线开头，仅字母数字下划线 |
| `INVALID_DATA_TYPE` | 属性类型不在允许集 | 字段/列 | 使用 5 种允许类型 |
| `INVALID_CONSTRAINT` | 正则/枚举/上下界约束非法 | 字段/列 | 按提示修正约束 |
| `INVALID_RELATION_TYPE` | 语义关系类型不在词表 | 字段/列 | 使用 6 种关系类型 |
| `SELF_RELATION` | 语义关系自环 | 字段/列 | 换另一端类 |
| `FIELD_TOO_LONG` | 字段超长 | 字段/列 | 缩短到上限内 |
| `DUPLICATE_CODE` | 类/属性/join/关系编码重复 | 重复行/路径（含首次出现位置） | 删除或改名重复项 |
| `MISSING_REFERENCE` | 父类/所属类/引用类/join 端点/关系端点不存在（附「依赖原因」） | 字段/列 | 补定义或改正引用编码 |
| `CYCLIC_INHERITANCE` | 循环继承（含与既有父类边拼接） | 环上类的 `parentCode` 行 | 环中一类 `parentCode` 置空 |
| `WARN_JOIN_COLUMN_UNDECLARED` | join 列未在模板属性声明（**warning**，不阻断） | 列字段 | 确认物理列或补属性映射 |
| `EXCEL_INVALID` | 无法读取 xlsx | file | 上传合法 .xlsx |
| `INVALID_STRUCTURE` | JSON 顶层/数组/对象结构错误 | path | 按模板结构修正 |
