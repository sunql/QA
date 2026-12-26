# V1.5.2 B2 · RULE-01 决策表与应用、AI建议联调 —— baseline

- **包**：B2 · RULE-01（V1.5.2 · B 数据与语义 · 第 2 批 · P1）
- **日期**：2026-12-27
- **任务书**：`docs/1220/QA_Harness_V1.5.2_18/B_数据与语义/B2_RULE-01_决策表与应用、AI建议联调.md`
- **总控**：`docs/1220/QA_Harness_V1.5.2_18/00_总控与派单顺序.md`；职责口径以增补版 `docs/1220/QA_Harness_V1.5.2_Batch2_APP02/00_总控与派单顺序.md`（2026-12-27）为准（B2 行：先交 C4 人工审阅协议；向 C4 发候选来源/规则版本/条件/动作/冲突/拒绝原因脱敏样例；向 A4 发稳定版号；回收 C4 真实候选后再验双向链路）
- **worktree**：`.worktrees/v152-b2`
- **分支**：`feat/v152-b2`（基线 `origin/main` = **`a625768c4a7218edf1218608d3e6e5e6c5c1f316`**；未 rebase / 未 merge / 未 checkout main）
- **迁移头**：**`0233`**（`alembic heads` 唯一一行；本包**不新增 / 不修改迁移**）
- **前序归档**：`Harness/changes/2026-12-23-v15-rule01/`（V1.5.1 RULE-01 原九项 + C10）
  与 `Harness/changes/2026-12-24-v15-ont08/`（V1.5.1 ONT-08 候选契约；`RULE` 候选交 B2）
- **本轮已合并前置**：B1 `2026-12-27-v152-int-01`（2eeb3e91）、C1 `2026-12-27-v152-int-02`（a7791984，迁移 0233）、
  D1 `2026-12-27-v152-int-07`（f7ad5317）；#308（f6556af3，发起建模入口）与 #309（a6612ebd，设计器恢复草稿）均已入 main。

## 环境（严格隔离）

| 项 | 值 |
|---|---|
| worktree | `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v152-b2` |
| PostgreSQL | `qa-pg-a1` @ `localhost:5434`，专用库 **`qa_metadata_test_v152_b2`**（**绝不碰 5433 `qa_metadata`**） |
| Neo4j | `bolt://localhost:7688`（`qa-neo4j-test`；本包用例不写图，仅保持测试隔离口径） |
| Milvus | `http://localhost:19530`，逻辑库 `MILVUS_TEST_DB_NAME=qa_v152_b2`（本包不触发向量同步；`KPI_SYNC_ENABLED=false` 由 conftest 兜底） |
| pytest 串行 | `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest …`（同机多条线共享锁） |
| 开关 | 业务规则路由**无独立开关**（随 `main.py` / `tests/_testapp.py` 始终注册；写面 admin）；C4 候选产生受 `ENABLE_ONTOLOGY_MODELING`（默认关）门控；本包不新增开关 |
| 角色 | 管理员 `X-User-Id: rule01-*`（stub 默认含 admin 角色）/ 显式 `X-User-Roles: admin`；普通用户 `X-User-Id: rule01-reader / X-User-Roles: user`；审批四眼 `created_by != approved_by` |
| 业务源 / 生产 | **未连接**（采购/生产仅脱敏样本；未部署、未 push、未开 PR、未合并） |

## 基线证据（改动前，HEAD a625768c）

| 套件 | 命令（隔离环境） | 退出码 | 结果 |
|---|---|---|---|
| 既有单元 | `pytest -q -p no:randomly app/tests/unit/test_v15_rule_01_decision_table.py` | 0 | **29 passed**（17.49s） |
| 既有集成 | `pytest -q -p no:randomly app/tests/integration/test_v15_rule_01_rule_lifecycle.py` | 0 | **9 passed**（15.70s） |

> 基线两套件全绿 ⇒ V1.5.1 原九项（C01–C09）+ C10 的证据在当前主线**仍成立**，本包只做增量，不重写。

## T01 · 差异表（对照任务书 §4 C01–C09）

