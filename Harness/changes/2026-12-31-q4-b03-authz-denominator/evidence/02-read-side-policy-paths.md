# Q4-B03 证据 · 02 读侧授权生效路径与 fail-closed 点

日期：2026-12-31 ｜ 方法：读仓库源码（只读）｜ 候选 SHA `84167252`（= main）

## 0　三层授权口径的判定入口（本包矩阵的 L0/L1/L2 定义来源）

| 层 | 含义 | 判定入口 | 依据 |
|---|---|---|---|
| **L0** | 数据源可见性 | `datasource_service.isDatasourceVisible` / `assertDatasourceVisible` | `backend/app/services/datasource_service.py:71-96`（判定函数）、`:99-120`（断言） |
| **L1** | 表级 ACL | `data_permission_service.DataPermissionService.resolveEffective` → `data_access_guard._assertLegacyMode` | `backend/app/services/data_permission_service.py:88-126`（解析）、`:155-228`（三主体并集加载）；`backend/app/services/data_access_guard.py:257-315`（执行层判定） |
| **L2** | 域 / 业务对象可见性 | `knowledge/permission.resolveKnowledgeScope` | `backend/app/services/knowledge/permission.py:255-303`（推导）、`:88-109`（可见域）、`:139-160`（可见业务对象） |

## 1　读侧过滤点（授权实际生效的位置）

| # | 位置 | 过滤什么 | fail-closed？ | file:line |
|---|---|---|---|---|
| R1 | 执行层（唯一安全边界） | SQL 引用表 ⊆ 有效授权表集 | **是**（503 / 403） | `backend/app/services/data_access_guard.py:163-167`（scope 缺失 ⇒ 503）、`:169-186`（dsId 缺失/不一致 ⇒ 503）、`:225-237`（读数据源失败 ⇒ 503）、`:270-290`（读授权失败 ⇒ 503）、`:292-315`（表不在授权集 ⇒ 403 `TableAccessDenied`） |
| R2 | 召回层（纵深第二层） | 本体类候选集按 `source_table` ∈ 授权表集收敛 | **否（fail-open）**，但**必须披露** | `backend/app/services/recall_datasource_filter.py:225-330`（`applyTableAclRecallFilter` 三态：`no_datasource` / `acl_disabled` / `acl_unavailable`）、`:137-176`（`filterClassesByAuthorizedTables`：空/脏 `source_table` 保留不误杀） |
| R3 | 召回层跨源过滤 | 候选类 `source_table` ∈ `schema_cache` 物理表清单 | **否（fail-open）**，披露 `no_cache` | `backend/app/services/recall_datasource_filter.py:95-131`（`loadDatasourceTableSet` 空/缺 ⇒ None）、`:395-425`（`applyDatasourceRecallFilter` 三态） |
| R4 | 文档密级过滤 | `document_catalog.security_level ∈ clearance_levels` | **是**（列表/详情 403） | `backend/app/services/document_clearance.py:49-86`（`buildClearanceFilter`）；调用点 `backend/app/services/document_service.py:504`（列表）、`:535`（详情 403）、`:572`（按编号 403）、`backend/app/services/rag_service.py:502-504`（RAG 检索）、`backend/app/services/history_visibility.py:344`（历史）、`backend/app/services/home_dashboard_aggregate.py:187`（首页统计）、`backend/app/services/ontology_canvas_detail_service.py:207` |
| R5 | 域 / 业务对象可见性 | `data_domain.primary_org_id → organizations.code ∈ user.departments`；业务对象按主域+附域推导 | **是**（`primary_org_id IS NULL` ⇒ 非 admin 不可见） | `backend/app/services/knowledge/permission.py:88-109`（`deriveVisibleDomains`）、`:139-160`（`deriveEntityTypes`）、`:255-303`（`resolveKnowledgeScope`） |
| R6 | 语义注册表 RAG 闸门 | 有作用域时按治理维度（域/组织/实体）过滤 v2 | **是（fail-closed，空结果）** | `backend/app/services/semantic_registry_rag_gate.py:1-56`（三条不可让步口径）、`backend/app/infrastructure/milvus_registry_v2.py:357-369` |
| R7 | 授权缓存版本绑定 | 缓存命中需「策略版本未变 且 未过 TTL」 | **是**（版本不可信 ⇒ 每次读权威库；权威库不可用 ⇒ 503） | `backend/app/services/data_permission_service.py:44-48`（TTL=2.0s）、`:107-126`（命中判定）、`:128-153`（`_currentPolicyVersion` fail-closed）、`backend/app/services/policy_version_service.py:1-40`（单调版本 + pg_notify） |

## 2　fail-closed 点汇总（异常类型 + 触发条件）

