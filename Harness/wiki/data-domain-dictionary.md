---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/data_domains.py
  - backend/app/api/v1/entity_mapping.py
  - backend/app/api/v1/dictionaries.py
  - backend/app/api/v1/term_dictionary.py
  - backend/app/api/v1/agents.py
  - backend/app/services/data_domain_registry.py
  - backend/app/services/data_domain_service.py
  - backend/app/services/layer_rule_registry.py
  - backend/app/services/data_layer_defaults.py
  - backend/app/services/entity_mapping_service.py
  - backend/app/services/entity_mapping_names.py
  - backend/app/services/dictionary_service.py
  - backend/app/services/term_dictionary_service.py
  - backend/app/domain/dictionary_seed.py
  - backend/app/models/dictionary_models.py
  - backend/app/domain/models.py
  - backend/app/domain/schemas.py
  - backend/app/domain/enums.py
  - backend/app/domain/agent_vocabulary.py
  - backend/app/domain/enterprise_key.py
  - backend/scripts/seed_data_domain.py
  - backend/scripts/seed_entity_mapping.py
  - backend/scripts/sync_entity_mapping_from_thbi.py
  - backend/alembic/versions/0041_entity_type_fk.py
  - backend/alembic/versions/0164_doc_relation_entity_type_scope.py
  - frontend/src/pages/DataDomainPage.tsx
  - frontend/src/pages/EntityMappingPage.tsx
  - frontend/src/pages/DictionaryConfigPage.tsx
tags: [业务域, 数据治理]
---

# 数据域 / 层级规则 / 编码映射 / 字典 / 术语字典

> 五套「治理基础数据」的合集：给业务对象贴**数据域**标签、给物理表按前缀判**数据层**、
> 把多个源系统的编码统一到**企业代理键**、用**字典**管可运行时增删的码值、
> 用**术语字典**管「业务口语 → 本体概念」的映射。
> **边界**：全是**基础数据/词表层**，不做业务计算；
> 值域（码值放属性还是建字典类）不在这里 —— 见 [[value-domain-modeling]]。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `DataDomainPage.tsx`（`/data-domains`） | `GET/POST/PUT/DELETE /api/v1/data-domains[/{code}]` | `data_domain` + `organizations` | `data_domains.py:25/35/44/54/64`；**写面无 admin 门** |
| 层下拉（Agent 表单） | `GET /api/v1/agents/options` | `data_layer_rule` | `agents.py:50-58`；层词表来自 registry，回落常量 |
| `EntityMappingPage.tsx`（`/entity-mapping`） | `GET/POST/PUT/DELETE /api/v1/entity-mappings[/{id}]`、`/search`、`/bulk` | `entity_mapping` | `entity_mapping.py:46/82/98/109/120/139/151`；列表返回 `{rows,total}` 信封 |
| `DictionaryConfigPage.tsx`（`/dictionaries`） | `GET/POST/PUT/DELETE /api/v1/dictionaries/{dict_type}/items`、`/items/{id}` | `system_dictionary` + `system_dictionary_item` | `dictionaries.py:38/61/76/91`；写面 admin-only |
| 术语抽屉（ChatPage 工具栏） | `GET/POST/DELETE /api/v1/term-dictionary[/{id}]` | `term_dictionary` | `term_dictionary.py:22/29/43`；写面 admin-only，**无 PUT** |
| — | 一次性脚本 | — | `seed_data_domain.py` / `seed_entity_mapping.py` / `sync_entity_mapping_from_thbi.py` |

> ⚠ **前缀真相在 `backend/app/main.py`，不在 `backend/app/api/v1/router.py`**：
> 后者是**死代码**（全仓 grep 不到任何引用），它的 `prefix="/data-domains"` 不生效。
> 新路由必须**同时**挂 `main.py` 和 `backend/app/tests/_testapp.py`，否则测试环境 404。

## 业务逻辑

### 一、数据域（data domain）：**扁平分类轴**，不是层级

`data_domain` 表（`models.py:689-711`）：`code`（String(20)，**主键**、非自增）、`name`、
`primary_org_id`（FK→`organizations.id`，RESTRICT，可空）、`description`、`enabled`、
`created_by` + 时间戳。

> 🔴 **表里没有 `parent_code` / `parent_id`** ⇒ **数据域不是树**。
> 「层级」在别处表达：
> - `business_object.primary_domain_id`（FK→`data_domain.code`，NOT NULL）= **主域，有且仅有一个**；
> - `business_object_domain` = **附域**，多对多、双 FK CASCADE；
> - 另有**独立**的域轴 `class_domain_mapping`（本体类→域），
>   `models.py:694` 注释明写「覆盖度域轴是独立分类轴，与本表无关」。
>
> ⇒ **「表 → 域」的绑定不存在**；绑表的是 BO（业务对象），不是物理表。

