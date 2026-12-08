> ⚠️ **已被取代（2026-12-08）**：本稿走的是「条款判据 + 到货逾期垂直切片」路线，
> 与用户最终澄清的期望不符 —— 用户要的是**通用**的知识增强 NL2SQL 链路
> （文档知识 × 本体 → SQL → 结果 × 文档知识 → 分析），不绑定具体业务场景。
> 现行设计 = [本体驱动的通用知识增强 NL2SQL](2026-12-08-ontology-driven-knowledge-augmented-nl2sql-design.md)；
> 本稿保留作对照（判据化是「可复现结论」路线的素材，通用链路跑通后可作第二层）。

# 合同交期判据 → 到货逾期判定 —— 设计

> 2026-12-08。让**合同文档里的交期/违约条款**成为本体数据（到货订单行）分析的**判据**，
> 产出**确定性结论 + 可回溯到原文的依据**。
> 背景：现状逾期口径硬编码在 SQL 里（`今天 − EXP_RCV_DATE > 0`），系统里没有任何记录说明
> 「这个期望日是不是按合同算的」——文档知识与本体数据是两条平行线。

## 目标

1. 从已复核通过的**合同条款候选**中抽出**结构化判据**（如「交期 30 天」「违约金 5%」），人工四眼确认后生效；
2. 判据按**供应商**应用到具体**采购订单行**，与现有逾期口径**并列**给出第二把尺子：
   - 合同口径到期日 = `ORDER_DATE + 交期天数`
   - 合同口径逾期天数 = `max(0, 实际到货日 − 合同口径到期日)`
   - **口径偏差** = `EXP_RCV_DATE − 合同口径到期日`（>0 ⇒ 系统给的期望日比合同宽松）
3. 每条结论带**依据引用**（哪份合同、哪个版本、第几页、哪个块），可点回原文；
4. 判据与**本体属性/类**建立显式关联（分层粒度），为后续扩展到其他指标留接口。

**非目标（明确不做）**：不替换现有逾期口径；不做「订单↔合同」自动映射（数据不具备，见 §2）；
不把判据放进企业 Wiki（无密级，合同条款有合规风险）；不改 document worker 状态机；
不引入通用规则引擎（判据形态收敛为 3 种）；不做物料级适用键（命中率待验证）。

## 现状（实测定位，2026-12-08）

| 位置 | 现状 |
|---|---|
| `backend/app/services/pending_delivery_query.py:7` | 逾期口径注释：「逾期天数 = 今天 − `EXP_RCV_DATE`（> 0 即逾期）」——**硬编码在 SQL 片段** |
| 同上 `:366-475` | 查询基于 `DWD_PURCHASE_ORDER_DTL`（别名 O）+ 收货聚合 LEFT JOIN（按 `PO_NO` + `PO_LINE_NO`） |
| 同上 `:443-450` | 订单行输出列：`PO_NO / PO_LINE_NO / ITEM_CODE / SUPPLIER_CODE / PO_QTY / EXP_RCV_DATE` |
| `backend/app/domain/contract_clause_models.py:78-192` | `contract_clause_candidate`：`status` 五态、`clause_type`（含 `date`/`penalty`）、`title`/`content`、`amount`/`effective_date`/`counterparty`（**均为字符串，未解析**）、`page_number`、`block_ids`、`confidence`、`evidence_refs`、`content_hash` |
| `backend/app/services/contract_clause_service.py:601-768` | 四眼复核 `_assertFourEyes` + 终态不可逆 `_assertDecidable` + fail-closed 入图 + 提交失败精确补偿 |
| 同上 `:318` | 前置守卫 `catalog.ai_context_enabled is not True` ⇒ 不抽条款 |
| `backend/app/domain/document_pipeline_models.py:337-398` | `document_block`：`block_id`/`block_type`/`text`/`original_text`/`locator`/`section_path`/`review_status` |
| `backend/app/domain/models.py:1848-1853` | `ai_context_enabled`（bool）+ `ai_context_note`（人工总闸，0165） |
| `backend/app/domain/models.py:1785-1890` | `document_catalog`：`security_level`(L1/L2/L3)、`effective_date`、`published_version_id`、`published_index_run_id` |
| `backend/app/services/document_clearance.py:1-80` | 密级闸 `buildClearanceFilter`（admin/compliance_officer/l3_acl ⇒ L0-L3；restricted ⇒ L0-L2；默认 L0-L1） |
| `backend/app/services/knowledge/document_search.py:70-205` | 检索过滤：目录状态闸、有效期闸、`ai_context_enabled` 闸、密级闸 |

