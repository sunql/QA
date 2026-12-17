---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/datasource.py
  - backend/app/api/v1/local_import.py
  - backend/app/main.py
  - backend/app/domain/enums.py
  - backend/app/domain/models.py
  - backend/app/domain/schemas.py
  - backend/app/domain/sql_identifier.py
  - backend/app/config.py
  - backend/app/services/datasource_service.py
  - backend/app/services/datasource_entry_guard.py
  - backend/app/services/schema_introspection_service.py
  - backend/app/services/schema_introspect_job.py
  - backend/app/services/nl2sql_dialects.py
  - backend/app/services/local_import_service.py
  - backend/app/services/import_conflict_resolver.py
  - backend/app/infrastructure/business_db_pool.py
  - frontend/src/pages/DatasourcePage.tsx
  - frontend/src/pages/LocalImportInitPage.tsx
  - frontend/src/App.tsx
  - Harness/wiki/nl2sql-engine.md
  - Harness/wiki/data-permission.md
  - Harness/wiki/operations-runbook.md
tags: [业务域, 数据接入]
---

# 数据源接入 + 本地导入

> 业务数据源（Oracle / PostgreSQL / MySQL）的注册、连通、schema 内省与本体初始化，
> 以及「只读执行边界（SQL Guard）」的物理落点。
> **边界**：本条目讲**接入与连接层**——数据源配置、连接池、方言分派、schema 缓存、本体初始化。
> NL2SQL 语义链路见 [[nl2sql-engine]]；表级数据权限见 [[data-permission]]；
> 本体模型本身见 [[ontology-model]]；三类存储的运维面见 [[platform-storage-layers]]。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/datasource`（`frontend/src/pages/DatasourcePage.tsx`，挂载于 `frontend/src/App.tsx:130`） | `GET/POST /api/v1/datasources` | `data_source` | 列表按当前用户可见角色过滤；创建/编辑/删除/测试连接 |
| 同上 | `GET/PUT/DELETE /api/v1/datasources/{datasourceId}` | `data_source` | 更新时按需探测服务端版本；连接参数变更即释放缓存适配器 |
| 同上 | `POST /api/v1/datasources/test` | — | 临时适配器探测连通性 + 服务端版本，**不落库** |
| 同上 | `PATCH /api/v1/datasources/{id}/table-acl` | `data_source.table_acl_enabled` | 源级表权限灰度开关（admin-only） |
| 同上 | `POST /api/v1/datasources/{id}/introspect` | `schema_cache` | **同步**内省并写缓存（限流 10/minute） |
| 同上 | `POST /api/v1/datasources/{id}/introspect-jobs` | 进程内 job 表 | 异步内省，202 + jobId；同目标已在跑则返回既有 jobId |
| 同上 | `GET /api/v1/datasources/{id}/introspect-jobs/{jobId}` | 进程内 job 表 | 轮询进度（running / succeeded / failed） |
| 同上 | `GET /api/v1/datasources/{id}/schema` | `schema_cache` | 读缓存；未缓存 ⇒ 404 |
| 同上 | `GET /api/v1/datasources/{id}/schemas` | — | 列出可见 schema（Oracle owner）；PG/MySQL 恒返回空数组 |
| 同上 | `GET /api/v1/datasources/{id}/layers` | `schema_cache` + `data_layer_rule` | 数据层分布（**cache-only**） |
| 同上 | `GET /api/v1/datasources/{id}/ontology-drift` | `schema_cache` × `ontology_class` | 本体引用 vs 实际 schema 的漂移报告 |
| `/local-import`（`frontend/src/pages/LocalImportInitPage.tsx`，`frontend/src/App.tsx:131`） | `POST /api/v1/datasources/{id}/import-preview` | `schema_cache` × `ontology_*` | 生成建议类/属性/关联 + 冲突清单 |
| 同上 | `POST /api/v1/datasources/{id}/import` | `ontology_class` / `ontology_property` / `ontology_join` | 执行导入（落本体） |

路由挂载：`backend/app/main.py:663-664`——`datasource.router` 与 `local_import.router`
**共用同一 prefix `/api/v1/datasources`**，故本地导入端点出现在数据源命名空间下，
而不是独立的 `/api/v1/local-import`。

## 业务逻辑

### 1. 数据源类型：**只有三种**，没有「兼容代理」枚举

`DataSourceType`（`backend/app/domain/enums.py:51-56`）只有 `MYSQL` / `POSTGRESQL` / `ORACLE`。

★ **「兼容代理」不是一种类型**。要接一个「说 PG 方言的国产库 / 代理层」，配置里
必须填 `postgresql`，靠 `asyncpg` 驱动连过去——这意味着驱动层面的真实兼容度由
外部系统保证，系统端**没有**任何「兼容模式」开关。
⚠ 待核：是否存在非 PostgreSQL 方言的国产库适配（达梦 / 人大金仓 / OceanBase）在别处
单独处理（应查 `backend/app/infrastructure/` 下是否有额外 adapter 类）。

连接串构造（`backend/app/infrastructure/business_db_pool.py:519-534`）：

- PG → `postgresql+asyncpg://user:pwd@host:port/db`（密码 URL 编码）；
- MySQL → `mysql+aiomysql://...`；
- Oracle → **不走 SQLAlchemy**，用 `oracledb` 原生 async + DSN `host:port/service_name`
  （`business_db_pool.py:537-539`）；对 Oracle 调 `_build_sqlalchemy_url` 会抛
  `MSG_ORACLE_NOT_SQLALCHEMY_URL`。

