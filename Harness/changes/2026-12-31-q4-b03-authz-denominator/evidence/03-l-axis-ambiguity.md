# Q4-B03 证据 · 03 「L0/L1/L2」轴的三套并存口径与本包取舍

日期：2026-12-31 ｜ 方法：读仓库源码与 Harness 归档（只读）｜ 候选 SHA `84167252`

## 0　为什么要单独留这份

任务书 Q4-B03 写「真实角色 × 数据域 × 业务对象 × **L0/L1/L2** 的授权关系」。
仓内 `L0/L1/L2` **至少三套并存含义**，直接取任一套都会让下游（A02 / A03 / D06）
读错矩阵。**本包不替下游猜**，而是把三套都写清楚，并说明本包采用哪套、为什么。

## 1　三套口径

### (a) 数据权限纵深层 —— **本包 `authorization-matrix.csv` 采用**

| 层 | 含义 | 判定入口 | 出处 |
|---|---|---|---|
| L0 | 数据源可见性 | `datasource_service.isDatasourceVisible` | `backend/app/services/datasource_service.py:71-96` |
| L1 | 表级 ACL | `data_permission_service.resolveEffective` → `data_access_guard._assertLegacyMode` | `backend/app/services/data_permission_service.py:88-126`；`backend/app/services/data_access_guard.py:257-315` |
| L2 | 域 / 业务对象可见性 | `knowledge/permission.resolveKnowledgeScope` | `backend/app/services/knowledge/permission.py:255-303` |

口径的仓内权威描述：`Harness/wiki/data-permission.md:5`
（`控制灰度；L0 数据源可见性（visible_roles）同时在服务端强制`）、
`Harness/wiki/data-permission.md:60`
（`L0 可见性 → 开关关闭 ⇒ 放行 → 开关开启 ⇒ 表 ⊆ 授权集`）、
`backend/app/domain/models.py:2821-2823`
（`表级 ACL（L1）与数据源可见性（L0）对定时任务同样生效`）。

**为什么它适用于本矩阵**：任务书同时点名「数据域」和「业务对象」——
这两者**只在 L2 层有判定入口**（`deriveVisibleDomains` / `deriveEntityTypes`）；
而 L0/L1 是表与数据源粒度。故本包把三层并列成矩阵的 `layer` 列。

### (b) 文档密级 —— **本包 `clearance-matrix.csv` 单独成矩阵**

| 项 | 值 | 出处 |
|---|---|---|
| 枚举 | `DocumentSecurityLevel` = **L1 / L2 / L3**（无 L0） | `backend/app/domain/enums.py:375-380` |
| DB 约束 | `ck_document_security_level`：`security_level IN ('L1','L2','L3')` | `backend/app/domain/models.py:2473-2474` |
| 代码常量 | `CLEARANCE_ALL = ["L0","L1","L2","L3"]`、`CLEARANCE_RESTRICTED = ["L0","L1","L2"]`、`CLEARANCE_DEFAULT = ["L0","L1"]` | `backend/app/services/document_clearance.py:29-31` |
| 判定规则 | admin OR `compliance_officer` OR `l3_acl` 有行 ⇒ 全密级；`restricted_access` OR `restricted_viewer` ⇒ L0/L1/L2；默认 ⇒ L0/L1 | `backend/app/services/document_clearance.py:49-86` |
| 调用点 | 文档列表 / 详情（403）/ 按编号（403）/ RAG 检索 / 历史 / 首页统计 / 本体画布详情 | `backend/app/services/document_service.py:504,535,572`；`rag_service.py:502-504`；`history_visibility.py:344`；`home_dashboard_aggregate.py:187`；`ontology_canvas_detail_service.py:207` |

⚠️ **本包实测的新事实**：代码常量里的 **`L0` 是死档位**——
`document_catalog.security_level` 的 CHECK 约束只允许 `L1/L2/L3`，
`document_catalog` 实测 75 行分布 = L1 49 / L2 15 / L3 11，**L0 = 0 行**。
⇒ `CLEARANCE_DEFAULT = ["L0","L1"]` 的实际效果是「只放行 L1」。

