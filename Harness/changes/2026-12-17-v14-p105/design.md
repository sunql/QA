# P1-05 · 本体数据知识融合 · design

## 1. 核心检查点的结论：**两条审核路径是否都约束运行态**

任务书 §2 点名：「**先查清两条审核路径是否都约束运行态，不能单凭关系记录存在认定已批准**」。
本包把它拆成「审核路径清单」+「运行态消费面」+「来源可证性」三问，逐问取证。

### 1.1 审核路径清单（仓内共 **3** 条，其中 **2** 条是「关联/依赖审核」）

| # | 路径 | 入口 | 审核对象 | 终态产物 | 审计 |
|---|---|---|---|---|---|
| **A** | **文档关联审核** | `POST /api/v1/document-relations-review/{id}/review`（`getAdminOnlyActor`） | `document_entity_relation_candidate`（PENDING/ACCEPTED/REJECTED） | ACCEPT ⇒ 写 `document_entity_relation`（**生效关联表**） | **零行**（V37 未批准，未补） |
| **B** | **合同条款审核** | `POST /api/v1/contract-clauses/{id}/review`（`getAdminOnlyActor`） | `contract_clause_candidate`（CANDIDATE/NEEDS_EVIDENCE/ACCEPTED/REJECTED/MERGED） | ACCEPT ⇒ Neo4j `Fact` 节点 + `EVIDENCED_BY` 证据边 | **全留痕**（APPROVE/REJECT + actor + departments + note）+ 四眼 |
| C | **本体发现提案**（治理面） | `POST /api/v1/ontology-discovery/proposals/{id}/review`（`requireAdmin`） | `discovery_proposal`（DRAFT/IN_REVIEW/APPROVED/REJECTED/PUBLISHED） | APPROVED ⇒（须再 publish）`semantic_release` ACTIVE | 全留痕（`entity_type="discovery_proposal"`） |

⚠️ 路径 C **不产生任何文档关联**（`discovery_proposal_service` 只写
`discovery_proposal` / `discovery_review`；提案载荷是语义清单
`classes/joins/metrics/kpis`，**结构上无法表达 (文档 × 实体 × 关系类型) 三元组**）
⇒ 它不是「关联审核路径」，是**治理面发布路径**。本包不把它算进「两条」。

### 1.2 问一：两条路径的**非批准态**是否都约束运行态？⇒ **是**

- **路径 A**：候选态（PENDING / REJECTED）**不写** `document_entity_relation`
  ⇒ 运行态（`relation_access.resolveEffectiveRelations` → `document_search` 的
  `entityKeys` 过滤与 `related_entities` 回填）读不到它。
  另：候选行与生效行**分表**，表名即语义（`document_entity_relation_candidate`
  的 docstring 明确「低置信候选**不参与**检索定位，人工 ACCEPT 后才转正」）。
- **路径 B**：非 ACCEPTED 候选**不产生** Fact 节点 ⇒ `graph_route` 直读 Neo4j
  时看不到它；`contract_regraph_service.rebuildDocumentFacts` 只重放
  `status='ACCEPTED'` 且属当前发布版本的候选 ⇒ 重建也不会把非批准态放进图。

### 1.3 问二：**能不能单凭「关系记录存在」认定「已批准」？** ⇒ **不能**（这是本包的关键结论）

`document_entity_relation` 的**唯一约束**是
`(document_id, entity_type, entity_key, relation_type)`，
**没有来源列、没有审核列、没有版本列** ⇒ 下面三条写入口产出的行**逐字相同**：

| 写入口 | 代码位置 | 是否经过审核 |
|---|---|---|
| 人工维护 | `document_service.createRelation`（`POST /api/v1/documents/relations`） | **否** |
| 高置信自动转正 | `document_relation_extraction_service._writeAutoRelation`（confidence ≥ `AUTO_RELATION_THRESHOLD`） | **否** |
| 候选复核 ACCEPT | `document_relation_extraction_service.reviewRelationCandidate` | **是** |

⇒ 盘点只能**反推**出「复核过」（生效行与一条 `ACCEPTED` 候选三元组逐字相同），
其余全部落进 `UNATTRIBUTED` 桶（人工 ∪ 自动，**不可再分**）。
本包据此在 `relation_inventory` 给出「**来源可证 / 来源不可证**」两桶，
**不把 `UNATTRIBUTED` 说成「已批准」**。

⇒ **C4 的第二问（撤销）**：
- 路径 A 的「撤销」= 删除生效行（`deleteRelation` / `deleteDocument`）⇒ 可撤销；
  但 `deleteRelation` **不写审计**（`updateRelation` 写）⇒ 撤与不撤**都不可追**。
