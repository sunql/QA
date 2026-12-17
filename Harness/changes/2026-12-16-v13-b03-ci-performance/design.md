# B03 · CI 性能专项 —— design.md（采集口径设计）

## 1. 数据流

```
CI（backend-integration job，4 分片）
  ├─ Start isolated Milvus      ─┐
  ├─ Start object storage       ─┤ 单调时钟 (/proc/uptime) ─→ $RUNNER_TEMP/qa-perf/step-times.tsv
  ├─ Install dependencies       ─┤
  ├─ Migrate test database      ─┘
  └─ Run integration shard
       ├─ 生成清单（NUL）→ 分片切分（**算法未改**）
       ├─ mkdir -p $RUNNER_TEMP/qa-perf/<sha>/<run>/<attempt>/<shard>
       │    ├─ files.txt（人读）/ files.nul（机读）
       │    ├─ phases.jsonl   ← pytest 插件 ci_phase_times
       │    ├─ operations.jsonl← 计时层 qa_perf_ops
       │    └─ session.json   ← 会话汇总（总耗时/收集耗时/退出码/版本/采集开销）
       └─ uv run pytest <files> -q -p no:randomly -p ci_phase_times --durations=50 --durations-min=1
  └─ Upload integration perf artifacts（if: always()，14 天）
                    │
                    ▼
        scripts/ci/summarize_integration.py --out <报告目录> <产物根目录>
                    │
                    ├─ file-times.csv   （轮/分片/文件 × setup/call/teardown 聚合）
                    ├─ slow-tests.csv   （用例自身耗时排行）
                    ├─ shards.csv       （轮/分片 汇总 + 偏斜 + 归因/未归因）
                    └─ findings.md      （结论 + 数据完整性 + 问题清单）
```

## 2. 关键口径（**改这些等于改结论**）

| 口径 | 决定 | 理由 |
|---|---|---|
| **session fixture 成本** | 非 function 作用域夹具的成本**单列**（`kind=fixture`），**不进**用例自身耗时；排行键 = `own_*` | 否则「首个触发 session fixture 的用例」会被**永久**误判成慢文件（任务书明确禁止） |
| **服务启动 / 依赖安装 / 迁移** | 走 `step-times.tsv`（CI 步骤），与 pytest 用例耗时**分开** | 不同层级的量纲，混在一起会得出「优化用例就能省 CI 时间」的假结论 |
| **pytest 收集** | `session.json.collection_seconds` 单列 | 收集慢 ≠ 用例慢 |
| **未归因** | 会话总耗时 − 阶段合计（含收集） | 未归因大 ⇒ 说明有采集盲区，需扩点而不是猜 |
| **采集开销** | 进程内自报（写盘耗时 / 会话总耗时）+ 墙钟对照 | 自报只算写盘，**低估**；故同时给墙钟对照 |
| **分片偏斜** | 只统计**跑完且清单有效**的分片 | 被取消/超时的分片失败集合为空 ⇒ 参与比较会得出假结论 |
| **一次客户端调用** | `rpc_count="unknown"` | SDK 内部重试不可观测；客户端调用 ≠ 一次 RPC |
| **flush 语义** | `Collection.flush` 与 `MilvusClient.flush` 是**两个操作名** | 二者限额路径不同（集合级 vs 客户端级） |
| **历史权重** | 只作**对照列**（`historical_p50_s`），**不参与**排行与分片决策 | T05 未启动；权重参与决策 = 提前切分片算法 |
| **重复文件** | 只计一次，但**必须**在问题清单里点名 | 清单重复说明分片切分或清单生成有问题 |
| **空清单** | 标 `valid=False` ⇒ 不参与三轮比较 | 对应 CI 里「清单为空 ⇒ 退出码 4」的失败路径 |
| **取消** | 缺 `session.json` ⇒ `complete=False` + `usable_for_comparison=False` | 部分数据只用于定位 |

## 3. 隐私红线（实现方式）

| 红线 | 实现 | 守卫 |
|---|---|---|
| 只记录**仓库相对路径** | `_repoRelativePath()`（从 rootdir 上溯找 `.git`；找不到则退回相对路径，**绝不**输出绝对路径） | `test_ci_phase_times.py` |
| 只记录**不含参数的测试名** | `_paramFreeNodeId()` 剥掉 `[...]`；参数化实例用 `case=sha256(nodeid)[:20]` 区分 | `test_plugin_strips_parameters_from_test_names` |
| 不输出**测试参数 / 原文 / SQL / 模型输入 / 连接信息** | 计时层只写「操作名 + 常量集合别名 + 耗时」；字段集合固定 | `test_recorded_rows_contain_no_business_payload` |
| 不记录**原始向量与业务值** | 包装层只取 `collection_name`（常量集合名），**不取** payload | 同上 |
| **单调时钟** | 阶段与 SDK 操作：`time.monotonic()`；CI 步骤：`/proc/uptime` | —— |

## 4. no-op 保证（采集默认关）

| 开关 | 未设置时的行为 |
|---|---|
| `QA_PHASE_LOG` | 插件全部钩子立即返回；**不写文件、不装包装、不改任何测试行为** |
| `QA_OPS_LOG` | 计时层的写盘直接返回 |
| `QA_SESSION_LOG` | 不写会话汇总 |

⇒ 生产运行与日常本地运行**零开销、零副作用**；CI 侧由 ci.yml 显式打开。

## 5. 失败路径的设计取舍

| 场景 | 行为 | 理由 |
|---|---|---|
| 采集目录建不出来 | `fail_shard` ⇒ 退出码 4 + 完成标记 | 静默继续 ⇒ 空产物 ⇒ 三轮对照得出「这轮没有慢项」的**假结论** |
| 插件 import 失败 | 全部钩子 try/except 吞掉，**不**让采集问题变成测试失败 | 采集是旁路；但**目录**建不出来仍然硬失败（那是 CI 编排问题，不是插件问题） |
| 写盘失败（OSError） | 吞掉，不影响被测代码 | 同上 |
| 包装层异常 | 原样抛回（类型与消息不变） | 包装**不得**改变被测语义 |
