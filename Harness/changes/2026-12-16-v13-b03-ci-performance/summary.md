# B03 · CI 性能专项（仅增加采集）—— summary.md（V1.3）

包号 **B03**（P0-06 补充专项）｜ 线 **B（Excel 与索引发布）**｜ 主题 **CI 集成测试耗时采集与归因**
分支 `feat/v13-b03-ci-performance`（基点 `origin/main` = `8291a2a9`）
代码提交：`ed4d25cf`（B03 · CI 性能专项 · 仅增加采集）· 归档提交（本目录）
归档：`Harness/changes/2026-12-16-v13-b03-ci-performance/`

## 1. 结论先行

| 项 | 结论 |
|---|---|
| **T01** 保留原分片并采集逐项耗时 | ✅ **完成**（插件 + ci.yml 接入 + always() 产物上传 + 汇总器；**受保护语义逐项未变**） |
| **T02** 同时记录外部依赖耗时 | ✅ **完成**（Milvus SDK / Neo4j driver 包装 + PG 夹具分段；`operations.jsonl` 字段固定） |
| **T03** 按证据选择优化项 | ⏸ **不在本包**（任务书 §2 明确：T04 优化与 T05 分片切换**另提 PR**；本包只交付采集与归因） |
| **T04** 公共夹具与真实 Milvus 优化 | ⛔ **本包不做**（红线 1：保留四分片、当前限额、测试覆盖与执行顺序） |
| **T05** 历史耗时加权分片 | ⛔ **本包不做**（任务书：先模拟后切换 + 单独审核；汇总器只把历史权重当**对照列**，不作分片决策） |
| **T06** 验收清单 | ⚠️ **本地项全部完成**；**CI 端项未执行**（无远程触发权限）⇒ 交「可复跑命令 + 未验清单」，**不把本地模拟当 CI 验收** |
| **能否交接** | ✅ **可以交接**（代码已提交、守卫齐全、复跑命令与未验清单写清） |
| **能否验收** | ⚠️ **T01/T02/T06 的本地部分可验收**；**整包不可验收** —— CI 端「产物上传 + 三轮 + 慢项榜」未取证 |
| **是否可启用** | ✅ **采集本身可启用**（默认关：`QA_PHASE_LOG` 未设置 ⇒ 插件与计时层**完全 no-op**）；⛔ **性能结论不可启用**（慢项榜与优化排序尚未由 CI 三轮证实） |

## 2. 复用了什么

| 复用对象 | 位置 | 用法 |
|---|---|---|
| CI 分片步骤的可执行守卫 | `backend/app/tests/unit/test_ci_integration_step.py` | **未删除任何断言**；只补 3 个环境变量（`RUNNER_TEMP` / `GITHUB_*`，CI 里本就存在）+ **新增 3 条行为守卫** |
| CI 相关面与授权面清单 | `backend/app/utils/ci_surface.py` + `.github/CODEOWNERS` | **扩展**（采集链路三文件 + 四个守卫用例进清单 / 授权面） |
| 三轮驱动脚本 | `scripts/three_round_regression.sh`（一次调用产出三轮） | **未改动**；本包只交复跑命令（见 §6） |
| 超时止于单用例守卫 | `backend/app/tests/unit/test_pytest_timeout_behaviour.py` | 未改动；本包**没有**改动超时/限额 |
| Milvus flush 配额验证 | `.github/workflows/ci.yml`「Verify Milvus flush quota」 | 未改动（`max: 5` 仍在，守卫用例断言它） |
| B03 既有归档 | `Harness/changes/2026-12-16-v13-b03-p0-06/` | 沿用其归档体例（summary / tasks / verification / rollback / runs.csv / evidence） |

## 3. 改了什么（文件 + 行）