| 异常 | HTTP | 触发条件 | file:line |
|---|---|---|---|
| `TableAclUnavailable` | 503 | 请求作用域缺失 / `datasourceId` 缺失或与作用域不一致 / 元数据库读取失败 / 数据源行不存在 / SQL 方言解析失败 / 身份无 `dbUserId` | `data_access_guard.py:163-186, 225-237, 270-290` |
| `TableAccessDenied` | 403 | SQL 引用表 ∉ 有效授权表集（开关开启时） | `data_access_guard.py:292-315` |
| `PermissionDeniedError` | 403 | L0 数据源不可见（`visible_roles` 与角色码无交集） | `datasource_service.py:99-120` |
| HTTPException 403 | 403 | 文档密级不在 clearance 列表 | `document_service.py:535-545, 572-582` |
| 空结果（无异常） | 200 | 语义注册表 RAG 有作用域但 v2 不可用 / 维度全空 / 作用域各维度为空 | `semantic_registry_rag_gate.py:1-56` |

⚠️ **R2 / R3 是 fail-open**：召回层拿不到授权集时**跳过过滤但必须披露**
（`tableAclFiltered` / `tableAclSkipped`），越权由 R1 执行层兜底。
⇒ 「召回结果里没有某表」**不等于**「该表未授权」。

## 3　当前真实配置下的关键事实（5433 / 生产容器）

| 事实 | 实测 | 影响 |
|---|---|---|
| `data_source.table_acl_enabled` | 仅 ds=1（THBI Oracle）= `true`；其余 7 个源 = `false` | 候选集与授权快照都在 ds=1 ⇒ L1 在本包口径下**生效**；其他源只做 L0 |
| `data_source.table_acl_asset_mode` | 全部 8 个源 = `legacy` | 结构化资产授权读面恒空；本包走 legacy 裸名口径 |
| `data_permission_asset_grant` | **0 行** | 结构化口径无授权数据；legacy 是唯一生效口径 |
| `data_permission_asset_claim` | **0 行** | 无「歧义待认领」遗留 |
| `data_permission_grant` | ds=1 上 54 行 / 3 主体 | L1 唯一授权来源 |
| `permission_policy_version` | 1 行，`version = 0` | 授权写路径**从未 bump 过版本** ⇒ 版本机制在当前库未被触发过 |
| `l3_acl` | **0 行** | L3 密级无白名单 ⇒ 非 admin 只能到 L2（且需 `compliance_officer` / `restricted_viewer` 角色码，见失败清单） |
| `users.restricted_access` | 全 15 人 = `false` | 无受限访问用户 ⇒ 默认密级 = `["L0","L1"]` |
| `roles` | 2 行（`admin` / `user`） | 无业务签核角色码 ⇒ 矩阵中 165 格「无法判定（缺角色码）」 |

## 4　与 D01 交接件的口径差（D01 已核实，本包复核一致）

| 项 | D01 说法 | 本包复核 | 结论 |
|---|---|---|---|
| `roles` 行数 | 2（admin=1、user=36） | 一致 | 沿用 |
| `l3_acl` | 0 行 | 一致 | 沿用 |
| `business_rule_set` | 0 行 | 一致 | 沿用 |
| `semantic_release` | 3 条 ACTIVE、无批准人字段 | 复核：**9 行、3 条 ACTIVE**；表结构无 approver 列 ⇒ **仅存在 ≠ 已批准** | 沿用并补「9 行」读数 |
| `approval_task` | 24 行是工作流审批 | 复核：24 行，`subject_type` 全为 `workflow_instance`，`matrix_code` 全为 `po_medium_admin` | 沿用；**不可当规则批准** |
| `business_object_release_publication` | 0 行 | 复核：0 行 | 沿用 |
| O-14 | 表级零重叠 ⇒ 不可相减 | 复核：真值三表 ∩ run#1 scope = **0** | 沿用（见 `artifacts/o14-granularity-recheck.json`） |

## 5　本包发现的、D01 未覆盖的新事实

1. **`permission_policy_version.version = 0`** ⇒ 授权写路径
   （`commitGrantWrite` → `bumpPolicyVersion`）在当前库**从未被调用过**
   ⇒ 版本绑定缓存的失效路径**在本库不可复现**；撤权即时性只能靠
   「执行层 authoritative=True 每次读权威行」保证（`data_access_guard.py:277-283`）。
2. **`data_permission_asset_grant` / `asset_claim` 均 0 行** ⇒ 结构化口径未启用，
   legacy 裸名口径是唯一生效口径。
3. **`table_acl_enabled` 仅 ds=1 为 true** ⇒ 授权面只覆盖一个数据源；
   其余 7 个源（含 `phase13_realdata_pg`、`SRM-TH-01`、`LQ- Supply`、
   `asset-demo-mysql`）**只做 L0，不校验表**。
4. **Milvus v2 metric 集合治理维度全空** ⇒ 生产 metric 召回恒空
   （见 `evidence/01-milvus-v2-governance-dimension-probe.log`）。
5. **矩阵规模**：726 格（L0 176 + L1 220 + L2 330）；
   - 已授权 **396** 格；未授权 **145** 格；
   - 无法判定 **185** 格 = **缺角色码 165 格**（L0 40 + L1 50 + L2 75）
     + **缺 `source_table` 绑定 20 格**（L1，2 个无 `source_table` 的业务对象
     × 10 个非 admin 主体）；
   - ⇒ **可判定格 541 格**，无法判定格占 25.5%。
