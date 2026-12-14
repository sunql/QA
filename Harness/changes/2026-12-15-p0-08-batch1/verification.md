# P0-08 V1.2 验证记录

环境别名：PG `localhost:5433/qa_metadata_test`（head 0212）+ Neo4j `bolt://localhost:7688`
+ Milvus 测试库 `qa_test`；pytest 串行执行（同一测试库，无并发）。命令从 `backend/` 运行。

运行环境变量（口令不入档）：

```bash
BASE=$(grep -E '^DATABASE_URL=' .env | head -1 | cut -d= -f2-)
export TEST_DATABASE_URL="${BASE%/qa_metadata}/qa_metadata_test"
export TEST_NEO4J_URI="bolt://localhost:7688" NEO4J_USER=neo4j \
  NEO4J_PASSWORD=$(grep -E '^NEO4J_PASSWORD=' .env | head -1 | cut -d= -f2-) \
  MILVUS_TEST_DB_NAME=qa_test
```

## 1. 基线与 RED

| 阶段 | 命令 | 结果 | 退出码 |
|---|---|---|---|
| 改动前基线 #1 | `uv run pytest -q -p no:randomly app/tests/integration/test_session_guard_api.py app/tests/integration/test_p0_08_c05.py` | **32 passed** in 59.44s | 0 |
| 改动前基线 #2 | `... test_p0_08_acceptance.py test_p0_09_t03_public_example.py` | **36 passed** in 46.35s | 0 |
| RED（改动前 + 新用例） | `... test_p0_08_acceptance.py -k "x01 or mixed_owner or pagination or t06_reject"` | **1 failed, 4 passed**：`test_t03_mixed_owner_previews_never_show_other_owner_content` 失败 —— 响应含 `BOB-SECRET-QUESTION` / `BOB-SECRET-ANSWER` | 1 |
| 实现中自测 | 同上 | 首次修复只过滤外层查询 ⇒ 用量列表 `lastQuestion:null`（子查询先取到他人 max id）；已在 `max(id)` 子查询内过滤后重跑 | — |
| GREEN | 见 §2 | **56 passed** | 0 |

## 2. P0-08 套件最终结果

命令：

```bash
uv run pytest -q -p no:randomly \
  app/tests/integration/test_p0_08_acceptance.py \
  app/tests/integration/test_p0_08_c05.py \
  app/tests/integration/test_session_guard_api.py \
  app/tests/unit/test_session_history_channel.py
```

结果：**56 passed in 91.37s**（退出码 0）。分文件：acceptance 21 / c05 7 /
session_guard 25 / unit 3。

### 2.1 最小验收矩阵

| 编号 | 用例节点 | 实测 | 说明 |
|---|---|---|---|
| C01 本人已归属 | `test_c01_owner_reads_and_continues` | PASS | 读 1 条；续问新增 2 行，归属仍本人 |
| C02 普通他人 | `test_c02_foreign_session_blocked_every_endpoint[...]`、`test_c02_foreign_chat_and_stream_blocked_before_model` | PASS | 读/删/导出/用量/假设/续问全 403；流式首帧前拒绝；正文与 owner 不外泄 |
| C03 历史无主/混合 | `test_c03_untagged_and_conflicting_owner_isolated`、`test_c03_usage_or_state_only_session_is_isolated`、`test_t03_mixed_owner_previews_never_show_other_owner_content` | PASS | 无主/混合读面 403；列表预览只取本人消息（**本批修复**）；不自动认领 |
| C04 全新合法会话 | `test_c04_new_session_bound_to_current_user_then_isolated`、`test_c04_concurrent_claim_yields_single_owner` | PASS | 服务端绑定当前用户；并发唯一归属 |
| C05 本人已失权 | `test_c05_revoked_permission_denies_authoritative_read`、`test_p0_08_c05.py`（7 条） | PASS | 撤权后历史/续问/导出/费用/证据/fork 拒绝；恢复后可用；权威不可用 503；消息级隔离 |
| C06 公开副本 | `test_c06_public_example_is_redacted_and_source_unreachable`、`test_p0_09_t03_public_example.py`（19 条） | PASS | 脱敏副本任意登录可读；原件不可达；公共副本对所有人只读；管理员审计 |
| X01 已登记空会话 vs 遗留无主 | `test_x01_registered_empty_and_legacy_untagged_not_claimable`（新增） | PASS | 乙两 id 写入口均 403；空会话归属保持 alice；遗留无主不产生登记行；甲可续问自己的空会话 |
| X02 回填后人工修改再回退 | `test_t08_rollback_restores_and_flags_manual_revision` + 隔离库 CLI 演练（`batch-restore.md`） | PASS | 未修订行撤销；人工修订行 `conflict` 保留不覆盖 |

