---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/menu_config.py
  - backend/app/api/v1/system_config.py
  - backend/app/api/v1/audit.py
  - backend/app/api/v1/ops_dashboard.py
  - backend/app/api/v1/branding.py
  - backend/app/api/v1/system.py
  - backend/app/services/menu_config_service.py
  - backend/app/services/menu_visibility.py
  - backend/app/services/ops_dashboard_service.py
  - backend/app/services/ops_dashboard_sql.py
  - backend/app/services/routing_metrics_service.py
  - backend/app/services/service_status_service.py
  - backend/app/services/audit_service.py
  - backend/app/services/outbox_service.py
  - backend/app/services/branding_service.py
  - backend/app/services/system_config_service.py
  - backend/app/workers/audit_worker.py
  - backend/app/domain/models.py
  - backend/app/domain/schemas.py
  - backend/app/domain/ops_dashboard_schemas.py
  - backend/app/main.py
  - backend/app/tests/_testapp.py
  - backend/app/tests/unit/test_menu_config_delete_guard.py
  - backend/scripts/seed_menu_config.py
  - backend/scripts/seed_system_config.py
  - backend/scripts/restore_local_menu.py
  - frontend/src/pages/AdminMenusPage.tsx
  - frontend/src/pages/AdminSystemConfigPage.tsx
  - frontend/src/pages/AdminAuditPage.tsx
  - frontend/src/pages/OpsDashboardPage.tsx
  - frontend/src/pages/RoutingMetricsPage.tsx
  - frontend/src/pages/ServiceStatusPage.tsx
  - frontend/src/components/ops/useOpsDashboardPolling.ts
  - frontend/src/api/opsDashboard.ts
  - frontend/src/api/kpiGovernance.ts
tags: [业务域, 管理台, 可观测性, 运维]
---

# 管理台与可观测性（菜单 / 系统配置 / 审计 / 运行看板 / 服务状态）

