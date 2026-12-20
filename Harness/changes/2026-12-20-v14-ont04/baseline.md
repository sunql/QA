# ONT-04 · Baseline（V1.4 第五批 · 对象实例与指标知识融合）

- **日期**：2026-12-20
- **分支 / worktree**：`feat/v14-ont-04` @ `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v14-ont04`
- **实际 HEAD（开工前）**：`e8a82983`（最新 main；任务书写的 `9b375b1f` 已过期，按实际 HEAD）
- **工作区状态（开工前）**：clean（未覆盖用户改动）
- **任务书**：`docs/1211/1214/QA_Batch5_Harness_V1.4/ONT-04_对象实例与指标知识融合_Harness_V1.4.md`
  （参考 V1.1 旧版任务书 `docs/1211/1214/QA_ONT_Harness_V1.1/ONT-04_对象实例与指标知识融合_Harness_V1.1.md`）

## 1. 已读上下文

- `Harness/rules/测试规范.md`（真实 PG + 完整 API 链路 + 禁 sqlite；CI integration 分片轮转；
  新增 integration 文件需重算基线）
- `Harness/agents/owner.md`、`CLAUDE.md`
- 同主题归档：`2026-12-17-v14-ont03/`（工作台公共页签注册 / 治理面板）、
  `2026-12-17-v14-p105/`（关联生效判定 / 授权查询）、`2026-12-17-v14-a03/`（claim map / locator / 证据信封）、
  `2026-12-17-v14-d03/`（生效绑定口径）
- 代码：`object_workbench_service.py`、`pending_delivery_query.py`、`procurement_query_utils.py`、
  `knowledge/facade.py`、`knowledge/relation_access.py`、`claim_evidence_service.py`、
  `document_evidence_service.py`、`api/v1/object_workbench.py`、`api/v1/procurement_analytics.py`、
  `api/v1/documents.py`、`api/v1/evidences.py`、`frontend/src/pages/object-workbench/*`

## 2. 复用判断（已有等价实现直接复用）

| 能力 | 既有实现 | 复用方式 |
|---|---|---|
| 对象头表可查询性 | `resolveObjectTableAccess`（ONT-02 / P0-01） | 直接调用作为能力门（fail-closed） |
| 行/列/脱敏执行安全边界 | `business_db_pool` + `data_access_guard`（P0-01/P0-07） | 新查询全部经 `adapter.execute_read_only`，不绕守卫 |
| 权限版本缓存隔离 | `policy_version_service.readVersion` + `data_permission_service` | 新 HTTP 缓存 key 绑定权限版本/身份 |
| 采购只读查询底座 | `pending_delivery_query` + `procurement_query_utils`（脏阈值 / 时间窗 / 收货聚合） | 复用常量与片段；新增受控构形层 |
| 关联生效与授权查询 | P1-05 `relation_access.resolveEffectiveRelations` / `listAuthorizedRelations` / `deriveRelationAccessScope` | 直接复用，不另建关联表 |
| 证据信封 / 定位符 / 回查 | A03 `resolveLocatorForBlocks` / `resolveEvidenceTarget` / `document_evidence_service` | 直接复用，不另建证据库 |
| 会话归属与撤权 | `assertSessionOwnership` + `revalidateSessionReadAccess` | 带 `session_id` 的证据先过这两道闸 |
| 文档密级 / AI 上下文 | `DocumentService.getDocumentByCode` + `document_catalog.ai_context_enabled` | 每次回查重验 |
| 工作台公共页签注册 | ONT-03 `objectWorkbenchSections.tsx` | 追加一项（不改工作台页面本体） |
| 预检 / 表格分页 | 前端 `useTablePagination` 等既有模式；本面板采用服务器分页按钮 | 不新建分页守卫绕过 |

## 3. 已核对的真实缺口（复现结论）

1. **`pending_delivery_query` 无法表达 D1–D7 新口径**（任务书 §2/§4 已提示）：
   - 收货聚合 `receiptAggregate` 仅 `GROUP BY PO_NO, PO_LINE_NO`（无组织键）；
   - 订单行 SQL 无组织过滤、无行状态（关闭行排除）谓词；
   - 结果：跨组织同号订单（D1 A/PO01-10 与 D5 B/PO01-10）会串单；已关闭行（D7）会被当作欠交；
   - 处置：**不改既有工具**、不改预期；新增受控查询层并强制绑定能力
     （缺组织键 / 状态键 ⇒ `UNAVAILABLE`，保持歧义数据不可操作）；
     修复归属 P1-04 / 采购查询服务。
2. **对象工作台只有「可查实例」能力位**（`capabilities.canQueryInstances`），没有实例列表 /
   指标解释 / 对象知识 / 工作台证据端点。
3. **C4（P1-04 受控查询）尚未交付**：无结果/粒度/语义版本可消费；T04 只能先做契约 +
   legacy 只读汇总，并显式标 `c4.available=false` / `semanticVersion=null`。
4. **P1-05 关联有效期 schema 缺口仍在**：`document_entity_relation` 无 `valid_from/valid_to`；
   本包以文档状态/生效日/已发布版本推导依据状态（不擅改 schema）。
5. **A03 `getEvidenceTarget` 返回 `originalPointer`**，且未校验 `ai_context_enabled` 撤销；
   工作台需要脱敏定位 + 每次重验；
6. **测试环境**：本机可连隔离 PG 5434（专用库 `qa_metadata_test_v14ont04`）、Neo4j 7688；
   生产 THBI Oracle 实例不可达 ⇒ 业务源用真实 PG 同实例 `thbi` schema 作 THBI 替身。

## 4. 起始失败 / 基线现象（可复现）

- 既有 `pending_delivery_query` SQL 构形（单测可直接看）：
  `GROUP BY PO_NO, PO_LINE_NO`，无 `ORG_CODE` 维度、无 `LINE_STATUS` 过滤；
  `resolveInstanceBindingCapabilities`（新）对缺组织键/状态键抛
  `InstanceQueryUnavailable`；集成测试 `test_c01_missing_org_binding_rejects_ambiguity`
  断言 `state=UNAVAILABLE / reason=BINDING_MISSING_ORG_KEY / total=null`。
- 新增开关 `ENABLE_OBJECT_KNOWLEDGE` 加入 `test_feature_flags_two_state.py` 两态表前，
  该守卫先红（`仅 config 有 ENABLE_OBJECT_KNOWLEDGE`），已按仓库纪律登记后转绿。