| 文件 | 改动 |
|---|---|
| `backend/ci_phase_times.py`（**新增**，345 行） | pytest 插件：`QA_PHASE_LOG` 未设置 ⇒ **完全 no-op**；记录 setup/call/teardown、**非 function 作用域夹具**成本（`kind=fixture`）、收集耗时、会话总耗时、退出码、依赖版本；**只落仓库相对路径 + 不含参数的测试名**（参数化 id 剥掉，case 用 sha256 指纹区分）；自身写盘耗时累计（开销自证） |
| `backend/app/utils/qa_perf_ops.py`（**新增**，约 420 行） | 外部依赖计时层：包装 `pymilvus.Collection` / `MilvusClient` / `utility` 与 `neo4j.Driver.session`（**保留返回值、参数、timeout 与异常**；`finally` 计时；结束解除包装）；`operations.jsonl` 字段固定；`rpc_count` 恒 `unknown`；`Collection.flush` 与 `MilvusClient.flush` 是**两个操作名**；无法可靠归因 ⇒ `unassigned` |
| `scripts/ci/summarize_integration.py`（**新增**，约 830 行） | 从**原始产物**重建 `file-times.csv` / `slow-tests.csv` / `shards.csv` / `findings.md`；按 轮/分片/文件 聚合 setup/call/teardown（总和、次数、P50、P95、最大、跳过、失败）；服务启动 / 依赖安装 / 迁移 / pytest 收集 / 未归因 / 采集开销**分开统计**；空清单 / 重复文件 / 缺片 / 旧权重 / 新文件 / 取消**全部有处置** |
| `.github/workflows/ci.yml` | ① 集成分片步骤接入采集（`perf_dir=<sha>/<run>/<attempt>/<shard>`、`files.txt`+`files.nul`、`QA_PHASE_LOG`/`QA_OPS_LOG`/`QA_SESSION_LOG`/`QA_SHARD_INDEX`、`PYTHONPATH`）；② pytest 命令加 `-p ci_phase_times --durations=50 --durations-min=1`；③ **新增** `always()` 产物上传步骤（`qa-perf-integration-<run>-<attempt>-<shard>`、保留 14 天、`if-no-files-found: ignore`）；④ 服务启动 / 对象存储启动 / 依赖安装 / 迁移四步的单调时钟计时（`/proc/uptime`）写入 `step-times.tsv` |
| `backend/app/tests/_pg_support.py` | PG 夹具分段计时：`pg.migrate` / `pg.truncate` / `pg.app_build` / `pg.dispose` |
| `backend/app/tests/integration/conftest.py` | Neo4j 图清理与种子计时（`neo4j.cleanup` / `neo4j.seed`）+ PG 种子/warmUp 分段计时（5 段） |
| `backend/app/tests/unit/test_ci_integration_step.py` | **只增不减**：补 3 个 CI 真实环境变量 + 新增 3 条行为守卫（产物目录分层、插件**不改**文件实参、采集目录建不出来 ⇒ 退出码 4 + 打标记） |
| `backend/app/tests/unit/test_ci_phase_times.py`（新增） | 插件行为守卫（no-op / 三阶段 / 剥参数 / session 夹具单列 / 会话汇总 / 非零退出码） |
| `backend/app/tests/unit/test_ci_perf_ops.py`（新增） | 计时层守卫（no-op / 字段齐全 / 保留返回值与异常 / 解除包装 / flush 两义 / rpc_count=unknown / 无业务负载） |
| `backend/app/tests/unit/test_ci_perf_summarize.py`（新增） | 汇总器守卫（重建 / 成功·失败·跳过·setup 失败·取消 / 空清单 / 重复文件 / 缺片 / 旧权重 / 新文件 / session fixture 成本不计入用例 / 步骤耗时分开） |
| `backend/app/tests/unit/test_ci_perf_workflow.py`（新增） | ci.yml 静态守卫（分片校验 / 空参数拦截 / 退出码 / 完成标记 / 分片算法 / 超时 / fail-fast / flush 配额**未调低** / unit 侧未被顺带改 / 产物目录唯一 / 上传 always + 14 天） |
| `backend/app/utils/ci_surface.py` | 采集链路三文件（`backend/ci_phase_times.py`、`backend/app/utils/qa_perf_ops.py`、`scripts/ci/summarize_integration.py`）钉进 **CI 相关面** |
| `.github/CODEOWNERS` | 采集链路三文件 + 四个新守卫用例进**授权面**（@sunql） |

