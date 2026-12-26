# INT-07 · V1.5.2 —— 基线、环境与差异表（T01）

- **包号**：D1 · INT-07（权限、证据与 G1 复验；P0，第 1 批）
- **任务书**：`docs/1220/QA_Harness_V1.5.2_18/D_平台与运营/D1_INT-07_权限、证据与G1复验.md`
- **总控**：`docs/1220/QA_Harness_V1.5.2_18/00_总控与派单顺序.md`（§2 派单、§3 验收、§4 在途变更、§5 G1、§6 交付模板）
- **分支 / worktree**：`feat/v152-d1` / `.worktrees/v152-d1`
- **基线 SHA**：`31f910ee31f3b4b8bee16a38ecb1cb3edaddb023`（= `origin/main`，不 rebase / 不 merge / 不 checkout main）
- **归档**：`Harness/changes/2026-12-27-v152-int-07/`
- **沿用同主题归档**：`Harness/changes/2026-12-22-v15-int07/`（V1.5 #284）；B6 修复归档 `Harness/changes/2026-12-22-v15-b6-delete-auth/`（#290）
- **迁移 head**：**0232**（唯一 head；本包**零迁移**，未改 alembic）
- **状态**：证据补测 + 交接物（`permission-matrix.csv` / `J04-decision.md` / `G1.md`）；**未 push / 未开 PR / 未合并**；**G1 未代签**

## 1. 环境与开关（实测）

| 项 | 值 |
|---|---|
| 测试库 | `qa_metadata_test_v152_d1` @ `localhost:5434`（专用空库，`DROP/CREATE` 后 `alembic upgrade head` ⇒ 0232） |
| 测试库隔离 | 库名带包标识 `v152_d1`；**绝不触碰 5433 `qa_metadata`** |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688`（**不用 7687**） |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v152_d1` / `MILVUS_URI=http://127.0.0.1:19531`（死端口；本包不依赖真实 Milvus） |
| 认证 | 测试进程 `AUTH_MODE` 默认 `stub`；**真实认证矩阵使用 Bearer JWT**（验签 + `user_sessions` + DB 角色解析，`Authorization: Bearer ...`） |
| 开关 | 生产开关默认关（与基线一致）；测试进程内使用既有开关 `WIKI_VECTOR_SYNC_ENABLED=false`（Wiki 写用例）与 `DOCUMENT_GRAPH_CLEANUP_ENABLED=1`（integration 作用域既有夹具）；未改公共配置 |
| 串行纪律 | 同机同一时刻只允许一个 pytest（`/tmp/qa_pytest_lock.py`）；先查 `ps`；与其它线互斥 |
| 依赖状态 | B5（INT-08）冻结三轮未到位（无候选冻结/CI 触发权限，见 `Harness/changes/2026-12-22-v15-int08/summary.md`）；A5 正式名册批准=0（J04 技术样本已由 #287 产出）；C1 草稿本包不依赖 |
| 迁移 head 核对 | `alembic heads` ⇒ `0232 (head)`（唯一）；本包零 DDL / 零新表 / 零新列 |

## 2. 上游状态实查（开工时 `git log` / 归档）

| 上游项 | 状态 | 本包处理 |
|---|---|---|
| #284 · INT-07 V1.5 联验 | 已合并 `3c86f466` | 沿用归档与 11 项矩阵；本包做 V1.5.2 增量复验 |
| #286 · 本体 joins/relations/restore/batch 写面 admin-only + 守卫登记 | 已合并 `9abb091b` | **同版引用 + 复跑**；核实 `semantic/releases/{id}/activate` 已由 include 层 `requireAdmin` 保护 ⇒ **不叠加守卫** |
| #287 · INT-03 融合评测收口（**J04 样本已产出**） | 已合并 `bf6da344` | 消费 `artifacts/j04-sample.json`（sample `V15-ORG-A`，batch `v15-int03-revoke`，sha `c32d5502`，snapshot `PROC-2026-12-14`）；复验「仅撤原件」两条路径 |
| #290 · B6 文档删除 admin-only + 密级闸 + 服务层兜底 | 已合并 `c112e2b9` | **同版引用**其 7 个 B6 用例（C09）；本包补真实 Bearer 行为矩阵 |
| #302 / #303 / #304 / #305 / #306 / #307 | 已合并（main `31f910ee`） | 不触碰；本包相关回归只做定向 |
| INT-08（B5）同版三轮 | **未到位**（阻塞：候选未冻结/无 CI 权限） | G1 引用位留空并登记；**不另跑三轮** |
| INT-03（A5）正式名册批准 | **未到位**（批准数=0） | 只消费 J04 技术样本；不代签 G2 |
| D-01～D-07（V1.5 待决） | 未裁决 | 保留原编号；J04 由本包 `J04-decision.md` 收口材料；其余照旧 |

