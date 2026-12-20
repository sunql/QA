---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/business_object.py
  - backend/app/api/v1/object_workbench.py
  - backend/app/services/business_object_registry.py
  - backend/app/services/business_object_scope.py
  - backend/app/services/business_object_service.py
  - backend/app/services/object_workbench_service.py
  - backend/app/services/object_workbench_access.py
  - backend/app/domain/models.py
  - backend/app/domain/schemas.py
  - backend/app/main.py
  - backend/scripts/seed_business_objects.py
  - backend/scripts/seed_agent_tool_configs.py
  - frontend/src/App.tsx
  - frontend/src/pages/BusinessObjectPage.tsx
  - frontend/src/pages/business-object/BusinessObjectCardGrid.tsx
  - frontend/src/pages/object-workbench/ObjectWorkbenchListPage.tsx
  - frontend/src/pages/object-workbench/ObjectWorkbenchPage.tsx
  - frontend/src/pages/object-workbench/ObjectModelingWizard.tsx
  - frontend/src/pages/object-workbench/ObjectFieldTable.tsx
  - frontend/src/pages/object-workbench/ObjectFieldDrawer.tsx
  - frontend/src/pages/object-workbench/ObjectKpiDrawer.tsx
  - frontend/src/pages/object-workbench/useObjectWorkbench.ts
  - Harness/changes/2026-12-15-ont-01/summary.md
  - Harness/changes/2026-12-15-ont-02-batch2/summary.md
  - Harness/changes/2026-12-16-v13-d02-ont-01/summary.md
  - Harness/changes/2026-12-16-v13-d03-ont-02/read-policy.md
  - Harness/changes/feat-business-object-dynamic/summary.md
tags: [业务域, 本体治理]
---

# 业务对象与对象工作台（Business Object + Object Workbench）

> 把「业务上的一类单据」（采购订单、供应商、收货…）登记成**可被授权、可被挂指标、可被建模**的目录对象，
> 并以该对象为中心装配本体上下文（主类 / 关联类 / 字段 / 关系 / KPI / 能力位）；
> 边界是**它只做元数据装配与治理，不查业务实例数据**。

## 先答一个最容易误解的问题

**「业务对象 = 本体类的另一种呈现，还是独立的一层模型？」**

**答：是独立的一层模型，但通过 `header_class_id` 与本体类做 1:1 绑定 —— 不是同一张表的两种视图。**

代码证据（缺一不可）：

| 证据 | 位置 | 说明 |
|---|---|---|
| 独立表、独立主键 | `backend/app/domain/models.py:644-686` | `business_object` 表，PK 是 `code VARCHAR(20)`（**不是** `ontology_class.id`） |
| 与本体类 1:1 且**唯一** | `backend/app/domain/models.py:674-678` | `Index("uq_business_object_header_class", "header_class_id", unique=True)` ⇒ **一个本体类只能被一个 BO 当头类**。若是「同一模型的两个视图」，应是 1:N |
| BO 独有本体类没有的维度 | `models.py:663-670`、`models.py:714-733` | `primary_domain_id`（主数据域）+ `business_object_domain`（附域表）+ `name` / `description` / `created_by`。本体类没有域归属概念 |
| 可为空 ⇒ 允许「未绑类对象」 | `models.py:656-662` | 0213（ONT-01）放开 `header_class_id` 可空（如质量异常 NCR），目录里显示「待完善」；唯一索引仍在（PG 把 NULL 视为互不相等） |
| 内容不在 BO 里 | `object_workbench_service.py:453-544` | 工作台的类来自 `ontology_class`、字段来自 `ontology_property`、Join 来自 `ontology_join`、语义关系来自 `ontology_relation` —— **BO 只持有指针与归属，不复制内容** |

所以正确的心智模型是**两层**：

```
业务对象（business_object）        本体类（ontology_class）
  code = 业务码（SUPPLIER/PO）       class_name = 表级类名（Supplier/PurchaseOrder）
  业务视角：一类单据                 数据视角：一张物理表
  绑 1 个头类（可空）  ──FK──▶  头类
  绑 0..N 个 KPI                     头类的属性 = 工作台里的「字段」
  绑 1 主域 + 0..N 附域              本体类没有域
```

