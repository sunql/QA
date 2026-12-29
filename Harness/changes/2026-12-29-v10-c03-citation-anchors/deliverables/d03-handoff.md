# C03 → D03 交接（建模来源实测准备）

> 前置：D01 隔离环境（5181/18001、PG 5434、Milvus `qa_d01`、Neo4j 7688）；
> A02 名册/追踪。本包只交**不依赖 B02 检索接口**的来源/引用定位证据与负例。

## 1. v4 来源发现链（代码 + 本包实测）

| 步骤 | 生产落点 | 本包证据 | 状态 |
|---|---|---|---|
| 授权范围（表/列 + 文档 id/版本） | `ontology_modeling/modeling_scope.resolveScope` | `test_scope_excludes_expired_and_restricted_documents`、`test_scope_version_bump_uses_published_version_and_changes_scope_key`、`test_scope_excludes_parse_failed_and_empty_text_documents` | 技术侧 PASS（真实模型 BLOCKED） |
| Prompt 版本 `ont08-modeling-v4` + sourceRefs 契约 | `ontology_modeling/modeling_prompt.PROMPT_VERSION` | `test_v15_ont08_modeling.py::test_prompt_version_is_bumped_when_contract_changes`、`::test_prompt_enumerates_rule_definition_contract_from_rule_model_ssot`、`::test_build_messages_carries_only_identifiers` | 回归 PASS |
| 候选落库（sourceRefs 保留、无来源 INVALID、同版幂等） | `modeling_service.extractCandidates / _upsertCandidate` | `test_v152_ont08_modeling.py`（C01–C04、重复运行不重复） | 回归 PASS |
| 候选 → 模型对象（草稿） | `modeling_review.acceptCandidate`（只入草稿；`sourceType=AI_MODELING`, `sourceRef=candidate:{id}`） | `test_v152_ont08_modeling.py::test_relation_candidate_accepts_with_c1_contract_and_draft_readback` | 回归 PASS |
| 撤权/删除二次授权 | `modeling_redaction.filterVisibleCandidates` | `::test_revoked_document_candidate_becomes_invisible_through_api`、本包新增 `::test_deleted_document_candidate_is_hidden_through_api` | 回归/新增 PASS |
| 普通用户边界 | `ontology_modeling.py` `requireAdmin` | `::test_non_admin_cannot_start_list_or_void` | 回归 PASS |
| **真实 v4 模型调用** | — | — | **BLOCKED**（A-11：D01 隔离库 `llm_config=0`；`127.0.0.1:8888` 401） |

## 2. 负例清单（验收要求 → 实测）

| 负例 | 行为 | 测试 / 证据 | 状态 |
|---|---|---|---|
| 普通用户不可访问来源 | 建模读/写 403；L2/L3/过期/归档/关 AI 文档不进 scope 与 prompt | `test_scope_excludes_expired_and_restricted_documents`、`test_non_admin_cannot_start_list_or_void` | PASS |
| 版本变更 | 选 `published_version_id` 版本；换版 ⇒ `scope_key` 变化（旧版候选不冒充新版） | 本包 `test_scope_version_bump_uses_published_version_and_changes_scope_key` | PASS |
| 删除/撤权 | 撤权（文档过期 / 表授权回收）⇒ 候选不可见（列表空/详情404/不可处置）；删目录行 ⇒ 同上；检索侧过期文档 ⇒ 无证据 | `test_revoked_*`、`test_table_revocation_*`、本包 `test_deleted_document_candidate_is_hidden_through_api`、`test_expiredDocumentYieldsNoEvidence` | PASS |
| 解析失败 | 最新解析 `FAILED`/`PENDING` ⇒ 文档不进建模范围 | 本包 `test_scope_excludes_parse_failed_and_empty_text_documents` | PASS |
| 空文本 | `READY` 但无非空块 ⇒ 不进建模范围；检索命中空文本被剔除、`snippet=None` | 同上 + `test_filterDropsEmptyTextHits`、`test_buildDocumentEvidenceEmptyTextHasNoSnippet` | PASS |

## 3. D03 可用数据清单（明确「技术夹具 / 未授权」）

- `d03-modeling-source-list.csv`：55 篇仓内评测语料（`DOC-EVAL-001..055`）的
  文档 id / 文件名 / 格式 / 密级 / 内容 SHA-256 / 可定位锚点目标
  （页 `#pN` / 段落 `#paraN` / 单元格 `#cell=sheet!range`）。
  **`businessAuthorization = BLOCKED`**：这是 A5 评测夹具，**不是**业务授权原件，
  不得当作 D03 正式业务来源。
- `business-authorization-blockers.csv`：A-04（PDF 锚点真值 2/8）、A-05（Excel
  锚点 0 授权）、A-11（真实模型凭据 0/1）——责任人/待办取自 D01。

## 4. D03 进入条件（未满足即 BLOCKED）

1. 真实模型凭据配置进隔离库（A-11，环境方/A 线）→ 跑
   `promptVersion=ont08-modeling-v4` 真实建模，留 `runId/modelVersion/promptVersion/
   candidates/sourceRefs`；
2. 业务提供授权 PDF/Excel 原件、目录/版本/可见范围（A-04/A-05，法务/业务/
   文档提供方）→ 用本包映射口径（`tools/verify_anchors.py`）建立可定位锚点；
3. 真实候选人工处置回填 `decided/adopted`（O-15，业务建模人员）；
4. 真值集扩为覆盖授权快照全列+外键+规则/指标版本化名册（O-14，业务建模人员）；
5. B02 交付真实检索/身份接口后，按同名册复跑（O-13 真实 Milvus 召回）。
