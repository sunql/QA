# B01 · 设计（回归方案 + 缺陷最小修复设计）

- **任务包**：B01｜业务对象发布与责任信息回归（V1.0 收口 · B 线 · W0）
- **基线**：`d3d6731a`（见 `baseline.md`）
- **状态**：in-review（本包**不改**既有发布实现；新增的只有回归测试与证据）

---

## 1. 范围与边界（先把「不做什么」写死）

| 不做 | 理由 |
|---|---|
| 不新建状态字段 / API / 迁移 | #370 已完成实现；任务书 §1 明确禁止 |
| 不改发布语义（状态映射表、写入时机、归档不写指针） | 任务书 §2.3：擅自更改发布语义 ⇒ 需先提交最小修复设计 |
| 不新增迁移（含「域指针」列） | 任务书 §2.3 + §3 |
| 不补历史指针（存量行） | 任务书 §2.2：无授权不补历史指针 ⇒ 登记为数据治理项 |
| 不写 5433、不复用他人专用库 | 派单硬约束 |
| 不动 i18n 文件 | 控制器独占；本包**不新增**任何文案需求（见 §6） |

**本包产出**：① 隔离真实 PG 上的迁移与语义回归证据；② 状态矩阵 / 责任字段矩阵；
③ 查询数实测；④ 1 个**已确认的错误投影**（§4）+ 最小修复设计（§4.2）；
⑤ 给 C01 的稳定契约（§5）；⑥ 六项交付物（baseline/design/tasks/verification/rollback/summary）。

---

## 2. 回归策略：四条路径

任务书 §2.1 要求验证 **升级 / 发布激活 / 回滚复制 / 批量读取** 四条路径。

| 路径 | 验证方式 | 用例 |
|---|---|---|
| **升级** | 隔离库 `alembic downgrade 0233` → `upgrade head`（真实 alembic 子进程）；核对列 / FK(RESTRICT) / 索引 / 行数 / 指针回填 | `TestB01Migration::*` |
| **发布激活** | 草稿 → 校验 → **激活走 HTTP**（`POST /api/v1/semantic/releases/{id}/activate`）；读侧走 HTTP（`GET /api/v1/business-objects`） | `TestB01PublishStatusMatrix::*` |
| **回滚复制** | 归档 → **回滚走 HTTP**（`POST .../rollback`）⇒ 指针指向**新副本**、历史行不复活 | `test_rollback_copy_repoints_to_the_copy` |
| **批量读取** | 监听 `before_cursor_execute` 统计**读 `semantic_release` 的 SELECT 次数**（对象数 6 vs 24） | `test_publish_pointer_batch_read_is_at_most_one_query` |

**造数 vs 断言的分工**（重要，避免"用 service 冒充真实验收"）：

| 层 | 手段 | 说明 |
|---|---|---|
| 造数（写库） | `semanticReleaseService.createDraftFromManifest` | 发布 API **没有 manifest 入参**（它只编译活库治理表）⇒ 受控 manifest 只能在 service 侧造。**这是造数，不是断言**。 |
| 造数（对象/类/组织/用户） | ORM 直写 + `businessObjectRegistry.reloadOne` | 同 #370 既有集成测试口径 |
| **状态迁移（validate/activate/archive/rollback）** | **HTTP API** | 走路由 + 中间件 + 鉴权 + service 全链路 |
| **全部断言** | **HTTP API 响应体 + 真实 PG 查询** | 无一条断言靠 service 返回值 |

> 集成测试用 `client` fixture 的**本文件局部覆盖**打开 `ENABLE_SEMANTIC_RELEASE=true`
> （默认关闭 ⇒ 发布路由**不注册**），做法照抄既有 `app/tests/integration/test_semantic_release_api.py`。

---

## 3. 预期矩阵（回归判据）

### 3.1 发布状态矩阵

