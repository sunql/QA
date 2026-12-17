# D05 · P0-07 跨进程撤权与缓存恢复 —— 验证记录（verification）

环境别名：PG `localhost:5433/qa_metadata_test_v13d05`（Alembic head，主线既有）
＋ Neo4j `bolt://localhost:7688` ＋ Milvus `qa_v13d05`（本包**未**写向量）；
pytest **全程串行**（`python3 /tmp/qa_pytest_lock.py`）。

环境变量（`/tmp/qa_d05_env.sh`）：

```bash
export QAD05_ROOT=.../qa-system/.worktrees/v13-d05
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_v13d05"
export DATABASE_URL="$TEST_DATABASE_URL"
export TEST_NEO4J_URI="bolt://localhost:7688" NEO4J_USER=neo4j NEO4J_PASSWORD=***
export MILVUS_DB_NAME=qa_v13d05 MILVUS_TEST_DB_NAME=qa_v13d05
export SECRET_KEY="p007-d05-test-secret-key-not-for-production" APP_ENV=test RATE_LIMIT_ENABLED=false
```

## 1. 基线（改动前，本轮实测）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `pytest -q -p no:randomly app/tests/integration/test_table_acl_end_to_end.py app/tests/integration/test_p0_08_c05.py` | **16 passed in 39.53s** | 0 |
| `pytest -q -p no:randomly app/tests/integration/test_p0_07_acceptance.py` | **13 passed in 75.86s** | 0 |

⇒ 判定逻辑本身在 V1.3 基线上全绿；本包补的是**窗口内撤权**与**跨进程可对账**的取证。

## 2. RED → GREEN（唯一生产改动：拒绝日志 G03）

| 阶段 | 命令 | 结果 | 退出码 |
|---|---|---|---|
| RED | `pytest -q -p no:randomly app/tests/integration/test_p0_07_v13_d05.py -k "d05_03b or d05_03c or d05_03e"` | **2 failed, 1 passed** —— 失败点均为 `assert "SENSITIVE_ACCESS_DENIED" in caplog.text`（`caplog.text` 为空 ⇒ 敏感交付被拒**无留痕**）；同一批里「抛 `TableAccessDenied`」「交付物未标记已领取」等**行为**断言已通过 | 1 |
| GREEN（补日志后） | 同上 | **3 passed in 4.73s** | 0 |

最小修改：`app/services/sensitive_access_gate.py` 新增 `_logDenied()`，
在 legacy / asset 两个口径的拒绝分支各留一条
`event=SENSITIVE_ACCESS_DENIED ds=… user=… tables=…`（**只加日志，不改判定**）。

## 3. 本轮取证（V13-01 / V13-02）

### 3.1 V13-01　回滚不产生无效撤权；已提交撤权后的敏感交付为 0

| 交付点 | 撤权后行为 | 交付计数 | 自动化节点 |
|---|---|---|---|
| 查询执行 | `TableAccessDenied`（403），SQL 未落业务库 | **0** 次放行 | `test_d05_03a_query_barrier_revocation_blocks_execution` |
| 流式分段（第二段） | `TableAccessDenied` | **0** 次放行（第一段在撤权前，正常） | `test_d05_03b_stream_segment_barrier_revocation_blocks_next_segment` |
| 证据下载（交付物领取） | 领取抛 `TableAccessDenied`，且 `consumed` 仍为 `False` | **0** | `test_d05_03c_evidence_download_barrier_revocation_blocks_claim` |
| 导出交付（生成后 → 交付前） | HTTP **403** `TABLE_ACCESS_DENIED`，响应体**不含** `%PDF` | **0 字节** | `test_d05_03d_export_in_window_revocation_blocks_byte_delivery` |
| Agent / 多步每一步 | 步骤 `status=error`，内容含 `TableAccessDenied` | **0** | `test_d05_03e_agent_step_barrier_revocation_blocks_tool_call` |
| 事务回滚 | 版本不变、B 仍按原有效权限服务（`rolled["version"] == granted["version"]`） | — | `test_d05_01_…` 第 ⑤ 段 |

