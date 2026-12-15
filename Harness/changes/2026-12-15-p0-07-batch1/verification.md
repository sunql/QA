# P0-07 V1.2 验证记录

环境别名：PG `localhost:5433/qa_metadata_test`（head 0212）+ Neo4j `bolt://localhost:7688`
+ Milvus `qa_test`；pytest 串行执行（同库无并发）。

```bash
cd backend
BASE=$(grep -E '^DATABASE_URL=' .env | head -1 | cut -d= -f2-)
export TEST_DATABASE_URL="${BASE%/qa_metadata}/qa_metadata_test"
export TEST_NEO4J_URI="bolt://localhost:7688" NEO4J_USER=neo4j \
  NEO4J_PASSWORD=$(grep -E '^NEO4J_PASSWORD=' .env | head -1 | cut -d= -f2-) \
  MILVUS_TEST_DB_NAME=qa_test
```

## 1. 基线与 RED

| 阶段 | 命令 / 节点 | 结果 | 退出码 |
|---|---|---|---|
| 基线（任务书起始回归） | `uv run pytest -q -p no:randomly test_table_acl_end_to_end.py test_p0_08_c05.py` | **16 passed in 23.27s** | 0 |
| RED（X02，还原旧 key） | `test_p0_07_acceptance.py -k x02`（临时移除 identity 段） | **1 failed**：`assert 3 > 3`（身份变化仍命中缓存） | 1 |
| 修复后 | 同上（含 X01/X02） | **2 passed** | 0 |

## 2. 最终套件结果

```bash
uv run pytest -q -p no:randomly \
  app/tests/integration/test_p0_07_acceptance.py \
  app/tests/unit/test_agent_tools_procurement.py \
  app/tests/unit/test_pending_delivery_contract.py
→ 64 passed in 101.12s (exit 0)   # 验收 13 条 + 单测 51 条
```

```bash
uv run pytest -q -p no:randomly \
  app/tests/integration/test_table_acl_end_to_end.py \
  app/tests/integration/test_p0_08_c05.py \
  app/tests/unit/test_agent_tools_procurement.py \
  app/tests/unit/test_pending_delivery_contract.py
→ 67 passed in 54.37s (exit 0)
```

```bash
uv run pytest -q -p no:randomly app/tests/integration/test_pending_delivery_summary_api.py
→ 15 passed in 20.76s (exit 0)
```

### 2.1 最小验收矩阵

| 编号 | 用例节点 | 实测 | 说明 |
|---|---|---|---|
| C01 A 事务回滚 | `test_c01_rollback_does_not_advance_version` | PASS | 版本不变；B 仍按原有效权限服务 |
| C02 A 提交、B 正常监听 | `test_c02_t06_normal_propagation_under_5s` | PASS | 30/30 ≤ 5000ms（max 320.52ms） |
| C03 B 丢通知 | `test_c03_t06_lost_notification_under_5s`、`test_t06_reconnect_under_5s` | PASS | 30/30 ≤ 5000ms（max 1037.60ms / 402.96ms） |
| C04 B 收到旧序号 | `test_c04_stale_notification_never_regresses` | PASS | 版本不回退、授权不丢失 |
| C05 权威库不可用 | `test_c05_authority_unavailable_denies_sensitive` | PASS | 敏感复核抛 `TableAclUnavailable`（503），不使用过期允许 |
| C06 已生成未领取导出 | `test_c06_export_download_fails_after_revocation` | PASS | 撤权后再导出 403；artifact claim 拒绝 |
| X01 授权读取中途撤权旧响应晚到 | `test_x01_stale_read_result_never_becomes_usable_after_revocation`（新增） | PASS | 旧结果即使晚到写入，版本变化后不被命中；重载为拒绝 |
| X02 同日同筛选身份改变 | `test_x02_same_filter_different_identity_never_reuses_cache`（新增） | PASS | 身份变化 ⇒ cache miss；同身份次日仍可命中（同参数重复请求命中） |

### 2.2 T06 传播延迟（每组 30 样本；逐样本见 `propagation.csv`）

| 场景 | 样本 | 超时 | 错误 | max | P95 | mean |
|---|---:|---:|---:|---:|---:|---:|
| normal（LISTEN 在线） | 30 | 0 | 0 | 320.52 ms | 320.23 ms | 315.16 ms |
| lost_notification（无 LISTEN） | 30 | 0 | 0 | 1037.60 ms | 1034.29 ms | 976.84 ms |
| reconnect（撤权前断 LISTEN） | 30 | 0 | 0 | 402.96 ms | 337.83 ms | 331.86 ms |

判据：普通传播每次 ≤ 5000ms；A/B 为不同 PID（`a_pid`/`b_pid`）共享同一权威 PG；
错误拒绝不计成功传播；本次无超时/无缺样本。证据：`propagation.csv`（90 行）、
`evidence/propagation-summary.json`。

## 3. 覆盖率与检查

| 检查 | 结果 |
|---|---|
| 定向覆盖率（`test_agent_tools_procurement.py` + `test_pending_delivery_contract.py`，`--cov=app.services.pending_delivery_query --cov-fail-under=0`） | 51 passed；`pending_delivery_query.py` **96%**（249 语句，miss 9）；`permission_cache_monitor` 不在该子集 import（由验收套件覆盖） |
| `git diff --check` | exit 0 |

## 4. 未执行 / 待核

| 项 | 原因 | 关联 |
|---|---|---|
| 生产观测（监听健康率、真实延迟） | 本包仅同机双进程 + 隔离测试库测量 | T06/T08 |
| 会话 PDF 生成窗口内撤权（P0-09 J05/X02/X03） | 导出实现属 P0-09；本包已提供 `p007_barrier_fixture.py` 夹具与 C06 锚点 | T05 交接 |
| CI 全量分片 / 覆盖率门禁 | 本包未 push；合并后由 CI 跑 | — |
