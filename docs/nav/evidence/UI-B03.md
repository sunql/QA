# UI-B03 · 发布状态与责任契约 · 证据

| 项 | 值 |
|---|---|
| 任务包 | UI-B03（V1.3 NAV UI Harness · B 线 · P0） |
| 角色 | B 线执行者（后端契约 + 前端消费适配） |
| 分支 | `feat/v13-b03`（基于 `origin/main` = `d9f5f8f1b257f1b508ac24a7742914d17555e4f`） |
| 基线 SHA | `d9f5f8f1b257f1b508ac24a7742914d17555e4f`（`feat(ui-v01)`） |
| 提交 SHA | 见文末「提交」小节 |
| 下游接收人 | **C 线**（业务页面与组件：卡片映射 / UI-V08）、**A 线**（i18n 新增键）、控制器 |

---

## 0. 一句话结论

- ✅ **责任归属（责任部门 + 责任人）已落地**：来源真实、批量装配、权限口径不变、前端已消费。
- ⛔ **对象级发布状态 = BLOCKED**：本系统**不存在**业务对象级的权威发布状态来源 ⇒ 按任务书要求**不造字段**，只交排查依据。

---

## 1. 三层对比：数据库 / 接口 / 前端

### 1.1 数据库层

| 表 | 与「对象发布状态」相关的列 | 结论 |
|---|---|---|
| `business_object` | **无任何状态列**。全列：`code / name / header_class_id / graph_label / description / created_by / primary_domain_id` + 时间戳 | ❌ 不是来源 |
| `ontology_class` | `version`（恒为 1，Phase 6 已移除版本管理）、`valid_to`（**软删墓碑**，非发布态）、`object_owner`（**ACL 归属**）、`responsible_department` / `responsible_user`（维护元数据） | ❌ 无发布态；✅ 责任来源 |
| `semantic_release` | `status ∈ {DRAFT, VALIDATED, ACTIVE, ARCHIVED}` + `domain_code`（域/全局作用域） | ❌ **发布级**状态机，非对象级 |
| `semantic_release.manifest_json` | `businessObjects[]` 数组 | ❌ 成员关系**不承载**发布语义（见 §2.2） |
| `semantic_release_check` | `target_type` / `target_key`（逐校验项） | ❌ 发布级校验证据，BO 校验是**发布级聚合**（无逐对象 target_key） |
| `knowledge_draft_change` | `target_kind ∈ {PROPERTY, CLASS, DOCUMENT_RELATION, SEMANTIC_RELATION}` | ❌ **无 `BUSINESS_OBJECT`** 草稿类型 |
| `organizations` / `users` | `code`+`name` / `username`+`display_name` | ✅ 责任标识 → 显示名 |

**迁移排查（`backend/alembic/versions/`，`grep -rl business_object` 命中 10 个）**：
`0038`（建表）、`0039`/`0041`/`0097`/`0164`（仅外键引用）、`0133`（加 `primary_domain_id`）、`0141`（注释）、
`0158`（数据订正）、`0213`（`header_class_id` 改回可空）、`0215`（另建 `business_object_kpi`）。
**没有任何迁移对 `business_object` 执行 `op.add_column(status / publish_status / lifecycle / state / release_id)`。**

### 1.2 接口层

| 端点 | 改前 | 改后 |
|---|---|---|
| `GET /api/v1/business-objects` | `BusinessObjectRead`（无责任、无状态） | **追加 4 个可空责任字段**；**不含**发布状态字段 |
| `GET /api/v1/business-objects/{code}` | 同上 | 同上（无权对象仍 403 且不回传受限元数据） |
| `POST` / `PUT` | 同上 | 同上（写面沿用既有 DTO） |

### 1.3 前端层

| 文件 | 改前 | 改后 |
|---|---|---|
| `frontend/src/types/businessObject.ts` | `BusinessObject` 无责任字段 | 追加 4 个可空责任字段（camelCase） |
| `frontend/src/pages/business-object/businessObjectCardMeta.ts` | 用 `as unknown as Record<string, unknown>` 猜 `responsibility` / `owner` / **`objectOwner`** / `status` / `publishStatus` | 读**真实契约字段**（类型安全）；**移除 `objectOwner` 兜底**（ACL 归属 ≠ 责任人） |
| `frontend/src/pages/business-object/BusinessObjectCardGrid.tsx` | 责任恒显示「待维护」 | **未改动**（卡片归 C 线；责任槽位经适配层自动显示真值） |

---

## 2. 「对象发布」与「本体发布」的区别（任务书 §3.2 硬要求）

### 2.1 结论

