# 变更：2026-12-05-batch4a-graph-pilot

- **日期**：2026-12-05
- **作者**：Claude / 8 任务批量（协调员派发，每任务独立审查 + 修复轮；Task 1 实现者 429 死亡后控制器接管）
- **Phase**：交付 4 批 4a —— 图谱试点（供应商—合同—条款）
- **状态**：**done**（8 任务全收口；端到端冒烟 + A5 回归回填）
- **关联变更**：[批 3a](../2026-12-03-batch3b-publish-and-retrieval-cutover/summary.md)（版本化向量底座 + 发布链）、[交付 3 尾项](../2026-12-04-historical-citation-version-anchor/summary.md)（引用锚点 versionId/pageNumber/blockIds）
- **迁移版本**：**0192**（`contract_clause_candidate`）
- **设计稿**：`docs/superpowers/specs/2026-12-05-batch4a-graph-pilot-design.md`
- **计划**：`docs/superpowers/plans/2026-12-05-batch4a-graph-pilot.md`
- **缺口分析**：`docs/superpowers/specs/2026-12-05-delivery4-graph-multimodal-gap-analysis.md`
- **分支**：`feat/batch4a-graph-pilot`

---

## 1. 需求

交付 4（图谱与多模态）用户裁决：**两批切分**（4a 图谱试点 / 4b 多模态）、**LLM 抽取 + 人工复核**、
**音视频排除**。批 4a 目标：合同条款「LLM 抽取 → 人工复核 → 发布入图 → 关系追溯到页和条款」闭环，
含既有删除语义缺陷修复与本体的合同/条款类种子。

红线：试点限 CONTRACT / 抽取不阻塞管线 / 锚点幻觉拒绝 / 证据非空 / 四眼 / 只 ACCEPTED 入图 /
追溯终点在图内（节点属性直达）。

## 2. 批次任务台账

| Task | 内容 | 状态 | Commit |
|---|---|---|---|
| 1 | 删除语义修复：清 `document_entity_relation` 行 + Neo4j Contract 孤儿 | done 审查通过 | `a66a1125` |
| 2 | 本体 Contract/Clause 类种子（幂等 + syncMissingGraph） | done 审查通过 | `c4249af5` |
| 3 | 候选表 ORM + 迁移 0192（五态/证据非空/幂等键/四眼列） | done 审查通过 | `327113bf`（+ 设计稿回写 `d045ab8e`） |
| 4 | LLM 条款抽取管线（锚点校验/幂等/失败不阻塞/Token 记账） | done 审查通过（修复轮 1） | `4d1044ee` + `570bbb78` |
| 5 | 复核 API + 发布入图（Clause 锚点属性 + HAS_CLAUSE） | done 审查通过（修复轮 1+2；终审修复 `4a8f3404`） | `e64ab25f` + `508c6633` + `8c714919` + `4a8f3404` |
| 6 | 引用锚点↔图谱桥接 + 删文档清 Clause | done 审查通过（修复轮 1） | `790153f5` + `d9980fc4` |
| 7 | 前端候选复核面 | done 审查通过 | `f5cb55ae` |
| 8 | 端到端验证 + 收口 | done | 本 commit |

## 3. 关键实现

### 3.1 删除语义（T1）

- 关联行按**业务编号** `entity.document_id` 删（不是 catalog 自增 PK；键位碰撞有测试）。
- Neo4j：`deleteBusinessEntityNode("Contract", document_id)`（DETACH DELETE）→ T6 增 `Clause`
  （按节点属性 `documentId`）。图写失败 warning + `_graphDeleteFailed`，不阻塞 DB。
- 测试隔离：`DOCUMENT_GRAPH_CLEANUP_ENABLED` 生产默认开；根 conftest 关（unit 作用域会打 7687），
  integration per-test 开（URI 已钉 7688）。开关**调用时读 `os.environ`**（`getSettings` lru_cache 陷阱）。

### 3.2 候选域（T3）

