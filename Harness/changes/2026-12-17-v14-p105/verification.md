# P1-05 · 本体数据知识融合 · verification

> 全部命令在 `backend/` 下、用**隔离测试库** `qa_metadata_test_v14p105`
> （5434）+ **独立 Neo4j**（7688）+ **独立 Milvus 库**（`qa_v14p105`）执行。
> pytest 一律经 `/tmp/qa_pytest_lock.py` 互斥（同机单进程）。

## 0. 环境准备（可复跑）

```bash
# 1) 独立测试库（只建本包自己的库，绝不碰其它 qa_metadata_test_v14*）
psql "postgresql://qa_user:***@localhost:5434/postgres" \
  -c "CREATE DATABASE qa_metadata_test_v14p105 OWNER qa_user;"

# 2) 表结构走生产同路径（alembic）
cd backend
DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14p105" \
  .venv/bin/python -m alembic upgrade head        # ⇒ 0218 (head)，exit 0

# 3) 独立 Milvus 逻辑库（不 drop default 库）
.venv/bin/python -c "
from pymilvus import MilvusClient
c = MilvusClient(uri='http://localhost:19530')
if 'qa_v14p105' not in c.list_databases(): c.create_database('qa_v14p105')"
```

`alembic heads` 实测 = `0218 (head)`（**本包未新增迁移**，理由见 design §4）。

## 1. 起始回归（任务书 §5 指定套件）

```bash
cd backend
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14p105" \
DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14p105" \
TEST_NEO4J_URI="bolt://localhost:7688" MILVUS_TEST_DB_NAME=qa_v14p105 \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_knowledge_document_search.py \
  app/tests/unit/test_semantic_compiler.py \
  app/tests/integration/test_p103_v13_a03_claim_map.py
```

| 时点 | 结果 | 退出码 |
|---|---|---|
| 改动**前**（基线 `12077da8`） | `46 passed in 23.49s` | 0 |
| 安全修复前（首轮交付） | 含在 `190 passed` 内（套件 35 例） | 0 |
| 安全修复 + 回归补齐后 | `208 passed`（详见 §3） | 0 |

## 2. 本包新增套件

```bash
cd backend
…（同上 env）…
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest --collect-only -q \
  app/tests/unit/test_v14_p105_relation_keys.py \
  app/tests/unit/test_v14_p105_relation_fusion.py \
  app/tests/unit/test_v14_p105_relation_impact.py \
  app/tests/unit/test_v14_p105_security.py \
  app/tests/integration/test_v14_p105_graph_reconcile.py
# ⇒ 53 tests collected，exit 0

python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -vv -p no:randomly \
  app/tests/unit/test_v14_p105_relation_keys.py \
  app/tests/unit/test_v14_p105_relation_fusion.py \
  app/tests/unit/test_v14_p105_relation_impact.py \
  app/tests/unit/test_v14_p105_security.py \
  app/tests/integration/test_v14_p105_graph_reconcile.py
# ⇒ 53 passed
```

| 文件 | 用例数 | 覆盖 |
|---|---|---|
| `app/tests/unit/test_v14_p105_relation_keys.py` | 10 | T02 纯函数（C01/C02 键规则） |
| `app/tests/unit/test_v14_p105_relation_fusion.py` | 25 | T01/T03/T04/T07（真实 PG + 完整 API 链路）+ 安全回归（H1/H2/M1/M2/M3/M5/L2） |
| `app/tests/unit/test_v14_p105_relation_impact.py` | 9 | T06（C09/C10/C11）+ 安全回归（L1 隐藏计数按节点去重 / H1 运行时业务码） |
| `app/tests/unit/test_v14_p105_security.py` | 5 | 安全回归纯函数（H1 注册表口径 / 检索收窄、L-P105-1、M1、L3 0600） |
| `app/tests/integration/test_v14_p105_graph_reconcile.py` | 4 | T05（真实 PG + **真实 Neo4j**，C07/C08）+ 安全回归（M4 线程池） |

## 3. 完整回归（新增 + 起始回归 + 受影响旧套件）

