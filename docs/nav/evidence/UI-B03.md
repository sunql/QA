# UI-B03 · 发布状态与责任契约 · 证据

| 项 | 值 |
|---|---|
| 任务包 | UI-B03（V1.3 NAV UI Harness · B 线 · P0） |
| 角色 | B 线执行者（后端契约 + 前端消费适配） |
| 分支 | `feat/v13-b03`（基线 `origin/main` = `d9f5f8f1b257f1b508ac24a7742914d17555e4f`） |
| 提交 | 见 §9 |
| 下游接收人 | **C 线**（卡片映射 / UI-V08）、**A 线**（i18n 新增键）、控制器 |

---

## 0. 结论

- ✅ **责任归属**（责任部门 + 责任人）已落地：来源真实、批量装配、权限口径不变、前端已消费。
- ✅ **对象级发布状态**：初版报的 `BLOCKED-UI-B03-PUBLISH` **已解除**（架构裁决采纳**方案 ①**）。
  权威来源 = **对象 → 已发布 release 的指针列**（`business_object.published_release_id`），
  由**发布写路径**写入，读侧从 `semantic_release.status` **派生**（不新造生命周期）。
- ⏳ 剩余边界 3 条（§7.2），均**不阻塞** C 线的「已发布」展示。

---

## 1. 三层对比：数据库 / 接口 / 前端

### 1.1 数据库层

| 表 | 与「对象发布状态」相关的列 | 结论 |
|---|---|---|
| `business_object` | 改前**无任何状态列**；**0234 新增** `published_release_id`（权威发布指针） | ✅ **权威来源** |
| `ontology_class` | `version`（恒 1，Phase 6 已移除版本管理）、`valid_to`（**软删墓碑**，非发布态）、`object_owner`（**ACL 归属**）、`responsible_department` / `responsible_user`（维护元数据） | ❌ 无发布态；✅ 责任来源 |
| `semantic_release` | `status ∈ {DRAFT, VALIDATED, ACTIVE, ARCHIVED}` + `domain_code`（域/全局作用域） | ✅ **状态取值来源**（不是对象级状态） |
| `semantic_release.manifest_json` | `businessObjects[]` 数组 | ❌ 成员关系**不承载**发布语义（§2.2） |
| `semantic_release_check` | `target_type` / `target_key`（逐校验项） | ❌ 发布级校验证据 |
| `knowledge_draft_change` | `target_kind ∈ {PROPERTY, CLASS, DOCUMENT_RELATION, SEMANTIC_RELATION}` | ❌ **无 `BUSINESS_OBJECT`** |
| `organizations` / `users` | `code`+`name` / `username`+`display_name` | ✅ 责任标识 → 显示名 |

**迁移排查（`backend/alembic/versions/`，`grep -rl business_object` 命中 10 个）**：
`0038`（建表）、`0039`/`0041`/`0097`/`0164`（仅外键引用）、`0133`（加 `primary_domain_id`）、
`0141`（注释）、`0158`（数据订正）、`0213`（`header_class_id` 改回可空）、`0215`（另建 `business_object_kpi`）。
改前**没有任何迁移**对 `business_object` 执行 `op.add_column(status / publish_status / lifecycle / state / release_id)`
⇒ 这正是「对象发布状态无来源」的**原始依据**，也是本次加列的直接动因。

### 1.2 接口层

| 端点 | 改前 | 改后 |
|---|---|---|
| `GET /api/v1/business-objects` | `BusinessObjectRead`（无责任、无状态） | 追加 **4 个责任字段** + **3 个发布字段** |
| `GET /api/v1/business-objects/{code}` | 同上 | 同上（无权对象仍 403 且不回传受限元数据） |
| `POST` / `PUT` | 同上 | 同上（写面沿用既有 DTO） |

### 1.3 前端层

