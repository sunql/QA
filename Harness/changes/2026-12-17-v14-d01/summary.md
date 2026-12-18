# 变更：v14-d01（数据授权与调度身份复验 · V1.4）

- **日期**：2026-12-17
- **作者**：Claude
- **Phase**：V1.4 · D 线（D_本体与权限）· P0-01
- **状态**：done
- **关联变更**：[2026-12-16-v13-d01-p0-01](../2026-12-16-v13-d01-p0-01/summary.md)（V1.3 前序，**复用不重做**）
- **迁移版本**：无（本包**无迁移**）
- **MEMORY**：`qa-system-v14-d01-role-snapshot.md`
- **下游接收人**：A01（统一检索与业务域隔离）、D02（业务对象维护权限与目录）、D05（跨副本撤权与缓存恢复）、D07（跨线增量联合验收与 G1）

---

## 1. 需求

**背景**：V1.3（P0-01）把「目录可见范围」冻结成契约 `p0-01-scope-v1`，
但那份夹具是**单数据源 + 单主体类型**的：授权全部挂在 `USER` 主体上 ⇒
**三主体并集**在目录范围这条链路上零覆盖；没有「解析来源」（哪个主体类型兑现了
哪个对象）的取证；也没有「同名对象分属两个组织」的夹具。

V1.4 总控把 D01 定位为**首批交接方**：「首批交接为 **D01 的角色快照**」⇒
D01 要产出**可直接复用的夹具输入**喂给 A01 与 D02。

**验收标准（用户视角）**：

1. 下游拿到一份**可复跑**的角色快照，能直接回答「某组织某角色的主体，
   在某个数据源上下文里，看得到哪些业务对象、看不到哪些、为什么」；
2. 「为什么」必须到**主体类型**这一层（USER 直授 / ROLE 角色授权 /
   ORGANIZATION 组织授权），而不是只有一个并集结果；
3. 同名对象（不同 owner / 不同数据源）**不得**互相扩权；
4. 权限系统异常时，**目录统计、模型上下文、执行层**三面口径一致，
   不出现无权对象的名称或摘要；
5. 调度身份盘点只交**分组数量与脱敏记录**，生产数字**未知不写零**。

## 2. 设计评审

### 2.1 候选方案：「解析来源」怎么取？

| 方案 | 做法 | 取舍 |
|---|---|---|
| **A. 测试层重算** | 测试里再查一遍 `data_permission_asset_grant`，按主体类型分组 | ❌ **复制生产逻辑** ⇒ 口径必然漂移；下游拿不到（只在本包测试内） |
| **B. 生产侧新增 `grantSources` 字段**（**选中**） | 在**既有**的 `_mergeAssetGrants` 合并循环里顺手记来源 | ✅ 与生产判定**同源**；**纯增量**；下游直接可消费 |
| **C. 另起「来源解析」服务** | 新建 `data_permission_grant_sources.py` | ❌ 复制主体解析（角色 id / 组织 id 取法）⇒ 第二份真相源 |

**决定 B**：`resolveEffectiveAssets` 的合并循环**本来就逐行遍历授权行**，
每行都带 `subject_type` ⇒ 记来源是**零额外查询**、零额外口径。

### 2.2 候选方案：D01.03 的盘点怎么做？

| 方案 | 做法 | 取舍 |
|---|---|---|
| **A. 复用 V1.3 演练脚本** | `p0_01_schedule_identity_drill` 造数 → 核对 → 清场 | ❌ 落盘的是**原始台账**（明文 owner / agent / schedule id）⇒ 违反「只交脱敏记录」；且**造数 + 清场** ⇒ 不能指向只读副本 |
| **B. 新增只读盘点脚本**（**选中**） | 不造数不清场 ⇒ 可指向只读副本；落盘只交分组数量 + 脱敏记录 | ✅ 复用 V1.3 已验证的 `_audit` / `_buildPlan`（**不改**），只加**呈现层**的脱敏与分组 |
| **C. 直接把 V1.3 台账脱敏后归档** | 事后处理 | ❌ 明文已经落盘过 ⇒ 泄露不可撤回 |

**决定 B**。

### 2.3 候选方案：角色码怎么分？

| 方案 | 做法 | 取舍 |
|---|---|---|
| **A. 共用角色码** | 两个组织用同一个 `roles.code` | ❌ `roles.code` **全局唯一** + 角色授权按 `role_id` 生效 ⇒ **一个组织的授权会落到另一个组织成员身上** ⇒ 跨组织隔离**测不出来** |
| **B. 角色码按组织分叉**（**选中**） | `v14_buyer_a` / `v14_buyer_b` | ✅ 跨组织隔离可证；下游按 **profile**（权限语义三档）消费，不绑定具体角色码 |
| **C. 每组织独立库** | 不现实（生产单库） | ❌ |