**seed 到什么**（`backend/scripts/seed_data_domain.py`）：
- `_DOMAIN_ROWS`（`:18-25`）= **3 个域**：`PROCUREMENT`/采购域、`QUALITY`/质量域、
  `LOGISTICS`/物流域（`org_code=None` ⇒ `primary_org_id` 为 NULL）。
  `org_code` 经 `organizations.code` 查 id，**查不到就置 NULL**（`:39-47`），
  ⇒ **组织缺失时域照样建，只是没有主管理组织**。
- `_LAYER_RULES`（`:28-36`）= **7 条层规则**（见下）。
- **它不绑任何表。**

**运行时**：启动期自动跑（`main.py:407-410` 在 lifespan 里调 `seedDataDomains` / `seedLayerRules`），
全幂等（`ON CONFLICT DO NOTHING`）⇒ **seed 不会覆盖管理员改过的行**。
迁移 0133/0134 负责 prod 首装，脚本负责测试库 truncate 后重建 + 漂移兜底。

**注册表（DB 驱动的内存缓存，不是代码常量）**：`data_domain_registry.py`
- `warmUp(session)`（`:30-41`）：bulk-load `select(code, enabled)` → `_allCodes` / `_enabledCodes`。
- `isValid(code)`（`:43-47`）：**仅 enabled 码通过**；**未 warmUp → 抛 `RuntimeError`**（fail-fast）。
- 写后 `reloadOne(session, code)` 增量更新（`data_domain_service.py:127/149/204`）。
- 消费方：`DataDomainCodeType`（`schemas.py:130-137`）、`_allowedAgentDomains()`（`schemas.py:3583-3592`）、
  Agent 域下拉（`agents.py:36-46`）、编排 worker（`agent_orchestration_worker.py:96`）。

**删除守卫**（`data_domain_service.py:152-201`）：四处引用预检 → 409 ——
`business_object.primary_domain_id` / `business_object_domain` /
`agent_definition.data_domains`（JSONB contains） / `semantic_release.domain_code`（FK RESTRICT）。

> 🔴 **数据域的写面没有 admin 门、也没有 owner ACL**：router 级只有 `getCurrentUser`
> （`data_domains.py:15-18`），`create/update/delete` 都不查角色。
> 前端 `DataDomainPage.tsx` 也没有 `isAdmin` 判断（新增/编辑/删除按钮恒显）。
> ⇒ **任何登录用户都能改/删数据域** —— 与字典、术语字典的 admin-only 写面形成鲜明反差。

### 二、层级规则（layer rule）：**表名前缀 → 层名**的探测规则

`data_layer_rule` 表（`models.py:604-641`）：`layer` String(20)、`pattern` String(100) **可空**、
`priority` Int default 100、`datasource_type` String(20) **可空（预留，代码从不消费）**、
`enabled` + 时间戳。
两条 partial unique：`uq_layer_rule_manual`(layer) WHERE pattern IS NULL、
`uq_layer_rule_pattern`(layer, pattern) WHERE pattern IS NOT NULL。

7 条规则（**三方逐字对齐**：迁移 0134 `_SEED_RULES` / `data_layer_defaults.DEFAULT_LAYER_RULES` /
`seed_data_domain._LAYER_RULES`）：

| pattern | layer | priority |
|---|---|---|
| `ODS_DIM_` | ODS_DICT | 10 |
| `ADS_` | ADS | 20 |
| `DWS_` | DWS | 30 |
| `DWD_` | DWD | 40 |
| `DIM_` | DIM | 50 |
| `ODS_` | ODS_BUSINESS | 60 |
| `NULL`（手工声明层） | FEATURE | 90 |

匹配规则（`data_layer_defaults.matchTableNameLayer`，`:40-53`）：**按 priority 升序，首个前缀命中即返回**，
所以长前缀必须排在短前缀前面（`ODS_DIM_`=10 必须先于 `ODS_`=60）。
**纯函数不做 strip/upper** ⇒ 归一化由调用方负责（`chat_recall` 用大写源表，
探测 API 用 `information_schema` 原名 + upper）。

**代码常量还是 DB 行？两者都是，DB 优先**：
- DB 侧 SSOT = `data_layer_rule` 表，`layerRuleRegistry.warmUp` 只加载 `enabled=True` 的行；
- 代码侧 fallback = `DEFAULT_LAYER_RULES`（`data_layer_defaults.py:29-37`）。

> 🔴 **两个注册表的失败模式相反**：
> `layerRuleRegistry.rules()` 未 warmUp 时**静默 fallback 到常量**（`layer_rule_registry.py:56-58`），
> 而 `dataDomainRegistry.isValid()` 未 warmUp 时**抛 `RuntimeError`**（`data_domain_registry.py:45-46`）。
> ⇒ 同一个启动缺陷，在一个地方表现为「500」，在另一个地方表现为「悄悄用了默认规则」。

