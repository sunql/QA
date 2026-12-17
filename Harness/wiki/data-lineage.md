---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/data_lineage.py
  - backend/app/services/data_lineage_service.py
  - backend/app/services/lineage_extractor.py
  - backend/app/services/formula_parser.py
  - backend/app/domain/models.py
  - backend/app/domain/enums.py
  - backend/app/domain/schemas.py
  - backend/app/main.py
  - backend/scripts/lineage_auto_extract.py
  - frontend/src/pages/LineagePage.tsx
  - frontend/src/components/lineage/LineageGraph.tsx
  - frontend/src/components/lineage/lineageFilter.ts
  - frontend/src/api/lineage.ts
tags: [业务域, 数据治理]
---

# 数据血缘：七层血缘边 + ECharts 力导向图

> 记录「上游对象/字段 → 下游对象/字段」的流向边，覆盖 SOURCE_SYSTEM / ODS / DWD / DWS / ADS / KPI / AI 七层，
> 让人和 AI 能回答「KPI ← 哪张表 ← 哪个字段」以及反查「改这张表会动到哪些指标」。
> **边界**：只管**血缘边**的录入 / 自动抽取 / 展示；
> 不做 SQL 解析式血缘（**没有** sqlglot/sqlparse 解析聊天或文档里的 SQL）、
> 不做影响分析（无「改这张表会炸哪些下游」的自动计算）、不做权限过滤。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `LineagePage.tsx`（`/lineage`，`App.tsx:143`）Tab 0「可视化」 | `GET /api/v1/lineage/edges?activeOnly=true` | `data_lineage` | ECharts `graph` 力导向图；层筛选 + 对象级多选 |
| └ Tab 1「管理」 | `GET /api/v1/lineage/edges`（不带 `activeOnly`，含已停用） | 同上 | 边 CRUD 表格 + 分页（页大小存 localStorage） |
| 「自动抽取血缘」按钮（页面级，挂在 Card.extra） | `POST /api/v1/lineage/edges/extract` | 同上 + `ontology_join` / `ontology_metric` / `schema_cache` | 抽出的边两个 Tab 都能看到 |
| — | `GET /api/v1/lineage/edges/{id}` | `data_lineage` | 详情 |
| — | `POST /api/v1/lineage/edges` | 同上 | 201；唯一冲突 → 422；自指 → 422 |
| — | `PUT /api/v1/lineage/edges/{id}` | 同上 | 局部更新（只覆盖非 None 字段） |
| — | `DELETE /api/v1/lineage/edges/{id}` | 同上 | 204，**软删**（`is_active=false`） |
| 一次性脚本 | `backend/scripts/lineage_auto_extract.py` | 同上 | 与 `/extract` 共用 `extractEdges` + `persistEdges` |

## 业务逻辑

### 数据模型：一行 = 一条有向边，**没有独立的节点表**

`data_lineage` 表只有边，节点是「边两端的元组」：

```
(source_layer, source_system, source_object, source_field)
  → (target_layer, target_system, target_object, target_field)
```

- `source_field` / `target_field` **可空**：都为空 = 表级边；都非空 = 字段级边（`models.py:1978-1979`）。
- 唯一索引 `uq_data_lineage_edge`（8 列组合，`models.py:2015-2026`）。
- 辅助列：`transformation_rule`（自然语言描述，如「CDC 原样接入」「JOIN[foreign_key] …」）、
  `refresh_frequency`（REALTIME/HOURLY/DAILY/WEEKLY）、`owner`、`description`、`is_active`。
- `source_layer` / `target_layer` 有 CheckConstraint 锁死在 7 个枚举值（`models.py:2030-2032`）。

> 🔴 **PG 唯一索引对 NULL 不冲突**（SQL 标准语义）⇒ **表级边（两端 field 都为 NULL）实际上没有唯一性保护**，
> 只能靠 service 层「先查后写」防重（`data_lineage_service.py:118-161`）。
> 注释里明确写了这一点（`models.py:2011-2014`）。

### 采集：血缘**不是从 SQL 解析来的**，是从本体推出来的

这是最容易误解的一点。`lineage_extractor.extractEdges` 的三个来源（`lineage_extractor.py:319-371`）：

| 来源 | 产出 | 粒度 | 目标层 |
|---|---|---|---|
| `OntologyJoin`（本体 join 边） | 每对 `(source_columns[i], target_columns[i])` 一条边 | 字段级 | 两侧各按 `layerForSourceTable` 推断 ⇒ 跨层 join 自然产跨层边 |
| `OntologyMetric.formula` | 每个列引用一条边 | 字段级 | 目标层固定 `KPI`，目标对象 `KPI_{metric_name}` |
| `SchemaCache.schema_data` | `ODS_X` 前缀物理表 → 去前缀得源表，源表也在 schema 里 ⇒ 一条 CDC 表级边 | 表级 | 目标层 `ODS` |