**同一 `code` 名词在两个域里含义不同**：`business_object.code = "SUPPLIER"`；
`ontology_class.class_name = "Supplier"`；`business_object.graph_label` 必须**逐字等于**
头类的 `class_name`（守卫见 `business_object_service.py:73-98`，不一致 ⇒ `BusinessObjectGraphLabelMismatchError`）。

⚠️ 反向提醒：`ontology_class.object_owner` 是 **ACL 归属**（谁能改），不是维护元数据；
维护责任另存 `responsible_department` / `responsible_user`（迁移 0216），
见 [[ontology-discovery]] / [[data-permission]]。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/business-objects`（列表 / 卡片双视图） | `GET /api/v1/business-objects` | `business_object`、`business_object_domain` | 目录页；域导航 / 搜索 / 状态筛选 / 分页全部走 URL 参数（`domain/q/status/view/page`）；卡片网格见 `BusinessObjectCardGrid.tsx` |
| `/business-objects/:code` | `GET /api/v1/business-objects/{code}` | 同上 | **详情路由实际渲染的是 `ObjectWorkbenchPage`**（`BusinessObjectPage.tsx:335-371`），旧目录维护弹窗保留在列表页 |
| `/object-workbench`（落地页） | 复用 `GET /api/v1/business-objects` | 同上 | `ObjectWorkbenchListPage.tsx`：只做「列对象 → 进工作台」，不新建后端接口 |
| 工作台 · 对象定义 | `GET /api/v1/object-workbench/{code}` | `ontology_class/property/join/relation` | 一次装配，前端不二次拼装（`object_workbench.py:57-68`） |
| 工作台 · 字段抽屉 | `PUT /api/v1/object-workbench/{code}/fields/{propertyId}` | `ontology_property` | admin + 乐观并发（revision 比对）+ 共享类禁写 |
| 工作台 · 业务能力（KPI） | `GET/POST/DELETE /api/v1/object-workbench/{code}/kpis[/{kpiId}]` | `business_object_kpi`、`kpi_catalog` | 显式挂载 KPI 目录条目；幂等（已关联的跳过） |
| 建模向导（6 步） | `GET /api/v1/object-workbench/modeling-check` + `POST /api/v1/business-objects` + `POST /api/v1/ontology/classes` + `POST /api/v1/ontology/properties` | `business_object`、`ontology_class`、`ontology_property` | 复用既有受控维护能力，不新建审批面 |
| （对象目录维护） | `POST/PUT/DELETE /api/v1/business-objects[/{code}]` | `business_object` | 创建用 `BusinessObjectCodeNew`（只校验格式）；删除前查三张引用表 |

## 业务逻辑

### 1. 目录装配：N+1 已修，且授权过滤**先于**统计

`business_object_service.py:294-328`（`listObjectReads`）：对象 1 条查询 + 附域 1 条批量查询，
**固定 2 条 SQL**（ONT-01.T05 之前是逐行 `buildRead` ⇒ 10 个对象 11 条 SQL、30 个对象 31 条）。

过滤顺序是硬要求（`business_object.py:38-44` 注释）：

```
listObjects(全部) → resolveObjectDirectoryScope(可见 code 集) → 过滤 → listObjectReads(过滤后的 rows)
```

⇒ 隐藏对象的**名称与计数都不出现**在响应里（不是「前端藏起来」）。
`GET /{code}` 对不可见 code 直接 403 + 通用文案，**不回传名称/域/类/描述**
（`business_object.py:57-61`）。

### 2. 目录可见范围：`resolveObjectDirectoryScope`（D02 引入，P0-01 契约）

`backend/app/services/business_object_scope.py:132-223`。口径：

- 可见 = **可查询**（头类源表的完整资产键已授权）**∪ 可维护**（admin；未绑类对象据此可见但不可查询）。
- 资产键解析链：`BusinessObject.header_class_id` → `OntologyClass.source_table` →
  权威目录（`schema_cache`）→ 完整资产键（`business_object_scope.py:73-129`）。
  同一 `source_table` 在不同数据源下解析出不同 `database` 段的资产键 ⇒ **跨数据源同名表不扩权**。
- **fail-closed**：身份不可解析（非 admin 且无 `dbUserId`）或授权读取失败 ⇒ 该数据源不产生任何可见对象，
  **绝不回退全量**（`business_object_scope.py:151-153, 198-205`）。
- **伪冒 admin 拒绝**：`admin` 旁路只在身份可核验时生效（DB 账号存在或是本地默认桩）；
  伪造 `X-User-Id` + `X-User-Roles: admin` 查无 DB 账号 ⇒ 不授 admin（`business_object_scope.py:147-149`）。
- **无跨请求缓存**：每次请求按当前身份实时解析 ⇒ 撤权即时生效（与「2 秒 TTL 缓存」的表级授权口径不同，见 [[data-permission]]）。

三角色实测口径见 `Harness/changes/2026-12-16-v13-d02-ont-01/summary.md` §4：admin 6 个对象可见、
analyst 2 个、readonly 0 个；撤权后立即 0 个。

### 3. 工作台作用域 = 头类 ∪ **一跳**关联类

`object_workbench_service.py:546-573`（`_computeScopes`）：

```
作用域(code) = {header_class_id} ∪
  {join.source/target} ∪ {relation.source/target} ∪ {property.ref_class_id}   （一跳，不递归）