**关键事实（决定设计边界）**：

1. **订单表无合同号字段** —— `DWD_PURCHASE_ORDER_DTL` 只有 `PO_NO / PO_LINE_NO / ITEM_CODE / SUPPLIER_CODE / PO_QTY / EXP_RCV_DATE / ORDER_DATE / PUR_SITE_CODE` ⇒ **「这张订单适用哪份合同」在系统里不可解** ⇒ 判据只能按**供应商**等**属性级键**匹配。
2. **本地与生产都可能连不到业务库**（DMZ ↔ 业务网隔离）⇒ 判定层**不得依赖真实 Oracle** ⇒ 依赖 `BusinessDbAdapter` 接口注入。
3. **文档知识进 LLM 的两条注入链在生产默认关**（`CHAT_DOC_CONTEXT=0` / `CHAT_DOC_CONTEXT_SQL=0`）⇒ 本设计**不依赖 LLM 注入**，判定走确定性计算。

## 架构

```
文档中心侧（证据 + 判据）                 本体侧（关联）              消费面
┌──────────────────────────┐        ┌─────────────────┐    ┌────────────────────────┐
│ contract_clause_candidate│        │ ontology_class  │    │ 到货跟踪查询            │
│  （已有：ACCEPTED 条款    │──抽取──▶│ ontology_property│◀──│  现有逾期（不动）       │
│    + 页码/块锚点 + 四眼） │        │ ontology_metric │    │  + 合同口径逾期（新增）  │
└──────────┬───────────────┘        └─────────────────┘    │  + 口径偏差（新增）      │
           │ 引用                                            │  + 依据入口（新增）      │
           ▼                                                └────────────────────────┘
   ┌────────────────────┐
   │ clause_judgment（新增）│
   │  判据 + 复核状态 +    │
   │  适用键 + 本体关联    │
   └─────────┬──────────┘
             │ 供应商级匹配
             ▼
   ┌────────────────────────────┐
   │ 合同口径判定（纯函数 + 服务） │
   │  订单行 + 判据 ⇒ 结论 + 依据 │
   └────────────────────────────┘
```

**三层职责**：
- **证据层**（已有）：条款候选回答「合同第几页第几条说了什么」；
- **判据层**（新增）：把证据翻译成机器可判定的规则，回答「交期多少天」；
- **计算层**（新增）：纯函数，回答「这单按合同算逾期几天、偏差多少」。

## 数据模型

### 新表 `clause_judgment`

| 列 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | BIGINT PK | autoincrement | |
| `clause_candidate_id` | BIGINT FK → `contract_clause_candidate.id` | NOT NULL, **ON DELETE CASCADE** | 来源条款（证据锚点在此，不重复存页码） |
| `judgment_kind` | VARCHAR(20) | NOT NULL, CHECK ∈ (`DAYS_WITHIN`,`RATIO`,`BOOLEAN`) | 判据形态，收敛为 3 种 |
| `params` | JSONB | NOT NULL, CHECK 是对象 | 参数：`DAYS_WITHIN→{"days":30,"basis":"ORDER_DATE"}`；`RATIO→{"ratio":0.05,"basis":"RECEIVED_QTY"}`；`BOOLEAN→{"expected":true,"basis":"..."}`。**`basis` 必须是受控枚举**（见 §params 白名单） |
| `scope_type` | VARCHAR(20) | NOT NULL, CHECK = `supplier`（本期唯一） | 适用键类型 |
| `scope_key` | VARCHAR(100) | NOT NULL, CHECK 非空 | 适用键值（供应商码） |
| `target_entity_type` | VARCHAR(20) | NULL, CHECK ∈ (`class`,`property`,`metric`) | **本体关联（宽层）**：判据作用于哪个本体对象 |
| `target_entity_key` | VARCHAR(100) | NULL | 同上，**按名**（弱关联，与 `document_entity_relation` 同口径，无 FK） |
| `status` | VARCHAR(20) | NOT NULL, CHECK ∈ (`DRAFT`,`CONFIRMED`,`REJECTED`), default `DRAFT` | 复核状态机 |
| `extracted_by` / `reviewed_by` | VARCHAR(64) | NULL | 四眼：抽取人 ≠ 复核人 |
| `reviewed_time` | TIMESTAMPTZ | NULL | |
| `created_time` / `updated_time` | TIMESTAMPTZ | NOT NULL | `TimestampMixin` 惯例 |