> ⚠ **全系统没有任何 SQL 方言解析器参与血缘**：
> `formula_parser` 是**正则 + token 扫描**（自己明说「不引入 SQL 解析器」，`formula_parser.py:8-12`），
> `sqlglot` 只在 `nl2sql_refine.py` 用、`sqlparse` 只在 `business_db_pool.py` 用，
> **两者都与血缘无关**。
> ⇒ **聊天/文档里跑过的 SQL 不会自动产生血缘边**；血缘只反映「本体里登记了什么」。

### 层推断：靠表名前缀，猜的

`layerForSourceTable`（`lineage_extractor.py:73-86`）：表名转大写后按
`ODS_ / DWD_ / DWS_ / ADS_` 前缀映射到对应层，**其余一律回落 `SOURCE_SYSTEM`**（含 `DIM_` 与无前缀业务表）。
注释明说「无前缀匹配的表（如 `DIM_`）仍归 SOURCE_SYSTEM，避免过度归类」。

> 🔴 **`source_system` 维度目前是废的**：`_SOURCE_SYSTEM_FOR_LAYER` 只映射了
> `SOURCE_SYSTEM → "ERP"`，`_systemForLayer` 对其余层全部 fallback 到 `"ERP"`
> （`lineage_extractor.py:40-42, 89-91`）⇒ **DWD/DWS/ADS/KPI 层的边，system 字段也写着 "ERP"**。
> 前端节点 ID 又不带 system（见「可视化」），所以目前看不出问题；一旦要区分 ERP/SRM/WMS，这套常量要重做。

> ⚠ **Metric 边的「源」是猜的**：`_edgesFromMetric` 把 formula 里的**所有列**都挂到
> `metric.target_class_id` 对应类的 `source_table` 上（`lineage_extractor.py:294-296` 自认是简化策略），
> **alias → class 的映射没有解析** ⇒ KPI 血缘的源表可能指错。

### 幂等与「重复点按钮」的真实语义

- `extractEdges` 用内存 `seen` 集合 + 与 `data_lineage` 现有行的 8 元组身份双向查重
  （`lineage_extractor.py:338-349`）⇒ 重复调用返回 0 条。
- `persistEdges` 逐条 `session.add` 后**单次 commit**；撞唯一约束时
  `except IntegrityError: rollback; return 0`（`lineage_extractor.py:409-413`）。

> 🔴 **一个冲突会让整批丢失，且对外表现为「0 新增」**：
> `persistEdges` 是**整批一个事务**，任何一条边冲突 → 整个事务回滚 → 返回 0，
> 与「本来就是最新的、确实没有新边」**返回值完全一样**。
> 前端按钮只显示 `created`，两种情况无法区分（`LineagePage.tsx:574`）。
> 竞态窗口虽小（单人点按钮），但**批量导入 ontology 变更后连续点两次**就会触发。

> 🔴 **被停用的边永远不会自动复活**：
> `_loadExistingEdges` 加载**全部行**（含 `is_active=false`），身份键里**不含 `is_active`**
> ⇒ 一条被手工停用的边，自动抽取时会被判为「已存在」而跳过。
> 也就是说「停用」= 永久拉黑，自动抽取救不回来，只能手工重新启用。

### 查询：没有服务端图遍历

- 后端只有**列表接口**（`GET /edges`），支持 `sourceLayer` / `targetLayer` / `activeOnly` 三个过滤
  （`data_lineage_service.py:62-79`），**无分页、无深度参数**。
- 「上下游追溯」全部在**前端**算：ECharts `graph` 用 `force` 布局渲染全量边
  （`LineageGraph.tsx:113-160`），没有递归 CTE、没有环检测、没有深度上限。
- 边数增长时**整个 `data_lineage` 表会被拉到浏览器**。

### 可视化：ECharts 力导向图

- 节点 ID 规则：字段级 `object.field`，表级 `object`（`LineageGraph.tsx:44-48`）。
- 节点按层着色（`LAYER_COLORS`，7 色）；边 `is_active=true` 实线 / `false` 虚线；
  `transformation_rule` 作边 label，超过 30 字符截断（`LineageGraph.tsx:81-83`）。
- 布局 `force`，`repulsion: 300`，`edgeLength: 120`，支持 roam / draggable。