```bash
cd backend
…（同上 env）…
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_p105_relation_keys.py \
  app/tests/unit/test_v14_p105_relation_fusion.py \
  app/tests/unit/test_v14_p105_relation_impact.py \
  app/tests/unit/test_v14_p105_security.py \
  app/tests/integration/test_v14_p105_graph_reconcile.py \
  app/tests/unit/test_knowledge_document_search.py \
  app/tests/unit/test_semantic_compiler.py \
  app/tests/integration/test_p103_v13_a03_claim_map.py \
  app/tests/integration/test_document_catalog_api.py \
  app/tests/unit/test_document_service.py \
  app/tests/integration/test_v14_c02_review_paths_audit.py \
  app/tests/integration/test_document_relation_extraction.py \
  app/tests/integration/test_delete_document_relations.py \
  app/tests/integration/test_business_object_entity_type_fk.py \
  app/tests/unit/test_graph_relation_service.py
```

**结果：`208 passed, 72 warnings in 145.72s (0:02:25)`，退出码 0。**

⚠️ **未跑全量 unit 套件**（仓库已知 IO 挂起，`Harness/rules/测试规范.md`
「本地/AI 执行体单进程 ⇒ 必然挂」）⇒ 定向套件为准，**不**把全量当门禁。

## 4. 失败 → 修复 → 回归记录（逐项）

| # | 失败现象 | 定位 | 修复 | 回归 |
|---|---|---|---|---|
| F1 | `ModuleNotFoundError: app.services.knowledge.relation_access` | 在**主检出**的 `backend/` 下跑 python，`app` 解析到主检出而非 worktree | 全部命令改用**绝对路径**指向 `.worktrees/v14-p105/backend`，并在 worktree 内 `cd` | 导入检查通过 |
| F2 | 13 例红：`{"detail":"文档类型未配置：CONTRACT"}` | `pg_client` 夹具每例 TRUNCATE 全库 ⇒ 迁移 0187 的字典种子随表消失 | 新增 autouse 夹具，用**幂等 seed 脚本**补种（与迁移共用同一份 SSOT） | 14 例全绿 |
| F3 | `ForeignKeyViolationError: entity_mapping.entity_type → business_object` | `entity_mapping.entity_type` 有 FK 到 `business_object.code`（迁移 0041） | 夹具先补 `data_domain` + `business_object` | C01/C02 绿 |
| F4 | `assert [] == ()` | `scalars().all()` 返回 **list** 不是 tuple | 断言改 `not rows` | C04 / T01 绿 |
| F5 | `ForeignKeyViolationError: published_version_id → document_version` | `document_catalog.published_version_id` 有 FK | 造真实 `DocumentVersion` 行（`version_no` / `version_label` / `source_key` 必填） | C06 绿 |
| F6 | 受限身份**看到了** L3 文档的关联 | stub 头的**默认角色**是 `("user","admin")` ⇒ 不给 `X-User-Roles` 就是 admin | 受限夹具显式写 `X-User-Roles: user` | C11 绿 |
| F7 | `CheckViolationError: ck_agent_response_latency` | 枚举值是**小写** `realtime`（不是 `REALTIME`） | 改用枚举 `AgentResponseLatency.REALTIME` / `AgentTriggerType.USER_QUESTION` | C09 绿 |
| F8 | `UniqueViolationError: data_domain_pkey` | `db_session` 夹具**不**清库 ⇒ 跨用例残留 | 新增 autouse 夹具挂 `pg_client`（会 TRUNCATE） | 8 例全绿 |
| F9 | C09 「逾期行数指标未命中」 | `relation_impact._loadGraph` 只把 KPI / 文档 / 应用登记为影响项，**漏了指标本身** | 指标节点也登记为影响项（`impactKinds[metric]=METRIC`） | C09 绿 |
| F10 | C09 「采购助手未命中」 | 依赖图只有「业务对象 → 类」，**没有**「类 → 业务对象」⇒ 从字段走不到应用 | 补反向边 `CLASS → BUSINESS_OBJECT`（类↔业务对象亦成环，遍历已能终止） | C09 绿 |
| F11 | `recheckToken` 两次不一致 | token 含 `checkpointAt`（默认取当前时刻） | 语义澄清：**核对时点是输入** ⇒ 用例显式传同一 `checkpointAt`；token 对「输入 + 核对时点 + 路径集」确定性 | C09 绿 |
| F12 | Milvus `database not found[database=qa_v14p105]` | 独立 Milvus 逻辑库尚未创建 | 创建 `qa_v14p105`（**未**动 `default` 库集合） | 删文档用例绿 |
| F13 | ruff 91 项 | 新文件 + 改动到既有文件 | `--fix` 收敛 18 项；其余逐条修（B007 未用循环变量改名、SIM103 直接返回条件）；改动到既有文件的残留告警（B008 / B904 / F821）**为改动前既有**，已与 `git show HEAD:` 的原文件逐条比对确认**未新增** | `ruff check` 新文件 ⇒ `All checks passed!` |
| F14 | C11 断言 `visitedNodes == admin-1` 失败（实测 6 vs 7） | `relation_impact` 的 `trimmedCount` 在**边**循环里按路径累加 ⇒ 同一隐藏文档经两条边可达被扣 2 次（安全评审 L1 回归暴露的修复缺陷） | 改为 `trimmedNodeIds: set[str]`，返回 `nodeCount - len(trimmedNodeIds & visited)`（按**节点**去重、只扣已计入 nodeCount 的节点） | C11 回归绿 |
| F15 | H1 影响图测试：运行时注册业务码 `QUOT` 的文档下游**不入图** | `relation_impact._loadGraph` 仍用硬编码 `isBusinessEntityType`（安全评审 H1 漏改面） | 文档边改按 `business_object` 注册表集合 `businessCodes` 判定；删硬编码 import | C09/H1 回归绿 |
| F16 | M3 用例无法用真实数据造出「同三元组两条 PENDING」 | `uq_doc_rel_candidate_pending` 为 `(document_id, entity_type, entity_key) WHERE status='PENDING'` 部分唯一索引 ⇒ 正常 schema 下该并发/遗留态不可直接插入 | 用 `monkeypatch` 注入「另一条未决候选仍在」的并发态，验证 `PendingCandidateConflict` 不被吞、事务回滚后候选仍 PENDING；解除后正常转正 | M3 回归绿 |

