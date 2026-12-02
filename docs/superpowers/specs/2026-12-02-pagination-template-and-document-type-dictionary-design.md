# 通用分页模板 + 文档类型字典统一 —— 设计

> 2026-12-02 用户需求：① 系统参数 / 本体发现（发现源·运行·评审）三处列表没有分页，
> 改成与本体管理 tab 页一致的分页，并把分页做成**通用模板**、写入 Harness 策略作为固定开发模板；
> ② 文档类型口径不统一（知识问答 4 种 vs 文档关联/上传 12 种），统一为 12 种并新增
> 「维护文档类型」的字典配置功能（菜单挂在业务基础信息下）。

## 背景与现状（探查结论）

### 分页现状

| 位置 | 文件:行 | 当前写法 |
|---|---|---|
| 系统参数 | `frontend/src/pages/AdminSystemConfigPage.tsx:150` | `pagination={{ pageSize: 20, hideOnSinglePage: true }}` |
| 发现源 | `frontend/src/pages/discovery/SourcesPanel.tsx:178` | `pagination={{ pageSize: 20 }}` |
| 运行 | `frontend/src/pages/discovery/RunsPanel.tsx:134` | `pagination={{ pageSize: 20 }}` |
| 评审候选 | `frontend/src/pages/DiscoveryReviewPage.tsx:464` | `pagination={{ pageSize: 20 }}` |
| 评审发现项 | `frontend/src/pages/DiscoveryReviewPage.tsx:478` | `pagination={{ pageSize: 20 }}` |

本体管理页的 5 个 Tab 已统一用 `frontend/src/utils/useTablePagination.ts`（pageSize 20 +
10/20/50/100 + 快速跳页 + 共 N 条 + 受控 current），并有源码扫描守卫
`frontend/src/tests/ontologyTabPagination.test.ts`。

**全仓规模**：19 个文件已用 `useTablePagination`；42 个文件仍有硬编码 `pagination={{...}}`
（分布写法 9 种，含 `showSizeChanger: false` / `hideOnSinglePage` / `defaultPageSize` 等）。
另有 33 处 `pagination={false}` —— 弹窗内小表格，属**另一语义**（不翻页），不应被模板吞掉。

### 文档类型现状（两套口径）

| 口径 | 定义位置 | 数量 | 备注 |
|---|---|---|---|
| 知识问答 4 种 | `frontend/src/components/documents/DocumentQaInput.tsx:18-23`（组件内私有常量） | 4 | `CONTRACT/POLICY/GUIDE/OTHER`，其中 **POLICY/GUIDE 不在后端枚举内** |
| 目录/上传 12 种 | `frontend/src/types/document.ts:28-41` `DOCUMENT_TYPE_OPTIONS` | 12 | 被 `documentFilters.ts` / `DocumentUploadModal.tsx` / `DocumentsPage.tsx` 消费 |
| 文档关联 9 种 | `frontend/src/types/document.ts:72-82` `DOC_RELATION_TYPE_OPTIONS` | 9 | **关联类型 ≠ 文档类型**，是另一维度，本批不动 |
| 后端枚举 | `backend/app/domain/enums.py:317-336` `DocumentType` | **13** | 比前端多一个 `QUALITY`（DB 中零使用） |
| 文档关联后端枚举 | `backend/app/domain/enums.py:355-369` `DocEntityRelationType` | 9 | 与前端一致 |

**根因**：知识问答的 `documentType` 是**死开关** —— `backend/app/services/rag_qa_service.py:149-154`
只把 `security_level` 传给 `searchDocuments`，`dto.document_type` 从未被使用；
`searchDocuments()`（`rag_service.py:264`）也没有该参数。

### 字典配置现状

无通用字典表。最接近的三类都不是「类型→选项集」结构：
`term_dictionary`（NL2SQL 术语，非本需求）、`system_config`（KV）、`menu_config`（菜单树）。

## 决策记录（用户确认）

