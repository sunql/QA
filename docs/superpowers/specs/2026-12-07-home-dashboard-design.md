# 默认首页（工作台）—— 设计

> 2026-12-07。登录后的默认落地页，聚合「个人工作台」所需的 7 块内容。
> 背景：当前登录后一律跳 `/chat`（`frontend/src/App.tsx:121`），用户进入系统后需要自己在
> 菜单里找功能、看流程状态、看数据资产，本批把这些收敛到一个首页。

## 目标

登录后落地 `/home`，一屏内回答七件事：

1. 我常用的功能在哪（可把某个菜单定义为常用）
2. 我有哪些流程待办
3. 我权限范围内的本体资产（多少数据源、每个数据源下多少本体/属性/指标/关联/语义关系）
4. 有多少文档
5. 我最近常问的问题 / 智能体
6. 有多少质量问题
7. 常用智能体的问答结果（例：采购 Copilot 到货跟踪——采购员看自己范围，admin 看全部）

## 现状（实测定位）

| 位置 | 现状 |
|---|---|
| `frontend/src/App.tsx:121` | `<Route index element={<Navigate to="/chat" replace />} />` ⇒ 登录后落 `/chat` |
| `backend/app/api/v1/ops_dashboard.py:19` | 运行看板（admin-only）——**架构范本**：单端点聚合 + 30s 缓存 + 只读事务 |
| `backend/app/models/rbac.py` | RBAC：`users` / `roles` / `organizations` / `user_roles` / `user_organizations` / `permission_grant`（**只管菜单码，无数据行级**） |
| `backend/app/domain/models.py:1016` | `data_source`：无角色/组织字段 ⇒ **无「角色→数据源」映射** |
| `backend/app/domain/models.py:245` | `ontology_class`：**无 `datasource_id` 外键**（本体全局共享，代码注释标为 R4 已知限制） |
| `backend/app/domain/models.py:1136` | `schema_cache`：`datasource_id` + `schema_data` JSONB（`[{table_name, owner, columns}]`） |
| `backend/app/services/procurement_binding_service.py:236` | `propertyCountMap`——「按绑定分组 + 生效过滤」计数范式 |
| `backend/app/services/ops_dashboard_service.py:551/650` | `collectDashboard` / `getDashboardSummary`——看板 service 骨架 |

### 探索期确认的四条硬事实（决定实现形态）

1. **无行级数据权限**：`delivery_tracking_query` / `pending_delivery_query` 的 SQL 里
   `actor`/`departments`/`created_by` **零命中**，查询固定打 THBI 全量。唯一带用户归属的
   业务数据是 `procurement_chase_draft.created_by`。
2. **「质量问题」是三套并行实体**：`data_quality_violation_sample.total_violations`（数据质量违规）、
   `evaluation_report.snapshot`（评估报告）、`workbook_issue.review_status=OPEN`（作业指导书解析问题）。
3. **会话隔离不一致**：`/sessions/chat-history` **不按用户过滤**（会列出所有人的最后一问；
   `session_message.user_id` 存量 1032 行中 920 行为 NULL）；Copilot 会话
   （`procurement_copilot_conversation.created_by`）**严格隔离**。
4. **待办只有一套真按人过滤**：`approval_task` + `WorkflowApprovalQueryService.listMyApprovals`
   （`matchesHolder` 三判据：任务指定人 / 矩阵指定人 / 角色命中）。其余（催货单、条款复核、
   作业指导书）均为 admin-only 且无归属 ⇒ **不计入首页待办**（挂账）。

## 关键裁决（用户已定）

| 议题 | 裁决 |
|---|---|
| 常用功能 | **用户自选 + 服务端持久化**（新表 `user_menu_favorite`）；新用户默认给一组 |
| 本体资产权限口径 | **按角色过滤数据源**（`data_source.visible_roles` 加列；NULL/空 = 全员可见；admin 恒看全部） |
| 到货跟踪数据范围 | **按采购员工号归属过滤**（`DWD_PURCHASE_ORDER_DTL.BUYER_CODE` = `users.username`；admin 全量）—— 2026-12-08 裁决取代原催货单归属方案 |
| 质量问题口径 | **两类分列**：数据质量违规数 + 作业指导书待复核问题数 |
| 近期提问来源 | **Copilot 会话（已隔离）+ 补 `user_id` 过滤的 chat 历史**（存量 NULL 行定义��公共区」） |
| 本体→数据源归属 | **路径 B**（`source_table` ↔ `schema_cache`），复用漂移检测的匹配规则；额外「未归属」桶 |

