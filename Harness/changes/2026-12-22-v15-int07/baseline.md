# INT-07 · V1.5 跨模块权限、证据与 G1 联验 —— 基线复用表

- **包号**：INT-07（D 线 · 平台与运营 · P0）
- **工作区**：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v15-d`
- **分支**：`feat/v15-int07`
- **基线 SHA**：`00fd8735`（= 本轮开工时的 `main`；**总控文档写的 `58b3d15c` 已过期**，
  本包一切以 `git log` 实际状态为准）
- **归档**：`Harness/changes/2026-12-22-v15-int07/`
- **迁移 head**：`0225`（**唯一** head，`alembic heads` 实测）；本包**零迁移**（零 DDL）
- **测试库**：`qa_metadata_test_v15d`（`localhost:5434`，专用空库，`alembic upgrade head` ⇒ 0225）
- **测试环境变量**：`TEST_DATABASE_URL` / `TEST_NEO4J_URI=bolt://localhost:7688` /
  `MILVUS_TEST_DB_NAME=qa_v15d` / `MILVUS_URI=http://127.0.0.1:19531`（**死端口**，
  本包不需要真实 Milvus；凡依赖 Milvus 的用例本包**未跑**，见 `verification.md`）
- **纪律**：pytest **串行**（`python3 /tmp/qa_pytest_lock.py …`）；真实 PostgreSQL +
  完整 API 链路；**不触碰生产**；**不代签** G1～G5。

## 1. 上游状态核对（开工首日实查 `git log`）

| 上游项 | 编制时状态 | 本包实查状态 | 处理 |
|---|---|---|---|
| #269 · ONT-06 缺口修复（撤权后历史重验） | 总控写「运行中」 | **已合并** `7ef00c4c` | 本包**组合版复核**其历史与缓存面（新增集成用例 6 条） |
| #270 · P1-08 AI 应用管理 | 总控写「未合并」 | **已合并** `081c25c8` | 开放面委托解析据此复核（`open_api_delegation.py`） |
| #277 · 采购三类能力一次判定 | — | **已合并** `6e559c5f` | 采购口径归 B 线；本包只复核其**权限**侧影响 |
| #274 / #275 · 关系有效期列与写入口 | — | **已合并** | C 线所有；本包不触碰 |
| #279 · Milvus 客户端降级 + numpy 标量回归修复 | — | **已合并** `77962359` | 回归面（见 `verification.md` 定向回归） |
| #272 / #273 · 缺口修复线 2 / P1-10 委托授权 | — | **已合并** | INT-05 委托协议的**复用基线** |
| D07 · V1.4 联合矩阵与 G1 | 已有 `Harness/changes/2026-12-17-v14-d07/` | **已合并** `8d7fb658` | 本包在其上**增量更新**（11 项矩阵续表） |
| D08 · 工具停用三层次（FIX-04 V5/V9） | 已有 `Harness/changes/2026-12-17-v14-d08/` | **已合并** `03c40e2a` | 本包**复跑**其判据用例，不另起同名用例 |
| D05 / D06 · 撤权缓存 / 历史归属 | 已有归档 | 已合并 | 复用其夹具与口径 |
| INT-03（A 线）· J04 技术样本 | 等待中 | **未到位** | J04 决策状态**维持未决**（见 `J01-J08.csv`） |
| INT-08（B 线）· 同版三轮 | 等待中 | **未到位** | 本包**不另跑三轮**，引用位留空并登记责任人 |

## 2. 复用表（沿用既有证据，不重写）

| 能力 | 既有证据 | 本包动作 |
|---|---|---|
| J01/J03 同名异 owner 隔离、行列收窄、多步聚合 | `test_p0_09_t01_asset_key_gate.py` / `test_p0_09_v13_d07_scope.py` | **复用 + 复跑**（同版 HEAD） |
| J02/J04 部分撤权 / 仅文档撤权 | `test_p0_09_t02_visible_history.py` / `test_p0_09_v13_d07_doc.py` | **复用 + 复跑** |
| J05/X02 导出生成与交付之间撤权 | `test_p0_09_batch1_recheck.py` / `test_p0_07_v13_d05.py` | **复用 + 复跑**（asset 口径） |
| J06 公共示例 / X01 复制回滚 / X03 再次撤权 | `test_p0_09_t03_public_example.py` / `test_p0_09_v13_d07_scope.py` | **复用 + 复跑** |
| J07 无主/混合/管理员 / J08 旧消息缺依赖 | `test_p0_09_t03_public_example.py` / `test_session_guard_api.py` / `test_p103_dependency_contract.py` | **复用 + 复跑**；J07/J08 决策状态**维持未决** |
| 拒绝层归属（会话级 / 逐条指纹 / 续问面逐条） | `test_v14_d07_layers.py`（3 组变异 M1/M2/M3） | **复用 + 复跑**（本包不重做变异） |
| 撤权后 Agent 运行历史重验（#269） | `test_v14_ont06_cache_revocation.py`（仅 ONT-06 场景） | **补集成缺口**（列表面/轨迹 403/轨迹占位/畸形快照/存量无依赖/admin 豁免）⇒ 新文件 `test_v15_int_07_run_visibility.py` |
| 工具停用三层次（FIX-04 V5/V9） | `test_v14_d08_tool_disable_matrix.py`（含**真实子进程**跨副本层） | **复跑 + 引用**；本包**不另起**同名用例 |
| 后台租约 / 活跃任务不被接管 / 失主拒写（FIX-06 V23/V24） | 编排：`test_agent_orchestration_worker_claim.py`（真实 PG）；研究任务：`research/test_v14_c03_research_task_lease.py` | **复用 + 复跑**；本包**不重复开发** |
| 外部只读与写工具拒绝 | `test_v14_p110_open_api_mcp.py` / `test_v14_p110_delegation.py` / `test_mcp_auth.py` | **复用 + 收敛成一张拒绝码契约表** ⇒ 新文件 `test_v15_int_07_int05_rejection.py` |
| Wiki 写工具审计与操作归属 | 仅 `learning_feedback` / `audit_log` DELETE 面的既有断言 | **补缺口固化** ⇒ 新文件 `test_v15_int_07_wiki_audit.py` |

## 3. 本包**未**触碰的契约（跨线）

| 领域 | 归属 | 本包动作 |
|---|---|---|
| 问答/评测（A 线 INT-03/INT-04） | A | 只消费其 J04 样本（未到位 ⇒ 登记等待） |
| 查询/指标/规则（B 线 INT-01/INT-08） | B | 只引用其 C4 事实与三轮证据（未到位 ⇒ 登记等待） |
| 本体/文档发布（C 线 INT-02） | C | 不触碰本体类/草稿/关系有效期 |
| 各模块权限引擎 | 各模块 owner | **不重复开发**：本包只做**跨模块联验**与**证据固化** |
| 迁移头 | 各包 | 本包**零迁移** ⇒ 不影响唯一 head（0225） |

## 4. CI 基线卫生

本包新增 **3 个** `integration/test_*.py` 文件：

1. `test_v15_int_07_run_visibility.py`
2. `test_v15_int_07_wiki_audit.py`
3. `test_v15_int_07_int05_rejection.py`

⇒ 按「排序后下标 mod 4」分片规则，**其后文件归属轮转一位** ⇒ **需重算 CI 基线**。
**本包不改 `baseline.csv`**（纪律：交 B 线 INT-08 统一核对）。
文件清单见 `tasks.md` §4。
