# B03 · CI 性能专项 —— verification.md（T06 逐条验收）

包号 **B03**｜ 代码提交 `ed4d25cf`｜ 分支 `feat/v13-b03-ci-performance`（基点 `8291a2a9`）

> **原则**：工作流成功**不代替**子作业结论；本地模拟**不算** CI 验收；
> 数字未知写 **unknown**，不写 0；未跑到的项写「未执行 + 原因 + 复跑命令」。

## 1. T06 验收清单（任务书 §3）

| # | 验收项 | 状态 | 证据 |
|---|---|---|---|
| 1 | 性能报告**可从原始产物重建** | ✅ **通过** | `evidence/local-collect/`（真实集成产物 → 四个报表）；`evidence/outcome-matrix/`；单测 `test_ci_perf_summarize.py::test_report_is_rebuilt_from_raw_artifacts` |
| 2 | 覆盖 **成功** | ✅ **通过** | `evidence/local-collect/`（7 passed，exit_status=0） |
| 3 | 覆盖 **失败** | ✅ **通过** | `evidence/outcome-matrix/`（`test_fail` ⇒ exit_status=1，shards.csv `failed=2`）；单测 `test_report_covers_success_failure_skip_and_setup_failure[failed-call]` |
| 4 | 覆盖 **跳过** | ✅ **通过** | `evidence/outcome-matrix/`（`test_skip` ⇒ `skipped=1`）；单测 `[skipped-call]` |
| 5 | 覆盖 **setup 失败** | ✅ **通过** | `evidence/outcome-matrix/`（`test_setup_fail` ⇒ 计为 failed）；单测 `[failed-setup]` |
| 6 | 覆盖 **取消** | ✅ **通过** | `evidence/outcome-matrix/`（shard 1 无 `session.json` ⇒ `complete=False`、`usable_for_comparison=False`、issues 写明）；单测 `test_cancelled_shard_is_flagged_and_excluded_from_comparison` |
| 7 | **非零退出码语义不变** | ✅ **通过** | `test_ci_perf_workflow.py::test_exit_code_and_completion_marker_are_unchanged`；`test_ci_integration_step.py` 原 12 条行为用例（红=1 / 绿=0 / 清单失败=4）全绿 |
| 8 | **完成标记语义不变** | ✅ **通过** | 同上 + `test_ci_integration_step.py::test_marker_shard_number_is_validated` / `test_every_failure_path_emits_the_marker` |
| 9 | 业务测试**总集**不缩水 | ✅ **通过** | 分片算法与清单生成未改；传给 pytest 的文件实参逐项相等（`test_step_loads_perf_plugin_and_keeps_file_arguments_unchanged`）；`.github/ci-core-test-set.json` **零改动** |
| 10 | **核心检查**不缩水 | ✅ **通过** | `.github/scripts/check_core_test_set.py` 与 `.github/ci-core-test-set.json` **零改动**；`test_ci_check_core_test_set_absolute.py` 全绿 |
| 11 | **80% 覆盖门槛**不缩水 | ✅ **通过** | `backend/pyproject.toml` **零改动**（`fail_under = 80` 保持） |
| 12 | **真实外部服务验证**不缩水 | ✅ **通过** | 集成 conftest 仍走真实 PG + Neo4j + Milvus（只**加**计时，不改调用）；本机实跑 7 用例（真库）通过 |
| 13 | **独立差异检查**不缩水 | ✅ **通过** | `backend/app/utils/ci_failure_set.py` / `ci_judge.py` / `ci_surface.py` 的**判据逻辑零改动**（`ci_surface.py` 只**追加** pattern）；`test_ci_failure_set.py` / `test_ci_failure_set_surface.py` / `test_ci_surface*.py` 全绿 |
| 14 | 脚本测试覆盖 **空清单** | ✅ **通过** | `test_ci_perf_summarize.py::test_empty_manifest_is_reported` |
| 15 | 脚本测试覆盖 **重复文件** | ✅ **通过** | `test_ci_perf_summarize.py::test_duplicate_files_are_reported_and_counted_once` |
| 16 | 脚本测试覆盖 **缺片** | ✅ **通过** | `test_ci_perf_summarize.py::test_missing_shard_is_reported` |
| 17 | 脚本测试覆盖 **旧权重** | ✅ **通过** | `test_ci_perf_summarize.py::test_old_weights_are_ignored_for_current_ranking`（历史权重只作对照列，过期条目被点名忽略） |
| 18 | 脚本测试覆盖 **新文件** | ✅ **通过** | `test_ci_perf_summarize.py::test_new_files_without_history_are_reported` |
| 19 | 脚本测试覆盖 **取消** | ✅ **通过** | `test_ci_perf_summarize.py::test_cancelled_shard_is_flagged_and_excluded_from_comparison` |
| 20 | 采集开销 **≤3%** | ✅ **通过** | `overhead.md`：墙钟中位数 **1.89%**、进程内自报 **1.78%**（目标 ≤3%） |
| 21 | 归档到 `Harness/changes/<日期>-v13-b03-ci-performance/` | ✅ **通过** | 本目录（summary / tasks / verification / design / rollback / overhead / runs.csv / evidence） |
| 22 | 列出 **SHA / run 链接 / 文件分配 / 慢项排行榜 / 正反例 / 三轮对照 / 未测项目与决定** | ⚠️ **部分** | SHA ✅（`ed4d25cf`）；**run 链接 ✖（未跑 CI）**；文件分配 ✅（`shards.csv` 的 file_count / unique_file_count + `files.txt`）；慢项榜 ⚠️ **只有本机 7 用例样本，不是 CI 结论**；正反例 ✅（§4）；三轮对照 ✖（未跑）；未测项目与决定 ✅（summary §7） |
| 23 | 失败集合**独立核对** | ⚠️ **未执行（CI 端）** | 本包**未跑 CI** ⇒ 无失败集合可核对；复跑命令见 summary §6。**工作流成功不代替子作业结论** |