**决定 B**。`full` 档例外：用全局 `admin`（admin 旁路本就与组织无关）。

### 2.4 多视角意见

- **安全视角**：新增字段只在「真正生效」的分支记 ⇒ 不会把
  fail-closed 跳过的授权说成「生效来源」；admin 旁路不进来源（它不来自授权行）。
- **可维护视角**：字段在 frozen dataclass **末尾**且有默认值 ⇒ 既有构造点与 8 处
  消费点**不改判定**；回退只失去可解释性，不影响安全边界。
- **下游视角（D02）**：快照按 **profile** 消费 ⇒ 不必知道具体角色码；
  `organization` 列是**隔离上下文**不是主体归属（另设 `subjectOrganizations` 列）。

## 3. 数据模型变更

**无**。本包不新增 / 修改任何表、列、索引、CheckConstraint；**无 alembic 迁移**
（`backend/alembic/versions/` 未动）。

新增的 `grantSources` 是**内存对象**字段（`EffectiveAssetAccess`），
落库形态仍是既有的 `data_permission_asset_grant` 行。

## 4. 接口契约变更

**无**。本包**不新增 / 修改任何 API、DTO 字段、状态机**。

新增的 `scripts/v14_d01_identity_inventory.py` 是**运维 CLI**（非 HTTP 接口）：

| 子命令 | 作用 | 退出码 |
|---|---|---|
| `inventory --evidence-dir <dir>` | **只读**盘点 → 落盘分组数量 + 脱敏记录 | 0 成功 / 1 失败 |
| `production-steps` | 打印生产只读核对步骤（**不连库**） | 0 |

⚠️ `inventory` **不写库、不清场** ⇒ 可指向生产只读副本。

## 5. 实现要点

### 5.1 生产改动（唯一一处，21 行）

`backend/app/services/data_permission_asset_service.py`：

- `EffectiveAssetAccess` 新增 `grantSources: dict[str, frozenset[str]]`（末尾、默认 `{}`）；
  新增 `sourcesOf(assetKey)` 取值口；
- `_mergeAssetGrants` 在**真正生效**的分支（行谓词绑得上）记
  `grantSources[key].add(row.subject_type)` ⇒ 同一键被多个主体类型兑现时
  来源是**并集**。

### 5.2 隔离副本世界（`_v14_d01_support.py`）

- 两个 Oracle 口径数据源（`THBI` / `THBI2`）⇒ **同名跨源**；
- 目录含 `PURCHASE.*` 五张表 + **`FINANCE.PURCHASE_ORDER`**（同名不同 Owner）；
- 两个组织（`ORG_A` / `ORG_B`），角色码按组织分叉；
- 三个 profile：`full`（admin，6/5/6）、`partial`（三主体并集，2/2/0）、
  `none`（**完全无授权**，0/0/0）；
- `partial` 档三类主体各授权一次 ⇒ `PO` 的来源 = `{USER, ORGANIZATION}`（并集）、
  `PO_LINE` 的来源 = `{ROLE}`；
- `none` 档主体**刻意不入任何组织**（组织授权对全体成员生效 ⇒ 入了就看不到 0）。

### 5.3 脱敏与分组口径（`scripts/v14_d01_identity_inventory.py`）

- `schedule_id` / `agent_code` / `owner_code` **全部哈希化**（同一输入恒得同一假名
  ⇒ 跨行跨次仍可对账）；保留状态与启用标志（那是核对结论本身）；
- 分组数量按 启用状态 × 状态；
- ⚠️ **「空结果 ≠ 干净」**：盘点到 0 条 ⇒ `releaseGate = NOT_RECONCILED`
  （**不判 PASS**）⇒ 不会拿「没查到」当「没问题」去放行。

### 5.4 D01.04 三面联验

目录统计（`resolveObjectDirectoryScope`）/ 模型上下文
（`applyTableAclRecallFilter`）/ 执行层（`assertTablesAllowed`）三面同主体联验。

## 6. 测试

