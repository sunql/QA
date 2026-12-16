# 系统架构

## 概述

智能问答系统：用户用自然语言提问，系统经多模型路由调用 LLM，将意图转为 SQL（NL2SQL），在可配置业务库上执行只读查询，并自动渲染 ECharts 图表。知识沉淀为本体（Ontology）。

NL2SQL 的**实际路由**（Phase 6.4）有三条路径：**L1** KPI 语义匹配 →（未命中）**L2** LLM 单 SQL；
多步子问题由独立的 `_executeMultiStep` 承担（同样记 `routing_layer="L2"`）；**L4** Agent Loop
由 `IntentType.AGENT_RUN` 意图**单独触发**（**不是** L2 失败后自动升级），实现在
`app/services/agent_runtime_service.py`（纯 Python async while loop，非 LangGraph）。
⚠️ 设计里的「**L3 CTE 链**」作为独立层**从未在生产接线**，已于 **2026-09-27 删除**
（仅保留 `prior_cte` 片段能力）。详见 `wiki/nl2sql-engine.md`（4 层路由章节）。

## 分层

```
用户/前端 ── HTTP ──> API 层 (FastAPI)
                        │
            ┌───────────┼───────────┐
            ▼           ▼           ▼
       模型路由      本体服务     NL2SQL引擎
       (路由+计量)   (CRUD+图)    (Prompt+SQL)
            │           │           │
            ▼           ▼           ▼
       LLM 客户端    Neo4j+PG    SQL Guard + 数据源
       (OpenAI/Ollama)  Milvus    (动态引擎池)
                                    │
                                    ▼
                              业务数据库 (MySQL/PG)
```

## 核心组件

| 组件 | 位置 | 职责 |
|------|------|------|
| 模型路由 | `services/model_router_service.py` | 加权随机 + 成本阈值 + 会话亲和 + 预算降级 |
| Token 计量 | `services/token_usage_service.py` | 记录与聚合每次调用消耗 |
| LLM 客户端 | `infrastructure/llm/` | OpenAI/Azure/代理/Ollama 统一抽象 |
| Token 计数 | `infrastructure/token_counter/` | tiktoken + 启发式 |
| 本体服务 | `services/ontology_service.py`（Phase 2） | 类/属性/指标 CRUD + 图持久化 |
| NL2SQL | `services/nl2sql_service.py`（Phase 3） | ReAct 两阶段（计划→验证→SQL）+ REFINE 捷径 + SQL Guard |
| Agent Loop | `app/services/agent_runtime_service.py:593`（Phase 6.4） | L4 纯 Python async while loop 工具调用（5 NL2SQL tools），非 LangGraph |
| Metric Pipeline | `services/metric_promotion_service.py`（Phase 5） | 冷指标自动晋升 DRAFT + 路由层计量聚合 |
| 图表渲染 | `services/chart_service.py`（Phase 4） | ECharts Option 生成 |
| 数据源 | `services/datasource_service.py`（Phase 3） | 动态引擎池 + 只读执行 |

## 数据流（对话出图，详见 `设计02.md` 15 步时序）

1. 前端 POST `/api/v1/chat`。
2. 意图识别（查询 vs 知识指令）。
3. 加载会话本体上下文。
4. 模型路由选模型（按 Token 估算成本）。
5. NL2SQL 生成 SQL（注入本体 schema），SQL Guard 校验。
6. 业务库执行只读查询。
7. 图表渲染生成 ECharts Option。
8. 记录 Token 消耗，返回回复 + 图表 + SQL。

## 部署

Docker Compose：PostgreSQL（元数据）+ Neo4j（本体图）+ Milvus（向量）+ MySQL（Demo 业务库）+ backend + frontend。详见 `docker/docker-compose.yml`。

## Phase 9 增量：数据质量评估报告（异步化）

**提交者**：Claude · **日期**：2026-09-15
**关联变更**：[feat-dq-scores-multiselect](../changes/feat-dq-scores-multiselect/summary.md) · [feat-dq-evaluation-report](../changes/feat-dq-evaluation-report/summary.md) · [feat-dq-evaluation-report-progress](../changes/feat-dq-evaluation-report-progress/summary.md)

### 新增组件

| 组件 | 位置 | 职责 |
|------|------|------|
| 评估报告 service | `services/evaluation_report_service.py` | `createReport` 仅写 PENDING 行；`runSnapshotJob` 自管 session 跑 snapshot；`getProgress` 读 JSONB 进度 |
| 评估报告 API | `api/v1/evaluation_report.py` | 5 个端点 + `GET /reports/{id}/progress`（必须注册在 `/{report_id}` 之前） |
| BackgroundTasks | FastAPI 依赖 | `createEvaluationReport` 加 `background_tasks.add_task(runSnapshotJob, report.id)` |
| 数据质量评分 service | `services/data_quality_score_service.py` | scope 字段：单 `datasource_id` + 多 `target_tables: list[str]` + 多 `rule_types: list[RuleType]`；空列表走全量 |

### 状态机

```
DRAFT ──┐
        │（创建向导提交）
        ▼
     PENDING ──── BackgroundTasks 立即拉起 ────┐
        │                                    ▼
        │                                RUNNING
        │                                    │
        │                            ┌───────┴───────┐
        │                            ▼               ▼
        │                       COMPLETED         FAILED
        │
        ▼（regenerate 重新生成）
     PUBLISHED（业务可见终态）
```

