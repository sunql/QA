# 变更：2026-12-07-home-dashboard

- **日期**：2026-12-07 ~ 2026-12-08
- **作者**：Claude / 10 任务批次（每任务独立审查 + 修复轮；T7 代理返回损坏，由控制者接手补完）
- **Phase**：交付 6 —— 默认首页（工作台）
- **状态**：**done**（T1–T9 收口；T10 端到端 4 用例 + 文档；整批终审并入）
- **迁移版本**：**0199**（新增 `user_menu_favorite`；`data_source` 加 `visible_roles`）
- **设计稿**：`docs/superpowers/specs/2026-12-07-home-dashboard-design.md`
- **计划**：`docs/superpowers/plans/2026-12-07-home-dashboard.md`
- **分支**：`feat/home-dashboard`（从 `main` @ `1fb11c93` 起）

---

## 1. 需求

登录后不再一律跳 `/chat`，改落地 `/home`「默认首页（工作台）」，首屏一次往返拿到 6 块
（问候 / 指标卡 / 待办 / 近期提问 / 本体资产 / 收藏），并并行拉「常用智能体卡」
（到货跟踪，慢卡独立 loading）。配套：侧栏 ☆ 收藏（用户自选 + 服务端持久化）、
数据源可见角色配置 UI。核心诉求是「每个人的工作台只显示这个人有权看的数据」——
本批只落实两处具体口径（数据源 `visible_roles` + 到货跟踪按采购员工号归属），不铺通用行级权限框架。

## 2. 批次任务台账

| # | Task | 内容 | 状态 | Commit |
|---|---|---|---|---|
| 1 | T1 | 迁移 0199（`user_menu_favorite` + `data_source.visible_roles`）+ ORM + DTO 读写转换 | done，复审 Approved（修复轮 1：`visible_roles` 三处转换补齐 / PK 去名 / SSOT 登记） | `bd48240d` `4bcc3b33` |
| 2 | T2 | `buildSchemaTableIndex` 提取为共享纯函数（漂移检测复用；零 `app.*` 依赖） | done，审查 Approved（docstring 补 owner 作用域不对称 / 与 KPI 建议口径刻意不同 / 脏值口径） | `a2f8a9af` `c61a8edf` |
| 3 | T3 | 首页聚合 service + 只读 SQL（可见数据源判定 / 本体资产归属 / 文档 / 质量 / 提问 / 待办）+ **2 轮修复** | done，第 2 轮复审 **Approved**（修复轮 1 `0bad3b9c`：真·未归属 / 数组参数 / 审批标题 / 资产模块拆分；修复轮 2 `4a9cbb12`：等式组 / `matrix_code` 标题 / 增量断言） | `66926c8f` → `37f3de6c` → `0bad3b9c` → `4a9cbb12` |
| 4 | T4 | `/home/overview` 端点 + CamelModel DTO + 双注册（`main.py` / `_testapp.py`）+ 同快照聚合 + 30s 缓存 | done，审查 Approved | `1097a29b` |
| 5 | T5+T6 | 收藏 service/端点（可见性提取复用）+ 常用智能体卡（原催货单归属范围 → `supplierKeys`；2026-12-08 改为采购员工号归属 `buyerCodes`） | done，审查 Approved | `8c21a029` |
| 6 | T7 | 前端 API client / 类型 / `/home` 路由落地 / 空壳页 / 菜单种子 / i18n | done（代理返回损坏，控制者接手补完并提交） | `1e9dc1ea` |
| 7 | T8 | 首页页面 + 7 块内容组件 + `homeFormat` 格式化纯函数 + 定向测试 | done，审查 Approved（加固：合计断言取 `totals`，防「各行相加」回归） | `3947a377` `7a1f599d` |
| 8 | T9 | 侧栏 ☆ 收藏（zustand 共享 store）+ 数据源可见角色配置 UI；`homeFormat` i18n 化 | done（并入整批终审） | `28aff099` |
| 9 | T4/T5 复审修复 | `begin_nested` SAVEPOINT 降级、收藏哨兵清空、缓存按用户精确清（代际防旧快照写回） | done，复审 Approved | `6c35155e` |
| 10 | 文档收口 | T3 复审 MINOR 文案定稿、降级表 + 哨兵语义 + `arrivalRate` 单位、设计稿口径同步；菜单种子过期断言 8→9（既有红） | done | `3be0e868` `8bef68cd` `dc147564` `4e92cf66` |
| 11 | T10 | 端到端集成测试（4 用例）+ 本台账 + wiki | done（本提交） | 本 commit |

