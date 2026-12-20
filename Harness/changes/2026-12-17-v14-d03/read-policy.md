# D03 · 读策略（read-policy）

> 任务书 §6 交付物之一（read-policy.md / card-check.csv / 补录前后脱敏截图 → D07）。
> 本文件登记 **本体类卡片视图**的读/写/数据三层边界，以及**与治理口径不一致的待决项**。

---

## 1. 三层边界（不可互相推导）

| 层 | 本体类（`ontology_class`） | 口径 | 落点 |
|---|---|---|---|
| **① 类可读** | **开放**（登录即可） | 本体类是**共享知识资产**：类名、类型、责任部门/责任人、属性清单对所有登录用户可见 | `ontology.py` router 级 `getCurrentUser`；分组端点 `listVisibleClasses` 只过滤 `valid_to IS NULL` |
| **② 类可维护** | **admin-only**（HTTP 写面） | 建/改/删类、确认绑定都挂 `requireAdmin` ⇒ **403** | `ontology.py:144/197/214` |
| **③ 数据可读** | **由数据权限体系单独裁决**，与 ①② **无任何推导关系** | 业务数据（表/列/行）的读由 `data_permission_grant` + 表级 ACL + `data_access_guard` 裁决 | P0-01 / P0-07 / P1-02 |

> **硬约束（任务书原话）**：「**不能将类可读推导为数据可读。**」
> ⇒ 卡片上能看到「采购订单」这个类，**不代表**当前用户能读到采购订单的**业务数据**。
> ⇒ 卡片视图**不下发**任何业务数据行；`sourceTable` 只是**表名**（元数据），不是数据。

## 2. 卡片视图的**读**口径（分组端点）

| 口径 | 规则 | 落点 |
|---|---|---|
| 可见集合 | **全部活类**（`valid_to IS NULL`），与 `GET /ontology/classes` **同集合** ⇒ 列表与卡片**不会**出现「一边有、一边没有」 | `ontology_class_grouping_service.py::listVisibleClasses`；用例 `test_d03_02_card_visible_set_equals_list_visible_set` |
| 分组键 | **稳定标识**（`organizations.code` / `users.username`）⇒ **同名不同人不被合并** | `groupByOwner`；用例 `test_d03_01_same_display_name_different_users_are_not_merged` |
| 缺项判定 | 空值 / 空白 / **标识解析不到** ⇒ 未填（三项分别判） | `missingFieldsOf` |
| 待维护计数 | **去重**（同一类缺多项只计一次） | `buildGrouping` 的 `pending_count` |
| 授权裁剪 | **不做**（读开放）⇒ 计数与组名不会因权限而缺失 | 同上 |

⚠️ **读侧不可收窄成「按 owner ACL 裁剪」**：ONT-02 第一版曾那样做过，**打破了既有契约**
（`test_ontology_class_property_write_gate`：非 admin 仍可读类与属性）⇒ 已撤回。
本包**沿用「读开放」**，并在用例里钉死。

## 3. 卡片视图的**写**口径（补录）

| 动作 | 谁能做 | 服务端闸门 | 失败状态码 |
|---|---|---|---|
| 「去维护」按钮**是否渲染** | 前端按 `roles.includes("admin")` | ——（**隐藏按钮不是闸门**） | —— |
| 保存补录（`PUT /ontology/classes/{id}`） | **admin** | `requireAdmin` | **403**（非 admin） |
| 服务层第二道闸 | —— | `AclService.assertCanModify`（admin **或** `object_owner ∈ user.departments`） | 403 |

⚠️ **读 ≠ 写**：非 admin **看得见**待维护标记与类卡片，但**没有**「去维护」入口，
直接调写端点也一律 **403**。本包用例：
`test_d03_02_non_admin_and_revoked_role_cannot_maintain`（服务端 403）
+ `V14D03OntologyCards.test.tsx`「非管理员：卡片可见但没有『去维护』入口」（UI）。

## 4. ⚠️ **待决**（不假装解决）

### 待决 1：服务层的 owner ACL 在 HTTP 路径上**不可达**

