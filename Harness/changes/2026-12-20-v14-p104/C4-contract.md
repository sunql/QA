# C4 受控查询契约（P1-04 · V1.4 · 冻结版）

- **契约版本**：`p1-04/c4/v1`
- **提供方**：P1-04（运行态语义编译）
- **消费方**：ONT-04（实例列表 / 指标解释）、ONT-05（动作绑定与试算的语义版本）、
  P1-08（应用清单引用语义发布版本）、ONT-06（只读演示）、P1-05（授权关联查询）
- **实现入口**：
  - 纯编译核心：`backend/app/services/controlled_query_compiler.py:440`（`compileControlledQueryPlan`）
  - 运行态加载 / 授权接线：`backend/app/services/runtime_semantic_compiler.py:170`（`compileRuntimeControlledQuery`）
  - DTO / 稳定原因码：`backend/app/domain/controlled_query_schemas.py`
  - 语义版本解析：`backend/app/services/semantic_version_ref.py:234`（`resolveSemanticRelease`）
  - REST 只读端点：`POST /api/v1/semantic/query/plan`（`backend/app/api/v1/semantic_query.py`，开关
    `ENABLE_SEMANTIC_QUERY` 默认关；关 ⇒ 整组 404）
- **迁移**：**无**（复用 `semantic_release` / `data_permission_asset_grant` / `schema_cache`；
  当前唯一 head `0220`）。

---

## 1. 边界与唯一主责

| 归属 | 内容 |
|---|---|
| **P1-04（本契约）** | 语义解析（对象 / 指标 / 维度 / 条件 / 粒度 / 时间 / 分页 / 实例键）、发布态校验、语义版本标识、稳定原因码 |
| **A02（P1-01）** | 主编排、执行号 / 步骤号 / 尝试号（`ExecutionContext`） |
| **A01（P1-02）** | 检索与权限口径（C5 知识证据） |
| **A03（P1-03）** | 结论 ↔ 证据绑定、文档定位符（C5） |
| **ONT-03** | 语义发布版本体系（`semantic_release` / `base_release_id` / 发布闸门 / 完整性校验） |
| **P0-01 / 授权查询服务** | 执行层表 / 行 / 列 / 脱敏权限（`data_access_guard` + `business_db_pool` 只读执行） |
| **ONT-04** | 对象实例页面 / 指标解释展示（消费 C4 编译结果与语义版本） |

**不做什么**：C4 不新建第二套语义版本体系；不返回 SQL 原文 / 物理列清单 / 凭据 /
连接地址；不从治理表（原地 UPDATE 的活数据）直读语义；不允许任意 SQL、
不允许前端覆盖角色 / 组织授权 / 数据源。

---

## 2. 请求契约（输入）

`ControlledQueryRequest`（Pydantic：`snake_case` 字段 ↔ `camelCase` JSON；
**`extra="forbid"`**：未知字段 — 含 `sql` / `rawSql` / `where` / `datasourceId` /
`roles` / `userId` — 在请求边界 422 拒绝，不静默忽略）。

| 字段 | 类型 | 必填 | 语义 / 约束 |
|---|---|---|---|
| `objectCode` | string | ✅ | 业务对象逻辑 id（`business_object.code`，须存在于发布快照） |
| `conditions` | array | — | 受控过滤条件（≤ 50），结构化且全部 AND；见 §2.1 |
| `dimensions` | string[] | — | 分组维度（语义属性名，≤ 20，不重复，须属于对象头类含继承链且已绑定） |
| `metrics` | string[] | — | 指标名（≤ 20，不重复，须存在于发布快照且与对象类有合法关联） |
| `grain` | object | — | `{timeUnit: NONE/DAY/WEEK/MONTH/QUARTER/YEAR, timeProperty?}`；见 §4 |
| `timeWindow` | object \| null | — | `{property?, dateFrom?, dateTo?, monthsBack?}`；见 §5 |
| `pagination` | object | — | `{limit=20, offset=0}`；`limit ∈ [1,200]`、`offset ∈ [0, 1_000_000]` |
| `instanceRef` | object \| null | — | `{orgCode, key: {属性: 标量}}`；见 §6 |
| `orgCodes` | string[] | — | **请求侧收窄**组织范围（服务端与主体可见组织取交集；越权 ⇒ 403） |
| `source` | string \| null | — | **请求侧收窄**来源（须命中服务端解析出的允许来源集合；否则 422） |
| `semanticVersion` | string \| null | — | 语义版本钉住（发布行的 `version`）；与 `releaseId` 同给时须指向同一发布 |
| `releaseId` | int \| null | — | 语义版本钉住（发布行主键 `semantic_release.id`） |