### 关键设计点

1. **进度 JSONB 列**：`evaluation_report.progress` 存 `{stage, completed, total, current_rule_id, current_rule_code, message, started_at, finished_at}`。每个进度更新独立 commit，不做 per-rule commit（避免 N 次 DB 写）。
2. **session 自管**：`runSnapshotJob` 内部用 `app.infrastructure.database.getSessionFactory()` 拿新 session，**不**复用请求 session（请求结束后请求 session 会 close）。
3. **catch-all 兜底**：snapshot 任何异常都写 `status=FAILED + progress.message`，绝不挂后台进程。
4. **前端轮询**：detail 页 useEffect 监听 status，PENDING/RUNNING 时 `setInterval(1000)`；COMPLETED/FAILED 时拉一次完整 report 后停。
5. **scope IN 组合**：空列表走 None 短路（避免 SQL `IN ()` 语法错）；AND 组合三条件；scope 命中 0 条规则 → 空响应、不写库。

### 风险门禁（参照 开发流程规范 §真实数据验证）

- 评估耗时受业务库 SQL 计划器影响大；snapshot 异步化后才能上 docker compose 冒烟。
- `progress` JSONB 内层键不被 Pydantic alias_generator 改写，前端先按 snake_case 读（Phase 4 强类型化时切 camelCase）。
- CheckConstraint 扩为 6 值（migration 0074）；降级路径已写明，alembic downgrade 即可回滚。

## Schema 漂移治理：ORM ↔ Alembic ↔ PostgreSQL 三方对齐

**提交者**：Claude · **日期**：2026-11-02
**关联变更**：[fix-schema-ssot-alignment](../changes/fix-schema-ssot-alignment/summary.md)

### 1. 三方对齐模型：意图源 / 变更历史 / 事实

- `Base.metadata`（ORM 声明）= 唯一的**意图源** —— 「这个表应该长什么样」；
- Alembic 迁移链 = **变更历史** —— 意图是怎么一步步落到 DB 上的；
- 真实 PostgreSQL = **事实** —— 现在实际长什么样。

drift 工具（`app/infrastructure/schema_drift.py`）比对「ORM 声明」与「真实 DB」；
Alembic 负责把 ORM 声明翻译成 DB 上的 DDL。三者任一不一致都会出问题，且**方向不同**：

- **ORM 漏声明** ⇒ drift 报 `extra_index` / `extra_column`（warning，不阻断）；
  更危险的是 `alembic autogenerate` 会**反过来提议 DROP**这些对象。
- **DB 漏建** ⇒ drift 报 `missing_index` / `missing_column`（**blocking**，容器起不来）。

⇒ 「ORM 漏声明」在启动期只是噪音，在迁移期却是**数据丢失级**风险。
这是漂移治理里最需要盯住的非对称性。

### 2. 本次对齐做了什么

4 处补齐，全部在 **ORM 侧**（零 DDL、零新迁移、零生产写）：

1. **模块注册** —— 4 个模型模块（`mcp_models` / `multi_step_models` / `research_models` /
   `wiki_graph_insight`）没进 `Base.metadata`，独立 CLI 看不到它们 ⇒ 被误报 `extra_table`，
   而 `autogenerate` 会提议 **DROP 13 张活表**；
2. **漏列** —— `knowledge_claim.confidence_level`（迁移 `0100` 已建，ORM 未声明）；
3. **33 个索引** —— 32 个 `Index` + 1 个 `UniqueConstraint` 补进 `__table_args__`
   （列序 / unique / method / partial 谓词均对着 `pg_indexes` 实测抄）；
4. **1 处谓词** —— `ix_evaluation_report_status_running` 的 ORM 谓词由
   `status IN ('PENDING','RUNNING')` 改回迁移 `0074` 与两个真实库的
   `status = 'RUNNING'`。

结果：**drift 可见的漂移清零** —— 全新迁移库上 `--strict` 实测 **exit 0**；
`autogenerate` 的「DROP 活表」地雷被拆掉。

⚠️ **但这不是「无差异」**。用 alembic **1.19.1** 只读跑 `alembic check` 实测（base `7d28d08a`
→ 本批后 HEAD）：

| 类别 | 本批前（base） | 本批后（HEAD；ORM 侧自 `c618e060` 起未再变动） |
|---|---|---|
| `removed table` | 14（13 张未注册活表 + `po_lines_sandbox`） | **0**（**全新迁移库口径**；5434 共享库上 = **1** —— `po_lines_sandbox`，测试自建的残留） |
| `removed index` | 64 | **6** |
| `removed column` | 1（`knowledge_claim.confidence_level`） | **0** |
| `removed check constraint` | 20 | **0**（本批未收敛；**已于下一批补齐** —— 见下方 §3.1） |

`alembic check` 在全新迁移库上仍报 **56 条**残余差异（本批明确不覆盖，需 DDL + 数据迁移
评估）。详见变更记录
[`Harness/changes/fix-schema-ssot-alignment/summary.md`](../changes/fix-schema-ssot-alignment/summary.md) §8.6。

### 3. drift 工具的盲区（重要）

drift 工具**只比**：表集合、列名、索引名 + 有序列元组。
**不比**：列类型、列 comment、索引 unique 标志、**索引谓词**、opclass、排序方向、
**CHECK 约束**。

