# Q4-B03 · 方案（设计）

任务：Q4-B03 授权快照、真实角色与检索分母对账 ｜ 2026-12-31 ｜ 候选 `84167252`

## 1　本包要解决什么

任务书 §4 交下游四件东西：**授权矩阵**、**策略摘要**、**失败清单**（+ 检索分母对账）。
上游 D01 已把「授权盘点」做完并交来事实，本包**不重做盘点**，只做三件 D01 明确交出来的事：

1. 把 D01 的散点事实（2 个角色码、54 行表授权、3 类主体）**做成可逐格核对的矩阵**；
2. 把「检索结果数 vs 授权集数」的口径**拆开**，明确**分母是谁**；
3. 把**无法核对的部分**列成失败清单，指明缺什么、谁能解。

## 2　关键设计决策

### D1　授权矩阵的「层」怎么定义（L0/L1/L2）

**问题**：任务书说「真实角色 × 数据域 × 业务对象 × L0/L1/L2」。仓内 `L0/L1/L2`
至少有**三套并存的含义**，直接取任一套都会误导下游：

| 口径 | 定义 | 出处 | 是否适用于本矩阵 |
|---|---|---|---|
| (a) 数据权限纵深层 | L0 = 数据源可见性；L1 = 表级 ACL | `Harness/wiki/data-permission.md:5`、`backend/app/services/recall_datasource_filter.py:15-17` | ✅ **采用** |
| (b) 文档密级 | L0/L1/L2/L3 = 文档安全等级 | `backend/app/domain/enums.py:375-380`（**只有 L1/L2/L3**）、`backend/app/services/document_clearance.py:29-31`（代码里多一个 `L0`） | ✅ **单独成矩阵**（见 D2） |
| (c) R18 验收链分层 | L1 = 应用层；L2 = 建模/规则/发布层；L3 = 反馈层 | `Harness/changes/2026-12-27-v152-r18/chain-index.csv:2,5-9` | ❌ **不适用**（它是验收链分层，不是授权层；且**没有 L0**） |

**决策**：本包**同时**产出两张矩阵，**明确分开**，不混用：

- `authorization-matrix.csv` —— 授权层口径 (a)：**L0 数据源可见性 / L1 表级 ACL / L2 域与业务对象可见性**；
- `clearance-matrix.csv` —— 密级口径 (b)：**L0/L1/L2/L3 文档安全等级**。

口径 (c) 在 `evidence/03-l-axis-ambiguity.md` 留档，说明它为何不适用于授权矩阵。

### D2　L1「表级 ACL」的判定对象 = 业务对象的 `source_table`

`business_object.header_class_id → ontology_class.source_table` 是业务对象**唯一**
能落到物理表的路径（`backend/app/domain/models.py:644-708`）。
⇒ L1 格的判定 = 「该业务对象 header class 的 `source_table` 是否 ∈ 该主体的有效授权表集」。

⚠️ 2 个业务对象**没有** `source_table`（`PR` 的 `header_class_id` 为 NULL、
`ZZ_DEMO_OBJ` 的 header class `ZZ_DEMO_CLS` 的 `source_table` 为空）
⇒ 这两格判 **`无法判定（缺 source_table 绑定）`**，**不判「未授权」**——
因为召回层对空 `source_table` 是**保留不误杀**（`recall_datasource_filter.py:160-166`），
判「未授权」会与生产行为不符。

### D3　L2「域可见性」的主体是**用户**而不是**角色**

`resolveKnowledgeScope` 用的是 `user.departments`（组织 code 集合），
**不是** `user.roles`（`backend/app/services/knowledge/permission.py:255-303`）。
⇒ **同一个角色码的不同用户，域可见集不同**（实测：`demo_quality` 只可见 `QUALITY`，
`demo_procurement` 可见 `PROCUREMENT`）。

⇒ 矩阵因此**同时**出 USER 行与 ROLE 行；ROLE 行明确标注是**成员并集上界**，
**逐身份结论以 USER 行为准**。

### D4　矩阵判定用**生产函数本身**校验，而不只靠重算

`q4b03_reconcile.py` 按源码口径重算矩阵；`q4b03_verify_against_live.py`
**直接调用仓库里真正的判定函数**（`resolveKnowledgeScope` /
`buildClearanceFilter` / `DataPermissionService.resolveEffective`）连同一个只读库，
把真实输出与矩阵逐格比对。

⇒ 实测 **435 格、0 不一致**（`artifacts/live-verification.json`）。
这样矩阵不是「我的理解」，而是「生产代码的输出」。

### D5　分母必须拆成三套口径，不可混用

「检索结果数」这个数字在不同层对应**不同的分母**，混用就是 D01 提醒过的
「跨粒度相减」错误的变体：