阳性对照（防假绿）：`03a` / `03e` 在布防前先跑一次**应当成功**的查询 / 步骤并断言成功，
排除「本来就没授权所以被拒」这种伪通过。

### 3.2 V13-02　同问不同身份不串缓存；监听恢复不复活旧权限

| 断言 | 实测 |
|---|---|
| 身份维度隔离（X02，V1.2 已合 main，本轮回归复验） | PASS —— 身份变化 ⇒ 结果缓存 miss，同身份重复请求命中 |
| 旧值慢读回填 | 旧许可**确实**回填进 `DataPermissionService._cache`，且 `policyVersion` **小于**撤权后版本 ⇒ 挂在旧版本下 |
| 回填后不得复活 | 后续读取按新版本 cache miss ⇒ 重读权威 ⇒ 拒绝（`_TABLE` 不在授权集） |
| 乱序（旧序号）通知 | 经真实 PG `NOTIFY` 注入旧版本 ⇒ `monitor.currentVersion()` **不变**（不回退、不覆盖新值） |
| 监听恢复 | 重连（先订阅再同步）后版本推进到权威值；撤权后仍拒绝 ⇒ **不复活旧权限** |
| 无缓存恢复 | 丢弃监听器单例 ⇒ 每次读权威 ⇒ 撤权立即生效（无 5s/60s 宽限） |
| 权威源不可用 | 敏感复核抛 `TableAclUnavailable`（503）⇒ 不使用过期允许值 |

### 3.3 自查到的**假绿**（已修，记录在案）

首轮全量跑时 `pytest` 给出 `RuntimeWarning: coroutine '_grant' was never awaited`：
`03a` / `03e` 误用了 `test_table_acl_end_to_end` 的**同步** `_grant` 写法，
实际调用的是 `test_p0_07_acceptance` 的**异步** `_grant` ⇒ 授权**根本没写进库**，
用例却因「本来就没授权」而通过（假绿）。
修复：两处补 `await`，并给 `03a` / `03e` 加**阳性对照**（撤权前必须查得到数据）。
修复后两例仍 PASS，且拒绝原因确定为「窗口内撤权」。

## 4. D05.04 传播时延（阈值复用 ≤ 5000ms）

```bash
P007_TIMELINE_OUT=/tmp/d05_timeline_final.csv \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p0_07_v13_d05.py \
  app/tests/integration/test_p0_07_v13_d05_timeline.py
→ 9 passed in 65.39s     # exit 0
```

| 场景 | 样本 | 超时 | 错误 | min | max | P95 | mean | 异常(>5000ms) | A/B PID |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| v13_normal（LISTEN 在线） | 30 | 0 | 0 | 312.16 ms | **341.08 ms** | 319.62 ms | 317.40 ms | 0 | 93079 / 93080 |
| v13_lost_notification（无 LISTEN，1s 巡检） | 30 | 0 | 0 | 921.03 ms | **1028.25 ms** | 1027.48 ms | 978.80 ms | 0 | 93097 / 93099 |
| v13_reconnect（撤权前断 LISTEN） | 30 | 0 | 0 | 311.61 ms | **350.93 ms** | 336.68 ms | 329.68 ms | 0 | 93151 / 93152 |

- 计时口径：起点 = A 撤权事务**提交回执**的单调时钟；终点 = B 连续 3 次稳定拒绝
  （错误拒绝不计成功传播）；A/B 为**不同 PID** 的子进程，共享同一权威 PG。
- 逐样本证据：`timeline.csv`（90 行，含 `requestId`）；汇总：`evidence/propagation-summary.json`。
- **生产观测 = unknown**（本包未部署生产；上表仅为同机双进程隔离库测量）。

## 4.1 采样器的鲁棒性修正（实测发现的**异常**）

首轮全量跑时 `test_d05_04` 出现过 **1 次** `samplesMeasured = 29/30`
（v13_lost_notification 场景）。定位：**预热步**（B 进程清缓存后重读授权）
偶发读到上一轮的旧状态 ⇒ 被记为「预热未命中允许」，该样本作废。