**服务端权威输入（不在请求体里）**：

| 项 | 来源 | 规则 |
|---|---|---|
| 调用主体 | `CurrentUser`（JWT 或 stub 命中 DB 用户；`dbUserId` 必须可解析） | `userId` 缺失 ⇒ 403 `c4_subject_unresolved`；请求体里的 `roles` / `userId` 一律被 DTO 拒绝 |
| 可见组织 | 主体 DB 角色/组织（非 admin ⇒ `organizations.code` 集合；admin ⇒ 不限制） | 非 admin 无组织 ⇒ 403；请求 `orgCodes` 含不可见组织 ⇒ 403（**不静默丢弃**） |
| 允许来源 | 发布快照 `sourceBindings` 中对象头类的 `BASE` 绑定（`datasourceName` / `schema` / `sourceTable`） | 多条 BASE ⇒ 422 `c4_source_ambiguous`；无 BASE ⇒ 422 `c4_source_not_bound` |
| 语义版本 | `semantic_release`（当前 ACTIVE 或显式钉住） | 见 §3 |
| 授权判定 | `data_access_guard.assertTablesAllowed`（唯一安全边界） | 对象 / 表 / 列 / 行 / 脱敏策略；证据 `policyVersion` 由守卫记录 |

### 2.1 受控条件（`conditions[]`）

```json
{"property": "line_status", "operator": "EQ", "value": "OPEN", "values": []}
```

- 支持算子：`EQ` / `NE` / `IN` / `NOT_IN` / `GT` / `GTE` / `LT` / `LTE` /
  `BETWEEN` / `LIKE` / `CONTAINS` / `IS_NULL` / `IS_NOT_NULL`。
- 值形状：`IN`/`NOT_IN` 需要非空 `values`；`BETWEEN` 需要恰好两个 `values`（数值属性要求下界 ≤ 上界）；
  `IS_NULL`/`IS_NOT_NULL` 不接受取值；其余需要单一标量 `value`（`LIKE`/`CONTAINS` 必须字符串）。
- 约束校验复用发布快照属性元数据：`allowedValues`（值域）、`minValue`/`maxValue`（数值范围）、
  `regexPattern`（`fullmatch`）、数值类型合法性。违反 ⇒ 422 `c4_condition_value_invalid`。
- **不接受自由 SQL 片段 / 原始表达式**；条件只能由语义属性 + 允许算子 + 标量值构成。

---

## 3. 语义版本标识（复用 ONT-03，不建第二套）

输出字段（每个 C4 编译结果必带）：

| 字段 | 含义 |
|---|---|
| `semanticVersion` | 发布行 `semantic_release.version`（业务可读版本号） |
| `semanticReleaseId` | 发布行主键 `semantic_release.id` |
| `semanticManifestHash` | 快照正文规范化 SHA-256（`semantic_release.manifest_hash`） |
| `semanticSchemaVersion` | manifest 契约版本（当前 `v2`） |
| `semanticReleaseDomain` | 发布域（`null` = 全局快照） |
| `semanticReleaseStatus` | 运行态编译恒为 `ACTIVE` |
| `semanticBaseReleaseId` | ONT-03 审批基线（`semantic_release.base_release_id`；`null` = 未知/未绑定） |

**解析规则**（`semantic_version_ref.resolveSemanticRelease`）：

1. 未钉住：取当前全局 ACTIVE 发布；无全局 ACTIVE 且请求未钉住时，允许在**唯一一条**
   域级 ACTIVE 且其 manifest 含该 `objectCode` 时采用（多条 ⇒ 409
   `c4_release_version_ambiguous`；零条 ⇒ 409 `c4_release_unavailable`）。
2. 钉住 `releaseId` / `semanticVersion`：必须存在（404 `c4_release_not_found`）且
   **状态必须是 ACTIVE**（DRAFT / VALIDATED / ARCHIVED ⇒ 409 `c4_release_inactive`）；
   两者同给且指向不同发布 ⇒ 409 `c4_release_version_mismatch`。
