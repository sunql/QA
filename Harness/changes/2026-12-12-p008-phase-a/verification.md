# P0-08 验证记录

环境：`qa_metadata_test_p008`（PG localhost:5433）+ Neo4j `bolt://localhost:7688`；
所有 pytest 串行执行（同一测试库）。命令均从 `backend/` 运行，venv = `.venv/bin/python`。

## 1. 基线 / RED / GREEN（T02）

| 阶段 | 命令 | 结果 | 退出码 |
|---|---|---|---|
| 旧套件基线（HEAD 代码） | `pytest -q -p no:randomly app/tests/integration/test_session_guard_api.py` | **25 passed** in 38.58s | 0 |
| RED（旧 fail-open 守卫 + 已改测试） | 同行（临时还原 `session_guard.py`） | **9 failed, 16 passed** in 33.83s | 1 |
| GREEN（本包实现） | 同行 | **25 passed** in 37.67s | 0 |
| 任务书 §4 collect | `pytest --collect-only -q ...` | **25 tests collected** | 0 |
| 任务书 §4 `-k untagged or foreign or own` | `... -k 'untagged or foreign or own' -vv` | **25 passed** in 36.74s | 0 |

RED 失败明细（证据见 `baseline.md`）：4 条 `untagged_legacy_*` 目标失败 +
5 条 `POST /chat*` 因旧守卫不接受 `claim=True`。

## 2. 验收用例（C01–C06 + T04/T08 + 搜索/列表）

命令：

```bash
TEST_DATABASE_URL=...qa_metadata_test_p008 TEST_NEO4J_URI=bolt://localhost:7688 \
.venv/bin/python -m pytest -vv -p no:randomly app/tests/integration/test_p0_08_acceptance.py
```

结果：**17 passed** in 27.60s（退出码 0）。

| 编号 | 用例节点 | 实测 | 说明 |
|---|---|---|---|
| C01 | `test_c01_owner_reads_and_continues` | PASS | 本人读 1 条；续问新增 2 行，归属仍为本人 |
| C02 | `test_c02_foreign_session_blocked_every_endpoint[chat/doc_qa/wiki_qa]` | PASS | messages / usage / usage.list / hypotheses / export.pdf / DELETE 全 403；正文与 owner 不外泄 |
| C02 | `test_c02_foreign_chat_and_stream_blocked_before_model` | PASS | chat + stream 均 403；**流式在首帧之前**（响应体无 `event:`）；模型调用哨兵 `calls == []` |
| C03 | `test_c03_untagged_and_conflicting_owner_isolated` | PASS | 无主 + 混合所有者对甲乙双方均 403；不产生登记行（不自动认领） |
| C03 | `test_c03_usage_or_state_only_session_is_isolated` | PASS | 仅有费用/查询状态的会话同样 403（不能靠 sessionId 读成本/上下文） |
| C04 | `test_c04_new_session_bound_to_current_user_then_isolated` | PASS | 新会话登记 `alice/claim`、消息 `user_id=alice`；乙访问 403 且消息数不增 |
| C04 | `test_c04_concurrent_claim_yields_single_owner` | PASS | 两个认领调用 → 唯一归属者（`ON CONFLICT DO NOTHING`） |
| C05 | `test_c05_revoked_permission_denies_authoritative_read` | PASS | 撤权后执行层表 ACL 立即 `TableAccessDenied`（最小锚点） |
| C05 | `test_p0_08_c05.py`（7 条） | **PASS** | P0-07 就绪后闭环：历史回放 / 续问 / 导出 / 证据 / 费用的二次授权 + 无法确定影响范围的消息级隔离（详见 §2b） |
| C06 | `test_c06_public_example_is_redacted_and_source_unreachable` | PASS | 新 sessionId、citations/chart/query_state 不复制、URL/源 id 脱敏；乙可读副本、原件 403 |
| T06 | `test_t06_reject_paths_have_no_side_effects` | PASS | 消息 / 用量 / 查询状态 / 证据 / PDF 流水前后差全 0 |
| T04 | `test_t04_dry_run_is_read_only_and_classes_are_exclusive` | PASS | 预演不写库；`total == 各互斥类别之和` |
| T04 | `test_t04_apply_is_idempotent_and_skips_unknown_conflict` | PASS | 首次 applied=1；重复执行 applied=0 且 `change_version` 不变；unknown/conflict 不落库 |
| T08 | `test_t08_rollback_restores_and_flags_manual_revision` | PASS | 未修订行撤销；期间人工修订行标 conflict、不覆盖 |
| 搜索 | `test_suggest_filters_foreign_and_untagged_hits` | PASS | 仅返回本人会话命中；他人/无主命中被剔除，响应不含 sessionId |
| 列表 | `test_usage_and_history_lists_filter_by_owner` | PASS | chat-history 与 `/sessions` 仅返回本人会话，无主会话不出现 |

