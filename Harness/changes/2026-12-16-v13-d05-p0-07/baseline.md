# D05 · P0-07 跨进程撤权与缓存恢复 —— 起始基线（baseline）

> 包号：D05 · P0-07　｜　分支：`feat/v13-d05-p0-07`　｜　基线 commit：`5d3df87b`（origin/main）
> 本包代码提交：`3ec506b0` + 见 `summary.md`（未 push；合并由负责人执行）
> 日期：2026-12-17　｜　责任边界：**缓存与屏障测试**（权限规则归 D01；PDF 联验归 D07；会话归属归 D06）

---

## 1. 环境别名与数据版本

| 项 | 值 |
|---|---|
| 工作区 | `.../qa-system/.worktrees/v13-d05` |
| 分支 | `feat/v13-d05-p0-07`（基于 `origin/main` = `5d3df87b`） |
| 测试库 | `qa_metadata_test_v13d05`（`postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_v13d05`） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688`（**不**碰 7687） |
| Milvus | `MILVUS_DB_NAME=qa_v13d05`（共享 Milvus；本包**未**写入向量，**不** drop `default` 库集合） |
| 迁移 head | 本包**未新增迁移**（沿用主线 head；`permission_policy_version` = 0207 已在主线） |
| 数据版本 | `alembic upgrade head` 由 `_ensureSchema()` 在集成夹具里自动执行 |
| 串行约束 | 所有 pytest 经 `python3 /tmp/qa_pytest_lock.py`（fcntl 排他锁），全程未并发 |
| 业务源 | Oracle 业务源只读；本包**未**连接业务库、未外发业务内容、未部署生产 |

⚠️ 本 worktree 没有 `backend/.env`：数据库口令从主检出 `backend/.env` 的
`DATABASE_URL` 抄取、库名换成本包的 `qa_metadata_test_v13d05`；
`SECRET_KEY` 由测试夹具覆盖为临时值（**不**读也不改真实密钥）。

环境变量固化在 `/tmp/qa_d05_env.sh`（含 `TEST_DATABASE_URL` / `DATABASE_URL` /
`TEST_NEO4J_URI` / `MILVUS_DB_NAME` / `SECRET_KEY`）。

## 2. 前序成果（直接复用，未重复实现）

| 来源 | 复用的东西 |
|---|---|
| `Harness/changes/2026-12-12-p007-phase-a/`（P0-07 phase-a） | 统一策略版本（`policy_version_service`，迁移 0207）、LISTEN + 1s 周期核对（`permission_cache_monitor`）、表级授权 2s 版本绑定缓存（`data_permission_service`）、敏感交付复核与两段式交付台账（`sensitive_access_gate`）、跨进程 worker（`p007_worker.py`）与 13 条验收 |
| `Harness/changes/2026-12-15-p0-07-batch1/`（P0-07 V1.2 批次） | 业务结果缓存的**身份指纹**（`pending_delivery_query._cacheIdentity`）、默认失效回调连带清结果缓存、X01/X02 用例、`p007_barrier_fixture.py`（交 P0-09 的撤权屏障夹具） |
| `Harness/changes/2026-12-16-v13-d06-p0-08/`（**未合并**，只读） | 治理读取收紧为管理员只读（D06 侧结论，本包不依赖） |
| `Harness/changes/2026-12-16-v13-d04-p1-07/`（D04，已合 main） | 模型路由许可交集（本包不依赖，仅避免同批冲突） |
| P0-09（PR #203/#204一带，已在 main） | `export_delivery_recheck.recheckExportDelivery`（**交付前**再核一次依赖资产）——本包 D05.03d 的复核点即此实现 |

## 3. 起始状态：实测到的缺口登记

> 全部来自**本包自己的取证**（读码 + 跑基线），不是引用旧文档。

### G01 —— 跨进程动作**没有请求编号** ⇒ 事后无法逐条对账

`p007_worker.py` 的协议只回 `pid` / `mono` / `version`；A（写进程）与 B（监听进程）
的每一次动作**无法关联**到同一次撤权事务。任务书 D05.01 明确要求「绑定时钟和请求编号」。
⇒ 本包给 worker 协议加 `requestId` 回显（向后兼容：不传即 `null`）。

### G02 —— 传播时延证据**不能落盘** ⇒ 无法交 D07 逐样本复核

V1.2 的 `propagation.csv` 是上一轮的产物；本轮若要交 `timeline.csv`，现有采样器
只把证据 `print` 到 stdout，没有落盘通道。
⇒ 本包给 `_runLatencyGroup` 加 `P007_TIMELINE_OUT` 落盘开关（不设环境变量即无副作用）。

### G03 —— 敏感交付被拒**不留痕**（唯一需要改生产代码的缺陷）

`assertSensitiveAccessCurrent` 在 legacy 口径下拒绝时**直接抛异常、不打日志**；
资产口径只有一条无事件名的 warning。任务书 D05.03 要求「检查后续交付**及日志**」——
没有日志 ⇒ 这条验收不可判定。
⇒ RED 用例先落地（断言 `event=SENSITIVE_ACCESS_DENIED` 出现 → 失败），
再最小修改补一条结构化拒绝日志（只加日志，不改判定逻辑）。

### G04 —— 「旧值慢读回填」此前**没有物理证据**

V1.2 的 X01 只断言「后续读取不返回旧许可」，没有断言「旧值**确实被写回了缓存**、
且挂在**旧版本**下」。不落到物理层，就无法证明「旧值不能重新成为有效决定」是因为
**版本绑定**生效，而不是因为别的巧合。
⇒ 本包 D05.02 直接检查 `DataPermissionService._cache` 里的条目与其 `policyVersion`。

### G05 —— 交付屏障此前**没有真正"停住"流程**

既有 `test_t05_t07_long_task_barriers_stop_after_revocation` 是**顺序**调用四道闸
（撤权在前、复核在后），并没有把流程停在「复核之前」再注入撤权 ⇒ 无法覆盖
「生成后、交付前撤权」这个真正的窗口。
⇒ 本包引入 `_Gate` 屏障（arm/release），在复核入口**停住**，窗口内提交撤权再放行。

## 4. 起始基线实测（改动前，本包自己的运行）

```bash
cd backend
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_table_acl_end_to_end.py \
  app/tests/integration/test_p0_08_c05.py
→ 16 passed in 39.53s        # exit 0
```

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p0_07_acceptance.py
→ 13 passed in 75.86s        # exit 0
```

⇒ 既有 P0-07 能力在 V1.3 基线上**全绿**；本包的工作是**补齐窗口内撤权与
跨进程可对账的取证**，不是修复失效的判定逻辑（唯一生产改动是 G03 的日志）。
