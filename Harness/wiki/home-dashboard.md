# 默认首页（工作台）

登录后的默认落地页 `/home`（`HomeDashboardPage`）。首屏一次往返拿 6 块（问候 / 指标卡 /
待办 / 近期提问 / 本体资产 / 收藏），并**并行**拉第 7 块「常用智能体卡」（到货跟踪，慢卡
独立 loading）。后端入口：`app/api/v1/home.py`（`/home/overview`、`/home/favorites`、
`/home/copilot-cards`）；聚合口径 SSOT：`app/services/home_dashboard_assets_service.py`
与 `app/services/home_dashboard_service.py`。批次历史见
`Harness/changes/2026-12-07-home-dashboard/summary.md`。

## 7 块内容与各自口径

| 块 | 口径 |
|---|---|
| 问候 | `users.display_name`（查不到回落 `userId`）+ 角色码 + 当天日期 |
| 指标卡 | 文档数（密级可见范围）/ 待办数 / 质量问题合计 / **本体资产合计** / 可见数据源数 |
| 待办 | 唯一口径 `WorkflowApprovalQueryService.listMyApprovals`（`matchesHolder`）；未实名 ⇒ 降级 |
| 近期提问 | Copilot（`created_by` 严格隔离）+ chat/doc_qa（`user_id=本人` **或** `IS NULL` 公共区）；两源合并倒序取前 8 |
| 本体资产 | 每可见数据源一行 + `unbound` 桶 + `totals` 合计（三者口径见下） |
| 收藏 | 用户自选菜单叶码 + 可见性过滤 + 默认组回落 + 哨兵清空 |
| 常用智能体卡 | 到货跟踪；非 admin 按采购员工号归属（`BUYER_CODE = users.username` → `buyerCodes`），admin 全量，username 为空不查库 |

### ⚠️ 本体资产：三者不可相加当合计

- `rows[]` = 每个**可见且活跃**数据源一行；`C(ds)` = `source_table` 命中该数据源**全部 owner**
  `schema_cache` 行的类集合（`valid_to IS NULL`）。