- **本体发布 = 语义发布（`semantic_release`）**：一次发布产出**自包含快照**（类 / 属性 / JOIN / 指标 / KPI / 业务对象 / 域全部固化在一份 `manifest_json` 里，`manifest_hash` 固定）。
  状态机是 `DRAFT → VALIDATED → ACTIVE → ARCHIVED`，作用域是 **域（`domain_code`）或全局（NULL）**。
- **对象发布 = 不存在的概念**：业务对象**没有**自己的发布/生效状态。它在语义发布里只是**快照的一个条目**。

### 2.2 为什么「对象在 ACTIVE 快照里」**不能**当发布状态

`compileManifest` 用的是**全表**：

```python
# backend/app/services/semantic_compiler.py:203
businessObjects = (await session.execute(select(BusinessObject))).scalars().all()
```

且 manifest 的 BO 条目 schema **没有 status 字段**（`backend/app/domain/semantic_manifest_schema.py:241-251`
只有 `code / name / headerClassName / primaryDomainCode / attachedDomainCodes / graphLabel / description`）。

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
 code     | primary_domain_id | header_class_id | class_name
----------+-------------------+-----------------+------------------
 SUPPLIER | PROCUREMENT       | 3               | DIM_SUPPLIER
 MATERIAL | PROCUREMENT       | 2               | DIM_IMATERIAL
 ...      |                   |                 |
 ZZ_DEMO_OBJ | PROCUREMENT    | 80              | ZZ_DEMO_CLS
```

- `ZZ_DEMO_OBJ` 在注册表里、**不在**任何 ACTIVE 快照里；
- 反之，PROCUREMENT 的 ACTIVE 快照（id=21）里含 `POL`，而 `POL` **已不在**注册表（对象被删了，快照是历史）。

⇒ 快照成员关系既会「漏」也会「留」，**不是发布状态**。

### 2.3 其它候选一律排除

| 候选 | 为什么不行 |
|---|---|
| `ontology_class.valid_to` | 软删墓碑（`deleteClass` 置 now()），语义是「已删除」，不是「未发布」；且 `compileBusinessObject` 对墓碑头表类直接**报错**（对象身份即头表类） |
| `ontology_class.version` | Phase 6 已移除版本管理，正常情况下每 `class_name` 仅一行、恒为 1 |
| `object_workbench_service` 的 `can_publish` | `can_publish = headerClass is not None` —— **启发式**（「是否关联本体」），正是任务书禁止的推导 |
| `enabled` 布尔（`data_domain.enabled` 等） | 启用标记 ≠ 发布；任务书明令禁止 |
| 「责任是否完整」 | 同上，禁止 |
| `discovery_status_contract.isPublished` | 面向「发现提案」，不是业务对象 |

### 2.4 ⛔ BLOCKED 声明

> **BLOCKED-UI-B03-PUBLISH**：业务对象**没有**对象级发布状态的权威来源。
> 本包**不新增**任何发布状态字段，也**不**用 `enabled` / 关联本体 / 责任完整性 / 快照成员关系推导。
> 解除阻断需要**架构裁决**（二选一）：
> 1. **加权威列**：在 `business_object` 增加 `publish_status`（或引用 `semantic_release.id`），并明确其写入/审批路径与作用域（域级？全局？）；或
> 2. **明确发布粒度**：宣布「发布」只到**域/全局语义发布**这一层，业务对象卡片上的状态改为**域发布状态**（`semantic_release.status` 按 `primary_domain_id` 解析），并接受「同域对象状态相同」这一口径。
>
> 在裁决落地前，卡片状态位保持「待维护」（既有 UI-03 冻结行为），**不伪造**。

---

## 3. 已落地的字段契约（责任归属）

### 3.1 契约表

| Pydantic 字段（snake_case） | JSON 字段（camelCase） | 类型 | 来源 | 权限 | 空值语义 |
|---|---|---|---|---|---|
| `responsible_department` | `responsibleDepartment` | `str \| null` | `ontology_class.responsible_department`（`organizations.code`，**稳定标识**） | 随对象可见范围（`resolveObjectDirectoryScope`） | NULL/空白 ⇒ 未填 |
| `responsible_department_name` | `responsibleDepartmentName` | `str \| null` | `organizations.name`（服务端解析显示名） | 同上 | 标识**解析不到实体** ⇒ NULL（未建立关联 = 未填），标识本身仍原样返回 |
| `responsible_user` | `responsibleUser` | `str \| null` | `ontology_class.responsible_user`（`users.username`） | 同上 | 同 `responsible_department` |
| `responsible_user_name` | `responsibleUserName` | `str \| null` | `users.display_name` | 同上 | 同上 |

**归属链**：`business_object.header_class_id` → `ontology_class`（业务对象的本体身份就是它的头表类，
`graph_label` 必须 = 头表类名）→ 责任维护元数据。口径与本体类卡片视图（V1.2 §3.1
`ontology_class_grouping_service`）**完全一致**。

### 3.2 三条禁止（已用守卫钉住）

1. **不用 `ontology_class.object_owner`** —— 它是 **ACL 归属**（创建时从 `actor.departments[0]` 派生，
   `AclService.assertCanModify` 用它判定「owner ∈ user.departments ⇒ 可改」）。
   把维护元数据塞进去 = 改一次责任人 = 改一次权限。
   守卫：`backend/app/tests/unit/test_business_object_responsibility.py::test_module_never_reads_object_owner`（**AST 静态守卫**，不走正则）。
2. **不推导发布状态** —— 见 §2.4。
3. **不逐条取数（N+1）** —— 见 §5.3。

### 3.3 脱敏响应样例

`GET /api/v1/business-objects`（节选，脱敏：真实生产 `SUPPLIER` 的责任人为 `采购CG004`，
此处以 `<责任人显示名>` 代替）：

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
    "responsibleUserName": "<责任人显示名>"
  },
  {
    "code": "MATERIAL",
    "name": "物料",
    "headerClassId": 2,
    "primaryDomainId": "PROCUREMENT",
    "attachedDomainIds": [],
    "graphLabel": "DIM_IMATERIAL",
    "description": null,
    "createdTime": "2026-11-01T00:00:00Z",
    "updatedTime": "2026-11-01T00:00:00Z",
    "responsibleDepartment": "tc",
    "responsibleDepartmentName": "技术部门",
    "responsibleUser": "nouser",
    "responsibleUserName": "<责任人显示名>"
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
    "responsibleUserName": null
  }
]
```

