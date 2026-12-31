# Q4-B03 · 总结

任务：Q4-B03 授权快照、真实角色与检索分母对账 ｜ W0 ｜ 准备与核对
日期：2026-12-31 ｜ 候选 SHA `84167252` ｜ 分支 `feat/q4-b03-authz-denominator`
**状态：准备与核对完成；正式判定因缺业务签核角色码而待验（本包不代签）。**

## 1　一句话

真实库只有 `admin` / `user` 两个角色码 ⇒ **726 格授权矩阵里 185 格无法判定**；
**检索分母有三套口径（候选集 10 表 / 快照 scope 20 表 / 授权后可见集 7–10 表），
混用即错**；**「过滤后恒空」已在生产实测命中**（Milvus v2 metric 12 行 0 维度）。

## 2　交付物

| 文件 | 内容 | 下游 |
|---|---|---|
| `artifacts/authorization-matrix.csv` | **授权矩阵 726 格**（主体 × 层 L0/L1/L2 × 域/业务对象） | **D06** |
| `artifacts/clearance-matrix.csv` | **密级矩阵 80 格**（主体 × L0/L1/L2/L3） | D06、A04/D05 |
| `artifacts/real-roles.csv` | 真实角色 2 + **缺失角色码 5** | A02、A03、D06 |
| `artifacts/authz-snapshot.json` | 授权快照（无凭据字段） | D01 回写、D06 |
| `artifacts/retrieval-denominator.json` | **三套分母口径 + 召回链逐层可见数** | **A02、A03** |
| `artifacts/o14-granularity-recheck.json` | O-14 同粒度复核 | D03、A02 |
| `artifacts/live-verification.json` | **用生产函数逐格复核：435 格 / 0 不一致** | D09 |
| `evidence/02-read-side-policy-paths.md` | **策略摘要**（7 个读侧过滤点 + 5 类 fail-closed） | **D06** |
| `evidence/03-l-axis-ambiguity.md` | L0/L1/L2 三套口径辨析 | D10 |
| `evidence/01-milvus-v2-governance-dimension-probe.log` | 恒空实例实测 | A03、D06 |

## 3　授权矩阵（核心交付）

### 3.1　矩阵规模与判定分布

主体数：15 用户 + 2 角色 + 5 缺失角色码 = **22 主体**；层：L0（8 个数据源）/ L1 / L2；域：5 个数据域；业务对象：10 个 ⇒ **726 格**。

| 判定 | 格数 | 占比 |
|---|---:|---:|
| ✅ 已授权 | 396 | 54.5% |
| ⛔ 未授权 | 145 | 20.0% |
| ⚠️ **无法判定** | **185** | **25.5%** |
| └ 缺角色码 | **165** | 22.7% |
| └ 缺 `source_table` 绑定 | 20 | 2.8% |

### 3.2　「无法判定」的构成（下游最需要知道的一件事）

| 来源 | 格数 | 具体 | 谁能解 |
|---|---:|---|---|
| **缺角色码** | **165** | 5 个业务签核角色码（`purchaser` / `legal` / `security_officer` / `data_steward` / `session_product`）× 33 格（8 数据源 L0 + 5 域 L2 + 10 业务对象 × 2 层） | **平台管理员 + 业务负责人**（D01 `B03-ROLE`） |
| **缺 `source_table` 绑定** | 20 | 2 个业务对象（`PR` 的 `header_class_id` 为 NULL；`ZZ_DEMO_OBJ` 的 header class `ZZ_DEMO_CLS` 的 `source_table` 为空）× 10 个非 admin 主体 | **本体建模 / 数据治理**（补 header class 与 `source_table`） |

⚠️ 缺 `source_table` 的两格**刻意不判「未授权」**——召回层对空 `source_table`
是**保留不误杀**（`recall_datasource_filter.py:160-166`），判「未授权」会与生产行为不符。

### 3.3　角色码层结论（**角色 ≠ 授权**，必须逐身份读）

| 角色码 | 绑定用户 | L0 | L1（表级） | L2（域/业务对象） |
|---|---|---|---|---|
| `admin` | 6 | 全 8 源可见 | **全表旁路**（10 业务对象全授权） | **全部 5 域 + 10 业务对象可见** |
| `user` | 5 | 全 8 源可见 | 36 张表授权；建模 scope 20 表中 **14 张** | 域/业务对象可见性**因成员组织而异** |

⚠️ **`user` 角色的 L2 行是「成员并集上界」，不是任一成员的实际结论**。逐身份实测：