- 路径 B 的 ACCEPT 是**终态**（`_assertDecidable`：非 `CANDIDATE`/`NEEDS_EVIDENCE`
  一律 409）且**没有 fact 撤销 API** ⇒ 「撤销项不对普通查询生效」在路径 B
  **无实现**（**能力缺失**，不是 bug）。本包登记，不擅自加撤销流程（属 V37 范畴）。

### 1.4 问三：运行态**本身**有没有旁路？⇒ **有一处，已修**

**人工维护入口可绕过复核**：此前 `POST /api/v1/documents/relations` 不看候选队列 ⇒
同一个三元组只要还有**未决（PENDING）**候选，就能被直接写进生效表 ⇒
**未审项对普通查询生效**（违反 T03 完成判据第 1 句）。

⇒ **本包最小修法**：`createRelation` 增加统一状态检查
（`relation_access.assertNoPendingCandidate`）⇒ 同三元组有未决候选 ⇒ **409**。
- 只挡 `PENDING`，**不挡 `REJECTED`**：拒绝本身**不产生**生效行（拒绝项不生效由
  「拒绝不写生效表」保证）；而仓内既有设计允许被拒三元组**重新抽取进队**为新
  PENDING ⇒ 若人工维护也一并挡死，该三元组将**再无任何**生效路径（死胡同）。
  ⇒ 挡 PENDING 即已满足「未审不得生效」，且不制造死胡同。

### 1.5 附带的第二个真实缺口：删文档后**候选成孤儿**

`document_entity_relation_candidate`（迁移 0200）**无 FK 到 `document_catalog`**
⇒ `deleteDocument` 只清生效关联、不清候选 ⇒ 孤儿候选被复核通过后
`createRelation` **不校验文档是否存在** ⇒ 为**已不存在的文档**写出生效关联。
⇒ **本包最小修法**：`deleteDocument` 在同一事务内连带清候选。

### 1.6 安全评审复审后追加的最小修改（2026-12-19）

| 编号 | 口径 / 结论 | 落地文件 |
|---|---|---|
| **H1** | 「是不是业务对象」必须查 `business_object` 注册表（可运行时创建 `QUOT`/`PR` 等），不得写死 `BUSINESS_ENTITY_TYPES`；未注册类型 fail-closed | `relation_access` / `document_search` / `relation_inventory` / `relation_impact` |
| **H2 / M5** | 写面与读面同一口径：`GET/PUT/DELETE /documents/relations/{id}`、`POST /documents/relations` 均校验目标文档可见（不可见 ⇒ 404，不确认存在性）；目标下拉拒绝不可见类型（422） | `api/v1/documents.py`、`document_service.py`、`relation_access.py` |
| **M1** | 未知密级 ⇒ 不可见（fail-closed，与 `clause_evidence._accessByDocument` 同口径） | `relation_access.isLevelVisible` |
| **M2** | 授权列表/计数过滤下推 SQL（JOIN catalog + 密级/开关 + 类型白名单）；计数独立 `count()`（不被 1000 上限截断）；`resolveEffectiveRelations` 按 `documentIds` 收窄 | `relation_access.py` |
| **M3** | `PendingCandidateConflict` 独立异常类型，复核路径显式上抛（409，事务回滚）⇒ 不出现「候选 ACCEPTED 却无生效关联」 | `relation_access.py`、`document_relation_extraction_service.py` |
| **M4** | 同步 Neo4j 调用放线程池（`asyncio.to_thread`），补偿不阻塞事件循环 | `relation_reconcile.py` |
| **L1** | C3 `visitedNodes` 按**节点集合**去重扣减被裁剪节点（只扣已计入 nodeCount 的节点） | `relation_impact.py` |
| **L2** | 409 文案不带内部 `candidateId`（只进服务端日志） | `relation_access.py` |
| **L3** | 关系报告导出 CSV / `C3-contract.json` 以 `0600` 权限写出 | `scripts/p105_relation_report.py` |
| **L-P105-1** | 注册表为空时口径不可判定 ⇒ 保持「不收窄」并登记（不新增开关） | `relation_access.py` |

⚠️ M3 的触发态（同三元组两条 PENDING 候选）在正常 schema 下被部分唯一索引
`uq_doc_rel_candidate_pending (document_id, entity_type, entity_key) WHERE status='PENDING'`
拦住 ⇒ 属防御性修复（并发/遗留态）；回归用 `monkeypatch` 注入该态验证异常不被吞。

## 2. 模块与职责