★ `database_name` 在 Oracle 上语义是 **service_name**，不是库名。

### 2. 可见性（L0）与停用是**两件事**，错误码不同

| 判定 | 函数 | 失败错误码 | 语义 |
|---|---|---|---|
| 停用（`is_active=false`） | `ensureDatasourceActive`（`datasource_service.py:57-68`） | 409（`DataSourceInactiveError`，`ConflictError` 子类） | 资源自身状态 |
| 不可见（角色不命中 `visible_roles`） | `assertDatasourceVisible`（`datasource_service.py:99-124`） | 403 + `details.code = "DATASOURCE_ACCESS_DENIED"` | 调用方身份 |

★ 两者**互不替代**：停用源**仍要可见**才谈得上「停用」；不可见的源即使启用也不许访问。
消费入口（chat 会话创建、本地导入）拿到数据源后**依次**调用两个守卫。

★ **管理面不得调用 `ensureDatasourceActive`**——停用源必须仍可被治理
（改开关、删除、重新启用）。`PATCH /table-acl` 因此允许操作停用源
（`backend/app/api/v1/datasource.py:150-176`）。

★ `isDatasourceVisible` 是**判定单一来源**（`datasource_service.py:71-96`），
首页统计也调它 ⇒ 不会出现「首页说不可见、查询却能跑」的两套口径。

★ **角色码大小写敏感**：`parse_role_codes` 只去空白、不做大小写归一，
所以 `"buyer"` ≠ `"Buyer"`（`datasource_service.py:84-86`）。

★ **`visible_roles` 为 NULL / 空 ⇒ 全员可见**（向后兼容存量行）。
而 `DataSourceService.list` 的**可见性过滤只在 `roleCodes` 显式传入时生效**：
`roleCodes=None` ⇒ **不过滤**（系统/内部调用方，如研究侧挑默认源）
（`datasource_service.py:195-214`）。HTTP 列表端点**必须**显式传
`currentUser.roles`（`backend/app/api/v1/datasource.py:88-104`）。

★ `listDataSources` 用的是 `currentUser.roles`（DB join 出来的角色），
**不能**读 `X-User-Roles` 头——stub 模式下头里可能是任意字符串。

### 3. 连接池：按 `datasource_id` 缓存适配器，**不是**连接池

`get_adapter`（`business_db_pool.py:791-807`）以 `datasource_id` 为键缓存适配器实例，
进程内全局字典 `_adapters`（`business_db_pool.py:164`）。

★ 准确说这是「**适配器缓存**」而不是「连接池」：

- PG / MySQL 走 SQLAlchemy async 引擎，每个引擎 `pool_size=2, max_overflow=2,
  pool_pre_ping=True`（`business_db_pool.py:561-569`）——即**每个数据源**最多 4 条连接；