- **事实**：`OntologyService.updateClass` 实现了 owner-based ACL
  （`AclService.assertCanModify`：admin **或** `object_owner ∈ user.departments`），
  且 `ontology_class.object_owner` 是**建类时**从 actor 部门派生的 ACL 归属列；
  但端点层 `PUT /ontology/classes/{id}` 挂的是 **`requireAdmin`** ⇒
  **非 admin 连请求都进不到服务层** ⇒ owner ACL 分支在 HTTP 路径上**永不生效**。
- **代码注释与实现的张力**：多处注释写「只有**写**受 owner ACL 约束」
  （`ontology_class_grouping_service.py` 的模块头、`ontology_service.py` 的类注释）
  ⇒ 与「HTTP 写面 = admin-only」的**实际**不一致。
- **为什么不改**：把 `PUT` 改成 owner ACL = **放宽写边界**
  ⇒ 与 D02 的判定（「代码可启用（**收紧**写权限、**不放宽**任何边界）」）相反；
  且 D02 已登记「『域内维护者 / 跨域维护者』两类主体在仓库中**不存在可核验身份**」
  ⇒ 没有可核验的主体，放开就是「谁都能改自己部门的类」。
- **裁决人**：业务 + 安全（D02 归口）。**本包只登记，不改。**
- **本包已做的最小对齐**：把卡片视图侧的注释与「HTTP 写面 = admin-only」对齐
  （`ClassCardGrid.tsx` 的 `canEdit` 注释），**不**改任何权限行为。

### 待决 2：**图同步顺序**与并发改父的残留窗口

- `updateClass` 的图同步在 **commit 之后**（既有语义，与 `createClass` 同构）。
  ⇒ 两个并发改父请求的图同步可能交错 ⇒ **图上最终边**可能与 PG 终值不同
  （**PG 是确定的**：行锁保证「最后提交者生效」）。
- **修复路径**：admin 的「补图信息」（`POST /api/v1/ontology/embeddings/sync-missing-graph` 一族）；
  处置口径见任务书 §6「图不一致先暂停受影响写入」。
- **不改的理由**：把图同步挪到 commit 之前会引入「图领先于 PG」的新不一致模式，
  且改变既有安全边界 ⇒ 任务书「业务规则未定时**保留现有安全边界**」。

### 待决 3：本体类**共享读取**与治理口径的关系

- 任务书：「已有类共享读取策略若与治理口径不符，**记录待决**」。
- 事实：本体类读**开放**（共享知识资产）；治理写面 **admin-only**；
  业务数据读由**数据权限体系**单独裁决。
- ⇒ 三者**不冲突**（读开放的是**元数据**，不是业务数据）；
  但「类可读 ⇒ 该类对应的业务对象/数据可读」**没有**任何推导关系，
  且**类目录**（业务对象目录，P0-01 资产键）才是对象级授权的地方。
- ⇒ **记录在案**：本包**不**由「类可读」推导「对象可读」或「数据可读」；
  「隐藏对象不露名称与计数」属**业务对象目录**（ONT-01 / P0-01），**不在**本体类页范围。

## 5. 与其它包的口径对齐

| 上游 | 本包沿用的口径 |
|---|---|
| **#244（ONT-02 / V1.3 D03）** | 双维度分组、详情抽屉、深链、去重待维护计数、详情失败三档（403/404/503）、陈旧 classId 刷新 —— **全部复用，未改** |
| **#245（V1.4 D02）** | 「可读 ≠ 可维护」；维护权 = admin 且身份可核验 ⇒ 卡片「去维护」入口与写端点**同一口径** |
| **#244（V1.4 D01 角色快照）** | 按 profile 消费（full/partial/none），**未硬编码角色数量** |
| **#255（V1.4 ONT-03）** | 治理表**直写**、无草稿/生效版分离 ⇒ 「生效」在本体类侧 = `valid_to IS NULL`（活类）；发布态在 `semantic_release` 侧，与本包**不混** |
| **#235（V1.4 D05）** | 跨进程撤权与 `_Gate` 屏障 ⇒ 本包的 403 断言在单进程内成立，**跨进程撤权**属 D05 场景，**待签署后联调** |
| **#250（V1.4 D09）** | 路由去重与启动校验 ⇒ 本包**未新增路由**，不触发 D09 的 `route-diff.csv` 变更 |