| 模块 | 职责 | 对应任务项 |
|---|---|---|
| `app/services/knowledge/relation_keys.py` | 关联键的**纯规则**：更名稳定性、归属段拆分、同号歧义三态、四元组去重口径 | T02 |
| `app/services/knowledge/relation_inventory.py` | **只读**盘点：五入口来源分桶、逐行键形态、六类异常 | T01 |
| `app/services/knowledge/relation_access.py` | **统一服务端状态检查**（生效判定 / 写入口守卫）+ **授权关联查询**（对象权限 ∩ 文档权限） | T03 / T07 |
| `app/services/knowledge/relation_impact.py` | **C3 影响分析**：依赖图、遍历（防环 / 超时 / 预算）、逐条路径、完整性、重验凭据 | T06 |
| `app/services/knowledge/relation_reconcile.py` | 权威库 ↔ 图投影**对账**与**增量**补偿 | T05 |
| `scripts/p105_relation_report.py` | 导出 §6 五件套专项交付（**只读**） | T08 |

## 3. 契约

### 3.1 最小契约映射（任务书 §2「最小契约」）

| 契约项 | 现状 | 本包处置 |
|---|---|---|
| 对象以 code | ✅ `entity_type` = 业务对象码 / 本体类名 / 指标名 | 复用 |
| 类 / 属性 / 指标用原稳定标识 | ⚠️ 键 = **可读名**（非主键 id） | 复用；「改名即改键」已登记 |
| 实例键含来源 / 组织 / 业务主键 / 行号 | ❌ **不存在**（`entity_key` 只到语义键） | **schema 缺口**（§4.1） |
| 文档标识 / 版本 / 片段 / 原文位置分层引用 | ⚠️ 关系只到**文档标识**；版本 / 片段层由 **A03 证据信封**承担 | 复用 A03，不另建证据库 |
| 关联保留类型 | ✅ `relation_type` | 复用 |
| 方向 | ❌ 无方向列 | schema 缺口 |
| 证据来源 | ❌ 无列 | schema 缺口 |
| 审核 | ❌ 无列（只能从候选表反推） | schema 缺口（§4.1） |
| 有效时间 | ❌ 无列 | schema 缺口 |
| 撤销原因 | ❌ 无列 | schema 缺口 |
| 修订 | ❌ 无列 | schema 缺口 |
| PG 是审核与版本权威 | ✅ | 复用 |
| Neo4j 是投影 | ⚠️ 投影**无增量入口**（只有全量 seed 脚本） | **本包补增量对账/补偿**（T05） |
| Milvus 负责检索、不自行授权 | ✅ | 复用 |

### 3.2 C3 契约（输入 / 输出）

**输入**：对象（`entityType` + `entityKey`）、变更字段（`changedField`）、基线
（`baseline`）、候选（`candidate`）、核对时点（`checkpointAt`）。

**输出**（`ImpactAnalysis`）：

| 字段 | 含义 |
|---|---|
| `paths[]` | **可见**影响项：逐条路径（`steps`）、影响项类型、目标 id / 名称、可见性、边来源、依赖修订 |
| `revisionSet` | 依赖修订集合（去重有序） |
| `completeness` | `COMPLETE` / `PARTIAL` / `UNKNOWN` / `ZERO_IMPACT` / `TIMEOUT` |
| `blockingReasons` | 阻断原因码（`PERMISSION_TRIMMED` / `SOURCE_UNKNOWN` / `TIMEOUT` / `REGISTERED_DEPENDENCY_ONLY`） |
| `recheckToken` | 重验凭据（`p105-c3-<sha256前16位>`，对「输入 + 核对时点 + 路径集」确定性） |
| `verifiedZeroImpact` | 「已验证零影响」布尔（**与权限裁剪 / 超时严格区分**） |

**必须区分的四态**（C10）：

| 态 | 触发 | 返回 |
|---|---|---|
| 已验证零影响 | 遍历完成且**无**可见影响项且无裁剪 | `ZERO_IMPACT` |
| 权限裁剪 | 有影响项但全部被文档密级 / AI 上下文闸挡住 | `PARTIAL` + `PERMISSION_TRIMMED`，**不返回名称与数量** |
| 来源未知 | 依赖边来自**登记夹具**（非 schema 推导） | `PARTIAL` + `REGISTERED_DEPENDENCY_ONLY` |
| 超时 | 遍历超时或节点预算耗尽 | `TIMEOUT` + `TIMEOUT`（**绝不回落成空集**） |

### 3.3 C3 依赖图（边来源）

| 起点 | 下游 | 边来源 |
|---|---|---|
| `PROPERTY` | `CLASS` | DERIVED（`ontology_property.class_id`） |
| `CLASS` | `METRIC` | DERIVED（`ontology_metric.target_class_id` + `ontology_metric_source`） |
| `METRIC` | `CLASS` | DERIVED（反向边 ⇒ **类↔指标天然成环** ⇒ 必须能终止） |
| `CLASS` | `BUSINESS_OBJECT` | DERIVED（`business_object.header_class_id`） |
| `METRIC` | `KPI` | DERIVED（`kpi_catalog.metric_id`） |
| `BUSINESS_OBJECT` | `KPI` | DERIVED（`business_object_kpi`） |
| `CLASS`/`METRIC`/`PROPERTY`/`BUSINESS_OBJECT` | `DOCUMENT` | DERIVED（`document_entity_relation`） |
| `BUSINESS_OBJECT` | `APPLICATION` | DERIVED（`agent_tool_config.data_object` → `agent_definition.tool_name`） |
| `PROPERTY`/`CLASS` | `CHECKLIST`（催交清单） | **REGISTERED**（显式登记夹具，见 `REGISTERED_DEPENDENCIES`） |

