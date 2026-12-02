# 变更：2026-12-02-pagination-and-document-type-dictionary

- **日期**：2026-12-02
- **作者**：Claude / 9 任务批次（协调员派发，任务 1-8 各配独立审查）
- **Phase**：前端工程化（通用分页模板）+ 元数据域（文档类型字典 SSOT）
- **状态**：done（任务 9 端到端真实栈验证已完成，2026-12-02）
- **MEMORY**：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-pagination-template-dictionary.md`（已登记进 MEMORY.md 索引）
- **关联变更**：[2026-11-17-fix-ontology-tab-pagination](../2026-11-17-fix-ontology-tab-pagination/summary.md)（分页模板的本体管理页先例）
- **迁移版本**：`0187_system_dictionary.py`（25 字符，≤ 32 校验通过）
- **分支**：`feat/dictionary-and-pagination-template`（base `d2b827f2`，本批 8 个提交 `24449840`…`37437b9b`，全部审查收口）

---

## 1. 需求

**背景（两个独立痛点，一批解决）**：

1. **分页口径分裂**：前端各列表页自行硬编码 `pagination={{ pageSize: N }}`（迁移前扫描 42 文件 / 49 处；迁移 4 文件 5 处后余 38/44），缺 `showSizeChanger` / `showQuickJumper` / `showTotal`，pageSize 档位 10/20/50 各行其是；历史上已出过真实 bug（OntologyPropertyAdminPage「分页不可用、只能 2 条每页」）。仓库已有 `useTablePagination` hook（19 个文件在用），但没有成为强制规范，新页面继续照抄硬编码。
2. **文档类型三处口径分裂**：知识问答面板的类型下拉只有 4 种（且含后端不存在的 `POLICY`/`GUIDE` 死开关——`documentType` 参数后端从未生效）；目录/上传用前端常量 12 种；后端枚举 `DocumentType` 13 种（多一个 `QUALITY`）。

**验收标准（用户视角、可测量）**：

- 所有新写列表页的分页行为一致（页大小档位 10/20/50/100、默认 20、可快速跳页、显示总条数）；守卫测试使新硬编码一律红。
- 知识问答、上传、目录、筛选的类型下拉全部 = 字典 12 种（不再是 4 种死开关）。
- 字典可运行时增删（admin），新增类型无需改代码即可用于上传与筛选。
- 字典外类型在**全部 4 条文档写路径**被 400 拒绝。
- 通用分页模板写入 Harness 规则，作为仓库固定开发规范。

## 2. 设计评审

| # | 决策点 | 候选方案 | 取舍与最终决定 |
|---|---|---|---|
| D1 | 文档类型的 SSOT 放哪 | A. 字典表（运行时，admin 可增删）／ B. 继续硬编码后端枚举 ／ C. 前端常量为准 | **A**。类型是业务运营数据（会新增「8D 报告」这类值），硬编码每次都发版；字典表 + 12 项种子一次到位，前端降级兜底保下拉不为空 |
| D2 | 是否加 DB CHECK 钉死 `document_type` 取值 | A. CHECK 约束 ／ B. 应用层查字典 | **B（不加 CHECK，用户已裁决）**。字典可运行时新增，CHECK 会让字典新增的类型写不进数据；写入合法性由应用层查字典保证 |
| D3 | `DocumentType` 枚举去向 | A. 删除枚举 ／ B. 降级为「已知类型白名单」 | **B**。枚举保留作已知值白名单（`QUALITY` 注明「非字典成员：DB 零使用、前端从未出现，仅作白名单存档」）；字典有、枚举没有 ⇒ 允许 + warning；DTO/ORM 放开为 `str` |
| D4 | 知识问答类型过滤在哪层做 | A. Milvus 向量层存 document_type 维度 ／ B. 命中后在 catalog 层过滤 | **B**。Milvus schema 加维度是大动作（全量重建向量），本批命中后按 catalog 类型过滤（fail-closed：类型无法核验的命中丢弃）；A 挂账另批 |
| D5 | 分页模板载体 | A. 复用既有 `useTablePagination` hook 扩展 ／ B. 新写分页组件 | **A**。hook 签名不动（19 个调用点零回归），只补文档定位与服务端模式用例（`serverTotal` / `state` / `setPage`） |
| D6 | 守卫白名单形态 | A. 文件级 `string[]` ／ B. 处数级 `Record<file, count>` ／ C. 不设白名单一次全迁 | **B（审查修复轮升级）**。A 有实证漏洞：白名单内文件新加一处硬编码不被检出；C 改动面过大（38 文件/44 处，其中 8 个服务端分页须接后端 total）。B 断言「文件集合相等 + 处数相等」，只减不增 |
| D7 | 12 项种子数据放哪 | A. 迁移文件内联 ／ B. 独立 SSOT 模块 | **B（修复轮升级）**。迁移种子随集成夹具 TRUNCATE 消失，且与可重跑 seed 脚本两份必漂移 ⇒ 抽 `app/domain/dictionary_seed.py`（纯常量零副作用），迁移 0187 与 `scripts/seed_document_type_dictionary.py` 共用 |

## 3. 数据模型变更

**迁移 `0187_system_dictionary.py`**（`down_revision="0186"`，当前唯一 head）：

| 表 | 列 | 约束 / 索引 |
|---|---|---|
| `system_dictionary`（字典类型） | `id`(BigIntPk) / `dict_type`(String64) / `dict_name`(String128) / `description`(Text) / `enabled`(Bool, default true) / `created_time` / `updated_time`(server_default now()) | `uq_system_dictionary_type`(dict_type 唯一) |
| `system_dictionary_item`（字典项） | `id` / `dict_type` / `item_code`(String64) / `item_name`(String128) / `sort_order`(Int, default 0) / `enabled` / `remark`(Text) / 时间戳 | `uq_dictionary_item_code`(dict_type+item_code 唯一)、`ix_dictionary_item_type_enabled`(dict_type+enabled) |

- **12 项文档类型种子**：SSOT 在 `backend/app/domain/dictionary_seed.py`（`DOCUMENT_TYPE_ITEMS`：CONTRACT/8D_REPORT/AUDIT_REPORT/SPEC/SOP/QUALITY_AGREEMENT/INSPECTION_SPEC/REMEDIATION_REPORT/PURCHASE_SPEC/MEETING_MINUTES/SAFETY_SHEET/OTHER，中文名与 `sort_order`=10…120 逐字取自前端 `document.ts`）；迁移与 seed 脚本共用两段 INSERT（insert-if-absent，`ON CONFLICT DO NOTHING`）。
- **无 CheckConstraint 变化**（D2 决策：不加 DB CHECK）。
- ORM 注册：`app/models/dictionary_models.py`（约束名与迁移逐字一致）+ `app/domain/models.py` 末尾 10 行模块级 re-export——drift 校验与 alembic autogenerate 只认 `app.domain.models` 的 `Base.metadata`，漏 re-export ⇒ 两张新表被误报 `extra_table` / autogenerate 提议 DROP。
- `document_catalog.document_type` 列类型不变（String），仅 ORM/DTO 注解放开为 `str`（D3）。
- 菜单 seed：`seed_menu_config.py` 新增 `item.dictionaryConfig`（parent `section.foundation`，sort_order 425，path `/dictionaries`）。

## 4. 接口契约变更

**新增 4 个字典端点**（`/api/v1/dictionaries`，双注册 main.py + _testapp.py，openapi 对拍 parity 一致）：

| 方法 | 路径 | 鉴权 | 状态码 |
|---|---|---|---|
| GET | `/api/v1/dictionaries/{dictType}/items` | 登录（getCurrentUser） | 200 |
| POST | `/api/v1/dictionaries/{dictType}/items` | admin（getAdminOnlyActor） | **201**（对齐全仓资源创建惯例，审查裁决；brief 笔误 200 已纠正） |
| PUT | `/api/v1/dictionaries/items/{itemId}` | admin | 200 |
| DELETE | `/api/v1/dictionaries/items/{itemId}` | admin | 204 |

DTO（CamelModel camelCase）：`DictionaryItemRead/Create/Update/List`，字段 `itemCode/itemName/sortOrder/enabled/remark/dictType`；Update 不含 `itemCode`/`dictType`（主键/引用不可变）。同类型下 itemCode 唯一冲突 ⇒ 409。

**修改**：

- `searchDocuments`（rag_service）新增关键字参数 `document_type: str | None`：命中后按 catalog 类型过滤（fail-closed——回填失败且传了该参数 ⇒ 全部命中丢弃；`session=None` ⇒ 可见跳过 + warning）；类型查询与 name 回填合并为一次 `listDocuments`。
- `POST /documents` / `PUT /documents/{id}` / `POST /documents/upload` / `POST /documents/upload-async`：写入前经字典门 `ensureDocumentTypeInDictionary`，字典外 ⇒ 400「文档类型未配置：X」；PUT 仅在显式设置 `document_type` 时校验（`model_fields_set` 语义）。
- 前端 API 客户端 `api/dictionaries.ts`（路径不带 `/api/v1` 前缀，httpClient baseURL 已含）+ hook `useDictionaryItems(dictType, fallback)`（失败降级 fallback）。

## 5. 实现要点

**分页侧（Task 1-2）**：

- `frontend/src/utils/useTablePagination.ts` —— docstring 升级为「仓库通用分页模板」定位；签名未动；`TABLE_PAGE_SIZES = [10,20,50,100]` 默认 20；服务端模式 `{ serverTotal }` + `state` + `setPage`（回第 1 页保留 pageSize）。
- `frontend/src/tests/listPaginationTemplate.test.ts` —— 守卫（8 用例）：源码级扫描 `pages/**` + `components/**` 的 `.tsx`（排除 tests/__tests__，**不含 utils/**——hook docstring 有字面量会假红）；检测正则 `/pagination=\{\s*\{/g`（含空白变体）；`pagination={false}` 豁免；白名单双向断言（文件集合相等 + 处数相等）+ 条目存活断言。
- `frontend/src/tests/paginationBaselineAllowlist.ts` —— 基线 **38 文件 / 44 处**（处数由扫描脚本算准，非 1 的有 5 个文件：DataQualityPage 3 处；SemanticReleasePage / UsagePage / BulkImportModal / PreviewStep 各 2 处），逐条带迁移理由；本批迁掉 4 文件 5 处（AdminSystemConfigPage / SourcesPanel / RunsPanel / DiscoveryReviewPage×2）。
- 迁移统一写法：`const { pagination } = useTablePagination(); <Table pagination={pagination} />`；`AdminSystemConfigPage` 一并去掉 `hideOnSinglePage`（模板不隐藏分页条，用户可见的刻意变化）。

**字典侧（Task 3-7）**：

- ORM `app/models/dictionary_models.py`；种子 SSOT `app/domain/dictionary_seed.py`；幂等 seed `scripts/seed_document_type_dictionary.py`（校验口径「12 个预期 code 全在库」，允许管理员运行时新增）。
- service `app/services/dictionary_service.py`：CRUD + `isAllowedDocumentType` + 写入门 helper `ensureDocumentTypeInDictionary`（规范化 strip+upper → 查字典 enabled 项 → 400 / 枚举白名单外但字典内 ⇒ warning）；领域异常 NotFoundError(404)/ConflictError(409)，service 不 commit，路由层 commit。
- 写入门覆盖 4 条路径（Task 5 修复轮补齐三条同步路径）：`POST /documents`、`PUT /documents/{id}`、`POST /documents/upload`、upload-async；门在 API 边界（有意耦合 HTTPException，沿 `document_receive` 先例）。
- 枚举降级：`domain/enums.py::DocumentType` docstring 改为「已知类型白名单」；`domain/schemas.py` 三处 DTO + `domain/models.py` ORM 注解放开 `str`。
- 前端（Task 6-7）：字典配置页 `pages/DictionaryConfigPage.tsx`（业务基础信息 → 字典配置，菜单四件套齐：App.tsx 路由 / menu seed / 测试路由集 / i18n 双语对等；分页模板接线；destroyOnHidden + afterOpenChange 回填 + pendingFormValues 双路径清理）；4 个下拉点接线（DocumentQaInput / DocumentUploadModal / DocumentsPage 主组件+DocList / documentFilters 参数注入）；`DOCUMENT_TYPE_OPTIONS` 改名 `DOCUMENT_TYPE_FALLBACK_OPTIONS`（降级兜底，保留别名导出）；列渲染改字典取显示名、找不到回退原始 code（不吞旧数据）；守卫 `dictionarySeedConsistency.test.ts` 读后端 SSOT `dictionary_seed.py`（与后端防漂移测试互补不重复）。

## 6. 测试

全部数字来自各任务报告实测（TDD：先 RED 后 GREEN，每任务独立审查 + 修复轮复验）：

| 层 | 结果 |
|---|---|
| 分页 hook 用例（Task 1） | `useTablePagination.test.tsx` 12/12（原 9 + 新 3：服务端 total / 客户端不设 total / setPage 保留 pageSize） |
| 分页守卫（Task 2） | `listPaginationTemplate.test.ts` 8/8；回归 28 passed；变异探针 9 组实证（白名单内新增→红、空白变体→红、接线删除→红、`pagination={false}`→绿）；tsc 0 |
| 字典迁移（Task 3，真实 PG） | `test_dictionary_migration.py` 9 passed（round-trip / 种子恰 12 / 约束名双向 / insert-if-absent / seed 幂等不覆盖 / SSOT↔前端逐字一致）；`alembic check` 无 system_dictionary* 条目；`schema_drift --strict` 两张新表零漂移 |
| 字典 API（Task 4，真实 PG） | `test_dictionary_api.py` 5 passed + `test_route_auth_guard.py` 4 passed（新路由鉴权链合规）；双注册 openapi parity 对拍一致 |
| 写入门 + 过滤（Task 5，真实 PG） | `test_document_type_dictionary.py` 7 passed（4 条路径字典外 400 / 字典内 202 / 字典有枚举无 202 / 过滤生效）；`QUALITY`⇒400 与 `ZZZ_NEW_TYPE`⇒202 实证；指定三件套 54 passed / 2 failed（既有基线红，干净基线同红）；周边 106 用例全绿；ruff 净新增 0 |
| 字典配置页（Task 6） | `DictionaryConfigPage.test.tsx` 6 passed（含 destroyOnHidden 回填回归 + 污染护栏用例，变异验证真实有效）；后端菜单 `test_seed_menu_config.py` 7 passed（真实 PG）；`menuI18n` 键集对等绿 |
| 下拉统一（Task 7） | `dictionarySeedConsistency.test.ts` + `DocumentQaPanel.test.tsx` 5 passed（POLICY/GUIDE grep 零命中、12 项集合相等） |
| 前端全量（Task 7 终态） | **293 文件 / 2893 用例全绿 + tsc 0**（Task 2 时点 291/2883 → Task 6 时点 292/2888，随批次递增） |

覆盖率：本批新增代码均有对应测试文件；存量欠账（38 文件/44 处硬编码分页）以白名单基线登记，不属本批范围。

## 7. 安全审查

未单独触发 security-reviewer 流程（本批无 SQL Guard / 密钥 / 加解密改动）；鉴权与输入面由以下证据覆盖，结论 **LOW（无 CRITICAL/HIGH）**：

- 新路由鉴权：GET 登录态、写面 `getAdminOnlyActor`（`app/dependencies.py:382` 主流惯例），结构守卫 `test_route_auth_guard.py` 4 passed；审查员独立实测 ACL stub 拦截。
- 输入校验：字典门规范化（strip+upper）+ 长度约束（`min_length=1, max_length=30`）；字典外类型 400 拒绝且 detail 只回显规范化后的类型值，不泄漏内部状态。
- 无字符串拼接 SQL；两表 DDL + 参数化 INSERT（`:named` 绑定）。
- 冲突路径：同类型 itemCode 唯一 ⇒ IntegrityError 兜底转 409（审查核实无 500 风险）。
- 备案（INFO）：`wiki_catalog_registrar.py:68` 内部写入 `DocumentType.OTHER`（固定常量、字典成员，无绕门风险）。

## 8. 部署验证

**部署顺序与动作**（生产尚未部署；以下为发版 runbook 要点）：

1. **迁移先于镜像**：`alembic upgrade head`（0187）先行；回滚须先 `downgrade 0186` 再回滚镜像（种子随 downgrade 删除，字典运行时新增项会丢，回滚前如有运营数据先备份两表）。
2. **双注册**：字典路由已同块挂 `main.py` 与 `_testapp.py`（既有红线，新路由两条都要挂）。
3. **菜单 seed + 路由集**：`item.dictionaryConfig` 随发版播种；`test_seed_menu_config.py` 的硬编码路由集已同步 `/dictionaries`。
4. **前端重建镜像**（`DictionaryConfigPage` 等新页面进镜像）；后端镜像构建用 `scripts/build_backend_images.sh`（非 compose）。
5. 本地/测试库迁移已实测：0187 round-trip + `alembic current` = 0187 + 种子恰 12 行（`test_dictionary_migration.py` 9 passed）。

**端到端容器冒烟清单**（Task 9 实测回填，2026-12-02；证据全文见 `.superpowers/sdd/2026-12-02-pagination-and-document-type-dictionary/task-9-report.md`）：

1. `GET /api/v1/dictionaries/DOCUMENT_TYPE/items` ⇒ **12 项** HTTP 200（`itemCode/itemName/sortOrder/enabled` camelCase 契约逐字符合）——PASS
2. 上传 `documentType=NOT_IN_DICT` ⇒ **400**「文档类型未配置：NOT_IN_DICT」；`documentType=SOP` ⇒ **201**（`/upload` 为同步 ingest 路由，`status_code=201`；brief 写 202 是口误——202 属于 `POST /documents` 异步路径，Task 5 集成测试实测 202）——PASS
3. `GET /api/v1/menu-config` ⇒ 含 `item.dictionaryConfig`（path `/dictionaries`，sort_order 425）——PASS
4. 前端 `GET /dictionaries` ⇒ HTTP 200；bundle 自检：`dictionaryConfig` 命中 4 处、「字典配置」2 处；旧 4 种死开关（POLICY/GUIDE）在文档问答链路零残留（bundle 中 POLICY 命中来自 wiki 模块 i18n `wikiPages.ts`，与文档类型无关；GUIDE 零命中）——PASS
5. 知识问答面板类型下拉 = 12 项：数据源即字典 API（冒烟 1 实测 12 项）+ `DocumentQaPanel` 测试断言 12 项集合相等——PASS
6. **QA 过滤链真实容器实证**（`rag_service.searchDocuments` 直连真实 Milvus + PG，混合语料：SOP×3 文档 + 新上传 CONTRACT×1）：无过滤 n=8；`document_type=SOP` ⇒ n=7（CONTRACT 块被滤除）；`document_type=CONTRACT` ⇒ n=1（仅 CONTRACT 文档）——PASS（fail-closed 同时验证：CONTRACT 语料为零时过滤结果 n=0）

**构建与部署注意（本批新增基础设施坑）**：

- `docker buildx` 元数据解析在镜像源 403/上游黑洞时会**无限挂起**（本次 `qa-system-backend-base`、`python:3.12-slim`、`docker/dockerfile:1.7` 先后挂起 10-15 分钟）；绕过组合拳：① 本地 registry（`registry:2` @ localhost:5001）承接本地-only 基础镜像 + `--build-arg RUNTIME_BASE`；② 语法镜像不可本地化 ⇒ `-f` 临时去掉首行 `# syntax=`（业务 Dockerfile 无 1.7 特有特性，BuildKit 内建前端兼容）；③ **不要**用 `--build-context` 覆盖 `python:3.12-slim`——会改父层 digest 使 builder 阶段 apt 层缓存全失（15 分钟 apt 重跑）；④ `-f` 指向 context 外的 /tmp 会连带 walk /tmp 报 xattr 权限错 ⇒ 临时 Dockerfile 必须放 context 根内（用完即删）。
- 构建脚本自检标记仍是旧批次（agent_tools_procurement 等）；本批改用镜像内 grep `ensureDocumentTypeInDictionary` / `DOCUMENT_TYPE_ITEMS` / `0187_system_dictionary.py` 实证新码已入镜像。
- 冒烟专用账号 `smoke_dict`（DB 直插 bcrypt + admin 角色，未触碰任何既有用户），验证后已删除；两条冒烟文档（SOP/CONTRACT）经 API 删除（204），未留残留。

## 9. 遗留与后续

> MEMORY 索引：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-pagination-template-dictionary.md`（MEMORY.md「仓库真相类」已登记）。

**分页侧**：

- **白名单存量 38 文件 / 44 处**待逐批迁移（守卫只保证不再新增）：admin 批量表 8 条优先（行数可控）；**服务端分页 8 条**须同时接后端 limit/offset + total，不能只换 hook；`pages/OntologyPage.tsx` 是搜索弹窗内表，建议改 `pagination={false}`（比接模板更贴合语义）。
- `AdminSystemConfigPage` 去掉 `hideOnSinglePage` ⇒ 分页条恒显示，属用户可见的刻意变化，发版说明需提一句。
- 守卫 Low 挂账：正则仍要求 `=` 与 `{` 紧邻（`pagination = { { } }` 空格变体可绕）；`wiredTables` 只验标识符形态不验来自 hook；白名单计数是软约束（蓄意改一处计数即绕）；扫描范围限 pages/+components/（新增顶层目录须同步 `SCAN_DIRS`）。

**字典侧**：

- **关联类型 9 种**（`DOC_RELATION_TYPE_OPTIONS`）未字典化 —— 另一维度，另批。
- **Milvus 无 document_type 维度** ⇒ 命中后过滤（D4）；过滤后不足 top_k 不回填（需二次查询）；`session=None` 时过滤跳过（已可见化 warning）。
- **PUT 显式传 `documentType: null`**：门假放行 → service setattr None → IntegrityError 500（本批之前同路径同结果，非回归；后续批次在门里对 PUT 显式 None 拒 400）。
- **updateItem 的 remark 用 `is not None` 判空** ⇒ 显式传 null 无法清空备注（后续批用 `exclude_unset` 修）。
- **死别名 `DOCUMENT_TYPE_OPTIONS`**：接线后已无消费点，后续删或统一迁移到 FALLBACK 命名。
- 文档中心页一次挂载最多 4 次字典 GET 无缓存（幂等小数据；接线点增多再收）；字典配置页 Tabs label 渲染原始 `dictType` 串（扩展字典类型时 i18n 化）；集成测试未隔离速率限制（跨文件连跑可能 429 假红）；后端防漂移测试 `pairs[:12]` 切片假设 + 注释陈旧（fail-safe 但报错困惑）。

**Task 9 验证层结果（2026-12-02 终态）**：

- 本地开发库迁移：`alembic upgrade head` 0186→0187 + `alembic current` = **0187 (head)**
- 真实 PG 集成（qa_metadata_test_sdd）：5 文件 **65 passed / 2 failed**——2 失败均为 `test_document_catalog_api` 既有基线红（`test_create_get_roundtrip` / `test_list_filter_by_security_level`，与本批无关，干净基线同红）
- 前端全量 + tsc：**293 文件 / 2893 用例全绿 + tsc 0**（110.7s）
- ruff 改动文件：净新增 **0**——批内新文件仅 `dictionaries.py` B008×8（FastAPI Depends 既有基线）；legacy 文件（documents.py B904×2、enums.py UP042×41、rag_service B905/I001 等）与 main 逐文件统计完全一致

## 关联

- **Rules**：[前端列表分页规范](../../rules/前端列表分页规范.md)（本批固化的仓库开发规范）· [变更记录强制规范](../../rules/变更记录强制规范.md)
- **Wiki**：[data-model.md §通用字典配置](../../wiki/data-model.md)（两表结构 + SSOT 登记）
- **先例变更**：[2026-11-17-fix-ontology-tab-pagination](../2026-11-17-fix-ontology-tab-pagination/summary.md)（分页模板先例）
- **计划 / 设计稿**：`docs/superpowers/plans/2026-12-02-pagination-and-document-type-dictionary.md` · `docs/superpowers/specs/2026-12-02-pagination-template-and-document-type-dictionary-design.md`
- **代码事实源**：`frontend/src/utils/useTablePagination.ts` · `frontend/src/tests/listPaginationTemplate.test.ts` · `frontend/src/tests/paginationBaselineAllowlist.ts` · `backend/app/domain/dictionary_seed.py` · `backend/app/services/dictionary_service.py` · `backend/alembic/versions/0187_system_dictionary.py`
