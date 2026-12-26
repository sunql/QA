# INT-07 · V1.5.2 —— 回退与恢复（T08）

## 1. 本包改了什么（回退面）

| 类别 | 文件 | 回退动作 |
|---|---|---|
| **生产代码** | **无**（`git diff` 对 `backend/app` 非 `tests/` 路径为空） | **无需回退** |
| **迁移 / 表结构** | **无**（零 DDL；head 仍 `0232` 唯一） | **无需 downgrade** |
| **公共配置 / 开关** | **无**（仅测试进程内既有开关 `WIKI_VECTOR_SYNC_ENABLED=false`、`DOCUMENT_GRAPH_CLEANUP_ENABLED=1`） | **无需回退** |
| **既有测试文件追加** | `backend/app/tests/integration/test_p0_09_v13_d07_doc.py`（+3 条 J04 V1.5.2 用例） | `git checkout -- backend/app/tests/integration/test_p0_09_v13_d07_doc.py`（或 revert 对应 commit） |
| **新增测试文件** | `backend/app/tests/integration/test_v15_int_07_permission_matrix.py`（4 条） | `git rm`（或 revert 对应 commit）；**不影响生产行为** |
| **归档目录** | `Harness/changes/2026-12-27-v152-int-07/` | 纯文档，随分支回退 |
| **测试库** | `qa_metadata_test_v152_d1@5434`（专用可销毁） | `DROP DATABASE IF EXISTS qa_metadata_test_v152_d1;`（可选） |

⇒ **本包的回退 = 删/还原 2 个测试文件 + 归档目录**。
**不存在需要「关闭生产交付入口 / 失效生产缓存与下载句柄」的情形**（本包零生产改动、零新入口）。

## 2. 隔离环境内的「关闭交付入口 / 缓存 / 下载句柄」证据（C08）

| 动作 | 证据（同版复跑） | 结论 |
|---|---|---|
| 交付前撤权（导出） | `test_p0_09_batch1_recheck.py::test_x02_*`；`test_p0_07_v13_d05.py::test_d05_03d`：403 `TABLE_ACCESS_DENIED`、响应体 0 字节、无 `%PDF` | 旧件不交付 |
| 下载句柄失效（证据领取） | `test_p0_07_v13_d05.py::test_d05_03c`：窗口内撤权 ⇒ `TableAccessDenied`；`consumed` 保持 `False`（不被后续捡走） | 下载句柄失效、不重复消费 |
| 缓存失效 | `test_v14_ont06_cache_revocation.py`：撤 B 后 `bumpPolicyVersion` ⇒ 旧缓存条目不再命中；同参新查询按当前范围重算 | 缓存键含身份+策略版本 |
| 流式/Agent 步后续 | `test_p0_07_v13_d05.py::test_d05_03b/03e`：下一分段/一步前权威复核 ⇒ 撤权即拒；单帧后边界见 D-07 | 分段屏障生效；单帧策略待决 |
| 恢复后重跑正反例 | `test_v14_d06_history_ownership.py::test_d06_03/04`：恢复授权后 200、五面（消息/列表/用量/续问/导出）一致；不伪造历史指纹 | 恢复按最新策略重判 |
| 撤权与审计保留 | 上述测试全部不改/不删既有 `audit_log` / `learning_feedback` / `created_by_user_id`；`test_document_delete_v2_shadow.py` 验证被拒删除不写 DELETE 审计行、放行写 actor | 审计与最新撤权保留 |

## 3. 若结论被质疑或口径变更（恢复路径，不是代码回退）

| 情形 | 恢复动作 | 复验条件 |
|---|---|---|
| J04 裁决为「保留获准事实 + 授权重算」 | 按 `J04-decision.md` 选 B：另立改包补响应契约与重算校验；以新断言替换 `test_j04_v152_only_revoke_original_whole_isolates_cited_history` 的「数字不展示」断言 | 复跑 `test_p0_09_v13_d07_doc.py` + `test_p0_09_t02_visible_history.py` + #287 同题（`V15-ORG-A`） |
| D-02/D-03/D-04/D-05/D-06/D-07/D-B6-04 裁决 | 按裁决改对应哨兵用例断言并同步 `permission-matrix.csv` / `G1.md` | 对应文件 + 11 项矩阵复跑 |
| 上游代码变动（#286/#287/#290 或后续合并） | 同版复跑本包全部复跑套件（见 `verification.md` §2） | 全部 exit 0；失败集合与基线对差 |
| 怀疑越权/泄露 | **立即停止受影响入口**（会话历史/导出、证据下载领取、Agent 运行读取、开放 API）；失效错误缓存与下载句柄；**保留当前撤权与审计**（不得回退权限、不得删历史、不得关测试） | 恢复后重跑：11 项矩阵 + 本包新增 7 节点 + 健康检查；记录审计与最新撤权 |
| 生产观测 | 只读核对；**禁止在生产试删、禁止用写操作构造撤权/复制场景** | 见 `prod-pending.md` 各行复验条件 |

## 4. 复跑命令（证据可复现）

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v152-d1/backend
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_d1' \
TEST_NEO4J_URI='bolt://localhost:7688' \
MILVUS_TEST_DB_NAME='qa_v152_d1' \
MILVUS_URI='http://127.0.0.1:19531' \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p0_09_v13_d07_doc.py \
  app/tests/integration/test_v15_int_07_permission_matrix.py \
  app/tests/integration/test_v15_int_07_int05_rejection.py \
  app/tests/integration/test_v15_int_07_run_visibility.py \
  app/tests/integration/test_v15_int_07_wiki_audit.py \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/integration/test_p0_09_t02_visible_history.py \
  app/tests/integration/test_p0_09_t03_public_example.py \
  app/tests/integration/test_p0_09_v13_d07_scope.py \
  app/tests/integration/test_p0_09_batch1_recheck.py \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/integration/test_p103_t02_legacy_baseline.py \
  app/tests/integration/test_v14_d07_layers.py \
  app/tests/integration/test_v14_ont06_cache_revocation.py \
  app/tests/integration/test_v14_a03_citation_export_and_revoke.py \
  app/tests/integration/test_v14_d06_history_ownership.py \
  app/tests/integration/test_p0_07_v13_d05.py \
  app/tests/integration/test_session_guard_api.py \
  app/tests/integration/test_document_delete_v2_shadow.py \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/integration/test_ontology_join_api.py \
  app/tests/integration/test_semantic_release_route_auth.py \
  app/tests/integration/test_data_permission_api.py \
  app/tests/integration/test_v14_d08_tool_disable_matrix.py \
  app/tests/integration/test_agent_orchestration_worker_claim.py \
  app/tests/integration/research/test_v14_c03_research_task_lease.py \
  app/tests/integration/test_v15_int03_fusion.py
```

⚠️ pytest **必须串行**（同机多个 worktree 并行）；用 `/tmp/qa_pytest_lock.py` 包装。
⚠️ 禁止把 `TEST_DATABASE_URL` 指向 5433 `qa_metadata`；库名必须 `qa_metadata_test_*` 回环。