| 场景 | 指针 | 指向发布状态 | 预期 `publishStatus` | 预期其余字段 |
|---|---|---|---|---|
| 无指针（存量 / 从未发布） | NULL | — | `null`（**未知**，不回落成「已发布」） | `publishedReleaseId=null`、`publishedReleaseVersion=null` |
| 激活成功 | = release.id | ACTIVE | `PUBLISHED` | `publishedReleaseId=release.id`、`publishedReleaseVersion=release.version` |
| 发布被归档 | 保留 | ARCHIVED | `ARCHIVED`（**不会**继续显示「已发布」） | 指针仍在（归档不丢证据） |
| 指针指向 VALIDATED | = release.id | VALIDATED | `PENDING` | — |
| 指针指向 DRAFT | = release.id | DRAFT | `DRAFT` | — |
| **回滚（副本式）** | = **新副本 id** | ACTIVE | `PUBLISHED` | 历史行仍 ARCHIVED（**不复活**） |
| **先后归档**（新版不再覆盖） | 保留旧指针 | ARCHIVED | `ARCHIVED` | 指针 = 旧发布 id |
| **域/全局交叠** | 后写者赢 | ACTIVE | `PUBLISHED` | **归档后为 `ARCHIVED`（错误投影，见 §4）** |
| **存量行**（迁移前已发布、迁移未回填） | NULL | — | `null`（**不得**从 manifest 成员关系或「域已启用」推断） | — |

### 3.2 责任字段矩阵

| 场景 | `responsibleDepartment` | `responsibleDepartmentName` | `responsibleUser` | `responsibleUserName` |
|---|---|---|---|---|
| 部门 + 责任人都填 | 标识 | 显示名 | 标识 | 显示名 |
| **只填部门** | 标识 | 显示名 | `null` | `null`（**不得编造责任人**） |
| **只填责任人** | `null` | `null` | 标识 | 显示名 |
| 部门标识查不到组织 | **标识保留** | `null` | — | — |
| 责任人标识查不到用户 | — | — | **标识保留** | `null`（**禁止伪造人名**） |
| 头表类缺失 | `null` | `null` | `null` | `null` |
| 只填 `object_owner`（ACL 归属） | `null` | `null` | `null` | `null`（**ACL 归属 ≠ 责任人**，且不得下发） |

---

## 4. 已确认的缺陷（D-B01-01）

### 4.1 现象（实测）

对象 X 同时被**全局发布** G（`domain_code = NULL`）与**域发布** D（`domain_code = 'PROCUREMENT'`）覆盖：

1. G 激活 ⇒ `writePublishPointers` 把 `X.published_release_id = G.id`；G → ACTIVE。
2. D 激活 ⇒ 指针被覆盖为 `D.id`。
   **G 仍 ACTIVE** —— `_lockActivesInScope`（`app/services/semantic_release_support.py:305`）按
   `domain_code` 过滤，**全局与按域互不归档**。
3. D 归档 ⇒ `X.published_release_id` 指向的发布变 `ARCHIVED` ⇒ 读模型派生 **`ARCHIVED`**。
4. 但 **G 仍 ACTIVE 且覆盖 X** ⇒ 按映射表语义（`ACTIVE` = 「该对象在**当前生效**的发布里」）
   X 应为 **`PUBLISHED`**。

⇒ **错误投影**：卡片显示「已归档」，实际仍有生效发布覆盖该对象。

**根因**：`business_object.published_release_id` 是**单列**，装不下「一个对象被多个作用域的
发布同时覆盖」；写指针是「**后激活者赢**」，归档**不重定向**指针。

### 4.2 候选修复（≥ 2 方案 + 取舍）