| 用户 | 组织 | 可见域 | 可见业务对象 | L1 授权表数 |
|---|---|---|---|---|
| `demo_procurement` | procurement | `PROCUREMENT` | 10 / 10 | 36 |
| `demo_quality` | quality | `QUALITY` | **0 / 10** | 36 |
| `demo_finance` | finance | **无**（`finance` 不是任何域的主组织） | **0 / 10** | 36 |
| `demo_data` | data | `PRODUCT` | **1 / 10**（仅 `PR`，附域） | 36 |
| `CG004` | procurement | `PROCUREMENT` | 10 / 10 | **37**（36 角色 ∪ 17 用户，去重后 37） |
| `nouser`（无角色） | procurement | `PROCUREMENT` | 10 / 10 | **0**（无任何授权 ⇒ L1 全未授权） |
| `smoke_p4` / `test_onboard` / `wf_submitter` | 无 | 无 | 0 / 10 | 0 |
| `admin` / `sunql` / `adminuser` / `smoke4a_admin` / `smoke4a_reviewer` / `smoke_v12` | 任意 | 全 5 域 | 10 / 10 | 全表旁路 |

⇒ **`roles` 表里没有的角色码 ≠ 没有授权**：`nouser` 虽无角色，但有组织
⇒ L2 可见 10 个业务对象；`demo_finance` 有组织但该组织不是任何域的主组织
⇒ L2 可见 0 个。**授权是「角色 ∪ 组织 ∪ 用户」三主体并集，不是角色码单轴。**

### 3.4　密级矩阵（D01 `B03-L2` 硬阻断的量化）

| 主体 | L0 | L1 | L2 | L3 |
|---|---|---|---|---|
| admin 角色 6 人 | ✅ | ✅ | ✅ | ✅ |
| 其余 9 人（含 4 个无角色） | ✅ | ✅ | ⛔ | ⛔ |
| 5 个缺失角色码 | ⚠️ 无法判定（20 格） | ⚠️ | ⚠️ | ⚠️ |

⚠️ **实测新事实**：`document_catalog.security_level` 的 CHECK 约束只允许
`L1/L2/L3`，`document_catalog` 实测 L0 = **0 行** ⇒
`document_clearance` 常量里的 **`L0` 是死档位**，永远不命中任何文档行；
`CLEARANCE_DEFAULT = ["L0","L1"]` 的实际效果是「只放行 L1」。

## 4　检索分母对账（核心交付：分母是谁）

### 4.1　四套分母，不可混用

| 口径 | 数值 | 是什么 | **不是什么** |
|---|---|---|---|
| ① **候选集** | **16 候选 / 10 表 / 9 列** | `modeling_run#1` 的 16 条候选的 `source_refs` 去重 | ❌ 不是授权集 |
| ② **建模 scope ∩ 授权快照** | **20 表 / 848 列** | `modeling_run.table_names` ∩ `metadata_snapshot#7`（快照物理规模是 228 表 / 10187 列） | ❌ 不是授权后可见集 |
| ③ **授权后可见集**（候选表口径） | **admin 10 / 普通 7 / CG004 7** | 候选集 ∩ 该身份的 L1 有效授权表集 | ❌ 不是 ①② |
| ④ **召回可见集**（本体类口径） | **admin 214 / 普通 34 / CG004 35** | live 本体类 234 → 跨源过滤 → 表 ACL 过滤 | ❌ 不是候选集 |

⚠️ **D01 口径复核**：真值域（`T_PO` / `T_PO_ITEM` / `T_SUPPLIER`）与
授权快照域（DW/ADS/DIM）**表级重叠 = 0** ⇒ **两个宇宙，不可相减**。
本包独立重算结果与 D01 一致。**唯一同粒度可作覆盖率的读数**：
候选覆盖 scope 20 表中的 **10 张**（未覆盖 10 张）、9 列。
**禁止**产出「868 项里漏了 839 列」这类跨粒度相减句式。

### 4.2　候选集随身份漂移（复现 D01 `B03-CAND-VIS`）

| 身份 | 候选集可见表 | 不可见的候选表 |
|---|---:|---|
| `admin` | **10 / 10** | — |
| `demo_procurement`（ROLE user） | **7 / 10** | `DIM_DATE` / `DWD_ARRIVAL_NOTICE_LINE` / `DWD_COST_REDUCE_INV_DTL` |
| `CG004`（ROLE user ∪ USER 自身） | **7 / 10** | 同上（CG004 额外的 17 张表**不覆盖**这 3 张） |

⇒ **正式评测身份未定 ⇒ 建模覆盖率不可比**。用 admin 跑完不能声称普通身份覆盖。

### 4.3　「过滤后恒空」的三种形态与实测