**索引**：
- `uq_clause_judgment_scope`(clause_candidate_id, scope_type, scope_key, judgment_kind) WHERE status='CONFIRMED' —— 同一来源+适用键+形态只允许一条生效（部分唯一）
- `ix_clause_judgment_lookup`(scope_type, scope_key) WHERE status='CONFIRMED' —— 判定时按供应商取
- `ix_clause_judgment_target`(target_entity_type, target_entity_key) —— 本体关联反查

**无 FK 到本体三表**：本体类可改名/软删，硬 FK 会拖累回滚（与 `wiki_ontology_link` 同口径的刻意取舍）；合法性在应用层校验。

### `params.basis` 白名单（安全关键，LLM 输出绝不进 SQL）

判据里的「基准字段」由 LLM 从条款文本抽取 ⇒ **它绝不能被直接拼进 SQL**。定义受控枚举，
抽取与判定两端都只认枚举值；非法值 ⇒ 抽取阶段拒绝（不落库）、判定阶段视为无效判据。

| `judgment_kind` | `params` 必填 | `params.basis` 允许值（枚举） |
|---|---|---|
| `DAYS_WITHIN` | `days`（正整数，≤ 3650） | `ORDER_DATE`（合同起算日）· `PO_DATE` |
| `RATIO` | `ratio`（0 < r ≤ 1） | `RECEIVED_QTY`（违约金基数）· `ORDER_AMOUNT` |
| `BOOLEAN` | `expected`（布尔） | `RECEIVED_FLAG` · `DOC_PRESENT` |

判定时把枚举值映射到**固定的列表达式白名单**（如 `ORDER_DATE` → `O.<orderBinding.column('ORDER_DATE')>`），
**不经任何字符串拼接**（拼列名要用 `orderBinding.column(...)` 这类绑定解析，与
`pending_delivery_query.py:152/173/301` 同款）。

### 判据的 `scope_key` 取值

`scope_type='supplier'` 时 `scope_key` = **供应商码**，取值必须来自订单行的
`SUPPLIER_CODE` 同源字典（`entity_mapping` 的企业编码）⇒ 抽取时用条款的 `counterparty`
比对该字典得到，**匹配不到 ⇒ 抽取失败不落库**（不猜供应商）。

### 迁移

- `0200_clause_judgment.py`（新表 + 三索引 + 三 CHECK）
- **零数据回填** ⇒ 回滚即 `downgrade` drop 表，无数据损失
- ORM 侧 `app/domain/contract_clause_models.py` 内新增 `ClauseJudgment`（与 `ContractClauseCandidate` 同文件，列序/约束名逐字对称）

## 判据的适用范围（分层粒度）

| 层 | 内容 | 本期 |
|---|---|---|
| 宽层 | 判据 → 本体类/属性/指标（`target_entity_type` + `target_entity_key`） | ✅ 建字段 + 校验 + 反查索引 |
| 窄层 | 判据 → 具体业务对象（某张到货单/订单行） | ⛔ 不做：订单↔合同映射不存在（§现状事实 1）；窄层通过**供应商级匹配 + 人工指定**覆盖 |

**适用键本期只有 `supplier`**：判据的 `scope_key` = 供应商码，取自条款的 `counterparty`；判定时与订单行 `SUPPLIER_CODE` 精确匹配。

## 判定语义（纯函数，可单测）

```
输入：orderLine(ORDER_DATE, EXP_RCV_DATE, SUPPLIER_CODE, receivedDate)，judgments(CONFIRMED, scope_key=SUPPLIER_CODE)
步骤：
 1. 取 judgments；为空            ⇒ 无合同口径结论（不判定）
 2. 同一 scope_key + **同一 judgment_kind** 有多条生效判据 ⇒ 判据冲突 ⇒ 不判定（标「判据冲突」，不猜）
    （不同 kind 互不冲突：同一供应商既有「交期 30 天」又有「违约金 5%」是正常的）
 3. 合同口径到期日 = ORDER_DATE + params.days（DAYS_WITHIN）
 4. 合同口径逾期天数 = max(0, receivedDate − 合同口径到期日)
 5. 口径偏差 = EXP_RCV_DATE − 合同口径到期日（>0 ⇒ 系统期望日比合同宽松）
 6. 依据 = judgment → clause_candidate → (document_version, parse_run, page_number, block_ids)
输出：{contractDueDate, contractOverdueDays, caliberGap, evidenceRefs[]} | null（无结论）
```