## 3. 关键实现

### 3.1 后端聚合（`home_dashboard_service` / `home_dashboard_assets_service` / `home_dashboard_sql`）

- **一次请求同快照**：`collectHomeOverview` 新建会话并首句 `SET TRANSACTION ISOLATION
  LEVEL REPEATABLE READ READ ONLY`，六块共用同一事务；结束显式 `rollback`（只读，不悬挂）。
  **不能**复用 `Depends(getDb)` 的请求级会话（已开隐式事务 ⇒ `SET` 报错 / 快照失效）。
- **30s TTL 缓存**（`HOME_CACHE_TTL_SECONDS=30`）：key = `(tenantId, userId, 角色指纹)`；
  `asyncio.Lock` 防击穿；只缓存**成功**响应。收藏 PUT 后按用户前缀精确清理并**推进代际**
  （`_cacheGenerations`）⇒ 在途聚合读到的旧快照不会在清除后被写回。
- **可见数据源**：`is_active` 且（`visible_roles` NULL/空 ⇒ 全员 **或** 用户任一角色命中
  **或** admin 短路全见）。admin 也**看不到停用源**。
- **本体资产**：`source_table` ↔ 该数据源**全部 owner** `schema_cache` 行的并集
  （`buildSchemaTableIndex`，调用前经 `sanitizeSchemaData` 跳过脏 JSONB）。
  - `rows[]`：每个可见且活跃数据源一行（`class/property/metric/kpi/join/relation` 六键）；
  - `unbound`：**真·未归属** = 全部有效类 − ∪(全部**存在**数据源（含停用）的 C(ds))；
  - `totals`：**全库口径**（含不可见 / 停用源的实体）。
  - ⚠️ **三者不可相加当合计**：同名物理表跨数据源时同一个类被多行各记一次
    （生产实证 THBI / ZJTH 都有 `PRECEIPT`）⇒ `Σrows` 可 **≥** `totals`；
    指标卡 `metrics.ontologyAssetTotal` 必须取 `totals.classCount`。
- **规模化**：类 id 集合用**单个 `bigint[]` 绑定参数**（`bindIdArray`），占位符数与类数无关；
  旧 `in_()` 6 处展开 = 6N 参数 ⇒ asyncpg 32767 上限 ⇒ 类数 > 5461 时首页 500。
- **质量问题两类分列**：`SUM(data_quality_violation_sample.total_violations)` +
  `COUNT(workbook_issue WHERE review_status='OPEN')`；`qualityIssueCount` = 二者之和。
- **近期提问**：chat/doc_qa（`user_id = 本人` **或** `IS NULL` 存量公共区；问题文本取
  `content`，因 doc_qa 的 `question` 全 NULL）+ Copilot（`created_by` 严格隔离）；两源按
  `askedAt` 倒序合并取前 8。`wiki_qa` 有意排除（已批准设计口径）。
- **待办**：唯一口径 = `WorkflowApprovalQueryService.listMyApprovals`；未实名 ⇒
  `available=false` 降级不报错；标题多级兜底且**逐条可区分**（组合式带 `matrix_code`）。

### 3.2 API 与 DTO（`api/v1/home.py` / `domain/home_schemas.py`）

- `GET /home/overview`（登录即可）、`GET|PUT /home/favorites`、`GET /home/copilot-cards`；
  DTO 全部 `CamelModel`，输出 camelCase。
- 降级：待办块与收藏块均包 `begin_nested` SAVEPOINT ⇒ DB 级异常只回滚该块，
  **整页仍 200**（不 aborted 外层事务）；copilot-cards 失败只该卡 `error` 非空。

### 3.3 收藏（`home_favorites_service` + `models/home_favorite.py`）

- 收藏项 = 菜单叶码；写入前用**唯一可见性落点** `resolveVisibleMenuCodes` 过滤
  （与 `/menu-config` 同一份口径），不可见 / 不存在的码**静默忽略**（不 400）。
- **默认组回落**：库中无任何行 ⇒ `DEFAULT_FAVORITE_CODES ∩ 可见菜单`。
- **哨兵行**：`PUT codes=[]` ⇒ 写 `MENU_CODE_CLEARED_SENTINEL="__cleared__"` ⇒ 读路径返回
  `[]`（用户可真正清空收藏，不再回弹默认组）；再次 PUT 非空 ⇒ 哨兵被替换。