| 形态 | 语义 | 本包实测 |
|---|---|---|
| **恒空 · 治理维度全空** | Milvus v2 行在但 `domain_codes`/`org_codes`/`entity_type` 全空 ⇒ 带过滤的召回恒空（fail-closed） | ✅ **生产实测命中**：`metric` 12 物理行 / **0 带维度**；`docker logs qa-backend` 已报 `🚨 …治理维度全空：{'metric': 12}` |
| **恒空 · 作用域声明为空** | 调用方声明了作用域但各维度取值为空 ⇒ deny-all | 代码有实现（`scope_denied`），**本包无实例** |
| **恒空 · 授权集收窄** | 候选集非空但授权后集为空 | **无实例**：三身份候选集授权后仍有 7–10 张表 |

⇒ **「分母为 0」必须区分成因**——三种的责任人和修法完全不同：
维度全空 ⇒ 回填脚本；作用域声明 ⇒ 调用方；授权收窄 ⇒ 授权名单。

### 4.4　失败清单（无法核对的部分）

| # | 无法核对的内容 | 缺什么 | 谁能解 | 证据 |
|---|---|---|---|---|
| **F1** | **法务 / 采购 / 安全权限 / 数据口径 / 会话产品 五类身份的授权关系**（165 格） | 5 个业务角色码 + 可登录账号 + 绑定组织 + 有效期 | **平台管理员 + 业务负责人** | `authorization-matrix.csv` 中 `subjectType=REQUIRED_ROLE_MISSING` 的 165 行 |
| **F2** | **密级 L2 / L3 的可见范围**（`DOC-EVAL-002` 等原件） | `compliance_officer` / `restricted_viewer` 角色码，或 `l3_acl` 白名单行，或 `restricted_access=true` 用户 | **安全负责人 + 法务** | `clearance-matrix.csv`；`l3_acl` = 0 行、`restricted_access` 全 false |
| **F3** | **撤权后重放不能取回旧证据** | ①「撤权身份」这一角色码；② 一次真实的授权写（当前 `permission_policy_version.version = 0` ⇒ 从未 bump 过）；③ 写授权行的权限 | **平台管理员**（授权写路径）+ B04 | `baseline.md` N1；`verification.md` 缺陷 D-B03-04 |
| **F4** | **建模漏报分母对齐（O-14）** | 一份**版本化真值名册**（覆盖授权快照的表/列/外键/规则/指标，写明纳入/排除依据），注入 `modeling_baseline.buildBaseline(truth=...)` | **业务建模人员 + C4** | `o14-granularity-recheck.json`：表级重叠 = 0 |
| **F5** | **正式评测身份口径** | 书面指定用 admin 还是普通用户，以及该身份下的候选集口径 | **业务建模人员 + C4** | §4.2：10 vs 7 |
| **F6** | **`PR` / `ZZ_DEMO_OBJ` 的表级授权**（20 格） | 这 2 个业务对象的 `header_class` 与 `source_table` 绑定 | **本体建模 / 数据治理** | §3.2 |
| **F7** | **除 ds=1 外 7 个数据源的表级授权** | 那 7 个源的 `table_acl_enabled` 开关与授权行 | **B05 / B06**（三库验收） | 缺陷 D-B03-06 |
| **F8** | **`business_object_release_publication` 存量行的真实语义** | 存量行恒空 = **未知**（不是「未发布」）；`published_release_id` 全 NULL | **业务侧**（补发布动作或书面确认未知） | 0235 迁移注释明确禁止回填 |
| **F9** | **5 处读侧（召回/生成/引用/历史/导出）的端到端实测** | LLM 凭证 + 会话 + 真实请求；本包为只读准备 | **B06 / B07 / D05**（授权实测窗口） | `tasks.md` §3 |

## 5　策略摘要（D06 要的「读侧在哪里过滤、fail-closed 在哪些点」）

| # | 过滤点 | 过滤什么 | fail-closed？ | 位置 |
|---|---|---|---|---|
| **R1** | **执行层（唯一安全边界）** | SQL 引用表 ⊆ 有效授权表集 | ✅ 是（503 / 403） | `data_access_guard.py:163-315` |
| **R2** | 召回层表 ACL（纵深第二层） | 本体类候选按 `source_table` 收敛 | ❌ **fail-open**（但必须披露 `tableAclFiltered`/`tableAclSkipped`） | `recall_datasource_filter.py:189-330` |
| **R3** | 召回层跨源过滤 | 候选类 `source_table` ∈ `schema_cache` 清单 | ❌ fail-open（披露 `no_cache`） | `recall_datasource_filter.py:95-131, 395-425` |
| **R4** | 文档密级过滤 | `document_catalog.security_level ∈ clearance` | ✅ 是（403） | `document_clearance.py:49-86` + 7 个调用点 |
| **R5** | 域 / 业务对象可见性 | `data_domain.primary_org_id → org ∈ user.departments` | ✅ 是（`primary_org_id IS NULL` ⇒ 非 admin 不可见） | `knowledge/permission.py:88-160, 255-303` |
| **R6** | 语义注册表 RAG 闸门 | 有作用域时按治理维度过滤 v2 | ✅ 是（空结果） | `semantic_registry_rag_gate.py:1-56` |
| **R7** | 授权缓存版本绑定 | 版本未变 且 未过 TTL（2.0s） | ✅ 是（版本不可信 ⇒ 读权威库；权威库不可用 ⇒ 503） | `data_permission_service.py:44-48, 107-153` |