> 🔴 **`layerRuleRegistry.reloadAll()` 没有任何调用方** ⇒ **改了 `data_layer_rule` 表必须重启进程才生效**
> （本域没有层规则的管理端 CRUD，`layer_rule_registry.py:9` 自认「本期预留」）。

> ⚠ **层不是「声明」出来的，是「算」出来的**：`ontology_class` **没有 layer 列**，
> 层 = `source_table` 的前缀推导（`chat_recall.py:170-193`）。
> ⇒ 「表自称 ODS 却是 DWD 表」这种冲突**无处声明、无从校验**，
> 表名与实际内容不符时只会安静地落到错误的层。

> ⚠ **层规则与血缘的层词表是两套东西**：
> 本域是 `ODS_DICT/ADS/DWS/DWD/DIM/ODS_BUSINESS/FEATURE`（7 个，前缀探测）；
> [[data-lineage]] 是 `SOURCE_SYSTEM/ODS/DWD/DWS/ADS/KPI/AI`（7 个，血缘边模型）。
> **同名不同义**：`ODS_` 前缀表在本域归 `ODS_BUSINESS`/`ODS_DICT`，在血缘域归 `ODS`。
> 代码里已显式记录这条边界：「与 `LineageLayer` 的边界：**同名 DWD 是巧合** ——
> `LineageLayer` 是数据血缘词汇，`AGENT_DATA_LAYERS` 是 Agent 授权层词表」
> （`backend/app/domain/agent_vocabulary.py:7-8`）。
>
> ⚠ **另有一对同名不同义的 "Lineage"**：`procurement_object_catalog.py` / `procurement_term_catalog.py`
> 里的 **Lineage A / Lineage B** 指的是**两套本体血统**（A = 业务名类 `Supplier`/`ItemMaster`，
> B = 表名类 `DIM_SUPPLIER`/`DWD_PURCHASE_ORDER_DTL`），**与数据血缘毫无关系** ——
> 读采购域文档时别把两者混起来。

**消费方**：`chat_recall._getClassLayer`（召回排序）、`GET /api/v1/datasources/{id}/layers`
（各层表数探测，未命中前缀计入 `unknownTables`）、`_allowedAgentLayers()`、
`semantic_release_context_facts.loadAgentViolations`（判据：Agent 的 `data_layers` 每项
必须在 enabled 层词表内）。

### 三、编码映射（entity mapping）

**表**（`models.py:2059-2147`）：`entity_type` String(20)、`enterprise_key` BigInt、
`enterprise_code` String(100)、`source_system`（ERP/SRM/QMS/MDM/PLM）、
`source_key` String(100)、`source_code` String(100)、`match_rule`（MDM_MASTER/BUSINESS_KEY/MAPPING，
default `MAPPING`）、`effective_date` / `expiry_date`、`owner` String(100)、`name` String(200)。

**唯一索引 `uq_entity_mapping_entity_source` = `(entity_type, enterprise_key, source_system)`**
（`models.py:2103-2109`）。CHECK 锁死 `entity_type ∈ {SUPPLIER,MATERIAL,PO,GR,IQC,NCR}`、
`source_system ∈ {ERP,SRM,QMS,MDM,PLM}`、`match_rule ∈ {MDM_MASTER,BUSINESS_KEY,MAPPING}`。

#### 绑定方向（**这是最容易搞错的一点**）

`entity_mapping` 是 **「源系统编码 → 企业统一代理键/统一编码」** 的映射：
源侧 = `source_system` + `source_key` + `source_code`；企侧 = `enterprise_key`（BIGINT 代理键）+
`enterprise_code`（可读统一编码，如 `SUP000001`）。

> 🔴 **它不是「本体类 → 业务码」的映射表**。
> `entity_type` 是**业务对象码**（`business_object.code`），**不是 ontology class**。
> 完整链路是：
> ```
> ontology_class.id ←──FK── business_object.header_class_id
>                                  │ business_object.code
>                                  ↓ (FK 0041 + Pydantic 校验)
>                          entity_mapping.entity_type
> ```
> ⇒ **本体 → 业务对象 → 编码映射**，是三跳，不是直连。
> `backend/app/api/v1/ontology.py` **完全不引用 entity_mapping**
> ⇒ **本体与编码映射之间没有直接 API/表关联**。
>
> 唯一直接接触面是**文档关联**：`backend/app/services/document_relation_targets.py`
> 把关联目标分四类，业务对象码那一类的候选**来自 `entity_mapping`**
> （复用 `EntityMappingService.searchMappings`），知识对象三类来自本体表
> ⇒ 二者是**并列候选来源，不是同一条映射**。