**零改动**：分片算法（排序后下标 mod 4）、`SHARD_COUNT=4`、job 超时 120 分钟、`fail-fast: false`、
Milvus flush 配额（`max: 5`）、生产 flush、pytest 每用例超时（600 s / signal）、
业务测试总集、核心检查集合（`.github/ci-core-test-set.json`）、覆盖率门槛（80%）、
真实外部服务验证路径、合并门禁判据（`backend/app/utils/ci_*`）、迁移（**本包零迁移**）。

## 4. 受保护语义：逐项等价对照

| 语义 | 改前 | 改后 | 守卫 |
|---|---|---|---|
| 分片索引校验 | `10#$SHARD` + `^[0-9]{1,3}$` | **同** | `test_ci_perf_workflow.py::test_shard_index_validation_is_unchanged` |
| 空参数拦截（空分片硬失败） | `fail_shard "shard=$shard_index 分到 0 个测试文件 …"` | **同** | `test_ci_perf_workflow.py::test_empty_shard_is_still_hard_failed` + 原有行为用例 |
| 退出码传递 | `uv run pytest "${shard_tests[@]}" … \|\| status=$?` → `exit "$status"` | **同**（只加了 `-p ci_phase_times --durations=…`） | `test_ci_perf_workflow.py::test_exit_code_and_completion_marker_are_unchanged` + `test_ci_integration_step.py` 原 12 条行为用例 |
| 完成标记 | `echo "INTEGRATION_SHARD_DONE shard=$shard_index status=$status"` | **同**（逐字未改） | 同上 |
| 分片算法 | `for ((i=shard_index; i<${#all_test_files[@]}; i+=SHARD_COUNT))` | **同** | `test_ci_perf_workflow.py::test_sharding_algorithm_is_unchanged` |
| 传给 pytest 的文件实参 | 同一批文件、同一顺序 | **同**（插件不改实参） | `test_ci_integration_step.py::test_step_loads_perf_plugin_and_keeps_file_arguments_unchanged` |
| Milvus flush 配额 | `grep -q "max: 5"` + 二次 flush 探针 | **同** | `test_ci_perf_workflow.py::test_milvus_flush_quota_is_not_lowered` |

> **唯一的行为差异**（有意、已登记）：产物目录建不出来时（`mkdir -p` 失败）⇒ 走
> `fail_shard` ⇒ 退出码 4 + 打完成标记 ⇒ 该片**不复跑即失败**。
> 理由：采集静默失败 ⇒ 那一轮产物是空的 ⇒ 三轮对照会得出「这轮没有慢项」的**假结论**；
> 宁可整片失败（可复跑），不要假数据。守卫：
> `test_ci_integration_step.py::test_step_fails_hard_when_perf_directory_cannot_be_created`。

## 5. 实测（命令 / 退出码 / 结果）

完整表见 `runs.csv`。摘要：

| 项 | 退出码 | 结果 |
|---|---:|---|
| 新增 + 既有守卫回归（19 个 unit 文件） | **0** | **282 passed**（含 bash≥4.4 行为部分，本机用 `/opt/homebrew/bin/bash` 5.3 跑通） |
| 本机真实集成采集（7 用例，PG+Neo4j 真库） | **0** | 7 passed；产物 `phases.jsonl` / `operations.jsonl` / `session.json` 全部生成 |
| 汇总器从**原始产物**重建 | **0** | 四个报表全部生成（`evidence/local-collect/`） |
| 五情形矩阵（成功/失败/跳过/setup 失败/取消） | 1 / — | `evidence/outcome-matrix/`：失败与跳过被计入、取消片 `complete=False` 且 `usable_for_comparison=False` |
| 采集开销（5 轮对照，中位数） | — | **1.89%**（墙钟）/ **1.78%**（进程内自报）⇒ **≤3% 达标**（`overhead.md`） |
| CI 三轮（远端） | PENDING | **未执行**（无远程触发权限）⇒ 见 §6 |

