---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/ontology.py
  - backend/app/domain/models.py
  - backend/app/domain/enums.py
  - backend/app/domain/graph_allowlist.py
  - backend/app/domain/schemas.py
  - backend/app/services/ontology_service.py
  - backend/app/services/acl_service.py
  - backend/app/services/messages_zh.py
  - backend/app/services/ontology_class_grouping_service.py
  - backend/app/services/nl2sql_schema.py
  - backend/app/infrastructure/neo4j_client.py
  - backend/app/infrastructure/milvus_client.py
  - backend/alembic/versions/0216_ontology_class_responsibility.py
  - frontend/src/pages/OntologyPage.tsx
  - frontend/src/pages/OntologyPropertyAdminPage.tsx
  - frontend/src/App.tsx
  - Harness/wiki/data-model.md
  - Harness/wiki/ontology-discovery.md
  - Harness/wiki/wiki-ontology-link.md
tags: [业务域, 本体治理]
---

# 本体模型（类 / 属性 / 关系 / 继承 / 版本 / 图与向量双写）

> 本体**运行时模型**本身的建模与存储语义：类（Class）、属性（Property）、指标（Metric）、
> JOIN 目录、类级语义关系、继承、有效性（软删除墓碑）、以及 PG → Neo4j / Milvus 的双写与补偿。
> **边界**：本条目讲「本体这个模型长什么样、怎么存、怎么同步」。
> 表结构 SSOT 见 [[data-model]]；AI 自动发现本体见 [[ontology-discovery]]；
> Wiki ↔ 本体链接管理见 [[wiki-ontology-link]]；NL2SQL 如何消费本体见 [[nl2sql-engine]]；
> 三类存储的运维面见 [[platform-storage-layers]]。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/ontology`（`frontend/src/pages/OntologyPage.tsx`，`frontend/src/App.tsx:129`） | `GET /api/v1/ontology/classes` | `ontology_class` | 默认只列活类（`valid_to IS NULL`）；`includeExpired=true` 才含墓碑 |
| 同上 | `GET /api/v1/ontology/classes/grouping` | `ontology_class` | 卡片视图分组：`dimension=type` / `owner`（责任部门+责任人） |
| 同上 | `POST /api/v1/ontology/classes` | `ontology_class` + `id_mapping` | **admin-only**；`object_owner` 由服务端从 actor 部门派生 |
| 同上 | `GET /api/v1/ontology/classes/{className}/versions` | `ontology_class` | 按类名列全部行（含墓碑）；★ 版本管理已移除，实际只有一行 |
| 同上 | `GET/PUT/DELETE /api/v1/ontology/classes/{id}` | `ontology_class` | PUT/DELETE **admin-only**；读**开放**（共享知识资产） |
| 同上 | `POST /api/v1/ontology/classes/{id}/restore` | `ontology_class` | 复活墓碑（owner 部门成员或 admin）；★ **不是**「释放类名」 |
| 同上 | `GET /api/v1/ontology/properties` · `GET /api/v1/ontology/classes/{classId}/properties` | `ontology_property` | 跨类 / 单类属性列表 |
| 同上 | `POST/PUT/DELETE /api/v1/ontology/properties[/{id}]` | `ontology_property` | 属性 CRUD |
| 同上 | `GET/POST/PUT/DELETE /api/v1/ontology/metrics[/{id}]` | `ontology_metric` | 指标 CRUD（技术形态 SSOT，见 [[kpi-metric-technical-form]]） |
| 同上 | `GET/POST/PUT/DELETE /api/v1/ontology/joins[/{id}]` | `ontology_join` | JOIN 目录（NL2SQL 的唯一真源） |
| 同上 | `GET/POST/DELETE /api/v1/ontology/relations[/{id}]` | `ontology_relation` | 类级业务语义关系（三元组去重） |
| 同上 | `POST /api/v1/ontology/relations/backfill` | `ontology_relation` | 从 join 目录反推语义关系 |
| 同上 | `POST /api/v1/ontology/batch/*` · `GET /api/v1/ontology/batch/template` | `ontology_*` | CSV 批量导入 / 模板下载 / 解析 |
| 同上 | `GET /api/v1/ontology/health/joins` | `ontology_join` × `ontology_class` × `ontology_property` | JOIN 健康度报告 |
| 同上 | `GET /api/v1/ontology/search?q=&topK=&type=` | Milvus | 关键词 → embedding → 近邻检索 |
| 同上 | `POST /api/v1/ontology/embeddings/sync` · `/embeddings/sync-missing` | Milvus | 单条 / 批量向量同步（**admin-only**） |
| 同上 | `POST /api/v1/ontology/graph/sync-missing` | Neo4j | 图谱对账（**admin-only**） |
| `/ontology-properties`（`frontend/src/pages/OntologyPropertyAdminPage.tsx`，`frontend/src/App.tsx:215`） | `GET /api/v1/ontology/properties` · `PUT /api/v1/ontology/properties/{id}` | `ontology_property` | 跨类属性总览 + 只编辑 `description` / `allowed_values` |

## 业务逻辑

### 1. ★★ 「版本管理」已被移除——`version` / `valid_from` / `valid_to` 只是兼容列

`OntologyClass`（`backend/app/domain/models.py:265-344`）的 docstring 写得很直白：

> 版本管理（Phase 6，已移除）：updateClass 现为**原地 UPDATE**，主键 id 稳定，
> 不再产生新版本行。version/validFrom/validTo 列保留兼容。

★ 因此：

- `version` 列**恒为 1**（`ontology_service.py:519`：`version=1`）；唯一约束
  `uq_ontology_class_name_version (class_name, version)` 在「一 class_name 一行」的
  现状下**退化为 class_name 唯一**；
- `valid_to` **退化为软删除标记**（墓碑），不是「版本到期时间」；
- `GET /classes/{className}/versions` 端点仍在（`ontology.py:152-163`），
  但**实际只会返回一行**（活类或墓碑），不要按「多版本」理解；
- `listClasses(includeExpired=True)`、`listVersions` 都标注「版本管理移除后兼容保留」
  （`ontology_service.py:587-612`）。

★ **为什么移除**：`updateClass` 原实现是「INSERT 新行 + 克隆属性 + 重映射引用」，
引入 **id 漂移**——Milvus 向量仍指向旧 id、新版本属性因克隆时序成为空壳、
入边引用悬空，最终智能问答持续报「无法生成通过校验的查询计划」且属性视图为空。
原地更新后 id 不变，属性与引用天然保持有效（`ontology_service.py:622-636`）。

### 2. ★ 墓碑占名：软删后 `class_name` **仍然被占用**

`createClass` 的重名校验查的是**任一行**（含墓碑）
（`ontology_service.py:475-498`）：

```python
select(OntologyClass.id, OntologyClass.class_name, OntologyClass.valid_to)
  .where(OntologyClass.class_name == dto.class_name)
  .order_by(valid_to.asc().nullsfirst(), version.desc(), id.asc())
```

排序是**全序**（活类优先 → version DESC → id ASC）⇒ 同名多行时**报错确定**，
且与导入预览的判定口径一致（`import_conflict_resolver._occupantOrderKey`）
⇒ **预览期报出的占用者 id 就是创建时报错的那一行**。

★ 报错分两种文案（`backend/app/services/messages_zh.py:322-336`）：

- 活类占用 ⇒ `MSG_CLASS_NAME_EXISTS`；
- 墓碑占用 ⇒ `MSG_CLASS_NAME_OCCUPIED_BY_TOMBSTONE`（创建路径）
  / `MSG_CLASS_NAME_OCCUPIED_BY_TOMBSTONE_RENAME`（改名路径）。

★ **专用文案的理由**：墓碑行在「本体管理」页默认不可见（`valid_to` 过滤），
只说「已存在」会让用户**既查不到也建不了** ⇒ 死结。文案点名墓碑 id + 删除时间 +
完整处置路径。

★ ★ **处置路径有坑，且必须两步**：

```
恢复（restoreClass） ⇒ 墓碑复活成「活类」⇒ class_name 照样被占！
真正释放类名 ⇒ 恢复后【改名】
```

`restoreClass` 的 docstring 明写：「它**不是**「释放类名」的入口」
（`ontology_service.py:847-851`）。

★ ★ **两步的权限不同**：恢复 = owner 部门成员**或** admin；改名 = **仅管理员**
（`PUT /ontology/classes/{id}` 是 `requireAdmin`）。
非 admin 用户照做会在第二步被 403 挡下 ⇒ 用户从「看不见的死结」变成
「看得见且改不掉的活类」。文案必须同时点明两种权限。

★ **改名校验只在「真改名」时做**（`ontology_service.py:662-690`）：
本体编辑表单**每次都提交 className**（原样回传）⇒ 若不区分「真改名」与「原样回传」，
「活类 X + 同名墓碑 X」这种形态下，用户只想改描述也会被拦，并被告知
「去恢复那个类并改名」——**用户根本没在改名**。

★ 导入预览侧对应有 `ConflictType.CLASS_TOMBSTONED`（`backend/app/domain/schemas.py:1993`），
索引统一建在「活类 ∪ 墓碑」上（`import_conflict_resolver.py:158`）。

### 3. ★★ 继承环检测跑在 **Neo4j** 上，不是 PG；且 `createClass` **不检测**

`updateClass` 里改 `parent_class_id` 时才做环检测（`ontology_service.py:692-720`）：

```python
if neo4j.detectInheritanceCycle(class_uid_row.unified_id, parent_uid_row.unified_id):
    raise ValidationError(MSG_CLASS_INHERIT_CYCLE.format(id=newParentId))
```

`detectInheritanceCycle`（`backend/app/infrastructure/neo4j_client.py:499-515`）
判据是 Cypher 可变长路径：

```cypher
MATCH (candidate:Class {unified_id: $newParentUid})-[:SUBCLASS_OF*]->(ancestor:Class {unified_id: $classUid})
RETURN count(ancestor) > 0 AS hasCycle
```

即「newParent 已是 classUid 的后代」⇒ 再建 `classUid -> newParent` 会闭合成环。
`classUid == newParentUid` 直接视为自环。

★ **三个关键后果**：

1. ★ **`createClass` 不做环检测**——只校验父类存在（`ontology_service.py:500-504`）。
   ⇒ **通过创建接口可以造出继承环**。这是本域最容易被忽略的缺口。
2. ★ **Neo4j 不可用 ⇒ 更新被拒**：`detectInheritanceCycle` 抛异常 ⇒
   `ValidationError(MSG_INHERIT_CHECK_UNAVAILABLE)` ⇒ **fail-closed**
   （`ontology_service.py:716-720`）。本体改不动的原因是图库挂了，不是参数错。
3. ★ **PG 的 `parent_class_id` 是自引用 FK，但没有任何 DB 层环约束**
   ⇒ PG 侧看不出环，只有 Neo4j 说得清。

★ **继承边是「先删后建」**：父类变更时 `reconcileClassSubclassOf`
（`neo4j_client.py:479-496`）先 `DELETE` 该类的**全部** `SUBCLASS_OF` 出边，
再 `MERGE` 新边 ⇒ 父类**单值**语义。取消继承传 `None` ⇒ 只删边。

### 4. ★ `object_owner` 是 **ACL 归属**，不是「责任部门/人」

`backend/app/domain/models.py:287-293` 的注释是本域最容易误读的字段：

> ⚠️ **object_owner 不是「责任部门/人」**：它是 **ACL 归属字段** ——
> 创建时由服务端从 `actor.departments[0]` 派生（DTO 不接受客户端传入），
> 并被 `AclService.assertCanModify` 用作「owner ∈ user.departments ⇒ 可改」的
> 判定依据。**把维护元数据塞进来 = 改一次责任人就改了权限。**

派生点：`ontology_service.py:506` `derivedOwner = actor_departments.split(",")[0]`。
`OntologyClassCreate` **不接受** `object_owner`（DTO 已移除，防越权声明）。

★ **ACL 判定规则**（`backend/app/services/acl_service.py:30-66`）：

- `user.roles` 含 `admin` ⇒ 放行；
- 否则 `entity_owner` 非空 **且** `entity_owner ∈ user.departments` ⇒ 放行；
- `entity_owner` 为空 ⇒ **仅 admin 可改**（避免「无主资源任意改」）。

失败 ⇒ 403，**消息不暴露** owner / entity_code / user.departments（防枚举侧信道），
但服务端日志记了 `label / code / actor / owner_set`。

★ **读是开放的，写才受 ACL 约束**：本体类 / 属性是共享知识资产，
`GET /classes/{id}` 与 `GET /classes` 同口径（`ontology.py:166-182`）。
引入读侧 ACL 会把本体知识改成部门私有，违背既有契约。

### 5. ★ 责任部门 / 责任人用**两个独立新列**（迁移 0216）

`backend/alembic/versions/0216_ontology_class_responsibility.py`：

| 列 | 类型 | 语义 |
|---|---|---|
| `responsible_department` | `VARCHAR(100) NULL` | 组织 **code**（`organizations.code`） |
| `responsible_user` | `VARCHAR(100) NULL` | **用户名**（`users.username`） |

★ 存**稳定标识**，显示名由服务端解析（`organizations.name` / `users.display_name`）。
★ **存量零回填** ⇒ 存量类这两项为空 ⇒ 按「存量未确认数据保持待维护」处理
（空值 / 空白 / 标识解析不到都判为未填）。
★ 纯结构变更、零数据写入、可逆（downgrade 直接删列）。
★ `object_owner` 的列注释在 downgrade 里被还原回 0216 之前的措辞
（迁移 `:76-79`）——因为 `alembic check` 会比对 comment ⇒ 不一致就是一条新 drift。

★ **卡片视图的缺项判定**（`backend/app/services/ontology_class_grouping_service.py`）：
`department` 缺 = 空/空白 **或** 解析不到对应组织；`user` 缺 = 空/空白 **或**
解析不到对应用户。「不能将无权查看的字段误判为缺失」——可见集已按授权裁剪。

★ 该服务**复用写侧同一套 ACL 口径**（`assertCanModify`）⇒ 卡片视图与列表视图
的可见集合必然一致（`ontology.py:111-130`）。

### 6. 类级语义关系 vs JOIN 目录：两张表、两套语义

| | `ontology_join` | `ontology_relation` |
|---|---|---|
| 语义 | **按列配对**的 NL2SQL JOIN 目录 | **类级业务语义**（无列、无 join_key） |
| 关键列 | `source_columns[]` / `target_columns[]`（一一配对）、`join_type`、`relation_type` | `source_class_id` / `target_class_id` / `relation_type` |
| 去重 | `join_key`（列按配对顺序拼接） | `(source, target, relation_type)` 三元组（`uq_ontology_relation_triple`） |
| Neo4j 镜像 | `(:Class)-[:JOIN]->(:Class)` | `(:Class)-[:{TYPE}]->(:Class)` |
| 消费方 | NL2SQL 生成 JOIN 的唯一真源 | 图谱语义边 / 业务链路 |

★ `relation_type` 在 join 上**只标注来源**（`foreign_key` / `business`），不是语义关系类型。

★ **类级关系类型是枚举词表**（`backend/app/domain/enums.py:503-518`
`ClassRelationType`），初值 6 个：`SUPPLIES` / `CONTAINS` / `GENERATES` /
`INSPECTED_BY` / `GENERATED` / `RELATED_TO`。
Neo4j 侧的白名单 `CLASS_RELATION_TYPES` **由该枚举派生**
（`neo4j_client.py:59`）⇒ 新增值自动继承，不会手写漂移；
但**前端必须同步** `SEMANTIC_RELATION_TYPE_OPTIONS` + i18n
（`enums.semanticRelationType.*`）。

★ CQL 的 label / 关系类型**不可参数化** ⇒ 一律走固定映射表 + 白名单
（`_assertClassRelation` / `_assertBusinessRelation` / `_assertBusinessLabel`，
`neo4j_client.py:62-77`）。

★ **新增业务实体类型要三处同改**：本体白名单 + `BUSINESS_RELATION_TYPES`
（`backend/app/domain/graph_allowlist.py:14` 注释明示）。

### 7. ★★ 双写：PG 是 SSOT，Neo4j / Milvus 是 **best-effort 镜像**

`createClass`（`ontology_service.py:551-577`）：

```
session.add(entity) → flush → audit → commit → refresh   ← PG 事务，SSOT
  ↓ IdMappingService.register（同一事务内注册 unified_id ⇒ 原子性）
  ↓ try: neo4j.upsertClassNode + reconcileClassSubclassOf
  │      except: _logNeo4jFailure("节点创建", ...)          ← 只记日志，不回滚
  ↓ await _syncClassEmbeddingBestEffort(entity)            ← Milvus，同样 best-effort
```

★ **PG 提交后，图/向量写失败不会回滚 PG** ⇒ **天然会漂移**。
`updateClass` / `deleteClass` / `restoreClass` 同构（`:740-771` / `:817-825` / `:876-919`）。

★ **删除路径会同步清理图与向量**（`deleteClass`：`neo4j.deleteNode` +
`_deleteMilvusVectorUnderLock`），但清理本身也是 best-effort（失败只 warning）。

★ **补偿手段**（都是 admin-only）：

| 端点 | 服务 | 语义 |
|---|---|---|
| `POST /api/v1/ontology/graph/sync-missing` | `OntologyService.syncMissingGraph`（`ontology_service.py:2302+`） | 以 PG 为真源补齐 Neo4j **缺失**的节点/边；**只补不删陈旧**；单条失败聚合进 `failures` 不中断 |
| `POST /api/v1/ontology/embeddings/sync-missing` | `syncMissingClassEmbeddings` | 为 PG 有而 Milvus 缺失的**未软删**类/属性补向量 |

★ `syncMissingGraph` 还会补 `id_mapping` 缺登记（`:2329-2350`）——
直写 PG 的修补脚本会绕过 `createClass` ⇒ 没有 `unified_id` ⇒ 图里根本没法定位该实体。

★ ★ **对账只补「缺失」，不删「多余」** ⇒ **孤儿向量 / 陈旧图节点不会被自动回收**。
`syncMissingClassEmbeddings` 同理（只补缺失）。
⇒ **删除必须走服务层**（`deleteClass` / `deleteProperty` / `deleteMetric`），
直写 PG 绕过服务 ⇒ 残留向量永久滞留、语义召回命中已删实体。

### 8. ★★ 向量同步的两把锁：防止「已删实体的向量被复活」

`_vectorSyncLock(type, entityId)`（`ontology_service.py:237-278`）——
按 **(事件循环, 类型, 实体 id)** 取键的 `asyncio.Lock`（键里带 loop 是因为
`asyncio.Lock` 在 3.10+ 构造时不绑 loop、但**首次使用**时绑定当时的 loop ⇒
pytest-asyncio 每测试一个新 loop，跨 loop 复用会抛 `RuntimeError`；引用计数归零即删）。

★ **锁内重读**是关键：拿到锁之后**再读一次**行，读到的必然是该实体当时已提交的最新状态
⇒ 后写的那次一定带最新状态 ⇒ 与任务到达顺序无关（`ontology_service.py:255-257`）。

★ **删除路径必须拿同一把锁**（`_deleteMilvusVectorUnderLock`，`:280-305`）：

> 后台同步在锁内读到实体仍存活 → 停在 10-25s 的 embedding 调用 → 删除路径提交并删掉
> Milvus 向量 → 同步任务恢复并 `syncEmbedding`（delete+insert）把**已删实体**的向量写回去
> ⇒ 语义召回永远命中一个不存在的属性/指标；而对账只补缺失、不删多余 ⇒ 孤儿向量长期滞留。

★ **后台任务用不可变快照而不是 ORM 实体**（`_VectorSnapshot`，`:216-235`）：
后台任务要跨一次 10–25s 的 embedding 网络调用 + 一次 10–25s 的 Milvus flush；
把 ORM 实体带出会话 ⇒ ① 会话过期即 `DetachedInstanceError`；
② 会话/连接被长时间占住（连接池 30 条，批量导入时 N 个属性任务会把池打满 ⇒ `pool_timeout`
⇒ **向量静默写不进去**）。快照在会话内取好、会话外使用。

★ **Milvus 是同步 SDK** ⇒ 所有调用 `asyncio.to_thread` 移出事件循环
（否则一次写入阻塞整个 loop）。集合级还有第二把锁
（`milvusWriteLock`，见 [[platform-storage-layers]]）——两把锁的分工：
实体锁防「陈旧覆盖」，集合锁防「flush 配额互抢」。

★ **v1 与 v2 两个集合都在同一把实体锁内删**（`:295-304`）⇒ 否则在途 v2 双写会把
v2 侧的向量写回来（v1 已删、v2 残留）。

### 9. `buildSchemaText`：本体 → LLM schema 文本

`buildSchemaText` 在 `backend/app/services/nl2sql_schema.py`（不在 `ontology_service.py`）。
它把本体类列表渲染成 LLM 可读的 schema 文本（含外键 JOIN 关系、继承层级、
关键口径摘要、值域采样），并维护运行时 JOIN 的唯一真源
（join 目录 → 邻接表 → BFS 路径）。

★ **本体配置字段（别名 / 描述）渲染前必须净化**：转义尖括号 + 折叠全部行分隔符
（`nl2sql_schema.py:42-50`）。不折叠换行会在 schema 文本里开出裸指令行
（本体配置虽是管理员写入，但属外部输入，按同一防御标准处理）。

★ **schema 前缀（数据源用户名）走 `_safeSchemaPrefix` 白名单**（`^[A-Za-z_][A-Za-z0-9_]*$`），
非法值返回 `None` 并告警（不记录原始值，避免配置数据落日志）。

★ **孤岛类的标记文案只说「不可跨表 JOIN」，不说「不可用」**——
孤岛类做单表查询完全合法。

★ **本体是 LLM 渲染 schema 文本的唯一来源**；`schema_cache` 只用于漂移告警 +
跨源过滤（见 [[datasource-local-import]]）。

## 本体管理五 Tab 的表格布局口径（2026-12-21）

用户诉求：① **操作列放到最前**；② 列宽显式化、内容**换行**（换行时左对齐 + 上下居中）；
③ 整个列表**尽可能不出横向滚动条**（除非内容特别长）。

| 口径 | 实现 | 位置 |
|---|---|---|
| 操作列最前 | 五个 Tab 的 `columns[0]` 都是「操作」列（MetricTab 仅 admin 可见） | `frontend/src/components/ontology/*Tab.tsx` |
| 操作列收窄 | 宽 88–96px，按钮用 `<Space size={4} wrap>` **换行**排布（原 ClassTab 宽 230 且横排） | 同上 |
| 换行 + 垂直居中 | 表格挂 `className="cell-wrap"` ⇒ `white-space: normal` + `overflow-wrap: anywhere` + `vertical-align: middle` | `frontend/src/index.css` |
| 不出横向滚动条 | `scroll={{ x: <各列宽合计> }}`（**不是** `max-content`）⇒ 容器够宽时表格铺满容器、不滚；不够宽时仍可横向滚动兜底 | 同上 |
| 长文本不截断 | 去掉 `ellipsis`（与「换行展示」互斥），保留 `Tooltip` 便于查看全文 | 同上 |

⚠️ **两个反直觉点**（改这套时容易踩）：
1. **不能用 `word-break: break-word`**：那会让**中文逐字竖排**（每行一个字）——正是本仓库
   旧实现用 `scroll.x=max-content` 规避的退化形态 ⇒ 用 `overflow-wrap: anywhere` +
   `word-break: normal`（中文按正常规则换行，长英文标识才断词）。
2. **`scroll.x` 不能省**：省掉则 antd 走 auto 布局，列宽被内容带跑（长文本把表撑宽 ⇒
   照样出滚动条）⇒ 必须是**显式合计宽**（ClassTab 按 `includeExpired` 分 1312/1392，
   MetricTab 按 `isAdmin` 分 1468/1372）。

**守卫**：`frontend/src/tests/ontologyTabLayout.test.ts`（21 项，源码级扫描）——
锁定「操作列在第一列 / 挂 cell-wrap / 不用 max-content / 有显式合计宽 / 不用 ellipsis」
五条口径；已验证对改前代码**全红**（5 个 tab 各命中 4–5 条）⇒ 非空转守卫。

## 架构与数据流

```
[前端]
  /ontology             OntologyPage.tsx（Tabs: Class/Property/Metric/Join/语义关系）
  /ontology-properties  OntologyPropertyAdminPage.tsx（跨类属性总览，只编辑 description/allowed_values）
        │
        ▼
[API] backend/app/api/v1/ontology.py
      router prefix="/ontology", 依赖 getCurrentUser
      写类端点额外 requireAdmin；restore 端点用 getCurrentUser（service 内再做 owner ACL）
        │
        ▼
[服务] backend/app/services/ontology_service.py
      createClass / updateClass / deleteClass / restoreClass
      createProperty / createMetric / createJoin / createRelation
      _vectorSyncLock（实体级）+ milvusWriteLock（集合级）
        │
        ├──── PG（SSOT，单事务）───────────────────────────────────────┐
        │     ontology_class / ontology_property / ontology_metric      │
        │     ontology_join / ontology_relation / id_mapping            │
        │     ⇒ commit 成功即本体事实成立                                │
        │                                                                │
        ├──── Neo4j（镜像，best-effort）                                │
        │     upsertClassNode / upsertPropertyNode / upsertMetricNode   │
        │     reconcileClassSubclassOf（先删后建）                       │
        │     linkClassJoin / linkClassRelation / deleteNode             │
        │     detectInheritanceCycle（环检测的唯一实现）                 │
        │                                                                │
        └──── Milvus（镜像，best-effort）                                │
              ontology_class_embeddings / _property_ / _metric_         │
              （+ _v2 治理维度集合，见 [[platform-storage-layers]]）     │
              锁内重读 + 快照 + 集合级写锁                               │
```

★ **写顺序固定为「PG 先，图/向量后」** ⇒ 图/向量永远可能落后于 PG，
补偿靠 admin-only 的两个 `sync-missing` 端点（只补不删）。

## 接口契约

### 鉴权矩阵

| 操作 | 端点依赖 | 额外 service 内守卫 |
|---|---|---|
| 读类 / 属性 / 指标 / join / 关系 | `getCurrentUser` | **无读侧 ACL**（共享知识资产） |
| 创建类 / 更新类 / 删除类 | `requireAdmin` | `assertCanModify`（owner 部门或 admin） |
| 恢复类 | `getCurrentUser` | `assertCanModify` + 状态校验（已活 ⇒ 400 `MSG_CLASS_NOT_EXPIRED`） |
| 向量 / 图对账 | `requireAdmin` | — |
| 语义搜索 | `getCurrentUser` | — |

★ **ACL 用的是端点传入的真实 `CurrentUser`（含 roles）**。此前从 `actor` 字符串
重建 `CurrentUser` 会落入 `DEFAULT_STUB_ROLES`（含 admin）⇒ **ACL 恒通过（越权洞）**
（`ontology_service.py:639-640` 注释）。

### 幂等 / 错误码

| 场景 | 行为 |
|---|---|
| 重复创建同名类 | 400 `ValidationError`（活类 `MSG_CLASS_NAME_EXISTS` / 墓碑 `MSG_CLASS_NAME_OCCUPIED_BY_TOMBSTONE*`） |
| 改名撞名 | 400，同上（`_RENAME` 变体文案） |
| 改已软删的类 | 400 `MSG_ONTOLOGY_CLASS_EXPIRED`（含 `valid_to`） |
| 重复删除已删类 | 400 `MSG_CLASS_ALREADY_EXPIRED` |
| 恢复未删类 | 400 `MSG_CLASS_NOT_EXPIRED` |
| 继承自环 | 400 `MSG_CLASS_INHERIT_SELF` |
| 继承成环 | 400 `MSG_CLASS_INHERIT_CYCLE` |
| **环检测不可用**（Neo4j 挂了） | 400 `MSG_INHERIT_CHECK_UNAVAILABLE`（**fail-closed**，拒绝更新） |
| 父类不存在 | 400 `MSG_PARENT_CLASS_NOT_FOUND` |
| 非 owner 非 admin 改写 | 403（消息不暴露 owner） |
| 批量 CSV | 逐行错误聚合进 `BatchRowError`，不整体失败 |

★ **路径声明顺序有约束**：`GET /classes/grouping` 必须声明在
`GET /classes/{id}` **之前**，否则 `grouping` 会被当成 `{id}` 解析
（FastAPI 按声明顺序匹配，`ontology.py:122-124`）。

★ **CSV 上限 2MB**，分块读取（`ontology.py:84-87`）。

### 审计

所有本体写操作都落审计表：实体类型 `ONTOLOGY_CLASS` / `ONTOLOGY_PROPERTY` 等，
动作 `CREATE` / `UPDATE` / `DELETE` / `RESTORE`，带 `actor` + `actor_departments`
+ before/after 快照（`ontology_service.py:525-533`、`:727-736`、`:802-810`、`:864-872`）。

## 规则与约束

1. **`object_owner` = ACL 归属**；责任信息用 `responsible_department` /
   `responsible_user`（0216）。**两者绝不可混用**。
2. **`object_owner` 由服务端派生**，DTO 不接受客户端传入。
3. **读开放、写受 ACL**：owner 部门成员或 admin；owner 为空 ⇒ 仅 admin。
4. **类名一旦被占用（含墓碑）不可复用**；释放的唯一路径 = 「恢复 → 改名（admin）」。
5. **`version` 恒为 1**；`valid_to` 是软删标记，不是版本有效期。
6. **继承是单值**（`parent_class_id`），图侧先删后建。
7. **环检测只在 `updateClass` 显式改父类时执行，且依赖 Neo4j**；
   图库不可用 ⇒ 拒绝更新。
8. **PG 是唯一 SSOT**；Neo4j / Milvus 是 best-effort 镜像，失败不回滚 PG。
9. **对账只补不删** ⇒ 孤儿向量 / 陈旧图节点必须靠服务层删除来清。
10. **向量写入必须经服务层**（带实体锁 + 集合锁）；绕过的直写会复活已删实体的向量。
11. **恢复不等于释放类名**；恢复（owner/admin）与改名（仅 admin）权限不同。
12. **语义关系类型词表由 `ClassRelationType` 派生**，新增需同步前端 i18n。
13. **`id_mapping` 是图与向量的身份枢纽**：图节点主键是 `unified_id`（形如
    `obj:CLASS:9`，含冒号需 encode），不是 PG 整数 id
    （`backend/app/api/v1/graph.py:63-67`）。

### 已知缺口

- ⚠ ★ **`createClass` 不做继承环检测** ⇒ 可通过创建接口造环。
- ⚠ ★ **PG 侧无环约束** ⇒ 环只在 Neo4j 上可检出；图库空/未初始化时整条继承校验失效
  （会 fail-closed 拒更新，但不是「检测到环」而是「检测不可用」）。
- ⚠ **对账不删陈旧** ⇒ 直写 PG 或历史脏数据造成的孤儿图节点/向量不会自动清理。
- ⚠ **`id_mapping` 可能缺登记**（老类早于该特性）⇒ `updateClass` 的
  `resolveByExternal` 会抛 `RuntimeError`，而它被 best-effort 静默吞掉
  ⇒ Neo4j 属性永远不再同步（`ontology_service.py:876-880` 注释）。
  `restoreClass` 会补注册，但 `updateClass` 不会。
- ⚠ **本体是全局共享的**，不按数据源分区 ⇒ 多数据源场景下同一物理表可能有多份类定义。
- ⚠ `version` / `valid_from` / `valid_to` 三列与「版本管理已移除」的实际语义不符
  ⇒ 新人极易按「多版本」建模。

## 相关条目

- [[data-model]] — 元数据库与本体表的列级 SSOT、迁移历史。
- [[ontology-discovery]] — AI 发现的另一条本体建设路径（发现 → 候选 → 复核 → 发布）。
- [[wiki-ontology-link]] — Wiki 页面 ↔ 本体类的链接管理。
- [[nl2sql-engine]] — 本体 schema 文本的消费方；`buildSchemaText` 的下游。
- [[semantic-release]] — 语义发布与图谱镜像（release 维度的另一套图）。
- [[platform-storage-layers]] — PG / Neo4j / Milvus 的职责切分、集合命名 SSOT、
  flush 配额与 ef 不变量（本条目的双写目标端）。
- [[datasource-local-import]] — 本地导入 = 本模型的**批量写入入口**；
  类名占名 / 墓碑冲突在此触发。
- [[data-permission]] — 表级数据权限；与本体 ACL（`object_owner`）是**两套独立机制**。
- [[kpi-metric-technical-form]] — `ontology_metric` 的技术形态 SSOT。
- [[value-domain-modeling]] — 属性 `allowed_values` / 值域字典建模。
- [[api-reference]] — 全站 API 契约与统一信封。
- [[architecture]] — 分层与发布维度（语义发布 / 图谱镜像）的分层说明。
- [[audit-log-system]] — 本体写操作的审计落点。
- [变更 SSOT：墓碑占名守卫](../changes/2026-11-14-fix-import-tombstone-name-guard/summary.md)
- [变更 SSOT：本体后台向量同步修复](../changes/2026-11-16-fix-ontology-bg-vector-sync/summary.md)