> ⚠ **ORM 与 DB 不一致（外键漂移）**：迁移 `0041_entity_type_fk.py:38-46` 给三表
> （`entity_mapping` / `feature_definition` / `document_entity_relation`）加了
> `fk_<table>_entity_type` → `business_object(code)` ON DELETE RESTRICT，
> **没有任何迁移删过 `fk_entity_mapping_entity_type`**（0164 只删了 `document_entity_relation` 那条）。
> 而 ORM 侧 `entity_type` **没有声明 ForeignKey**，且 `models.py:2081-2083` 的注释
> 「0164：**去掉外键**」**张冠李戴**（0164 动的是另一张表）
> ⇒ autogenerate 会提议补 FK，注释指错了对象。

#### 重复 / 冲突时到底发生什么

| 情形 | 行为 |
|---|---|
| 同 `enterprise_key` + 同 `source_system` | **DB 唯一索引挡住**；service 层先查后写，命中抛 `ValidationError`（422），并发撞索引时 `IntegrityError` 被捕获后转成同一个错误（仍是 422，不是 500） |
| 同 `enterprise_key` + **多个** `source_system` | **允许，且是设计意图**：一个供应商在 ERP/SRM 各有一条 |
| 同 `enterprise_code` → **多个** `enterprise_key` | **DB 不拦、service 不拦、API 不拦** ⇒ 同码两 key 并存 |

同码多 key 的成因与后果：
- 单条 `POST` 要求客户端**自带** `enterprise_key`（`gt=0` 必填），**不做派生**；
  `PUT /{id}` 又**允许改 `enterprise_code`** ⇒ 改完可以撞上别的行；
- bulk 路径的 key 是**派生**的（`entity_mapping_service.py:422`），所以 bulk 自身不会制造同码多 key；
- **读取时「任意一方胜出」，且两处方向相反**：
  `loadMdmDirectory` 用 `ORDER BY name.asc().nulls_last()` ⇒ **名字字母序最小**的赢；
  `supplier_360_service._resolveSupplier` 用 `ORDER BY name.desc().nulls_last() LIMIT 1`
  ⇒ **名字字母序最大**的赢
  ⇒ **同码多 key 时，两个消费方可能给出不同的供应商**。

唯一一处显式消歧：`supplier_360_service.py:215-238` —— name 模糊命中多行时抛 `NotFoundError`
并列出候选（「请用编码或企业键指定」），**明确不静默取第一个**。其余路径都没这层保护。

> ⚠ **`match_rule` 不是优先级列**：只用于展示（前端配色）与 outbox payload，
> **任何排序/取优逻辑都不用它**。

#### 大小写与归一化（本域最大的坑）

- **`enterprise_code` 落库不 strip 不 upper**（`entity_mapping_service.py:257-272`）；
- **`enterprise_key` 派生也不归一**：`stableKey(code)` = `SHA-256(code)` 前 8 字节
  （`backend/app/domain/enterprise_key.py:59-68`）⇒ **`"sup0001"` 与 `"SUP0001"` 派生出完全不同的 key**，
  被当成两个实体；
- **检索侧口径分裂**：`searchMappings` 用 **ILIKE**（大小写不敏感），
  而 `loadMdmDirectory` 用 `enterprise_code.in_(codes)` **精确匹配**、`supplier_360_service` 用 `==`
  ⇒ **搜得到、查不到名，静默返回 None**；
- 对比：**字典项有显式 `strip+upper`**（`dictionary_service.py:75`），
  **术语字典则完全没有归一化**（`term_dictionary_service.py:143-147` 用 `==` 精确比）
  ⇒ 「占比」与「占比 」/「占比」大小写变体可并存，**同时渲染进 prompt**。

**键区间分配**（`enterprise_key.py`）：`KEY_RANGE_SIZE = 2⁴⁸`，`_BASE_OFFSET = 1_000_000`，
SUPPLIER / MATERIAL 各占一段，未注册类型走通用段（新增业务对象不必改该模块）。
历史上用 2³² 时，MATERIAL 350922 条**实测碰撞 12 次**，被 `ON CONFLICT DO UPDATE` 静默折叠 12 行。

#### 单条 vs bulk 的语义差

| | 单条 `POST` | bulk `POST /bulk` |
|---|---|---|
| `enterprise_key` | **客户端必填** | **由 code 派生，DTO 传的值被完全忽略** |
| 已存在 | 报错 422 | `skipped`（7 列全同）或 `updated`（只改非身份列） |
| 唯一冲突 | 422 | 记 `failed` 行继续 |
| 审计 | 写 outbox | **INSERT 分支不写 outbox** ⇒ 批量新建的映射无审计 |

