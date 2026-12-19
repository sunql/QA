# P1-05 · 本体数据知识融合 · tasks（任务对照表 + T/C 编号）

## 1. 任务对照表（任务书 §1 要求的四分类）

> **分类口径**
> **A** = 已有等价实现且有有效证据（**只补引用，不改代码**）
> **B** = 证据不足需复验（**先复验再判定**）
> **C** = 覆盖不足仅补测试（**只加用例，不改行为**）
> **D** = 已复现的功能缺口（**才最小修改**）

| T 编号 | 任务项 | 分类 | 已有等价实现 / 证据位置（有效证据） | 复验 / 补测 / 最小修改 | 结论 |
|---|---|---|---|---|---|
| **T01** | R1 盘点关系与来源（关系维护 / 自动发现 / 人工确认 / 正式检索 / 清理 五入口） | **D**（部分 A） | 五入口代码：`document_service.createRelation:704`、`document_relation_extraction_service._writeAutoRelation:514`、`reviewRelationCandidate:704`、`knowledge/document_search.searchProcurementDocuments:149`、`document_service.deleteDocument:430` | **D**：生效表**无来源列** ⇒ 人工 ∪ 自动**不可分辨** ⇒ 新增 `relation_inventory`（只读）给出「来源可证 / 不可证」两桶 + 六类异常；**D**：删文档**未清候选** ⇒ 补一行删除 | 可执行部分已完成；「人工 ∪ 自动再分」= **schema 缺口**（设计 §4.1） |
| **T02** | R1 冻结关联键与兼容规则 | **A + C + D** | **A** 稳定键：`document_relation_targets._searchBusinessObject:53`（键 = `enterprise_code`，展示名在 `name`）；THBI 同步只刷 `name`（`sync_entity_mapping_from_thbi.py:206`）；唯一约束 `uq_doc_rel_document_entity`（`models.py:2428`） | **C** 补纯函数用例（`test_v14_p105_relation_keys.py`，11 例）；**D** 同号多归属 ⇒ 新增 `AMBIGUOUS` 三态（**不按名称自动合并**） | 更名不改键（业务对象码域）已证；**同号异组织不可分辨 = schema 缺口**（R-A01-01） |
| **T03** | R2 候选审核（复用两条路径，统一服务端状态检查） | **D + A** | **A** 路径 A 终态 + CAS：`reviewRelationCandidate:704-789`；路径 B 四眼 + 审计：`contract_clause_service._assertFourEyes:620` / `ontology_discovery.py:727` | **D** 人工维护入口可绕过复核（未决候选也能写生效表）⇒ `createRelation` 增统一守卫（409）；**D** 复核不吞 `PendingCandidateConflict`（安全复审 M3）⇒ 候选不会 ACCEPTED 却无生效关联；**A** 非批准态本就不进运行态（已取证） | 已修「未审不得生效」+ M3；**审计零行 / 无撤销 = 未批准 ⇒ 不代签**（V37） |
| **T04** | R2 版本与有效期 | **B + C**（部分 D） | **B** 生效边界：既有规则是 `document_catalog.effective_date` + `filterDocumentHits:91`（`>` 剔除 ⇒ 左闭右开）；**A** 片段/版本层由 **A03 证据信封**承担；**A** 历史访问重验权限：`clause_evidence._accessByDocument:100`（每次查询现读 catalog） | **C** 补边界三态断言（生效前 / 边界 / 之后）；**D 现状取证**：关系**无版本绑定** ⇒ 换版后旧批准仍生效（C06 缺口） | 有效期规则**已有**并已固化；**版本绑定 = schema 缺口**（设计 §4.1） |
| **T05** | R2 图同步与恢复 | **D + C** | **B** 现状：无增量投影、无 outbox（`kpi_vector_graph_sync.py:11` 明写「无 outbox ⇒ best-effort」）；`seedGraphRelations` 是唯一 SIGNED 边写点（`graph_relation_service.py:130`）；删文档会清图（`document_service._deleteGraphContracts:125`） | **D** 新增 `relation_reconcile`（逐条对账 + **增量**补偿，补边 / 只撤边）+ `neo4j_client.deleteBusinessRelation`；**D** 同步 Neo4j 调用放线程池（安全复审 M4）；**C** 补真实 Neo4j 用例（C07/C08 + 禁全量重建 + M4） | 可执行部分已完成；**无 outbox 的可靠性缺口**仍登记（见 summary） |
| **T06** | R2 提供 C3 影响分析 | **D + C** | **B** 可复用的下游登记：`ontology_metric.target_class_id` / `ontology_metric_source` / `kpi_catalog.metric_id` / `business_object_kpi` / `business_object.header_class_id` / `agent_tool_config.data_object` / `document_entity_relation`；**催交清单**无 schema 边 ⇒ 登记夹具 | **D** 新增 `relation_impact`（依赖图 + 防环遍历 + 超时/预算 + 完整性四态 + 重验凭据）；**D** 安全复审 L1（`visitedNodes` 按节点去重扣除裁剪节点）/ H1（业务对象类型查注册表）；**C** 补用例（三项预置下游 / 环路 / 超时 / 裁剪 / L1 / H1） | 可执行部分已完成；「完整性上限 PARTIAL」已写入契约（登记依赖不得签成完整） |
| **T07** | R3 授权关联查询（对象权限 ∩ 文档权限；计数 / 分页 / 检索 / 交付） | **D + C** | **A** 权限口径唯一来源：`knowledge/permission.resolveKnowledgeScope:247`（四路同源）；**A** 文档双闸：`clause_evidence._accessByDocument:100` | **D** `GET /api/v1/documents/relations` **只要求登录** ⇒ 越权枚举；`related_entities` 回填**不收窄** ⇒ 越权元数据进 LLM 上下文 ⇒ 新增 `relation_access` 并接线（过滤先于分页 ⇒ 名称与数量都不泄漏；接口失败 fail-closed）；**D** 安全复审 H1/H2/M1/M2/M5/L2：注册表驱动、单条读/写面收窄（404）、未知密级 fail-closed、SQL 下推计数、目标下拉收窄、409 去内部 id | 可执行部分已完成；三消费方（工作台 / Chat / Agent）**共用同一函数** ⇒ 同身份同版本必同结果 |
| **T08** | R4 交付与恢复（交成功 / 空 / 过期 / 裁剪 / 故障样例；旧新关系对账；恢复时间；未解决依赖） | **D + C** | — | **D** 新增 `scripts/p105_relation_report.py`（**只读**导出 §6 五件套；产物 0600 = 安全复审 L3）；**C** 补对账 / 恢复用例；**D** 新增 `neo4j_client.deleteBusinessRelation`（只撤边、保留节点） | 交付物已出（deliverables/）；「恢复时间」= **未测**（无生产基线）⇒ 写 unknown |