- Oracle 走 `oracledb` 原生 async，**每次执行都新建连接、用完即关**
  （`business_db_pool.py:694-754`），`dispose()` 是 no-op（`:760-762`）
  ⇒ **Oracle 侧没有连接复用，也没有 Oracle 侧的连接池上限**。

★ 缓存失效点只有两处：连接参数/密码变更（`datasource_service.py:309-310`）
与删除数据源（`:360`）。**改主机/端口/库名/用户名**（不含密码）也会释放
（`connChanged` 判定见 `:248-251`）。

### 4. SQL Guard 的**真实位置**

★ **`backend/app/infrastructure/security/sql_guard.py` 不存在**。
`backend/app/infrastructure/security/` 只有 `crypto.py` 与 `redaction.py`。
SQL Guard 的全部实现位于 **`backend/app/infrastructure/business_db_pool.py`**：

| 机制 | 位置 | 说明 |
|---|---|---|
| 首 token 白名单 | `business_db_pool.py:175-223` | 只允许 `SELECT` / `WITH`；命中 `_FORBIDDEN_VERBS` ⇒ `MSG_SQL_FORBIDDEN_OPERATION` |
| 可执行注释拦截 | `:193-194` | 原始文本正则 `/\*(?:!\|M!)` —— MySQL 的 `/*! ... */` 会在服务端展开，sqlparse 当普通注释跳过 |
| 深度扫描 | `:266-315` `_assertNoHiddenWrites` | 拦 CTE 里的写、`SELECT ... INTO`、`FOR UPDATE/SHARE`、危险函数、侧信道函数、包调用 |
| 三类黑名单**口径不同** | `:70-162` | `_FORBIDDEN_FUNCTIONS`（裸名+引号归一）/ `_FORBIDDEN_CALLS`（须为**调用形态** `(`）/ `_FORBIDDEN_PACKAGES`（须为**包名形态** `.`） |
| 行数上限 | `:468-476` `_effectiveRowLimit` | 与 `QUERY_ROW_LIMIT` 取更小正数 |
| 超时 | `:622`、`:756` | `asyncio.wait_for(..., queryTimeoutSeconds)`，**仅客户端超时** |

★ **库侧只读是纵深防御的第三层，不是解析层**：

- PG：`SET TRANSACTION READ ONLY`（事务级，必须在 `begin()` 之后执行，
  否则 PG 的 `SET TRANSACTION` 隐式提交会丢掉只读设置）
  （`business_db_pool.py:602-620`）；
- MySQL 8.0+：`SET SESSION TRANSACTION READ ONLY`（会话级，不需要 SUPER 权限）；
- Oracle：`SET TRANSACTION READ ONLY`（`business_db_pool.py:700-730`）。
  ★ Oracle 上 `ALTER SESSION SET READ ONLY` 在受限 PDB / OCM / 受限 instance 上会抛
  **ORA-02248**（生产 THBI 实例 2026-09-27 真机探针实测），所以改用事务级只读；
  该注入是 **best-effort**——失败只记 warning 并继续执行原 SQL
  （降级到「SQL Guard + 只读账号」双层防线）。

★ **表级权限的接线点在这里**：`execute_read_only` 的**第一行**就是
`_assertTableAccessPreflight`（`business_db_pool.py:446-465` / `:588` / `:686`）。
它按 `RequestScope` 判定：system / 开关关闭 / legacy 口径 ⇒ 返回**原 SQL**；
asset 口径 ⇒ 返回注入行谓词、展开星号后的最终 SQL 与结果层脱敏列。
细节与主体三态口径见 [[data-permission]]。

★ ★ **Oracle 与 PG 的守卫顺序相反**：Oracle 是「先规整 SQL，再抽表引用」
（`business_db_pool.py:672-687`：剥尾分号 → 数字开头别名加引号 → 补 `NULLS LAST`
→ **然后**才做表访问守卫）。原因是数字开头中文别名（`AS 2025采购量`）会让
sqlglot 按 oracle 方言解析失败 ⇒ 守卫会误判 503；规整函数只改别名/排序/尾分号，
**不改变表名引用**。PG/MySQL 则是「先守卫后执行」。

