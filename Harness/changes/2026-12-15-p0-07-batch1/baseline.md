# P0-07 权限撤销与缓存 — V1.2 批次基线

## 提交与环境

| 项 | 值 |
|---|---|
| 任务书 | `docs/1211/1214/QA_Batch1_9_Harness_V1.2/04_P0-07_权限撤销与缓存_Harness_V1.2.md` |
| 计划审查基线 | `d4dfb459` |
| 开发起点 HEAD | `6edf8468`（origin/main） |
| 工作分支 | `feat/p0-07-revocation`（自 origin/main 拉出；未 push） |
| 工作区既有改动 | 仅未跟踪 `docs/1211/1214/`、`docs/参考1214.docx`；本包未触碰 |

环境别名：

| 别名 | 值 |
|---|---|
| PG 共享测试库 | `localhost:5433 / qa_metadata_test`（head `0212`） |
| Neo4j 测试实例 | `bolt://localhost:7688` |
| Milvus | `qa_test`（本包未写入） |

## 已有实现（先跑特征测试，复用不重写）

P0-07 phase-a 已落地（归档 `Harness/changes/2026-12-12-p007-phase-a/`）：

| 能力 | 位置 |
|---|---|
| 统一策略版本（单调递增 / 权威读 / 事务内 pg_notify） | `app/services/policy_version_service.py`、迁移 0207 |
| LISTEN + 1s 周期核对 + 缓存失效注册 | `app/services/permission_cache_monitor.py` |
| 表级授权版本绑定缓存（2s TTL，不健康走权威） | `app/services/data_permission_service.py` |
| 敏感交付复核 / 两段式交付台账 | `app/services/sensitive_access_gate.py` |
| 待到货同日结果缓存 | `app/services/pending_delivery_query.py` |
| 跨进程 worker 与 13 条验收（含 30 样本延迟量化） | `test_p0_07_acceptance.py`、`p007_worker.py` |

phase-a 结论：**DONE_WITH_CONCERNS**（T01–T08 / C01–C06 实测通过；两项边界待复核）。

## 本批实测基线（改动前）

```bash
cd backend
export TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test
export TEST_NEO4J_URI=bolt://localhost:7688 NEO4J_USER=neo4j NEO4J_PASSWORD=... MILVUS_TEST_DB_NAME=qa_test

# 任务书 §5 起始回归（2 套件）
uv run pytest -q -p no:randomly app/tests/integration/test_table_acl_end_to_end.py app/tests/integration/test_p0_08_c05.py
→ 16 passed in 23.27s (exit 0)

# P0-07 既有验收（13 条；含每组 30 样本跨进程延迟）
uv run pytest -q -p no:randomly app/tests/integration/test_p0_07_acceptance.py
→ 13 passed in 71.24s (exit 0)
```

## 本批发现与 RED（X02）

按 V1.2 §4 X02（同日采购筛选不变但身份改变 ⇒ 无跨用户缓存复用）静态核查并复现：

- `pending_delivery_query._pendingCacheKey` 的 key 只含
  `ds + policyVersion + 过滤参数 + limit + day + binding`，**不含身份**；
  两个用户同数据源、同权限版本、同日同筛选会命中同一份结果缓存，
  而行谓词（`source=SELF`）/主体授权集可能不同 ⇒ 跨用户数据泄露。
- RED：临时还原 `pending_delivery_query.py`（去掉 identity 段）后运行新增用例
  `test_x02_same_filter_different_identity_never_reuses_cache`：
  `AssertionError: 身份变化后不得复用上一用户的结果缓存 (assert 3 > 3)`；
  修复后通过（`git stash pop` 已恢复，未进入任何提交）。
- X01（授权读取中途撤权后旧响应晚到）复测：现有版本绑定实现已通过（新用例锁住该性质）。

其余 V1.2 项（T01–T08/C01–C06）复用 phase-a 证据并对最终代码复跑（见 `verification.md`）。