| 决策点 | 结论 |
|---|---|
| 字典形态 | **通用字典表**：`system_dictionary`（字典类型）+ `system_dictionary_item`（字典项）两表，带 `dictType` 维度；本期只有 `DOCUMENT_TYPE` 有数据，后续可加别的字典 |
| 类型 SSOT | **字典表为 SSOT**：前端下拉 / 后端写入校验都查字典；后端 `DocumentType` 枚举降级为「已知类型白名单」（开发期 + 回归清单），不再是写入硬门 |
| DB CHECK | **不加** `document_catalog.document_type` 的 CHECK（现在也没有）——否则字典新增的类型写不进数据。写入合法性由应用层查字典保证 |
| 知识问答过滤 | **同时接通过滤链**：`rag_qa_service → rag_service.searchDocuments(document_type=…)`，命中后按 `document_catalog.document_type` 过滤。否则「统一 12 种」只是把 4 档死开关换成 12 档死开关 |
| 分页模板 | **复用并升级已有 `useTablePagination`**，不新造组件（19 处调用点已在用，改组件形态会破坏既有调用）；补服务端分页模式与「弹窗内不翻页」豁免语义；加**基线白名单守卫**把 42 处现存硬编码登记为待迁移，白名单只减不增 |
| Harness 策略 | 新增 `Harness/rules/前端列表分页规范.md`，并在 `Harness/agents/owner.md` 索引登记 |

## 一、通用分页模板

### 1.1 模板形态

**保持 hook 形态**（`frontend/src/utils/useTablePagination.ts`），理由：19 个文件已按
`const { pagination } = useTablePagination()` 调用，改成 `<StandardTable>` 组件需要改全部调用点，
收益不抵风险；hook 的核心价值是**受控 current + 统一 pageSizeOptions**，组件包装反而不便做受控。

新增/明确的能力：

| 能力 | 说明 |
|---|---|
| 客户端分页（既有） | `useTablePagination()` → `pagination` 直接给 antd Table；antd 按 dataSource 长度算页数 |
| 服务端分页（新增） | `useTablePagination({ serverTotal })` → 传后端 total，页面用 `state` 算 limit/offset 发请求；切换过滤条件用 `setPage(1)`（保留用户选的 pageSize） |
| 弹窗内不翻页（新增语义） | 弹窗内小表格用 `pagination={false}`，**不套模板**（既有 33 处保持不变） |
| 页大小档位 | `TABLE_PAGE_SIZES = [10, 20, 50, 100]`（既有常量，导出供后端 limit 校验复用） |

### 1.2 守卫（防止回退）

新增 `frontend/src/tests/listPaginationTemplate.test.ts`：

- **A 段（白名单基线）**：扫描 `frontend/src/pages/**` 与 `frontend/src/components/**` 的 `.tsx`，
  找出含 `pagination={{` 的文件。**白名单**（`frontend/src/tests/paginationBaselineAllowlist.ts`）
  登记现存 42 处硬编码文件；断言「命中集合 ⊆ 白名单」⇒ **新写的硬编码一律红**，
  白名单只减不增（每迁移一处就从白名单移除）。
- **B 段（目标页强制）**：系统参数 / 发现源 / 运行 / 评审候选 / 评审发现项这 5 处必须
  同时出现 `useTablePagination` 与 `pagination={pagination}`（照 `ontologyTabPagination.test.ts` 的
  源码扫描口径）。
- 白名单须带**迁移理由注释**，便于后续批次清理。

> 白名单是**过渡态**：本次不要求一次迁完 42 处（涉及 33 个页面的行为变更风险大），
> 但从本次起**新增列表必须用模板**，且每批顺带清理若干白名单条目。

### 1.3 Harness 策略

新增 `Harness/rules/前端列表分页规范.md`：

- 强制口径：列表页 `antd Table` 一律用 `useTablePagination()`；禁止 `pagination={{ pageSize: N }}` 硬编码；
  弹窗内表格用 `pagination={false}`（显式豁免）。
- 服务端分页：`useTablePagination({ serverTotal })` + `state` 算 limit/offset。
- 与 `Harness/rules/国际化与多语言规范.md` 同级，`Harness/agents/owner.md` 索引登记。
- 守卫测试路径写进规则正文（让后续开发者知道红线由哪个测试守着）。

## 二、文档类型字典统一