## 6. 未执行项 + 复跑命令（**不得**以本地模拟替代 CI 验收）

```bash
# ① 合并后触发一次 CI（产物上传步骤随之验证）；合并由负责人执行，本包不 push 到 main。

# ② 同 SHA 三轮（一次调用产出三轮 attempt{1,2,3}.json）
bash scripts/three_round_regression.sh <RUN_ID> /tmp/three_rounds_b03perf

# ③ 下载某分片的产物并重建报告
gh run download <RUN_ID> --name qa-perf-integration-<RUN_ID>-<ATTEMPT>-<SHARD> -D /tmp/qa-perf-dl
python3 scripts/ci/summarize_integration.py --out /tmp/qa-perf-report /tmp/qa-perf-dl

# ④ 四个分片 + step-times.tsv 放在同一根目录下再汇总（跨轮三轮一起喂）
python3 scripts/ci/summarize_integration.py --out /tmp/qa-perf-report /tmp/qa-perf-dl-all
```

**未验清单（CI 端）**：
1. `always()` 产物上传步骤在真实 run 里的行为（含 `if-no-files-found: ignore`）。
2. 产物名 `qa-perf-integration-<run>-<attempt>-<shard>` 在同一 run 三次 attempt 下**不互相覆盖**。
3. 集成 job 的真实 bash 5 行为（本机行为用例已用 bash 5.3 跑通，CI 是 ubuntu-latest bash 5）。
4. **三轮**的慢项榜与偏斜率（本机只有 7 个用例的样本，**不能**当慢项结论）。
5. 服务启动 / 依赖安装 / 迁移耗时在真实 runner 上的数值（`/proc/uptime` 路径）。

## 7. 未测项目与决定

| 未测项 | 原因 | 决定 |
|---|---|---|
| CI 三轮（远端） | 无远程执行权限 | 交可复跑命令（§6）；**不**把本机 7 用例样本当慢项榜 |
| 真实 Milvus 操作耗时分布 | 本机 flush 配额 0.1 qps（CI 是 5 qps）⇒ 数值不可比 | 只在 CI 轮取；本机只验证**采集链路**可用 |
| `Collection.flush` 与 `MilvusClient.flush` 的**真实**分布 | 本机无 `MilvusClient` 调用路径 | 只验证**操作名区分**与包装语义 |
| T03 慢三项排序 / 节约秒数 / 置信边界 | 依赖三轮真实数据 | **本包不做**；等 §6 三轮产出后另起一轮分析 |
| T04 / T05 | 任务书明确要求另提 PR | 不做 |
| 全量 unit 套件作为门禁 | 仓库规则禁止（会挂死） | 用定向回归替代（§5） |

## 8. 隐私与安全自证

- 产物只含：**仓库相对路径**、**不含参数的测试名**、**sha256 指纹**、**操作名**、
  **常量集合别名**、耗时、退出码、依赖版本号。
- **不落**：测试参数、原文、SQL、模型输入、连接信息、原始向量、业务值。
  守卫：`test_ci_perf_ops.py::test_recorded_rows_contain_no_business_payload`
  （字段集合固定 + 关键字黑名单）。
- 单调时钟：`time.monotonic()`（阶段与 SDK 操作）/ `/proc/uptime`（CI 步骤）。
- 采集**默认关**：`QA_PHASE_LOG` / `QA_OPS_LOG` 未设置 ⇒ 全链路 no-op。

## 9. 相关条目

- `Harness/changes/2026-12-16-v13-b03-p0-06/`（B03 主包：发布基线与真实恢复）
- `Harness/changes/2026-12-16-v13-b03-ci-performance/verification.md`（T06 逐条验收）
- `Harness/changes/2026-12-16-v13-b03-ci-performance/design.md`（采集口径设计）
- `Harness/changes/2026-12-16-v13-b03-ci-performance/rollback.md`（回退）