## 5. 专项交付物导出（T08 · 只读）

```bash
cd backend
DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14p105" \
TEST_NEO4J_URI="bolt://localhost:7688" \
.venv/bin/python -m scripts.p105_relation_report \
  --out-dir ../Harness/changes/2026-12-17-v14-p105/deliverables \
  --entity-type ONTOLOGY_PROPERTY \
  --entity-key "PURCHASE_ORDER_LINE.PROMISED_DELIVERY_DATE" \
  --changed-field PROMISED_DELIVERY_DATE \
  --baseline demo-base-v1 --candidate demo-cand-v2
```

stdout 汇总（脱敏演示数据）：

```json
{
  "effectiveRelations": 2,
  "countsBySource": { "UNATTRIBUTED": 2 },
  "candidateCounts": { "PENDING": 1 },
  "candidateTotal": 1,
  "anomalyKinds": ["AMBIGUOUS_ENTITY_KEY"],
  "anomalyTotal": 1,
  "graphPlanStates": { "GRAPH_NODE_MISSING": 1 },
  "authorizedRelations": 2,
  "impactCompleteness": "PARTIAL",
  "impactVisiblePaths": 6
}
```

产物（`deliverables/`）：`relation-map.csv` / `C3-contract.json` / `impact-paths.csv` /
`graph-replay.csv` / `authorized-relations.csv`。

⚠️ 该 CLI **只读**：不改任何数据；图补偿默认 `dryRun=True`（预演）。

## 6. 静态检查

```bash
cd backend
.venv/bin/python -m ruff check \
  app/services/knowledge/relation_*.py \
  app/services/knowledge/document_search.py \
  app/tests/unit/test_v14_p105_*.py \
  app/tests/integration/test_v14_p105_*.py \
  scripts/p105_relation_report.py
# ⇒ All checks passed!

git diff --check     # ⇒ 无空白错误（exit 0）
```

改动到的既有文件（`api/v1/documents.py`、`document_service.py`、
`document_relation_extraction_service.py`）残留的 B008 / B904 / F821
**为改动前既有**（已与 `HEAD` 版本比对确认未新增；`document_service.py`
的 F821 `DocEntityRelationUpdate` 改动前即存在）。

## 7. 未执行项（原因 + 复跑命令）