处置：预热是**前置条件**（不是被测量的量），给 `_runLatencyGroup` 的预热步加了
**最多 3 次、间隔 200ms 的重试**；被测量的时延口径（提交回执 → 首次稳定拒绝）
**一字未改**，超时仍计为异常（不吞）。
修正后连续 3 轮（2 轮单跑 + 1 轮全量）均 30/30、0 超时、0 异常。

> 这条修正同时惠及既有 `test_c02` / `test_c03` / `test_t06`（预热更稳，
> 阈值判定不变）。

## 4.2 文件拆分（仓库文件规模上限 ≤800 行）

`test_p0_07_v13_d05.py` 首版 818 行 ⇒ 拆为三个文件：

| 文件 | 内容 | 行数 |
|---|---|---|
| `backend/app/tests/integration/p007_d05_support.py` | 共享支持：`_Gate` 屏障 / `_revokeRole` 独立连接撤权 / `_awaitTableState` / autouse 夹具 | 约 190 |
| `backend/app/tests/integration/test_p0_07_v13_d05.py` | D05.01 / D05.02 / D05.03a–e | 约 600 |
| `backend/app/tests/integration/test_p0_07_v13_d05_timeline.py` | D05.04 / D05.05 | 约 120 |

三个文件 `ruff check` **All checks passed**（`I/F/E/UP/B/SIM` 全规则）。

## 4.3 迁移号

本包**未新增迁移** ⇒ 主控保留给 D05 的 **0219 未被占用**（留给后续真正需要迁移的
D05 变更）。现有 `permission_policy_version` 表来自主线迁移 0207，未改动。

## 5. 最终套件与回归

```bash
# D05 专项（9 条）
pytest -q -p no:randomly \
  app/tests/integration/test_p0_07_v13_d05.py \
  app/tests/integration/test_p0_07_v13_d05_timeline.py
→ 9 passed in 65.39s        # exit 0
```

```bash
# 回归：D05（9）+ P0-07 既有 13 + 表权限端到端 + P0-08 C05 + P0-09 复核 + 导出 API
pytest -q -p no:randomly \
  app/tests/integration/test_p0_07_v13_d05.py \
  app/tests/integration/test_p0_07_v13_d05_timeline.py \
  app/tests/integration/test_p0_07_acceptance.py \
  app/tests/integration/test_table_acl_end_to_end.py \
  app/tests/integration/test_p0_08_c05.py \
  app/tests/integration/test_p0_09_batch1_recheck.py \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/integration/test_export_pdf_api.py
→ 63 passed in 178.39s       # exit 0
```

```bash
# 相关单测（权限 / 路由策略 / 采购工具 / 待到货契约）
pytest -q -p no:randomly \
  app/tests/unit/test_data_permission_service.py \
  app/tests/unit/test_permission_service.py \
  app/tests/unit/test_agent_tools_procurement.py \
  app/tests/unit/test_pending_delivery_contract.py \
  app/tests/unit/test_policy_decision_recorder.py
→ 76 passed in 41.61s        # exit 0
```

| 检查 | 结果 |
|---|---|
| `git diff --check` | exit 0 |
| 迁移 | 本包**未新增**（不占 0219 编号） |
| 覆盖率 | 本包只改测试 + 加一条日志分支；`sensitive_access_gate` 的新分支由 `03b`/`03c` 覆盖（RED→GREEN 已证）。**未**单独跑覆盖率门禁（本包为补差包，仓库 80% 门槛由 CI 全量门禁执行） |

## 6. 未执行 / 待验

| 项 | 原因 | 复跑命令 |
|---|---|---|
| 生产传播时延 / 监听健康率 | 未部署生产 ⇒ **unknown**（不写 0） | 生产预发按 `cache-recovery.md` §4 采集 |
| 多副本 / 多容器下的失效传播 | 本机单实例 | 同上 |
| D07 的 PDF 跨线联验 | 归 D07 | `cache-recovery.md` §5 |