**fail-closed 异常对照**：`TableAclUnavailable` 503（scope 缺失 / dsId 不一致 / 元库读失败 /
数据源不存在 / 方言解析失败 / 无 `dbUserId`）；`TableAccessDenied` 403（表不在授权集）；
`PermissionDeniedError` 403（L0 不可见）；HTTPException 403（密级不足）；
**空结果 200**（R6 有作用域但 v2 不可用 / 维度全空 / 作用域为空）。

⚠️ **R2 / R3 是 fail-open** ⇒ **「召回结果里没有某表」不等于「该表未授权」**；
越权由 R1 兜底。⇒ 评估「某身份能看到什么」必须看**执行层口径**，不能只看召回结果。

## 6　本包新发现的缺陷（已登记，须独立跟进）

| # | 缺陷 | 影响 |
|---|---|---|
| **D-B03-01** | `document_clearance` 的 `L0` 是死档位（DB CHECK 只允许 L1/L2/L3） | 口径误导：`CLEARANCE_DEFAULT` 实际只放行 L1 |
| **D-B03-02** | `ROLE user` 的 3 张授权表在 `schema_cache` 中不存在 | 授权行与源目录不一致；该 3 张表既不可见也不可执行 |
| **D-B03-03** | Milvus v2 `metric` 12 行 0 维度 ⇒ 生产 metric 召回**恒空** | metric 类型实体在生产永远召回不到 |
| **D-B03-04** | `permission_policy_version.version = 0` ⇒ 授权写路径从未被调用 | 版本失效路径不可复现；「撤权即时生效」只有执行层路径可证 |
| **D-B03-05** | `visible_roles` 全部 NULL ⇒ L0 恒放行 | L0 层目前无区分力 |
| **D-B03-06** | `table_acl_enabled` 仅 ds=1 = true | 授权面只覆盖 1/8 数据源 |
| **D-B03-07** | `business_object_release_publication` 存量恒空 = 未知 | 「是否已发布」不可从库判 |

## 7　四分类判定（任务书 §2 步骤 2）

| 分类 | 结论 | 依据 |
|---|---|---|
| **不应见却可见** | ✅ **0 例** | 145 格「未授权」均有对应拒绝路径；435 格经生产函数复核零不一致 |
| **真值未覆盖** | ✅ 可判定（沿用 D01 口径） | 表级 0 重叠 ⇒ 不可相减；同粒度读数：10/20 表、9 列 |
| **应见已见** | ⚠️ **不可闭合** | 185 格无法判定；且「应见」的**基准本身缺失** |
| **应见未见** | ⚠️ **不可闭合** | 同上 |

⇒ 按任务书 §3「缺样本或凭据不交正式通过」，本包**不签**后两项的正式结论。

## 8　给下游的三条硬提示

1. **A02 / A03**：**分母先定身份**。admin 10 表 / 普通 7 表 / CG004 7 表；
   候选集（10 表）与授权后可见集（7 表）**不是一回事**。
   用 admin 跑完的覆盖率**不能**代表普通身份。
2. **D06**：矩阵里 **165 格缺角色码 + 20 格缺绑定** ⇒ D06 的授权矩阵验收
   **必然带「待验」**；请勿把空读数当「已核对」。
3. **全体**：`semantic_release` 3 条 ACTIVE、`approval_task` 8 条 APPROVED
   **都不含规则批准语义** ⇒ 引用时必须写「**记录存在 ≠ 已批准**」。

## 9　纪律自查

| 项 | 状态 |
|---|---|
| 只读 5433（仅 SELECT，工具内置护栏） | ✅ |
| 不写 5433 / 5434 / Milvus | ✅ |
| 不改生产代码 / CI / `.github/workflows/` | ✅ |
| 不代签 / 不发布 / 不合并 / 不推 main / 不开 PR | ✅ |
| 密钥脱敏（产物无口令/token/api_key/secret） | ✅ |
| 证据可复核（每格带判定函数 + 表名 + 条件） | ✅ |
| 「记录存在」≠「已批准」 | ✅ |
| 未跑 pytest（并行纪律；本包不改产品代码） | ✅ |
| 只提交本包目录 | ✅ |