| 编号 | 处置 | 现状（a625768c 取证） | 本包判定 | 来源 / 责任人 |
|---|---|---|---|---|
| RULE-01.C01 | 复 | 既有：`FIELD_NOT_AUTHORIZED` / `SCRIPT_EXPRESSION_REJECTED` / `OPERATOR_NOT_ALLOWED` 在建草稿与编辑两条路径都拒绝（单测 5 条 + 集成 C01） | **已满足（复用）**；Δ 增补「候选定义的非法字段/脚本同样拒绝」回归 | `rule_model.py` / `test_v15_rule_01_*`；本包仅回归 |
| RULE-01.C02 | 复 | 既有：逾期 / 今天到期 / 收齐 / 缺日期 / 关闭排除五类可区分，命中对账 A=2 行 60 件、甲=1 行 30 件、A+B=3 行 140 件（单测 + 集成 C02） | **已满足（复用）**；Δ 在 `rule-review.json` 提供逐样本命中原因 | `procurement_rules.py` / `test_v15_rule_01_*` |
| RULE-01.C03 | 复 | 既有：`PRIORITY_CONFLICT` 带 `rowIds` 且发布 422（单测 4 条 + 集成 C03） | **已满足（复用）**；Δ 补「由 RULE 候选带入的同级冲突」样本仍阻止发布 | `rule_model.py` / `rule_catalog_service.py` |
| RULE-01.C04 | 联 | 既有：改阈值重放旧题暴露 `diff.changedCount` + `traces.source`，业务数据零写入（集成 C04） | **部分缺联**：与 A4/A5/C4 的真实联调未发生 ⇒ 先交 `rule-review.json` / `replica-check.csv`；Δ 补「未获准候选不改变执行结论，获准后版本切换可见差异」 | 本包（B2）；联调接收方 A4/A5/C4 |
| RULE-01.C05 | 验 | 既有：两 `BusinessRuleRegistry`（一热一冷）+ 真实 `pg_notify` `LISTEN`；冷实例未就绪不给结论；旧版本下线后缓存查不到（集成 C05） | **已满足（复用）**；Δ 补「经候选审阅发布的版本在两实例命中一致」；多副本容器级仍属部署批次 | 本包（B2）；容器级 = 发布负责人 |
| RULE-01.C06 | 联 | 既有：回退恢复 v1 结论与命中行 `rowId`；未重建第二套逾期计算（集成 C06） | **已满足（复用）**；Δ 回归「候选审阅产生的 v2 回退后恢复原命中解释」 | 本包（B2） |
| RULE-01.C07 | 复 | 既有：非 admin 写面 403、版本不存在 404 不返回空命中（集成 C07） | **已满足（复用）**；Δ 新面：候选转审阅 / 审阅读面 / 获准清单均限 admin，非 admin 403；未知候选 404 | 本包（B2） |
| RULE-01.C08 | 复 | 既有：回退 + 审计 transition 序列 + 无新增业务副作用（集成 C08） | **已满足（复用）**；Δ 回归候选来源的规则下线/回退缓存失效与审计 | 本包（B2） |
| RULE-01.C09 | 复 | 既有：同 C03；冲突发布阻止且保留两条 rule 来源；无外部调用（全量 grep + 集成） | **已满足（复用）**；Δ 冲突样本纳入 `rule-review.json` 并提供给 A4/C4 | 本包（B2） |

## 本轮起点缺口（Δ 要补的）

| 缺口 | 取证（a625768c） | 影响 |
|---|---|---|
| **C4 规则候选无法进入规则审阅** | `modeling_review.py::_buildDraft` 对 `RULE` 抛 409 `ONT08_EDIT_NOT_DRAFTABLE`（`test_rule_candidate_is_not_draftable` 钉住）；`business_rules.py` 无候选入口 | AI 候选无法追到人工审阅 / 规则版本 |
| **候选 → 规则版本无关联字段** | `business_rule_set` 无 `candidate_id` / `source_refs` / `input_version`（`note` 列已存在但未用，本包不改迁移） | 无法满足「候选 ID、来源、输入版本与审批结果关联到规则版本」 |
| **无获准规则清单 / 命中原因视图** | 只有 `GET /business-rules` 全量（含 DRAFT）与 `GET /{code}/diff`；无「仅 PUBLISHED + 来源追踪 + 行级原因」 | A4/A5 缺交接字段 |
| **无审阅协议与交接样例** | 无 `rule-review.json` / `replica-check.csv` | A4/A5/C4 无统一协议版本与拒绝样例 |

> 结论：C01/C02/C03/C05/C06/C07/C08/C09 以**复用 + 定向回归**收口；
> C04 需**真实联调**（先交协议/样例，再消费 C4 候选）；本包新增最小能力只覆盖上表四行缺口，不动 V1.5.1 已有判定与口径。