★ `QUERY_ROW_LIMIT` 的**配置默认值是 0**（`backend/app/config.py:168`），
0 ⇒ **不限行**。别把「5000 行上限」当成默认行为——那是 [[nl2sql-engine]] 里
提到的兜底口径，实际值由 env `QUERY_ROW_LIMIT` 决定。

### 5. 方言分派：版本感知靠 `data_source.oracle_version`

`DialectRegistry`（`backend/app/services/nl2sql_dialects.py:163-169`）按
`(DataSourceType, versionBucket)` 注册/解析，fallback 链 = exact bucket → major bucket
→ `"default"`。

Oracle 的 bucket 判定（`nl2sql_dialects.py:123-146` `_candidateBuckets`）：

- 版本号以 `"9"` / `"10"` / `"11"` 开头或含 `"11g"` ⇒ bucket **`"11g"`**；
- 命名版本（`19c` / `21c` / `12c`）⇒ 该命名 bucket + `default`；
- 纯数字 major（`19` / `21`）⇒ 先试 `"19c"`，再 `"19"`，再 `default`。

★ 方言差异的落点是 `SqlDialect.sampleLimitSql`：「Oracle 11g 用 ROWNUM 子查询，
12c 用 FETCH FIRST，其余用 LIMIT」（`nl2sql_dialects.py:33`）。

★ **`oracle_version` 是探测来的，不是问出来的**：创建时若用户未显式给值，
后端会**真连一次**目标库探测版本（`datasource_service.py:144-151`），探测失败
**不阻断创建**（`oracleVersion` 保持 `None`）⇒ bucket 落到 `"default"`，
分页语法就可能选错。更新时同理，且**不覆盖任何已有值**
（`datasource_service.py:273-284`）。

★ ★ **探测 = 真连一次** ⇒ 这是 2026-12-08 生产 Oracle 账号锁死事故的根因之一：
集成测试的数据源 payload 写了生产主机 + 生产账号 + 假口令，探测失败只 warning
⇒ 测试全绿、无信号，但库端已累计 28 次错误口令登录 ⇒ 触发 Oracle 默认 10 次
失败锁定 ⇒ 账号锁死。详见 [[operations-runbook]]「测试 / 脚本不得直连生产 Oracle」。

### 6. schema 内省与版本缓存

**缓存键 = `(datasource_id, schema_name)`**，其中 `schema_name` 的归一化规则
（`backend/app/services/schema_introspection_service.py:82-99` `_normalizeSchemaName`）：

- Oracle：显式 owner ⇒ `strip().upper()` + 字符白名单 `[A-Z0-9_$#]+`
  （非法 ⇒ `ValidationError`）；缺省 ⇒ `UPPER(连接用户名)`；
- PG / MySQL：**忽略 owner，恒返回 `''`**（单份缓存语义）。

★ ⇒ **同一个 Oracle 数据源，按不同 owner 内省 ⇒ 多行缓存**；
而 PG/MySQL 无论传什么 owner 都只有一行。

★ **模块 docstring 写「MD5 版本」是过时的**——实现是 **sha256**
（`schema_introspection_service.py:776-779` `_schemaVersion`：
`json.dumps(sort_keys=True, ensure_ascii=False, separators=(",", ":"))` 后取
`sha256().hexdigest()`，64 位十六进制，恰容于 `VARCHAR(64)`）。
docstring 的「MD5」在 `:9`。

★ **版本未变 ⇒ 复用缓存行，不写库**；版本变了 ⇒ 走 **DB 级 `UPDATE`**
（不是原地改 ORM 对象，符合不可变约束）（`schema_introspection_service.py:659-712`）。

★ **并发首写安全**：首次写入撞复合唯一约束 `uq_schema_cache_datasource_schema` 时
回滚后复用胜出者（`:687-696`）⇒ 不 500。

★ **同步 vs 异步内省**：

- `POST /{id}/introspect` 同步——Oracle 全量内省可能超前端 30s 全局超时；
- `POST /{id}/introspect-jobs` 异步——202 + jobId，轮询进度
  （`backend/app/api/v1/datasource.py:228-268`）。

