# V1.5.1 C 线 ONT-09（模板预检部分）· 设计（design）

- **日期**：2026-12-22
- **分支 / 基线**：`feat/v15-ont09` / `c3acbdc1`
- **范围**：版本化行业模板（采购/供应商/物料）+ JSON/Excel 导入预检 + 稳定编码幂等回读 + 脱敏导出；
  草稿写入待 INT-02 合入后联调（本包仅登记）。

## 1. 方案对比与取舍

| 维度 | 方案 A（采用） | 方案 B（未采用） |
|---|---|---|
| 模板载体 | **版本化 JSON**（`schemaVersion: "ont-template/v1"`）为规范模型；Excel 是同一模型的平铺投影（Meta + 4 sheet） | 仅 Excel 模板；或直接复用 `scripts/import_ontology.py` 的导出 JSON（无版本/无约束/无责任归属字段） |
| 校验位置 | **共享纯逻辑校验器** `ontology_template_validation.finalizeTemplate` + `ontology_template_rules` + `ontology_template_json`（JSON/Excel 共用；ONT-07 画布校验与 ONT-08 批量采纳可直接复用） | 在 API 路由内做零散校验（无法与 ONT-07/08 共用，且行列定位难统一） |
| 写入策略 | 只读预检 + 差异模型；**apply 返回 409 待 INT-02**（不新建第二套写入口） | 复用既有 CRUD/`import_ontology` 立即写生效版（违反「批量确认只生成草稿」与 INT-02 单一写入口契约） |
| 权限与脱敏 | 导出字段白名单 + `redactSecrets` + 非 admin 按 owner 部门收窄 + 墓碑/无权依赖排除 | 全量导出（可能带出他部门对象/ACL 元数据/文本内嵌凭据） |

**取舍理由**：
- JSON 规范模型便于版本演进（未知版本硬拒绝 + 修复提示），Excel 与其一一投影保证「Excel 和 JSON
  各完成一次导出 → 重建 → 再导出业务结构等价」；
- 与 INT-02 解耦：`apply` 显式 fail-closed（409 + `blocker: INT-02`），避免在 main 上造出绕过草稿隔离的新写路径；
- 复用既有 `makeJoinKey`、`redactSecrets`、`requireAdmin`、`OntologyClass/Property/Join/Relation` 模型与 admin CRUD，
  不另建权威表/迁移。

## 2. 版本化模板契约（`ont-template/v1`）

### 2.1 顶层 JSON

```json
{
  "schemaVersion": "ont-template/v1",
  "templateCode": "procurement",
  "templateName": "采购行业模板",
  "templateVersion": "1.0.0",
  "description": "...",
  "classes": [],
  "properties": [],
  "joins": [],
  "relations": []
}
```

- `schemaVersion`：仅支持 `ont-template/v1`；缺失 → `MISSING_REQUIRED_FIELD`，不支持 → `UNKNOWN_VERSION`（含支持列表提示）。
- `templateCode` / `templateVersion`：必填非空。
- 模板**不含数据库 id**（跨环境不可通约）；一律按稳定编码锚定。

### 2.2 稳定编码与实体字段（camelCase，snake_case 落库映射）

| 实体 | 稳定编码 / 身份 | 字段 | 映射到既有 ORM |
|---|---|---|---|
| class | `code` | `alias` `description` `sourceTable` `objectType` `parentCode` `responsibleDepartment` `responsibleUser` | `class_name` `class_alias` `description` `source_table` `object_type` `ontology_class.id(parent)` `responsible_department` `responsible_user` |
| property | `(classCode, code)` | `alias` `description` `dataType` `isPrimaryKey` `isForeignKey` `refClassCode` `sourceColumn` `unit` `businessAliases` `constraints{notNull,min,max,pattern,allowedValues}` | `class_id` `property_name` `property_alias` `description` `data_type` `is_primary_key` `is_foreign_key` `ref_class_id` `source_column` `unit` `business_aliases` `is_not_null/min_value/max_value/regex_pattern/allowed_values` |
| join | `(sourceClassCode, sourceColumns, targetClassCode, targetColumns)` | `code` `joinType` `relationType` `description` | `ontology_join`（`join_key = makeJoinKey(...)` 幂等键） |
| relation | `(sourceClassCode, targetClassCode, relationType)` | `code` `description` | `ontology_relation`（三元组唯一） |

