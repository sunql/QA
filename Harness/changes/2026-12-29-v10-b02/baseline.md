# B02 · 基线（baseline）

## 1. 候选与分支

| 项 | 值 |
|---|---|
| 仓库 | sunql/QA |
| 基线（origin/main） | `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`（#380） |
| 分支 / 工作树 | `feat/b02-fusion-permission-rules` / `.worktrees/b02` |
| 任务书 | `docs/1227/QA_Harness_下一批收口_V1.0/B线/B02_融合底层真实检索权限与规则校验.md` |
| 迁移头（基线/D01） | `0234`（本包零迁移） |
| 上游交接 | A02 `Harness/changes/2026-12-29-v152-a02/`（名册/追踪）；D01 `Harness/changes/2026-12-29-v10-d01/`（隔离环境 + 6 身份）；R17 `Harness/changes/2026-12-27-v152-r17/`；R13 `Harness/changes/2026-12-27-v152-r13/` |

## 2. 环境（只读/隔离，不写 5433 / 不碰 5173/8000/5180/18000）

| 资源 | 取值 | 说明 |
|---|---|---|
| D01 后端 | `http://127.0.0.1:18001`（D01 worktree 源码） | 真实 JWT 登录 + D01 6 身份；只读探测 + 撤权/回滚 |
| B02 后端 | `http://127.0.0.1:18002`（b02 worktree 源码，`ENABLE_ONTOLOGY_MODELING=true`） | 仅用于 O-15 真实驳回 API |
| 隔离元数据库 | `localhost:5434 / qa_metadata_test_d01`（D01；alembic 0234） | 真实身份/检索种子/O-15 真实候选 |
| 测试库（pytest） | `localhost:5434 / qa_metadata_test_b02` + Milvus `qa_b02_test` | 每测试 TRUNCATE；与 D01 隔离 |
| 共享元数据库 | `localhost:5433 / qa_metadata`（**只读**） | 真实文档/版本/建模运行/embedding provider 读取源；未写入 |
| Milvus | `http://localhost:19530` 逻辑库 `qa_d01` | 隔离库：真实 `document_embeddings_v2` 集合；default 库未写 |
| MinIO | `localhost:9000` bucket `qa-knowledge-sources`（594 对象） | **只读**读取源文件核算 SHA-256/大小；未写入 |
| Neo4j | `bolt://localhost:7688` | 测试环境隔离实例 |
| MySQL demo | `127.0.0.1:3306/wms_demo` 用户 `qa_readonly` | 库侧只读账号（仅 SELECT）；B02 只做 SELECT/SHOW GRANTS，不做写探针 |
| 共享栈（禁止） | `5173/8000/5433 qa_metadata` 写；`5180/18000/qa_metadata_test_ui06` | 未触碰 |
| 审批状态 | D01 A-01～A-15 除 A-00 外全部 BLOCKED（40 题 0/40、12 争议 0/12、批准规则 `rules=[]` 等） | **无业务批准**；本包不代签、不编造真值 |

## 3. 已实现 vs 尚缺（开工核查）

| O 项 | 基线已实现 | 尚缺（本包动作） |
|---|---|---|
| O-11 空规则/规则合同 | R17 `approved_rules.py`：六字段 + UTC 起止窗口、空表/草稿 ⇒ `UNTRACEABLE`；R13 `approved-rules.json` `rules=[]` | 无 **asOf 失效/未生效**、**冲突**、**撤销** 合同；`rules=[]` 无独立“非通过”报告。→ 补齐合同校验并验证 12 例（空/失效/冲突/撤销等） |
| O-12 / R17-N2 固定身份 | `v15_runner_docs._evalUser` 固定 `roles=("purchaser",)` + `dbUserId=0` + `org="A,B"` 伪造 | 未按 `identity_ref` 解析真实授权用户；撤权/未映射未 fail-closed。→ 新增 `identity.py` 真实 DB 解析 + 5 身份矩阵 + 2 未映射负例 + 撤权负例 |
| O-13 真实检索 | R17 使用确定性检索替身（`policySearchStub`）驱动生产闸门；`RagService` v2 路径已实现（指针过滤/密级/目录状态） | 无真实 Milvus 向量召回、无 PG/MinIO 真实版本关联、无旧版本/撤权/缺指针负例。→ 隔离 Milvus 真实召回 + 版本 SHA-256 对账 + 权限与负例 |
| O-14 授权快照分母 | `modeling_evaluation` 按固定真值集（`PROCUREMENT_TRUTH` 11 条）算 missed；`buildBaseline(truth=...)` 可注入 | 漏报分母**不是授权快照**；共享真实快照 20 表/848 列 vs 真值 11 条；需业务/C4 版本化真值名册（**BLOCKED 业务**） |
| O-15 真实人拒绝 | `modeling_review.rejectCandidate` API 存在；历史两次真跑 `decided=0` | 无真实候选人工处置；且 `rejectCandidate`（及 accept/modify/merge/void）未写 `decided_time`（实测为 NULL）。→ 修复 `decided_time` + 真实 API 驳回 + baseline `decided=1/adopted=0` |
| O-17 跨库安全 | `_assert_read_only` 白名单/隐藏写/可执行注释；`execute_read_only` 事务级只读 + `asyncio.wait_for` 超时；D01 MySQL 只读账号 | 无 B02 运行链安全复测（本包 15 例守卫 + 真实 MySQL 只读 + 超时 fail-closed）；Oracle 真实查询/跨库样本分数归 B04（BLOCKED） |
| O-18 双 registry 热更新 | `FeatureRuleRegistry`（按 ID 精确失效/降级保留快照）+ `FeatureRuleCacheMonitor`（PG LISTEN + 整快照重载）+ 写事务 `pg_notify` + `audit_outbox` | 无**双进程**实测证据（发布/更新/失效/回滚/失败事务一致性与审计）。→ 真双进程 6 步实测 |
| O-11 数据/审批 | R13 `approved-rules.json` 仍 `rules=[]`（独立授权人未审批发布） | 规则数据 **BLOCKED（业务/D03）**；本包不代签、不造规则 |

## 4. 复用与不越线

- 复用 R17 的 `approved_rules` 接入点（`v15_commands` / `v15_runner_docs.ruleTraceOf`）与既有测试；
- 复用 D01 的 6 个真实身份与隔离库（不新增角色/不扩权）；
- 复用 A02 名册/追踪（只读其 worktree 产物，未改其文件）；
- 未改 `raw/`、未改前端/i18n、未新增迁移、未新增 RAG/SQL/规则引擎；
- 共享栈（5433/PG 写、5173/8000/18000/5180）未触碰；Milvus default 未写。
