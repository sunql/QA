# INT-08 · B03-QA 性能归因与发布恢复 · rollback

## 1. 默认值恢复（零迁移、零业务代码）

本包**不改变**任何业务默认值：

| 项 | 恢复后（也是代码默认） | 恢复方式 |
|---|---|---|
| PG 清理策略 | `QA_TEST_PG_RESET=full` | 取消环境变量或显式设 `full`，重启测试进程 |
| Wiki 批量向量删除 | `WIKI_BATCH_VECTOR_DELETE_ENABLED=false` | 取消环境变量或显式设 `false`，重启相关测试/服务进程 |
| Wiki 向量同步总开关 | `WIKI_VECTOR_SYNC_ENABLED=true` | **保持开启**（不得为提速关闭） |

> 若当前使用了实验组配置（如 `selective` / `true`），回退即切回上表默认；
> 不需要数据库迁移回滚，不改 CI 分片算法、超时或门槛。

## 2. 恢复核对步骤

```bash
# 1) 清除实验开关，保留向量同步主开关
unset QA_TEST_PG_RESET WIKI_BATCH_VECTOR_DELETE_ENABLED
export WIKI_VECTOR_SYNC_ENABLED=true

# 2) 守卫核对恢复后有效默认（期望 exit 0 / ok=true）
python3 scripts/ci/b03_experiment_guard.py restore-check --json

# 3) 重启测试进程（本机 pytest 无需常驻；若有本地服务进程则重启）
# 4) 在独占测试库复跑关键正反例（真实 PG + 真实 Milvus，经串行锁）
cd backend
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_b03_pg_reset.py \
  app/tests/integration/test_b03_wiki_vector_delete.py
```

核对面：PG 下一主键/序列、审计（逐实体 DELETE）、单删与批删、真实向量删除、
检索孤儿保护、失败恢复；记录退出码与失败/跳过集合，不写 0。

## 3. 回退演练（D→C / D→B / D→A）

- 在隔离实验环境分别执行：
  - `D → C`：仅关闭 `QA_TEST_PG_RESET` 的 `selective`（回 `full`），保持 Wiki 批量开关不变；
  - `D → B`：仅关闭 `WIKI_BATCH_VECTOR_DELETE_ENABLED`，保持 `selective`；
  - `D → A`：恢复 `full` + `false`（默认）。
- 每次重启相关进程 → `restore-check`/`group --json` 核对有效开关 → 复跑 PG 下一主键/审计、
  单删、批删、搜索与故障恢复用例。
- 本轮**未执行**完整 D→C/D→B/D→A 演练（无四组隔离服务，见 `summary.md` 阻塞清单）；
  默认恢复与 `restore-check` 已本地实测。

## 4. 向量残留处理（不自动重删）

- 回退批量优化**不会**自动修复历史孤儿向量。
- 只读对账：`DATABASE_URL=... MILVUS_URI=... MILVUS_DB_NAME=... .venv/bin/python scripts/audit_wiki_vector_orphans.py --json`
  - 输出 `orphan_with_delete_audit` / `rebuilt_review` / `orphan_without_audit` 分类；
  - 同 ID 重建或时间戳不确定 ⇒ `rebuilt_review`，交人工/C 线核对，**禁止盲目重删**；
  - **不得回放原批删请求**；不提供无条件自动重试。
- M3.3 检索安全保护与批量开关解耦：回退优化时保持保护生效（PG 已删页面不回退旧向量快照）。

## 5. 回退判定

- 任何数据残留、序列漂移、误删、新越权、错误吞没或未知状态误判为成功 ⇒ 立即保持默认
  （`full` / `false`），停止对应路径并登记；不得删除失败记录或降低测试门槛。