**边界**：
- `receivedDate` 为 NULL（未收货）⇒ 不产逾期结论（只给到期日）；
- 恰好到期日当天 ⇒ 逾期 0 天（`> 0` 才算逾期，与现状 `> 0 即逾期` 一致）；
- `days` 非法（非正整数）⇒ 抽取阶段拒绝，判据不落库；
- **冲突判定口径**（全局唯一）：同一 `scope_key` + 同一 `judgment_kind` 出现 **>1 条 CONFIRMED** ⇒ 冲突 ⇒ 不判定；
  不同 `judgment_kind`（如 DAYS_WITHIN 与 RATIO）**互不冲突**，可并存生效。

## 判据抽取与复核流程

```
① 前置：条款候选 status=ACCEPTED 且 catalog.ai_context_enabled=true
② admin 触发 POST /api/v1/contract-clauses/{id}/judgments/extract
   → LLM 从条款正文抽 {judgment_kind, params, scope_key, target_entity_*}
   → 落 clause_judgment(status=DRAFT, extracted_by=当前用户)
   → 抽取失败：返回错误 + 不落库（fail-closed）
③ 复核 POST /api/v1/contract-clauses/judgments/{id}/review
   → 四眼：extracted_by ≠ reviewed_by，否则 422
   → 终态不可逆：CONFIRMED/REJECTED 再复核 ⇒ 409
   → CONFIRMED ⇒ 参与判定；REJECTED ⇒ 永不生效
④ 撤销：DELETE .../judgments/{id}（软删：status → REJECTED + reviewed_time 记撤销人）
```

**为什么独立于条款复核**：条款复核判「证据对不对」，判据抽取判「能不能判定」⇒ 判据可**增量补**（已 ACCEPTED 的条款随时补抽），不必重审条款。

**LLM 边界**：抽取只做**文本 → 结构化参数**的翻译，**不做业务判断**；抽取结果一律 `DRAFT`，未经人工确认不得参与判定（沿用 `contract_clause_service` 的四眼与 fail-closed 惯例）。

## 证据链与引用

```
结论
 └─ clause_judgment.id
     └─ clause_candidate_id → contract_clause_candidate
         ├─ catalog_id → document_catalog（业务文档号、密级、owner）
         ├─ version_id → document_version（版本）
         ├─ page_number + block_ids → document_block.locator（页码/坐标）
         └─ content_hash（可校验）
```
引用展示时**按当前权限再校验**（复用 `document_clearance.buildClearanceFilter` 与 `document_service.getDocument` 的密级/ACL 逻辑）—— 引用不是绕过权限的后门。

## API 契约

| 方法与路径 | 权限 | 输入 | 返回 |
|---|---|---|---|
| `GET /api/v1/contract-clauses/judgments?scopeKey=&status=` | admin | 查询参数 | `ClauseJudgmentRead[]` |
| `POST /api/v1/contract-clauses/{id}/judgments/extract` | admin | body: `{modelId?, fallbackModelId?}` | `202` + `ClauseJudgmentRead`（DRAFT） |
| `POST /api/v1/contract-clauses/judgments/{judgmentId}/review` | admin | body: `{accept: bool, note?}` | `ClauseJudgmentRead` |
| `DELETE /api/v1/contract-clauses/judgments/{judgmentId}` | admin | — | 软删（REJECTED） |
| `GET /api/v1/procurement/delivery-tracking/judgment?poNo=&poLineNo=` | 登录 | 查询参数 | `DeliveryJudgmentRead{contractDueDate?, contractOverdueDays?, caliberGap?, evidenceRefs[], status}` |

> 路径族对齐仓库既有前缀：`procurement_analytics.router` 注册于 `/api/v1/procurement`
> （`backend/app/main.py:903-909`，既有端点 `/api/v1/procurement/pending-delivery/lines`、
> `/api/v1/procurement/delivery-tracking/overview`）；`contract_clauses.router` 注册于
> `/api/v1`（`main.py:719-724`，prefix 自身为 `/contract-clauses`）。

`status` 取值：`OK` / `NO_JUDGMENT`（无判据）/ `CONFLICT`（判据冲突）/ `NOT_RECEIVED`（未收货）/ `NO_PERMISSION`（依据不可见）。

**错误**：`409` 重复生效判据 / 终态不可逆；`422` 四眼冲突 / 参数非法 / 条款非 ACCEPTED；`404` 不存在。

## 前端

