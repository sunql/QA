# P1-05 · 本体数据知识融合 · baseline

- **包**：P1-05（第五批 · 知识与语义后端牵头）
- **日期**：2026-12-19
- **基线 HEAD**：`12077da8`（`test(p0-06): 二次重算 CI 基线`）
  ⚠️ 任务书写的是 `9b375b1f`（已过期）⇒ 按**实际 HEAD** 为准（任务书 §1「核对实际 HEAD」）。
- **分支**：`feat/v14-p1-05`（工作区 `.worktrees/v14-p105`）
- **迁移 head**：`0218`（`alembic heads` 实测）。⚠️ ONT-03 占用 `0219`
  （`.worktrees/v14-ont03/backend/alembic/versions/0219_semantic_release_base_release.py`
  ⇒ `revision="0219"`, `down_revision="0218"`）⇒ **本包未新增任何迁移**（理由见 design.md）。

## 环境（隔离）

| 项 | 值 |
|---|---|
| 测试库 | `qa_metadata_test_v14p105`（**独立可销毁**；`alembic upgrade head` 产出） |
| PG | `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14p105`（端口 5434，守卫 R4） |
| Neo4j | `bolt://localhost:7688`（独立测试实例；`TEST_NEO4J_URI`） |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v14p105`（本次新建；**未**动 `default` 库） |
| pytest 互斥 | `python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest ...`（同机单进程） |
| 覆盖率 | 仓库既有门槛；**本批未跑全量 unit 套件**（已知 IO 挂起，非门禁） |

## 复用判断（逐项）

| 上游 | 复用内容 | 判定 |
|---|---|---|
| **A03**（`3afa1f7d`） | `claim_evidence_service.buildClaimMap` + 证据信封（asset_id/version_id/segment_id/original_pointer/locator，坐标系 `normalized-0-1-top-left`） | **未另建证据库**；本包不产出证据，只消费「文档/版本」维度的既有效力语义 |
| **A01**（`c26978fa`） | 检索侧 `DENIED ≡ EMPTY`、不完整时 `INCOMPLETE` | 复用「权限不可解析 ≠ 无依赖」：本包 `relation_access` 在口径推导失败时 **fail-closed**（收窄），不回落成「无限制」 |
| **D01**（`926c6a24`） | 角色快照 `role-snapshot.json`（profile `full`/`partial`/`none`） | 复用同一口径：跨组织同号必须带 `database` 段比对 ⇒ 本包把「同号歧义」显式判为 `AMBIGUOUS`（**不按名称自动合并**） |
| **B01**（`da835eb2`） | `handoff-manifest.json`（契约 `v14-b01-version-manifest-v1`） | 版本/指针语义对齐；本包 C3 输出的 `revisionSet` 沿用「版本 + 修订」双段形态 |
| **C02**（`e6aec41b`） | 文档清理四维对账 + Wiki 向量同步修复 | 本包未碰 Wiki 导入链路；清理侧只补 `document_entity_relation_candidate` 一项 |
| **C03**（`e7e1eeb0`） | 研究任务租约（持有者 + 租约 + 续租 + 失主拒写 + 跨执行号收口） | **做法可参考**：权威库与投影**可对账**、重启**可补偿**、**禁止全量清库重建** ⇒ 本包 T05 按此三原则实现 |
| **V37 决策单**（C02，未批准） | 路径 A 审计零行 / 拒绝后重进队 / MERGED 死分母 | **未代签、未擅自实现**；见 summary.md「真实阻塞」 |

## 既有缺口（上游已取证，本包直接沿用，未重造）

1. **路径 A 审计零行**：`document_relation_extraction_service.py:704-789` 不写 `audit_log`
   ⇒ 本包**未**补审计（V37 未批准）；只补「未决候选不得旁路生效」与「删文档连带清候选」。
2. **MERGED 死状态占 `acceptanceRate` 分母**：`ops_dashboard_service.py:376-378`
   ⇒ **D 线领域**，本包登记交 D07/D10，**未越界改**。
3. **D05 跨进程撤权**：撤权后 1s 级生效（PG NOTIFY + 1s 权威核对）
   ⇒ 本包「运行态排除失效关系」**不依赖进程内缓存**：每次查询现读 PG 生效表。
4. **拒绝后重新抽取 = 同三元组重进队为新 PENDING**（旧行可追溯、新旧行无关联键）
   ⇒ 本包盘点把它显式标为 `REJECTED_THEN_REQUEUED` 异常，**不自动合并**。

## 本次交付面（git diff 12077da8..HEAD）

> ⚠️ 下表为**首轮交付**（`8a2a4a4d` 时点）快照。安全评审复审追加的
> 修复（`5189a188` / `0eb2d8d9` / `673977fd`）与回归（`32cef891` / `52e5ddcd` /
> `e61aba8b`）见 `verification.md` §9；新增 unit 文件
> `backend/app/tests/unit/test_v14_p105_security.py`（合计 **4 个 unit 新文件**、
> 1 个 integration 新文件；套件 53 例 / 含受影响旧套件 208 passed）。

```
 backend/app/api/v1/documents.py                    |  12 +-
 backend/app/infrastructure/neo4j_client.py         |  37 ++
 backend/app/services/document_service.py           |  64 +-
 backend/app/services/knowledge/document_search.py  |  98 ++-
 backend/app/services/knowledge/relation_access.py    | 395 +++++  (新)
 backend/app/services/knowledge/relation_impact.py    | 667 +++++  (新)
 backend/app/services/knowledge/relation_inventory.py | 432 +++++  (新)
 backend/app/services/knowledge/relation_keys.py      | 221 +++   (新)
 backend/app/services/knowledge/relation_reconcile.py | 352 +++   (新)
 backend/app/tests/integration/test_v14_p105_graph_reconcile.py | 291 (新)
 backend/app/tests/unit/test_v14_p105_relation_fusion.py   | 702 (新)
 backend/app/tests/unit/test_v14_p105_relation_impact.py  | 373 (新)
 backend/app/tests/unit/test_v14_p105_relation_keys.py    | 115 (新)
 backend/scripts/p105_relation_report.py            | 271 +++++  (新)
 14 files changed, 4006 insertions(+), 24 deletions(-)
```

⚠️ `relation_impact.py` 675 行：超出「200-400 行为宜」，**低于 800 行硬顶**；
内容是**单一职责**（C3 依赖图装载 + 遍历 + 契约），拆开会割裂「图与遍历口径」的
一致性 ⇒ 保留现状，登记为已知偏离。