| 套件 | 用例数 | 结果 | 退出码 |
|---|---:|---|---|
| `app/tests/unit/test_v14_d01_asset_key_dialects.py`（新增） | 28 | passed | 0 |
| `app/tests/unit/test_v14_d01_identity_inventory.py`（新增） | 6 | passed | 0 |
| `app/tests/integration/test_v14_d01_role_snapshot.py`（新增） | 9 | passed | 0 |
| `app/tests/integration/test_v14_d01_joint_surfaces.py`（新增） | 6 | passed | 0 |
| **本轮新增合计** | **49** | **passed** | **0** |
| P0-01 既有九套件（回归） | 89 | passed | 0 |
| 守卫 R3/R4 + 生产主机/账号 | 22 | passed | 0 |
| `ruff check`（本包 7 文件） | — | All checks passed | 0 |
| `git diff --check` | — | 无行尾空白 | 0 |

**关键场景**：同名不同 Owner 不扩权；同名跨源不扩权；跨组织不可见；解析来源并集；
口径留痕（引号不配对按未加引号处理）；脏规范键返回 `None`；owner 感知抽取；
目录统计排除无权 code；模型上下文排除无权 `source_table`；异常披露
`acl_unavailable`；执行层在召回 fail-open 时仍拒绝；脱敏零泄漏；空结果不判 PASS。

⚠️ **全量 unit 套件未跑**（已知 IO 挂起，不作门禁）⇒ 改用**定向套件**。
⚠️ **CI 全量门禁与覆盖率**：本包**未 push** ⇒ 由合并后 CI 给出（80% 门槛不变）。
本包**无生产逻辑改动**（仅新增字段 + 取值方法）⇒ 不引入新的覆盖率缺口。

## 7. 安全审查

**触发**：是（权限判定 / 授权读面 / 资产键 / SQL 引用解析）。

| 结论 | 项 |
|---|---|
| CRITICAL | **0** |
| HIGH | **0** |
| MEDIUM | **0** |
| LOW | **2**（见下） |

**LOW-1**：规范键**不含 datasourceId** ⇒ 同一 (库, owner, 名) 在两个数据源上键串
相同 ⇒ 隔离靠授权行的 `datasource_id` 列 + 目录上下文。**既有设计**（V1.3 起），
本包**只固化不修改**，已在 `test_v14_d01_asset_key_dialects.py` 固化。

**LOW-2**：召回层在授权不可用时 **fail-open + 披露** ⇒ 无权对象的
`source_table` **可能**进候选类。**既有口径**（`recall_datasource_filter` 的
docstring 明写「不是安全边界」）⇒ 本包**只登记不改**（属 D03 / D04 范围），
已登记到 D07 差异台账。

**检查项**：无凭据硬编码；无生产主机 / 生产账号；测试不读 `settings.databaseUrl`
（R3）；无退役 DSN 组合（R4）⇒ 守卫套件 22 passed。**未触发** security-reviewer
子代理（本包无新增认证 / 密钥 / SQL 构造面；新增的 CLI 是**只读**）。

## 8. 部署验证

**未部署**（本包**不部署生产**）。

| 项 | 结果 |
|---|---|
| docker compose 冒烟 | **未执行**（本包无生产部署面；新增字段向后兼容） |
| 端点冒烟 | **未执行**（无接口契约变更） |
| 真实数据验证脚本 | `scripts/v14_d01_identity_inventory.py inventory`（**只读**）⇒ 隔离库实测 exit 0，落盘分组数量 + 脱敏记录（`verification.md` §6） |
| 隔离库 | PG `localhost:5434/qa_metadata_test_v14d01`（专属可销毁）⇒ 演练残留已清（16 行） |

⚠️ **生产调度身份数未知** ⇒ **未取任何生产数字**，只给只读步骤
（`production-schedule-identity-steps.md`）。

## 9. 关联

- **Wiki**：[`Harness/wiki/data-permission.md`](../../wiki/data-permission.md)
  （「已知限制」段补「解析来源」与「组织授权对全体成员生效」两条）
- **Rules**：[`Harness/rules/权限与安全规范.md`](../../rules/权限与安全规范.md)、
  [`Harness/rules/测试规范.md`](../../rules/测试规范.md)、
  [`Harness/rules/变更记录强制规范.md`](../../rules/变更记录强制规范.md)
- **前序变更**：[2026-12-16-v13-d01-p0-01](../2026-12-16-v13-d01-p0-01/summary.md)
- **D07 差异台账**：[2026-12-17-v14-d07-ledger](../2026-12-17-v14-d07-ledger/README.md)
  （登记：召回层 fail-open 残留面 ⇒ 归 D03 / D04）
- **Memory**：`qa-system-v14-d01-role-snapshot.md`
- **首批交接物（角色快照）**：`role-snapshot.json` / `role-snapshot.csv`
  ⇒ 用法见 [`role-snapshot.md`](./role-snapshot.md)