---

## 一、架构

```
┌── 前端 ────────────────────────────────────────────────┐
│ /home  HomeDashboardPage（新增）                        │
│  ├─ components/home/ 7 个组件（问候/指标行/常用功能/     │
│  │                    待办/近期提问/智能体卡/资产表）    │
│  ├─ api/home.ts（2 个端点 client）                     │
│  └─ 侧栏 NavItem 加 ☆ 收藏按钮                          │
└───────────────┬────────────────────────────────────────┘
                │ GET /api/v1/home/overview   （PG 统计，30s 缓存）
                │ GET /api/v1/home/copilot-cards（打 THBI，独立降级）
                │ GET/PUT /api/v1/home/favorites（收藏 CRUD）
┌── 后端 ───────┴────────────────────────────────────────┐
│ api/v1/home.py                                         │
│  ├─ home_dashboard_service.py（聚合统计 + 只读快照）     │
│  ├─ home_copilot_cards_service.py（供应商范围解析 + 到货跟踪）│
│  └─ home_favorites_service.py（收藏读写）                │
│ domain/home_schemas.py（CamelModel DTO）                │
└─────────────────────────────────────────────────────────┘
```

**为什么 overview 与 copilot-cards 分开**：到货跟踪要打 THBI Oracle（秒级 + 连接池压力），
与首屏 PG 统计混在一个端点会拖慢整页；分开后智能体卡失败只降级该卡，不影响其他六块。

**数据流**：`/home` 首屏 → `overview`（一次往返拿 6 块）→ 并行拉 `copilot-cards`（慢卡独立 loading）。

## 二、后端接口

### 2.1 `GET /api/v1/home/overview`

**鉴权**：登录即可（非 admin-only——这是每个人的工作台）。**必须改密守卫** + 限流（与 ops-dashboard 同款注册方式）。

**返回结构**（CamelModel）：

```jsonc
{
  "greeting": { "displayName": "孙工", "roleCodes": ["user"], "date": "2026-12-07" },
  "metrics": {
    "documentCount": 128,          // 权限范围内文档数
    "documentVisibleOf": 128,       // 分母口径（可见总量）
    "pendingApprovalCount": 3,     // 流程待办
    "qualityIssueCount": 12,       // 质量问题合计（两类之和）
    "ontologyAssetTotal": 64       // 本体资产 = **全局合计**（totals.classCount）
                                    // ⚠️ **不是**「未归属 + 各数据源」：未归属桶只含
                                    // 「不绑定任何存在数据源」的类，且各行之和可能 > 合计
                                    // （同名物理表跨 ds 时一类被多行计）⇒ 展示用 totals
  },
  "approvals": {                   // 待办块（最多 5 条明细）
    "items": [
      { "id": 12, "title": "合同审批 A-102", "dueAt": "2026-12-09T10:00:00Z",
        "linkUrl": "/workflow/approvals", "type": "APPROVAL" }
    ],
    "total": 5,                    // 命中待办总数（items 只截取前 5 条）
    "available": true              // false = 用户未实名 / 待办块降级，不是「没有待办」
  },
  "recentQuestions": [             // 裸数组（按 askedAt 倒序）
    { "source": "COPILOT", "question": "某供应商逾期交货怎样扣款？",
      "conversationId": "...", "linkUrl": "/procurement/copilot", "askedAt": "..." }
  ],
  "ontologyAssets": {
    "datasourceCount": 8,          // 可见数据源数
    "rows": [
      { "datasourceId": 1, "datasourceName": "THBI Oracle",
        "classCount": 40, "propertyCount": 2600, "metricCount": 9, "kpiCount": 6,
        "joinCount": 55, "relationCount": 8, "attribution": "SCHEMA_MATCH" }
    ],
    "unbound": {                    // 未归属桶（治理信号）
      "classCount": 4, "propertyCount": 26, "metricCount": 3, "kpiCount": 6,
      "joinCount": 5, "relationCount": 2
    },
    "totals": { "classCount": 64, "propertyCount": 4213, "metricCount": 12,
                "kpiCount": 12, "joinCount": 90, "relationCount": 10 }
  },
  "favorites": ["item.chat", "item.documents", "item.opsDashboard"]
}
```

**统计口径细则**：