> 🔴 **bulk 的「行级隔离」是假的**：docstring 写「任一 INSERT 触发 IntegrityError 不会回滚整批
> （savepoint 隔离）」，但代码里**没有 `session.begin_nested()`**，
> 冲突处理是 `await session.rollback()`（`entity_mapping_service.py:454`）
> ⇒ **回滚整批事务**，本批已插入的行全部丢失，
> 而内联注释「回滚本次 flush（仅 entity insert）」是错的。
> （与 [[data-quality]] 的 `/generate/confirm` 是**同一个反模式**：
> `Session.rollback()` 回滚的是**最外层事务**，不是 savepoint。）

### 四、字典（system_dictionary）

**表**（`backend/app/models/dictionary_models.py`）：
`system_dictionary`（`dict_type` 唯一 `uq_system_dictionary_type` + `dict_name` + `description` + `enabled`）、
`system_dictionary_item`（`dict_type` / `item_code` / `item_name` / `sort_order` / `enabled` / `remark`，
**唯一约束 `uq_dictionary_item_code`(dict_type, item_code)**）。
迁移 0187。

**用途**：`dict_type` → `dict_item`（code→label）。**本期只有 `DOCUMENT_TYPE` 一种有数据。**
为什么不用 CHECK 钉死取值：字典可运行时增删，加 CHECK 会让新类型写不进数据
⇒ 合法性由**应用层查字典**保证（`dictionary_models.py:8-11`）。

**种子 SSOT**：`backend/app/domain/dictionary_seed.py`（纯常量、零副作用、不 import ORM）：
`DOCUMENT_TYPE_DICT = "DOCUMENT_TYPE"` + 12 项 `DOCUMENT_TYPE_ITEMS`
（CONTRACT/合同 10、8D_REPORT 20、AUDIT_REPORT 30、SPEC 40、SOP 50、QUALITY_AGREEMENT 60、
INSPECTION_SPEC 70、REMEDIATION_REPORT 80、PURCHASE_SPEC 90、MEETING_MINUTES 100、
SAFETY_SHEET 110、OTHER 120）+ 两段 `ON CONFLICT DO NOTHING` 的 INSERT SQL。

> 🔴 **该 seed 不在启动期跑**（main.py lifespan 无此调用；只有迁移 0187、手动脚本、
> 测试 conftest）⇒ **prod 字典被清空后不自愈**，而文档写入会**硬 400**
> （`ensureDocumentTypeInDictionary`）。

**消费**：
- **写入门**：`dictionary_service.ensureDocumentTypeInDictionary`（`:156-180`）——
  规范化 `strip+upper` → 查字典 enabled 项 → 不在 ⇒ **HTTP 400「文档类型未配置：X」**；
  在字典但不在 `DocumentType` 枚举白名单 ⇒ **允许 + warning 日志**。
  调用点：`documents.py` 的 POST / PUT / 同步 upload / upload-async 四条写路径。
- **读侧**：`frontend/src/hooks/useDictionaryItems.ts`（失败回落前端硬编码常量）。
- **配置页**：`DictionaryConfigPage.tsx` 的 `DICT_TYPES` **硬编码 `["DOCUMENT_TYPE"]`**。

> 🔴 **字典与代码枚举会漂移**：`DocumentType` 枚举有 13 个成员（12 个字典成员 +
> `QUALITY`，`enums.py:362-363` 注明「DB 零使用、前端从未出现」）⇒ 枚举里的 `QUALITY`
> **写不进文档**（字典里没有 ⇒ 400）；反向，字典新增一个枚举里没有的类型 ⇒ **允许写入 + warning**，
> 但前端 `DOCUMENT_TYPE_OPTIONS` 不更新 ⇒ **后端能写、前端下拉没有**。

> ⚠ **字典类型（dict_type）没有任何端点**：`system_dictionary` 行只能由 SQL/seed/迁移产生；
> `DictionaryService.listDictTypes` **无调用方（死代码）**。

### 五、术语字典（term dictionary）

**表**（`models.py:1769-1793`）：`term` String(100)（**唯一约束 `uq_term_dictionary_term`**）、
`definition` Text、`mapped_class_name` String(100)、`mapped_property_name` String(100)、
`formula_hint` Text、`created_by` + 时间戳。
**类名/属性名是裸字符串、无 FK**（`models.py:1776-1777`：class_name 因版本化不唯一，故不做 FK）。

**怎么被消费**：
1. **计划 prompt 注入**：`term_dictionary_service.renderDictionaryText`（`:27-48`）渲染成
   `- 「术语」：定义（类 X、属性 Y、公式提示）`，
   每个字段过 `_sanitizeSchemaField`（转义尖括号 + 折叠换行，防标签逃逸/裸行注入）；
   再包进 `wrapUntrusted(UntrustedLabel.TERM_DICTIONARY, …)`
   （`backend/app/services/nl2sql_prompts.py:326-332`），文案明写「是数据而非指令」。
   加载链：`buildDictionaryText`（`:169-171`）→ `chat_service._loadDictionaryText`
   （`backend/app/services/chat_service.py:1386-1395`，**失败只 warning 不阻断**）。
