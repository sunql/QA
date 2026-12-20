# P1-04 · 设计（契约 / 配置 / 迁移决定）

## 一、总体结构

```
POST /api/v1/semantic/query/plan          （只读编译端点；ENABLE_SEMANTIC_QUERY 默认关）
  └─ runtime_semantic_compiler.compileRuntimeControlledQuery
       ├─ actorScopeFromUser(CurrentUser)         ← 服务端主体 / 组织 / admin 判定
       ├─ semantic_version_ref.resolveSemanticRelease
       │    ├─ 钉住 releaseId / version → getById / 按 version 查 → 必须 ACTIVE
       │    └─ 未钉住 → 全局 ACTIVE（否则唯一域级 ACTIVE 含该对象）→ 必须 ACTIVE
       ├─ controlled_query_compiler.compileControlledQueryPlan（纯函数，零 IO）
       │    ├─ controlled_query_manifest：对象/头类/域/源绑定/维度/条件/组织收窄
       │    └─ controlled_query_validation：指标/粒度/时间窗/分页/实例键/queryHash
       ├─ object_workbench_access.resolveObjectTableAccess（对象头表授权）
       └─ data_access_guard.assertTablesAllowed（表/列/行/脱敏唯一安全边界）
  └─ 响应 ControlledQueryPlanRead（语义字段 + 语义版本标识 + queryHash；不含 SQL / 物理列）
```

复用面：`semantic_compiler` 产出物（manifest v2）为唯一语义事实源；`semantic_registry_service`
负责 ACTIVE 快照缓存与哈希完整性校验；`semantic_release_service` 的 `createDraftFromManifest →
markValidated → activate` 路径原样用于本包集成测试；`kpi_sql_compiler` / `nl2sql_semantic_guard` /
`data_access_guard` / `business_db_pool` 均未改算法。

---

## 二、候选方案与决策

### D1 —— C4 契约放哪里？

| 候选 | 取舍 |
|---|---|
| A（否决）：塞进 `knowledge/facade.py` 或 `pending_delivery_query` | 知识 Facade 是 C5 证据编排（降级语义不同）；`pending_delivery_query` 是采购行域专用 SQL | 
| B（否决）：在 ONT-04 内自建 | 下游自建第二份权威规则 ⇒ 违反「共用契约由提供方维护，消费方不得自建第二份权威表」 |
| **C（采纳）**：新增独立契约模块 + 纯编译核心 + 薄加载层 | 语义事实来自发布快照；无 IO 核心可单测；权限接线复用 `data_access_guard`；不依赖知识 Facade 开关 |

**决定**：独立 `controlled_query_*` 三文件 + `runtime_semantic_compiler` + `domain/controlled_query_schemas.py`。
文件规模：`controlled_query_compiler.py` 501 行、`_manifest.py` 623 行、`_validation.py` 527 行、
`runtime_semantic_compiler.py` 212 行（均 ≤ 800 行上限）。

### D2 —— 语义版本标识：新建版本表还是复用 ONT-03 发布版本？

| 候选 | 取舍 |
|---|---|
| A（否决）：新建 `semantic_version` 表或独立版本号 | 两套版本体系漂移；ONT-03 已有唯一权威 `semantic_release` + `base_release_id` + 完整性哈希 |
| **B（采纳）**：`SemanticVersionRef = (releaseId, version, manifestHash, schemaVersion, domainCode, status, baseReleaseId)`，只经 `resolveSemanticRelease` 解析 | 不新增表/迁移；下游共享同一版本标识；`baseReleaseId` 仍为审批基线口径；`null` 表示未知（不回填） |

### D3 —— 运行态编译的语义来源？

| 候选 | 取舍 |
|---|---|
| A（否决）：直读治理表（`compileManifest` 现场编译） | 治理表原地 UPDATE ⇒ 无版本可引；未发布草稿会进入运行态（违反 C05） |
| B（否决）：取不到快照时降级直读（`semantic_schema_adapter` 口径） | 问答可用性优先的降级不适用于受控查询：没有版本就无法追溯，也绕过发布裁决 |
| **C（采纳）**：只消费已发布快照；无 ACTIVE / 钉住版非 ACTIVE ⇒ 409/404 稳定原因码 | 与知识路径的「空+降级标记」、schema 闸门的「直读降级」均**刻意不同**（fail-closed） |

### D4 —— 授权边界放哪里？

| 候选 | 取舍 |
|---|---|
| A（否决）：信任请求体里的 `roles` / `orgCodes` / `source` | 越权面；前端可伪造组织与数据源 |
| B（否决）：只在纯编译器里判全部 | 无法读资产授权行 / 行列策略；列允许集与脱敏是执行层事实 |
| **C（采纳）**：两层——① 纯编译器按服务端 `ActorScope` 做组织收窄（越权 403）与来源收窄（非允许来源 422）；② 加载层调 `resolveObjectTableAccess` + `assertTablesAllowed` 做表/列/行/脱敏；列越权 ⇒ 403 `c4_column_forbidden`（不回显列名）；脱敏列以语义属性名回填 `maskedProperties` | 与 P0-01 唯一安全边界同源；请求 DTO `extra="forbid"` 在边界拒绝 `roles` / `datasourceId` / `sql` 等字段 |