- **文档数**：按当前用户密级可见范围计数（复用既有密级过滤 helper）。
- **待办**：唯一口径 = `approval_task` + `matchesHolder`（`WorkflowApprovalQueryService.listMyApprovals`）。
  要求 `isRealIdentity`（否则 403 `APPROVAL_REAL_AUTH_REQUIRED`）——首页对未实名用户降级为「不展示待办」，不报错。
- **质量问题（两类分列）**：
  - 数据质量违规数 = `SUM(data_quality_violation_sample.total_violations)`（口径 a）
  - 作业指导书待复核 = `COUNT(workbook_issue WHERE review_status='OPEN')`（口径 c，5c 看板已用同口径）
  - DTO 分两个字段 `dqViolationCount` / `workbookIssueCount`，`qualityIssueCount` 为二者之和
- **近期提问**：
  - Copilot 会话：`procurement_copilot_conversation.created_by = 当前用户`（已隔离，直接用 `listOwnedConversations`）
  - chat/doc_qa 历史：`session_message.user_id = 当前用户` **或** `user_id IS NULL`（存量公共区）
    ⇒ **本批必须补 `user_id` 过滤**（现有 `/sessions/chat-history` 无过滤，不可直接复用）
  - 两源合并按 `askedAt` 倒序，各取前 N，来源标记 `source: COPILOT | CHAT`
- **本体资产（按可见数据源）**：
  - 可见数据源 = `data_source` 中 `is_active` 且（`visible_roles` 为空 OR 含当前用户任一角色 OR 用户是 admin）
  - 归属：`ontology_class.source_table` ↔ `schema_cache`（该 datasource_id 的 `schema_data` 表名集合）
    —— **匹配规则复用漂移检测**（`schema_introspection_service.py:805-812`：裸表名 + `OWNER.TABLE` 限定名，
    大小写不敏感）⇒ 提取为共享纯函数 `buildSchemaTableIndex(schemaData)`，漂移服务与首页共用
  - 计数：
    | 列 | 口径 |
    |---|---|
    | 本体 classCount | \|C(ds)\|，C(ds) = source_table 命中该 ds 的类集合（`valid_to IS NULL`） |
    | 属性 propertyCount | `ontology_property WHERE class_id ∈ C(ds)` |
    | 指标 metricCount | `ontology_metric WHERE target_class_id ∈ C(ds)`（本体指标，status 计入全部） |
    | KPI kpiCount | `kpi_catalog WHERE datasource_id = ds`（**有直接 FK**，独立归属） |
    | 关联 joinCount | `ontology_join WHERE source_class_id ∈ C(ds) OR target_class_id ∈ C(ds)` |
    | 语义关系 relationCount | `ontology_relation WHERE source_class_id ∈ C(ds) OR target_class_id ∈ C(ds)` |
  - **未归属桶** = 全部有效类 − Σ 各 ds 的 C(ds)，按同一规则计数
  - 合计行 = 全库计数（与各行之和可能不等——未归属桶会补齐差值，DTO 里 `totals` 独立算）
  - **一律读 PG，不碰 Neo4j**（图是镜像，可能滞后）
  - `attribution` 字段标注口径来源（`SCHEMA_MATCH`；未来若接入 `procurement_source_binding` 则加 `BOUND`）

**实现约束**（照 ops-dashboard 范式）：
- 单请求内 `REPEATABLE READ READ ONLY` 同快照 ⇒ **必须用独立 session factory**，`SET TRANSACTION` 须为会话首句
- 30s TTL 缓存 + `asyncio.Lock` 防击穿；只缓存成功响应；key = (userId, roleCodes 指纹)
  （不同用户的可见数据源不同 ⇒ 缓存键必须含用户维度）
- 只读 service 与 SQL 分离（`home_dashboard_sql.py`），守 800 行红线

### 2.2 `GET /api/v1/home/copilot-cards`

**鉴权**：登录即可。

**返回**：

```jsonc
{
  "cards": [
    { "type": "DELIVERY_TRACKING", "title": "到货跟踪", "scope": "MY_ORDERS",
      "scopeLabel": "我的采购订单范围",
      "summary": [ { "supplierCode": "S001", "supplierName": "某供应商",
                     "arrivalRate": 82.5, "overdueCount": 3 } ],
      "total": { "overdueCount": 3, "arrivalRate": 82.5 },
      // ⚠️ arrivalRate 是**百分数**（82.5 = 82.5%），与既有 loader `_rate` 口径一致
      //    —— 前端**直接展示**，**不得再 ×100**（否则显示 8250%）
      "asOf": "2026-12-07", "error": null }
  ]
}
```