### 2.2 本批新增节点（均落在既有套件内，未新增 integration 文件、未改分片）

| 用例 | 对应任务 | 结果 |
|---|---|---|
| `test_x01_registered_empty_and_legacy_untagged_not_claimable` | T02 / X01 | PASS |
| `test_t03_mixed_owner_previews_never_show_other_owner_content` | T03 / C03（RED→修） | PASS |
| `test_t03_chat_history_pagination_filters_before_limit_offset` | T03（分页过滤先于 LIMIT/OFFSET） | PASS |
| `test_t06_reject_paths_zero_model_sql_file_and_business_writes` | T06（模型/PDF/写语句计数） | PASS |
| `test_p0_08_c05.py` 增 fork 拒绝 + 恢复后 fork 断言 | T07 | PASS |

### 2.3 回归（受预览/列表改动影响）

```bash
uv run pytest -q -p no:randomly \
  app/tests/integration/test_chat_history_api.py \
  app/tests/integration/test_session_api.py \
  app/tests/integration/test_chat_hypothesis.py \
  app/tests/integration/test_evidence_acl.py \
  app/tests/integration/test_home_dashboard_assets.py \
  app/tests/integration/test_home_dashboard_end_to_end.py \
  app/tests/integration/test_p0_09_t03_public_example.py
```

结果：**92 passed in 93.67s**（退出码 0）。

### 2.4 覆盖率（说明）

对改动两文件做定向覆盖率：`test_p0_08_acceptance + test_p0_08_c05 + test_session_guard_api`
共 **53 passed**；`session_history_service.py` 50%、`token_usage_service.py` 56%，
合计 52%（该命令因仓库默认 `fail-under=80` 退出 1，**非测试失败**）。这两文件的
其余路径由回归套件覆盖；全量 80% 覆盖率门禁由 CI 分片给出，按执行体纪律未在本地跑全量。

## 3. T04 / T08 隔离库演练

详见 `batch-restore.md`：dry-run（2/1/1/2/1，total 7，重复稳定、不写库）→
apply #1（applied 2 / skipped 5）→ apply #2（applied 0 / skipped 7）→
人工修订 1 行 → rollback（reverted 1 / conflict 1 / skipped 0）。
交付物：`ownership-dry-run.csv`；证据：`evidence/*.json`、`evidence/ownership-after-rollback.txt`。
自动化等价：`test_t04_dry_run_*`、`test_t04_apply_*`、`test_t08_rollback_*`（全部 PASS）。

## 4. 仓库检查

| 命令 | 结果 |
|---|---|
| `git diff --check` | exit 0，无输出 |

## 5. 未执行 / 待核

| 项 | 原因 | 关联 |
|---|---|---|
| 生产存量回填/回退 | 任务书禁止生产回填；仅隔离库演练 | T04/T08 交接 |
| 治理角色与普通管理员分开 | RBAC 仅 `admin`；公共示例无生产创建入口 | T05 待决 |
| CI 全量分片 / 覆盖率门禁 | 本批未 push（任务书限制）；合并后将由 CI 跑 | — |