## 2. 受保护语义的逐项等价（**逐条对照，不是「应该没变」**）

| 语义 | 改前 | 改后 | 守卫用例 | 结果 |
|---|---|---|---|---|
| 分片索引校验 | `10#$SHARD`；`[[ "$SHARD" =~ ^[0-9]{1,3}$ ]]` | **同**（逐字） | `test_shard_index_validation_is_unchanged` + `test_run_validates_shard_is_decimal` | ✅ |
| 空参数拦截 | `fail_shard "shard=$shard_index 分到 0 个测试文件 …"` | **同**（逐字） | `test_empty_shard_is_still_hard_failed` + `test_step_fails_hard_when_shard_is_empty` | ✅ |
| 退出码传递 | `\|\| status=$?` → `echo … status=$status` → `exit "$status"` | **同**（只加 `-p ci_phase_times --durations=50 --durations-min=1`） | `test_exit_code_and_completion_marker_are_unchanged` + 原 12 条行为用例 | ✅ |
| 完成标记 | `INTEGRATION_SHARD_DONE shard=$shard_index status=` | **同**（逐字） | 同上 + `test_marker_shard_number_is_validated` | ✅ |
| 分片算法 | `for ((i=shard_index; i<…; i+=SHARD_COUNT))` | **同** | `test_sharding_algorithm_is_unchanged` | ✅ |
| 文件实参 | 同一批文件、同一顺序 | **同** | `test_step_loads_perf_plugin_and_keeps_file_arguments_unchanged` | ✅ |
| 超时 / fail-fast / 分片数 | 120 / false / 4 | **同** | `test_job_level_discipline_is_unchanged` | ✅ |
| Milvus flush 配额 | `max: 5` + 二次 flush 探针 | **同** | `test_milvus_flush_quota_is_not_lowered` | ✅ |
| unit 分片步骤 | 未被本包触碰 | **同** | `test_unit_job_is_not_touched_by_this_package` | ✅ |