⚠️ **催交清单边是「明确登记的依赖」**：`procurement_chase_line` 与本体类之间
**没有**外键或列映射登记 ⇒ 命中时 `completeness` 上限只能是 `PARTIAL`
⇒ **不得**把模拟结果签成「生产影响完整」（任务书 §2 明令）。

## 4. 迁移决定：**本包不新增迁移**

**理由（两条）**：
1. **多 head 风险**：main 当前 head `0218`；ONT-03 分支已占用 `0219`
   （`revision="0219"` / `down_revision="0218"`）。本包若加 `0220` 且
   `down_revision="0218"` ⇒ ONT-03 合入后 main 出现**两个 head**
   （`0219` 与 `0220`）⇒ `alembic upgrade head` 直接失败；若加 `0219`
   则与 ONT-03 **同号冲突**。⇒ 两难 ⇒ 不加。
2. **边界约束**：任务书 §1「只改本包负责的代码；需要改其它包负责的文件时，先给
   失败测试或接口需求」⇒ schema 变更属**迁移主责线**（D02/D03，见 R-A01-01）。

### 4.1 建议的迁移设计（**草案，待迁移主责线落地**）

目标：`0220`（`down_revision="0219"`，**在 ONT-03 合入之后**建）。

`document_entity_relation` 建议增列：

| 列 | 类型 | 含义 |
|---|---|---|
| `origin` | `VARCHAR(16)` | `MANUAL` / `AUTO` / `REVIEWED` ⇒ **来源可证**（补 §1.3 的洞） |
| `version_id` | `BIGINT NULL` | 关联绑定的文档版本 ⇒ 换版后旧批准**不自动覆盖**新片段（C06） |
| `review_candidate_id` | `BIGINT NULL` | 复核来源 ⇒ 可追到具体候选 |
| `reviewed_revision` | `VARCHAR(32) NULL` | 审核时的修订号 |
| `valid_from` / `valid_to` | `TIMESTAMPTZ NULL` | 有效期（左闭右开） |
| `revoked_reason` | `TEXT NULL` | 撤销原因 |
| `revision` | `INTEGER NOT NULL DEFAULT 1` | 修订号（乐观锁 / 去重） |

`document_entity_relation_candidate` 建议增列：`version_id`、`reviewed_revision`。

⚠️ 配套：`(document_id, entity_type, entity_key, relation_type, version_id)`
部分唯一索引（`version_id IS NOT NULL`）+ `origin` 的 CHECK 约束；
历史回填：`origin` 按「能匹配 `ACCEPTED` 候选 ⇒ `REVIEWED`，否则 `UNKNOWN`」
回填（**不可判定就写 UNKNOWN，不猜**）。

## 5. 配置与开关

本包**不新增**任何 `system_config` 开关。理由：
- T03 的统一状态检查是**服务端不变量**（未审不得生效）⇒ 做成开关等于
  「可以关掉正确性」⇒ 不做开关。
- T07 的授权收窄同理（fail-closed 是安全底线）。
- C12「关掉新读路径」需要**可关**的读路径 ⇒ 本包把新旧读法都保留：
  `DocumentService.listRelations(scope=None)` = 旧读法（内部清理 / 管理面用），
  `scope=...` = 新读法（对外接口用）。**旧读法不删** ⇒ 回退只需把接口的
  `scope` 去掉（但那样会**恢复越权**，故 rollback.md 明确标注该动作
  「仅在应急且必须同步收紧 ACL 时执行」）。

## 6. 与三包的交接面

| 消费方 | 本包交付 | 消费方职责 |
|---|---|---|
| **ONT-03**（发布前重验与治理界面） | `relation_impact.analyzeImpact` 的 `recheckToken` + `revisionSet` + `completeness` + `blockingReasons` | 激活前调 C3 并重验；**不得**把 `REGISTERED` 来源的路径签成生产影响完整 |
| **ONT-04**（实例 / 指标 / 知识界面） | `relation_access.listAuthorizedRelations` / `countAuthorizedRelations`（授权关联查询契约） | 独立验契约（两消费方可各自跑用例） |
| **D02/D03**（schema 主责） | §4.1 迁移草案 + R-A01-01 | 落 `datasource_id` / `organization_id` 与来源 / 版本 / 有效期列 |

⚠️ **共用契约由提供方维护**（本包），消费方**不得**自建第二份权威表。
