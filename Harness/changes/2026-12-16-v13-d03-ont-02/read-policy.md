# D03 · ONT-02 —— 读侧共享 vs 归属控写（read-policy）

2026-12-16 ｜ 包号 **D03 · ONT-02** ｜ 基线 SHA `12699c55`（origin/main）｜ 分支 `feat/v13-d03-ont-02`
交付对象：**D07（跨线联合验收 G1）**；抄送 **D02（业务对象目录）/ D06（历史归属与治理读取）**

> 本文件是 D03.01 的专项交付：把「本体类/属性的读是共享的、写受归属约束」这条口径
> **逐条落到页面与接口**，并给出批准依据与实测证据。**未确认前不扩大范围**：
> 本文件只描述**本体类页（本体治理）**的口径；业务对象目录（对象级授权，P0-01 资产键）
> 属 **D02/ONT-01** 范围，**不在本文件结论内**。

---

## 1. 结论（一句话）

**本体类 / 属性是共享知识资产 ⇒ 读开放（任何登录用户都能读全量）；写受归属约束
（admin 门禁 + `object_owner` 归属 ACL），服务端强制，不靠前端隐藏。**

这与既有契约完全一致、**不是本轮新定的口径**：
`backend/app/tests/integration/test_ontology_class_property_write_gate.py`
（"非 admin 仍可读类与属性" / "非 admin 写类 ⇒ 403"）。

⚠️ **不得用前端隐藏代替后端限制**：写侧的真实闸门在服务端
（`PUT/POST/DELETE /api/v1/ontology/classes|properties` 挂 `requireAdmin`，
服务内再走 `AclService.assertCanModify`）。前端隐藏只是体验层（例：卡片「去维护」
按钮仅 admin 可见），**删掉前端隐藏也不会放宽任何权限**。

---

## 2. 三类信息 × 页面/接口 可见性矩阵

| 信息类别 | 存储位置（源表/字段） | 读接口（登录即可） | 页面呈现 | 写接口 | 批准依据 |
|---|---|---|---|---|---|
| **源表**（本体类 ↔ 物理表） | `ontology_class.source_table` | `GET /api/v1/ontology/classes`（列表）<br>`GET /api/v1/ontology/classes/{id}`（详情/深链）<br>`GET /api/v1/ontology/classes/grouping`（卡片 `sourceTable`） | 本体管理「类」页：列表列「数据表」/ 卡片副标题 / 详情抽屉「数据表」 | 同类写接口（admin） | 既有读契约（write_gate 测试）+ 本轮 `test_v13_d03_ont02_read_policy.py::test_reader_can_read_class_list_detail_properties_and_grouping` |
| **字段**（本体属性清单） | `ontology_property`（`class_id` / `property_name` / `is_primary_key` / `is_foreign_key` / `ref_class_id` / `source_column` / `unit` / `allowed_values`） | `GET /api/v1/ontology/classes/{id}/properties`<br>`GET /api/v1/ontology/properties/{id}`<br>`GET /api/v1/ontology/properties`（属性页全量） | 详情抽屉「属性清单」（含主键/外键标记）；本体管理「属性」页签 | `POST/PUT/DELETE /api/v1/ontology/properties`（admin） | 同上；主外键标记由 D03.02 新增断言覆盖 |
| **责任信息**（维护元数据） | `ontology_class.responsible_department`（`organizations.code`）<br>`ontology_class.responsible_user`（`users.username`） | 同「源表」三条读路径；**分组端点额外给服务端解析好的显示名**（`responsibleDepartmentName` / `responsibleUserName`） | 卡片「责任部门/责任人」、详情抽屉同名两项、「去维护」表单两个下拉 | `PUT /api/v1/ontology/classes/{id}`（admin + owner ACL） | 迁移 `0216_ontology_class_responsibility`（两列可空、零回填）+ `Harness/changes/2026-12-16-ont02-class-card-view/summary.md` §1 第 2 条 |
| **ACL 归属**（*不是*责任信息） | `ontology_class.object_owner`（创建者部门） | 同「源表」三条读路径（**随类一起返回**，未做脱敏） | 列表列「责任部门/人」（只读、不可编辑）+ 表单只读框 | **DTO 不接受** ⇒ 客户端传 `objectOwner` 被忽略，归属列不变 | `test_ontology_class_property_write_gate` + 本轮 `test_updating_responsibility_fields_keeps_object_owner` / `test_object_owner_cannot_be_declared_by_client` |