### 3.4 常用智能体卡（`home_copilot_cards_service`）

- **范围口径（2026-12-08 改定）**：按订单数据的采购员归属列
  `DWD_PURCHASE_ORDER_DTL.BUYER_CODE`（采购员工号）过滤；身份映射方案 A
  （`users.username` 即员工号）。admin ⇒ `scope=ALL`（全量）；非 admin ⇒
  `scope=MY_ORDERS`、`buyerCodes=(user.userId,)`；username 为空（理论不可达）⇒
  `scope=NONE` **不查数据源**。原 `MY_CHASE_DRAFTS`（催货单 `created_by` 归属）
  分支与 `resolveMySupplierCodes` 已删除。
- SQL 层：`delivery_tracking_sql` 的窗口汇总 + 供应商分组两条 SQL 各加可选
  `buyerCodes` 过滤（**同过滤**）；空 tuple ⇒ 无谓词（既有调用方逐字节不变）。
  scoped 卡合计直接取**已过滤的** `summary`（终审的 `bySupplier` 聚合绕路不再需要）；
  失配告警改用 `summary.totalOrders`。
- 映射：`arrivalRate ← orderArrivalRate`（**百分数直显**，如 82.5 表示 82.5%）；
  `overdueCount ← notArrivedOrders`。

### 3.5 前端

- `HomeDashboardPage`（153 行）+ 7 块组件 + `homeFormat` 纯函数 + CSS module + 中英 i18n；
  `homeFormat` 返回 token `{key, params}`（T9 修复硬编码中文）。
- 侧栏 `NavItem` ☆ 与首页收藏卡共用 zustand `homeFavoritesStore`（PUT 全量覆盖后以后端返回覆盖
  store），`AppLayout` mount / 换人 `reset()`。
- 数据源页「可见角色」多选（空 ⇒ `visibleRoles: null` = 全员可见）。

### 3.6 数据模型（迁移 0199）

- `user_menu_favorite`：`(user_id, menu_code)` 唯一 `uq_user_menu_favorite` + `ix_user_menu_favorite_user`；
  无 FK / CHECK ⇒ 可容纳哨兵码。
- `data_source.visible_roles VARCHAR(512) NULL`：逗号分隔角色码；NULL/空 = 全员可见。

## 4. 关键裁决（谁定的 / 为什么）

1. **常用功能 = 用户自选 + 服务端持久化（新用户默认组）** —— **用户已定**（设计稿
   「关键裁决」）。理由：常用入口因人而异，纯前端 localStorage 换设备即丢。
2. **数据源按角色过滤（`visible_roles`，NULL=全员，admin 恒全部）** —— **用户已定**。
   理由：本体资产 / 文档 / 指标都挂在数据源上，数据源级可见性是成本最低、语义最稳的权限粒度。
3. **到货跟踪按采购员工号归属过滤** —— **用户已定**（2026-12-08 改定：原「按催货单
   `created_by` 归属」方案作废 —— 催货单仅 admin 可建，生产上普通用户恒 `scope=NONE`）。
   归属列 = `DWD_PURCHASE_ORDER_DTL.BUYER_CODE`（采购员工号），身份映射方案 A
   （`users.username` 即员工号，直接匹配，无映射表）。admin 恒全量。
4. **质量问题两类分列** —— **用户已定**。理由：数据质量违规与作业指导书待复核是两类不同
   处置动作，合计会掩盖待办来源。
5. **近期提问 = Copilot + 补过滤的 chat（存量 NULL = 公共区）** —— **用户已定**。理由：
   既有 `/sessions/chat-history` 不按用户过滤，不能直接复用；chat 存量存在大量匿名 NULL 行，
   定义成「公共区」既向后兼容又避免把历史问题全部藏掉。
6. **本体 → 数据源归属走 schema 匹配（路径 B，覆盖 60/64）+ 未归属桶** —— **用户已定**
   （设计稿：`procurement_source_binding` 确认绑定覆盖仅 8/64，schema 匹配置信度更高）。