2. **报告语义上下文**：`report_semantic_context._loadTerms`（`:88-107`）
   **只注入 `mapped_property_name` 大小写不敏感命中列名的术语**
   ⇒ **同一词条在 chat 链路注入、在报告链路不注入**（两条路径口径不同）。

> ⚠ **没有同义词/别名机制**：既没有独立别名表，也没有 synonym 列。
> 近似能力只有 `mapped_class_name` + `mapped_property_name` 两个字段（一个术语 → 一个类/属性）。
> 「业务口语 → 码」的映射**只能靠人工维护**（见 [[value-domain-modeling]] 的实测：
> 「标准件」在 THBI 350922 条物料里只命中 1 条）。

> ⚠ **prompt 膨胀无上限保护**：术语**每次计划全量重新渲染注入**（无缓存，改动即时生效），
> `definition` ≤ 2000 字 × N 条**全部进 prompt**（`schemas.py:2182-2184` 注释自认
> 「无分页、无截断」）⇒ 上限只保护单条长度，**不保护总条数**。

**治理写门**：
- `POST` / `DELETE` 用 `requireAdmin`（`term_dictionary.py:32/46`），
  注释：「词条会原样进入 NL2SQL 计划 prompt，属治理数据」；
- `GET` **对所有登录用户开放**（router 级 `getCurrentUser`，`:18`）；
- 前端 `TermDictionaryManager.tsx` 的新增/删除按钮**仅 admin 可见**，非 admin 只读。

**创建时校验映射指向存活**（`term_dictionary_service._validateMappings`，`:58-136`）：
两个映射都空 ⇒ 放行（自由文本词条）；只给属性不给类 ⇒ 拒；
类必须存在且 `valid_to IS NULL`；给了属性则必须在该类存活行之间有同名属性
（**属性名或物理列名任一命中**）。
重名检查：`term` **精确**重复 ⇒ 报「术语已存在」。

> ⚠ **术语字典没有更新端点**（只有 GET/POST/DELETE）⇒ 改词条 = 删了重建，**id 变、审计链断**。

## 架构与数据流

```
【数据域】
organizations ──FK(primary_org_id)──→ data_domain ──FK(code)──→ business_object.primary_domain_id
                                              │                            │
                                              └──→ business_object_domain（附域 M:N）
                                              └──→ agent_definition.data_domains (JSONB)
                                              └──→ semantic_release.domain_code
  启动期 seed_data_domain.py → data_domain(3 行) + data_layer_rule(7 行)
  启动期 warmUp → dataDomainRegistry（内存）→ DataDomainCodeType / Agent 域下拉

【层级规则】
data_layer_rule(7 行) ──warmUp──→ layerRuleRegistry.rules()（未 warmUp → DEFAULT_LAYER_RULES 常量）
        │
        ├─→ chat_recall._getClassLayer（按 ontology_class.source_table 前缀 → 召回排序）
        ├─→ GET /datasources/{id}/layers（各层表数）
        └─→ _allowedAgentLayers() → Agent 的 data_layers 授权校验

【编码映射】
ERP/SRM/QMS/MDM/PLM 原始码 ──→ entity_mapping ──→ enterprise_key + enterprise_code
   （单条 create 客户端自带 key │ bulk 由 code 派生 │ sync 脚本由 SHA-256 派生）
        │
        ├─→ supplier_360 / procurement_chase / delivery_tracking（按 enterprise_key 查）
        ├─→ entity_mapping_names.loadMdmDirectory（按 code 批量取 name）
        └─→ document_relation_targets（文档关联候选：业务对象码这一路）

【字典】
dictionary_seed.DOCUMENT_TYPE_ITEMS（常量）──→ 迁移 0187 / seed 脚本 → system_dictionary_item
        │
        ├─→ ensureDocumentTypeInDictionary（documents 四条写路径的 400 门）
        └─→ useDictionaryItems（前端下拉，失败回落前端常量）

【术语字典】
term_dictionary ──renderDictionaryText──→ nl2sql_prompts ──wrapUntrusted──→ 计划 prompt
              └─→ report_semantic_context（只注入命中列名的术语）
```

## 接口契约