3. 发布域非空时，对象主域 + 附域必须包含该域（否则 409 `c4_release_domain_mismatch`）。
4. 快照完整性校验失败（哈希 / 体量 / 形态）⇒ 503 `c4_release_integrity_failed`。
5. **未发布 / 已失效语义不进入运行态编译**；编译绝不回查治理表（治理表原地 UPDATE，
   没有版本可引）。

下游消费样例：`deliverables/semantic-version-sample.json`。

---

## 4. 粒度语义

- `grain.timeUnit` ∈ `NONE` / `DAY` / `WEEK` / `MONTH` / `QUARTER` / `YEAR`；其他 ⇒ 422 `c4_grain_unsupported`。
- `timeUnit=NONE` 时不得给 `timeProperty`（否则 `c4_grain_unsupported`）。
- `timeUnit!=NONE` 时必须有 `timeProperty`：必须属于对象头类（含继承链）、已绑定物理列、
  且 `dataType` 为时间类型（`DATE*` / `TIMESTAMP*`）⇒ 否则 `c4_grain_property_invalid`
  （未绑列 ⇒ `c4_property_not_bound`）。
- 输出：`grain: {timeUnit, timeProperty}`。

---

## 5. 时间语义

- 边界：**左闭右开** `[dateFrom, dateTo)`（`boundary="LEFT_CLOSED_RIGHT_OPEN"`）。
- 两种互斥写法：
  - 显式：`dateFrom` + `dateTo`（都要给，严格 `YYYY-MM-DD`，`dateFrom < dateTo`）；
  - 相对：`monthsBack ∈ [1, 36]` ⇒ `[today - N 月, today)`（复用
    `procurement_query_utils.monthsBackWindow`，端点月末夹齐；`today` 取服务端日期，
    编译测试可注入固定时钟）。
  - 同时给 / 都不给 / 边界非法 ⇒ 422 `c4_time_window_invalid`。
- 时间属性 = `timeWindow.property`，缺省回退 `grain.timeProperty`；必须属于对象头类、
  已绑定、时间类型，否则 `c4_time_property_invalid`（未绑列 ⇒ `c4_property_not_bound`）。
- 输出：`timeWindow: {property, dateFrom, dateTo, boundary}` 或 `null`（未请求时间窗）。
- 确定性：显式时间窗的 `queryHash` 与 `today` 无关；`monthsBack` 解析后的日期进入
  `queryHash`，同一 `today` 下重复编译逐字一致。

---

## 6. 分页与实例引用语义

### 6.1 分页（稳定）

- `pagination: {limit, offset}`；默认 `limit=20`，上限 `200`（与 ONT-04 实例列表同量级），
  `offset ∈ [0, 1_000_000]`；越界 ⇒ 422 `c4_pagination_invalid`。
- 稳定排序键 `pagination.orderBy` = `dimensions`（请求顺序）+ 绑定键属性
  （`keyOrdinal` 升序；无则回退头类已绑定主键按名排序）+ 组织属性（若绑定有）。
  排序键为空且无 `instanceRef` ⇒ 422 `c4_pagination_invalid`（拒绝不可稳定分页的查询）。
- `pagination.nextOffset = offset + limit`（编译期不执行计数；`total` 由执行层回填）。
- 输出示例：`{limit, offset, nextOffset, orderBy}`。

### 6.2 实例引用（可回查）

- 输入 `instanceRef: {orgCode, key}`；**实例键逻辑上包含来源 + 组织 + 业务键**。
- 绑定必须具备组织键属性（候选：`ORG_CODE` / `COMPANY_CODE` / `ORGANIZATION_CODE` /
  `PUR_ORG_CODE` / `PUR_SITE_CODE` / `SITE_CODE` / `FACTORY_CODE`，不区分大小写匹配属性名）
  且至少一个键属性；缺失 ⇒ 422 `c4_instance_key_ambiguous`（绑定无法区分跨组织同号行）。
- `key` 必须覆盖绑定要求的主键/键属性；`orgCode` 必须非空且与 `key` 中组织键一致；
  缺键 / 冲突 ⇒ 422 `c4_instance_key_incomplete`。
- `orgCode` 越出主体可见组织 ⇒ 403 `c4_org_forbidden`。
- 规范化输出：
  ```json
  {
    "sourceKey": "P104_ERP:THBI.DWD_PURCHASE_ORDER_DTL",
    "orgCode": "A",
    "key": {"org_code": "A", "po_line": "10", "po_no": "PO01"},
    "rowKey": "P104_ERP:THBI.DWD_PURCHASE_ORDER_DTL|org=A|po_no=PO01|po_line=10"
  }
  ```
  `rowKey` 逃逸规则：各值 `%`-quote；属性按 `keyOrdinal` 顺序；`orgCode` 用 `org=<quote>`。