7. **`unbound` = 真·未归属（∪ 全部存在 ds）、`totals` 全局、三者不可相加** —— **审查定**
   （T3 第 1 轮 IMPORTANT-1）。原实现用「全部 − 可见 ds」⇒ 非 admin 的未归属桶混入不可见数据源
   的实体（跨源计数泄露）。**控制者裁决**：未归属桶语义必须纯净（不绑定任何存在数据源才算未归属），
   `totals` 保持需求原文「所有数据源下一共定义了多少本体」。代价是 `Σrows + unbound ≠ totals`，
   ⇒ **T8 前端不得把三者相加展示**。
   ⚠️ 实施者随后**正确反驳**了控制者「`Σrows + unbound ≤ totals`」的断言：同名表跨 ds 时
   `Σrows` 会超出 `totals`；最终以增量关系锁死口径（`ΔΣrows=2 / Δunbound=0 / Δtotals=1`）。
8. **收藏哨兵行（`PUT []` = 显式清空）** —— **T4/T5 复审 IMPORTANT-3 + 控制者裁决**。旧实现把读路径
   「空 ⇒ 默认组」也套在写路径 ⇒ 默认组被写回库、用户永远清不掉最后一个收藏。
9. **待办 + 收藏两块降级（SAVEPOINT 隔离 DB 级异常）** —— **T4 复审 / 控制者裁决（2026-12-08）**。
   待办是唯一跨用户读、最易单独失败；收藏块「显示为空」远好于整页 500。必须包
   `begin_nested`：DB 级异常会让 PG 把整个 REPEATABLE READ 事务置为 aborted，只 catch 不隔离
   仍会把后续块拖成 500。
10. **`arrivalRate` 是百分数** —— **合并审查裁决（`8bef68cd`）**。既有 `orderArrivalRate` 已是 82.5
    这类百分数；前端若再 ×100 会显示 8250% ⇒ T8 以 `formatPercent(82.5) === "82.5%"` 锁死。

## 5. 审查挖出的真缺陷（体现批次质量）

| 缺陷 | 根因 | 修复 |
|---|---|---|
| **跨数据源计数泄露** | 未归属桶用「全部 − 可见 ds」⇒ 非 admin 的桶里混入不可见 / 停用源的实体 | 改「真·未归属」= 全部 − ∪(所有**存在** ds)（`0bad3b9c`） |
| **类数 > 5461 首页 500** | `selectClassSetCounts` 6 处 `in_(ids)` 展开 = 6N 占位符 ⇒ asyncpg 32767 上限（审查员新发现） | 单 `bigint[]` 数组参数（`bindIdArray`），6000 假 id 集成用例实锁（`0bad3b9c`） |
| **DB 级异常击穿降级** | 待办 / 收藏块只 catch 异常、未用 SAVEPOINT ⇒ PG 事务 aborted，后续块 `InFailedSqlTransactionError` ⇒ 整页 500 | 两块包 `begin_nested`（`6c35155e`，集成用非法 SQL 复现） |
| **审批标题同一实例必同** | `WorkflowDefinition` 无 `name` 列；且 `_createRoundTasks` 写死 `subject_id=str(instance.id)` ⇒ 同实例多条矩阵任务 subject 完全一样 | 组合式标题带 `matrix_code`（唯一约束 `(instance_id, matrix_code)`）+ 多级兜底（`0bad3b9c` `4a9cbb12`） |
| **收藏永远清不掉** | 写路径也对空 payload 回落默认组 ⇒ 默认组被写回库 | 空 payload 写哨兵行；读写路径拆开（`6c35155e`） |
| **`arrivalRate` 单位坑** | 既有值是百分数，前端再 ×100 ⇒ 8250% | 契约明确百分数直显 + 反向断言（`8bef68cd` + `7a1f599d`） |

## 6. 已知限制 / 挂账

- **用户裁决（2026-12-08，终审后）**：① **采购员控范围 = 要做**，归属列确定为
  `DWD_PURCHASE_ORDER_DTL.BUYER_CODE`（员工号），映射方案 A（`users.username` 即员工号）
  —— **已落地**（`feat/purchaser-scoped-delivery`），`MY_CHASE_DRAFTS` 分支删除、改 `MY_ORDERS`；
  ② 「存量 NULL = 公共区」隐私语义**接受**；③ 生产**先不部署**（0199 迁移与 seed 顺延下次发版窗口）。
- **`/sessions/chat-history` 既有端点仍不隔离**（会列出所有人的最后一问；隐私风险）——
  本批只在新首页用带过滤查询，既有端点**另立批次**修（设计稿 §八）。