## 3. T01 差异表（对照任务书 §4 C01–C09）

> 分类口径：**已满足复用** / **缺证据（补测）** / **缺能力（修改）** / **阻塞（待验）**。
> 处置标签（复/联/验）不代表结果；结论栏见 `tasks.md` / `G1.md`。

| 编号 | 处置 | 原表输入与断言 | 开工时判定 | 证据来源 / 缺什么 | 责任人 | 本包动作 |
|---|---|---|---|---|---|---|
| INT-07.C01 | 复 | J01/J03 同名资产 + 多步聚合；行列受限不可反推其他组织 | **已满足（复用）** | `test_p0_09_t01_asset_key_gate.py`（J01）、`test_p0_09_v13_d07_scope.py`（J03）；#286/#290 未触碰该路径 | — | 同版复跑（HEAD `31f910ee`） |
| INT-07.C02 | 联 | J02/J04 先问后撤权再续问；失权引用不可见；整条隔离与保留授权事实**分别裁决** | **缺证据（补测）+ 待裁决** | 已有 `test_p0_09_t02_visible_history.py`、`test_p0_09_v13_d07_doc.py`；#287 J04 样本已到但**缺**「仅撤原件两条路径分开」断言与裁决记录；缺 C1/A5 联调回执 | A 线（A5/C1 联调回执）；业务+安全（J04 裁决） | 新增 3 条 J04 复验用例（`test_p0_09_v13_d07_doc.py`）；交付 `J04-decision.md` |
| INT-07.C03 | 联 | J05/X02 生成后取件前撤权；旧件拒绝，后续片段无新泄露 | **已满足（复用，独立侧）；联调待验** | `test_p0_09_batch1_recheck.py`、`test_p0_07_v13_d05.py::test_d05_03d`（旧件 403 零字节）、`test_d05_03b`（流式分段屏障）；缺 A5/C1 联调回执 | A 线（A5/C1 联调）；对齐 D-07 策略 | 同版复跑；单帧后策略维持 D-07 待决 |
| INT-07.C04 | 验 | J06/X01/X03 并发复制；J07/J08 无主、未知依赖；复制失败无残留，旧内容保守隔离，恢复重验 | **缺证据（补测）+ 部分决策未决** | `test_p0_09_t03_public_example.py`、`test_p0_09_v13_d07_scope.py`、`test_p0_09_batch1_recheck.py`、`test_v14_d06_history_ownership.py::test_d06_03/04`（恢复重验）、`test_session_guard_api.py`、`test_v15_int_07_run_visibility.py`；J07 治理角色不存在（D-02）、J08 存量口径未决（D-03/D-04） | 签署人 + 业务责任人（口径） | 同版复跑；引用恢复/无主证据；不代签口径 |
| INT-07.C05 | 联 | 缓存命中后禁用工具、活跃任务跨实例恢复；禁用立即生效，活跃任务不被接管，操作可追溯 | **已满足（复用，隔离副本）** | `test_v14_d08_tool_disable_matrix.py`（三层含真实子进程 + `tool_invocation` 证据）、`test_agent_orchestration_worker_claim.py`、`research/test_v14_c03_research_task_lease.py`；真实多副本部署 UNKNOWN | 发布负责人/运维（真实多副本） | 同版复跑；引用；真实多副本仍列生产待查 |
| INT-07.C06 | 验 | 逐行核对原表、三轮记录和生产待查项；11 个原编号各一条，新增项独立，未知和阻塞不转通过 | **缺证据（补测）+ 阻塞（B5 三轮）** | 本包交付 `G1.md` + `J01-J08.csv`/`X01-X03.csv` 式逐条表（沿用原编号）、`prod-pending.md`；B5 三轮阻塞（INT-08） | B5（INT-08，三轮/基线）/ 发布负责人 | 新建 G1 逐条表 + 生产待查表；**不写 0、不代签** |
| INT-07.C07 | 复 | 权限不足或依赖不可用时重复首个相关场景；拒绝或报告待验，不扩权，不把未知状态当作成功 | **已满足（复用）** | `test_v15_int_07_int05_rejection.py`（拒绝码 + 端口零调用）、`test_p0_07_v13_d05.py`（权威不可用 503）、`test_session_guard_api.py`（审计写失败 503 fail-closed） | — | 同版复跑；未知项单列 |
| INT-07.C08 | 验 | 关闭受影响交付入口，失效缓存及下载句柄，保留当前撤权与审计；恢复后重跑关键正反例、保留审计及最新撤权、无新增业务副作用 | **缺证据（补测、隔离侧）** | `test_p0_07_v13_d05.py::test_d05_03c/03d`（领取失败 consumed=False / 交付 403 零字节）、`test_v14_ont06_cache_revocation.py`（策略版本递增/缓存失效）、`test_v14_d06_history_ownership.py::test_d06_04`（恢复后五面一致）；**本包零生产改动 ⇒ 无新增交付入口**；生产恢复演练未开展（单列） | 发布负责人（生产演练）；本包隔离侧 | 同版复跑 + 恢复对账记录（`verification.md`）；`rollback.md` |
| INT-07.C09 | 复 | 隔离夹具依次测试有权、他人无权、跨组织、撤权、无身份服务调用；拒绝时原件、元数据、图与向量索引不变；隔离方案只记已隔离，不计修复通过 | **已满足（#290 已修复并合并；复核）** | `test_document_delete_v2_shadow.py` B6 段 7 用例（含外部副作用计数、源对象/元数据/索引不变）；#290 归档；本包补真实 Bearer 行为矩阵（只读/撤权/admin/密级） | — | 同版复跑 + 真实 Bearer 矩阵；**生产未发布前不写「已修复上线」** |