| 文件 | 改前 | 改后 |
|---|---|---|
| `frontend/src/types/businessObject.ts` | `BusinessObject` 无责任 / 发布字段 | 追加 4 + 3 个可空字段（camelCase） |
| `frontend/src/pages/business-object/businessObjectCardMeta.ts` | 用 `as unknown as Record<string, unknown>` 猜 `responsibility` / `owner` / **`objectOwner`** / `status` / `publishStatus` | 读**真实契约字段**（类型安全）；**移除 `objectOwner` 兜底**（ACL 归属 ≠ 责任人）；发布状态读 `publishStatus` |
| `frontend/src/pages/business-object/BusinessObjectCardGrid.tsx` | 责任恒显示「待维护」 | **未改动**（卡片归 C 线；责任槽位经适配层自动显示真值，状态位经 `publishStatus` 自动点亮） |

---

## 2. 「对象发布」与「本体发布」的区别

### 2.1 结论

- **本体发布 = 语义发布（`semantic_release`）**：一次发布产出**自包含快照**
  （类 / 属性 / JOIN / 指标 / KPI / 业务对象 / 域全部固化在一份 `manifest_json`，
  `manifest_hash` 固定）。状态机 `DRAFT → VALIDATED → ACTIVE → ARCHIVED`，
  作用域是**域（`domain_code`）或全局（NULL）**。
- **对象发布 = 此前不存在的概念**。业务对象在自己的表里**没有任何发布/生效状态**；
  它在语义发布里只是**快照的一个条目**。

### 2.2 为什么「对象在 ACTIVE 快照里」**不能**当发布状态

`compileManifest` 用的是**全表**：

```python
# backend/app/services/semantic_compiler.py:203
businessObjects = (await session.execute(select(BusinessObject))).scalars().all()
```

且 manifest 的 BO 条目 schema **没有 status 字段**
（`backend/app/domain/semantic_manifest_schema.py:241-251`）。

⇒ 「在快照里」≡「编译那一刻在注册表里」，**与是否发布无关**。

**实机反证（生产库只读 SELECT，5433 `qa_metadata`）**：

```
-- ACTIVE 发布
 id | domain_code | status | manifest 内 businessObjects 数
----+-------------+--------+------------------------------
  1 |             | ACTIVE | 6
  2 | ASSET       | ACTIVE | 7
 21 | PROCUREMENT | ACTIVE | 10

-- 注册表现状（business_object 共 10 行）
 code        | primary_domain_id | header_class_id | class_name
-------------+-------------------+-----------------+----------------
 SUPPLIER    | PROCUREMENT       | 3               | DIM_SUPPLIER
 MATERIAL    | PROCUREMENT       | 2               | DIM_IMMATERIAL
 ZZ_DEMO_OBJ | PROCUREMENT       | 80              | ZZ_DEMO_CLS
```

- `ZZ_DEMO_OBJ` 在注册表里、**不在**任何 ACTIVE 快照里；
- 反之，PROCUREMENT 的 ACTIVE 快照（id=21）里含 `POL`，而 `POL` **已不在**注册表。

⇒ 快照成员关系既会「漏」也会「留」，**不是发布状态** ⇒ 这条推导被**明令禁用**。

### 2.3 其它候选一律排除

| 候选 | 为什么不行 |
|---|---|
| `ontology_class.valid_to` | 软删墓碑（语义是「已删除」），且 `compileBusinessObject` 对墓碑头表类直接**报错** |
| `ontology_class.version` | Phase 6 已移除版本管理，正常每 `class_name` 仅一行、恒为 1 |
| `object_workbench_service.can_publish` | `can_publish = headerClass is not None` —— **启发式**（「是否关联本体」），任务书明令禁止 |
| `enabled` 布尔（`data_domain.enabled` 等） | 启用标记 ≠ 发布 |
| 「责任是否完整」 | 同上 |
| `discovery_status_contract.isPublished` | 面向「发现提案」，不是业务对象 |

---

## 3. 权威发布指针设计（方案 ① · BLOCKED 已解除）

### 3.1 权威来源

> **`business_object.published_release_id` → `semantic_release.status`**

指针由**发布写路径**写入；读侧**只读指针** ⇒ **不在读取时推导 manifest 成员关系**。

### 3.2 列与约束（迁移 0234）

