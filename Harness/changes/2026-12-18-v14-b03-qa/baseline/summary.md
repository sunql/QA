# B03-QA Q1 基线冻结（2026-12-18）

- **基线 SHA**：`ca419a56ddbb03a437ac3dec870d051de874e9b2`（`origin/main`）
- **在审依赖**：PR #246（B05 三轮复算与归因，head `8f75cdfa`）查询时仍为 `OPEN`，integration shard 0/2/3 与 unit shard 0/3 正在执行。按总控要求：不修改当前 CI 工作流、不取消/重跑在审任务，待 #246 合并后再统一执行 Q2–Q6 性能对照与合并评审。
- **测试清单**：`files.txt` / `files.nul`（482 个集成测试文件），SHA256 见 `manifest.sha256`。
- **新增文件对分片的影响**：按 `find app/tests/integration -name 'test_*.py' | sort` 下标 mod 4 规则，新增 `test_b03_pg_reset.py` 与 `test_b03_wiki_vector_delete.py` 排在字母序前列，其后约 470 个文件的分片归属将整体轮转 +2 位（见 `shard_map.tsv`）。因此正式对照必须在同一候选清单上对 `QA_TEST_PG_RESET=full/false` 与 `selective/true` 做开关对照，不能直接拿旧主干逐片耗时对比。
- **工具链指纹**：`.github/workflows/ci.yml`、`backend/ci_phase_times.py`、`backend/app/utils/qa_perf_ops.py`、`scripts/ci/summarize_integration.py` 的 SHA256 见 `tooling.sha256`。
- **软件版本**：Python 3.12.14 / pymilvus 3.0.1 / SQLAlchemy 2.0.51 / pytest 9.1.1（`sdk_versions.txt`）。
- **独占测试环境**：
  - B03-PG：容器 `qa-pg-b03-pg`，`127.0.0.1:5435/qa_metadata_test`（postgres:16-alpine）
  - B03-MV：容器 `qa-pg-b03-mv`，`127.0.0.1:5436/qa_metadata_test`（postgres:16-alpine）；Milvus 容器 `qa-milvus-b03`，`127.0.0.1:19531`，隔离库 `qa_test_b03_mv`，挂载 `docker/milvus-user.yaml`（集合级 flush 配额 5 QPS），连续两次 flush 冒烟通过（本机 amd64 模拟下约 2.5–3.0s/次，注意 200 页逐页 flush 可能触发 300s faulthandler 超时，真实 Milvus 大样本对照需单独控制超时或先以小样本计量）。
- **主机规格**：见 `host_specs.txt`。