> 管理员的操作面与系统的运行观测面：菜单树怎么改、运行时参数在哪改、
> 谁改过什么、现在跑得健不健康。边界是**运维与治理操作**，不含业务数据与
> 指标口径本身。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/admin/menus`（`AdminMenusPage`） | `GET /api/v1/menu-config/admin` | `menu_config` | 全量扁平行（含不可见项 / `parent_code` / `has_children`） |
| 同上 | `GET /api/v1/menu-config/tree` | `menu_config` | 嵌套树（多根，按 `(sort_order, id)`），供 antd Tree + 拖拽改父级 |
| 同上 | `POST` / `PUT /api/v1/menu-config[/{code}]` | `menu_config` | 新增 / 编辑节点（admin-only）；**code 创建后不可变** |
| 同上 | `DELETE /api/v1/menu-config/{code}` | `menu_config` + `permission_grant` | 删除叶子节点；section 含子项 ⇒ **409**；FK 级联清授权 |
| （侧边栏） | `GET /api/v1/menu-config` | `menu_config` + `permission_grant` | 当前调用方可见菜单（嵌套 `sections` + `children`） |
| `/admin/system-config`（`AdminSystemConfigPage`） | `GET /api/v1/admin/system-config` | `system_config` | 全量列表（**任何登录用户**可读；admin-only 靠菜单 grant 隐式约束） |
| 同上 | `GET /api/v1/admin/system-config/{key}` | `system_config` | 按 key 查（**admin-only**）；不存在 ⇒ 404 |
| 同上 | `POST /api/v1/admin/system-config` | `system_config` + `audit_log` | 新增一行（**admin-only**，201）；key 已存在 ⇒ **409**；key 规则 `^[A-Za-z][A-Za-z0-9_.-]*$` ≤64；audit_log 同事务写 CREATE |
| 同上 | `PUT /api/v1/admin/system-config/{key}` | `system_config` + `audit_log` | 改 value（**admin-only**）；audit_log 同事务写入 |
| （登录页） | `GET /api/v1/branding` | `system_config`（4 键） | **公开**只读品牌配置；`Cache-Control: no-store` |
| `/admin/audit`（`AdminAuditPage`） | `GET /api/v1/audit` | `audit_log` | 全局查询（entity_type / action / actor / entity_id / 时间窗） |
| 同上 | `GET /api/v1/audit/export?format=csv\|json` | `audit_log` | 流式导出（最大 100k 行） |
| 同上 | `GET /api/v1/audit/by-entity/{type}/{id}` \| `/by-actor/{actor}` | `audit_log` | 按实体 / 按用户查 |
| `/ops-dashboard`（`OpsDashboardPage`） | `GET /api/v1/ops-dashboard/summary` | `document_processing_job` / `document_index_run` / `document_catalog` / `document_version` | 运行看板汇总（admin-only；30s 服务端缓存） |
| `/status`（`ServiceStatusPage`） | `GET /api/v1/system/status` | — | 依赖服务连通性（PG / Neo4j / Milvus / Embedding），**登录即可** |
| ⚠️ **未挂路由** | ⚠️ **后端无此端点** | `session_message` | `RoutingMetricsPage` + `routing_metrics_service` 存在但**端到端未接通** |

## 业务逻辑

### 菜单管理：UI 优先策略（这是最容易搞错的一条）

菜单遵循 **UI 优先**：用户在「菜单管理」里做的调整（自定义分区、归位、文案、
图标、排序、隐藏）**只存在于运行库**，仓库里的种子清单只是「初始值 / SSOT 起点」，
**DB 才是运行时真值**（`backend/scripts/seed_menu_config.py:19-24`）。

⚠️⚠️ **绝对禁止「按不在种子清单里的行清理 menu_config」**（2026-12-16 事故）：

- 用户自定义行**本来就不在清单里**；
- `menu_config.parent_id`（自引用 FK，`ON DELETE CASCADE`）与
  `permission_grant.menu_code`（FK，`ON DELETE CASCADE`）⇒ **删分区连同子项与授权
  一起消失，且没有备份可还原**；
- 恢复脚本 `backend/scripts/restore_local_menu.py` 只能重建**能确定的部分**
  （4 个自定义分区 + 3 条前端有路由但菜单缺失的条目），**被 CASCADE 连带删掉的
  角色级授权无法还原**（原 `subject_type`/`subject_id` 已无痕迹）⇒ 需在「角色授权」
  页重新勾选。

⇒ 这条认知被固化成了**机器可验的源码守卫**
（`backend/app/tests/unit/test_menu_config_delete_guard.py`）：

- `backend/scripts/**`：不得出现对 `menu_config` / `permission_grant` 的删除
  （ORM `delete(...)` 或原生 SQL 都算）——脚本是「批量改库」的高危面；
- `backend/app/**`（不含 `app/tests`）：不得出现原生
  `DELETE FROM menu_config / permission_grant`；ORM 的
  `delete(PermissionGrant).where(subject_type=..., subject_id=...)` 是
  **授权页的既定 set-replace**，合法，不拦；
- 仓库根 `scripts/**`（`.sh` / `.py` 混合）同样兜住——事故脚本最初就落在这里。

守卫自身也要被守卫：`test_guard_detects_synthetic_raw_sql_delete` /
`test_guard_detects_synthetic_orm_delete` 用合成源码证明它**能**报出来
（否则恒返回 `[]` 的实现会让全树断言永远静默通过）。

⚠️ **API 层的删除仍然开放**（`DELETE /api/v1/menu-config/{code}`，admin-only），
守卫管的是**脚本**不是 API。管理页的删除按钮
（`AdminMenusPage.tsx:304-311`，Popconfirm 二次确认）走的是 API。

### 菜单删除的业务约束

`MenuAdminService.delete`（`menu_config_service.py:408-429`）：

- **section 含子项 ⇒ 409**（需先删子项）；
- 叶子项删除时 **FK 级联清掉 `permission_grant`**；
- 走 outbox 记 `menu_deleted` 审计（**先 enqueue 后 delete**，保持 entity 属性可访问）。

`MenuAdminService.create` / `update` 有**循环依赖检测**
（`_would_create_menu_cycle`，`menu_config_service.py:288`）：self-parent 422；
把父级改成自己的子孙 ⇒ 422。

**code 创建后不可变**（权限授予以 code 为键）⇒ 改 code 等于换一条授权。

### 「可见」的口径：祖先链全可见才算可见

`leaf_codes(only_visible=True)`（`menu_config_service.py:137-193`）：**可见 = 自身
`visible=True` 且所有祖先（一级类…）都 `visible=True`**。

⚠️ 只过滤叶子行自身的 `visible` ⇒ 一个被隐藏的一级类下面的叶子仍被算作「可见」
⇒ 「侧边栏渲染出的叶码集合」与「可见叶码集合」不一致 ⇒ 首页收藏能收藏一个
**看不见**的菜单（2026-12-16 基线对齐时暴露的缺陷）。

唯一判定落点是 `menu_visibility.resolveVisibleMenuCodes`
（`backend/app/services/menu_visibility.py`）——`GET /api/v1/menu-config` 与
`/api/v1/home/favorites` **共用同一份口径** ⇒ 授权变更后两侧不漂移。

### 系统配置：`system_config` 是运行时 SSOT

`backend/app/api/v1/system_config.py` 的鉴权分层是刻意的：

| 端点 | 依赖 | 理由 |
|---|---|---|
| `GET ""`（列表） | `getCurrentUser` | **任何登录用户**都能看；admin-only 限制由**菜单 grant 在 `GET /menu-config` 过滤阶段**做（普通用户根本看不到 `/admin/system-config` 菜单项）。这样后续若要开放给「能改 value 但不能改 description」的角色也好扩展 |
| `GET /{key}` | `getAdminOnlyActor` | admin-only |
| `POST ""`（新增） | `getAdminOnlyActor` | admin-only；key 已存在 ⇒ 409（不覆盖）；audit_log 同事务写 CREATE；key/description 创建后不可改 |
| `PUT /{key}` | `getAdminOnlyActor` | admin-only；audit_log 同事务写入 |

⚠️ **写操作的运行时副作用**（`system_config.py:90-127` `_applyRuntimeSideEffect`）：

- `RATE_LIMIT_KEY_STRATEGY` → 立即刷新 `rate_limit._rate_limit_strategy_cache`
  ⇒ **下一个请求即用新策略**（无需重启）；
- `LLM_CONCURRENCY_LIMIT` → 立即 reload；**非法值（<1 / 非整数）只记 warning 并保持原 limit**
  （不抛错、不生效）；
- `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` → **仅记 warning 提示需重启容器**
  （engine pool 在 startup 一次性定死，改了不生效）。

⇒ **单调失败不应阻断 PUT 响应**：副作用失败仅 `logger.warning`，DB 已在
service 层提交，前端拿到 200 + 最新 value 后自行提示「需重启」。

`updateValue` 即使 value 没变也**走审计**（admin 操作留痕优于「无变化跳过」）。

**新增（方案 A，2027-01-02）**：`POST ""` 由 `SystemConfigService.createRow` 落库 ——
key 已存在（含并发唯一约束冲突）⇒ `ConflictError` 409；成功写 `audit_log` `action=CREATE`
（`after={key,value,description}`）；前端「新增参数」按钮入口在 `/admin/system-config` 页，
key 校验与服务端 `SYSTEM_CONFIG_KEY_PATTERN` 一致。

### ⚠️ 品牌参数化：SSOT = `system_config` 4 键

`backend/app/services/branding_service.py`：

| key | 含义 | 默认值 |
|---|---|---|
| `BRAND_NAME` | 品牌主名称（中文） | `Easy AI Plat` |
| `BRAND_NAME_EN` | 品牌英文名 | `Easy AI Plat` |
| `BRAND_SHORT_NAME` | 侧边栏折叠态缩写 | `EA` |
| `BRAND_TITLE` | 浏览器标签页标题 | `Easy AI Plat · 企业智能平台` |

为什么落 `system_config` 而不是构建期环境变量：品牌名是**运维参数**
（不同交付环境写不同名字）⇒ 走 admin「系统配置」页改一行即可，不必重新构建前端镜像。

**三层回落链**（每层职责单一，不重复兜底）：

1. `system_config` 行 = 运行时 SSOT（admin 可改，写 audit_log 留痕）；
2. 本模块的 `DEFAULT_*` = 行缺失 / 空值时的源码默认值；
3. 前端 `src/branding/defaults.ts` = 后端不可达时的最后兜底（首屏零闪烁）。

⚠️ **`BRAND_TITLE` 未配置时回落「已配置的 `BRAND_NAME`」，不是回落源码默认**
⇒ 改了主名时标签页标题自动跟随。**但 `BRAND_NAME` 也没配才回落到
`DEFAULT_BRAND_TITLE`**（品牌改名后 title ≠ name，再拿兜底主名当标题会让
标签页只显示短名）。

⚠️ **读取路径永远不抛错**：读不到行 / 值为空 / DB 本身出问题（连接断了、
锁超时）都只记 warning 并回落到默认 ⇒ **端点契约：永远返回 200**。
品牌名配错不该让整个页面 500。

`GET /api/v1/branding` 是**公开端点**（登录页未登录时也要显示品牌名），
只返回 4 个短字符串（产品命名），不含租户/用户/业务数据 ⇒ 公开不构成信息泄露。
**写入口仍是 admin-only 的 `PUT /api/v1/admin/system-config/{key}`**。
该端点**不挂 `mustChangePasswordGuard`**（守卫要求已登录，本端点面向未登录用户）
也**不挂 `getCurrentUser`**。

⚠️ **`Cache-Control: no-store`**（`branding.py:41`）：品牌名改了要**立刻**看到；
让浏览器/代理缓存旧值等于「admin 改了没生效」，极难排查。

⚠️ **`BRAND_TITLE` 播种为源码默认标题**（不是 NULL）——播种 NULL 会让
`resolveBranding` 回落到已配置的 `BRAND_NAME` ⇒ 改名后 title 与 name 不再是
同一个字符串。

### 种子脚本的两条纪律（`backend/scripts/seed_system_config.py`）

- **value 一律用 `str()` 从源码常量派生**，不写字面量 ⇒ 源码默认值一改，
  种子自动跟随；漂移只可能来自「忘了把新键加进来」
  （`app/tests/unit/test_seed_system_config.py` 的漂移测试会红）。
- **conflict 路径用 `DO UPDATE` 而非 `DO NOTHING`**（seed-upsert 约定：DO NOTHING
  会让重跑永远回填不了）。⚠️ **不要在 admin 已经在线调过值之后重跑本脚本**
  —— 会把 value 重置回默认（脚本会打印哪些键被重置，便于发现）。

### 审计日志：不可变，只查不改

`audit_log`（`backend/app/domain/models.py:2150-2230`）：

- 一行 = 一个实体的一次变更；**不可变**（仅 INSERT）。DB **无 trigger** 拦截
  `UPDATE/DELETE`——靠应用层纪律（应用层从不发出这类 SQL）。
- `action ∈ {'CREATE','UPDATE','DELETE','RESTORE','REUSE'}`（DB CHECK 兜底
  `ck_audit_log_action`）；`CREATE` 必须有 `after`、`DELETE` 必须有 `before`、
  `UPDATE` 两端都要（service 层 `audit_service.py:106-116` 先校验再落库）。
- `entity_type` / `entity_id` **不用 FK 关联**（保留对任意实体类型的扩展性）；
  `entity_id`（int PK）与 `entity_id_str`（UUID）两列并存，由应用层按
  `entity_type` 路由。
- ⚠️ **`actor_departments` 逗号拼接**：接受 tuple/list 或逗号分隔字符串，
  **统一归一后**再拼（2026-10-30 修复：此前直接 `",".join(str)` ⇒「采购部」
  落库成「采,购,部」）。

**审计写入有两条路径**：

1. **业务同事务直写**：`AuditService.record` **不自行 commit**——与调用方事务绑定，
   避免「业务成功 + 审计失败」的不一致；
2. **Outbox 路径**（`feat-audit-outbox`）：业务 service 的**唯一审计入口**是在同一
   事务内写 `audit_outbox` 行，由**独立 worker 进程**（`backend/app/workers/audit_worker.py`）
   消费 ⇒ **审计失败不回滚业务**。

⚠️ **只读 GET 里不写审计**（`getDb` 不提交 ⇒ 审计只会被回滚并留下误导性 INFO 日志）
—— 诊断类只读端点必须显式关掉审计（`recordAudit=False`）。

**流式导出**：`GET /api/v1/audit/export` 最大 100k 行（`EXPORT_MAX = 100_000`），
CSV 走 `csv.writer`（RFC 4180 转义）、JSON 走 NDJSON 一行一条，
两者都是 `StreamingResponse`（不把 10 万行读进内存）。

### ⚠️ 运行看板：分母 0 ⇒ null，**不返回 0.0 冒充**

`backend/app/services/ops_dashboard_service.py` 的设计红线：

- **比例分母为 0 ⇒ `None`**（`ratio()`，`ops_dashboard_service.py:96-100`），
  不返回 0.0（避免假绿）；
- **样本 < `MIN_PERCENTILE_SAMPLES = 5` ⇒ p50/p95 为 None**（只给 avg/max），
  避免 1–2 个样本制造「稳定」假象；
- **数据缺口以 `dataNotes` 显式返回**，不以 0/NULL 静默
  （`DATA_NOTE_CODES` 是闭集，顺序固定便于前端快照测试）。

⚠️ **run 级失败只做诊断计数（errorCode + count），不并入任务级分母**
（`_runLevelItems`，`ops_dashboard_service.py:291-296`）——两级分母不同，
混算会造出一个不存在的失败率。

⚠️ **`timing.index` 的耗时样本按 index run 的 `created_time` 落窗**
（T4 实现口径），与设计稿「终态落窗」措辞**暂时不一致** ⇒ 端点沿用 service，
不做二次过滤（待控制者回写设计稿）。

**事务契约**：一个请求内所有聚合同一 `REPEATABLE READ READ ONLY` 事务
（`SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY` 必须是会话首句）
⇒ 端点**新建 session factory 会话**，**不复用** `Depends(getDb)` 的请求级会话
（后者已开隐式事务）。

⚠️ **看板用新会话的另一个理由**：`getDb` 的请求级会话会被「同一请求里其它段的
失败」污染 ⇒ 看板自己开会话拿一个干净快照。

**缓存**：30s TTL（`OPS_DASHBOARD_CACHE_TTL_SECONDS = 30.0`），key = `(windowHours, recallEngine)`，
带 `asyncio.Lock` 击穿保护，**只缓存成功响应**（`collectDashboard` 抛错时不落缓存）；
返回时 `copy.deepcopy` ⇒ 调用方改返回值不会污染缓存。

**严重度阈值**（`ops_dashboard_service.py:52-60`）：队列 `QUEUE_WARN_SECONDS=600` /
`QUEUE_ERROR_SECONDS=1800`；失败率 `FAILURE_WARN_RATE=0.05` /
`FAILURE_ERROR_RATE=0.15`；召回陈旧 `RECALL_STALE_HOURS=168`（7 天）。

### ⚠️ 运行看板用 setTimeout 链轮询，不是 setInterval

`frontend/src/components/ops/useOpsDashboardPolling.ts`：

- **setTimeout 链**：上一次请求**返回后**才排下一次 ⇒ 慢请求不会叠加；
- **页面隐藏暂停**：`document.visibilityState === 'hidden'` 时清掉计时器；
  恢复 visible 立即拉一次并恢复轮询；
- **手动刷新 / 窗口切换重置**：调用 `refresh()`（`load` 引用变化）会重建计时器；
- **在途守卫** `inFlightRef`：可见性恢复等触发点不会与未完成的请求叠加；
- 卸载清理全部计时器与监听。

⚠️ **失败保留上一次成功数据**，仅顶部提示（403 = 非 admin 正常访问，
页面用 `statusOf(cause) === HTTP_FORBIDDEN` 分流成 "forbidden" 而不是 "failed"）。

### ⚠️ 路由指标（RoutingMetrics）：**存在但未接通**

- `backend/app/services/routing_metrics_service.py` 实现了
  `RoutingMetricsService.get_snapshot(since, until)`：按
  `session_message.routing_layer` 分组统计命中数 / 平均耗时 / 平均 token 成本。
- ⚠️ **后端没有 `/api/v1/routing-metrics/snapshot` 端点**（`backend/app/api/v1/`
  下无对应 router 文件，`main.py` 里也没有注册）⇒ **service 只有单测在用**。
- ⚠️ **前端 `RoutingMetricsPage.tsx` 也没挂到路由**（`frontend/src/App.tsx` 里
  **0 命中**）⇒ 页面不可达。
- ⚠️ 页面里的 `fetchRoutingMetrics` 是 **mock**（`RoutingMetricsPage.tsx:20-29`
  带 `TODO` 注释 + `console.warn`），直接 `global.fetch` 打一个不存在的端点。
- ⚠️ **`L1C` 层的存在是易漏点**：`_ROUTING_LAYERS = ("L1", "L1C", "L2", "L3", "L4")`
  ——`L1C` = KPI 歧义澄清（匹配器 v2 新增，0 LLM）。**不列在这里的层会在聚合时
  被静默丢弃** ⇒ 澄清量与 `total_queries` 对不上。

⇒ 该域目前是**半成品**：service 有、端点无、页面无路由。要启用需补三处
（后端端点 + `main.py` 与 `_testapp.py` 双注册 + 前端路由）。

### 服务状态：逐项独立探测，永不整体失败

`GET /api/v1/system/status`（`backend/app/api/v1/system.py`）：
router 级挂 `getCurrentUser`（**登录即可**，不要求 admin）。

`ServiceStatusService.checkAll` 逐项探测 PG / Neo4j / Milvus / Embedding，
**每项探测独立、并发、带超时**；阻塞式 SDK（Neo4j / Milvus）跑在线程池里，
不占事件循环。

- `status ∈ {up, down, not_configured}`（只有 embedding 可能 `not_configured`）；
- `endpoint` 是**已脱敏**端点（数据库隐藏密码、Neo4j 去除内嵌凭据）；
- ⚠️ **畸形 Neo4j URI**（如未闭合 IPv6 字面量）解析抛异常 ⇒ 返回 `None`
  而不是让整个状态接口 500（`service_status_service.py:86-93`）。

### 路由鉴权：新增管理台端点必须登记

管理台端点绝大多数是 admin-only，且挂在 router 级依赖链上：

```python
app.include_router(
    audit.router, prefix="/api/v1/audit", tags=["audit"],
    dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
)
```

⚠️ **新路由必须同时挂 `main.py` 和 `_testapp.py`** —— 两处手工装配，
只改一处集成测试仍全绿 ⇒ 漂移在测试里结构性不可见。

⚠️ **`/api/v1/branding` 是公开路由**（登记在 `test_route_auth_guard.py` 的
`PUBLIC_ROUTES` 白名单里）；`/api/v1/auth/login`、`/api/v1/auth/password-policy`、
`/api/v1/health`、`/api/v1/data-quality/reports/share/{token}` 同理。

## 架构与数据流

```
管理台端点装配（两处手工）
  backend/app/main.py            → 生产 app
  backend/app/tests/_testapp.py  → 集成测试 app
  ⚠️ 改一处 ⇒ 漂移结构性不可见

菜单管理
  AdminMenusPage
    ├─ GET /menu-config/admin（扁平行）/ GET /menu-config/tree（嵌套树）
    ├─ POST/PUT/DELETE /menu-config（admin-only；code 不可变；section 含子项 409）
    └─ 侧边栏 GET /menu-config
         └─ resolveVisibleMenuCodes（★ 唯一判定落点，与首页收藏共用）

系统配置
  AdminSystemConfigPage
    ├─ GET  /admin/system-config（登录即可读）
    ├─ GET  /admin/system-config/{key}（admin）
    ├─ POST /admin/system-config（admin；key 已存在 409）
    │    └─ SystemConfigService.createRow（audit_log CREATE 同事务）
    └─ PUT  /admin/system-config/{key}（admin）
         ├─ SystemConfigService.updateValue（audit_log 同事务）
         ├─ commit
         └─ _applyRuntimeSideEffect
              ├─ RATE_LIMIT_KEY_STRATEGY → 立即刷缓存（下一请求生效）
              ├─ LLM_CONCURRENCY_LIMIT → 立即 reload（非法值只 warning）
              └─ DB_POOL_SIZE / DB_MAX_OVERFLOW → 仅 warning「需重启」

品牌
  登录页 / 全局标题
    └─ GET /api/v1/branding（公开，no-store）
         └─ loadBranding → system_config 4 键 → resolveBranding（三层回落）

审计
  写：业务 service
    ├─ 路径 A：AuditService.record（与业务同事务，不自行 commit）
    └─ 路径 B：OutboxService.enqueue（同事务写 audit_outbox）
                └─ audit_worker 进程消费 → audit_log / *_history
  读：AdminAuditPage
    ├─ GET /audit（分页 + 过滤）
    ├─ GET /audit/export?format=csv|json（StreamingResponse，最大 100k 行）
    └─ GET /audit/by-entity/{type}/{id} | /by-actor/{actor}

运行看板
  OpsDashboardPage
    └─ useOpsDashboardPolling（setTimeout 链 + 可见性暂停 + 手动刷新重置，30s）
         └─ GET /ops-dashboard/summary（admin-only）
              ├─ 服务端 30s TTL 缓存（key=(windowHours, recallEngine)，只缓存成功响应）
              └─ 新会话：SET TRANSACTION ... REPEATABLE READ READ ONLY
                   └─ collectDashboard（队列 / 耗时 / 失败 / 复核 / 证据 / 召回）
                        └─ dataNotes（缺口显式化，不以 0/NULL 静默）
```

## 接口契约

| 端点 | 鉴权 | 幂等 / 错误码 |
|---|---|---|
| `GET /api/v1/menu-config` | `getCurrentUser` | 按合集过滤；admin / stub 不过滤；`{version, sections[]}` envelope |
| `GET /api/v1/menu-config/admin` | `getAdminOnlyActor` | 扁平行（含不可见项） |
| `GET /api/v1/menu-config/tree` | `getAdminOnlyActor` | 嵌套树，多根 |
| `POST /api/v1/menu-config` | `getAdminOnlyActor` | 201；code 冲突 ⇒ 409 |
| `PUT /api/v1/menu-config/{code}` | `getAdminOnlyActor` | self-parent / 改成自己的子孙 ⇒ **422** |
| `DELETE /api/v1/menu-config/{code}` | `getAdminOnlyActor` | 204；**section 含子项 ⇒ 409**；FK 级联清 `permission_grant` |
| `GET /api/v1/admin/system-config` | `getCurrentUser` | 按 key 升序，无分页（行数 < 100） |
| `GET /api/v1/admin/system-config/{key}` | `getAdminOnlyActor` | 不存在 ⇒ **404** |
| `POST /api/v1/admin/system-config` | `getAdminOnlyActor` | 201；key 已存在 ⇒ **409**；key 不合规则 ⇒ 422；audit 同事务（CREATE）；副作用失败**不阻断响应** |
| `PUT /api/v1/admin/system-config/{key}` | `getAdminOnlyActor` | 不存在 ⇒ 404；audit 同事务；副作用失败**不阻断响应** |
| `GET /api/v1/branding` | **公开** | **永远 200**；`Cache-Control: no-store` |
| `GET /api/v1/audit` | `getAdminOnlyActor` | `limit` 1–1000；`offset ≥ 0`；`entity_id`/`actor`/`actor_departments` 是**模糊**匹配（`ilike`） |
| `GET /api/v1/audit/export` | `getAdminOnlyActor` | `format=csv\|json`；最大 **100k 行** |
| `GET /api/v1/audit/by-entity/...` \| `/by-actor/...` | `getAdminOnlyActor` | `limit` 1–1000 |
| `GET /api/v1/ops-dashboard/summary` | `requireAdmin`（端点内） | `windowHours` ∈ [1,720]（越界 422）；`recallEngine ∈ {baseline,paddle,docling}`（未知 422）；**非 admin ⇒ 403** |
| `GET /api/v1/system/status` | `getCurrentUser`（router 级） | 逐项探测，永不整体 500 |

**`GET /api/v1/ops-dashboard/summary` 的参数校验在 FastAPI 层**
（`Query(ge=1, le=720)` / `Literal[...]`）⇒ 越界返回 **422** 而不是静默取默认。

## 规则与约束

1. **菜单 UI 优先**：DB 是运行时真值，种子只是起点。
2. **禁止按种子清单清理菜单/授权行**（脚本层由源码守卫强制）。
3. **菜单 code 不可变**（授权以 code 为键）。
4. **菜单「可见」= 祖先链全可见**；判定唯一落点是 `resolveVisibleMenuCodes`。
5. **`system_config` 写操作必须同事务写 audit_log**。
6. **特定 key 的副作用分级**：立即生效（限流策略 / LLM 并发）vs 需重启（DB 池）。
   **副作用失败不阻断 PUT 响应**。
7. **`system_config` 种子脚本不要在 admin 调过值后重跑**（会重置回默认）。
8. **审计只 INSERT**；业务同事务直写 or outbox（worker 消费）两条路径。
9. **看板比例分母 0 ⇒ null**；百分位样本 < 5 ⇒ p50/p95 为 null；数据缺口走
   `dataNotes` 而不是 0/NULL。
10. **看板聚合在独立只读事务里**（不复用请求级 session）。
11. **看板只缓存成功响应**；命中缓存返回 deepcopy。
12. **新增管理台端点必须同时改 `main.py` 与 `_testapp.py`**，并登记鉴权依赖。
13. ⚠️ **已知缺口**：`RoutingMetricsPage` + `routing_metrics_service` 存在但
    **后端无端点、前端无路由、页面数据是 mock** ⇒ 该能力当前不可用
    （应查 `frontend/src/App.tsx` 与 `backend/app/main.py` 补齐三处）。
14. ⚠️ **已知缺口**：`ops_dashboard` 的 `timing.index` 落窗口径与设计稿不一致
    （实现按 `created_time`，设计稿写「终态落窗」）⇒ 待控制者回写设计稿。
15. ⚠️ **已知缺口**：`audit_log` 无 DB trigger 拦截 `UPDATE/DELETE`，
    只靠应用层纪律；DB 侧靠 `ck_audit_log_action` 约束 action 值域。

## 相关条目

- [[identity-rbac]] — **兄弟条目**：用户 / 角色 / 组织 / 菜单授权 / 表级数据权限
- [[audit-log-system]] — **审计日志 SSOT**（表结构、12 类实体的写路径覆盖）
- [[operations-runbook]] — 部署、探活、故障处置的操作手册
- [[config-reference]] — `system_config` 键位与 env 变量清单
- [[home-dashboard]] — 与菜单可见性共用判定落点；看板类指标的另一个面
- [[kpi-catalog-governance]] — 兄弟条目：KPI 治理看板（与运行看板同款 best-effort 口径）
- [[architecture]] — 分层架构与请求生命周期
- [[data-model]] — `menu_config` / `permission_grant` / `audit_log` / `system_config` 表结构
- [[frontend-theme]] — 前端主题与设计系统
- [[system-capability-map]] — 本域在能力地图中的位置
- [变更 SSOT：菜单基线快照（2026-12-16 事故后）](../changes/2026-12-16-menu-baseline-seed/summary.md)
- [变更 SSOT：运行看板（批 5c）](../changes/2026-12-05-batch5c-ops-dashboard/summary.md)
- [变更 SSOT：品牌参数化](../changes/2026-11-27-configurable-brand/summary.md)
- [变更 SSOT：审计历史 API](../changes/2026-09-02-audit-history-api.md)