### 2.1 「读开放」的四条读路径必须同口径

| 读路径 | 接口 | 口径 | 证据 |
|---|---|---|---|
| 类列表 | `GET /api/v1/ontology/classes` | 全量活类 | write_gate 既有契约 + 本轮实测 |
| 类详情（深链 `?classId=`） | `GET /api/v1/ontology/classes/{id}` | 全量 | 本轮实测（非 admin 200，且带源表/责任信息/归属） |
| 类属性 | `GET /api/v1/ontology/classes/{id}/properties` | 全量 | write_gate 既有契约 + 本轮实测 |
| 卡片分组 | `GET /api/v1/ontology/classes/grouping?dimension=type\|owner` | **与列表同一集合** | `test_ontology_class_grouping.py::test_grouping_keeps_read_open_same_as_list` + 本轮实测（reader 与 admin 逐项一致） |
| 语义搜索 | `GET /api/v1/ontology/search?q=` | 读开放（**代码级结论**：`searchByKeyword` 无读侧过滤；`classOntologyIds` 是调用方可选参数，API 层不传） | ⚠️ **运行时用例未执行**：需 Milvus 同步向量 + 本地 embedding 服务，且 Milvus 为**共享实例** ⇒ 见 §5「外部待验」 |

⚠️ **口径差异说明（非权限差异）**：语义搜索返回 **topK 命中子集**（向量检索），
列表/分组返回 **全集**；这是排序/召回差异，**不是**可见范围差异。

---

## 3. 三角色可见范围（实测结论）

| 角色 | 认证方式 | 列表 / 详情 / 属性 / 分组 | 写（改责任字段等） | 依据 |
|---|---|---|---|---|
| **admin** | `X-User-Roles: admin`（生产为 JWT admin） | 全量可见 | **允许**（`requireAdmin` 放行 + owner ACL 放行） | 本轮实测 |
| **analyst / 普通登录用户**（非 admin，含同部门 owner） | `X-User-Roles: user` + `X-User-Departments: procurement` | **全量可见（与 admin 逐项一致）** | **403 拒绝**（服务端；含"只改责任字段"这种最小改动） | 本轮实测：`test_reader_and_admin_see_identical_class_read_set` / `test_reader_cannot_write_responsibility_fields` |
| **未登录** | 无 Authorization | **生产（AUTH_MODE=real）⇒ 403**；本地 stub 模式（`AUTH_MODE` 默认 stub、`AUTH_STUB_ENABLED=1`）⇒ 回落到默认桩身份（**默认角色含 admin**，仅 dev/test） | — | 代码级结论（`app/dependencies.py` 的 `getCurrentUser` + `DEFAULT_STUB_ROLES`）；⚠️ **运行时用例未执行**（见 §5） |

⚠️ **口径边界（不扩大范围）**：
- 上表只描述**本体类/属性**。
- 「隐藏对象不露名称与计数」是**业务对象目录**（对象级授权，P0-01 资产键，D01/D02 范围），
  **不在本体类页**；本体类页**不引入**读侧 ACL（那会把共享知识改成部门私有 ⇒ 打破既有契约）。
- D01 的 `scope-proof.json` 已冻结「稳定键 + 三组期望」，由 **D02** 在目录侧消费；
  本包只登记该交接存在，**不复制**其结论。

---