★ 「是否要落后台任务」**只能用 `findRunning` 判断**，不能用 `createOrGet` 的返回值：
后者返回的既有 running job 也可能 total/completed 均为 0（刚开始跑、尚未报进度）
⇒ 用它推断会重复挂载同一 job（`datasource.py:246-252` 注释明示）。

★ **job 注册表是纯进程内内存**（`backend/app/services/schema_introspect_job.py:1-8`，
TTL 600s / stale 900s）⇒ **后端重启 ⇒ job 丢失 ⇒ 轮询 404**（不是 500）。
横向扩容需换共享存储（另批）。

★ **`GET /{id}/layers` 是 cache-only**：未探测时返回 `fromCache=False` 并提示先执行探测，
**不实时探库**（`backend/app/api/v1/datasource.py:284-292` 注释：Oracle 全量内省可能超
前端 30s 超时）。未命中前缀规则的表计入 `unknownTables` **显式透出，不吞**。

★ **内省会静默丢弃「不可作 SQL 标识符」的表**（Oracle 回收站对象如
`BIN$W81vJmasuczgY0bNqMBvog==$0` 含 `=` ⇒ 被白名单拒绝）
⇒ 日志只记 warning + 前 10 个名字（`schema_introspection_service.py:600-604`）。
判据是 `isValidIdentifier`（`backend/app/domain/sql_identifier.py`）：
`^[A-Za-z_][A-Za-z0-9_$#]*$` + 长度 ≤ 128。
★ 白名单**故意窄**：它只允许「能安全拼进 SQL 的标识符」，不是「数据库允许的全部名字」；
含 `.` / `=` / `"` / 空格的一律判为不可剖析对象（分类，不是拒绝）。

### 7. 内省超限（`SCHEMA_MAX_TABLES`）——护栏不是 bug

`SCHEMA_MAX_TABLES` 默认 **3000**（`backend/app/config.py:192`；
`schema_introspection_service.py:58-59`）。单源表数超限 ⇒ `DataSourceError`
⇒ HTTP **400**（`statusForError` 默认映射）。

★ 这是**全局 env** ⇒ 调高会**同时放宽所有数据源**。
★ `.env.example` **没有**这个条目 ⇒ 旋钮不可发现。

★ **缓存体积不能按表数外推**：实测 ≈ **列数 × 8.8~15.7 字节**（ZJTH 1680 表/73207 列
= 8.77 B/列；THBI 216 表/9547 列 = 15.7 B/列）。30 万列的源 ≈ 2.6–4.7 MB 单行 JSONB。

★ **「请检查 schema owner 范围」这条提示在某些源上无效**：owner 取自连接用户名
（`_normalizeSchemaName`），若可见 owner 里除它自己以外全是系统 schema ⇒
没有更小的业务 owner 可切。

★ **本体才是 LLM 渲染 schema 的唯一来源**，`schema_cache` 只用于漂移告警 + 跨源过滤
⇒ 一个源「0 张本体表覆盖」时，缓存下来也问不出东西。处置顺序见 [[operations-runbook]]。

### 8. 本体漂移校验（跨库交叉核对）

`GET /{id}/ontology-drift`（`backend/app/api/v1/datasource.py:340-356`）比对
本体 `source_table` / `source_column` 与 `schema_cache` 实际表/列
（`schema_introspection_service.py:751-773`）。

★ **未缓存时返回 `schema_cached=false` 的空报告**——没有实际 schema 可对照时
**不臆测缺失**。

★ 表名比对**兼容裸表名与 owner 限定名**（`PRECEIPT` / `ZJTH.PRECEIPT`），
列仅按裸列名比对，全部**大小写不敏感**（两侧 `.upper()`）。
表缺失时只计入 `missing_tables`，不重复计入 `missing_columns`。

★ 本体是**全局共享**的（R4 已知限制）⇒ 报告覆盖**全部本体类**相对该数据源缓存的漂移，
不按类所属数据源过滤。

### 9. 本地导入（Local Import）

两个端点（`backend/app/api/v1/local_import.py`）：

- `POST /{datasourceId}/import-preview` → 建议类/属性/关联 + 冲突清单；
- `POST /{datasourceId}/import` → 落库本体类/属性/关联。