**统计**：A 复用 8 项 / C 仅补测试 6 项 / D 最小修改 7 项（T01、T02、T03、T04、T05、T06、T07、T08 全部有产出）。

**安全评审复审（2026-12-19）**：H1 / H2 / M1 / M2 / M3 / M4 / M5 / L1 / L2 / L3
全部已在 T03/T05/T06/T07/T08 对应文件中最小修复并补回归（逐项映射见
`verification.md` §9）；L-P105-1 保持登记口径。

## 2. 验收矩阵逐项绑定（任务书 §4）

| 编号 | 断言要点 | 绑定测试节点 | 状态 |
|---|---|---|---|
| **C01** | 供应商更名不改稳定键 ⇒ 仍指向同一对象 | `unit/test_v14_p105_relation_fusion.py::test_c01_supplier_rename_keeps_relation_target`；`unit/test_v14_p105_relation_keys.py::test_c01_supplier_rename_keeps_stable_key` / `::test_c01_knowledge_object_rename_moves_key` | ✅ 通过 |
| **C02** | 同号不同组织订单行 ⇒ 只能读取授权实例 | `::test_c02_same_code_multiple_sources_is_ambiguous`（同号多归属 ⇒ 歧义被识别）；`::test_c02_cross_org_instance_only_authorized_scope`（L1 身份看不到 L3 文档的关联与数量）；`unit/test_v14_p105_relation_keys.py::test_c02_*`（4 例） | ✅ 通过（**同号异组织在关系层不可分辨 = schema 缺口，已登记**） |
| **C03** | 同一候选重复提交或重复批准 ⇒ 有效关系唯一，审计可追 | `::test_c03_accept_is_idempotent_and_unique`（重复批准 409 + 生效关系唯一）；`::test_c03_pending_candidate_blocks_manual_bypass`（未决候选挡住旁路写入） | ✅ 通过（**审计零行 = 未批准 ⇒ 不代签**） |
| **C04** | 待审、驳回或撤销后检索 ⇒ 不参与正式依据 | `::test_c04_pending_candidate_is_not_effective`；`::test_c04_rejected_candidate_is_not_effective` | ✅ 通过 |
| **C05** | 新旧制度在边界时刻切换 ⇒ 按批准版本和有效期取值 | `::test_c05_effective_window_boundary`（生效前剔除 / 边界生效 / 之后生效） | ✅ 通过（**版本维度 = schema 缺口**） |
| **C06** | 审核后源片段换版 ⇒ 过期批准不自动作用于新片段 | `::test_c06_acceptance_survives_version_change_gap`（**现状取证**：关系无版本绑定 ⇒ 换版后旧批准仍生效） | ⚠️ **现状固化 = 缺口**（设计 §4.1 迁移草案） |
| **C07** | 图同步中断后恢复并重放 ⇒ 最终对账一致，期间不返回已撤销边 | `integration/test_v14_p105_graph_reconcile.py::test_c07_replay_reconciles_and_never_returns_revoked`；`::test_c07_replay_is_incremental_not_full_rebuild` | ✅ 通过 |
| **C08** | 撤销后旧事件迟到 ⇒ 不会复活历史关联 | `integration/test_v14_p105_graph_reconcile.py::test_c08_late_replay_does_not_revive_revoked_edge` | ✅ 通过 |
| **C09** | 修改承诺交期并加入环路 ⇒ 三项下游路径完整，遍历终止 | `unit/test_v14_p105_relation_impact.py::test_c09_three_preset_downstreams_all_hit`（逾期行数指标 / 催交清单 / 采购助手全命中）；`::test_c09_cycle_terminates`；`::test_c09_revision_set_and_recheck_token` | ✅ 通过 |
| **C10** | 无影响与查询超时分别执行 ⇒ 明确区分空集与未知 | `::test_c10_verified_zero_impact`；`::test_c10_timeout_is_not_zero_impact`；`::test_c10_node_budget_exhausted_is_not_zero` | ✅ 通过 |
| **C11** | 缩权后查同一关系及缓存 ⇒ 无越权元数据和引用 | `unit/test_v14_p105_relation_fusion.py::test_c11_relations_endpoint_respects_permission`；`::test_c12_legacy_read_path_still_filters_by_permission`；`::test_h2_single_relation_read_is_scoped` / `::test_h2_write_on_invisible_document_is_rejected` / `::test_h2_update_and_delete_relation_on_invisible_document_rejected` / `::test_h2_relation_targets_require_visible_entity_type`；`unit/test_v14_p105_relation_impact.py::test_c11_permission_trimmed_hides_name_and_count`（含 visitedNodes 节点去重）/ `::test_c11_admin_sees_document_downstream`；`unit/test_v14_p105_security.py::test_h1_*` / `::test_l3_*` | ✅ 通过（安全复审 H1/H2/M1/M2/M5/L1/L2/L3 回归全绿） |
| **C12** | 关掉新读路径或回退关系版本 ⇒ 保留审计，旧模式仍按当前权限过滤 | `::test_c12_legacy_read_path_still_filters_by_permission`（旧读法保留 + 对外接口始终带 scope） | ✅ 通过（**「保留审计」不成立 = V37 未批准**） |