**为什么它必须单独成矩阵**：它与授权层 (a) **正交**——
一个主体可以在 L0 层被拒（表无权）但在密级 L1 层被放行，反之亦然。
混在一张表里会产生「L0/L1/L2 一栏到底」的歧义。

### (c) R18 验收链分层 —— **不适用于授权矩阵**

| 层 | 含义 | 出处 |
|---|---|---|
| L1 | 应用层（采购只读应用：管理员发布 → 普通用户使用 → 撤权），步骤 L1.01–L1.06 | `Harness/changes/2026-12-27-v152-r18/chain-index.csv:2` |
| L2 | 建模/规则/发布层（发现源→AI 建模→候选审阅；RULE 候选→规则草稿→人工审阅/发布→绑定/生效；本体候选→草稿三入口→审阅/发布→投影/恢复；40 题 × 4 模式评测），步骤 L2.01–L2.06 | `Harness/changes/2026-12-27-v152-r18/chain-index.csv:5-9` |
| L3 | 反馈层（错答→反馈→质量案例→整改→复检→复发），步骤 L3.01–L3.06 | `Harness/changes/2026-12-27-v152-r18/chain-index.csv:9` |

**为何不适用**：

1. 它是**验收链分层**（哪一步属于哪条链），不是**授权层**；
2. 它**没有 L0**（`grep -rn "L0" Harness/changes/2026-12-27-v152-r18/` 为空）；
3. 它**不进数据库**——`ontology_class` 无 `level` 列
   （`backend/app/domain/models.py:265-344` 的列清单里没有），
   层号只存在于 CSV 台账的 `path` 列与 markdown 里；
4. 第四批把它**重编号**成 Q4 任务号（`docs/1230/.../00_总控与派单顺序.md`）：
   `Q4-D03 L2真实建模与规则联验准备`、`Q4-D05 L2建模、规则与发布实测`、
   `Q4-D06 L1采购与生产双应用三端联验`、`Q4-D07 L3反馈、复测与问题双向追踪`。

⇒ **不把 R18 分层混进授权矩阵**，避免下游误以为「某格属于 L2 验收链」。

## 2　本包矩阵里「层」列的取值

`authorization-matrix.csv` 的 `layer` 列只会出现 `L0` / `L1` / `L2`，
**其含义恒为口径 (a)**（见每行 `evidence` 列里写出的判定函数名）。
`clearance-matrix.csv` 用 `clearanceLevel` 列（L0/L1/L2/L3），含义恒为口径 (b)。

## 3　顺带发现的其它 L 编号（避免下游再次撞车）

| 编号 | 含义 | 出处 |
|---|---|---|
| `ROUTING_LAYER_L1..L4` | 聊天路由分层（L1 单轮 SQL 直答 / L2 多轮 / L3 多步持久化 / L4 Agent Loop） | `backend/app/services/chat_constants.py:22-30` |
| `KNOWLEDGE_AUTHORITY_LEVELS` L0–L5 | Wiki 数据精度权威轴 | `backend/app/domain/wiki_models.py:66-67` |
| Milvus `metric_type="L2"` | 向量索引**距离度量**（不是治理等级） | `backend/app/infrastructure/milvus_client.py:83,225` |
| L1–L6 六级权限规划 | **仅是提案文档**，未实现 | `docs/1211/QA-System 企业级 AI 底座能力评估与升级规划 V0.1.md:476-483` |
| 成熟度 L1/L2/L3 | 战略文档 | `docs/update/1109/设计目标1109.md:411-413` |

## 4　本包的取舍，一句话

> **L0/L1/L2 在授权矩阵里 = 数据源可见性 / 表级 ACL / 域与业务对象可见性**；
> **L0/L1/L2/L3 在密级矩阵里 = 文档安全等级**；
> **R18 的 L1/L2/L3 = 验收链分层，与授权无关，不进矩阵**。