| 项 | 值 |
|---|---|
| 表 | `business_object` |
| 列 | `published_release_id BIGINT NULL` |
| 外键 | `fk_business_object_published_release` → `semantic_release(id)` **ON DELETE RESTRICT** |
| 索引 | `ix_business_object_published_release`（普通索引） |
| 列注释 | `已发布语义发布指针（semantic_release.id；NULL=从未发布）`（ORM 与迁移**逐字一致** ⇒ `alembic check` 无漂移） |
| **不回填** | 存量行恒 NULL = **未知**（照迁移 0219 `semantic_release.base_release_id` 同款口径：「消费侧必须把 NULL 读作 unknown，不得默认通过」）。**不在迁移里按 manifest 成员关系回填** —— 那正是本包禁止的推导 |

形态照 `document_catalog.published_index_run_id`（迁移 0190）先例：可空 BIGINT + 命名 FK（RESTRICT）+ 普通索引。

### 3.3 写入路径（挂在既有发布写路径上，**不新造端点**）

| 触发点 | 位置 | 行为 |
|---|---|---|
| 发布激活 | `SemanticReleaseService.activate`（`semantic_release_service.py:539` 附近） | 状态迁移到 ACTIVE 的**同一事务**内写指针 |
| 回滚（副本式激活） | `semantic_release_support._activateCopy:528` | 指针指向**新副本**（不是复活历史行） |
| 发布归档 | `SemanticReleaseService.archive` | **不写**指针：指针指向的发布状态变成 ARCHIVED ⇒ 读模型自然派生「已归档」 |
| 激活失败（闸门 / 基线漂移 / 影响未知） | `activate` 的失败分支 | **不写**指针（证据先落库再抛错，指针写在闸门之后） |

写入语句（**批量**，无 N+1）：

```sql
UPDATE business_object SET published_release_id = <release.id>
WHERE code IN (<manifest.businessObjects[].code>)
```

- 对象已从注册表删除 ⇒ 该 code 命中 0 行（不报错）；
- 上一版被顶替时，**不在新版 manifest 里**的对象**保留**指向旧版 ⇒ 旧版已 `ARCHIVED`
  ⇒ 派生「已归档」，**不会**被误标成「已发布」。

### 3.4 状态派生映射表（**唯一**；不新造生命周期）

发布状态取值**全部来自既有** `semantic_release.status`；下表是**呈现映射**，
映射到既有卡片语义（`ui03.objectStatus.*` 的 key **同名**，前端零改动即可点亮）。

| `semantic_release.status` | 对外 `publishStatus` | 卡片文案（既有 i18n key） | 语义 |
|---|---|---|---|
| `ACTIVE` | `PUBLISHED` | `ui03.objectStatus.PUBLISHED`（已发布） | 该对象在**当前生效**的发布里 |
| `ARCHIVED` | `ARCHIVED` | `ui03.objectStatus.ARCHIVED`（已归档） | 它所属的发布已被下线/顶替 |
| `VALIDATED` | `PENDING` | `ui03.objectStatus.PENDING`（待维护） | 已校验待激活（指针只在激活时写 ⇒ 实际不可达，保留兜底） |
| `DRAFT` | `DRAFT` | `ui03.objectStatus.DRAFT`（草稿） | 草稿态（同上，兜底） |
| 指针为空 | `null` | 卡片回退 `nav05.objectCard.pending`（待维护） | **未知**（从未发布）——**不回落成「已发布」** |
| 未知字面量 | `null` | 同上 | **未知保持未知**（不吞掉、不回落） |

映射表实现：`backend/app/services/business_object_publish.py::PUBLISH_STATUS_BY_RELEASE_STATUS`
（单测钉住「覆盖 `SemanticReleaseStatus` 全部取值」+「未知字面量 ⇒ None」）。

### 3.5 责任归属契约（沿用初版，未变）

| Pydantic（snake_case） | JSON（camelCase） | 类型 | 来源 | 权限 | 空值语义 |
|---|---|---|---|---|---|
| `responsible_department` | `responsibleDepartment` | `str \| null` | `ontology_class.responsible_department`（`organizations.code`） | 随对象可见范围（`resolveObjectDirectoryScope`） | NULL/空白 ⇒ 未填 |
| `responsible_department_name` | `responsibleDepartmentName` | `str \| null` | `organizations.name` | 同上 | 标识**解析不到实体** ⇒ NULL（标识本身仍原样返回） |
| `responsible_user` | `responsibleUser` | `str \| null` | `ontology_class.responsible_user`（`users.username`） | 同上 | 同上 |
| `responsible_user_name` | `responsibleUserName` | `str \| null` | `users.display_name` | 同上 | 同上 |