### 2.1 数据模型（迁移 0187）

```
system_dictionary                      -- 字典类型（本期只有 DOCUMENT_TYPE）
  id            BigIntPk
  dict_type     String(64)  UNIQUE     -- 'DOCUMENT_TYPE'
  dict_name     String(128)            -- '文档类型'
  description   Text        nullable
  enabled       Boolean     default true
  created_time / updated_time

system_dictionary_item                 -- 字典项
  id            BigIntPk
  dict_type     String(64)             -- 冗余存 dict_type（免 join 过滤；与父表按 dict_type 关联）
  item_code     String(64)             -- 'CONTRACT'
  item_name     String(128)            -- '合同'
  sort_order    Integer    default 0
  enabled       Boolean     default true
  remark        Text        nullable
  created_time / updated_time
  UNIQUE (dict_type, item_code)
  INDEX (dict_type, enabled)
```

- 迁移 `0187_system_dictionary.py`，`down_revision = "0186"`。
- 种子：随迁移 INSERT（insert-if-absent，`ON CONFLICT DO NOTHING`）12 项 `DOCUMENT_TYPE`，
  `sort_order` 按现行 `DOCUMENT_TYPE_OPTIONS` 顺序（10/20/…/120），中文名与前端现文案逐字一致。
- **12 项取自 `frontend/src/types/document.ts`**（用户口径的「12 种」）；
  后端枚举多出的 `QUALITY` **不进字典**（DB 零使用、前端从未出现），
  枚举保留该值但标注为「已知类型白名单，非字典成员」。

### 2.2 后端 API

新路由 `backend/app/api/v1/dictionaries.py`（**双注册**：main.py + _testapp.py）：

```
GET    /api/v1/dictionaries/{dictType}/items      # 读启用项（供前端下拉 / 写入校验）
       → { items: [{ code, name, sortOrder }] }
POST   /api/v1/dictionaries/{dictType}/items      # admin 新增项
PUT    /api/v1/dictionaries/items/{itemId}        # admin 改项（改名/排序/启停）
DELETE /api/v1/dictionaries/items/{itemId}        # admin 删项
```

- ACL：读 = 登录用户（`getCurrentUser`）；写 = admin（`requireAdmin`）。
- 写入校验改造：`backend/app/api/v1/documents.py:640` 的
  `DocumentType((document_type or "OTHER").strip().upper())` 改为
  **查字典**（`dict_type='DOCUMENT_TYPE'` 且 `enabled`）⇒ 不在字典 ⇒ 400「文档类型未配置」。
  保留 `DocumentType` 枚举导入用于「已知类型白名单」提示（不在白名单但字典里有 ⇒ 允许，仅告警日志）。
- `DocQaRequest.document_type` 保持 `str | None`，但**真正生效**（见 2.3）。

### 2.3 知识问答过滤链接通

链路：`rag_qa_service.answer_stream` → `rag_service.searchDocuments(..., document_type=…)`。

- `searchDocuments` 新增 `document_type: str | None = None` 参数。
- Milvus 侧**无 document_type 字段**（向量库不存业务维度）⇒ 采用
  **命中后过滤**：拿到 hits → 按 `document_id` 关联 `document_catalog` 取 `document_type` →
  过滤掉不匹配项。过滤后不足 `top_k` 时**不回填**（Milvus 已按 topK 取回，回填需再查一次，
  本批不做；记录为口径限制）。
- 与既有 `document_name` 回填同事务同 session，复用 `listDocuments(session, document_ids=…)`。
- 空过滤值（None）= 不按类型过滤（向后兼容）。

### 2.4 前端

**新增页面** `frontend/src/pages/DictionaryConfigPage.tsx`：

- 菜单：**业务基础信息**（`section.foundation`）下新增子菜单「字典配置」
  （`item.dictionaryConfig`，path `/dictionaries`，seed 于 `backend/scripts/seed_menu_config.py`）。
- 页面结构：顶部 `dictType` 页签（本期只有「文档类型」有数据，其余字典类型后续接入），
  下方字典项表格（code / name / sortOrder / enabled / 备注 / 操作）。