## 4. 复用表（不重写既有功能）

| 能力 | 既有证据（节点） | 本包动作 |
|---|---|---|
| J01 同名资产隔离 | `test_p0_09_t01_asset_key_gate.py`（11 节点） | 同版复跑 |
| J02 部分撤权四入口 | `test_p0_09_t02_visible_history.py`（10 节点） | 同版复跑 |
| J03 收窄（单步/多步） | `test_p0_09_v13_d07_scope.py`（2 节点）+ `test_p103_dependency_contract.py::TestJ03FingerprintNarrowing` | 同版复跑 |
| J04 文档失权 | `test_p0_09_v13_d07_doc.py`（既有 2 条 + 本包新增 3 条） | 复跑 + 补测两条路径 |
| J05/X02 交付前撤权 | `test_p0_09_batch1_recheck.py::test_x02_*`、`test_p0_07_v13_d05.py::test_d05_03d/03b/03c` | 同版复跑 |
| J06 公共示例/复制边界 | `test_p0_09_t03_public_example.py`（19 节点） | 同版复跑 |
| J07 无主/混合/admin/治理 | `test_p0_09_t03_public_example.py::TestAdminUnownedAudit`、`test_session_guard_api.py`、`test_v14_d06_history_ownership.py` | 同版复跑；治理角色不存在保持待决 |
| J08 旧消息缺依赖/恢复 | `test_p103_dependency_contract.py`、`test_p103_t02_legacy_baseline.py`、`test_v14_d06_history_ownership.py::test_d06_03/04`、`test_v15_int_07_run_visibility.py` | 同版复跑；存量口径保持待决 |
| X01/X03 复制原子性/撤权 | `test_p0_09_v13_d07_scope.py`、`test_p0_09_batch1_recheck.py`、`test_v14_d07_layers.py` | 同版复跑 |
| 文档删除授权（B6） | `test_document_delete_v2_shadow.py`（11 节点含 B6 7 项） | 同版复跑 + 真实 Bearer 矩阵 |
| 本体写面 admin-only (#286) | `test_ontology_join_api.py::TestOntologyJoinAdminGuard`、`test_governance_write_route_auth.py`（70 节点） | 同版复跑 + 真实 Bearer 矩阵 |
| 语义发布写面门禁 | `test_semantic_release_route_auth.py`（9 路由全 requireAdmin） | 同版复跑；**不叠加守卫** |
| 缓存/撤权/策略版本 | `test_v14_ont06_cache_revocation.py`（4 节点，含 A/A+B/revoke B） | 同版复跑 |
| 缓存命中工具停用/租约 | `test_v14_d08_tool_disable_matrix.py`、`test_agent_orchestration_worker_claim.py`、`research/test_v14_c03_research_task_lease.py` | 同版复跑 |
| INT-05 拒绝码契约 | `test_v15_int_07_int05_rejection.py`（2 节点） | 同版复跑 |
| Wiki 写面审计现状 | `test_v15_int_07_wiki_audit.py`（5 节点） | 同版复跑 |
| 交叉引用/引用撤权 | `test_v14_a03_citation_export_and_revoke.py`（10 节点） | 同版复跑 |

## 5. 本包新增测试清单（交 B5 重算基线）

| # | 文件 | 变更 | 新增节点数 | 是否新文件 |
|---|---|---|---|---|
| 1 | `backend/app/tests/integration/test_p0_09_v13_d07_doc.py` | 追加 J04 V1.5.2 两条路径 + 数据收窄 | 3 | 否（既有文件，分片不轮转） |
| 2 | `backend/app/tests/integration/test_v15_int_07_permission_matrix.py` | 新建：真实 Bearer 权限矩阵 | 4 | **是（需 B5 重算分片/基线）** |

⚠️ 本包**未改** `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv`；新文件会让 integration 排序后下标 mod 4 轮转，交 B5 统一重算（并按需登记进 `.github/ci-core-test-set.json`，本包未改该文件）。
