# B03 · CI 性能专项 —— tasks.md（V1.3）

包号 **B03**（P0-06 补充专项）｜ 代码提交 `ed4d25cf`｜ 归档 `Harness/changes/2026-12-16-v13-b03-ci-performance/`

## 任务分解与状态

| 任务 | 状态 | 交付 | 守卫 / 证据 |
|---|---|---|---|
| **T01-a** 保留原分片并采集逐项耗时 | ✅ 完成 | `backend/ci_phase_times.py`（pytest 插件，`QA_PHASE_LOG` 未设 ⇒ no-op） | `test_ci_phase_times.py`（6 组，14 用例） |
| **T01-b** 记录实际文件名 / SHA / run / attempt / 分片号 | ✅ 完成 | ci.yml 产物目录 `<sha>/<run_id>/<attempt>/<shard>` + `files.txt` / `files.nul` | `test_ci_perf_workflow.py::test_perf_directory_is_unique_per_run_attempt_and_shard`、`test_ci_integration_step.py::test_step_saves_perf_manifest_under_unique_run_attempt_shard_path` |
| **T01-c** 不改分片索引校验 / 空参数拦截 / 退出码 / 完成标记 | ✅ 完成 | 逐字未改 | `test_ci_perf_workflow.py` §受保护语义 + 原 41 条 `test_ci_integration_step.py` |
| **T01-d** `always()` 步骤上传 `runner.temp/qa-perf`（run/attempt/shard 唯一命名、保留 14 天） | ✅ 完成 | ci.yml 新增 `Upload integration perf artifacts` | `test_ci_perf_workflow.py::test_artifact_upload_uses_always_and_unique_name` |
| **T01-e** `scripts/ci/summarize_integration.py`（三份产物 ⇒ 四报表） | ✅ 完成 | `scripts/ci/summarize_integration.py` | `test_ci_perf_summarize.py`（15 用例） |
| **T01-f** 按 轮/分片/文件 聚合 setup/call/teardown（总和/次数/P50/P95/最大/跳过/失败） | ✅ 完成 | `file-times.csv` | `test_report_is_rebuilt_from_raw_artifacts` |
| **T01-g** 分开报告 服务启动 / 依赖安装 / pytest 收集 / 未归因 | ✅ 完成 | `step-times.tsv`（ci.yml 四步）+ `session.json.collection_seconds` + `shards.csv.unattributed_s` | `test_step_times_are_reported_separately`、`test_ci_perf_workflow.py::test_step_timings_are_collected_for_service_and_dependencies` |
| **T01-h** 不把「首个触发 session fixture 的测试」永久当慢文件 | ✅ 完成 | 非 function 作用域夹具成本单列（`kind=fixture`）+ 排行用 `own_*` | `test_session_fixture_cost_is_not_charged_to_the_test`、`test_plugin_records_session_fixture_separately` |
| **T02-a** Milvus **文档**操作计时（insert/upsert/delete/flush/load/search/建删集合） | ✅ 完成 | `qa_perf_ops.py` 包装 `pymilvus.Collection` | `test_ci_perf_ops.py::test_wrapper_preserves_return_value_and_arguments` |
| **T02-b** Milvus **本体**操作计时（分类/属性/指标/文档集合）+ 区分 `Collection.flush` 与 `MilvusClient.flush` | ✅ 完成 | 操作名分开 + `Collection.flush` / `MilvusClient.flush` | `test_install_milvus_probes_distinguishes_flush_operations` |
| **T02-c** PG 与 Neo4j 夹具分段计时（清表/种子/装配/图清理/建图） | ✅ 完成 | `_pg_support.py`（migrate/truncate/app_build/dispose）+ `integration/conftest.py`（5 段 seed/warmup + neo4j.cleanup/seed） | 本机实跑证据 `evidence/local-collect/operations-head-50.jsonl` |
| **T02-d** `operations.jsonl` 字段固定 | ✅ 完成 | run/attempt/shard/case/phase/service/operation/collection_alias/elapsed_ms/outcome/error_class（+ `rpc_count`） | `test_record_operation_has_all_required_fields` |
| **T02-e** 保留原返回值/参数/timeout/异常；finally 计时；结束解除包装 | ✅ 完成 | `qa_perf_ops._wrapSdkMethod` / `removeProbes` | `test_wrapper_preserves_exception`、`test_remove_probes_restores_original_methods` |
| **T02-f** 单调时钟；不记录原始向量与业务值；SDK 重试写 `unknown`；一次调用 ≠ 一次 RPC；异步后台任务 `unassigned` | ✅ 完成 | `time.monotonic()`；`rpc_count="unknown"`；`unassigned` 占位 | `test_recorded_rows_contain_no_business_payload` |
| **T03** 按证据选择优化项 | ⏸ **不在本包** | —— | 任务书 §2：T04/T05 另提 PR |
| **T04** 公共夹具与真实 Milvus 优化 | ⛔ **不做** | —— | 红线 1（保留四分片/限额/覆盖/顺序） |
| **T05** 历史耗时加权分片 | ⛔ **不做** | —— | 任务书：先模拟后切换 + 单独审核；汇总器仅把权重当**对照列** |
| **T06-a** 报告可从原始产物重建 + 覆盖成功/失败/跳过/setup 失败/取消 | ✅ 完成 | —— | `verification.md` §1（1–6）、§3 |
| **T06-b** 非零退出码与完成标记语义不变 | ✅ 完成 | —— | `verification.md` §1（7–8） |
| **T06-c** 业务总集 / 核心检查 / 80% 门槛 / 真实外部服务 / 独立差异检查不缩水 | ✅ 完成 | —— | `verification.md` §1（9–13） |
| **T06-d** 脚本测试覆盖 空清单/重复文件/缺片/旧权重/新文件/取消 | ✅ 完成 | —— | `verification.md` §1（14–19） |
| **T06-e** 采集开销 ≤3% | ✅ 完成 | —— | `overhead.md`（墙钟 1.89% / 进程内 1.78%） |
| **T06-f** 归档到 `Harness/changes/<日期>-v13-b03-ci-performance/` | ✅ 完成 | 本目录 | —— |
| **T06-g** 列出 SHA / run 链接 / 文件分配 / 慢项榜 / 正反例 / 三轮对照 / 未测项与决定 | ⚠️ 部分 | SHA ✅、文件分配 ✅、正反例 ✅、未测项 ✅；**run 链接 / 三轮对照 ✖（未跑 CI）**、慢项榜仅本机样本 | `verification.md` §1（22） |
| **T06-h** 失败集合独立核对；工作流成功不代替子作业结论 | ⚠️ 未执行 | —— | 无 CI run ⇒ 无失败集合可核对；复跑命令见 `verification.md` §6 |

## 交付物清单

| 路径 | 说明 |
|---|---|
| `backend/ci_phase_times.py` | pytest 插件（阶段计时 + 会话汇总） |
| `backend/app/utils/qa_perf_ops.py` | 外部依赖计时层（Milvus / Neo4j / PG 夹具） |
| `scripts/ci/summarize_integration.py` | 汇总器（四报表） |
| `backend/app/tests/unit/test_ci_phase_times.py` | 插件守卫 |
| `backend/app/tests/unit/test_ci_perf_ops.py` | 计时层守卫 |
| `backend/app/tests/unit/test_ci_perf_summarize.py` | 汇总器守卫 |
| `backend/app/tests/unit/test_ci_perf_workflow.py` | ci.yml 静态守卫 |
| `backend/app/tests/unit/test_ci_integration_step.py` | **扩展**（+3 行为守卫，未删任何断言） |
| `.github/workflows/ci.yml` | 采集接入 + `always()` 上传 + 四步计时 |
| `.github/CODEOWNERS` · `backend/app/utils/ci_surface.py` | 授权面 / CI 相关面扩展 |