## 2b. C05 二次授权（P0-07 就绪后闭环）

环境：`qa_metadata_test_p008c05`（PG localhost:5433，迁移 **0207**）+ Neo4j
`bolt://localhost:7688`。命令从 `backend/` 运行：

```bash
TEST_DATABASE_URL=...qa_metadata_test_p008c05 TEST_NEO4J_URI=bolt://localhost:7688 \
.venv/bin/python -m pytest -vv -p no:randomly app/tests/integration/test_p0_08_c05.py
```

结果：**7 passed / 0 failed / 0 skipped**，退出码 **0**（14.59s）。

实现接点（`app/services/session_access_revalidation.py`）：

- `revalidateSessionReadAccess` = P0-07 `revalidateSessionDataAccess` 的薄封装
  （会话查询状态绑定的数据源逐个 authoritative 重算；失权 403、权威不可用 503）。
- `isolateUnverifiableHistory`：无法确定影响范围时**隔离相关回答**（只重写
  响应对象，不动历史行）：历史 SQL 无法归因到唯一数据源 / 所需表失权 /
  引用文档归档·失密级·关闭 AI 上下文·删除 ⇒ 中性占位替换正文与引用负载。

| C05 子要求 | 用例节点 | 实测 | 说明 |
|---|---|---|---|
| 1 历史回放 | `test_c05_owner_with_grant_sees_history_and_continues` | PASS | 本人 + 授权：历史正文可见；续问 `/chat` 200；导出 200 |
| 2 导出 | 同上 + `test_c05_revocation_...` | PASS | 导出前逐源复核（沿用 P0-07 T05，覆盖会话维度） |
| 3 续问 | `test_c05_revocation_denies_history_continue_export_usage_evidence` | PASS | 撤权后 `/chat` 与 `/chat/stream` 均 403；流式在首帧之前（无 `event:`） |
| 3 拒绝非空 | 同上 | PASS | 历史回放 **403**（`details.code=TABLE_ACCESS_DENIED`），不是 200+空 |
| 4 引用/证据 | 同上 | PASS | `/evidences/by-session` 403；`/usage`、`/usage/list` 403 |
| 4 恢复 | `test_c05_regrant_restores_access` | PASS | 重新授权后历史正文再次可见（非永久锁死） |
| 4 权威不可用 | `test_c05_authority_unavailable_returns_503` | PASS | `readVersion` 故障 ⇒ 历史回放 / 导出 503，**不放行** |
| 5 无法确定范围 | `test_c05_undeterminable_scope_isolates_sql_answer` | PASS | 带 SQL 但无数据源绑定 ⇒ 该条回答隔离（正文占位、sql null） |
| 5 表级失权 | `test_c05_revoked_table_isolates_only_affected_answer` | PASS | 已授权表回答保留；失权表回答隔离 |
| 5 文档失权 | `test_c05_revoked_document_citation_is_isolated` | PASS | L3 引用对默认密级用户 ⇒ 回答与引用一并隔离 |
| 无泄漏 | `_assert_no_content_leak`（用于拒绝路径） | PASS | 拒绝响应不含正文 / 引用 / 附件地址 / 费用 / 令牌数 / SQL 列名 |

## 3. 回归（受影响的既有套件）