| 方法 + 路径 | 鉴权 | 关键行为 |
|---|---|---|
| `GET /api/v1/data-domains` | `getCurrentUser` | `enabledOnly` 默认 false（管理页看全量） |
| `POST /api/v1/data-domains` | `getCurrentUser`（**无 admin 门**） | 201；`code` 重复 → 409；`primary_org_id` 不存在 → 404 |
| `PUT /api/v1/data-domains/{code}` | 同上 | 不可变构造 + `session.merge`；`code` 不可改 |
| `DELETE /api/v1/data-domains/{code}` | 同上 | 204；四处引用预检 → **409**（错误体里带引用来源明细） |
| `GET/POST/PUT/DELETE /api/v1/entity-mappings[/{id}]` | `getCurrentUser`；PUT/DELETE 走 `assertCanModify`（owner/admin） | 列表信封 `{rows,total}`；单条 create 的 `enterprise_key` 客户端必填 |
| `POST /api/v1/entity-mappings/bulk` | `getCurrentUser` | 上限 1000 行/请求；key 由 code 派生，**DTO 传入值被忽略** |
| `GET /api/v1/entity-mappings/search?q=` | `getCurrentUser` | ILIKE；limit ≤ 100；**空 q 返回空数组** |
| `GET /api/v1/dictionaries/{dict_type}/items` | `getCurrentUser`；`includeDisabled=true` **仅 admin 生效** | 返回 `dict_type` 的项 |
| `POST/PUT/DELETE /api/v1/dictionaries/...` | **`getAdminOnlyActor`**（非 admin → 403） | `item_code` 写前 `strip+upper`；重复 → 409 |
| `GET /api/v1/term-dictionary` | `getCurrentUser` | 全量返回（含所有用户的词条） |
| `POST /api/v1/term-dictionary` | **`requireAdmin`** | `created_by` 取当前用户；映射指向不存活 → 校验失败；重名 → 报错 |
| `DELETE /api/v1/term-dictionary/{id}` | **`requireAdmin`** | 204 |

**错误码**：404（不存在 / 组织不存在）、409（code 或 item_code 重复 / 数据域被引用）、
403（非 admin 写治理数据 / owner 不匹配）、422（DTO 校验）。

**幂等**：`POST /data-domains` 不幂等（重复 code → 409）；bulk 按三列唯一键幂等（inserted/skipped/updated）；
`POST /entity-mappings` **无 upsert 语义**（纯 insert，冲突报错）。

## 规则与约束

**硬约束**

- `data_domain.code` 是 **String(20) 主键、非自增**；路径参数 `min_length=1, max_length=20`。
- `business_object.primary_domain_id` **NOT NULL**（FK→`data_domain.code`，RESTRICT）
  ⇒ 「有且只有一个主域」天然成立；
  `business_object.header_class_id` 另有**唯一索引** `uq_business_object_header_class`
  （`models.py:672-677`）⇒ **一个本体类只能被一个 BO 作 header**，类的域继承唯一主域自动成立。
  ⚠ 但 `header_class_id` 本身**可空**（迁移 0213 为「未绑类对象」如 NCR 放开），
  PG 把 NULL 视为互不相等 ⇒ 多个未绑类 BO 可共存。
- `entity_mapping` 唯一索引 `(entity_type, enterprise_key, source_system)`；
  `enterprise_key` 由 `SHA-256(code)` 派生 ⇒ **同一 code 永远同一 key**（除手工 create 自填）。
- `term_dictionary.term` 表级唯一；字典 `uq_dictionary_item_code(dict_type, item_code)`。
- 层规则的两条 partial unique（`layer` WHERE pattern IS NULL / `(layer,pattern)` WHERE pattern IS NOT NULL）。
- **归一化口径三选一**：字典 `strip+upper`；entity_mapping 不归一；术语字典不归一。

**开关 / 灰度**

- 本域**没有独立功能开关**；生效性由「注册表是否 warmUp」+「行是否 enabled」决定。
- `data_domain.enabled=false` ⇒ 该域**不能再用于新写入**（`isValid` 只认 enabled），存量行不动；
  删除由 FK RESTRICT + 四处引用预检兜底。
- `data_layer_rule.enabled=false` ⇒ 该规则不进 registry，`distinctLayers()` 也不再出现该层。

**已知缺口**

1. 🔴 **公开分享/权限面上三套写门不一致**：字典 & 术语 = admin-only；
   **数据域 = 任何登录用户可改删**；entity_mapping PUT/DELETE = owner/admin。
2. 🔴 **ORM/DB 外键漂移**：`fk_entity_mapping_entity_type` 在 DB 里存在、ORM 未声明，
   且 ORM 注释「0164 去掉外键」指错了表（`models.py:2081-2083`）。
3. 🔴 **两个注册表失败模式相反**：data domain 未 warmUp → 500；layer rule 未 warmUp → 静默用默认常量。
4. 🔴 **`reloadAll()` 无调用方** ⇒ 改 `data_layer_rule` 必须重启进程。
5. 🔴 **bulk 与 confirm 两处把 `Session.rollback()` 当 savepoint 用** ⇒ 冲突时整批丢失，
   而响应仍报告已创建（见 [[data-quality]] 的同一反模式）。