- **通用行级权限框架未铺**：本批只做 `visible_roles`（数据源级）+ 采购员工号归属（到货跟踪）两处具体口径。
- **`/menu-config` admin 空 section 不再渲染（需产品确认）**：T5 把两条路径统一为
  `resolveVisibleMenuCodes`（返回可见叶码集合并**总是**传 `allowed_codes`）⇒ `list_sections` 的
  `allowed_codes is None` 分支事实上不再被该端点走到，无可见子项的一级类对 admin 也不展示。
- **缓存无过期淘汰（键无界增长）**：`_cache` 只按 TTL 判定命中，过期条目不会主动移除
  （键数 = 用户 × 角色指纹；量级可控，但长期进程需补清理）。
- **「真·未归属」成本随全库数据源数放大**：每次聚合都要读**全部存在**数据源的 `schema_cache`
  建表名索引；30s **用户级**缓存无法跨用户共享这份全局计算 ⇒ 数据源数大幅增长时需改全局缓存 / 预聚合。
- **`homeFormat.formatCount` 硬编码 zh-CN locale**（千分位分隔是数字格式而非文案，i18n 未覆盖）。
- **漂移检测路径未接 `sanitizeSchemaData`**：首页归属已过滤脏 JSONB，漂移检测仍可能因脏行抛错
  （T3 MINOR-7，另批）。
- **`evaluation_report` JSONB 列 ORM `server_default` ⇄ 真实库无默认值的既有漂移**（另批；
  T3 集成测试显式填全 JSONB 列绕开）。
- **哨兵行（`menu_code="__cleared__"`）未来 SELECT 必须排除**：已收口的读路径
  （`listFavoriteCodes` / `collectFavoriteCodes`）均过滤；后续新增直接查 `user_menu_favorite`
  的代码必须先排除哨兵，或一律走 service 函数。
- **设计稿示例字段 `documentVisibleOf`（分母）未进 DTO**：当前 `metrics.documentCount` 即「密级
  可见范围」本身；若产品要「已可见 / 总量」两栏需补字段。
- **T8 测试覆盖缺口三条**（审查 MINOR-5，当前未补）：`approvals.available=true & items=[]`、
  copilot 卡 `scope=ALL` 的页面渲染、收藏保存失败的页面回退。
- **催货单受益人归属字段缺失（终审 IMPORTANT-2 挂账）→ 已闭环（2026-12-08）**：到货跟踪卡
  改用订单数据的 `DWD_PURCHASE_ORDER_DTL.BUYER_CODE`（采购员工号）归属，不再依赖催货单
  `created_by` ⇒ 普通用户在生产的 `scope=NONE` 问题解决。催货单自身是否补受益人字段
  （`owner_user_id` / `assignee`）不再是本卡前置条件。
  ⚠️ 实施偏差：业务库现役 Oracle 不支持 `= ANY(:array)`，且只读适配器
  `execute_read_only(sql)` 不接收绑定参数 ⇒ 过滤沿用既有的转义字面量 `IN` 构造
  （值侧大写 + 列侧 `UPPER()`），与 `supplierKeys` 同一条安全路径。

## 7. 影响面

| 层 | 变化 |
|---|---|
| 数据库 | 迁移 0199：`user_menu_favorite`（唯一 + user 索引）；`data_source.visible_roles` |
| 后端 service | 新增首页聚合 / 资产 / SQL / 编排 / 收藏 / 智能体卡；`buildSchemaTableIndex` 提取共享 |
| 后端 API | 新增 `/home/overview`、`/home/favorites`、`/home/copilot-cards`（双注册） |
| 前端 | `/home` 路由 + 页面 + 7 组件；侧栏 ☆；数据源可见角色多选；共享收藏 store；i18n |
| 既有面 | `/menu-config` 与收藏共用可见性口径（普通用户行为等价；admin 空 section 有变，见 §6） |

## 8. 硬验收项

1. 迁移 0199：`user_menu_favorite` 存在 + 唯一约束；`data_source.visible_roles` 存在。
2. `GET /home/overview` 登录 200；未登录 **403**（本系统匿名拒绝码为 403，404 才是路由未注册）。
3. 收藏：PUT → GET 回读一致；不可见菜单码被忽略；`PUT []` 清空后再 PUT 非空可恢复。
4. 本体资产：与直查 SQL 逐项相等（本体 / 属性 / 指标 / KPI / 关联 / 语义关系 + 未归属 + 合计）。
5. 待办：只返回 `matchesHolder` 命中的任务；未实名 ⇒ `available=false` 降级不报错。
6. 近期提问：不含其他用户（Copilot 与 chat 两源都验）；`user_id IS NULL` 公共区可见。
7. 到货跟踪卡：采购员 `scope=MY_ORDERS`（`buyerCodes=(username,)`）、admin `scope=ALL`、
   username 为空（理论不可达）`NONE`（不查库）。scoped 合计取**过滤后** summary。
   ✅ 2026-12-08 已按 `DWD_PURCHASE_ORDER_DTL.BUYER_CODE` 落地，原 `MY_CHASE_DRAFTS`
   催货单归属分支与挂账一并删除/闭环。