而 **alembic 1.19.1 全包不比较索引谓词** —— `postgresql_where` 在整个 alembic 包里出现
**0** 次，`alembic/ddl/impl.py` 里 `"where"` 出现 **0** 次。
（实测环境 = 项目 venv / `uv.lock` 锁定的 `alembic-1.19.1`；`pyproject.toml` 只写
`alembic>=1.13.0` ⇒ **升级 alembic 后需重新复核本结论**。）
⇒ 谓词分歧**永远不会被 `alembic check` / autogenerate / drift 报出来**，只能靠专门测试钉住
（本批新增 `test_running_status_index_predicate_matches_migration`）。

⇒ **「drift 全绿」≠「ORM 与 DB 语义全等」。** 判据要分层看：

| 层 | 谁负责 | 覆盖 |
|---|---|---|
| 表 / 列 / 索引的有序列集合 | drift 工具 | 启动期 blocking 门禁 |
| 列类型 / comment / 约束形状 / 排序方向 | `alembic check`（autogenerate diff） | 迁移级复核，**drift 看不见** |
| **CHECK 约束** | `alembic check`（autogenerate diff，**只比名字不比表达式**） | 迁移级复核，**drift 检测不到 CHECK 约束的缺失** |
| 索引谓词 / opclass | **无自动工具**，只能专用测试 | 靠 `backend/app/tests/unit/test_orm_schema_ssot.py` |

⚠️ **CHECK 约束曾是当前最危险的一颗雷**（2026-11-02 实测，**已在下一批处理完 ⇒ 见 §3.1**）：
DB 侧有 **48 个命名 CHECK 约束**
（`pg_constraint.contype='c'`），**ORM 侧已声明 28 个**（分布在 **13 张表**：
`agent_orchestration_binding` / `_profile` / `_run` / `_step` / `_usage` 共 17 个，
`agent_tool_config`、`audit_log`、`data_quality_score`、`evaluation_report`、
`evaluation_report_schedule`、`mcp_call_log`（3 个）、`permission_grant`、
`wiki_ontology_link`（`chk_link_type` / `chk_link_weight`）），
**缺 20 个**（48 − 28 = 20）⇒ `alembic check` 报出的 **20 条 `removed check constraint`**
与「ORM 未声明的那 20 个」集合**完全一致**（已实测比对）。
而 **drift 工具根本不比较 CHECK 约束** ⇒ **补没补 CHECK 约束，drift 都看不出来**
（drift 检测不到 CHECK 约束的缺失）⇒
**drift `--strict` 依然 exit 0，没有任何告警**。一旦有人跑
`alembic revision --autogenerate`，autogenerate 会生成 `op.drop_constraint('ck_*')`
**把数据校验静默删掉**（`ck_feature_value_not_both_null`、`ck_agent_status`、
`ck_entity_mapping_entity_type`、`ck_kpi_catalog_status`、`chk_link_granularity` 等 20 个）。
⇒ **在把缺的 CHECK 约束补进 ORM（或显式决定废弃它们）之前，禁止跑
`alembic revision --autogenerate`。**（补的时候**不要重复添加已声明的那 28 个**。）

### 3.1 CHECK 约束：补齐了，但「只比名字」这件事仍是坑（2026-11-02 下一批）

**已收敛**：20 个缺失的命名 CHECK 约束已全部补进 ORM（另修 `audit_log.ck_audit_log_action`
漏掉的 `'RESTORE'`）⇒ ORM 侧 **28 → 48**，与 DB 侧数量与内容双向对齐；
`alembic check` 的 `removed check constraint` **20 → 0**
（全新迁移库实质差异 56 → **36**）。
详见 [`fix-schema-check-constraints`](../changes/fix-schema-check-constraints/summary.md)。

⚠️ **但 alembic 1.19.1 只比 CHECK 约束的「名字」，不比「表达式内容」** ——
它只报「DB 有、ORM 没有」的名字 ⇒ **只把名字补进去就能让告警归零**，
而表达式少一个枚举值 / 比较方向写反，**alembic 不会报**；drift 更是根本不比较 CHECK 约束。
⇒ **只靠 `alembic check` 验收 CHECK 约束 = 假绿。**

⇒ 唯一可靠的表达式比对办法是**让 PostgreSQL 自己渲染**（别用 Python 正则归一化，
PG 的类型提升 / 隐式 cast / `ANY(ARRAY[…])` 展开无法穷举，越写越容易假绿）：

```sql
CREATE TEMP TABLE pg_temp._ckprobe_<tbl> (LIKE public.<tbl>);   -- LIKE 默认【不】复制 CHECK 约束
ALTER TABLE pg_temp._ckprobe_<tbl> ADD CONSTRAINT <name> CHECK (<ORM 表达式原文>);
SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = to_regclass('pg_temp._ckprobe_<tbl>');
```

⚠️ **探针表名必须带 `pg_temp.` 前缀，且两处 DROP 都要带 `IF EXISTS`** ——
裸名会按 `search_path` 解析，万一 `public` 下有同名表，`DROP TABLE IF EXISTS <裸名>` 会**误删真表**；
不带 `IF EXISTS` 则中途失败会留下残留表污染 `alembic check`（本批实际踩过一次）。