### 保护测试的处理方式（**没有删除任何断言**）

- `backend/app/tests/unit/test_ci_integration_step.py`：
  **只增不减**。改动只有两处：
  ① `runStep` 夹具的 env 增加 `RUNNER_TEMP` / `GITHUB_SHA` / `GITHUB_RUN_ID` / `GITHUB_RUN_ATTEMPT`
  （这四个变量在 CI 里**本来就存在**；抽取出来的脚本要拼产物目录 ⇒ 行为测试必须喂它们，
  否则脚本会在 `${RUNNER_TEMP:?}` 处中止 —— 那是**测试环境没喂变量**，不是业务失败）；
  ② **新增 3 条**行为守卫（产物目录分层 / 插件不改实参 / 采集目录建不出来 ⇒ 退出码 4 + 标记）。
  原有 41 条用例（静态 22 + 行为 19）**一条未删、一条未放宽**。
- **没有**把「断言命令文本」改成「断言等价行为」：因为**原命令文本没变**，
  新增的 `-p ci_phase_times --durations=…` 是**追加参数**，原断言（`"-print0" in body` 等）
  全部仍然成立 ⇒ **无需**改写任何既有断言。

## 3. 采集链路的自证（从原始产物重建）

```
原始产物（CI 上传 / 本机采集）
  <sha>/<run_id>/<attempt>/<shard>/{files.txt,files.nul,phases.jsonl,operations.jsonl,session.json}
        │
        │  scripts/ci/summarize_integration.py --out <报告目录> <产物根目录>
        ▼
  file-times.csv · slow-tests.csv · shards.csv · findings.md
```

| 情形 | 产物证据 | 报告中的体现 |
|---|---|---|
| 成功 | `evidence/local-collect/`（exit_status=0） | `shards.csv` `complete=True`；`findings.md` §2 有该轮 |
| 失败 | `evidence/outcome-matrix/`（exit_status=1） | `failed=2`；`slow-tests.csv` `outcome=failed` |
| 跳过 | 同上 | `skipped=1`；`slow-tests.csv` `outcome=skipped` |
| setup 失败 | 同上（`test_setup_fail`） | 计入 `failed`；`slow-tests.csv` 有该用例 |
| 取消 | 同上（shard 1 无 `session.json`） | `complete=False`、`usable_for_comparison=False`、issues 写明「只用于定位」 |

## 4. 正反例

| 例 | 场景 | 期望 | 实测 |
|---|---|---|---|
| ✅ 正例 A | 采集开启 ⇒ 三阶段 + 夹具 + 会话汇总齐全 | 全部落盘 | `evidence/local-collect/phases.jsonl`（21 行阶段 + 4 行夹具）、`session.json` |
| ✅ 正例 B | 采集**关闭** ⇒ 完全 no-op | 不产生任何文件 | `test_plugin_is_noop_without_phase_log` / `test_noop_without_ops_log` |
| ✅ 正例 C | 采集目录建不出来 | 退出码 4 + 打完成标记 + pytest 未被调用 | `test_step_fails_hard_when_perf_directory_cannot_be_created`（bash 5.3 实跑） |
| ✅ 正例 D | pytest 真红 | 退出码 1 + `status=1` 标记 | `test_step_reports_red_run_with_marker`（原有） |
| ❌ 反例 A | 插件把参数写进产物 | 产物里出现参数值 | 被 `test_plugin_strips_parameters_from_test_names` 挡住（用例名里不得出现 `alpha-secret`） |
| ❌ 反例 B | 计时层把业务值写进产物 | 出现 chunk_text / SQL / 密钥 | 被 `test_recorded_rows_contain_no_business_payload` 挡住（字段集合固定 + 关键字黑名单） |
| ❌ 反例 C | 包装吞掉原异常 | 调用方看不到原始异常 | 被 `test_wrapper_preserves_exception` 挡住（类型与消息原样） |
| ❌ 反例 D | 解除包装后残留 | 被测代码仍被计时层影响 | 被 `test_remove_probes_restores_original_methods` 挡住 |
| ❌ 反例 E | 取消的分片被当成正常数据参与比较 | 偏斜率被污染 | 被 `test_cancelled_shard_is_flagged_and_excluded_from_comparison` + `usable_for_comparison` 列挡住 |
| ❌ 反例 F | 重复文件被计两次 | 慢项被放大 | 被 `test_duplicate_files_are_reported_and_counted_once` 挡住（file-times 只 1 行） |
| ❌ 反例 G | 把 session fixture 成本算进用例自身耗时 | 首个触发它的用例被永久误判成慢文件 | 被 `test_session_fixture_cost_is_not_charged_to_the_test` 挡住（`own_setup_total_s` = setup − fixture） |