| 方案 | 做法 | 新增迁移 | 改发布语义 | 违「不得从 manifest 推导」 | 结论 |
|---|---|---|---|---|---|
| **A** | 读侧在「指针所指发布非 ACTIVE」时回退查「是否仍有覆盖该对象的 ACTIVE 发布」 | 否 | 否（只改读侧） | **是**（必须读 manifest 成员关系；manifest ~1MB/条） | **否决** |
| **B1** | 加关系表 `business_object_release_publication(object_code, release_id)`；读侧按「存在 ACTIVE 覆盖 ⇒ PUBLISHED」 | **是**（加表） | 否 | 否 | 可行但改动面大 |
| **B2** | `business_object` **加 1 列** `published_domain_release_id`（域指针），保留 `published_release_id`（全局指针）；写路径按 `domain_code` 分别写；读侧「任一指针指向 ACTIVE ⇒ PUBLISHED」 | **是**（加 1 列） | 否 | 否 | **推荐**（改动最小） |
| **C** | 归档发布时把指向它的对象**重定向**到其它仍 ACTIVE 的覆盖发布 | 否 | **是**（归档写指针，与现行「归档不写指针」相反） | 否（但需要「谁覆盖它」= 读 manifest） | **否决**（语义变更 + 歧义） |
| **D** | 接受当前行为，显式登记为**已知限制** + 发布编排约束 + 提交 B2 设计待授权 | 否 | 否 | 否 | **本包采用** |

**取舍说明**：A/C 都要在**读侧或归档时**按 manifest 成员关系判断「谁覆盖它」，
而这正是本包（及 `UI-B03.md` §2.2）**明令禁用**的推导；B1/B2 正确但都**需要新增迁移**，
超出 B01 边界（任务书 §2.3「不得擅自……新增迁移」）。

**B2 最小修复设计（待授权，本包不实施）**：

| 触碰点 | 改动 | 可回退性 |
|---|---|---|
| `backend/alembic/versions/0235_*.py` | 新增 `business_object.published_domain_release_id BIGINT NULL` + FK→`semantic_release(id)` RESTRICT + 索引；**纯增量、不回填** | 独立迁移，`downgrade` 即回退 |
| `app/services/business_object_publish.py::writePublishPointers` | 按 `release.domain_code` 分流：全局 ⇒ 写 `published_release_id`；按域 ⇒ 写 `published_domain_release_id`（**同一对象两列可同时有值**） | 纯函数式分支，可回退 |
| `app/services/business_object_publish.py::resolvePublishInfos` | 一次 `SELECT ... WHERE id IN (全局指针 ∪ 域指针)`（**仍 ≤ 1 条 SQL**）；状态判定：任一指针指向 ACTIVE ⇒ `PUBLISHED`；否则取"最具体"的那条（域 > 全局）派生 `ARCHIVED`/`PENDING`/`DRAFT` | 单函数替换，可回退 |
| `app/domain/schemas.py::BusinessObjectRead` | 新增 `published_domain_release_id`（如需下发） | DTO 追加，可回退 |
| 回退 | `alembic downgrade 0234` + 回滚上述三处 | — |

**编排约束（不需改代码即可生效，先行止血）**：**同一个业务对象不得同时被域发布与全局发布覆盖**；
若必须同时覆盖，约定「**域发布优先**」并在发布评审里显式记录。

### 4.3 数据治理项（B03-6 历史缺失）

| 项 | 内容 |
|---|---|
| 现象 | 迁移 0234 **不回填** ⇒ 迁移前已发布的对象指针恒 NULL ⇒ 卡片显示「待维护」，而实际可能已发布 |
| 为什么刻意 | 从 manifest 成员关系回填 = 本包禁止的推导（既会漏也会留） |
| 本包处置 | **不补**（无授权不补历史指针）⇒ 登记为**数据治理项** |
| 建议动作（需授权） | 由**有授权的角色**对存量对象做一次**显式**指针补录：按「当前生效发布 + 人工确认」写指针；**不得**用 manifest 成员关系自动回填 |
| 责任人 | 控制器 / D 线（D01 隔离环境与授权）+ 业务负责人 |
| 状态 | **BLOCKED**（缺授权与目标环境确认，见 `blockers.md`） |