| 项 | 原因 | 复跑命令 / 条件 |
|---|---|---|
| **正式联调**（G1/G2 已核验候选 + P1-04 实际交付 + G3 回归证据） | 本包**不能**替代 G1/G2 签署；G3 用 P1-09 的 300 道样本 | 待 G1/G2 签署 + P1-04 交付到位 ⇒ 复跑 §3 全量 + 三包联调用例 |
| **G3 联合回放** | 本包不产答案 ⇒ 不计入 G3 | 由 P1-09 / 评测包执行 |
| **恢复时间** | 无生产基线（本包不部署生产）⇒ **unknown**（不写 0） | 生产灰度后：断图服务 → 恢复 → 跑 `scripts/p105_relation_report` ⇒ 读 `graph-replay.csv` 收敛时间 |
| **迁移落地**（来源 / 版本 / 有效期 / 撤销原因列） | 多 head 风险 + 边界约束 | ONT-03 合入后由 D02/D03 按 design §4.1 建 `0220` |
| **同号异组织隔离** | 需 `datasource_id` / `organization_id`（R-A01-01，责任线 D02/D03） | 同上 |
| **全量 unit 套件** | 仓库已知 IO 挂起（非门禁） | CI 分片跑 |

## 8. CI 基线影响（**必须随归档声明**）

⚠️ **本包新增 1 个 integration 测试文件**
（`app/tests/integration/test_v14_p105_graph_reconcile.py`）
⇒ **合并后必须重算 CI 基线**（integration 分片按「排序后下标 mod 4」切
⇒ 新增文件会让其后所有文件的分片归属**轮转一位** ⇒ 旧基线里
「哪个核心节点在哪个分片」失效 ⇒ D07/D03 的失败集合对差会拿错基线）。

本包的 4 个 `unit/` 新文件**不需**重算（unit 分片是**路径 sha256 哈希**
⇒ 增删文件不移动其它文件的归属）。

⇒ **重算由 B03 在本批三包全部合入后统一执行一次**（本包不单独改分片清单）。

## 9. 安全评审复审修复与回归（2026-12-19）

`security-reviewer` 复审发现并已修复的问题（代码提交：`5189a188` / `0eb2d8d9` /
`673977fd`；回归：`32cef891` / `52e5ddcd` / `e61aba8b`）：

| 编号 | 问题 | 修复 | 回归节点 |
|---|---|---|---|
| **H1**（HIGH） | 「是不是业务对象」写死枚举 `BUSINESS_ENTITY_TYPES` ⇒ 运行时新建业务码（`QUOT`/`PR` 等）对受限身份**无条件放行**；盘点误报未知类型；C3 影响图漏文档边 | 四查表：`relation_access`/`document_search`/`relation_inventory`/`relation_impact` 均查 `business_object` 注册表；未注册类型 fail-closed | `test_h1_registry_driven_type_narrowing`、`test_h1_inventory_uses_registry_not_hardcoded_enum`、`test_h1_impact_document_edge_uses_registry_for_runtime_type`、`test_h1_scope_checks_registry_not_hardcoded_enum`、`test_h1_search_narrowing_uses_registry_scope` |
| **H2**（HIGH） | 写面（建/改/删关联）与单条读 `GET /relations/{id}` 不收窄 ⇒ 可对不可见文档写关联、可按 id 枚举 | `documents.py` 全部写/单条读入口传 `scope`；不可见 ⇒ **404**（不确认存在性）；`assertDocumentVisible` / `relationIsVisible` | `test_h2_single_relation_read_is_scoped`、`test_h2_write_on_invisible_document_is_rejected`、`test_h2_update_and_delete_relation_on_invisible_document_rejected`、`test_h2_update_and_delete_visible_document_still_work` |
| **M5** | 目标下拉（主数据编码+名称）任意登录用户可翻 | `listRelationTargets` 非 admin 且类型不可见 ⇒ 422（不回主数据名称） | `test_h2_relation_targets_require_visible_entity_type` |
| **M1**（MEDIUM） | 未知密级按 L1 处理（与既有 fail-closed 相反） | `isLevelVisible` 未知密级 ⇒ 不可见 | `test_m1_unknown_security_level_is_invisible`、`test_m1_unknown_security_level_fail_closed` |
| **M2**（MEDIUM） | 授权列表/计数/生效查询全表扫描；计数复用 1000 上限列表 ⇒ 截断 | 过滤下推 SQL（JOIN catalog + 密级/开关 + 类型白名单）；计数 `count()` 独立；`resolveEffectiveRelations` 按 documentIds 收窄 | `test_m2_authorized_count_is_not_capped_at_list_limit`、`test_c02_*`/`test_c11_*` |
| **M3**（MEDIUM） | `reviewRelationCandidate` 把 `PendingCandidateConflict` 当普通 `ConflictError` 吞成幂等接受 ⇒ 候选 ACCEPTED 却无生效关联 | 独立异常类型 `PendingCandidateConflict`，复核路径显式上抛（409），事务回滚 | `test_m3_accept_with_other_pending_candidate_is_rejected` |
| **M4**（MEDIUM） | 图补偿调用同步 Neo4j 驱动阻塞事件循环 | `replayDocumentRelations` 的 upsert/link/delete 走 `asyncio.to_thread` | `test_m4_replay_offloads_sync_neo4j_calls_to_worker_thread`（真实 Neo4j） |
| **L1**（LOW） | `visitedNodes` 含被裁剪节点 ⇒ 泄漏隐藏下游**数量**；按边重复扣减 | 按节点集合去重扣减（仅扣已计入 nodeCount 的节点） | `test_c11_permission_trimmed_hides_name_and_count` |
| **L2**（LOW） | 409 文案含内部 `candidateId` ⇒ 存在性预言机 | 文案去 id（只进服务端日志） | `test_l2_pending_conflict_message_has_no_internal_id` |
| **L3**（LOW） | 关系报告 CSV/JSON 含业务元数据权限过宽 | 写出时 `chmod 0600` | `test_l3_report_csv_is_written_0600`（`C3-contract.json` 同处 `os.chmod(..., 0o600)`，未单测） |
| **L-P105-1**（MEDIUM·登记） | 注册表为空时「可见业务对象」不可判定 | 保持登记口径：不收窄（否则空库初始化非 admin 零关联）；生产注册表非空走 fail-closed | `test_l_p105_1_empty_registry_is_unjudgeable_not_fail_open_enum` |

