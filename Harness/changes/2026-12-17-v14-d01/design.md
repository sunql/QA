# D01 · V1.4 数据授权与调度身份复验 — 设计

## 1. 本轮性质与改动归属

D01 是**复验 + 取证**包。V1.3（P0-01）已把授权范围、调度身份、执行守卫落地，
本轮按 V1.4 任务书 §3 的 D01.01–D01.04 复跑并补齐取证缺口。

**唯一生产改动**在 `backend/app/services/data_permission_asset_service.py`
（21 行，**纯增量**：新增一个字段 + 一个取值方法，**不改任何判定逻辑**）。

| 文件 | 改动 | 归属 |
|---|---|---|
| `backend/app/services/data_permission_asset_service.py` | **改**：新增 `EffectiveAssetAccess.grantSources` + `sourcesOf()` | D01 |
| `backend/app/tests/_v14_d01_support.py` | **新**：两组织 × 三角色 × 两数据源的隔离副本世界 | D01 |
| `backend/app/tests/integration/test_v14_d01_role_snapshot.py` | **新**：D01.01 / D01.02 + 落盘角色快照 | D01 |
| `backend/app/tests/integration/test_v14_d01_joint_surfaces.py` | **新**：D01.04 三面联验 | D01 |
| `backend/app/tests/unit/test_v14_d01_asset_key_dialects.py` | **新**：D01.02 三方言标识规则与视图歧义 | D01 |
| `backend/app/tests/unit/test_v14_d01_identity_inventory.py` | **新**：D01.03 脱敏与分组口径 | D01 |
| `backend/scripts/v14_d01_identity_inventory.py` | **新**：D01.03 只读盘点 CLI | D01 |
| `backend/run_d01_tests.sh` | **新**：本地定向跑测入口 | D01 |

无迁移、无接口契约变更、无生产部署。

## 2. 为什么生产改动是「加一个字段」而不是别的

### 2.1 问题

任务书 D01.02 要求「记录用户、调度主体、组织权限版本及**解析来源**」。
V1.3 的 `scope-proof.json` 只落了 `grantedAssetKeys`（**并集结果**）⇒
「这个对象为什么对我可见」**无法回答**：同一个资产键可能同时由 USER 直授、
ROLE 授权、ORGANIZATION 授权兑现，落盘时三者被压成一个字符串。

对下游的具体影响：
- **D02**（目录维护权限）要按角色判定「这个对象对我可见吗」⇒ 需要知道可见性
  来自哪条路径，否则无法解释「为什么他能看到这个对象」；
- **A01**（业务域隔离）要按组织核对「同名对象在两个组织下的可见性差异」，
  差异的**成因**（组织授权 vs 角色授权）在并集口径下**不可区分**。

### 2.2 候选方案对比

| 方案 | 做法 | 取舍 |
|---|---|---|
| **A. 在 D01 测试层重算来源** | 测试里再查一遍 `data_permission_asset_grant`，按主体类型分组 | ❌ **复制生产逻辑** ⇒ 口径必然与生产漂移；且下游拿不到（只在本包的测试里） |
| **B. 生产侧新增 `grantSources` 字段**（**选中**） | 在**既有的** `_mergeAssetGrants` 合并循环里顺手记来源；`EffectiveAssetAccess` 多一个字段 | ✅ 与生产判定**同源**（同一循环、同一行集）；纯增量，不改判定；下游直接可消费 |
| **C. 新增一个独立的「来源解析」服务** | 另起 `data_permission_grant_sources.py` | ❌ 复制主体解析（角色 id / 组织 id 的取法），第二份真相源 |

**决定 B**。理由：`resolveEffectiveAssets` 的合并循环**本来就逐行遍历授权行**，
每行都带 `subject_type` ⇒ 记来源是**零额外查询**、零额外口径。

### 2.3 「只记真正生效的来源」

`_mergeAssetGrants` 里，行谓词绑不上的授权行被 **fail-closed 跳过**
（`continue`）。本字段**只在真正生效的分支记来源** ⇒ 否则会把
「没生效的授权」说成「生效来源」（= 把 fail-closed 的事实说反了）。

⇒ 判据：`grantSources` 的每个来源，对应**确实出现在 `assets` 里**的键。

### 2.4 admin 旁路不在来源里

`resolveEffectiveAssets` 对 admin **提前返回** `fullAccess=True`（不读授权行）
⇒ `grantSources` 为空是**正确**的：admin 的可见性**不来自任何授权行**。
角色快照的 ``full`` 档据此没有来源记录（见 `role-snapshot.csv`）。

## 3. 角色快照的形状（→ A01 / D02）

### 3.1 为什么角色码要按组织分叉

`roles.code` 在本仓是**全局唯一**，而角色授权（`subject_type=ROLE`）按
`role_id` 生效 ⇒ **同一个角色码被两个组织共用时，一个组织的授权会落到另一个
组织的成员身上**。

本包要证明「组织 A 的主体看不到组织 B 的对象」⇒ 角色码必须**按组织分叉**
（`v14_buyer_a` / `v14_buyer_b`）。

⇒ 快照的**档位（profile）**是「权限语义」上的三档，与具体角色码**解耦**：
下游（D02）按 **profile** 消费。