| 套件 | 结果 | 退出码 |
|---|---|---|
| `test_session_api` / `test_chat_history_api` / `test_doc_qa_api` / `test_wiki_api` / `test_chat_api` / `test_chat_stream_api` / `test_citation_version_anchor` / `test_model_config_api` / `test_chat_hypothesis` | **129 passed** in 232.63s（最终实现下复跑 232.55s） | 0 |
| 上述 + `test_session_guard_api` / `test_evidence_acl` / 两个 home dashboard（实现微调后复跑） | **104 passed** in 99.59s；最终实现下 **121 passed** in 124.92s（含 acceptance 17 条） | 0 |
| 其余受影响套件：`test_chat_hypothesis` / `test_citation_version_anchor` / `test_doc_qa_api` / `test_wiki_api` / `test_chat_api` / `test_chat_stream_api`（最终实现） | **81 passed** in 199.38s | 0 |
| **最终实现下合计（121 + 81，互不重叠）** | **202 passed / 0 failed / 0 skipped** | 0 |

## 4. 回填 / 回退演练（测试库合成数据）

以下证据由**最终实现**在干净测试库上重跑（2026-12-12）；批次 id 为一次性演练值。

合成数据：`bf-personal`（唯一归属）、`bf-claimed`（登记表已有归属）、
`bf-org`（两归属者同属一个组织）、`bf-conflict`（两归属者不同组织）、
`bf-unknown`（有记录无归属）、`bf-public`（公共副本）。

```bash
DATABASE_URL=...qa_metadata_test_p008 python -m scripts.session_ownership_backfill dry-run
DATABASE_URL=...qa_metadata_test_p008 python -m scripts.session_ownership_backfill apply --operator p008-drill --i-understand
DATABASE_URL=...qa_metadata_test_p008 python -m scripts.session_ownership_backfill apply --operator p008-drill --i-understand
DATABASE_URL=...qa_metadata_test_p008 python -m scripts.session_ownership_backfill rollback --batch-id <first-apply> --operator p008-drill --i-understand
```

| 步骤 | 结果（脱敏） | 退出码 | 证据 |
|---|---|---|---|
| dry-run | counts = personal 2 / organization 1 / public 1 / unknown 1 / conflict 1，total 6（= 互斥之和）；**不写库** | 0 | `evidence/p008_dryrun.json` |
| apply #1 | applied 1 / skipped 5 / conflict 0（`bf-claimed` 已是目标归属 → skipped） | 0 | `evidence/p008_apply.json` |
| apply #2（重复执行） | applied 0 / skipped 6；`bf-personal` 的 registry `change_version` 保持 1 | 0 | `evidence/p008_apply_again.json` |
| rollback（apply #1 批次） | reverted 1 / conflict 0 / skipped 0 | 0 | `evidence/p008_rollback.json` |
| 回退后归属对账 | 仅剩 `bf-public`（public）与 `bf-claimed`（claim）两行；rollback item = reverted | 0 | `evidence/p008_post_rollback.json` |

演练结论：
- 预演只读；处理前总数 = 各互斥类别之和；
- apply 只写唯一可信归属，重复执行新增/修改 0；
- 期间人工修订由 `change_version` 条件更新检出，rollback 标 conflict、不覆盖；
- 回退后守卫仍为 P0-08 严格语义（不恢复无主放行）。

## 5. 迁移可逆

```bash
DATABASE_URL=...qa_metadata_test_p008 alembic downgrade 0204   # exit 0
DATABASE_URL=...qa_metadata_test_p008 alembic upgrade head      # exit 0
DATABASE_URL=...qa_metadata_test_p008 alembic current           # 0205 (head)
```

## 6. 未执行 / 待核验

| 项 | 原因 | 关联 |
|---|---|---|
| 生产回填 apply | 任务书明确不在本包范围（生产回填需运维批准） | T04/T07/T08 交接 |
| 保留授权内历史正文的逐字重扫 | 会话级闸只判「该源仍有任一授权」；失权**具体表**的回答按消息隔离，但同一数据源仍保留授权时，历史正文里的聚合数值不逐字重算（新查询已由执行层拒绝）。属已知边界，见 `tasks.md` | C05 残余 |
| 跨进程撤权复验 | P0-07 已交付跨进程传播（T01/T06）；C05 复用其入口，不重复量化 | 已闭环 |
| Milvus 集合写入 user_id | 需 Milvus schema 变更，另包 | 搜索面长期方案 |