**归属链**：`business_object.header_class_id` → `ontology_class`（业务对象的本体身份就是它的头表类）
→ 责任维护元数据。口径与本体类卡片视图（V1.2 §3.1）一致。

**三条禁止**：① 不用 `ontology_class.object_owner`（**ACL 归属**，AST 静态守卫钉住）；
② 不推导发布状态；③ 不逐条取数。

### 3.6 完整字段契约表（DB ↔ Pydantic ↔ JSON）

| DB 列 | Pydantic（snake_case） | JSON（camelCase） | 类型 | 来源 |
|---|---|---|---|---|
| `business_object.published_release_id` | `published_release_id` | `publishedReleaseId` | `int \| null` | 权威发布指针 |
| （派生自 `semantic_release.status`） | `publish_status` | `publishStatus` | `str \| null` | §3.4 映射表 |
| （派生自 `semantic_release.version`） | `published_release_version` | `publishedReleaseVersion` | `str \| null` | 发布版本号（展示用） |
| `ontology_class.responsible_department` | `responsible_department` | `responsibleDepartment` | `str \| null` | 责任部门标识 |
| `organizations.name` | `responsible_department_name` | `responsibleDepartmentName` | `str \| null` | 责任部门显示名 |
| `ontology_class.responsible_user` | `responsible_user` | `responsibleUser` | `str \| null` | 责任人标识 |
| `users.display_name` | `responsible_user_name` | `responsibleUserName` | `str \| null` | 责任人显示名 |

### 3.7 脱敏响应样例

`GET /api/v1/business-objects`（节选；真实生产 `SUPPLIER` 的责任人显示名以 `<责任人显示名>` 代替）：

```json
[
  {
    "code": "SUPPLIER",
    "name": "供应商",
    "headerClassId": 3,
    "primaryDomainId": "PROCUREMENT",
    "attachedDomainIds": [],
    "graphLabel": "DIM_SUPPLIER",
    "description": null,
    "createdTime": "2026-11-01T00:00:00Z",
    "updatedTime": "2026-11-01T00:00:00Z",
    "responsibleDepartment": "procurement",
    "responsibleDepartmentName": "采购部门",
    "responsibleUser": "CG004",
    "responsibleUserName": "<责任人显示名>",
    "publishStatus": "PUBLISHED",
    "publishedReleaseId": 21,
    "publishedReleaseVersion": "2026.11.22-1"
  },
  {
    "code": "PO",
    "name": "采购订单",
    "headerClassId": 19,
    "primaryDomainId": "PROCUREMENT",
    "attachedDomainIds": [],
    "graphLabel": "DWD_PURCHASE_ORDER_DTL",
    "description": null,
    "createdTime": "2026-11-01T00:00:00Z",
    "updatedTime": "2026-11-01T00:00:00Z",
    "responsibleDepartment": null,
    "responsibleDepartmentName": null,
    "responsibleUser": null,
    "responsibleUserName": null,
    "publishStatus": null,
    "publishedReleaseId": null,
    "publishedReleaseVersion": null
  }
]
```

> 上例中的 `publishedReleaseId: 21` 来自**生产库只读 SELECT**（PROCUREMENT 的 ACTIVE 发布 id=21）；
> 真实写入需由发布写路径完成（本包**未**在生产库写入任何数据）。

---

## 4. 逐项验收（预期 / 实际 / 证据 / 结果）

