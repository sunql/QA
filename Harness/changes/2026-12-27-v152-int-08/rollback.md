# B5 · INT-08 性能、门禁及候选恢复 · rollback

## 1. 默认值恢复（零迁移、零业务默认变更）

本包不改业务默认值；恢复目标即代码默认：

| 项 | 恢复后 | 方式 |
|---|---|---|
| PG 清理策略 | `QA_TEST_PG_RESET=full` | 取消环境变量或显式设 `full`，重启测试进程 |
| Wiki 批量向量删除 | `WIKI_BATCH_VECTOR_DELETE_ENABLED=false` | 取消环境变量或显式设 `false`，重启相关进程 |
| Wiki 向量同步总开关 | `WIKI_VECTOR_SYNC_ENABLED=true` | **保持开启**（不得为提速关闭） |
| 隔离资源 | 不共享四组库/集合 | 四组实验才需要独立服务；默认单组测试用各自独占库 |

## 2. 恢复核对步骤

```bash
# 1) 清除实验开关，保留向量同步主开关
unset QA_TEST_PG_RESET WIKI_BATCH_VECTOR_DELETE_ENABLED
export WIKI_VECTOR_SYNC_ENABLED=true

# 2) 守卫核对有效默认（期望 exit 0 / ok=true）
python3 scripts/ci/b03_experiment_guard.py restore-check --json
#   selective 或关闭向量同步 ⇒ exit 2（拒绝继续实验/启用）

# 3) 重启测试/服务进程后，在独占测试库复跑关键正反例（真实 PG + 真实 Milvus）
cd backend
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v152_b5' \
MILVUS_TEST_DB_NAME='qa_v152_b5' MILVUS_URI='http://127.0.0.1:19530' WIKI_VECTOR_SYNC_ENABLED=true \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_b03_pg_reset.py \
  app/tests/integration/test_b03_wiki_vector_delete.py \
  app/tests/integration/test_p0_02_v13_real_milvus.py
```

核对面：PG 下一主键/序列、审计（逐实体 DELETE）、单删与批删、真实向量删除、检索孤儿保护、
失败恢复；记录退出码与失败/跳过集合，不写 0。

## 3. 回退演练（D→C / D→B / D→A）

- `D→C`：关闭 `selective`（回 `full`），保持 `WIKI_BATCH_VECTOR_DELETE_ENABLED=true`；
- `D→B`：关闭 `WIKI_BATCH_VECTOR_DELETE_ENABLED`，保持 `selective`；
- `D→A`：恢复 `full` + `false`（默认）；
- 每次重启相关进程 → `restore-check`/`group --json` 核对有效开关 → 复跑 PG 下一主键/审计、单删/批删、搜索与故障恢复用例。
- **本轮未执行完整 D→C/D→B/D→A 演练**（无四组隔离服务，C04 阻塞）；默认恢复与 `restore-check` 已本地实测。

## 4. 向量残留处理（不自动重删）

- 回退批量优化不会自动修复历史孤儿向量；只读对账：
  `DATABASE_URL=... MILVUS_URI=... MILVUS_DB_NAME=... .venv/bin/python scripts/audit_wiki_vector_orphans.py --json`
  → `orphan_with_delete_audit` / `rebuilt_review` / `orphan_without_audit` 分类；
  同 ID 重建或时间戳不确定 ⇒ `rebuilt_review` 交人工/C 线，**禁止盲目重删**，**不得回放原批删请求**。
- M3.3 检索安全保护与批量开关解耦：回退优化时保持保护生效。

## 5. 本包产物回退

- 本包**不新增/不修改生产代码与迁移**（若 verification §6 采纳用例可见性修复，仅改测试文件）：
  回退 = `git revert <本分支提交>`；测试回到原状，断言与门槛不变。
- 未改 `baseline.csv`、`.github/ci-core-test-set.json`、CI 分片/超时/门槛 ⇒ 无 CI 配置回滚项。
- 恢复演练临时库已删除（`DROP DATABASE ... qa_metadata_test_v152_b5_restore`）；隔离 Milvus 逻辑库 `qa_v152_b5` 由测试使用，不触碰 `default` 库。

## 6. 回退判定

任何数据残留、序列漂移、误删、新越权、错误吞没或未知状态误判为成功 ⇒ 立即保持默认（`full`/`false`/向量同步 `true`），
停止对应路径并登记；不得删除失败记录或降低测试门槛。