| profile | 角色码 | 可见 | 可查 | 维护 |
|---|---|---|---|---|
| `full` | `admin`（**全局**，admin 旁路与组织无关） | 6 | 5（NCR 仅维护） | 6 |
| `partial` | `v14_buyer_a` / `v14_buyer_b` | 2（PO / PO_LINE） | 2 | 0 |
| `none` | `v14_viewer_a` / `v14_viewer_b` | 0 | 0 | 0 |

### 3.2 `none` 档主体**刻意不入任何组织**

组织授权对该组织的**全体成员**生效（三主体并集）⇒ 若把 `none` 档主体放进
有授权的组织，它会因组织授权而看到对象 ⇒ 「无权档可见 0」就不成立。

⇒ `none` 档主体的语义是「**完全无授权**的主体」，这正是 fail-closed 的对照组。

⇒ **快照里的 `organization` 列是「隔离上下文」（哪个组织的授权集），不是主体
归属**；主体归属另见 `subjectOrganizations` 列（`none` 档为空数组）。

### 3.3 授权矩阵（三类主体各出现一次）

| 主体 | 授权来源 | 兑现对象 | 解析来源 |
|---|---|---|---|
| A / partial | USER | PO | USER |
| A / partial | ROLE | PO_LINE | ROLE |
| A / partial | ORGANIZATION | PO | ORGANIZATION |
| B / partial | USER | PO | USER |
| B / partial | ROLE | PO_LINE | ROLE |
| B / partial | ORGANIZATION | PO | ORGANIZATION |

⇒ `PO` 由 **USER + ORGANIZATION 两个主体共同兑现** ⇒ 解析来源是**并集**
（`{USER, ORGANIZATION}`），**不是**某一个 ⇒ 这正是「并集口径下来源不可区分」
这一缺口必须补上的证据。

每个 partial 主体还持有一条**同名异 Owner** 授权（`FINANCE.PURCHASE_ORDER`）
⇒ 该键**不兑现任何对象**（负例）。

### 3.4 跨源同名

两个数据源 `THBI` / `THBI2` **同名同 owner 同表名**，只有 database 段不同。
资产键的 **database 段**把它们分开 ⇒ 一个源的授权放行不了另一个源的同名对象。

⚠️ 规范键**不含 datasourceId**（`canonicalAssetKey` 只拼版本/类型/库/owner/名）⇒
键串本身**不足以**区分数据源 ⇒ 隔离靠授权行的 `datasource_id` 列 + 目录上下文。
这是 D01 跨源反证的根因，已在 `test_v14_d01_asset_key_dialects.py` 固化。

## 4. D01.03 的只读盘点（为什么不复用 V1.3 演练脚本）

V1.3 的 `p0_01_schedule_identity_drill.py` 是**演练**：造隔离副本 → 核对 →
落盘 → **清场** ⇒ 落盘的是**原始台账**（含真实 `owner_code` / `agent_code` /
`schedule_id`）。

D01.03 要求「**只交分组数量与脱敏记录**」⇒ V1.4 新增**只读**对偶脚本：

| 维度 | V1.3 演练 | V1.4 只读盘点 |
|---|---|---|
| 造数 / 清场 | 造 + 清 | **不造、不清** ⇒ 可指向只读副本 |
| 落盘内容 | 原始台账 | **分组数量 + 脱敏记录** |
| 主体标识 | 明文 | 全部哈希化（同一输入恒得同一假名 ⇒ 仍可对账） |
| 空结果判据 | — | ``NOT_RECONCILED``（**不判 PASS**） |

⚠️ **「空结果 ≠ 干净」**：零条调度可能意味着「库里真的没有」，也可能意味着
「连错了库 / 查询失败」⇒ 两种情况都**不能**判成 PASS（否则会拿「没查到」
当「没问题」去放行）。

复用（不重写）：`p0_01_schedule_identity_audit._audit`（身份核对）+
`p0_01_asset_key_backfill._buildPlan`（资产歧义计划）—— 两者都是**只读**，
且是 V1.3 已验证的口径。

## 5. D01.04 的三面联验与「只登记不改」

| 面 | 接线点 | 断言 |
|---|---|---|
| 目录统计 | `resolveObjectDirectoryScope` | 无权对象的 **code** 不得进统计 |
| 模型上下文 | `applyTableAclRecallFilter` | 无权对象的 **`source_table` 名字**不得进候选类 |
| 执行层 | `assertTablesAllowed` | 召回 fail-open 时**仍拒绝**无权表 |

⚠️ **召回层是纵深第二层**（fail-open + 披露），**不是**安全边界
（`recall_datasource_filter` 的 docstring 明写）⇒ 本包在授权**不可用**时
断言「**必须披露** `acl_unavailable`」，**不改** fail-open 口径（属 D03/D04 范围）。

## 6. 兼容与边界

- 生产改动**纯增量**：新字段有默认值 ⇒ 既有构造点（2 处，同文件内）不受影响；
  `EffectiveAssetAccess` 是 **frozen dataclass**，新增字段在末尾 ⇒ 不改既有
  位置参数语义；仓内无 `==` 比较该对象的用法。
- 召回层 / 目录 API / 工作台 / 数据域删除路径**均未改**（分属 D02/D03/D04）。
- 新脚本**只读**：不写库、不清场 ⇒ 可指向生产只读副本。
- 测试代码**不读** `settings.databaseUrl`（守卫 R3）、**不硬编码**退役 DSN
  组合（守卫 R4）⇒ 守卫套件 22 passed。