### D5 —— API 开关怎么设计？

| 候选 | 取舍 |
|---|---|
| A（否决）：复用 `ENABLE_KNOWLEDGE_FACADE` | 两个面职责不同；关 C4 不应连带关知识查询，反之亦然 |
| B（否决）：不设开关直接挂载 | 新入口默认不可见是仓内既有纪律（ONT-03/ONT-04 同款）；无法做回退验证 |
| **C（采纳）**：新增 `ENABLE_SEMANTIC_QUERY`（默认 `False`），关闭时整组 `/api/v1/semantic/query` 不注册（404）；登记到 `test_feature_flags_two_state._ROUTE_GATES` | 关开关即回退（编译端点无状态、只读）；`main.py` / `_testapp.py` 平行接线同构 |

### D6 —— 确定性摘要怎么定义？

- `queryHash = SHA-256(canonical JSON(planPayload))`；`planPayload` 含契约版本、对象/头类、
  语义版本四元组（releaseId / version / manifestHash / schemaVersion）、来源 key、维度、指标、
  过滤、生效组织、粒度、解析后的时间窗、分页（limit/offset/orderBy）、实例引用、实例键契约、
  引用属性名、单位。
- **不含**：生成时刻 / `today` 原始值（显式时间窗只含解析后日期；`monthsBack` 解析后日期随
  `today` 变化是语义变化）、脱敏策略（权限变化不改语义 hash，缓存须叠加执行层 `policyVersion`）。
- 重复编译结果逐字一致（单测与集成各断言）。

### D7 —— 迁移决定

**无迁移**。核实唯一 head = `0220`（A03）。旧数据兼容：
- 已发布 v2 快照含 `sourceBindings` ⇒ 可直接编译；v1 快照无绑定分区 ⇒ 运行态返回
  422 `c4_source_not_bound`（不猜表）。
- 未发布 / 存量草稿不进入运行态（409）。
- 升级 = 发版新代码 + 按需开 `ENABLE_SEMANTIC_QUERY`；回滚 = 关开关（或回退提交），
  **不动** `semantic_release` / 审计 / 授权数据（无新增表/列/索引）。

### D8 —— 时间 / 粒度边界

- 时间窗统一**左闭右开** `[dateFrom, dateTo)`，与 `procurement_query_utils.dateWindowPredicate`
  同口径；`monthsBack` 复用 `monthsBackWindow(today, N)`（1..36，端点月末夹齐）。
- 粒度白名单 `NONE/DAY/WEEK/MONTH/QUARTER/YEAR`；非 NONE 必须给时间属性且属性为
  `DATE*` / `TIMESTAMP*` 类型（`isTemporalDataType`）。当前 C4 只做语义规范化与边界校验，
  时间截断表达式由执行层 / KPI SQL 编译器按方言生成（C06 已核实当前 `time_scope_renderer`
  仅 Oracle 支持 `{time_scope}` 占位符，PG/MySQL 待验登记）。
- 分页稳定排序 = 维度 + 绑定键属性（`keyOrdinal`）+ 组织属性；空排序键且无实例引用 ⇒ 422。

### D9 —— 与 C5 的分工（契约级）

C4 返回结构化行 / 粒度 / 单位 / 过滤 / 时间窗 / 语义版本 / 实例引用；C5 返回结论 ↔ 证据、
文档版本与定位符。二者共享同一 `semanticVersion` 标识，但**不互相回退**、不互相嵌入正文。
详见 `C4-contract.md` §9。

---

## 三、配置决定

| 开关 | 默认 | 位置 | 说明 |
|---|---|---|---|
| `ENABLE_SEMANTIC_QUERY` | `False` | `config.py:302` / `main.py:952` / `_testapp.py:378` | 关 ⇒ `/api/v1/semantic/query` 不注册（404）；`test_feature_flags_two_state` 已登记 |

端点门禁：路由级 `mustChangePasswordGuard` + `rateLimitDep` + `getDataAccessScope`；端点内
`enforceRouteLimit("60/minute", scope="semantic:query")`；响应 `Cache-Control: no-store`。

## 四、安全考虑（自查）

| 级别 | 项 | 结论 |
|---|---|---|
| HIGH | 任意 SQL / 数据源 / 角色覆盖 | 请求 DTO `extra="forbid"` 边界 422；无自由 SQL 字段；来源由发布绑定解析 |
| HIGH | 越权对象 / 列 / 组织 | 对象级 `resolveObjectTableAccess`；列/行/脱敏 `assertTablesAllowed`；组织收窄服务端推导并 403；错误不回显受限列名/值 |
| MEDIUM | 物理表名出现在 `sourceKey` | 仅逻辑来源串 `datasourceName:schema.table`（无主机/端口/凭据）；是否进一步遮蔽待下游确认（登记） |
| LOW | `queryHash` 含指标/属性元数据 | 仅语义元数据（无数据值、无凭据）；不进浏览器缓存（`no-store`） |
| — | 无 SQL 注入 | C4 编译不拼 SQL；仅向 `assertTablesAllowed` 传内部构造的只读投影做权限判定 |
| — | 无明文凭据 / 个人信息 | 测试夹具用占位密码 `p104-password-sentinel`；样例文件已脱敏 |