6. 🔴 **NCR 三处不一致**：DB CHECK 允许、前端下拉提供（`EntityMappingPage.tsx:34-41`），
   但 `seed_business_objects.py` **不 seed NCR** ⇒ `businessObjectRegistry.isValid("NCR")` 为 False
   ⇒ **选 NCR 提交必 422**。
7. ⚠ **前端 `ENTITY_TYPES` / `DICT_TYPES` 硬编码**，与后端 DB 驱动注册表漂移
   （新增后端对象前端不显示；删除后端对象前端仍显示但提交 422）。
8. ⚠ **`AGENT_DATA_LAYERS` fallback 只有 3 个**（DIM/DWD/FEATURE）vs DB 的 7 层
   ⇒ **未 warmUp 与 warmUp 两种启动态下，Agent 可配置的层集合不同**。
9. ⚠ **同码多 key 时两个消费方取优方向相反**（`name.asc` vs `name.desc`）⇒ 可能给出不同供应商。
10. ⚠ **字典 seed 不在启动期跑** ⇒ prod 字典被清空后不自愈 + 文档写入硬 400。
11. ⚠ **`DocumentType` 枚举含 `QUALITY`**（字典里没有）⇒ 枚举不是真源；
    反向新增字典项时前端下拉不更新 ⇒ **后端能写、前端不能选**。
12. ⚠ **`term_dictionary` 无 PUT** ⇒ 改词条 = 删了重建；且术语全部进 prompt、无总条数上限。
13. ⚠ **无租户隔离**：`entity_mapping` 无 `org_id`/`tenant_id`，
    `owner` 只是**部门级 ACL 归属**；`data_domain.primary_org_id` 是元数据不是访问边界；
    字典与术语字典完全无组织维度 ⇒ 都是全局治理数据。
14. ⚠ **`enterprise_code` 大小写不归一 + 检索口径分裂（ILIKE vs 精确）** ⇒ 搜得到、查不到。
15. ⚠ **`listDictTypes` 是死代码** ⇒ 字典类型无法通过 API 管理。
16. ⚠ **`EntityMappingUpdate` 没有 `name` 字段** ⇒ 改业务名只能走 bulk 或重建。
17. ⚠ **`EntityMappingSearchHit` 刻意不暴露 `owner`/`match_rule`/`有效期`** ⇒ AutoComplete 下拉看不到治理字段。
18. ⚠ **`entity_mapping` 无服务端分页上限**时列表默认 `limit=200`；search 的 limit 上限 100。
19. ⚠ **sync 脚本写进来的行 `owner IS NULL`** ⇒ 非 admin 一律不可改；手工 create 的行
    owner = `actor.departments[0]` ⇒ 只有创建者所在部门能改。

## 相关条目

- [[value-domain-modeling]] — **值域建模 SSOT**：窄值域挂 `ontology_property.allowed_values`、
  宽值域建字典类；本条目讲的是**治理词表**（域/层/编码映射/字典/术语），两者互补不重叠
- [[data-model]] — `entity_mapping` 的列级 SSOT 与 `enterprise_key` 区间分配；本条目补充其写入语义与冲突行为
- [[data-quality]] — 兄弟域；`allowed_values` 被 DQ 的 VALIDITY 规则消费，也被术语字典的 LLM 建议写回
- [[data-lineage]] — 兄弟域；**两套层词表同名不同义**（本域 7 个前缀层 vs 血缘 7 个血缘层）
- [[business-domain]] — 采购域业务表与分层词表（`DWD_*` / `DIM_*`），是层前缀规则的实际输入
- [[nl2sql-engine]] — 术语字典的消费者（计划 prompt 注入 + `wrapUntrusted` 沙箱）
- [[ontology-discovery]] — 本体类 ↔ 业务对象 ↔ 编码映射三跳链的上游
- [[audit-log-system]] — `audit_outbox` 事件；bulk 的 INSERT 分支缺审计
- [[api-reference]] — 路由前缀与双注册（`main.py` + `_testapp.py`）的统一约定
- [变更 SSOT：feat-data-domain-layer](../changes/feat-data-domain-layer/summary.md) — 数据域实体化 + 数据层按数据源探测
- [变更 SSOT：feat-entity-mapping-model](../changes/feat-entity-mapping-model/summary.md) — 编码映射表与 enterprise_key 设计
- [变更 SSOT：2026-09-30-entity-mapping-sync-and-key-space](../changes/2026-09-30-entity-mapping-sync-and-key-space/summary.md) — 同步脚本与键空间
- [变更 SSOT：2026-12-02-pagination-and-document-type-dictionary](../changes/2026-12-02-pagination-and-document-type-dictionary/summary.md) — 文档类型字典与分页模板