## 4. 批准依据（为什么读开放是对的）

1. **既有契约（不可回退）**：`test_ontology_class_property_write_gate.py` 明确锁住
   「非 admin 仍可读类与属性」。#219（`3271b723`）把分组端点从「按 owner 裁剪」改回
   「与列表同口径」，其提交说明即引用该契约。
2. **产品定位**：本体类/属性是**共享知识资产**（跨部门复用的语义层），按部门收窄读侧
   会让 NL2SQL 召回、工作台建模、语义搜索同时缺语义。
3. **写侧已足够强**：写入口 admin 门禁 + `object_owner` 归属 ACL（双闸），
   且归属列**客户端不可声明**（DTO 不接受）。
4. **本轮未新增任何读侧限制**（代码级：`git diff` 只动前端展示与错误态，后端**零改动**）。

---

## 5. 未确认 / 外部待验（**不得当作已验收**）

| 编号 | 事项 | 状态 | 原因 | 复跑命令 |
|---|---|---|---|---|
| X-1 | 「未登录」角色在**生产 real 模式**下的 401/403 | **未执行** | 本地/测试环境 `AUTH_MODE=stub` ⇒ 无头请求会回落到含 admin 的默认桩身份，**测不出 real 语义**；须在生产同构环境验 | 生产同构环境：`curl -i http://<host>/api/v1/ontology/classes`（不带 Authorization）⇒ 期望 403 |
| X-2 | 语义搜索（`GET /ontology/search`）在读开放下的运行时表现 | **未执行** | 需 Milvus 已同步向量 + 本地 embedding 服务；**Milvus 为共享实例**，本轮不写共享集合 | `TEST_DATABASE_URL=... MILVUS_TEST_DB_NAME=qa_v13d03 uv run pytest -q -p no:randomly app/tests/integration/test_ontology_api.py -k search`（需先跑 `POST /ontology/embeddings/sync`） |
| X-3 | 非 admin 能否**解析**责任信息显示名 | **部分待验（代码级结论）** | `GET /organizations` 与 `GET /users` 是 **admin-only** ⇒ 非 admin 拿不到显示名 ⇒ 深链解析必须走服务端分组端点（本轮已按此实现），但**非 admin 在真机上的深链展示**未做端到端联验（需真机 + 真实账号） | 真机：非 admin 打开 `/ontology?classId=<id>` ⇒ 抽屉应显示部门/责任人**名称**而非编码 |
| X-4 | 共享 e2e 链的**登录态** mock | **外部待验（未改）** | 既有 `frontend/e2e/support/mockApi.ts` **不 mock 登录态** ⇒ 既有 e2e 用例在本机全部跳登录页而红（**既有红，非本包引入**）。本包**另起自包含** spec 取证，**未改共享 mock**（避免越界到别的线） | 修好登录态 mock 后：`cd frontend && npx playwright test e2e/ontology.spec.ts` |
| X-5 | `objectOwner` 被**静默忽略**（200 而非 422） | **已登记，未改** | `CamelModel` 未设 `extra="forbid"` ⇒ 客户端传未知字段被静默丢弃。**不变量已钉住**（归属列不变），但「静默成功」是契约缺口；改 DTO 属**写入口契约变更**，超出本包（回归/取证）范围 ⇒ 建议交 **D06/ONT-03** 决策 | 见 `test_object_owner_cannot_be_declared_by_client`（断言不变量，不锁状态码） |

---

## 6. 本包对读侧**没有**做的事（防止被误读为「放宽」）

- 没有给任何本体类读接口加读侧 ACL / 部门过滤 / 脱敏。
- 没有把「隐藏对象不露名称与计数」搬进本体类页（那是 D02 的目录侧口径）。
- 没有改后端任何一行生产代码（`git diff --stat` 见 `summary.md`）。
- 没有用前端隐藏替代服务端限制：写闸在服务端（403），前端隐藏只是体验层。