| # | 预期 | 实际 | 证据 | 结果 |
|---|---|---|---|---|
| 1 | 发布指针列存在、可空、带 RESTRICT FK 与索引 | 一致 | `test_0234_adds_pointer_column_with_restrict_fk_and_index` | ✅ PASS |
| 2 | 迁移**可逆**：head → 0233 → head，业务对象行不丢 | 一致（指针值随列一起丢，属派生数据） | `test_0234_round_trip_keeps_business_object_rows` | ✅ PASS |
| 3 | downgrade 后列 / FK / 索引都不复存在 | 一致 | `test_0234_downgrade_removes_column_fk_and_index` | ✅ PASS |
| 4 | FK RESTRICT：对象指着发布时直删发布被拒；先清指针则放行 | 一致 | `test_fk_restrict_blocks_deleting_a_referenced_release` | ✅ PASS |
| 5 | **发布激活 ⇒ 写指针**（不是读时推导） | 一致（`activate` 后 `published_release_id == release.id`） | `test_activation_writes_the_publish_pointer` | ✅ PASS |
| 6 | 详情端点与列表端点的发布信息一致 | 一致 | `test_detail_endpoint_carries_the_same_publish_info` | ✅ PASS |
| 7 | 指针 → `ACTIVE` ⇒ 派生 `PUBLISHED`（已发布） | 一致 | 同 #5（`publishStatus == "PUBLISHED"`） | ✅ PASS |
| 8 | 指针 → `ARCHIVED` ⇒ 派生 `ARCHIVED`（**不会**继续显示已发布） | 一致 | `test_archived_release_derives_archived_not_published` | ✅ PASS |
| 9 | 指针为空 ⇒ **未知**（null），不回落成「已发布」 | 一致 | `test_pointer_absent_is_unknown` | ✅ PASS |
| 10 | 未知发布状态字面量 ⇒ 未知保持未知；且库侧 CHECK 挡住未知状态入库 | 一致（单测 + DB CHECK 负例） | `test_unknown_release_status_stays_unknown`（单测）、`test_database_rejects_unknown_release_status` | ✅ PASS |
| 11 | 状态派生**不新造生命周期**：取值全部来自 `semantic_release.status` | 一致（映射表覆盖全部取值，单测钉住） | `test_mapping_covers_every_release_status` | ✅ PASS |
| 12 | **空责任不得覆盖已发布**：已发布但无责任 ⇒ 状态仍是已发布 | 一致（后端 + 前端各一例） | `test_publish_info_does_not_affect_responsibility`；前端「空责任不得覆盖状态」 | ✅ PASS |
| 13 | 列表与详情**都**批量装配（禁止逐条取数） | 一致（10/30 对象 SQL 数相同） | `test_query_count_is_constant_across_object_counts`；输出 `[UI-B03 发布指针] 列表 SQL 数：10 对象=4 / 30 对象=4` | ✅ PASS |
| 14 | 不可见对象不得经新字段泄露受限元数据 | 一致（列表为空；详情 403 且响应体不含发布版本 / 对象码 / 发布 id） | `test_invisible_object_does_not_leak_publish_info` | ✅ PASS |
| 15 | 列表与详情都返回真实责任归属 | 一致 | `test_list_and_detail_carry_responsibility` | ✅ PASS |
| 16 | 责任缺失 / 标识解析不到实体 ⇒ 显示「待维护」，不显示成别的名字 | 一致 | `test_missing_responsibility_is_all_null`、`test_unresolvable_identifiers_keep_code_and_null_name` | ✅ PASS |
| 17 | 不得下发 `object_owner`（ACL 归属）当责任人 | 一致（响应体全文不含 ACL 值 + AST 守卫） | `test_acl_owner_is_not_exposed_as_responsibility`、`test_module_never_reads_object_owner` | ✅ PASS |
| 18 | 「已发布」用真实已发布绿 `#21966A`（复用 `--nav-published-color`，不硬编码） | 一致（既有 CSS 已用 `var(--nav-published-color, #21966a)`；PUBLISHED ⇒ antd `success` 标签） | 前端「已发布用真实已发布绿作用域变量」+「PUBLISHED ⇒ success 绿标签」 | ✅ PASS |
| 19 | 未知状态值回退原文（不回落成「已发布」、不吞原文） | 一致 | 前端「未知状态值回退原文」 | ✅ PASS |
| 20 | 存量行指针恒 NULL（**不回填**，不从 manifest 成员关系推导） | 一致 | §3.2 + `test_pointer_absent_is_unknown` | ✅ PASS |
| 21 | 改前证据（可复现失败用例） | 一致（见 §5.1） | §5.1 | ✅ PASS |
| 22 | 回归相邻功能 | 一致（见 §5.2–§5.6） | §5.2–§5.6 | ✅ PASS |