五态 `CANDIDATE/NEEDS_EVIDENCE/ACCEPTED/REJECTED/MERGED`；`evidence_refs` 非空 CHECK；
`extracted_by`（四眼）+ `reviewed_by/reviewed_time`；幂等表达式唯一索引
`(version_id, COALESCE(clause_no,''), content_hash)`（NULL 条款号下普通 UNIQUE 会失效）；
FK RESTRICT 挂 catalog/version；`deleteDocument` 删除序含候选。

### 3.3 抽取（T4）

- 触发：`_executePipeline` 在发布链后 `runContractClauseExtractionGuarded`；失败只 warning。
- 锚点：blockIds 非空 ⊆ 输入块集合；有页码块要求 pageNumber 命中；**全无页码块（DOCX/XLSX）**
  ⇒ pageNumber=NULL + 强制 NEEDS_EVIDENCE（控制器裁决：缺页不是幻觉）；幻觉锚点整条丢弃。
- 低置信/缺失 ⇒ NEEDS_EVIDENCE（阈值 0.6）；prompt 块文本 wrapUntrusted(DOCUMENT_CONTEXT)。
- Token 记账：`TokenUsageService.recordUsage(purpose="contract_clause_extract")`，**解析前提交**。

### 3.4 复核 + 入图（T5）

- `GET /api/v1/contract-clauses`（admin，`{rows,total}`）/ `POST /{id}/review`（admin）。
- 状态机：仅 CANDIDATE/NEEDS_EVIDENCE 可决策；ACCEPTED 再 ACCEPT 幂等；终态 409。
- 四眼：`reviewed_by != extracted_by`；`extracted_by is None` ⇒ 拒绝。
- ACCEPT：先写图（Contract upsert → Clause MERGE → HAS_CLAUSE）→ commit DB；图写失败 DB 不变；
  commit 失败只补偿**本次新建**节点（`wasPreExisting` 保护幂等重确认），中途失败同样回滚。
- Clause key=`{document_id}:v{version_id}:{clause_no or candidate.id}`（**含版本**：多版本=多节点，旧版本复核不覆盖新版本锚点）；属性含 versionId/pageNumber/blockIds 等。

### 3.5 桥接（T6）

GRAPH 路条款证据：`listClauseNodes`（白名单 label，LIMIT 1..1000）→ matchTerms →
**密级 + `ai_context_enabled` 双闸 fail-closed** → `kind="CLAUSE"` / `source=LIVE` /
`sourceRef(object="Clause", recordKey=key, documentId, page)`；异常 warning 跳过，路由不失败。

### 3.6 前端（T7）

`/contract-clauses`：列表 + 状态过滤 + 分页模板（`useTablePagination({serverTotal})`）+
确认/拒绝（仅 admin）+ 原文按钮（`fetchDocumentSource(evidenceRefs[0].documentId,"inline",versionId)`，
直调 `/source?versionId=`，不用 `/preview`）。菜单挂 `section.foundation`，i18n 双语。

## 4. 已知设计限制

- 条款事实节点**文档私有**（跨版本合并/共指另批）；Clause key 含 version_id（多版本=多节点）。
- GRAPH 条款证据：`entity_filter` 非空（含空交集）时整体跳过（Clause 节点无实体键，fail-closed）；
  条款事实未做域切片（文档无域标签，跨域可见性依赖密级 + ai_context_enabled 闸）。
- `listClauseNodes` 无 ORDER BY（试点小集；规模上来需按域收窄/分页）。
- 邻接/遍历 API 节点 DTO 未暴露节点属性（图内属性已在 Neo4j；API 直达另批加性扩展）。
- 零候选重索引会再次调用 LLM（未做负缓存，试点已知成本）。
- 并发同 `clauseGraphKey` 的发布/补偿竞态（既有类问题；`SELECT FOR UPDATE` 只锁同一候选行）。

## 5. 影响面

| 层 | 变化 |
|---|---|
| DB | 迁移 0192 新表；`deleteDocument` 删除序 + 关联行清理 |
| Neo4j | 白名单 +`Clause`/`HAS_CLAUSE`；Clause 节点（锚点属性）；删文档清 Contract/Clause |
| 后端 | 新服务 `contract_clause_prompt/service`、`contract_graph_service`、`knowledge/clause_evidence`；API `contract_clauses.py`（双注册）；worker 钩子 |
| 前端 | 新页 + API + 类型 + 路由 + 菜单 + i18n |
| LLM | 新 prompt（每次抽取一次调用，Token/成本入库） |