守卫落在 `backend/app/tests/unit/test_orm_check_constraints.py`（DB→ORM、ORM→DB、表达式一致性
三条用例）。⇒ **新增 / 修改 CHECK 约束时，必须跑这条守卫**，不能只看 `alembic check`。

⚠️ **「禁止 `alembic revision --autogenerate`」依然成立**：`ck_*` 的 DROP 提议已拆，
但残余 36 条差异里仍有破坏性提议（7 条 `ALTER COLUMN … TYPE`、
6 条唯一约束 ↔ 唯一索引的 `DROP CONSTRAINT` + `ADD CONSTRAINT`、
9 条 `DROP INDEX` + `CREATE INDEX`）⇒ **迁移必须手写**，不要依赖 autogenerate。

另注：drift 工具的 `[alembic]` 检查**只比版本号**（DB 的 `alembic_version` vs 代码里的 head），
**不是** autogenerate 差异检查 —— 所以「`--strict` exit 0」与「`alembic check` 仍 FAILED」
可以同时成立，两者测的不是一回事。

### 4. 后续纪律

1. **模型与迁移同 PR**：新增 / 修改 ORM 模型必须在**同一个 PR** 里带 Alembic 迁移
   （见 [`Harness/rules/工程结构.md`](../rules/工程结构.md) 的「变更流程」段），
   否则启动期校验直接阻断；ORM 与迁移不同步是本次全部漂移的根。
2. **补声明要照抄实测定义**：ORM 侧补索引声明时，**列序、unique、method（btree/gin）、
   partial 谓词**都要对着 `pg_indexes` 实测抄，不要凭印象写 —— 抄错的代价是
   autogenerate 提议重建索引，或把「局部唯一」写成「全局唯一」。
3. **只读巡检用门禁脚本**：结构一致性用 `backend/scripts/fix_schema_ssot_realdata.py`
   （**只读**、可重复跑、退出码 0/1/2）复验，不要用 `Base.metadata.create_all` 建表来「对齐」。
4. **autogenerate 前先看 `alembic check`**：`alembic revision --autogenerate` 会把
   「ORM 未声明的 DB 对象」直接变成 `drop_*` 操作 —— CHECK 约束已补齐（§3.1），
   但残余 36 条差异里仍有 `ALTER COLUMN … TYPE` / `DROP CONSTRAINT` / `DROP INDEX`
   ⇒ **在残余差异归零前仍禁止跑 autogenerate，迁移必须手写**。
5. **改 CHECK 约束要跑表达式守卫**：`alembic check` 只比名字 ⇒ 表达式写错它不报。
   改完 ORM 的 `CheckConstraint` 后跑
   `pytest app/tests/unit/test_orm_check_constraints.py`（PG 规范化逐字节比）。
6. **新测试文件放 `unit/` 不放 `integration/`**：CI 的 integration 分片 =
   `find app/tests/integration -name 'test_*.py' | sort` 后按**下标 mod 4** 取
   ⇒ 在 `integration/` 加文件会让其后所有文件的分片归属整体轮转一位
   ⇒ 依赖「同分片内文件执行顺序」的既有测试会突然红。详见
   [`Harness/rules/测试规范.md`](../rules/测试规范.md) 的「⚠️ 目录分片稳定性」条。
7. **alembic 升级后复核盲区结论**：`alembic>=1.13.0` 是开放区间，autogenerate 的比较逻辑
   会随版本变 ⇒ 「alembic 不比较索引谓词」这类结论是**版本相关**的，升级后需重新实测
   （当前实测版本 **1.19.1**）。

---

## 发布维度：语义发布（P1）与图谱镜像（P3b）

### 为什么有这一层

发布（`semantic_release`）落的是一份**自包含快照** `manifest_json`（6 个分区：
domains / classes / joins / metrics / kpis / businessObjects），但**图谱侧原本没有任何
发布维度**：

- 节点写路径是 `MERGE (c:Class {unified_id})` ⇒ 同一节点被所有发布共享，属性原地覆盖
  ⇒ 「A 版发布时的类 X 长什么样」在图里查不到；
- 边是 `MERGE (a)-[:REL]->(b)`，**无属性、无键** ⇒ 边也没有版本；
- 消费方 `MATCH (c:Class)` / `getClassIds()` / `getJoinPairs()` 一律不带发布维度。

⇒ 图谱只能回答「**现在**的图是什么」，回答不了「**某一版发布**的图是什么」。

### 三层结构

| 层 | 载体 | 生命周期 | 消费者 |
|---|---|---|---|
| **活治理表** | `ontology_class` / `ontology_property` / `ontology_metric` / `kpi_catalog` / `ontology_join` | 随编辑变化 | 治理台、NL2SQL 取 schema |
| **发布快照** | `semantic_release.manifest_json`（+ `manifest_hash`） | DRAFT → VALIDATED → **ACTIVE** → ARCHIVED | 审阅、回放基线 |
| **图谱镜像** | Neo4j `:ReleaseClass` / `:ReleaseProperty` / `:ReleaseMetric` / `:ReleaseKpiCatalog` | 随发布版本存在，**不可变** | 「按发布读图」（D25 切换） |

### 图谱镜像的关键设计（方案 C：独立镜像节点）