---

## 5. 测试命令与退出码

> 环境：真实 PostgreSQL（`localhost:5434`，库 `qa_metadata_test_b03`）、Neo4j 测试实例
> （`bolt://localhost:7688`，容器 `qa-neo4j-test`）。**未使用** sqlite 内存库、**未**直调 service 绕过 API、
> **未**触碰生产库（5433 只读 SELECT）。

### 5.1 改前证据（RED）

初版（责任归属）改前：移除实现后 **5 failed / 15 passed**，失败点 `KeyError: 'responsibleDepartment'`。

发布指针改前（本次追加）：`business_object` 无 `published_release_id` 列 ⇒
迁移 0234 的 upgrade/downgrade/upgrade 与「激活写指针」用例全部无法通过（列不存在 / 属性不存在）。

### 5.2 本包新增测试

```sh
cd backend
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_b03'
export TEST_NEO4J_URI='bolt://localhost:7688'
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/unit/test_business_object_publish.py \
  app/tests/unit/test_business_object_responsibility.py \
  app/tests/integration/test_business_object_publish_api.py \
  app/tests/integration/test_business_object_responsibility_api.py \
  app/tests/integration/test_business_object_published_release_migration.py -q -s
```

**结果**：`52 passed`，**退出码 0**。
关键输出：

```
[UI-B03] 列表 SQL 数：10 对象=6 / 30 对象=6
[UI-B03 发布指针] 列表 SQL 数：10 对象=4 / 30 对象=4
```

### 5.3 迁移区间与可逆性（真实 PG 5434）

```sh
export DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_b03'
.venv/bin/python -m alembic heads          # → 0233 (head)（改前）
.venv/bin/python -m alembic upgrade head   # → Running upgrade 0233 -> 0234
.venv/bin/python -m alembic check          # → 我的列不在漂移清单里（其余为存量漂移）
```

round-trip 由集成测试真跑：`test_0234_downgrade_removes_column_fk_and_index` 与
`test_0234_round_trip_keeps_business_object_rows` 都执行
`alembic downgrade 0233` → `alembic upgrade head`（并用 `finally` 保证复原到 head）。

**迁移区间**：`0233 → 0234`（`down_revision = "0233"`，`0233` 是改前 head）。
**可逆性**：`downgrade()` 先摘索引、再摘 FK、最后摘列；业务对象行不丢，指针值随列丢失（派生数据，下次发布激活重写）。

### 5.4 后端相邻回归

```sh
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest \
  -k "business_object or navigation or semantic_release" -q
```

**结果**：`544 passed, 17384 deselected`，**退出码 0**。

> 注：本轮曾因 **Docker 守护进程重启**（`qa-pg-a1` / `qa-neo4j-test` 退出 255）
> 导致 317 个 setup error（`Connect call failed ('127.0.0.1', 5434)`）——
> **基础设施事件，与本包改动无关**；重启两个测试容器后复跑全绿。

### 5.5 前端

```sh
cd frontend
npx vitest run src/tests/businessObjectResponsibility.test.tsx
# → Test Files 1 passed (1) / Tests 13 passed (13)

npx vitest run src/tests/ui03BusinessObjectCards.test.tsx src/tests/dataPerspective.test.tsx \
  src/tests/BusinessObjectPage.test.tsx src/tests/businessObjectUsability.test.tsx \
  src/tests/businessObjectApi.test.ts src/tests/ui02BusinessObjectV31.test.tsx \
  src/tests/businessObjectResponsibility.test.tsx
# → Test Files 7 passed (7) / Tests 113 passed (113)

npx vitest run          # 全量
# → Test Files 401 passed (401) / Tests 4178 passed (4178)

npx tsc --noEmit        # → 退出码 0
npm run build           # → 退出码 0
```

### 5.6 回归结果补记