- `unbound` = **真·未归属** = 全部有效类 − ∪(**全部存在**数据源（含停用）的 `C(ds)`）；
  ⇒ 未归属桶对所有用户口径一致，**不含不可见数据源的实体**。
- `totals` = **全库口径**（含不可见 / 停用源的实体）——需求原文「所有数据源下一共定义了多少本体」。
- **展示「一共定义了多少本体」必须取 `totals.classCount`**（指标卡 `metrics.ontologyAssetTotal`
  也取它）。**不得**把「未归属 + 各行之和」当合计：同名物理表跨数据源时（生产实证 THBI / ZJTH
  都有 `PRECEIPT`）同一个类被多行各记一次 ⇒ `Σrows` 可 **≥** `totals`。也**不得**用三者之差
  反推任何不可见数据源的信息。
- 未归属桶 KPI = 全库 KPI − Σ(所有存在 ds 的 KPI)（含 `datasource_id IS NULL` 组与
  指向已删数据源的存量组）。

### ⚠️ 到货跟踪卡：`arrivalRate` 是百分数

既有 `orderArrivalRate` 已经是 `82.5` 这类**百分数**（不是 `0.825`）⇒ 卡片 `arrivalRate`
直传直显，前端**不要再 ×100**（否则显示 8250%）。`overdueCount ← notArrivedOrders`。
`scope` 三态（2026-12-08 改定：按采购员工号归属，取代原催货单归属）：

- `ALL`：admin（全量，不加采购员过滤）；
- `MY_ORDERS`：非 admin（`buyerCodes=(username,)`，`users.username` 即采购员工号
  `DWD_PURCHASE_ORDER_DTL.BUYER_CODE`；SQL 两侧 `UPPER()` 折叠大小写）；
- `NONE`：非 admin 且 username 为空（理论不可达）⇒ **不查数据源**，卡片显示引导文案。

> ✅ **生产现状（2026-12-08 闭环）**：原方案依赖催货单 `created_by`，而催货单仅 admin
> 可建 ⇒ 普通用户恒 `NONE`。本批改按订单数据的采购员归属列过滤，非 admin 真正看到
> 自己的采购订单范围；admin 恒 `ALL`。`summary` 与 `bySupplier` **同过滤** ⇒ scoped 卡
> 合计直接取已过滤 summary。催货单受益人字段（`owner_user_id` / `assignee`）不再是前置。
> ⚠️ 方言事实：业务库现役 Oracle 不支持 `= ANY(:array)`，只读适配器也不接收绑定参数 ⇒
> 过滤用既有转义字面量 `IN` 构造（与 `supplierKeys` 同一条安全路径）。

### ⚠️ 收藏：默认组 + 哨兵清空

- 收藏项 = `menu_config.code` 叶子码；写入前用 `resolveVisibleMenuCodes` 过滤（与
  `/api/v1/menu-config` **同一份**可见性口径），不可见 / 不存在的码静默忽略（不 400）。
- **从未设置过**（库里无任何行）⇒ 回落默认组 `DEFAULT_FAVORITE_CODES` ∩ 可见菜单
  （`item.home` / `item.chat` / `item.documents` / `item.opsDashboard`）。
- **显式清空**：`PUT {"codes":[]}` ⇒ 写入哨兵行 `menu_code="__cleared__"` ⇒ 读路径返回 `[]`
  （**不再**回落默认组）。再次 PUT 非空 ⇒ 哨兵被替换。⚠️ 后续任何直接 SELECT
  `user_menu_favorite` 的代码都必须排除哨兵，或一律走 `home_favorites_service` 的函数。
- 首页收藏块与 `GET /home/favorites` 共用 `collectFavoriteCodes` ⇒ 两处口径一致。

## 数据源可见角色（`data_source.visible_roles`）

- 逗号分隔角色码（与 `menu_config.roles` 同存储口径），**NULL / 空 = 全员可见**（向后兼容存量）。
- **admin 恒看全部**（判定时短路，不受该列限制）；但 admin 也**看不到停用（`is_active=false`）数据源**。
- 配置方式：数据源页「可见角色」多选（前端 `DatasourceVisibleRoles`）；空选 ⇒ 提交
  `visibleRoles: null`（= 全员可见）。列表里 admin 仍能看到并编辑该字段（对其它角色生效）。
- 影响面：本体资产 `rows` / `datasourceCount`、文档数（经密级，不直接按数据源）、到货跟踪卡
  的供应商范围均以「可见数据源」为输入。

## 降级语义（单块失败不拖垮整页）

| 情形 | 行为 |
|---|---|
| overview 端点整体失败 | 整页错误态 + 重试（不白屏） |
| 待办块失败（**任何异常，含 DB 级**） | `approvals.available=false` + 空列表；其余块照常；**整页 200** |
| 收藏块失败 | 收藏块降级为空列表；其余块照常；**整页 200** |
| 用户未实名（`isRealIdentity=false`） | 待办块「需使用正式账号查看待办」，不 403 |
| copilot-cards / THBI 不可达 | 仅该卡 `error` 非空（「数据源不可用」），其余块正常 |
| 用户无催货单 | 卡片显示引导文案（`scope=NONE`），不显示空表 |
| 收藏菜单码非法 / 不可见 | 忽略并记 warning（不 400） |
| `schema_cache` 为空 / 脏 JSONB | 脏值跳过；该数据源计数为 0，未命中类进 `unbound` |

⚠️ 待办 / 收藏两块必须用 `begin_nested` **SAVEPOINT** 隔离：overview 走
`REPEATABLE READ READ ONLY` 单事务，DB 级异常会把整个事务置为 aborted，只 `catch`
不隔离仍会让后续块抛 `InFailedSqlTransactionError` ⇒ 整页 500。

## 缓存

- `overview` 30s TTL，key = `(tenantId, userId, 角色指纹)`；`asyncio.Lock` 防击穿；只缓存成功响应。
- 收藏 PUT 后按用户前缀精确清理并推进代际（在途旧快照不写回）。
- 已过期条目不会主动淘汰（键数 = 用户 × 角色指纹，量级可控）。

## 明确不做 / 挂账

- 通用行级权限框架（本批只做数据源级 `visible_roles` + 到货跟踪采购员工号归属两处）。
- `/sessions/chat-history` 既有端点的隔离修复（隐私，另批；首页只用带过滤查询）。
- 待办扩展到催货单 / 条款复核 / 作业指导书（缺归属语义）。
- 首页问答输入框 / 可拖拽 / 个性化布局（YAGNI）。

## 关联

- 设计稿：`docs/superpowers/specs/2026-12-07-home-dashboard-design.md`
- 计划：`docs/superpowers/plans/2026-12-07-home-dashboard.md`
- 变更台账：`Harness/changes/2026-12-07-home-dashboard/summary.md`
- 菜单可见性：`app/services/menu_visibility.py`（`/menu-config` 与收藏共用）
- 文档管线（首页的文档数口径依赖密级）：`Harness/wiki/document-pipeline.md`