> 说明：真实生产库里只有 3 个本体类填了责任（`DIM_FACILITY` / `DIM_IMATERIAL` / `DIM_SUPPLIER`），
> 业务对象中只有 `SUPPLIER`（部门 `procurement`、责任人 `CG004`）与 `MATERIAL`（部门 `tc`、责任人 `nouser`）
> 的头表类带责任 ⇒ 其余对象四项皆 null（**空值可辨识**）。
> 生产查询为**只读 SELECT**，未做任何写入。

---

## 4. 逐项验收（预期 / 实际 / 证据 / 结果）

| # | 预期 | 实际 | 证据 | 结果 |
|---|---|---|---|---|
| 1 | 列表与详情都返回真实责任归属（部门 + 责任人，标识 + 显示名） | 一致 | `test_list_and_detail_carry_responsibility` | ✅ PASS |
| 2 | 头表类无责任元数据 ⇒ 四项皆 null（空值可辨识） | 一致 | `test_missing_responsibility_is_all_null` | ✅ PASS |
| 3 | 对象无头表类（`headerClassId=null`）⇒ 四项皆 null | 一致 | `test_object_without_header_class_has_null_responsibility` | ✅ PASS |
| 4 | 标识解析不到实体 ⇒ 标识保留、显示名为空（未建立关联 = 未填） | 一致 | `test_unresolvable_identifiers_keep_code_and_null_name` | ✅ PASS |
| 5 | 不得下发 `object_owner`（ACL 归属）当责任人 | 一致（响应体全文不含 ACL 值） | `test_acl_owner_is_not_exposed_as_responsibility` + AST 守卫 | ✅ PASS |
| 6 | 契约中**不得**出现发布状态字段 | 一致（`status` / `publishStatus` 均不存在） | `test_contract_has_no_publish_status_field` | ✅ PASS（对应 §2.4 BLOCKED） |
| 7 | 不可见对象不得经新增字段泄露受限元数据 | 一致（无权账号列表为空；详情 403 且响应体不含部门/责任人/对象码） | `test_invisible_object_does_not_leak_responsibility` | ✅ PASS |
| 8 | 列表与详情**都**批量装配（禁止逐条取数） | 一致（10 对象 6 条 SQL / 30 对象 6 条 SQL） | `test_query_count_is_constant_across_object_counts`；输出 `[UI-B03] 列表 SQL 数：10 对象=6 / 30 对象=6` | ✅ PASS |
| 9 | 已发布缺责任仍显示「已发布」，责任另示「待维护」（前端语义） | 一致（适配层与卡片已实现并被测；**真实后端暂不下发发布状态**，故线上恒为「待维护」） | `frontend/src/tests/businessObjectResponsibility.test.tsx`「空责任不得覆盖状态」 | ✅ PASS（语义已就绪）/ ⚠️ 见 §2.4 |
| 10 | 未知状态值回退原文（不回落成「已发布」、不吞原文） | 一致 | 同上「未知状态值回退原文」 | ✅ PASS |
| 11 | 「已发布」用真实已发布绿 `#21966A`（优先复用 `--nav-published-color`） | 一致（`BusinessObjectCardGrid.module.css` 已用 `var(--nav-published-color, #21966a)`，UI-V01 提供作用域变量） | 前端测试「已发布用真实已发布绿作用域变量」 | ✅ PASS（沿用既有实现，未硬编码） |
| 12 | **有真实发布样例**才能宣称发布状态已验证 | **没有**：对象级发布状态无来源，无真实发布样例 | §2.1–§2.4 | ⛔ **BLOCKED / 待验** |
| 13 | 改前证据（可复现失败用例） | 一致：移除实现后 5 个接口用例红（`KeyError: 'responsibleDepartment'`） | 见 §5.1 | ✅ PASS |
| 14 | 回归相邻功能 | 一致：后端 65 passed；前端相邻 6 文件 100 passed；`tsc --noEmit` 退出 0 | §5.2–§5.4 | ✅ PASS |