| 检查 | 结果 | 退出码 |
|---|---|---|
| 后端：本包新增 5 个测试文件 | `52 passed` | 0 |
| 后端：`-k "business_object or navigation or semantic_release"` | `544 passed, 17384 deselected` | 0 |
| 前端：本包新增/相邻 7 个测试文件 | `113 passed` | 0 |
| 前端：全量 `npx vitest run` | `401 files / 4178 tests passed` | 0 |
| 前端：`npx tsc --noEmit` | 无错误 | 0 |
| 前端：`npm run build` | `✓ built in 4.08s` | 0 |
| 迁移：`alembic upgrade head`（0233 → 0234） | 成功 | 0 |
| 迁移：`alembic downgrade 0233` → `upgrade head`（round-trip） | 成功（业务对象行不丢） | 0 |
| 迁移：`alembic check` | **本包新增列不在漂移清单里**（其余为存量漂移：`ops_feedback_*` / `procurement_chase_*` / 存量注释差异） | — |

---

## 6. 变更文件

| 文件 | 类型 | 说明 |
|---|---|---|
| `backend/alembic/versions/0234_business_object_published_release.py` | 新增 | 发布指针列 + RESTRICT FK + 索引（含 downgrade） |
| `backend/app/domain/models.py` | 改 | `BusinessObject.published_release_id` + 索引（注释与迁移逐字一致） |
| `backend/app/services/business_object_publish.py` | 新增 | 状态派生映射表 + 指针写入（发布写路径）+ 批量读模型 |
| `backend/app/services/semantic_release_service.py` | 改 | `activate` 成功路径写指针（同事务） |
| `backend/app/services/semantic_release_support.py` | 改 | `_activateCopy`（回滚副本激活）写指针 |
| `backend/app/domain/schemas.py` | 改 | `BusinessObjectRead` 追加 4 个责任字段 + 3 个发布字段 |
| `backend/app/services/business_object_service.py` | 改 | `listObjectReads` / `buildRead` 批量装配责任 + 发布信息 |
| `backend/app/tests/unit/test_business_object_publish.py` | 新增 | 映射表 + manifest 提取单测（19 例） |
| `backend/app/tests/unit/test_business_object_responsibility.py` | 改 | 适配器重构后同步 + AST 守卫（12 例） |
| `backend/app/tests/integration/test_business_object_publish_api.py` | 新增 | 写路径 / 派生 / 权限 / N+1（9 例） |
| `backend/app/tests/integration/test_business_object_responsibility_api.py` | 改 | 契约断言随发布字段落地更新（8 例） |
| `backend/app/tests/integration/test_business_object_published_release_migration.py` | 新增 | 迁移 round-trip + FK RESTRICT（4 例） |
| `frontend/src/types/businessObject.ts` | 改 | `BusinessObject` 追加 4 + 3 个字段 |
| `frontend/src/pages/business-object/businessObjectCardMeta.ts` | 改 | 读真实契约字段；移除 `objectOwner` 兜底；消费 `publishStatus` |
| `frontend/src/tests/businessObjectResponsibility.test.tsx` | 改 | 增发布状态用例（13 例） |

**未改动**：`frontend/src/i18n/*.ts`（A 线独占）、`frontend/src/pages/business-object/BusinessObjectToolbar.tsx`（C 线在改）、
`frontend/src/pages/business-object/BusinessObjectCardGrid.tsx`（卡片归 C 线）。

---

## 7. 剩余阻断与待办

### 7.1 已解除

| 编号 | 内容 | 状态 |
|---|---|---|
| ~~BLOCKED-UI-B03-PUBLISH~~ | 对象级发布状态无权威来源 | ✅ **已解除**（架构裁决方案 ① ⇒ 指针列 + 发布写路径 + 派生） |

### 7.2 剩余边界（**不阻塞** C 线的「已发布」展示）