> 🔴 **图的节点 ID 不带层、不带 system ⇒ 同名对象跨层会被合并成一个节点**：
> `nodeId(object, field)` 只用对象名（`LineageGraph.tsx:44-46`），
> `SOURCE_SYSTEM/PORDER` 与 `DWD/PORDER` 在图里是同一个节点。
> 但**对象筛选用的 `objectKey(layer, object)` 是带层的**（`lineageFilter.ts:15-18`）
> ⇒ **筛选认为它们是两个候选，图里画成一个点**：筛选与渲染的命名空间不一致。
> 一旦 `source_system` 真的分出 ERP/SRM，同名表也会同样塌陷。

> 🔴 **边的 tooltip 是死代码**：`buildEChartsOption` 把 links 映射成
> `{source, target, lineStyle, label}`，**没有把 `transformationRule` 放进 link 数据**
> （`LineageGraph.tsx:150-156`），而 tooltip 的 formatter 读 `params.data.transformationRule`
> （`LineageGraph.tsx:120`）⇒ 该分支永远取不到值，边悬停只显示空字符串。
> 转换规则实际只能靠边上的 label 文字看。

> ⚠ **层筛选是「两端都要选中」的 AND 语义**：
> `edges.filter(e => selectedLayers.has(e.sourceLayer) && selectedLayers.has(e.targetLayer))`
> （`LineagePage.tsx:106-111`）⇒ **只勾 ODS 一层 ⇒ 一条边都留不下**（每条边必有一端是 SOURCE_SYSTEM 或 KPI）
> ⇒ 用户「只看某一层」会得到空图，且空态文案是「筛选后为空」而不是「请同时选中两端层」。

> ⚠ **两个 Tab 取数不同**：可视化 Tab 用 `listEdges({activeOnly: true})`（`LineagePage.tsx:558`），
> 管理 Tab 用 `listEdges({})`（含已停用边，`LineagePage.tsx:217`）。
> 所以管理 Tab 能看到边、可编辑；可视化 Tab 里看不见同一条边。

### 软删除与历史可追溯

`DELETE` 只置 `is_active=false`（`data_lineage_service.py:198-202`），行保留。
但由于上面说的身份键不含 `is_active`，**已停用的边既不会出现在可视化图里，也不会被自动抽取重建**。

## 架构与数据流

```
[本体]  OntologyJoin ──┐
        OntologyMetric ─┼─→ extractEdges()  ──→ ExtractedEdge[]（内存去重 + 与现有行查重）
        SchemaCache ────┘        │
                                 ├─ _edgesFromJoin      （字段级，层=表名前缀推断）
                                 ├─ _edgesFromMetric    （字段级，目标层 KPI）
                                 └─ _edgesFromSystemToOds（表级 CDC，依赖 schema 缓存）
                                 ↓
                          persistEdges()  整批一个事务
                                 ↓
                          data_lineage（边表，8 元组唯一索引）
                                 ↓  GET /lineage/edges
              ┌──────────────────┴───────────────────┐
              ↓                                      ↓
   管理 Tab（全部边，含停用）              可视化 Tab（activeOnly=true）
              ↓                                      ↓
       表格 CRUD                            前端纯函数筛选
                                       layerFilteredEdges → objectCandidates
                                              → filterEdgesByObjects
                                              → edgesToGraphOption（节点/边/配色/label）
                                              → ECharts graph（force 布局）
```

**没有**服务端图遍历、没有**影响分析** API、没有把血缘喂给 NL2SQL / chat 的通路
（全仓 grep：`lineage` 只出现在 `data_lineage_service.py` / `lineage_extractor.py` /
`data_lineage.py` / `models.py` / `enums.py` / `schemas.py` / `messages_zh.py` /
`formula_parser.py`（仅注释）/ `main.py`（挂载），**没有业务消费方**）。

> ⚠ **读文档时别把两个同名的 "Lineage" 混起来**：
> 本条目的「数据血缘」= 血缘边；采购域文档里的 **Lineage A / Lineage B**
> （`backend/app/domain/procurement_object_catalog.py:18-30`）指的是**两套本体血统**，
> 与血缘边无关。

## 接口契约

| 方法 + 路径 | 鉴权 | 关键行为 |
|---|---|---|
| `GET /api/v1/lineage/edges` | `getCurrentUser` + `mustChangePasswordGuard` / `rateLimitDep` / `getDataAccessScope`（`main.py:708-710`） | 三个过滤：`sourceLayer` / `targetLayer` / `activeOnly`；**无分页**；`activeOnly` 缺省 = 返全部（含停用） |
| `GET /api/v1/lineage/edges/{id}` | 同上 | 404 不存在 |
| `POST /api/v1/lineage/edges` | 同上 | 201；**自指校验**（同层同系统同对象同字段）→ 422；重复边 → 422（`ValidationError`，非 409） |
| `POST /api/v1/lineage/edges/extract` | 同上 | 返回 `{created: N}`；**N=0 既是「没新的」也可能是「整批冲突回滚」** |
| `PUT /api/v1/lineage/edges/{id}` | 同上 | 局部更新（`exclude_unset`）；**无 ACL** |
| `DELETE /api/v1/lineage/edges/{id}` | 同上 | 204；软删 `is_active=false`；**无 ACL** |