**数据范围实现**（用户裁决 2026-12-08：按采购员工号归属过滤）：

```
admin    → 不传 buyerCodes = 全量（scope = "ALL"）
非 admin → buyerCodes = (user.userId,)（users.username 即员工号，方案 A）
           传入 loadDeliveryTrackingOverview()（scope = "MY_ORDERS"）
```

- 复用 `GET /procurement/delivery-tracking/overview` 的既有查询路径（零 LLM）
- SQL 层为**窗口汇总 + 供应商分组**两条查询各加可选过滤，`summary` 与 `bySupplier`
  **同过滤** ⇒ scoped 卡的合计直接取已过滤的 `summary`（不再由 `bySupplier` 聚合绕路）
- **非 admin 且 username 为空（理论不可达）⇒ scope = "NONE"，卡片显示「你还没有采购订单数据，
  暂无可展示的到货跟踪数据」**（不是空表格；不查数据源）
- 非 admin 的 `username` 无匹配订单 ⇒ 空数据态（`scope=MY_ORDERS`、全 0），不是错误
- 该端点单独失败 ⇒ 前端只降级此卡（显示「数据源不可用」），其余六块不受影响

> ✅ **挂账已闭环（2026-12-08）**：原催货单归属方案（`procurement_chase_draft.created_by`
> 恒为 admin ⇒ 普通用户生产上恒 `NONE`）被本批废弃，改按 `DWD_PURCHASE_ORDER_DTL.BUYER_CODE`
> 归属（更权威，不依赖谁建单）。催货单受益人字段（`owner_user_id` / `assignee`）不再阻塞本卡。
> 实施偏差：业务库现役 Oracle 不支持 `= ANY(:array)` 且只读适配器不接收绑定参数 ⇒ 过滤用
> 仓库既有的转义字面量 `IN` 构造（值侧大写 + 列侧 `UPPER()`），与 `supplierKeys` 同一条路径。

### 2.3 收藏接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/home/favorites` | `{ "codes": ["item.chat", ...] }`（空 ⇒ 返回默认组） |
| PUT | `/api/v1/home/favorites` | `{ "codes": [...] }` 全量覆盖（幂等）；越权/不存在的菜单码忽略并记 warning |

- 收藏项必须是**当前用户可见的菜单码**（用既有菜单可见性判定过滤）⇒ 防越权写入不可见菜单
- 默认组（收藏为空时回落）：`item.home` / `item.chat` / `item.documents` / `item.opsDashboard`
  —— 只保留该用户**实际可见**的那些

## 三、数据模型（迁移 0199）

### 3.1 新表 `user_menu_favorite`

| 列 | 类型 | 约束 |
|---|---|---|
| `id` | BIGINT PK | |
| `user_id` | VARCHAR(64) NOT NULL | 用户名（与 `session_message.user_id` / `users.username` 同口径） |
| `menu_code` | VARCHAR(64) NOT NULL | `menu_config.code` |
| `created_time` / `updated_time` | TIMESTAMPTZ | TimestampMixin |

- 唯一约束 `uq_user_menu_favorite` = `(user_id, menu_code)`
- 索引 `ix_user_menu_favorite_user` = `(user_id)`
- ORM ⇄ 迁移**逐字对称**（本仓 schema drift 已知坑）
- ⚠️ 表名**不**以 `procurement_` 开头 ⇒ 无需进 `procurement_scope_ruling.py` 目录（守卫只扫 `procurement_*`）

### 3.2 `data_source.visible_roles`

| 列 | 类型 | 说明 |
|---|---|---|
| `visible_roles` | VARCHAR(512) NULL | 逗号分隔角色码；**NULL/空 = 全员可见**（存量零改动，向后兼容） |

- 与 `menu_config.roles`（同表已有）**完全同构**（逗号分隔字符串）
- **admin 恒看全部**：判定时短路，不受该字段限制
- DTO：`DataSourceCreate` / `DataSourceUpdate` / `DataSourceRead` 各加 `visibleRoles: list[str] | None`
  （CamelModel 输出数组，存储用逗号串——与 `menu_config` 的处理方式一致）
- 数据源管理页（`DatasourcePage.tsx`）加多选「可见角色」控件

## 四、前端

### 4.1 路由与菜单

- 新增路由 `home` → `HomeDashboardPage`
- `<Route index>` 从 `Navigate to="/chat"` 改为 `Navigate to="/home"`
- `/chat` 保留为独立菜单入口（问答不丢）
- 菜单种子新增「首页」（`section.foundation`，`sort_order` 430，在运行看板之前）
- 种子脚本 `backend/scripts/seed_menu_config.py` 追加（幂等 upsert）