---

## 5. 给 C01 的稳定契约（字段 / 缺失语义 / 权限口径）

> C01 =「业务对象卡片列表与字段契约收口」。以下为**已实测**的稳定契约，可直接消费。

### 5.1 字段契约（`BusinessObjectRead`，JSON 为 camelCase）

| JSON 字段 | 类型 | 来源 | 空值语义 |
|---|---|---|---|
| `publishStatus` | `str \| null` | **权威发布指针** `business_object.published_release_id` → `semantic_release.status` 映射 | `null` = **未知**（从未发布 / 未知），**不得**回落成「已发布」 |
| `publishedReleaseId` | `int \| null` | 同上（指针本身） | `null` = 无指针 |
| `publishedReleaseVersion` | `str \| null` | `semantic_release.version`（展示用） | `null` = 无指针 |
| `responsibleDepartment` | `str \| null` | `ontology_class.responsible_department`（`organizations.code`），经 `header_class_id` | `null` = 未填 |
| `responsibleDepartmentName` | `str \| null` | `organizations.name` | `null` = **标识解析不到实体**（未建立关联 = 未填） |
| `responsibleUser` | `str \| null` | `ontology_class.responsible_user`（`users.username`） | `null` = 未填 |
| `responsibleUserName` | `str \| null` | `users.display_name` | `null` = **标识解析不到实体**（**禁止伪造人名**） |

### 5.2 状态取值（**唯一**映射，不新造生命周期）

| `semantic_release.status` | `publishStatus` | 既有 i18n key（**沿用，不新增**） |
|---|---|---|
| `ACTIVE` | `PUBLISHED` | `ui03.objectStatus.PUBLISHED` |
| `ARCHIVED` | `ARCHIVED` | `ui03.objectStatus.ARCHIVED` |
| `VALIDATED` | `PENDING` | `ui03.objectStatus.PENDING` |
| `DRAFT` | `DRAFT` | `ui03.objectStatus.DRAFT` |
| 指针为空 / 未知字面量 | `null` | 回退 `nav05.objectCard.pending` |

### 5.3 缺失语义（三条，C01 必须照抄）

1. **部门与责任人各自独立**：只维护部门 ⇒ 责任人两项**必须为空**；只维护责任人 ⇒ 部门两项必须为空。
   **禁止**用其中一个冒充另一个，**禁止**用 `object_owner`（ACL 归属）顶替。
2. **标识与显示名分开**：标识解析不到实体时，**标识原样返回**、**显示名为 null**
   （未建立关联 = 未填）——C01 不得把「有标识但无显示名」渲染成别的名字。
3. **`null` ≠ 「已发布」**：`publishStatus = null` 表示**未知**（含迁移前存量行），
   C01 只能渲染成既有「待维护」文案。

### 5.4 权限口径

- 可见性沿用 `resolveObjectDirectoryScope`：不可见对象**不出现**在列表里；
  详情端点 **403** 且**响应体不含**对象码 / 名称 / 域 / 责任字段 / 发布版本 / 发布 id
  （实测：403 响应体不含 `B01RESTRICTED`、部门标识、责任人标识、发布版本号、发布 id）。
- 发布字段与责任字段**随对象可见范围**，不引入新的权限维度。

### 5.5 已知限制（C01 需在 UI 上如实呈现或提示）

| 限制 | 影响 |
|---|---|
| 域/全局交叠下 `publishStatus` 可能与「仍有生效发布覆盖」不一致（§4） | 卡片状态可能显示「已归档」；建议 UI 侧不做二次推断 |
| 迁移前存量对象指针恒 NULL ⇒ 显示「待维护」（§4.3） | 存量对象状态「待维护」是**已知口径**，不是数据错误 |

### 5.6 i18n 需求

**无**。本包不新增任何文案；沿用既有 `ui03.objectStatus.*` / `nav05.objectCard.pending`。