★ **入口有 L0 守卫**：`guardDatasourceEntry`（`datasource_entry_guard.py:29-41`）
在进 service 之前就拒绝不可见数据源（403），**不进 service**。

★ ★ **「预览」不是只读**：`build_preview` 第一步就调
`introspectAndCache`（`local_import_service.py:68`）⇒ **预览会写 `schema_cache`**。

预览链路（`local_import_service.py:55-123`）：

```
introspectAndCache → buildResponse
  → rule_engine.filter_tables（黑名单 / 临时表规则）
  → _apply_selected_tables（白名单收窄，AND 关系）
  → llm_enhancer.enhance_schema（别名 / 描述 / 枚举 / 筛选建议）
  → _build_proposals（类 / 属性 / join）
  → 分批过滤：只保留两端都在白名单内的 join（避免悬空关联）
  → conflict_resolver.detect_conflicts（索引建在「活类 ∪ 墓碑」上）
```

★ 冲突类型有三种（`backend/app/domain/schemas.py:1983-1993`）：
`class`（活类同名）/ `property`（列级）/ **`class_tombstoned`**（同名软删墓碑占位）。
墓碑也参与判重 ⇒ 预览期就会明确提示「先到本体管理页恢复」。
详见 [[ontology-model]]。

执行链路（`local_import_service.py:325-420`）：

★ **逐项失败隔离**：某个类/属性失败 ⇒ `session.rollback()` 后继续处理其余项，
错误进 `errors[]`，**响应不整体失败**（`success = len(errors) == 0`）。

★ ★ **导入期间抑制逐条向量同步**：每个 `createClass` / `createProperty` 都传
`sync_embedding=False`（`local_import_service.py:453` / `:496`）。原因：
逐条同步每个都要 flush 一次（10–25s），N 个属性各起一个后台任务 ⇒ N 个并发 flush
同一集合 ⇒ 抢 Milvus 集合级 flush 令牌（出厂 0.1 qps ⇒ 每 10 秒 1 次）
⇒ 有人把 pymilvus 的 75 次重试预算耗光 ⇒ **硬失败**（2026-11-17 生产事故）。
改为**导入结束后整批补齐**（单次 flush）：`syncMissingClassEmbeddingsBestEffort()`
（`local_import_service.py:355-359`）。

★ join 创建失败时 `session.rollback()` 并继续（`:393-403`）；join 依赖
`source_table → class_id` 映射，映射表由 `listClasses` 全量 + 本次新建合并而成
（`:517-530`）。

### 10. 生产连不到业务库：DMZ 网络隔离

★ **生产 DMZ 到业务 Oracle `192.168.205.70:1521` 本就隔离**（长期既有，2026-09-30 已有先例），
⇒ **这不是配置错误，也不是代码 bug**。处置顺序：**先 `nc -z <host> <port>` 验连通**，
再谈别的。催货单类「真实业务数据」的功能在生产跑不通是网络拓扑决定的。

⚠ 待核：`192.168.205.70:1521` 这一具体地址取自
`Harness/changes/2026-11-27-chase-export/summary.md:161`，
生产业务库地址应以当前 `data_source` 配置为准（应查 `data_source` 表 `host`/`port` 列）。

## 架构与数据流

