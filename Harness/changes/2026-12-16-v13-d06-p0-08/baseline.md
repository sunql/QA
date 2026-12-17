# D06 · P0-08 —— 起跑基线

2026-12-16 ｜ 包号 **D06 · P0-08（历史归属与治理读取）** ｜ 任务书 `docs/1211/1214/QA_Harness_Special_Batch3_V1.3/D_本体与模型权限/D06_P0-08_历史归属与治理读取_Harness_V1.3.md`
基线 SHA `993e7718`（origin/main）｜ 分支 `feat/v13-d06-p0-08` ｜ 工作区 `.worktrees/v13-d06`

## 1. 环境与隔离

| 项 | 值 |
|---|---|
| 测试库 | `qa_metadata_test_v13d06`（PG localhost:5433，一次性可销毁；`DATABASE_URL` 与 `TEST_DATABASE_URL` 同库） |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v13d06`（共享实例，独立库名；未 drop `default` 任何集合） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688`（未碰 7687） |
| Oracle | 业务源**只读、未连接**（`forbidRealOracleConnections` 会话级守卫在位） |
| pytest 互斥 | `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest …`（fcntl 排他锁，同机串行） |
| 未做 | 未部署生产、未切流量、未外发业务内容、未代签验收、未 push |

## 2. 复用的既有实现（未重做）

| 能力 | 落点 | 复用依据 |
|---|---|---|
| 归属事实解析 + 原子认领 | `backend/app/services/session_ownership_service.py` | 登记表 ∪ `session_message.user_id` 并集；`claimSessionOwnership` 独立短会话 + `ON CONFLICT DO NOTHING` |
| 归属守卫（6 端点共用） | `backend/app/api/v1/session_guard.py` | `assertSessionOwnership`；admin 分支写 `SESSION_ACCESS` 审计；公共副本只读 |
| 混合归属预览过滤 | `backend/app/services/session_history_service.py::_buildLastMessageContentMap` / `_hiddenLastAnswerSessions` + `token_usage_service.listSessions` | PR #204（V1.2）已合 main：非 admin 在 `max(id)` 子查询内按 owner 过滤 |
| 逐条可见性求值 | `backend/app/services/history_visibility.py::HistoryVisibility` | `/messages`、PDF 导出、fork 复制共用同一求值器 |
| 个人副本（fork） | `backend/app/services/session_fork_service.py` | 逐条过滤 + 复制与归属登记同事务 |
| 失权二次授权 | `backend/app/services/session_access_revalidation.py` / `sensitive_access_gate.py` | 撤权后读 / 续问 / 导出 / 证据按**当前**权限复核 |
| 回填 / 回退工具 | `backend/app/services/session_ownership_backfill_service.py` + `backend/scripts/session_ownership_backfill.py` | dry-run 只读；apply/rollback 写护栏（只允许 `qa_metadata_test*`） |
| 既有验收套件 | `test_session_guard_api.py`(25) · `test_p0_08_acceptance.py`(21) · `test_p0_08_c05.py`(7) · `test_p0_09_t03_public_example.py` | 见 §3 |

## 3. 起跑基线（缺陷确认前的干净基线）

命令（`backend/` 下）：

```bash
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_v13d06" \
TEST_NEO4J_URI="bolt://localhost:7688" MILVUS_TEST_DB_NAME="qa_v13d06" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -vv -p no:randomly \
  app/tests/integration/test_session_guard_api.py \
  app/tests/integration/test_p0_08_c05.py \
  app/tests/integration/test_p0_08_acceptance.py
```

- `--collect-only`：**53 collected**，退出码 0
- 全跑：**53 passed in 80.87s**，退出码 0（基线全绿 ⇒ 本包发现的任何红都是本包引入或本包暴露的缺陷）

## 4. 缺口登记（任务书 §3 逐项起跑时的判断）

| 编号 | 缺口 | 登记 |
|---|---|---|
| G1 | 任务书要求「列表 / 分页 / 详情 / 复制 / 续问 / 导出」六操作**可见集合一致**的矩阵；既有套件按端点分散覆盖，**无一份逐格矩阵**，且**管理员写路径**未被任何用例覆盖 | **需修改**（实测见 `verification.md` §2 缺陷 D1） |
| G2 | T05「治理授权与普通管理员分开」**未决**（仓库 RBAC 只有 `admin`；`createPublicExample` 无生产 HTTP 入口） | **外部待验**（需业务决策；本包**不新增角色**） |
| G3 | 「历史依赖未知」的正文读取口径（缺执行时指纹 ⇒ `policy_status=unknown`，不默认有权）已实现，但**无逐条矩阵** | **仅补测** |
| G4 | 审计 fail-closed 只覆盖「管理员读**无主**会话」；「管理员读**有主**会话 + 审计写失败」的口径未登记 | **仅补测**（口径确认，非缺陷） |
| G5 | 回填 / 回退演练证据在 `2026-12-15-p0-08-batch1`（旧隔离库 `qa_metadata_test_p008b1`）；本包需在本线隔离副本**只读盘点**并复用既有演练 | **仅补测**（复用，不重做流程） |

## 5. 既有红 / 环境噪声

- 本包起跑基线**零红**；不涉及既有红的对账（见 `verification.md` §4 回归面）。