- 行级契约：`instanceKeyContract: {orgProperty, keyProperties, rowKeyFormat}` —— 执行层为
  每一结果行生成同一形状的 `instanceRef`（可回查，不传可直接信任的金额/数量）。

---

## 7. 响应契约（输出）

`ControlledQueryPlanRead`（camelCase JSON）：

| 字段 | 说明 |
|---|---|
| `contractVersion` | `p1-04/c4/v1` |
| `objectCode` / `objectName` / `headerClassName` | 对象与头类（来自发布快照） |
| `semanticVersion` / `semanticReleaseId` / `semanticManifestHash` / `semanticSchemaVersion` / `semanticReleaseDomain` / `semanticReleaseStatus` / `semanticBaseReleaseId` | 语义版本标识（§3） |
| `source` | `{sourceKey, datasourceName, bindingRole}`（服务端确定的允许来源；不含主机 / 凭据） |
| `dimensions` | 规范化维度列表 |
| `metrics` | `[{metricName, metricAlias, metricType, aggFunction, unit, grainKeys, kpiCodes}]` |
| `filters` | 规范化条件（`property/operator/value/values`） |
| `effectiveOrgCodes` | 生效组织过滤（`null` = admin 未收窄；否则必为列表，执行层必须按组织属性过滤） |
| `grain` | `{timeUnit, timeProperty}` |
| `timeWindow` | `{property, dateFrom, dateTo, boundary}` \| `null` |
| `pagination` | `{limit, offset, nextOffset, orderBy}` |
| `instanceRef` | 规范化实例引用（若请求提供）\| `null` |
| `instanceKeyContract` | `{orgProperty, keyProperties, rowKeyFormat}` |
| `unit` | 唯一公共指标单位（来自 KPI 目录 `unit`；无指标或单位不一致 ⇒ `null`，**不编造**） |
| `maskedProperties` | 结果层需脱敏的**语义属性名**（来自资产授权 `masked_columns`；执行层必须脱敏） |
| `queryHash` | 规范化查询计划 SHA-256（含语义输入 + 来源 + 生效组织 + 语义版本标识；**不含时间戳 / today 原始值 / 脱敏策略**；权限/脱敏缓存须叠加 `policyVersion`） |
| `rows` | 编译端点恒 `[]`；授权查询服务执行同一编译结果后按本 DTO 回填（每行带 `instanceRef`） |
| `total` | 编译端点恒 `null`；执行层回填 |

**不输出**：SQL 文本、物理列清单、表 schema 细节之外的凭据 / 主机 / 端口、受限列名
（越权错误只给稳定原因码与通用中文提示）。

---

## 8. 稳定原因码与 HTTP 映射