## 3. 未执行 / 阻塞项

| 项 | 原因 | 复跑命令 / 复跑条件 |
|---|---|---|
| **正式联调**（采用已核验的 G1/G2 候选 + 第四批 P1-04 的实际交付 + G3 回归证据） | 本包**不能**替代 G1/G2 签署；G3 需 P1-09 的同一批 300 道已确认样本（**不在本包范围**） | 待 G1/G2 签署 + P1-04 交付到位后，按 §5 命令复跑受影响场景 |
| **G3 联合回放（300 题）** | 本包**不产**答案，只产关联与影响数据 ⇒ 不计入 G3 | 由 P1-09 / 评测包执行 |
| **恢复时间测量** | 无生产基线（本包**不部署生产**）⇒ 数字 **unknown** | 生产灰度后按 §5「恢复时间」口径测 |
| **迁移落地（来源 / 版本 / 有效期列）** | 多 head 风险 + 边界约束（schema 属 D02/D03） | ONT-03 合入后由迁移主责线按设计 §4.1 建 `0220` |
| **同号异组织隔离** | 需 `datasource_id` / `organization_id` 列（R-A01-01，责任线 D02/D03） | 同上 |
| **生产副作用验证**（催交 / 发送 / ERP 写回） | **明令禁止**（本包只做脱敏只读演示） | 不执行 |

## 4. 本包**未**触碰的边界（明令）

- **未**替 G1/G2 签署；**未**把模拟 / 夹具结果计入 G3。
- **未**实际催交、发送、ERP 写回、生产变更。
- **未**push、**未**开 PR、**未**合并。
- **未**改 `raw/`、**未**改其它包负责的表 / 迁移 / 前端页面。
- **未**新增 `system_config` 开关（见 design §5）。
- **未**新增迁移（见 design §4）。