- 表格分页：**用 1 的通用模板**（`useTablePagination`）。
- 增删改走 admin 权限，非 admin 只读（`requireAdmin` 语义与既有 admin 页一致）。

**类型下拉统一**：

- 新增 `frontend/src/api/dictionaries.ts`：`fetchDictionaryItems(dictType)`。
- 新增 `frontend/src/hooks/useDictionaryItems.ts`：拉取 + 缓存 + 失败降级
  （降级到内置静态常量，保证下拉不为空 —— 与后端「读取失败不毁页面」一致）。
- 替换点：
  - `DocumentQaInput.tsx:18` 的**私有 4 种常量删除**，改用 `useDictionaryItems('DOCUMENT_TYPE')`。
  - `types/document.ts:28` 的 `DOCUMENT_TYPE_OPTIONS` 保留为**降级兜底常量**（同名标注），
    运行时优先用字典。
  - `DocumentUploadModal.tsx:388` / `DocumentsPage.tsx:1006` 的类型下拉改走字典。
- 静态常量与字典的一致性由**守卫测试**保证（字典种子 12 项 code 集合 == 降级常量集合）。

### 2.5 前后端口径收敛

- `backend/app/domain/enums.py` 的 `DocumentType` docstring 改为：
  「**已知类型白名单**；运行时可用类型以字典表 `DOCUMENT_TYPE` 为 SSOT（见
  `Harness/wiki/data-model.md`）。新增运行时类型**无需改本枚举**；本枚举仅用于开发期白名单与回归清单。」
- `frontend/src/types/document.ts` 的 `DocumentType` 联合类型同步标注为「已知类型」而非全集。

## 三、测试与验收

| 层 | 用例 |
|---|---|
| 后端单测 | 字典 service：增删改查、唯一约束、启用过滤 |
| 后端集成（真实 PG） | 字典 API 读写 + ACL（非 admin 403）+ 种子 12 项断言 + 迁移 0187 round-trip |
| 后端集成 | 上传文档写入校验：字典内类型可写 / 字典外类型 400 / 禁用类型 400 |
| 后端集成 | 知识问答过滤：按类型过滤后 citations 只含该类型文档 |
| 前端单测 | 字典配置页：渲染/新增/改名/启停/删除 + 分页模板接入 |
| 前端单测 | `DocumentQaInput` 使用字典下拉（12 种，不再是 4 种死开关） |
| 前端守卫 | `listPaginationTemplate.test.ts`：目标 5 处强制 + 白名单只减不增 |
| 前端守卫 | 字典种子与前端降级常量 code 集合一致 |

## 四、影响面与部署

- 迁移 0187 先于镜像；新表无历史数据回填需求（字典为空即可，种子自带）。
- 新路由双注册（`main.py` + `_testapp.py`）。
- 菜单 seed 新增一项 ⇒ 同步 `backend/app/tests/integration/test_seed_menu_config.py`
  的**硬编码路由集**（既有先例：加路由必须同步该集合）。
- 前端新增页面 ⇒ 重建前端镜像（`scripts/build_frontend_image.sh`）。
- 不动 `DOC_RELATION_TYPE_OPTIONS`（9 种关联类型是另一维度）。

## 五、非目标

- 关联类型（9 种）字典化 —— 另一维度，另批。
- 字典项的**生效值域校验**（如某类型只能有 20 个字符）—— 不做。
- Milvus 侧存 document_type 维度以做**向量层**过滤 —— 本批用命中后过滤。
- 字典项的国际化多语言字段 —— 后端目前仅中文（与既有规范一致）。
- 一次性迁移 42 处现存硬编码分页 —— 白名单只减不增，逐批清理。

## 六、关联

- 既有分页 hook：`frontend/src/utils/useTablePagination.ts`
- 既有本体分页守卫：`frontend/src/tests/ontologyTabPagination.test.ts`
- 术语字典（不同用途）：`backend/app/domain/models.py` `TermDictionary`
- 文档类型枚举：`backend/app/domain/enums.py` `DocumentType`
- 变更记录：`Harness/changes/2026-12-02-pagination-and-document-type-dictionary/summary.md`