```

⚠️ **共享类按「绑定」展示，不按同名推断**；未绑类对象作用域为空集 ⇒ 工作台无字段。

### 4. 共享类 ⇒ 禁写（本域最硬的约束）

判定：`object_workbench_service.py:575-584`（`_computeOwners`）—— 落在该类作用域内的业务对象数 ≥ 2
⇒ 共享类 ⇒ **禁止在工作台写入该类的字段**。

- 写路径返回 409，`details.code = SHARED_FIELD_BLOCKED`，回传受影响对象列表
  （`object_workbench_service.py:421-430`）。
- 读模型用 `editable = canMaintain and len(owners) <= 1` 表达（`object_workbench_service.py:670`），
  能力位再补一句原因（`object_workbench_service.py:812-814`）。
- **理由**：本体表**没有草稿/生效版分离**（ONT-02 未完成项 U3），写入直接污染生效版 ⇒ 只能回原入口维护。

### 5. 字段写入：乐观并发 + 唯一写路径

`object_workbench_service.py:383-447`：

1. `SELECT ... FOR UPDATE` 行锁串行化并发提交（`:399-401`）。
2. 字段不在该对象作用域内 ⇒ 422（`:406-407`）。
3. **revision 比对**：`_fieldRevision`（`:100-121`）= 字段内容 + `updated_time` 的 sha256 前 32 位。
   不匹配 ⇒ 409 `REVISION_CONFLICT`，**回传服务端当前值**（`:408-420`）⇒ 前端保留用户输入并提供
   「载入服务端当前值」。
4. 共享类 ⇒ 409 `SHARED_FIELD_BLOCKED`（`:421-430`）。
5. **写入复用 `OntologyService.updateProperty`**（`:438-443`）—— 唯一写路径（审计 + 图/向量同步），
   **不在组件内二次发同步请求**。
6. 可写字段白名单 `_FIELD_UPDATE_MAP`（`:70-77`）只有 6 个低风险展示字段：
   `business_name/description/unit/allowed_values/source_column/data_type`。
   ⚠️ **键标志与外键引用不开放**（改动会破坏 Join 目录与 NL2SQL 口径）。

### 6. KPI 来源与口径

- SSOT = **`kpi_catalog`**（业务定义 / 公式 / 分子分母 / 粒度 / 数据来源 / 状态 / owner）。
  `ontology_metric` 只是本体侧镜像，**不作为业务能力的数据源**（`object_workbench_service.py:206-249, 674-712`）。
- 本期口径 = **显式挂载**（`business_object_kpi` 关联表）。
  「按本体作用域自动带出指标」（`ontology_metric.target_class` / `metric_source` 推导）**尚未迁移**，
  登记为后置项（`object_workbench_service.py:679-685`）。
- 挂载幂等：已关联的跳过，返回本次新增的 kpi id；指标必须存在 ⇒ 否则 404（不静默建幽灵关联）
  （`object_workbench_service.py:251-306`）。取消关联未关联 ⇒ 404（`:308-333`）。

### 7. 建模向导：6 步，不新建审批面

`frontend/src/pages/object-workbench/ObjectModelingWizard.tsx`。

| 步 | 做什么 | 落点 |
|---|---|---|
| 0 查重 | `GET /object-workbench/modeling-check?code=&className=`；重名 ⇒ 停在第 1 步并给建议 code（`_suggestCode`：`CODE_2`…，`object_workbench_service.py:366-377`） | 无写入 |
| 1 确认域 | 选主数据域（`listDataDomains(true)`） | 无写入 |
| 2 绑定 | 新建本体类 或 绑定已有类（已有类先拉其既有字段展示） | 无写入 |
| 3 补字段和来源 | 暂存字段清单（属性名 / 别名 / 类型 / 源列 / 单位） | 无写入 |
| 4 校验 | 前端 8 项校验（code 格式 `^[A-Z0-9_]{1,20}$`、名称、主域、类名/绑定、至少 1 字段、字段名非空、字段名不重复） | 无写入 |
| 5 转送审 | **实际是直接落库**：新建类 → 逐条建属性 → `POST /business-objects` | `ontology_class` / `ontology_property` / `business_object` |

⚠️ 「转送审」**名不副实**：本体表无草稿层、审批工作流 `ENABLE_WORKFLOW` 默认关 ⇒ 步骤 5 就是写库
（`ObjectModelingWizard.tsx:182-250` 与文件头注释 5-10 行）。
逐条 `createProperty` 顺序执行 ⇒ **中途失败会留下半成品类**（无事务包裹）。

### 8. 能力位（前端能否点按钮）

`object_workbench_service.py:796-820`（`_buildCapabilities`）：

| 能力位 | 判定 | 依据 |
|---|---|---|
| `canEditFields` | 存在可编辑字段（`canMaintain` 且所属类非共享） | 权限位 + 共享判定 |
| `canQueryInstances` | `resolveObjectTableAccess` 放行 | 头类 → 源表 → 资产键授权；**fail-closed** |
| `canPublish` | `header_class_id` 非空 | 未绑类对象不可发布 |

`object_workbench_access.py:127-171` 的判定顺序：未绑类 → `REASON_NO_BINDING`；主类无源表 →
`REASON_NO_SOURCE_TABLE`；身份不可核验 → `REASON_IDENTITY_UNKNOWN`；无数据源 → `REASON_NO_DATASOURCE`；
资产键命中或旧口径表级授权命中 → 放行；否则 `REASON_NO_GRANT`。

⚠️ **`object_workbench_access.py` 只是能力位判定，不是执行层边界**（文件头 `:11-14` 自述）：
真实查询仍走 `data_access_guard` / `data_permission_resolver`。
它复用召回层同口径的 `filterClassesByAssetKeys`（该函数自述「仅召回层收窄，不是安全边界」）。

## 架构与数据流

### 目录读路径

```
浏览器 BusinessObjectPage
  └─ GET /api/v1/business-objects
       └─ BusinessObjectService.listObjects            (SELECT business_object ORDER BY code)
       └─ resolveObjectDirectoryScope(user, objects)     ← business_object_scope.py
            ├─ select DataSource（全部已登记源）
            ├─ select OntologyClass（全部）
            ├─ 每个源：loadDatasourceAssetCatalog → parseAssetKeyReference → canonicalAssetKey
            ├─ 每个源：resolveEffectiveAssets(user_id, ds_id)   ← data_permission_asset_service
            └─ deriveObjectScope(objects, keyMap, granted, fullAccess, canMaintain)
                 → ObjectDirectoryScope(visible/queryable/maintenance)
       └─ BusinessObjectService.listObjectReads(rows=可见 rows)  ← 固定 2 条 SQL