---

## 5. 测试命令与退出码

> 环境：真实 PostgreSQL（`localhost:5434`，库 `qa_metadata_test_b03`）、Neo4j 测试实例
> （`bolt://localhost:7688`，容器 `qa-neo4j-test`）。**未使用** sqlite 内存库、**未**直调 service 绕过 API、
> **未**触碰生产库（5433 只读 SELECT）。

### 5.1 改前证据（RED）

```sh
cd backend
git stash push -- backend/app/domain/schemas.py backend/app/services/business_object_service.py
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_b03'
export TEST_NEO4J_URI='bolt://localhost:7688'
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/integration/test_business_object_responsibility_api.py \
  app/tests/unit/test_business_object_responsibility.py -q
```

**结果**：5 failed, 15 passed —— 失败点 `KeyError: 'responsibleDepartment'`（改前 DTO 无该字段）。
（`git stash pop` 后恢复实现。）

### 5.2 后端：本包新增 + 相邻回归

```sh
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/unit/test_business_object_schemas.py \
  app/tests/unit/test_business_object_service.py \
  app/tests/unit/test_business_object_responsibility.py \
  app/tests/integration/test_business_object_api.py \
  app/tests/integration/test_business_object_responsibility_api.py \
  app/tests/integration/test_business_object_registry.py \
  app/tests/integration/test_ont_01_acceptance.py -q -s
```

**结果**：`65 passed`，**退出码 0**。
关键输出：

```
[UI-B03] 列表 SQL 数：10 对象=6 / 30 对象=6
[ONT-01 T01] 10 objects: returned=10 sql=6 attachedSelects=1
[ONT-01 T01] 30 objects: returned=30 sql=6 attachedSelects=1
```

（ONT-01 的既有 N+1 门禁**未被本包破坏**：10/30 条对象 SQL 数仍相同，附域查询仍恒 1 条。）

> 装配器只取**需要的列**（Core 列查询，不加载 ORM 实体）⇒ 不会顺带触发
> `OntologyClass` 的 ``lazy="selectin"`` 关系加载（parent / children / properties /
> metrics），整页 SQL 数因此从 8 降到 6，且**与对象数无关**。

### 5.3 后端：全量相邻域回归

```sh
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest -k "business_object or navigation" -q
```

**结果**：`118 passed, 17778 deselected`，**退出码 0**。

### 5.4 前端

```sh
cd frontend
npx vitest run src/tests/businessObjectResponsibility.test.tsx
# → Test Files 1 passed (1) / Tests 9 passed (9)

npx vitest run src/tests/ui03BusinessObjectCards.test.tsx src/tests/dataPerspective.test.tsx \
  src/tests/BusinessObjectPage.test.tsx src/tests/businessObjectUsability.test.tsx \
  src/tests/businessObjectApi.test.ts src/tests/ui02BusinessObjectV31.test.tsx
# → Test Files 6 passed (6) / Tests 100 passed (100)

npx vitest run          # 全量
# → Test Files 401 passed (401) / Tests 4174 passed (4174)，退出码 0

npx tsc --noEmit
# → 退出码 0

npm run build
# → 退出码 0（✓ built in 4.20s）
```

### 5.5 数据库

- **无迁移**：本包只扩展 **DTO 契约**，未新增/修改任何 DB 列（`ontology_class.responsible_*`、
  `organizations`、`users` 均为既有列/表）⇒ 无 alembic 变更、无 schema 漂移风险。