### 4.2 页面布局

```
┌─────────────────────────────────────────────────────────────────┐
│ 早上好，孙工                    [admin]  今天是 2026-12-07      │
├─────────────────────────────────────────────────────────────────┤
│ 文档总数 128 │ 待我审批 3 │ 质量问题 12 │ 本体资产 64 │ 数据源 8 │
├──────────────────────────┬──────────────────────────────────────┤
│ 常用功能                  │ 流程待办                             │
│ ★ 问答      ★ 文档中心   │ ① 合同审批 A-102  剩2天               │
│ ★ 运行看板   ☆ 采购协同   │ ② 催货单 CH-2026...  剩5小时         │
├──────────────────────────┼──────────────────────────────────────┤
│ 近期提问                  │ 常用智能体 · 到货跟踪                │
│ · 某供应商逾期交货怎样扣款？│ 供应商A 到货率 82% 逾期 3 单        │
│ · E281制动踏板作业指导书   │ （范围：我的催货单 / 全部）          │
├──────────────────────────┴──────────────────────────────────────┤
│ 本体资产（按可见数据源）                                        │
│ 数据源        本体  属性  指标  KPI  关联  语义关系              │
│ THBI Oracle    40   2600   9    6   55    8                   │
│ SRM-TH-01      20   1300   2    1   20    1                   │
│ 未归属          4     26   1    5    5    2                   │
│ 合计          64   4213  12   12   90   10                   │
└─────────────────────────────────────────────────────────────────┘
```

### 4.3 组件拆分（守 200–400 行/文件、800 行红线）

| 文件 | 职责 |
|---|---|
| `pages/HomeDashboardPage.tsx` | 页面骨架 + 数据编排（≤200 行） |
| `components/home/HomeGreetingBar.tsx` | 问候条 |
| `components/home/HomeMetricsRow.tsx` | 指标行（复用 `components/common/MetricCard`） |
| `components/home/HomeFavoritesCard.tsx` | 常用功能卡（⭐ 切换） |
| `components/home/HomeApprovalsCard.tsx` | 流程待办卡 |
| `components/home/HomeRecentQuestionsCard.tsx` | 近期提问卡 |
| `components/home/HomeCopilotCards.tsx` | 常用智能体卡（含独立 loading/降级） |
| `components/home/HomeOntologyAssetsCard.tsx` | 本体资产表 |
| `components/home/homeFormat.ts` | 数值/时间格式化纯函数（单测） |
| `api/home.ts` + `types/home.ts` | API client 与类型 |

- 栅格用 antd `Row/Col`（24 栅格：指标行 5×~4，下方 2×12）
- 空态：本体资产表空 ⇒ 「暂无可访问数据源」；待办空 ⇒ 「暂无待办」
- 收藏交互：侧栏 `NavItem` hover 出现 ☆（复用同一收藏 API）；首页卡内 ⭐ 点击切换
- 登录后跳转：`LoginPage` 已按 `loc.state.from` 跳转 ⇒ 保持原逻辑，`/` index 改指 `/home` 即生效

### 4.4 数据源可见角色（配套 UI）

`DatasourcePage.tsx` 表单加「可见角色」多选（选项来自 `GET /roles` 现有接口）：
- 空 = 全员可见（默认，存量行为不变）
- admin 用户在列表里看到所有数据源（恒全部），但配置字段对 admin 仍可编辑（对其他角色生效）

## 五、错误处理与降级

| 情形 | 行为 |
|---|---|
| overview 端点失败 | 整页错误态 + 重试按钮（不白屏） |
| copilot-cards 失败 | 仅该卡降级为「数据源不可用」，其余六块正常 |
| THBI 不可达 | 同上（到货跟踪依赖 Oracle） |
| 用户无催货单 | 卡片显示引导文案，不显示空表 |
| 用户未实名（`isRealIdentity=false`） | 待办块降级为「需使用正式账号查看待办」，不 403 |
| **待办块异常（任何异常，含 DB 级）** | 该块降级为 `available=false`，**其余块照常返回**（SAVEPOINT 隔离，事务不被 abort） |
| **收藏块异常（控制器裁决，2026-12-08）** | 该块降级为空列表，其余块照常 —— 裁决理由：首页「收藏为空」远好于整页 500；菜单/授权基础设施故障不应拖垮整页 |
| 收藏菜单码非法/不可见 | 忽略该码并记 warning（不 400 打断前端） |
| **PUT 空收藏数组** | 写入哨兵行（`__cleared__`）⇒ 读路径返回 `[]`（用户显式清空，**不**回落默认组）；从未设置过 ⇒ 回落默认组 |
| schema_cache 为空 | 该数据源各计数为 0；类计入「未归属」桶 |
| Redis/缓存不可用 | 退化为无缓存直查（不报错） |