**错误码**：404（边不存在）、422（自指 / 重复边）、403（数据源不可见，走通用 guard）。

**幂等**：`POST /extract` 幂等（同 run + 与现有行双重去重）；`POST /edges` 不幂等（重复 → 422）。

**ACL 现状**：整个血缘域**没有任何 owner 校验** —— `DataLineageService` 的
`createEdge` / `updateEdge` / `disableEdge` 签名里**没有 `actor` 参数**，
service 层也不 import `AclService`（对比：数据质量规则走 `assertCanModify`）。
⇒ **任何登录用户都能创建 / 改 / 停用任意血缘边**，包括伪造指向敏感系统的边。

## 规则与约束

**硬约束**

- `uq_data_lineage_edge`：8 列组合唯一索引（**表级边因 NULL 语义实际不生效**）。
- `ck_data_lineage_source_layer` / `ck_data_lineage_target_layer`：层值锁死 7 枚举。
- 自指禁止：同层 + 同系统 + 同对象 + 同字段 ⇒ 422（`data_lineage_service.py:94-116`）。
- `refresh_frequency` 四档，`is_active` 默认 true，`transformation_rule` 为自然语言 Text。
- 表级边 / 字段级边同表共存（`models.py:1978-1979`）。

**开关 / 灰度**

- 本域**没有独立开关**；`extract` 是一次性动作（按钮或脚本）。
- `schema_cache` 不可用时**降级但不阻断**：记 WARN → `session.rollback()` → 返回空表名集
  ⇒ **SYSTEM→ODS 表级边这一整类会被静默跳过**（`lineage_extractor.py:173-178`）。
  rollback 会作废同一事务里已加载的 ORM 对象，所以代码强制**先**加载 schema、**后**加载 classes/joins/metrics
  （`lineage_extractor.py:331-337` 的注释）—— 顺序改了就出 `MissingGreenlet`。

**已知缺口**

1. ⚠ **待核**：血缘是否应与文档 / 聊天 SQL 关联（即真正的「SQL 血缘」）——
   应查 `Harness/changes/feat-lineage-auto-extract/summary.md` 与 `Harness/backlog.md`；
   当前实现**只**从本体推导，聊天里跑过的 SQL 不产生任何边。
2. `source_system` 硬编码 "ERP"，维度无效（见上）。
3. Metric 边的源表未解析 alias，指向可能错误。
4. 停用后不可被自动抽取复活（身份键不含 `is_active`）。
5. `persistEdges` 整批事务，单条冲突 ⇒ 整批回滚且返回值与「无新增」不可区分。
6. 图节点 ID 不带层/系统，与对象筛选的复合键语义不一致。
7. 层筛选 AND 语义导致「只看一层」必然空图。
8. 边的 tooltip 分支永远取不到 `transformationRule`。
9. 无分页、无 ACL、无数据源/组织隔离。
10. `RuleType.TIMELINESS` 评分按设计要由血缘的 `refresh_frequency` 提供输入，
    但 TIMELINESS 的 evaluator 从未实现（见 [[data-quality]]）⇒ 血缘与质量评分目前**没有打通**。

## 相关条目

- [[data-model]] — `data_lineage` 的列级定义与七层模型背景
- [[data-quality]] — 兄弟域；`TIMELINESS` 维度按设计依赖血缘的刷新频率，目前空实现
- [[ontology-discovery]] — 血缘抽取的上游输入（`ontology_join` / `ontology_metric` / `ontology_class.source_table`）
- [[business-domain]] — 采购域分层词表（DWD_/DIM_ 前缀）与血缘层推断的关系
- [[kpi-metric-technical-form]] — `ontology_metric` 的技术形态；metric 血缘边的来源
- [[value-domain-modeling]] — 兄弟域；值域口径与血缘的「字段级」视角互补
- [[data-domain-dictionary]] — 兄弟域；数据域注册表与血缘的层/系统维度都靠表名前缀约定
- [[api-reference]] — 路由前缀与鉴权依赖的统一约定
- [变更 SSOT：feat-data-lineage-model](../changes/feat-data-lineage-model/summary.md) — 表结构 + CRUD + 唯一约束策略
- [变更 SSOT：feat-lineage-auto-extract](../changes/feat-lineage-auto-extract/summary.md) — 三类抽取源与幂等策略
- [变更 SSOT：feat-lineage-visualization](../changes/feat-lineage-visualization/summary.md) — ECharts 图与对象级筛选设计