| 口径 | 数值 | 是什么 | 不是什么 |
|---|---|---|---|
| ① **候选集** | 16 候选 / 10 表 / 9 列 | `modeling_run#1` 的 16 条候选的 `source_refs` 去重 | **不是**授权集 |
| ② **建模 scope ∩ 授权快照** | 20 表 / 848 列 | `modeling_run.table_names` ∩ `metadata_snapshot#7` | **不是**授权后可见集 |
| ③ **授权后可见集** | admin 10 表 / 普通 7 表 / CG004 7 表 | 候选集 ∩ 该身份的 L1 有效授权表集 | **不是**①② |
| ④ **召回可见集** | admin 214 / 普通 34 / CG004 35（类） | live 本体类 → 跨源过滤 → 表 ACL 过滤 | **不是**候选集 |

⇒ **凡以 ① 或 ② 当分母的覆盖率读数，都不是「授权后可见覆盖率」。**

### D6　O-14 沿用 D01 已改写的「不可相减」口径

D01 已把 O-14 改写为「真值域与授权快照域**表级零重叠** ⇒ 两个宇宙，不可相减」。
本包**独立重算**该重叠数（结果一致 = 0），并**只给同粒度覆盖读数**，
**禁止**产出「868 项里漏了 839 列」这类跨粒度相减句式。

### D7　「过滤后恒空」要区分三种形态

| 形态 | 语义 | 本包实测 |
|---|---|---|
| **恒空 · 维度全空** | Milvus v2 行在但治理维度全空 ⇒ 带过滤的召回恒空（fail-closed） | ✅ **生产实测命中**：`metric` 12 物理行 / 0 带维度；`docker logs qa-backend` 已报该错误 |
| **恒空 · 作用域为空** | 调用方声明了作用域但各维度取值为空 ⇒ deny-all | 代码有实现（`semantic_registry_rag_gate.py` `scope_denied`），本包**无实例**（无调用方传空作用域） |
| **恒空 · 授权集收窄** | 候选集非空但授权后集为空 | **无实例**：三个身份候选集授权后仍有 7–10 张表 |

⇒ 「分母为 0」必须区分是**授权收窄**、**作用域声明**还是**维度缺失**——
三者的责任人和修法完全不同。

## 3　数据流

```
只读共享库 5433/qa_metadata（SELECT only）
  │
  ├─ roles / users / user_roles / user_organizations
  ├─ data_permission_grant（54 行）  ──┐
  ├─ data_source（visible_roles / table_acl_enabled）│
  ├─ data_domain / business_object / business_object_domain │
  ├─ l3_acl / users.restricted_access ─┐                 │
  ├─ modeling_run / modeling_candidate / metadata_snapshot │
  └─ schema_cache ──────────────────┐  │                 │
                                    ▼  ▼  ▼                 ▼
                          q4b03_reconcile.py（按源码口径重算）
                                    │
                                    ├─ authorization-matrix.csv（726 格）
                                    ├─ clearance-matrix.csv（80 格）
                                    ├─ retrieval-denominator.json
                                    ├─ o14-granularity-recheck.json
                                    └─ real-roles.csv / authz-snapshot.json
                                    │
                                    ▼
              q4b03_verify_against_live.py（调生产函数复核）
                                    │
                                    └─ live-verification.json（435 格 / 0 不一致）
```

## 4　产出物清单

| 文件 | 内容 | 下游 |
|---|---|---|
| `artifacts/authorization-matrix.csv` | 授权矩阵 726 格（主体 × 层 L0/L1/L2 × 域/业务对象） | **D06 授权矩阵** |
| `artifacts/clearance-matrix.csv` | 密级矩阵 80 格（主体 × L0/L1/L2/L3） | D06、A04/D05 |
| `artifacts/real-roles.csv` | 真实角色 + 缺失角色码 | A02、A03、D06 |
| `artifacts/authz-snapshot.json` | 一次性授权快照（无凭据字段） | D01 回写、D06 |
| `artifacts/retrieval-denominator.json` | 三套分母口径 + 召回链逐层可见数 | **A02、A03** |
| `artifacts/o14-granularity-recheck.json` | O-14 同粒度复核 | D03、A02 |
| `artifacts/live-verification.json` | 用生产函数逐格复核的结果 | D09 验收 |
| `evidence/01-milvus-v2-governance-dimension-probe.log` | 恒空实例实测 | A03、D06 |
| `evidence/02-read-side-policy-paths.md` | 策略摘要（读侧过滤点 + fail-closed） | **D06 策略摘要** |
| `evidence/03-l-axis-ambiguity.md` | L0/L1/L2 三套口径的辨析 | D10 归档 |

## 5　不做的事（明确边界）

| 不做 | 原因 |
|---|---|
| 不建角色、不改授权行 | 派单硬规则：生产写入不在本批授权内；D01 `B03-ROLE` 的解除条件在平台侧 |
| 不改 `document_clearance` 的 `L0` 死档位 | 属产品缺陷，须单独立项；本包只**记录**（`baseline.md` N9） |
| 不回填 `business_object_release_publication` | 0235 明确「不回填：存量行恒空 = 未知」 |
| 不用 admin 身份跑一遍就声称普通身份覆盖 | D01 `B03-CAND-VIS` 明令；本包三身份分别算 |
| 不跑 pytest | 并行纪律：同机并行跑 pytest 会假红；本包是只读 SQL 核对，不涉及代码改动 |
| 不代签、不自动发布、不合并、不推 main、不开 PR | 派单硬规则 |