| 决策 | 做法 | 原因 |
|---|---|---|
| 节点身份 | MERGE 键 = (`unified_id`, `release_id`)，label 独立 | 同一实体在不同发布各有一份节点 ⇒ 互不覆盖、可回退 |
| 边作用域 | **由端点继承**（边连的是镜像节点） | 图边无键无属性 ⇒ 给边加版本就得删边重建；端点继承后**边不需要任何属性** |
| 主图隔离 | `MATCH (c:Class)` **不命中** `ReleaseClass` | 现有 4 个生产消费方**一行都不用改** |
| 身份解析 | manifest 用**名字**，图谱用 `unified_id` ⇒ PG 侧解析 | 解析在 PG 批量做一次；解析不到分**三种原因**逐条报告（歧义 / 未登记 `id_mapping` / 本体不存在） |
| 幂等 | 节点 MERGE + 边 MERGE 两端 | 同一发布重复物化结果完全一致 |

关系类型**白名单**（**6** 种）：`HAS_PROPERTY` / `SUBCLASS_OF` / `JOIN` / `DERIVED_FROM` /
`MEASURED_BY` / `REFERENCES`。
`REFERENCES`（属性 → 类，取自 manifest 的 `properties[].refClassName`）**必须有** ——
漏了它 ⇒ 镜像 ≠ 主图本体子图 ⇒ 读侧切换会静默丢引用/外键导航路径。
语义关系边（`ontology_relation` 驱动）与业务图（~51 万节点）**不在镜像范围**。

### 写目标闸门（Neo4j 侧）

Neo4j **无备份、误写不可逆** ⇒ 镜像写路径自带闸门
`backend/app/infrastructure/neo4j_write_target_guard.py`：

- **库层**（不是脚本层）⇒ **每个**镜像写函数（节点/边/prune）自己调用
  ⇒ 后续的物化 Job（D23）**天然继承**，不会因为绕过脚本而失守；
- 判定按**端口白名单**：默认只准写**测试实例**（7688）；其它目标（含生产 7687、
  **无端口的 `bolt://neo4j`** —— 按默认端口 7687 判）一律拒绝；
- 目标描述**剥掉 userinfo** ⇒ 报告与日志不打印凭据；
- 破坏性操作（prune）另需显式确认 + 数量对账（`--expect-delete`）。

### 关键文件

| 文件 | 职责 |
|---|---|
| `backend/app/domain/semantic_graph_mirror_spec.py` | label / 字段 / relType / 端点类型契约（service 与 infrastructure 共用） |
| `backend/app/domain/id_mapping.py` | 业务对象字面量 SSOT（`CLASS`/`PROPERTY`/`METRIC`/`KPI`） |
| `backend/app/services/semantic_graph_mirror.py` | 纯计划构建（无 IO）+ 解析表构造 |
| `backend/app/services/semantic_graph_mirror_resolution.py` | 名字 → `unified_id` 解析（连 PG；名单分块查，避 PG 参数上限） |
| `backend/app/infrastructure/neo4j_mirror_client.py` | 镜像写/读/清理 + **物化台账**（独立模块，独立白名单；driver 复用 `neo4j_client.getDriver()`） |
| `backend/app/infrastructure/neo4j_write_target_guard.py` | 写目标闸门（库层；端口白名单 + 凭据剥离） |
| `backend/app/services/semantic_graph_mirror_job.py` | **物化 Job 编排层（IO-free）**：状态机 + 批次执行 + 跳过决策 + 收尾核对 |
| `backend/app/services/semantic_graph_mirror_ledger.py` | 台账行 ↔ 状态对象转换（单向依赖，无环） |
| `backend/scripts/semantic_graph_sync.py` | 物化 Job 的 CLI（**唯一装配点**）+ 退出码契约 |
| `backend/app/services/semantic_graph_mirror_verify.py` | **对账（纯比较，无 IO）**：计划 vs 图逐条求差（缺/多节点、逐字段不符、缺/多边） |
| `backend/scripts/verify_graph_mirror.py` | 对账 CLI（只读；退出码 0 一致 / 1 不一致 / 2 前置阻断 / 3 不完整） |
| `backend/app/services/semantic_graph_reader.py` | **「按发布读图」路由器**（D25）：开关 `SEMANTIC_GRAPH_RELEASE_ID` ⇒ 主图 / 发布镜像，两侧同形六方法 |
| `backend/scripts/semantic_graph_mirror_realdata.py` | 真实数据验证（默认只读；`--write` 才写；`--cleanup` 需配 `--expect-delete`） |

### 物化 Job（D23）

一次物化 = **读发布快照 → 解析实体 → 建镜像计划 → 按批次幂等写图 → 记台账 → 收尾核对**。
编排层（`semantic_graph_mirror_job.py`）**不做 IO**：所有读写走注入的 `MirrorJobPorts` ⇒
单测用替身端口即可（不连 PG、不连图库）；`scripts/semantic_graph_sync.py` 是**唯一装配点**。

| 概念 | 内容 |
|---|---|
| **批次** | B1 类 / B2 属性 / B3 指标 / B4 KPI / B5:`<relType>`（6 种边各一批）/ B6 裁剪（显式 opt-in） |
| **作业状态** | `materializing` → `materialized` \| `failed` |
| **批次状态** | `running` → `succeeded` \| `failed` \| `skipped`（已完好）\| `planned`（dry-run 预览，不落库） |
| **台账** | 落在 **Neo4j**（`:MirrorJobState` / `:MirrorJobBatch` 两个**独立 label**）⇒ **零 DDL、不部署**；台账**不是备份**（图没了台账也没了） |
| **退出码** | `0` 成功 / `1` 运行失败 / `2` 前置阻断 / `3` 物化完成但有未解析（镜像不完整） |