## 跨线冲突裁决：文档检索的收窄范围（2026-12-20，PR #256 CI 2 红）

CI `unit shard 0` 2 红（A01 既有用例）：
- `test_v13_a01_entry_cases.py::test_domainWithoutPrimaryOrgDoesNotReturnEmpty`
- `test_v14_a01_role_boundary.py::test_noneProfileSubjectStillSeesDocumentsInDocumentLayer`

**根因**：本包 T07 的 `_narrowByEntityType(relationsByDoc, accessScope)` 直接改写了
`relationsByDoc` —— 它**同时**供 `filterDocumentHits`（`entityKeys` 过滤）与
`buildDocumentEvidence(relatedEntities=...)`（关联摘要展示）使用。知识域为空
（域无主组织 / 零授权主体）时 `visibleEntityTypes` 为空 ⇒ 关系全被收窄掉 ⇒
`entityKeys` 命中被整体返空。

**裁决**：两边各自的意图都保留 ——
- **A01（HIGH-2 设计）**：域闸**只作用于本体路**，文档路按既有文档级密级闸放行 ⇒
  `filterDocumentHits` 的 `entityKeys` 过滤仍用**完整有效关系**（`relationsByDoc`）；
- **P1-05 T07 的诉求**是「关联摘要没有旁路」（此前 `related_entities` 会把文档的全部
  关联对象回填进证据，含调用方无权看的业务对象码）⇒ **展示侧**用收窄后的
  `displayRelationsByDoc`。

改法：`document_search.searchProcurementDocuments` 新增 `displayRelationsByDoc`，
仅 `buildDocumentEvidence` 用它；`filterDocumentHits` 仍传 `relationsByDoc`。
复跑：A01 两套件 + P1-05 安全/融合 + `test_knowledge_document_search` = **61 passed**；
P1-05 集成 + 其余单测 = **23 passed**。

另：CI `integration shard 2` 的 `test_ontology_reconcile_sync.py::...test_syncs_missing_class_and_property_vectors`
（`assert 4 == 3`）**孤立复跑通过**（1 passed）⇒ 分片内顺序干扰（同批基线那条 flake 族），
未在本包改；`test_v14_p105_graph_reconcile.py` 已绿。