```

### 详情（工作台）读路径

```
浏览器 /business-objects/:code
  └─ BusinessObjectPage 先调 GET /api/v1/business-objects/{code}   ← 目录门禁（越权 ⇒ 通用拒绝页）
  └─ 渲染 ObjectWorkbenchPage
       └─ useObjectWorkbench(code) → GET /api/v1/object-workbench/{code}
            └─ ObjectWorkbenchService.buildWorkbench
                 ├─ _loadGraph：一次拉 business_object / ontology_class(valid_to IS NULL) /
                 │              ontology_property / ontology_join / ontology_relation /
                 │              ontology_metric / ontology_metric_source /
                 │              business_object_domain / business_object_kpi
                 ├─ _computeScopes（头类 ∪ 一跳关联）
                 ├─ _computeOwners（共享判定）
                 ├─ _buildClasses / _buildFields / _buildJoins / _buildRelations / _buildSiblings
                 ├─ _buildKpis（kpi_catalog JOIN business_object_kpi）
                 └─ _buildCapabilities → resolveObjectTableAccess
```

⚠️ **工作台不取实例数据**。`ObjectWorkbenchPage.tsx:510-521` 的「查实例」「发布」两个按钮
**只有 `disabled` 没有 `onClick`** ⇒ 当前没有「按对象查业务数据」的通道：
工作台既不走 NL2SQL，也不走 RAG，更不走图查询。它只是**元数据装配 + 治理写面 + 能力位展示**。

### 字段写路径

```
ObjectFieldDrawer → PUT /api/v1/object-workbench/{code}/fields/{propertyId}
  └─ requireAdmin（API 层）
  └─ updateField
       ├─ SELECT ... FOR UPDATE ontology_property
       ├─ 作用域校验 → revision 比对 → 共享判定
       └─ OntologyService.updateProperty(...)   ← 唯一写路径（审计 + 图/向量同步）
