# V1.5 INT-02 · 草稿隔离、关系有效期与发布恢复 —— baseline

- **包**：INT-02（V1.5 · C 线 · 知识与本体 · 主责包）
- **日期**：2026-12-22
- **基线 HEAD**：`00fd8735`（= 派单时的实际 main；任务书写的 `58b3d15c` **已过期**）
- **分支 / 工作区**：`feat/v15-int02` / `.worktrees/v15-c`
- **迁移 head**：`0225 → 0226`（本包新增 **0226**，单 head）
- **任务书**：`docs/1220/QA_Harness_V1.5_18/C_知识与本体/INT-02_草稿隔离、关系有效期与发布恢复.md`
- **总计划**：`docs/1220/QA_Development_Plan_V1.5.md`（§6 C 线、§8.1/§8.2、§9）

## 环境（严格隔离）

| 项 | 值 |
|---|---|
| PG 测试库 | `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v15c`（**专用空库**；conftest `alembic upgrade head`；**禁止 5433**） |
| Neo4j | `bolt://localhost:7688`（**绝不可**连 7687） |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v15c`；本次用例不需要真实 Milvus，`MILVUS_URI=http://127.0.0.1:19531`（死端口；未动 `default` 库） |
| pytest 互斥 | `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest ...`（同机多条线串行） |
| 向量同步 | `WIKI_VECTOR_SYNC_ENABLED=0`（测试不触发 embedding/Milvus 写） |
| 业务源 | **未连接**（采购仅脱敏只读演示，不触达生产/业务库） |
| 部署 | **未部署、未放行流量、未 push / 未开 PR / 未合并** |

## 与上游的关系（**不重复实现**）

| 上游 / 既有资产 | 复用内容 | 本包判定 |
|---|---|---|
| **#274 关系有效期**（`2fed8ffd`，迁移 0225） | `valid_from` / `valid_to` 列 + CHECK `ck_doc_rel_valid_range`；**唯一判定口径** `backend/app/services/knowledge/relation_validity.py` | **复用，不建第二份**。本包只做两件事：① 把区间口径从「右闭」**定稿为左闭右开**（V1.5 计划 §6 / 任务书 §2.2）；② 补「**同一关系冲突区间拒绝**」与「签署时区」常量 |
| **#275 关系有效期写入口**（`3ee31cf6`） | `POST/PUT /api/v1/documents/relations` 的**可选** `validFrom`/`validTo`、写前自洽校验、显式 `null` 清空、审计留痕 | **复用**。本包在其上补**重叠区间拒绝**（0226 放宽唯一索引后才可能有第二条区间） |
| **ONT-03 审批/差异/影响** | `semantic_release_baseline.decideBaseline`、`ontology_impact_service.assessReleaseImpact`、`semantic_release_service` 的 DRAFT→VALIDATED→ACTIVE 状态机 | **复用**（草稿发布链直接调用，不复制判定） |
| **P1-05 关联准入** | `assertNoPendingCandidate`（同三元组未决候选 ⇒ 拒绝写生效表） | **复用**（草稿发布路径仍受其约束） |
| **语义发布**（`semantic_registry_service` / `semantic_release_service`） | ACTIVE 快照 = **权威版本**；`uq_semantic_release_one_active`；副本式 `rollback`；写后失效的进程内缓存 | **复用**（本包只在其上加「草稿」与「投影记账」） |
| **ONT-04 原文回查** | `object_knowledge_service._relationBasisStatus`（唯一在生产里用有效期窗口的读侧） | **复用**（读侧口径随 `VALIDITY_END_IS_INCLUSIVE` 一起改，仍是**唯一**口径） |
| **术语字典**（`term_dictionary`） | 仓内**唯一**已有的「候选 → 待审 → 授权人确认 → 发布 → 回滚」范式（0224） | **参考**（本包的草稿表按同一范式建，但**不复用**该表的列） |
| **CI 基线**（第 6 次重算 `cde0237b`） | `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv` | **不改**。本包新增 1 个 `integration/test_*.py` ⇒ **需重算基线**，交 B 线 INT-08 统一核对 |

## 复用判断（逐条）

| 任务书要求 | 现状（取证） | 判定 |
|---|---|---|
| **T01** 建立差异表 | 见 `design.md §1`（对 19 个写入口 / 34 个路由逐行登记） | **已满足**（本包交付差异表） |
| **T02** 盘点 updateField / 旧 API / 导入 / 候选采纳，隔离草稿 | 直写路径**全部无草稿层**（`ontology_service` / `object_workbench_service` / `document_service` / `local_import` / `ontology_batch` / `data_quality_generate` / `chat_domain`） | **缺口** ⇒ 本包建草稿层 + 直写守卫 |
| **T03** 关联生效时点与区间约束 | 列与判定口径**已有**（#274/#275）；**冲突区间拒绝缺失**；区间口径仍是右闭 | **部分满足** ⇒ 本包补冲突拒绝 + 定稿左闭右开 + 钉住时区 |
| **T04** 审批绑定基线与摘要 | 基线绑定**已有**（ONT-03 `base_release_id` + `decideBaseline`）；**候选摘要绑定缺失** | **部分满足** ⇒ 本包补 `candidate_digest`（审批绑定）+ 陈旧拒绝 |
| **T05** 成组发布 / 按版本刷新缓存和投影 | 切换原子**已有**；**发布完全不触发任何投影**（`semantic_release_service` 零 neo4j/milvus 引用） | **缺口** ⇒ 本包补投影记账 + 重放入口 |
| **T06** 真实授权原件验证版本/定位/清理 | PDF 页区 / Excel 单元格定位、撤权样本属 A 线与既有批次（批 4a/5d/批 6） | **非本包主责** ⇒ 见 `summary.md §未覆盖` |
| **T07** 跨模块联验 | 旧数据升级演练 + 失权回查 | **部分满足** ⇒ 见 `verification.md`（迁移演练 + 对账） |
| **T08** 恢复和交付 | 副本式回滚**已有**；**投影重放缺失** | **部分满足** ⇒ 本包补投影重放 + 恢复对账 |

## 本包的**边界**（不越线）

- **不改** B 线的查询 / 指标 / 规则计算口径；
- **不改** A 线的问答与评测；
- **不改** D 线的身份 / 授权 / 审计 / 交付检查
  （⚠️ 登记：`POST /api/v1/semantic/releases/{id}/activate` 目前只挂
  `getCurrentUser`，**任何登录用户都能激活发布** ⇒ 属 D 线的「发布权限」
  归属，本包**只登记不改**，见 `summary.md §接口需求`）；
- **不改**生产；不代签 G1～G5；不把模拟结果计入正式验收。