8. 质量问题两类分别断言（DQ 违规数 / `workbook_issue` OPEN 数）。
9. 前端：侧栏 ☆ 可收藏；首页 7 块渲染；空态不报错；`/` 跳 `/home`。
10. 回归：ops-dashboard / chat / documents / procurement copilot 不回归。

## 9. 测试汇总

> 环境：`TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_sdd`、
> `TEST_NEO4J_URI=bolt://localhost:7688`；**unit / integration 分开跑**、串行单进程、禁 sqlite；
> 跑前 `pgrep -fl pytest` 无僵尸。

### 后端 unit（定向 5 文件，83 passed）

| 文件 | 用例数 |
|---|---|
| `test_home_dashboard_migration.py` | 13 |
| `test_home_dashboard_service.py` | 39 |
| `test_home_dashboard_overview.py` | 13 |
| `test_home_favorites_service.py` | 9 |
| `test_home_copilot_cards_service.py` | 9 |

`ruff check` 对新增 / 改动文件全绿（各任务报告 + T10 新测试文件 `All checks passed`）。

### 后端 integration（定向 5 文件，44 passed）

| 文件 | 用例数 |
|---|---|
| `test_home_dashboard_assets.py` | 15 |
| `test_home_api.py` | 7 |
| `test_home_favorites_api.py` | 12 |
| `test_home_copilot_cards_api.py` | 6 |
| **`test_home_dashboard_end_to_end.py`（T10 新增）** | **4** |

回归（各任务报告）：资产 / API / 收藏 / 卡片 + `test_route_auth_guard` / `test_app_wiring` /
`test_menu_tree_api` / `test_menu_config_icon_alignment` 均绿；`test_menu_config_api` 的
「8 个 section」过期断言已由 `4e92cf66` 修为 9。

### 前端（定向 vitest 33 + 回归 17；`tsc --noEmit` 0）

| 文件 | 用例数 |
|---|---|
| `homeApi.test.ts` | 4 |
| `homeFormat.test.ts` | 15 |
| `HomeDashboardPage.test.tsx` | 8 |
| `NavItemFavorite.test.tsx` | 3 |
| `DatasourceVisibleRoles.test.tsx` | 3 |
| **小计** | **33** |
| 回归：`AppLayout.test.tsx` + `pages.test.tsx` | 17 |

T9 报告另有 5 文件 51 passed（含既有 `DatasourcePage` 回归），与本表 33 的口径差在文件集合不同。

## 10. 部署验证

- **集成端到端已覆盖**：收藏 PUT/清空/恢复 ↔ overview 同步、本体资产与直接 SQL 对拍
  （含「合计取 totals、三者不可相加」）、近期提问隔离（他人 / 公共区）、三端点齐活。
- **真栈容器冒烟留作上机复核项**（本批未跑）：上传 → 解析 → 首页 7 块渲染 → 侧栏 ☆ 收藏 →
  数据源「可见角色」配置保存 → 换角色登录验证可见数据源收敛。复核清单建议按设计稿 §六
  的 10 条硬验收逐条勾。集成测试未真连 THBI Oracle（copilot-cards 用桩 loader），
  容器内到货跟踪真链仍需上机看一眼。

## 11. 关联

- 设计：`docs/superpowers/specs/2026-12-07-home-dashboard-design.md`
- 计划：`docs/superpowers/plans/2026-12-07-home-dashboard.md`
- SDD 台账 / 任务报告：`.superpowers/sdd/2026-12-07-home-dashboard/`（`progress.md` + `task-*-report.md`）
- wiki：`Harness/wiki/home-dashboard.md`（7 块口径 / 可见角色 / 默认组 / 降级语义）
- 上游：`Harness/changes/2026-12-06-batch5d-highlight-regraph/summary.md`（同批文档范式）