- 写操作仅发生在测试库 `qa_metadata_test_b03`（5434）。

### 5.6 全量相邻回归结果

见文末「回归结果补记」。

---

## 6. 变更文件

| 文件 | 类型 | 说明 |
|---|---|---|
| `backend/app/services/business_object_responsibility.py` | 新增 | 责任归属批量装配器（3 条 SQL 上限，与对象数无关） |
| `backend/app/domain/schemas.py` | 改 | `BusinessObjectRead` 追加 4 个可空责任字段（含来源与禁止项的 docstring） |
| `backend/app/services/business_object_service.py` | 改 | `listObjectReads` / `buildRead` 批量装配责任归属 |
| `backend/app/tests/unit/test_business_object_responsibility.py` | 新增 | 装配口径单测 + AST 守卫（禁 `object_owner`） |
| `backend/app/tests/integration/test_business_object_responsibility_api.py` | 新增 | 接口契约测试（正向 / 失败路径 / 权限 / N+1） |
| `frontend/src/types/businessObject.ts` | 改 | `BusinessObject` 追加 4 个可空责任字段 |
| `frontend/src/pages/business-object/businessObjectCardMeta.ts` | 改 | 读真实契约字段；移除 `objectOwner` 兜底；状态位口径注释化 |
| `frontend/src/tests/businessObjectResponsibility.test.tsx` | 新增 | 卡片消费侧契约测试（9 例） |

**未改动**：`frontend/src/i18n/*.ts`（A 线独占）、`frontend/src/pages/business-object/BusinessObjectToolbar.tsx`（C 线在改）、
`frontend/src/pages/business-object/BusinessObjectCardGrid.tsx`（卡片归 C 线）。

---

## 7. 剩余阻断与待办

| 编号 | 内容 | 影响 | 需要谁 |
|---|---|---|---|
| **BLOCKED-UI-B03-PUBLISH** | 业务对象无对象级发布状态的权威来源 ⇒ 契约不含发布状态字段，卡片状态位仍显示「待维护」 | C 线的「已发布绿」在真实数据上**无法点亮** | 架构裁决（加权威列 / 宣布发布粒度到域级） |
| B03-2 | 责任**部门**在卡片上与责任人共用一个「责任人」槽位（`responsibility` = 责任人显示名优先，其次责任部门显示名） | 仅有部门无责任人时，文案落在「责任人」标签下略有歧义 | C 线（卡片映射）+ A 线（新 i18n 键） |
| B03-3 | 生产库仅 3 个本体类填了责任 ⇒ 绝大多数对象仍显示「待维护」 | 真实数据下覆盖率低 | 业务侧补录责任元数据（非本包范围） |
| B03-4 | 「对象发布」与「本体发布」的**产品语义**未在架构层定稿 | 后续「发布」类需求会重复踩坑 | 架构/产品 |

---

## 8. 前端需要的 i18n key（**由控制器 / A 线统一加**，本包未改 `frontend/src/i18n/*.ts`）

| key | 中文 | English | 用途 |
|---|---|---|---|
| `nav05.objectCard.responsibleDepartment` | 责任部门 | Responsible department | 卡片上**独立**展示责任部门（需 C 线改卡片布局配合） |

> 现有可复用键（**无需新增**）：
> `nav05.objectCard.pending`（待维护 / To maintain）、`nav05.objectCard.responsibility`（责任人 / Owner）、
> `nav05.objectCard.status`（状态 / Status）、`ui03.objectStatus.PUBLISHED`（已发布 / Published）等。

---

## 9. 提交

- 分支：`feat/v13-b03`（**未 push、未开 PR、未合并**）
- 基线：`d9f5f8f1b257f1b508ac24a7742914d17555e4f`（`feat(ui-v01)`）
- 代码与测试提交：见下节「补记」（随本证据文件的后续提交补齐 SHA）

commit message 首行：

```
feat(ui-b03): 业务对象责任归属契约落地（发布状态判定 BLOCKED，不造字段）
```

---

## 10. 回归结果补记

- 后端 `-k "business_object or navigation"`：**118 passed / 17778 deselected，退出码 0**。
- 后端本包 + 相邻定向集（§5.2）：**65 passed，退出码 0**。
- 前端全量 `npx vitest run`：**401 文件 / 4174 用例全过，退出码 0**。
- 前端 `npx tsc --noEmit`：**退出码 0**；`npm run build`：**退出码 0**。
- 改前证据（§5.1）：移除实现后 **5 failed / 15 passed**，失败点 `KeyError: 'responsibleDepartment'`。