**三条最容易踩的规则**

1. **台账 = 意图，图 = 事实**：跳过一个批次的条件是「台账 succeeded」**且**
   「图上该类型的计数 == 计划计数」。只信台账 ⇒ 人工删了图上的东西后**永远修不好**。
2. **依赖失效**：本轮真重跑了节点批次 ⇒ 边批次/裁剪批次**不许**跳过（端点变了边必须跟着重写）。
3. **拒绝只保护写**：已物化的发布默认拒写（退出码 2，要重建须显式 `--force-rebuild`），
   但 **dry-run 不受此限** —— dry-run 是只读的，运维要能看到「会怎么分批」。

设计细节与实证见
[`Harness/changes/feat-semantic-release-graph-mirror/daily/D23.md`](../changes/feat-semantic-release-graph-mirror/daily/D23.md)。

### 对账（D24）

对账 = **计划（应然） vs 图（实然）**，两者用**同一个计划器**（重算 `buildMirrorPlan`）
⇒ 口径永不失配。对账**只读**（读路径不需要写目标闸门）。

| 概念 | 内容 |
|---|---|
| 节点对账 | 按 (entityType, unified_id) 求差；共有节点**逐字段**比（实体字段 + `release_id`/`release_version`/`mirror_of` 发布标识） |
| 边对账 | 按 (relType, 源, 目标) 求差（边无属性 ⇒ 无字段可比）；全量读用 `type(r) IN $relTypes` **参数化**（relType 不拼字符串） |
| 退出码 | `0` 一致 / `1` 不一致（去图查差异）/ `2` 前置阻断（发布不存在 / DRAFT）/ `3` 不完整（图忠实于计划但计划有未解析 ⇒ 去治理面补解析）；不一致优先于不完整 |
| 已知口径限制 | 计划用**当前** `id_mapping` ⇒ 物化后映射变了会出「成对差异」（解析漂移，L-13/L-14）⇒ 报告给足材料、机器不替人下结论 |

**运维闭环**（真实数据实证）：`verify_graph_mirror` 点名差异 → `semantic_graph_sync --apply`
续跑修复（只重跑图上缺的批次）→ 再对账归零。

细节与实证见
[`Harness/changes/feat-semantic-release-graph-mirror/daily/D24.md`](../changes/feat-semantic-release-graph-mirror/daily/D24.md)。

### 四个消费面与 G4（P2/P3 全链收口）

| 消费面 | 开关（钉住来源） | 闸门 |
|---|---|---|
| NL2SQL schema 渲染 | 会话钉住（`session_query_state.semantic_release_id`，P2 D16） | `renderSchemaWithRelease`（唯一出口） |
| RAG 向量过滤 | Milvus v2 集合 `release_id` 过滤（P3a） | `semantic_registry_rag_gate` |
| RAG 本体召回 | 会话钉住（D30） | `semantic_recall_gate.loadRecallOntology`（**整链**切换：全量类 + DIM + join 目录同一版快照；可变 `RecallClass`——召回管线要写 `_recall_score`） |
| 图谱按发布读 | `SEMANTIC_GRAPH_RELEASE_ID`（P3b D25） | `semantic_graph_reader` |
| Agent 工具本体读 | 会话钉住（D29，L4 loop 透传）/ run 钉住（P3c D27 记录） | `agent_tools_semantic_gate.loadToolOntology`（全量复原）+ `dispatch_tool_call(pinnedReleaseId)` 穿透链 |

**统一降级口径**：没钉住 / 钉不住 / 语义面故障 ⇒ `None` + warning 留痕 ⇒
**直读治理表**（与现状逐字一致）——工具/召回/渲染绝不因语义面失败（G4「随时可回落」）。

**保持直读的调用点**（切了是 bug）：治理 CRUD/导入、编译器（发布的源头）、
图同步差分（写侧）、admin 选择器、DQ 生成、血缘、维度配置、join 健康检查、
图表显示名、research 检索源（检索/向量侧无发布维度，与向量 R-6 同根）。
完整 15 处清单见 [`Harness/changes/feat-semantic-nl2sql-call-sites/plan.md`](../changes/feat-semantic-nl2sql-call-sites/plan.md) §3。

### 知识服务 Facade（P4）：按发布读的第五个消费面