```

### 建模向导写路径

```
ObjectModelingWizard → POST /api/v1/ontology/classes   （新建类时）
                     → POST /api/v1/ontology/properties（逐条）
                     → POST /api/v1/business-objects     （建 BO）
```

## 接口契约

### 业务对象目录

| 端点 | 鉴权 | 幂等 / 错误码 |
|---|---|---|
| `GET /api/v1/business-objects` | 登录（router 级 `getCurrentUser`） | 响应头 `Cache-Control: no-store`；只返回可见对象 |
| `GET /api/v1/business-objects/{code}` | 登录 | 不可见 ⇒ **403 通用文案**，无受限元数据；⚠️ `code` 路径参数走 `BusinessObjectCodeType`（注册表校验，`business_object.py:50`）⇒ **库里没有的 code 在进入 handler 之前就被 422 拦掉**（不是 404）；注册表若因直写 SQL 而落后于库，则该 code 也会被 422 |
| `POST /api/v1/business-objects` | 登录（**未挂 admin** ⚠️） | 重复 code ⇒ 409；头类已被占用 ⇒ 409（`_translateIntegrityError` 会翻译成「本体类已被 X 占用」而不是笼统的「code 已存在」，`business_object_service.py:100-140`）；主域不存在 ⇒ 409/422 |
| `PUT /api/v1/business-objects/{code}` | 登录（**未挂 admin** ⚠️） | 同上 |
| `DELETE /api/v1/business-objects/{code}` | 登录（**未挂 admin** ⚠️） | 被 `entity_mapping` / `feature_definition` / `document_entity_relation` 任一引用 ⇒ 409（`_REFERENCING_TABLES`，`business_object_service.py:47-51, 330-351`） |

⚠️ **目录的写端点只挂了登录鉴权，没有 `requireAdmin`**（`business_object.py:64-95`），
而对象工作台的写端点挂了 `requireAdmin`（`object_workbench.py:77, 112, 123`）。
同一份数据、两套写门槛 —— 这是**当前代码事实**，不是笔误推断。

### 对象工作台

| 端点 | 鉴权 | 幂等 / 错误码 |
|---|---|---|
| `GET /api/v1/object-workbench/modeling-check` | 登录 | 纯查询；⚠️ **必须声明在 `/{code}` 之前**，否则被路径参数吞掉（`object_workbench.py:47-50`） |
| `GET /api/v1/object-workbench/{code}` | 登录 | 不存在 ⇒ 404（路径参数是普通 `str`，不查注册表）；`canMaintain` = `"admin" in user.roles`（real 模式下 roles 由 DB 加载；**stub 模式下取 `X-User-Roles` 头** ⇒ 伪造 admin 头即可拿到维护能力位） |
| `PUT /api/v1/object-workbench/{code}/fields/{propertyId}` | **admin** | 409 `REVISION_CONFLICT` / 409 `SHARED_FIELD_BLOCKED`（`details.code` 区分）；422 字段不在作用域 |
| `GET /api/v1/object-workbench/{code}/kpis/attachable` | 登录 | 列出 KPI 目录全部条目 + `attached` 标记 |
| `POST /api/v1/object-workbench/{code}/kpis` | **admin** | 幂等（已关联的跳过）；指标不存在 ⇒ 404 |
| `DELETE /api/v1/object-workbench/{code}/kpis/{kpiId}` | **admin** | 未关联 ⇒ 404 |

### 路由与依赖

- `backend/app/main.py:721, 725, 730, 937`：四个 router 都挂了
  `mustChangePasswordGuard` + `rateLimitDep` + `getDataAccessScope`。
- `getDataAccessScope`（`app/dependencies.py:412-438`）把当前用户写成 `RequestScope`
  （`scope_kind` **恒为 `user`**，永不自动豁免为 `system`），是执行层守卫的唯一身份源。

## 规则与约束

### 硬约束

| 约束 | 位置 | 说明 |
|---|---|---|
| `code = upper(code)` | `models.py:679-682` | DB CHECK；新建 code 必须大写字母数字（下划线允许），≤ 20 字符 |
| 一个本体类只能当一个 BO 的头类 | `models.py:674-678` | 唯一索引 |
| 附域 ≠ 主域 | `business_object_service.py:257-267` | 冲突 ⇒ 409 |
| `graph_label` 必须 = 头类 `class_name` | `business_object_service.py:73-98` | 二者皆 NULL 也合法 |
| `primary_domain_id` NOT NULL | `models.py:663-666` | 「有且只有一个主域」由列约束天然保证 |
| 共享类禁写 | `object_workbench_service.py:421-430` | 409 `SHARED_FIELD_BLOCKED` |
| 字段 revision 乐观并发 | `object_workbench_service.py:408-420` | 409 `REVISION_CONFLICT` + 回传服务端当前值 |
| 目录可见 fail-closed | `business_object_scope.py:88-92, 198-205` | 授权读不到 ⇒ 该源不产生可见对象，绝不回退全量 |
| `BusinessObjectCodeType` 运行时校验 | `domain/schemas.py:79-86` | 引用既有 code 时查 `businessObjectRegistry`；未 warmUp ⇒ **RuntimeError**（fail-fast） |

### 注册表（registry）生命周期

`business_object_registry.py`：模块级单例，`main.py:401-403` 在 lifespan 预热。

- `isValid(code)` / `getAll()` 是**同步快路径**；未 warmUp ⇒ 抛 `RuntimeError`（`registry.py:38-42`），
  而不是返回空/False —— 这是有意的 fail-fast。
- 写时失效：`BusinessObjectService` 的 create/update/delete 末尾调 `reloadOne`
  （`business_object_service.py:185, 226, 354`）。
- ⚠️ **`reloadOne` 不会把新 code 写回已 warm 的 `_codes` 之外的地方**：`isValid` 只看内存 frozenset，
  而 `BusinessObjectCodeType` 的 BeforeValidator 用的就是它 ⇒ **新建对象后必须 `reloadOne` 才可用**。
  该调用点已就位，但**任何绕过 service 的直接 INSERT（脚本 / 手工 SQL）不会进 registry** ⇒
  那些 code 在 API 校验里等于不存在。
- Agent 编排 Worker 是**独立进程**，必须单独预热（`app/workers/agent_orchestration_worker.py:88-101`）。

### 已知缺口

| 编号 | 缺口 | 位置 / 依据 |
|---|---|---|
| **N-3** | **`GET /object-workbench/{code}` 对无权用户仍返回 200**（只把 `canQueryInstances` 置 false）。前端靠「先调 `GET /business-objects/{code}` 门禁」兜底，**API 层本身不拦** | `Harness/changes/2026-12-16-v13-d02-ont-01/summary.md` §6 N-3（外部待决，未改以免破坏 D03 证据） |
| **U1** | 语义关系的基数/分区无法显式展示（本体模型无该列） | `Harness/changes/2026-12-15-ont-02-batch2/summary.md` §4 |
| **U3** | 本体表无草稿/生效版双层 ⇒ 共享类只能禁写 | 同上 |
| **U4** | 建模向导「转送审」无审批承载（`ENABLE_WORKFLOW` 默认关、无本体审批面） | 同上 |
| **U5** | **治理表字段级草稿缺失（直写污染）**：本体表无草稿/生效版分离 ⇒ 工作台字段写入直写 `ontology_property`；`revision` 只是乐观并发，**不是**草稿隔离 | `Harness/changes/2026-12-17-v14-ont03/state-map.md` §三（ONT-03 只限制新增入口，未实现字段级草稿） |
| **U6** | **指标 / KPI「口径」分区不在差异引擎覆盖内** ⇒ 「无破坏性变更」只在披露的覆盖范围内成立 | `backend/app/services/semantic_diff_service.py:82-84`（`UNCOVERED_SECTIONS`） |
| — | 目录写端点未挂 `requireAdmin` | `backend/app/api/v1/business_object.py:64-95` |
| — | `seed_business_objects.py` 的 docstring 仍写「0133 收紧 header_class_id NOT NULL ⇒ NCR 不再 seed」，但模型已在 0213 放开可空 ⇒ **文档与代码漂移** | `backend/scripts/seed_business_objects.py:1-11` vs `models.py:656-662` |
| — | 种子只覆盖 5 个 code（SUPPLIER/MATERIAL/PO/GR/IQC），且 IQC 依赖 `ontology_class` 已有 `IncomingInspection` 否则跳过 | `backend/scripts/seed_business_objects.py:45-90` |

### 9. 发布治理面板（ONT-03 · V1.4）：待办 / 差异 / 影响面

工作台的**第四个只读面**（`GET /api/v1/ontology-governance/workbench/{code}`），
回答三个问题：**这个对象身上有哪些在途件？生效快照与待审候选差在哪？这次切换会碰到谁？**

| 段 | 口径 | 权威来源 |
|---|---|---|
| **待办** | 四类来源（发现候选 / 关联复审 / 提案审核 / 待校验发布），按 `kind:id` **稳定键**去重，每条给跳回原审批页的 `href` | `discovery_candidate` / `document_entity_relation_candidate` / `discovery_proposal` / `semantic_release` |
| **差异** | 生效快照（ACTIVE）vs **待审候选**（最新 DRAFT / VALIDATED），按**稳定字段键**、按对象作用域收窄 | `semantic_diff_service.diffManifests`（纯函数） |
| **影响面** | 服务端按**权威事实**算（对象 / 指标 / 语义关系三个本地维度）；清单 / 应用 / 文档三个维度**尚未核验**（C3 / P1-05） | `ontology_impact_service` |

三条不可让步的口径：

1. **不复制审批表** —— 待办是**引用**（kind + 稳定键 + 跳转路径）；审批细节仍在原表里。
2. **敏感内容服务端不下发** —— 备注 / 提交人 / 内部检查结论**任何角色都拿不到**；
   责任人身份**只对管理员**下发（非管理员只拿 `ownerState`）。
3. **影响按权威事实算** ⇒ 「权限不可解析」**不可能**被当成「无依赖」；
   裁剪只发生在展示层，并**报告裁剪条数**（区分「无影响」与「有但不可见」）。

**开关**：独立开关 `ENABLE_ONTOLOGY_GOVERNANCE`（默认关）⇒ 关闭时整组 **404**，
工作台**回落到原页面**（页签不出现）。
⚠️ **与 `ENABLE_SEMANTIC_RELEASE` 分开**：关新入口**不得**连带关掉既有发布管理页。

**写路径的两道服务端重验**（不属于本只读面，但同属 ONT-03）：

| 闸门 | 判据 | 失败 |
|---|---|---|
| **基线一致性** | 候选绑定了审批基线（`semantic_release.base_release_id`）⇒ 激活前必须在**权威侧**（已锁定的当前 ACTIVE）与之相同 | 409 + `BASELINE_MATCH` 校验行 FAIL |
| **影响面 fail-closed** | 影响**未知 / 不完整 / 被截断** ⇒ 不得激活 | 409 + `IMPACT_ASSESSMENT` 校验行 FAIL |

⇒ 两个候选引用同一旧基线时**只有一个切换有效**（旧批准不得覆盖新基线）。
详见 [变更 SSOT · ONT-03 本体治理与发布影响](../changes/2026-12-17-v14-ont03/summary.md)
与 `Harness/changes/2026-12-17-v14-ont03/state-map.md`。

### 与本体治理页的权限口径对比（容易搞混）

| 面 | 读 | 写 |
|---|---|---|
| 本体类 / 属性（`/ontology`） | **读开放**：任何登录用户看全量（四条读路径同口径：列表 / 详情 / 属性 / 分组） | admin + `object_owner` 归属 ACL |
| 业务对象目录（`/business-objects`） | **按对象授权收窄**（P0-01 资产键；无权者连列表都看不到对象名） | 目录端点当前只挂登录；工作台字段端点挂 admin |

依据：`Harness/changes/2026-12-16-v13-d03-ont-02/read-policy.md` §1–§2。
**「读开放」是本体类页的口径，不要套到业务对象目录上。**

## 相关条目

- [[ontology-discovery]] — 本体类 / 属性的发现与治理；业务对象的头类、字段、Join、语义关系全部来自这一层
- [[data-permission]] — 资产键 / 表级授权是对象可见性与「查实例」能力位的唯一授权来源
- [[business-domain]] — 业务域（`data_domain`）与主域 / 附域绑定的上游口径
- [[kpi-metric-technical-form]] — 指标口径六家分家；本条目的 KPI 挂载以 `kpi_catalog` 为 SSOT
- [[chat-service-capabilities]] — NL2SQL 的本体引用口径决定哪些字段能进 SQL
- [[nl2sql-engine]] — 工作台**不**走 NL2SQL；理解这条能避免「以为工作台能取数」的误解
- [[feature-catalog-rules]] — 兄弟新条目：`feature_definition.entity_type` 指向业务对象 code（同一注册表）
- [[data-model]] — 表结构 SSOT 与迁移编号
- [[api-reference]] — 端点全量清单
- [[identity-rbac]] — 兄弟新条目：admin 判定、owner ACL、fail-closed 身份解析
- [变更 SSOT · ONT-01 本体门户与对象目录](../changes/2026-12-15-ont-01/summary.md)
- [变更 SSOT · ONT-02 对象工作台与建模交互](../changes/2026-12-15-ont-02-batch2/summary.md)
- [变更 SSOT · D02 业务对象目录授权](../changes/2026-12-16-v13-d02-ont-01/summary.md)
- [变更 SSOT · D03 本体类详情与工作台回归（读政策）](../changes/2026-12-16-v13-d03-ont-02/read-policy.md)
- [变更 SSOT · feat-business-object-dynamic（动态 code 注册表）](../changes/feat-business-object-dynamic/summary.md)
- [变更 SSOT · ONT-03 本体治理与发布影响](../changes/2026-12-17-v14-ont03/summary.md)
- [变更 SSOT · ONT-03 权威状态与事务边界（state-map）](../changes/2026-12-17-v14-ont03/state-map.md)