```
[前端]
  /datasource   DatasourcePage.tsx
  /local-import LocalImportInitPage.tsx ──► ImportWizard（共用组件）
        │
        ▼  HTTP (axios, 信封解包)
[后端 API 层]  backend/app/api/v1/datasource.py
                backend/app/api/v1/local_import.py
        │  依赖链（main.py:663-664）：
        │   mustChangePasswordGuard → rateLimitDep → getDataAccessScope → getCurrentUser
        ▼
[服务层]
  DataSourceService        可见性/停用判定、CRUD、版本探测、审计
  guardDatasourceEntry     L0 入口守卫（403）
  SchemaIntrospectionService  内省 → digest → schema_cache
  SchemaIntrospectJobRegistry 进程内异步任务（202 + jobId）
  LocalImportService       预览 / 执行（规则引擎 + LLM 增强 + 冲突解析）
  ImportRuleEngine / ImportLlmEnhancer / ImportConflictResolver
        │
        ▼
[连接层]  backend/app/infrastructure/business_db_pool.py
  get_adapter(datasource_id)  ──► _SqlaAdapter（PG/MySQL, SQLAlchemy async）
                             └─► _OracleAdapter（oracledb 原生 async）
        │  execute_read_only 管线（唯一安全边界）：
        │   ① _assertTableAccessPreflight  ← 表级/行/列权限（唯一接线点）
        │   ② _assert_read_only             ← SQL Guard（首 token + 深度扫描）
        │   ③ 库侧只读兜底（SET TRANSACTION READ ONLY，best-effort）
        │   ④ 行数上限 + 客户端超时
        │   ⑤ 结果层脱敏 applyColumnMasks
        ▼
[业务库]  Oracle / PostgreSQL / MySQL（只读 SELECT）
```

★ 表级权限守卫**只有一个接线点**（适配器实现体首行），所以任何调用 `execute_read_only`
的路径都自动受管；schema 注入过滤、召回过滤、Agent 工具过滤都只是**体验层**。

## 接口契约

### 通用

- 鉴权：`getCurrentUser` 必过；`mustChangePasswordGuard`（改密未完成 ⇒ 拦截）、
  `rateLimitDep`、`getDataAccessScope` 三个全局依赖叠加
  （`backend/app/main.py:663-664`）。
- 错误码：
  - 403 `DATASOURCE_ACCESS_DENIED`（不可见；**不回显** `visible_roles` 等内部状态，防枚举侧信道）；
  - 404 `MSG_DATASOURCE_NOT_FOUND` / `MSG_DATASOURCE_SCHEMA_NOT_CACHED`；
  - 409 `DataSourceInactiveError`（停用源进消费链路）、`MSG_DATASOURCE_HAS_KPI_BINDINGS`
    （删源时 KPI 引用计数 > 0）；
  - 400 `MSG_DATASOURCE_SCHEMA_TABLE_LIMIT_EXCEEDED`（内省表数超限）；
  - 422 `ValidationError`（owner 白名单非法、host 不在白名单等）。

### 幂等 / 并发

| 端点 | 幂等性 |
|---|---|
| `POST /{id}/introspect` | **幂等**：digest 未变则复用缓存行，不写库 |
| `POST /{id}/introspect-jobs` | 同 `(datasourceId, schemaName)` 已有 running job ⇒ 返回**既有 jobId**，不重复挂载 |
| `POST /datasources/test` | 不落库，纯探测 |
| `PATCH /{id}/table-acl` | 幂等（写同一个值无副作用）；写后**立即**清空有效授权缓存（60s TTL 必须失效） |
| `POST /{id}/import` | **非幂等**：无幂等键；重复执行会被类名占名校验拦下（墓碑也占名） |

### 主机白名单

`DATASOURCE_HOST_ALLOWLIST`（`backend/app/config.py:164`）为空 ⇒ 不限制；
非空 ⇒ 逗号分隔的 host 白名单，`_validateHost` 在 create / update / test 三处校验。

### 密码

`password_encrypted` 存 **Fernet 密文**（`encryptApiKey` / `decryptApiKey`，
`backend/app/infrastructure/security/crypto.py`）；读 DTO **永不**返回明文或密文。
`DataSourceTestRequest` 走独立 axios 实例（不做信封解包），因为它带明文密码。

## 规则与约束

1. **只读硬边界**：业务库访问只允许 `SELECT` / `WITH`；写 / DDL / 多语句 /
   可执行注释 / 危险函数 / 侧信道函数 / Oracle 包 一律拒绝（`business_db_pool.py:175-315`）。
2. **超时只有客户端**（`asyncio.wait_for`），无连接级 / 服务端 `statement_timeout`；
   库侧只读是 best-effort 兜底而非唯一闸门。
3. **默认表级权限关闭**：`table_acl_enabled` 默认 `false` ⇒ 行为与上线前逐字一致；
   打开后 fail-closed（无授权行 = 无表权限）。
   `table_acl_asset_mode` 默认 `legacy`（旧裸名口径），`asset` 是结构化资产键口径
   （`backend/app/domain/models.py:1109-1125`）。详见 [[data-permission]]。
