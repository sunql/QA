# INT-07 · V1.5 —— 回退与恢复

## 1. 本包改了什么（回退面）

| 类别 | 文件 | 回退动作 |
|---|---|---|
| **生产代码** | **无**（`git diff --stat` 对 `backend/app` 非测试路径为空） | **无需回退** |
| **迁移** | **无**（零 DDL / 零新表 / 零新列）⇒ head 仍为 **0225（唯一）** | **无需 downgrade** |
| **公共配置 / 开关** | **无**（测试里用 `WIKI_VECTOR_SYNC_ENABLED=false` 只在本进程内） | **无需回退** |
| **新增测试文件** | 3 个 `backend/app/tests/integration/test_v15_int_07_*.py` | `git rm` 三个文件即可；**不影响任何生产行为** |
| **归档目录** | `Harness/changes/2026-12-22-v15-int07/` | 纯文档，随分支走 |

⇒ **本包的回退 = 删掉 3 个测试文件 + 归档目录**。**不存在**需要「关闭受影响交付入口」的情形
（没有生产行为被改动 ⇒ 没有新增交付入口 ⇒ 没有新增缓存/下载句柄）。

## 2. 若本包的**结论**被质疑时的恢复路径（不是代码回退）

| 情形 | 恢复动作 | 复验条件 |
|---|---|---|
| 口径变更（D-01～D-07 任一被裁决） | 改动**对应**的固化用例断言（`new-cases.csv` 标注了「口径哨兵」的那几条），并同步 `J01-J08.csv` / `g1-checklist.md` 的决策状态 | 复跑该文件 + 11 项矩阵判据 |
| 上游代码变动（A/B/C 线合并后） | 本包用例**同版复跑**（§3 命令） | 全部 exit 0；失败集合与基线对差 |
| CI 基线重算后失败集合变化 | 按 `Harness/changes/2026-12-16-v13-b03-p0-06/` 的失败集合对差口径判定 | **不得**把基线失效当净新增（见 D07 台账「为什么必须重算」） |
| 怀疑越权 | **立即停止受影响入口**（对外 REST / MCP / 导出 / Agent 运行读取面），隔离错误缓存与下载件，**保留最新撤权与审计** | 恢复后重跑：11 项矩阵 + 本包 13 条新增 + 健康检查 |
| 生产观测窗口 | 只读核对；**禁止**在生产用写操作构造撤权/复制/删除场景 | 见 `prod-pending.csv` 每行的「只读复跑命令」 |

## 3. 撤权与审计的保留（任务书 §6.3）

- 本包**未执行任何撤权**（隔离库内的撤权仅在测试事务内，测试结束 TRUNCATE）。
- 本包**未删除任何审计记录**；`audit_log` / `learning_feedback` 的写入与回退都在测试库内。
- 若真实环境出现越权：**不得**通过退回宽松权限、删除历史或关闭测试规避（总控 §6.4.4）。

## 4. 复跑命令（本包全部证据可一键复现）

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v15-d/backend
uv sync --frozen --extra dev
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v15d"
export DATABASE_URL="$TEST_DATABASE_URL"          # ⚠️ alembic 读 DATABASE_URL，TEST_DATABASE_URL 无效
export TEST_NEO4J_URI=bolt://localhost:7688
export MILVUS_TEST_DB_NAME=qa_v15d
export MILVUS_URI=http://127.0.0.1:19531            # 死端口；本包不需要真实 Milvus
.venv/bin/python -m alembic upgrade head            # ⇒ 0225（唯一 head）

python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_d07_layers.py \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/integration/test_p0_09_t02_visible_history.py \
  app/tests/integration/test_p0_09_t03_public_example.py \
  app/tests/integration/test_p0_09_v13_d07_scope.py \
  app/tests/integration/test_p0_09_v13_d07_doc.py \
  app/tests/integration/test_p0_09_batch1_recheck.py \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/integration/test_v14_a03_citation_export_and_revoke.py \
  app/tests/integration/test_v14_ont06_cache_revocation.py \
  app/tests/integration/test_v14_d06_history_ownership.py \
  app/tests/integration/test_v14_d08_tool_disable_matrix.py \
  app/tests/integration/test_agent_orchestration_worker_claim.py \
  app/tests/integration/research/test_v14_c03_research_task_lease.py \
  app/tests/integration/test_p0_07_v13_d05.py \
  app/tests/integration/test_session_guard_api.py \
  app/tests/integration/test_p0_08_c05.py \
  app/tests/integration/test_v15_int_07_run_visibility.py \
  app/tests/integration/test_v15_int_07_wiki_audit.py \
  app/tests/integration/test_v15_int_07_int05_rejection.py
```

⚠️ pytest **必须串行**（同机另有会话在跑 pytest）⇒ 用 `/tmp/qa_pytest_lock.py` 包装。