## 6. 硬验收项

- 删除语义：关联行 + Neo4j 孤儿零残留，不误删他人（键位碰撞测试）。
- 抽取：非 CONTRACT 跳过 / 幂等 / 锚点幻觉拒绝 / 失败不阻塞 / Token 记账。
- 复核：admin 守卫 / 四眼（含 NULL extracted_by）/ 只 ACCEPTED 入图 / 终态 409 / 幂等发布。
- 桥接：sourceRef 带图侧键；ACL + ai_context_enabled fail-closed。
- 前端：列表/过滤/分页/确认/拒绝/锚点跳原文。
- 端到端：从关系追溯到页和条款（图内属性直达）。

## 7. 测试汇总

| 套件 | 结果 |
|---|---|
| 批 4a 6 个新集成文件（extract/review/bridge/delete/ontology seed/migration） | **86 passed**（终审修复后） |
| 相邻回归（catalog/worker/versions/index_run/search_cutover/route_auth/citation） | **106 passed + 2 既有基线红**（`test_create_get_roundtrip` / `test_list_filter_by_security_level`） |
| 前端全量 | **295 files / 2907 tests passed**；`tsc --noEmit` 0 |
| ruff（本批改动 27 个 py 文件） | 31 项全为既有文件 import/type 债；**新文件 0 问题**（净新增 0） |

## 8. 部署验证（真栈冒烟，2026-12-05）

重建 `qa-system-backend` / `qa-system-frontend` 镜像 + 重打 `qa-backend:offline`（worker）+
recreate 三容器 + `alembic upgrade head`（0192）。新建冒烟管理员账号（未动既有账号）。

2 页中文采购合同 PDF（供应商/金额/8 条条款）全链路：

1. `POST /documents/upload-async` ⇒ job SUCCEEDED、index_run VERIFIED（version 86 / parse_run 71）；
2. 自动抽取 ⇒ **17 条候选**（deepseek-flash；页码/块链/证据齐全）；
3. ACCEPT 条款 2.3 ⇒ Neo4j `Clause{HT-2026-1205-001:2.3}` 属性 versionId=86/pageNumber=1/
   blockIds/clauseType=penalty/counterparty；`Contract-[HAS_CLAUSE]->Clause` 边在；邻接 API 返回该 Clause；
4. REJECT ⇒ REJECTED 不入图；终态再决策 409；
5. 删文档 ⇒ catalog/候选/关联行 0；Neo4j Clause/Contract/出边 0；
6. **终审修复后复跑**（镜像重建）：条款 key 已版本化 `HT-2026-1205-002:v87:2.3`
   （属性 versionId=87/pageNumber=1/blockIds）；**四眼真实生效**——上传者自审 422、
   复核人（另一 admin）ACCEPT 成功；删文档 ⇒ PG 候选/catalog 0、Neo4j 节点/边 0。
   本轮模型返回 8 条（completion 770 tokens，非 maxTokens 截断 ⇒ 模型输出方差，人工复核兜底）。
7. **A5（v2 + `--corpus-only`）**：hit@3 0.9877 / hit@5 1.0 / MRR 0.9839 / pageHit 1.0 /
   negativeReject 1.0 —— **逐项等于基线**，零退步。

## 9. 关联

- 设计：`docs/superpowers/specs/2026-12-05-batch4a-graph-pilot-design.md`
- 计划：`docs/superpowers/plans/2026-12-05-batch4a-graph-pilot.md`
- 缺口分析：`docs/superpowers/specs/2026-12-05-delivery4-graph-multimodal-gap-analysis.md`
- 管线 wiki：`Harness/wiki/document-pipeline.md`「交付 4 批 4a」节
- 后续：批 4b 多模态（PPT 图片提取 / OCR 通用化 / PDF 扫描页图片对象）
