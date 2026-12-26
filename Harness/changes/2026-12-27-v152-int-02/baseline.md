# V1.5.2 INT-02 · 统一草稿、投影及版本恢复 —— baseline

- **包**：C1 · INT-02（V1.5.2 · C 知识与本体 · 第 1 批 · P0）
- **日期**：2026-12-27
- **worktree**：`.worktrees/v152-c1`
- **分支**：`feat/v152-c1`（基线 `origin/main` = **`31f910ee`**；未 rebase / 未 merge / 未 checkout main）
- **任务书**：`docs/1220/QA_Harness_V1.5.2_18/C_知识与本体/C1_INT-02_统一草稿、投影及版本恢复.md`
- **总控**：`docs/1220/QA_Harness_V1.5.2_18/00_总控与派单顺序.md`
- **迁移头**：起点 `0232 (head)`；本包末尾追加 **`0233`**（`down_revision="0232"`；**占用 0233**，合并时若遇他线同号按序重排）
- **PR #308（只读核对）**：`OPEN`，head `505e7d03183d762f4661e9b6ff17ff870eb3cc75`，`mergeable=MERGEABLE`（标题「补发起建模入口 + 非管理员显式提示」）⇒ **不在本分支重做**

## 环境（严格隔离）

| 项 | 值 |
|---|---|
| worktree | `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v152-c1` |
| PostgreSQL | `qa-pg-a1` @ `localhost:5434`，专用库 **`qa_metadata_test_v152_c1`**（**绝不碰 5433 `qa_metadata`**） |
| Neo4j | `bolt://localhost:7688`（`qa-neo4j-test`，**绝不连 7687**） |
| Milvus | `http://localhost:19530`，逻辑库 `MILVUS_TEST_DB_NAME=qa_v152_c1`（隔离库） |
| pytest 串行 | `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest …`（同机多条线共享锁） |
| 开关 | `ENABLE_KNOWLEDGE_DRAFT=true`（默认关）、`ENABLE_SEMANTIC_RELEASE=true`（测试 app 构建前 monkeypatch）；`WIKI_VECTOR_SYNC_ENABLED=0`（避免后台向量同步噪声） |
| 角色 | 管理员 `X-User-Id: v152c1-admin / X-User-Roles: admin`；普通用户 `v152c1-plain / user` |
| 业务源 / 生产 | **未连接**（采购/生产仅脱敏样本；未部署、未 push、未开 PR、未合并） |
| 迁移演练库 | `qa_metadata_test_v152_c1_drill`（与 pytest 库分开；不和 pytest 共库并跑） |

## 基线证据（改动前，HEAD 31f910ee）

| 套件 | 命令（隔离环境） | 退出码 | 结果 |
|---|---|---|---|
| 本包既有单元+集成 | `pytest -q -p no:randomly app/tests/integration/test_v15_int02_draft.py app/tests/unit/test_v15_int02_draft.py` | 0 | **35 passed**（28.08s） |
| 真实 Milvus 负例套件（含 version_id=0 缺归属行） | `pytest -q -p no:randomly app/tests/integration/test_p0_02_v13_real_milvus.py` | 0 | **13 passed**（143.65s；含 `test_b0102_legacy_row_without_version_is_not_published`） |

## T01 · 差异表（对照 §4 C01–C09）

| 编号 | 处置 | 现状（31f910ee 取证） | 本包判定 |
|---|---|---|---|
| C01 联 | 编辑属性后直接读取生效对象 | 已有：草稿隔离 / 直写守卫（`test_草稿不影响生效属性与生效快照`、`test_旧写入口不能绕行未发布草稿`、`test_没有草稿时旧写入口行为不变`） | **已满足（复用）**；本包补语义关系旧写入口守卫 |
| C02 验 | 开始前/起点/结束时/重叠 | 已有代码与测试（左闭右开 `[from,to)`、重叠 409）；原断言要求「关联右闭/文档右开」与主线互斥 | **缺签认** ⇒ `boundary-decision.md`；**待签认**（不记通过） |
| C03 复 | 审批后改字段、影响服务不可用 | 已有：`candidate_digest` 绑定（`test_审批后改载荷则旧批准失效`）、`assessReleaseImpact.blocksActivation`（复用 ONT-03 测试） | **已满足（复用）** |
| C04 改 | 并发发布和图同步中断 | 并发唯一成功已有（`test_两个并发发布只有一个成功`）；**投影执行器未接线（GRAPH/VECTOR 恒 PENDING）**、`_recordProjections` 关系失败可能抛回发布链 | **缺能力** ⇒ 本包接线现有同步执行器、失败记 FAILED 可重放、补断开/恢复/对账测试 |
| C05 联 | PDF换页、Excel换表、删除和拒绝后重抽 | PDF 页区 / Excel 单元格属既有批次（批 4a / 5d / 2b-iii）与 A 线；`test_document_relation_extraction.py` 已有拒绝终态保留、`test_delete_document_relations.py` 删除清理 | **待联**（引用既有证据，见 `tasks.md` T06） |
| C06 联 | 旧数据升级后恢复和失权回查 | 0226 迁移演练已有；J04 样本由 A 线 `2026-12-22-v15-int03` 交付；本包补 0233 演练（零改写、旧库升级、downgrade 响亮失败） | **部分满足**：迁移演练本包实跑；J04 引用 A 线（**不代签**） |
| C07 复 | 权限不足或依赖不可用 | 已有：非 admin 403（`test_非管理员不能建草稿`）、未知投影目标 422（`test_未知投影目标被拒绝`）；本包补语义关系/撤销/预检权限用例与「无执行器不报成功」 | **已满足 + 补测** |
| C08 联 | 暂停发布，恢复前一完整发布指针并重放投影，禁止删除历史 | 已有：副本式 rollback 保留历史、投影按版本记账；本包补回退+重放+开关关闭+撤权事实保留测试 | **缺证据** ⇒ 补测 |
| C09 验 | 同一结束瞬间分别查关联和文档，再改草稿回查现行版 | 关联边界已有测试；文档无结束列（见 `boundary-decision.md`）；「草稿不改变生效摘要」已有 C01 结构保证 | **待签认**（口径未签前不记通过） |

## 本轮变化（任务书 §2）

- **`DOCUMENT_RELATION` ≠ 语义连线**：`DOCUMENT_RELATION` = 文档-实体知识关联（`document_entity_relation`，带有效期窗口）；**语义连线** = 本体类×类语义关系（`ontology_relation`，三元组唯一）。
- **保留已上线类型**（`PROPERTY` / `CLASS` / `DOCUMENT_RELATION`）与历史文档关系读写能力；**扩展同一草稿服务**（新增 `SEMANTIC_RELATION`、批次撤销 `revoke`、统一预检 `preflight`、旧写入口守卫）。
- **不重复新增 0226、不直接修改已执行迁移**：本包只在末尾追加 **0233**。

## 已知待验 / 阻塞（详见 `summary.md`）

- 生产迁移演练与生产带窗口行数：`unknown`（本批不放行生产，未连生产库）。
- C02/C09 口径签认：待业务 + 技术负责人；未签前不改历史数据、不记通过。
- 下游 C2/C3/C4 入口接线不在本包（由各自批次消费本包契约）。
- J04 素材 / 原件级撤权：属 A 线（INT-03），本包引用不代签。