- 属性类型允许集：`STRING | INT | DECIMAL | DATETIME | BOOLEAN`。
- 约束校验：`regexPattern` 必须可编译；`allowedValues` ≤ 50 项且不含单引号；`min/max` ≤ 50 字符，
  两者均可解析为数值时要求 `min ≤ max`；长度上限对齐既有 DTO（alias 100 / property description 500 /
  class code 100 / join description 1000 等）。
- `parentCode` 支持**乱序父子**（先收集全部类再做引用/环检测 + 拓扑排序，父类先于子类输出）。
- `object_owner` 是 ACL 归属列，**不进模板**；责任归属仅 `responsibleDepartment/User`。

### 2.3 责任归属与映射

- 每个内置模板类都声明 `responsibleDepartment`（采购：`procurement` / `warehouse` / `supplier_management` /
  `material_management`；供应商：`supplier_management`；物料：`material_management` / `warehouse`）；
  可选 `responsibleUser`。
- 映射：`sourceTable` / `sourceColumn` / `refClassCode` / join 列配对；不引入数据源凭据或连接串。

### 2.4 Excel 投影

工作簿 sheet：`Meta`（`key,value`：schemaVersion/templateCode/templateName/templateVersion/description）、
`Classes`、`Properties`、`Joins`、`Relations`；首行表头，数据行从第 2 行起。
- 必填表：`Meta`、`Classes`（缺失 → `MISSING_SHEET`）；`Properties`/`Joins`/`Relations` 可缺省（视为空）。
- 必填列：`Classes: code`；`Properties: classCode, code, dataType`；`Joins: sourceClassCode, sourceColumns,
  targetClassCode, targetColumns`；`Relations: sourceClassCode, targetClassCode, relationType`。
  缺列 → `MISSING_REQUIRED_COLUMN`（file/sheet/row=1/column/fixHint），该表不逐行刷错。
- 列表列用 `;` 分隔；布尔列接受 `true/false/1/0/yes/no/是/否`（非法 → `INVALID_FIELD` 定位到列）。
- 约束平铺列：`notNull/minValue/maxValue/regexPattern/allowedValues`。

### 2.5 问题项（TemplateIssue）定位

`severity`（error/warning）+ `code` + `message` + `fixHint` + `file` + `sheet` + `row` + `column` + `field`
+ `path` + `value`。
- Excel：`sheet/row/column`（行号为 xlsx 实际行号，表头=1）；
- JSON：`path`（如 `classes[2].code`、`properties[1].constraints.pattern`）。

错误码：`UNKNOWN_VERSION`、`MISSING_REQUIRED_FIELD`、`MISSING_REQUIRED_COLUMN`、`MISSING_SHEET`、
`INVALID_FIELD`、`INVALID_CODE`、`INVALID_DATA_TYPE`、`INVALID_CONSTRAINT`、`INVALID_RELATION_TYPE`、
`SELF_RELATION`、`FIELD_TOO_LONG`、`DUPLICATE_CODE`、`MISSING_REFERENCE`、`CYCLIC_INHERITANCE`、
`EXCEL_INVALID`、`INVALID_STRUCTURE`、`WARN_JOIN_COLUMN_UNDECLARED`（warning）。

## 3. 导入预检契约

### 3.1 接口

| 方法 | 路径 | 鉴权 | 说明 |
|---|---|---|---|
| GET | `/api/v1/ontology/templates` | 登录 | 内置模板目录（采购/供应商/物料） |
| GET | `/api/v1/ontology/templates/{templateCode}?format=json\|xlsx` | 登录 | 下载模板；未知编码 404 |
| GET | `/api/v1/ontology/export?format=json\|xlsx` | 登录（内容按 owner 收窄） | 导出当前生效版 |
| POST | `/api/v1/ontology/import/preview` | 登录 | JSON 模板只读预检 |
| POST | `/api/v1/ontology/import/preview-xlsx` | 登录 | Excel 模板只读预检（分块读 + 5MB 上限） |
| POST | `/api/v1/ontology/import/apply` | **admin** | 批量确认（草稿）；当前一律 409 + `ONT09_DRAFT_WRITE_PENDING_INT02`（blocker INT-02） |

### 3.2 预检结果 `TemplatePreviewResult`