| 项 | 内容 |
|---|---|
| 入口 | `POST /api/v1/semantic/knowledge/query`（跨域通用）+ `POST /api/v1/procurement/knowledge/query`（**采购薄别名**） |
| 开关 | `ENABLE_KNOWLEDGE_FACADE`（默认 **false** ⇒ 整组路由不注册 ⇒ 404） |
| 四路 | `GRAPH`（类 / 属性 / JOIN）· `METRIC`（指标 / KPI）· `RAG`（向量召回）· `SQL`（物理 schema 复原渲染） |
| 语义源 | **发布快照**（manifest）+ **域切片**（`sliceManifestByDomain`）⇒ 换 `domain` 即服务第二个域，**零代码改动** |
| 权限源 | `knowledge/permission.py`：域可见性按 `data_domain.primary_org_id → organizations.code ∈ user.departments` 推导；请求 `scope` **只能收窄** |
| 编排顺序 | **先解 scope → 再判域可见性 → 最后才解发布面** ⇒ 域不可见时一路都不跑、连发布面都不解（不侧漏域是否存在） |
| 引用 | 发布读 ⇒ 每条证据带 `releaseId` + `releaseVersion` + `source=RELEASE`；**降级 ⇒ 零证据 + 显式降级标记**（不直读治理表 ⇒ `source=LIVE` 本批不产出） |
| 钉住的发布 | `releaseId` 也要授权：域不匹配 / 非 admin 只见 ACTIVE ⇒ **降级 + 与「不存在」同一条消息**（不给存在性探针） |
| 启动自检 | `ENABLE_KNOWLEDGE_FACADE` 打开而鉴权仍是 stub ⇒ **启动告警**（域可见性按可伪造身份推导） |
| 采购薄别名 | 独立文件 + **零业务分支**（AST 守卫）+ **运行时等价**（主接口与别名响应逐路状态 / 证据集合一致） |

**为什么 Facade 不调 LLM**：`answerDraft` 由路由结果**确定性拼装** ⇒ 通过率可客观判定
（证据命中 + 权限结果 + 引用可回溯三项同时成立），不引入计量 / 预算 / 评测三张皮。

**已知边界**：`RAG` 路在 P3a 闸门未开时恒为 `DEGRADED`（fail-closed，不回落成不过滤的召回）；
业务实体多跳遍历（Neo4j 主图）**不进** Facade；用户级安全等级无权威来源（admin ⇒ L3、其余 ⇒ L1）。

细节与实证见
[`Harness/changes/feat-knowledge-facade/daily/D33.md`](../changes/feat-knowledge-facade/daily/D33.md)、
[`D35.md`](../changes/feat-knowledge-facade/daily/D35.md)、
[`D36.md`](../changes/feat-knowledge-facade/daily/D36.md)。

### 读侧切换（D25）

开关 = 配置 `SEMANTIC_GRAPH_RELEASE_ID`（发布 id）：

- **不设 / 0**（默认）⇒ 主图（与现状一致 ⇒ 不部署行为不变）；**设了 id** ⇒ 那一版的镜像；
- **一键回退 = 拿掉环境变量**（settings 进程级缓存 ⇒ 重载生效）；
- **切换前置条件**：`verify_graph_mirror` 退出码 0（对账一致才允许切）；
- **非法开关值显式报错**（静默回主图 = 假切换，比炸更危险）；
- **刻意不切的消费方**：`ontology_service.syncAllToGraph`（写侧——写主图必须读主图）、
  `knowledge_compiler_service` 状态计数（治理面）；路由器只服务「按发布读」的新消费面（P4 起）；
- **关系维度范围**：镜像 reader 的 `relationTriples()` 只覆盖 `SUBCLASS_OF`
  （ontology_relation 语义关系边不在镜像，L-2/R-2 —— 显式范围声明）。

细节与实证见
[`Harness/changes/feat-semantic-release-graph-mirror/daily/D25.md`](../changes/feat-semantic-release-graph-mirror/daily/D25.md)。

### 边界

- **图谱镜像不会让 Milvus 的 `release_id` 变非零** —— RAG 的发布维度过滤需要**向量侧**
  发布物化，是另一件事；
- 写图**不在 `activate()` 事务内** —— 跨系统写在 PG 事务里会拉长事务、造成部分失败 ⇒
  物化是**独立可重跑的 Job**（D23）；
- 读侧切换（消费方改读镜像）是 D25，本阶段只保证「镜像存在、可对账、可回放」。

设计细节与实证见
[`Harness/changes/feat-semantic-release-graph-mirror/daily/D22.md`](../changes/feat-semantic-release-graph-mirror/daily/D22.md)。
## 本体向量后台同步：请求回滚存活 + 同实体写入串行化

**提交者**：Claude · **日期**：2026-11-16
**关联变更**：[fix-ontology-bg-vector-sync](../changes/2026-11-16-fix-ontology-bg-vector-sync/summary.md)

2026-11-16 生产事故：`ontology_service.py` 的 `_syncPropertyEmbeddingNow` 抛
`MissingGreenlet`，且 except 分支二次访问同一属性把**原始异常**盖成
「During handling of the above exception…」。

### 1. 根因：后台任务借用了请求级 session 的 identity map

写路径（create/update）在**请求事务内**读出 ORM 实体，再把实体交给
`asyncio.create_task` 后台同步 Milvus。请求失败时 `getDb`
（`app/infrastructure/database.py:77`）的 `except` 分支执行 `await session.rollback()`
⇒ SQLAlchemy `SessionTransaction._restore_snapshot` 把 identity map 里**所有** state
标记 expired（`expire_on_commit=False` 只约束 commit，不约束 rollback）
⇒ 后台任务读 `entity.id` 触发**同步懒加载** ⇒ 在 async 上下文做 IO ⇒
`MissingGreenlet`。

### 2. 修复：`ownSession()` + 锁内重读 + 同步 SDK 移出事件循环