## 5. 实测命令与退出码

见 `runs.csv`（19 行）。关键三条：

```bash
# ① 守卫回归（19 个 unit 文件）
cd backend && PATH="/opt/homebrew/bin:$PATH" python3 /tmp/qa_pytest_lock.py \
  /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/backend/.venv/bin/python -m pytest \
  app/tests/unit/test_ci_phase_times.py app/tests/unit/test_ci_perf_ops.py \
  app/tests/unit/test_ci_perf_summarize.py app/tests/unit/test_ci_perf_workflow.py \
  app/tests/unit/test_ci_integration_step.py app/tests/unit/test_ci_codeowners.py \
  ... -q          # ⇒ exit 0，282 passed

# ② 本机真实集成采集（专用测试库 qa_metadata_test_v13perf / Neo4j 7688 / Milvus qa_v13perf）
cd backend && TEST_DATABASE_URL=…qa_metadata_test_v13perf TEST_NEO4J_URI=bolt://localhost:7688 \
  MILVUS_TEST_DB_NAME=qa_v13perf QA_PHASE_LOG=… QA_OPS_LOG=… QA_SESSION_LOG=… \
  .venv/bin/python -m pytest app/tests/integration/test_graph_relations_integration.py -q -p ci_phase_times
# ⇒ exit 0，7 passed

# ③ 从原始产物重建报告
python3 scripts/ci/summarize_integration.py --out <报告目录> <产物根目录>   # ⇒ exit 0
```

## 6. 未执行清单（CI 端）+ 复跑命令

| 未执行项 | 原因 | 复跑命令 |
|---|---|---|
| CI 真实 run（含产物上传步骤） | 无远程执行权限；本包**不 push 到 main** | 合并后由负责人触发；`gh run view <RUN_ID>` |
| 同 SHA 三轮 | 同上 | `bash scripts/three_round_regression.sh <RUN_ID> /tmp/three_rounds_b03perf` |
| 三轮慢项榜 / 偏斜率 | 依赖上两条 | `python3 scripts/ci/summarize_integration.py --out /tmp/qa-perf-report /tmp/qa-perf-dl-all` |
| 失败集合独立核对 | 依赖 CI run | `.github/scripts/check_core_test_set.py --repo sunql/QA --run <RUN_ID>` + `gh api repos/sunql/QA/check-runs/<ID>` |
| 真实 Milvus 操作耗时分布 | 本机 flush 配额 0.1 qps ⇒ 与 CI（5 qps）不可比 | 只在 CI 轮取 |
| `MilvusClient.flush` 的真实调用 | 本仓生产路径走 ORM `Collection.flush` | 覆盖语义已在单测里验证 |

## 7. 判定

| 判定项 | 结论 |
|---|---|
| **能否交接** | ✅ **可以**（代码 `ed4d25cf` 已提交；守卫齐全；复跑命令与未验清单写清） |
| **能否验收** | ⚠️ **本地部分可以，整包不可以** —— CI 端三项（真实 run / 三轮 / 失败集合独立核对）未取证 ⇒ **不得代签** |
| **是否可启用** | ✅ **采集可启用**（默认关 ⇒ no-op）；⛔ **性能结论不可启用**（慢项榜与优化排序须等 CI 三轮） |