- `dryRun=true`、`writesPerformed=0`（恒为 0；无写库/无 commit/无审计）；
- `hasErrors` / `diffSkipped` / `errorCount` / `warningCount` / `issues[]`；
- `summary`：`classes/properties/joins/relations` 各自 `{added, modified, conflict, unchanged, total}`；
- `changes[]`：`{entityType, code, status, sheet, row, fields[{field,before,after}], reason, fixHint, dependsOn}`；
- `resolvedOrder[]`：按父子依赖拓扑排序后的类编码（乱序父子可解析）；
- `deletion`：`{policy: "none", wouldDelete: 0, existingNotInTemplate: {classes, properties, joins, relations}}`
  （**默认不因缺行删除既有对象**）；
- `apply`：`{available: false, target: "draft", blocker: "INT-02", message}`。

**差异口径**：
- 模板字段为 `null`/缺省 = 「未指定，不覆盖」；显式值才参与比对/覆盖（布尔显式 `false` 视为显式值）。
- 存在错误（error 级）时 `diffSkipped=true`，不产出差异计数（避免对非法模板给出误导性预览）。
- 类：按 `class_name` 匹配现行版（`valid_to IS NULL`）；同名仅命中软删墓碑 → `conflict`（reason 点名墓碑）。
- 属性：按 `(class_name, property_name)`；所属类新增 → `added` 且 `dependsOn=[classCode]`；所属类冲突 → `conflict`。
- join：两端类均活 → 按 `makeJoinKey` 匹配；端点新增 → `added` + `dependsOn`；端点冲突 → `conflict`。
- relation：按 `(源类名, 目标类名, relationType)` 三元组匹配；其余同 join。
- 既有对象未出现在模板中：只计入 `existingNotInTemplate`，`wouldDelete` 恒 0。

## 4. 导出脱敏与权限收窄

- **字段白名单构造**：只输出模板 DTO 允许字段（不含 `object_owner`、`created_by`、连接串、数据源等）。
- **密钥脱敏**：所有文本字段经 `redactSecrets`（URL userinfo / query 凭据 / 裸 `sk-` 密钥 → `***`）。
- **权限收窄**：
  - admin：导出全部现行生效版（`valid_to IS NULL`）；
  - 非 admin：仅导出 `object_owner ∈ user.departments` 的类，并排除「父类不可见」的类及其属性/连接/关系；
  - 墓碑（`valid_to IS NOT NULL`）一律不导出。
- 确定性：类按 `code`、属性按 `(classCode, code)`、join 按 `code`、relation 按
  `(sourceClassCode, targetClassCode, relationType)` 排序；导出不含时间戳 ⇒ 重复导出逐字节稳定。

## 5. 安全与错误处理

- 路由继承 `getCurrentUser`（登录态）+ main/testapp 统一挂载
  `mustChangePasswordGuard / rateLimitDep / getDataScope` 依赖链；`apply` 额外 `requireAdmin`（非 admin 403）。
- 上传分块读取 + 5MB 硬上限（超限 422）；坏 xlsx 转结构化 `EXCEL_INVALID`（不 500、不写库）。
- 错误响应沿用 `DomainError` 脱敏边界（`redactDomainError`）。
- 不可变数据：校验/差异/导出全部新建对象，不原地修改 ORM 行（预检仅 SELECT）。
- 不依赖 Redis/LLM/Milvus/Neo4j；不调用外部服务。

## 6. 已知边界与待联调项

1. **草稿写入（批量确认）**：依赖 INT-02（草稿隔离 + 单一写入口 + 0226 迁移）合入后接通；
   当前 `POST /import/apply` 以 409 明确报告待验，不扩权、不写生效版。
2. **提交时撤权/修订冲突（C03）**：无写入路径 ⇒ 待 INT-02 联调后验证并发/撤权拒绝与审计。
3. **批次恢复（C06/C08）**：当前无批次写入，恢复演练待 INT-02；已交付恢复预案（`rollback.md`）。
4. **前端界面**：本包未改前端；模板下载/预检/导出能力已通过 REST 提供，前端接入属后续联调。
5. **与 ONT-07 共用校验器**：已把校验逻辑独立为无 IO 的 `ontology_template_validation`，
   ONT-07 可直接复用 `parseJsonTemplate/finalizeTemplate` 的错误模型；本包未越界实现画布。