| 层 | 做法 | 理由 |
|---|---|---|
| 会话 | 后台任务一律 `app.infrastructure.database.ownSession()` 自开会话 | 与请求生命周期彻底解耦；请求回滚再也影响不到任务 |
| 读取 | 锁内按 `entityId` **重新查库**拿不可变快照 `_VectorSnapshot` | 不用陈旧内存态；任务执行时刻的最新已提交状态胜出 |
| 串行 | `_vectorSyncLock(type_, entityId)`：`asyncio.Lock`，key = `(event_loop, type, id)`，带 refcount 清理 | 同一实体并发写入按锁序落库 ⇒ **最后一个写入者携带最新状态**；key 带 loop 是因为 `asyncio.Lock` 首次使用即绑定 loop，pytest-asyncio 每个用例新 loop，跨 loop 复用会 `RuntimeError` |
| 删除 | `_deleteMilvusVectorUnderLock(type_, id)`：`deleteClass/deleteProperty/deleteMetric` 的 Milvus 删除**也拿同一把锁**；管理员手动 `syncClassEmbedding` 同理 | 否则「任务已读到存活行 → 停在 embedding → 删除提交 → 任务恢复写入」会把已删实体的向量**复活**（对账只补缺失、不删多余 ⇒ 无人修复） |
| Milvus | `asyncio.to_thread(self.syncEmbedding, …)` | pymilvus 是同步 SDK，直接调用会阻塞事件循环（与 `kpi_vector_graph_sync.py` 同款） |
| 缺失 | `NotFoundError` ⇒ info 跳过；墓碑类（`valid_to is not None`）⇒ 跳过 | 已删实体不回写孤儿向量 |

### 3. 为什么不是「任务创建前先把字段抄出来」

那样避免了 MissingGreenlet，但**快照固定在入队时刻**：请求 A 的老任务可能晚于请求 B
的新任务落库，用旧描述覆盖新描述（评审阶段实测复现）。锁内重读是唯一能同时满足
「不碰请求 session」与「最后写入者最新」的写法。

### 4. 验证入口

- 集成测试：`backend/app/tests/integration/test_ontology_property_service.py`
  （回滚存活 / 锁序最终态 / 缺失跳过 / 失败隔离 / **删除不被在途写入复活**）
- 真实数据脚本：`backend/scripts/ontology_background_sync_realdata.py`
  （真实 PG + Milvus + Neo4j，含**旧写法必须抛 MissingGreenlet** 的对照实验；
  三道 fail-fast 隔离闸门：PG 库名 `^qa_metadata_test($|_)`、Milvus `qa_test` 前缀、
  Neo4j 禁 7687。**必须在镜像内跑**——先 `grep _deleteMilvusVectorUnderLock`
  确认镜像含修复，否则验的是旧代码）
- ⚠️ Milvus 删除可见性：默认 Bounded 一致性下 `flush()` 后 0~5s 仍可能查到残留行，
  per-request `consistency_level="Strong"` 也无效；delete-then-query 断言必须
  `refreshCollection`（release+load）后再查（见 `milvus_client.py:579-650`）。

## 统一执行上下文与执行号（V1.3 A02 · P1-01）

- **载体**：`app/services/execution_context.py`（不可变 `ExecutionContext` + ContextVar）；`execution_recorder` 保留既有 `beginExecution` / `currentOrNewExecution` / `recordExecution` / `peekExecution` / `clearExecution` 作为薄适配。
- **字段**：`executionId` / `parentExecutionId` / `stepId` / `entry` / `routeMode` / `subject` / `permissionVersion` / `sessionId` / `datasourceId` / `cancelSignal` / `evidenceCollector` / `logicalRequestKey` / `attempt` / `attemptKey` / `stage` / `shared`。
- **入口与字段**：Chat 同步 `ChatResponse.executionId`、流式 `done.executionId`（含多步续跑）、Agent 编排 `executionId=runId`（Runner 关联 parent/stepId）、Agent 直调 `AgentRunRead.executionId`（审计 `after_json.executionId` 一致）、doc_qa/wiki_qa `qa_meta.executionId` 且 assistant 行 `session_message.execution_id` 一致。
- **幂等**：`POST /chat`、`/chat/stream` 可选 `Idempotency-Key` → `uuid5(sessionId:key)` 确定执行号；命中 `(session_id, execution_id)` assistant 行即回放，不重复调模型/写业务；无 key 完全保留旧重试语义。重试用 `attemptKey` 区分尝试（`beginAttempt("sql_retry")`）。
- **取消**：`CancellationSignal` + `/chat/stream` 断连 watcher；L4 每轮/每工具、两阶段、重试、流式回答块均有检查点；`ExecutionCancelledError` 继承 `BaseException`；取消后不发 done。
- **分流**：`V13_A02_CHAT_SYNC_MODE` / `V13_A02_CHAT_STREAM_MODE` / `V13_A02_AGENT_MODE` / `V13_A02_API_MODE` ∈ `legacy|shadow|candidate`，默认 `legacy`；`shadow` 抑制消息/查询状态/证据写入只留痕，计量保留。
- **A01 端口**：`retrieval_execution_port.py` 定义 `RetrievalPort` / `RetrievalResult`（outcome 同 A01，`DENIED` 不外抛、权限口径不可解析 fail-closed）与两阶段共享协调器；A01 PR #224 合并后接线。
- 详见 `Harness/changes/2026-12-16-v13-a02-p1-01/event-contract.md`。
