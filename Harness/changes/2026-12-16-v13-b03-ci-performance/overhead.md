# B03 · CI 性能专项 —— 采集开销实测（目标 ≤ 3%）

包号 **B03**｜ 代码提交 `ed4d25cf`｜ 原始日志 `evidence/overhead-measurement.log`

## 1. 测量方法（写清，避免「拍脑袋说没开销」）

**两种口径同时给**（单给一种会低估或高估）：

1. **进程内自报**（`session.json.collection_overhead_seconds` / `collection_overhead_share`）：
   插件与计时层把**自身写盘耗时**逐次累计（`time.monotonic()`），会话结束写进汇总。
   ⚠️ **只算写盘** ⇒ **低估**（不含钩子分发、contextvar 读写、SDK 包装的函数调用开销）。
2. **墙钟对照**（端到端）：同一台机器、同一命令、**交替**跑「开采集 / 不开采集」各 5 轮，
   取 pytest 自己报告的 `passed in Xs` 的**中位数**相减。
   ⚠️ 包含解释器启动 ⇒ **高估**（但对两组一样 ⇒ 差值仍可比）。

**被测对象**：`app/tests/integration/test_graph_relations_integration.py`（7 个用例，
真实 PostgreSQL + 真实 Neo4j；单轮 ~6.4 s）。

## 2. 实测数据（本机 macOS，PostgreSQL 5433 / Neo4j 7688 / Milvus qa_v13perf）

| 轮 | 开采集（pytest 自报） | 进程内开销占比 | 不开采集（pytest 自报） |
|---:|---:|---:|---:|
| 1 | 6.42 s | 1.67 % | 6.35 s |
| 2 | 6.51 s | 1.89 % | 6.31 s |
| 3 | 6.39 s | 1.82 % | 6.36 s |
| 4 | 6.48 s | 1.58 % | 6.37 s |
| 5 | 6.48 s | 1.78 % | 6.66 s |
| **中位数** | **6.48 s** | **1.78 %** | **6.36 s** |

**墙钟开销** = (6.48 − 6.36) / 6.36 = **1.89 %**
**进程内自报开销**（中位数）= **1.78 %**

⇒ **达标（目标 ≤ 3 %）**。两个口径都低于 3 %，且方向一致（墙钟略高，符合预期）。

## 3. 成本结构（哪里来的）

| 成本项 | 量级 | 说明 |
|---|---|---|
| 阶段行写盘 | 每用例 3 行（setup/call/teardown） | 一行几百字节 |
| 操作行写盘 | 每次 SDK 调用 1 行（本样本 698 行 / 7 用例） | 主体成本；与「SDK 调用次数」成正比 |
| 夹具行写盘 | 每个非 function 作用域夹具 1 行 | 极少 |
| 钩子分发 / contextvar | 每用例数次 | 微秒级 |

## 4. 结论与限制

- ✅ 在本机样本上，开销 **1.78 %~1.89 %**，**≤ 3 % 目标达成**。
- ⚠️ **样本限制**：单文件 7 用例、单轮 ~6.4 s，**不是** CI 集成 job 的真实规模
  （CI 单片约 80 个文件 / 40~60 分钟）。按「每操作行写盘」的固定成本推算，
  CI 上的**占比会显著低于**本机样本（分母大得多）⇒ 结论方向可靠。
- ⚠️ **CI 端实测未做**（无远程执行权限）⇒ 复跑命令：

  ```bash
  # 在 CI 上取两次同 SHA 的集成 run，对比 job 的 "Run integration shard" 步骤时长
  gh run view <RUN_ID> --json jobs -q '.jobs[] | select(.name|test("integration shard")) | {name, startedAt, completedAt}'
  # 再用本包产物里的 collection_overhead_share 直接读占比（session.json）
  ```
- ⛔ **不**据此放宽或收紧任何限额（任务书红线 1）。