## 六、测试与验收

### 硬验收

1. 迁移 0199：`user_menu_favorite` 存在 + 唯一约束；`data_source.visible_roles` 存在
2. `GET /home/overview` 登录 200；**未登录 403**（本系统匿名拒绝码实测为 403 非 401；404 才是路由未注册）
3. 收藏：PUT → GET 回读一致；写入不可见菜单码被忽略
4. 本体资产：与直查 SQL 逐项相等（本体/属性/指标/KPI/关联/语义关系 + 未归属 + 合计）
5. 待办：只返回 `matchesHolder` 命中的任务（非 admin 不得看到他人待办）
6. 近期提问：不含其他用户的提问（Copilot 与 chat 两源都验）
7. 到货跟踪卡：采购员 scope=MY_ORDERS（`buyerCodes=(username,)`）、admin scope=ALL；
   采购员结果 ⊆ admin 结果；非 admin 的合计取**过滤后** summary（不是全量）
8. 质量问题两类分别断言（DQ 违规数 / workbook_issue OPEN 数）
9. 前端：侧栏 ☆ 可收藏；首页 7 块渲染；空态不报错；`/` 跳 `/home`
10. 回归：ops-dashboard / chat / documents / procurement copilot 不回归

### 测试层次

- **单测**：格式化纯函数；`buildSchemaTableIndex` 匹配规则（裸名/限定名/大小写）；收藏默认组回落；scope 解析（催货单 → 供应商集合）
- **集成**：真 PostgreSQL + 真会话；覆盖上面 1–8
- **前端**：vitest 覆盖各卡渲染与空态；`tsc` 0 错误

## 七、明确不做

- ❌ 不做「可拖拽排序的卡片布局」/ 个性化布局配置
- ❌ 不做首页内的问答输入框（问答仍是独立页）
- ❌ 不做「通用行级数据权限框架」——本批只实现 `visible_roles`（数据源级）+ 采购员工号归属过滤（到货跟踪）两处具体口径
- ❌ 不把催货单/条款复核/作业指导书纳入待办（缺归属语义，挂账）
- ❌ 不做首页级的用户画像/行为分析埋点
- ❌ 不改 `session_message.user_id` 的存量 NULL 数据（只改读口径）

## 八、挂账（本批不做，另立批次）

| 项 | 原因 |
|---|---|
| 待办扩展到催货单/条款复核/作业指导书 | 这三者无「归属」字段，需先设计归属模型 |
| 通用行级数据权限框架 | 本批只做两处具体口径，不铺框架 |
| 本体→数据源的 `procurement_source_binding` 确认绑定口径 | 本批用 schema 匹配（覆盖 60/64）；绑定口径（8/64）可作为未来 `attribution=BOUND` 的补充 |
| `/sessions/chat-history` 的隔离修复 | 本批只在新首页用带过滤的查询；**既有端点仍不隔离**（隐私风险，建议单独批修） |
| 首页问答输入框 / 卡片拖拽 | YAGNI |

## 九、任务切分（预判，writing-plans 阶段细化）

1. T1 迁移 0199 + ORM + `visible_roles` 字段与 DTO
2. T2 `buildSchemaTableIndex` 共享纯函数（从漂移服务提取）+ 单测
3. T3 `home_dashboard_service` + SQL（本体资产/文档数/质量问题/待办/近期提问聚合）
4. T4 `home` API 端点 + DTO + 双注册
5. T5 收藏（service + 端点 + 表）
6. T6 `home_copilot_cards_service`（催货单归属 → supplierKeys → 到货跟踪）
7. T7 前端 API client + 类型 + 路由 + 菜单种子
8. T8 前端页面与 7 个组件
9. T9 侧栏 ☆ 收藏交互 + 数据源可见角色 UI
10. T10 端到端验证 + 文档收口

## 关联

- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md`（V0.1 全文）
- 运行看板（架构范本）：`Harness/changes/2026-12-05-batch5c-ops-dashboard/summary.md`
- 生效时间闸：`Harness/changes/2026-12-05-effective-time-publish-gate/`