| 编号 | 内容 | 影响 | 建议 |
|---|---|---|---|
| B03-5 | **跨作用域重叠**：同一对象可能同时出现在**全局发布**与**域发布**里；单指针只能记「最近激活」的那一个。若它随后被归档，对象会显示「已归档」，即便它同时在另一个仍生效的发布里 | 域级发布是**未来形态**（`semantic_release` 文档串：「NULL = 全企业快照（首期唯一形态），非空 = 未来按域发布」），首期只有全局发布 ⇒ 当前**不会**触发 | 若将来启用域级发布：指针改为「对象 × 发布」多行表 + 读模型按「任一 ACTIVE 发布」优先 |
| B03-6 | **存量行指针恒 NULL**（不回填）⇒ 存量对象显示「待维护」直到下一次发布激活 | 真实数据下卡片状态位短期仍多为「待维护」 | 如需立即生效，可执行一次**显式批准**的一次性回填（按当前 ACTIVE 发布），属独立操作，本包未做 |
| B03-7 | 责任**部门**与责任人共用卡片的一个「责任人」槽位（`responsibility` = 责任人显示名优先，其次责任部门显示名） | 仅有部门无责任人时，文案落在「责任人」标签下略有歧义 | C 线（卡片布局）+ A 线（新 i18n 键，见 §8） |
| B03-8 | 生产库仅 3 个本体类填了责任 ⇒ 绝大多数对象仍显示「待维护」 | 真实数据下覆盖率低 | 业务侧补录责任元数据（非本包范围） |

---

## 8. 前端需要的 i18n key（**由控制器 / A 线统一加**，本包未改 `frontend/src/i18n/*.ts`）

| key | 中文 | English | 用途 | 状态 |
|---|---|---|---|---|
| `nav05.objectCard.responsibleDepartment` | 责任部门 | Responsible department | 卡片上**独立**展示责任部门 | ✅ 已由控制器在 `217167d4` 补上 |
| `ui03.objectStatus.ARCHIVED` | 已归档 | Archived | 指针指向的发布已归档 | ✅ **既有键**，无需新增 |
| `ui03.objectStatus.DRAFT` | 草稿 | Draft | 兜底映射 | ✅ 既有键 |
| `ui03.objectStatus.PENDING` | 待维护 | Pending maintenance | 兜底映射 | ✅ 既有键 |
| `ui03.objectStatus.PUBLISHED` | 已发布 | Published | `ACTIVE` ⇒ 已发布 | ✅ 既有键 |

> **本包未新增任何 i18n key**（发布状态全部复用既有 `ui03.objectStatus.*`）。
> 若 C 线要把责任部门与责任人**分行**展示，用已补好的 `nav05.objectCard.responsibleDepartment` 即可。

---

## 9. 提交

- 分支：`feat/v13-b03`（**未 push、未开 PR、未合并**）
- 基线：`d9f5f8f1b257f1b508ac24a7742914d17555e4f`（`feat(ui-v01)`）

| 提交 | 内容 |
|---|---|
| `f250ce6a` | 责任归属契约落地（初版；发布状态当时报 BLOCKED） |
| `2e4525ac` | 证据补记提交 SHA |
| `217167d4` | 控制器补 i18n key（`nav05.objectCard.responsibleDepartment`） |
| `07d81eb7` | **发布状态权威指针落地（迁移 0234）—— 解除 BLOCKED-UI-B03-PUBLISH** |

commit message 首行：

```
feat(ui-b03): 发布状态权威指针落地（迁移 0234）——解除 BLOCKED-UI-B03-PUBLISH
```

---

## 10. 回归结果补记

- 后端本包新增 5 个测试文件：**52 passed，退出码 0**。
- 后端相邻域 `-k "business_object or navigation or semantic_release"`：**544 passed / 17384 deselected，退出码 0**。
- 前端本包 + 相邻 7 个测试文件：**113 passed，退出码 0**。
- 前端全量 `npx vitest run`：**401 文件 / 4178 用例全过，退出码 0**。
- 前端 `npx tsc --noEmit`：**退出码 0**；`npm run build`：**退出码 0**。
- 迁移：`0233 → 0234` upgrade 成功；`downgrade 0233 → upgrade head` round-trip 成功且业务对象行不丢；
  `alembic check` 显示本包新增列**无漂移**。
- 已知基础设施事件（与本包无关）：回归中途 Docker 守护进程重启导致
  `qa-pg-a1` / `qa-neo4j-test` 退出 255、317 个 setup error；
  重启容器后复跑全绿（已在 §5.4 记录）。