4. **可见性口径单一来源**：`isDatasourceVisible`；`roleCodes=None` 时不过滤。
5. **角色码大小写敏感**；`visible_roles` 空 ⇒ 全员可见。
6. **内省表数上限** `SCHEMA_MAX_TABLES=3000`（全局 env，超限 400）。
7. **内省 job 是进程内内存**（TTL 600s / stale 900s），重启即丢。
8. **schema 缓存键含 owner 归一**：Oracle 按 `UPPER(username)`；PG/MySQL 恒 `''`。
9. **本地导入会写 schema 缓存**（预览也会）。
10. **导入期间禁止逐条向量同步**（`sync_embedding=False`），必须整批补齐。
11. **数据层分布是 cache-only**，miss 不实时探库。
12. **删除数据源有前置引用检查**：`kpi_catalog` 引用 > 0 ⇒ 409；并发竞态由 FK RESTRICT
    在 commit 时兜底，同样映射为 409（不是 500）。
13. **生产 DMZ 与业务网隔离** ⇒ 生产可能连不到业务库（先 `nc -z`）。

### 已知缺口

- ⚠ **「兼容代理」无独立类型** ⇒ 非 PG 方言的国产库只能伪装成 `postgresql`，
  真实兼容度靠外部保证，系统端无兜底。
- ⚠ **版本探测失败 ⇒ 落到 `default` bucket** ⇒ Oracle 11g 的实例若探测失败，
  分页语法可能生成 `FETCH FIRST` 而非 `ROWNUM` ⇒ Oracle 报 ORA-00933。
  规避：创建/编辑数据源时**显式填 `oracle_version`**。
- ⚠ **`oracle_version` 只对 Oracle 有意义**，但列名不带类型限定 ⇒ PG/MySQL 也存这列。
- ⚠ **内省 job 纯内存** ⇒ 多副本部署时 job 状态不可见（横向扩容需换共享存储）。
- ⚠ **`GET /{id}/layers` 与 `GET /{id}/ontology-drift` 都依赖已有缓存** ⇒
  新接入的数据源必须先跑一次 introspect 才有这两个视图。

## 相关条目

- [[nl2sql-engine]] — 消费本条目接入的业务库；SQL Guard 的原始清单与
  「拒绝原因回注重试反馈」在那边（本条目只讲连接层落点）。
- [[data-permission]] — 表级 / 行级 / 列级权限 SSOT；本条目只覆盖
  `execute_read_only` 的**接线点位置**，主体三态与口径细节在那边。
- [[ontology-model]] — 本条目「本地导入」写入的目标模型；类名占名 / 墓碑 /
  继承环 / 双写在那边。
- [[platform-storage-layers]] — PG / Neo4j / Milvus 的职责切分与运维面；
  本条目只讲业务库（第四类存储）的接入。
- [[operations-runbook]] — 内省超限处置、DMZ 隔离事故先例、生产测试库撞库事故、
  备份与迁移口径。
- [[data-model]] — `data_source` / `schema_cache` 列级 SSOT 与迁移历史。
- [[api-reference]] — 全站 API 契约与统一信封。
- [[architecture]] — 分层与部署拓扑（PG / Neo4j / Milvus / 业务库）。
- [[config-reference]] — `DATASOURCE_HOST_ALLOWLIST` / `QUERY_ROW_LIMIT` /
  `QUERY_TIMEOUT_SECONDS` / `SCHEMA_MAX_TABLES` 等旋钮。
- [[value-domain-modeling]] — 本体类 / 属性 / 值域字典的建模口径。
- [[ontology-discovery]] — AI 发现的另一条本体建设路径（与本地导入互补）。
- [变更 SSOT：schema 缓存表数量上限](../changes/2026-11-27-schema-cache-table-limit/analysis.md)
- [变更 SSOT：墓碑占名守卫](../changes/2026-11-14-fix-import-tombstone-name-guard/summary.md)
- [提案：库侧只读账号](../changes/2026-09-26-sql-guard-db-side-readonly-proposal.md)