| 页面 | 改动 |
|---|---|
| 条款复核页 `ContractClauseReviewPage.tsx`（admin） | 条款行加「抽取判据」入口 + 判据列表（kind/参数/适用键/状态）+ 确认/否决按钮 + 参数编辑 |
| 到货欠交明细 `ProcurementPendingDeliveryPage.tsx`（`/api/v1/procurement/pending-delivery/lines`） | 结果表加「合同口径逾期」「口径偏差」「依据」三列；依据点击展开条款原文 + 跳原文页码 |

**不做**：不改现有逾期列的算法与文案（并列展示）。

## 数据源与可测性

- 判定层只依赖 `BusinessDbAdapter`（`backend/app/infrastructure/business_db_pool.py:476` 接口）⇒ **单测注入假适配器**，不依赖 Oracle 连通（本地/生产都可能连不到业务库）；
- 判据层与抽取层只依赖 PG（真实 PG 测试库，仓内 unit/integration 一律真实 PG）；
- **无外部 API 调用**（除 LLM 抽取，走仓内 LLM 工厂 + 计量台账）。

## 测试策略

| 层 | 用例 | 断言要点 |
|---|---|---|
| 单测（判定纯函数） | 无判据 / 单条 DAYS_WITHIN / 恰好到期日 / 未收货 / 多判据冲突 / 非法 params | 结论值或 `null` + 状态码；**不猜** |
| 单测（抽取解析） | LLM 返回合法 / 非法 JSON / days 非正数 / 缺 scope_key | 解析结果或明确拒绝（不落库） |
| 集成（真实 PG） | 抽取 → 四眼复核 → 生效 → 判定命中；四眼自审 422；终态再复核 409；撤销后不再命中 | 状态机与 fail-closed |
| 集成（权限） | L2/L3 合同条款的证据引用对无权限用户不可见 | 引用被过滤，结论仍可见（脱敏） |
| 回归 | 现有到货跟踪查询结果**逐字不变** | 现有逾期列不变（不改口径） |

**覆盖率 ≥ 80%**（仓内硬规）。

## 迁移与回滚

- 迁移 `0200` 纯新增表 ⇒ `downgrade` = drop 表 + 索引，**无数据损失**；
- 回滚 = 停用新端点（前端隐藏入口）+ `downgrade 0200`；
- 与现有 `DOCUMENT_VECTOR_COLLECTION` 开关**无关**（本能力不依赖 LLM 注入链）。

## 风险与对策

| 风险 | 对策 |
|---|---|
| LLM 抽出错误判据（天数抽错） | 四眼复核 + `params` 合法校验 + 判据不进 prompt 只进确定性计算（错了也只是结论错，不会污染别的查询） |
| 供应商级匹配过粗（同一供应商多个合同不同交期） | 冲突检测 ⇒ 不判定并提示；后续支持更细的 scope_key（本期只在枚举里留位） |
| 判据被用于错误场景（其它查询误用） | 判定服务**独立端点**，不接入通用 NL2SQL；调用方显式选择 |
| 合同条款泄露给无权限用户 | 引用生成时按当前权限再校验；判据本身不含合同原文 |
| 范围蔓延（想做通用规则引擎） | 形态收敛 3 种；不引入规则语言；本期只服务到货逾期一个场景 |

## 交付顺序

| 批 | 内容 | 验收 |
|---|---|---|
| 1 | `clause_judgment` 表 + ORM + 迁移 0200 + 抽取/复核 API + admin 页面 | 抽取→复核→生效全链通；四眼与终态守卫生效 |
| 2 | 判定服务 + 到货跟踪三列 + 依据引用 | 单测边界全过；现有逾期列逐字不变；依据可点回原文页 |
| 3 | 口径偏差告警与采购 Copilot 卡接入 | 偏差大的订单可被识别与筛选 |

## 关联

- 设计稿：本文件
- 变更记录：`Harness/changes/2026-12-08-clause-judgment-delivery-overdue/summary.md`（实施后补）
- 相关既有设计：`docs/superpowers/specs/2026-12-05-batch4a-graph-pilot-design.md`（条款候选五态）、
  `docs/superpowers/specs/2026-12-08-purchaser-scoped-delivery-tracking-design.md`（到货跟踪采购员范围）、
  `docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md`（文档管线总设计 §5「本体约束合同、条款及关系」缺口）
- 相关记忆：`qa-system-contract-clause-*` / `qa-system-document-pipeline-batch0` 等