| HTTP | 原因码 | 含义 |
|---|---|---|
| 422 | `c4_invalid_request` | 请求结构不合法（重复项 / 超限 / 空组织项） |
| 422 | `c4_object_not_found` | 发布快照没有该业务对象 |
| 422 | `c4_object_not_queryable` | 对象未绑头类 / 头类无源表 / 主域未启用 |
| 422 | `c4_property_not_in_class` | 属性不属于对象头类（含继承链） |
| 422 | `c4_property_not_bound` | 属性在发布绑定里没有物理列 |
| 422 | `c4_dimension_invalid` | 维度列表非法（空项 / 重复 / 超限） |
| 422 | `c4_condition_invalid` | 受控条件形态非法（算子 / 值形状） |
| 422 | `c4_condition_value_invalid` | 条件值违反属性约束（值域 / 范围 / 正则 / 类型） |
| 422 | `c4_metric_not_found` | 指标不在发布快照 |
| 422 | `c4_metric_class_mismatch` | 指标锚定类与对象类无关联（非法关联） |
| 422 | `c4_grain_unsupported` | 粒度不支持 / timeUnit 与 timeProperty 组合非法 |
| 422 | `c4_grain_property_invalid` | 粒度时间属性不存在 / 非时间类型 |
| 422 | `c4_time_window_invalid` | 时间窗非法（格式 / 上下界 / 两种写法同给） |
| 422 | `c4_time_property_invalid` | 时间属性不存在 / 非时间类型 / 无法解析 |
| 422 | `c4_pagination_invalid` | 分页非法或无法构造稳定排序 |
| 422 | `c4_instance_key_incomplete` | 实例键缺必需键 / 组织键冲突 |
| 422 | `c4_instance_key_ambiguous` | 绑定无法区分同号行（缺组织键或键列） |
| 422 | `c4_source_not_allowed` | 请求声明的来源不是服务端解析出的允许来源 |
| 422 | `c4_source_not_bound` | 对象头类无已确认生效的 BASE 源绑定 / 绑定非法 |
| 422 | `c4_source_ambiguous` | 同一类存在多条 BASE 源绑定 |
| 403 | `c4_subject_unresolved` | 主体不可解析（缺 `userId`） |
| 403 | `c4_object_forbidden` | 主体无权查询该对象头表 / 请求列越权（列级拒绝） |
| 403 | `c4_column_forbidden` | 请求引用了无权列（不回显受限列名与值） |
| 403 | `c4_org_forbidden` | 请求组织超出主体可见组织范围 / 实例引用组织越权 |
| 403 | `c4_source_forbidden` | 数据源对当前主体不可见 |
| 404 | `c4_release_not_found` | 钉住的语义发布不存在 |
| 409 | `c4_release_unavailable` | 当前没有可用的 ACTIVE 语义发布 |
| 409 | `c4_release_inactive` | 钉住的发布不是 ACTIVE（草稿 / 待激活 / 已归档） |
| 409 | `c4_release_domain_mismatch` | 发布域与对象域不一致 |
| 409 | `c4_release_version_invalid` | 钉住的发布 id 非法 |
| 409 | `c4_release_version_ambiguous` | 按版本号 / 域级回退命中多条发布 |
| 409 | `c4_release_version_mismatch` | `releaseId` 与 `semanticVersion` 指向不同发布 |
| 503 | `c4_release_integrity_failed` | 快照完整性校验失败 |
| 503 | `c4_acl_unavailable` | 授权判定不可用（fail-closed） |
| 503 | `c4_source_unavailable` | 发布绑定的数据源不存在 / 已停用 |

所有原因码位于错误响应 `details.code`；错误响应 **不包含** 计划字段、受限列名或值。

---

## 9. 与 C5（知识与证据）的边界

| 维度 | C4（本契约） | C5（A01/A03/P1-05） |
|---|---|---|
| 回答什么 | 「某对象按给定语义条件有哪些实例/指标值」 | 「有哪些制度/条款/文档证据，原文在哪」 |
| 标识 | `semanticVersion` + `semanticReleaseId` + `manifestHash` + `instanceRef.rowKey` | `claimId` / `evidenceId` / `documentId` / `versionId` / `chunkId` / 页码或 Excel 区域 |
| 权限 | 执行层表/行/列/脱敏（P0-01 守卫）+ 组织/对象作用域 | 文档密级/会话归属/撤权重验（A01/A03） |
| 输出 | 结构化行 + 粒度 + 单位 + 过滤 + 时间窗 + 实例引用 | 证据信封 + 定位符 + 回查拒绝原因码 |
| 共享 | 同一 `semanticVersion` 标识；`execution/claim` 由 A02/A03 连接 | **C4 不返回文档摘录；C5 不执行受控实例查询** |

两者可被编排层并列引用；不得互相回退（C4 失败不回退到任意 SQL；C5 失败不捏造条款）。

---

## 10. 下游消费指引

- **ONT-04**：调用 `compileRuntimeControlledQuery`（或 `POST /api/v1/semantic/query/plan`）
  取得计划；实例行 `instanceRef.rowKey` 用 `instanceKeyContract` 生成；指标解释展示
  `metrics[].unit` / `grain` / `filters` / `timeWindow` / `semanticVersion`；
  `maskedProperties` 必须脱敏；`effectiveOrgCodes` 必须作为组织过滤。
- **ONT-05**：规则/函数/试算结果引用的版本标识用 `resolveSemanticVersionRef` 取得
  （**不要**再使用硬编码字符串作为语义版本）；`semanticVersion` 样例见
  `deliverables/semantic-version-sample.json`。
- **P1-08**：应用清单引用 `semanticReleaseId` + `semanticVersion` + `manifestHash`
  三件套（`baseReleaseId` 表示审批基线）。
- **ONT-06**：只读演示按 `releaseId` 钉住同一版发布；不调用写接口；`source` 只展示
  `datasourceName` / `bindingRole`。
