# D06 · V1.4 —— 回退方案与回退验证

## 1. 可回退面

本包**零生产代码改动**（`backend/app` 仅新增测试文件）：

| 面 | 是否改动 | 回退动作 |
|---|---|---|
| 生产代码（`backend/app` 非测试路径） | **否** | 无需回退（无新增授权例外，无角色，无迁移，无 DDL） |
| 新增测试文件 `backend/app/tests/integration/test_v14_d06_history_ownership.py` | 是 | `git revert <test-commit>`（或删文件） |
| 归档目录 `Harness/changes/2026-12-17-v14-d06/` | 是 | `git revert <archive-commits>` |
| 专用测试库 `qa_metadata_test_v14d06` 合成样本 | 是（仅隔离库） | 重跑 `d06_sample_drill.py seed`（TRUNCATE + 重种）或删库重建 |
| 生产存量 / 生产权限 / 生产角色 | **未触碰** | 不适用（**禁止**批量重写生产历史） |

## 2. 回退验证（任务书 §6：关闭新增授权例外，恢复隔离样本）

- **新增授权例外**：无 ⇒ 无可关闭的例外；本包所有读取面与基线 `5f6e6e99` 逐字一致
  （`session_guard.py` / `history_visibility.py` / `session_fork_service.py` 未改）。
  验证：`git diff 5f6e6e99 -- backend/app/api/v1/session_guard.py backend/app/services/history_visibility.py backend/app/services/session_fork_service.py` 为空。
- **恢复隔离样本（隔离副本演练的 rollback 实测）**：
  1. 回填批次 `0eade4c9-7d2f-4d15-8994-354ceb8d0d4e`（apply #1，applied=4 / skipped=4）；
  2. 人工修订 `v14d06-normal-2`：`user_id='d06-outside'`, `change_version=2`（`evidence/manual-revise.txt`）；
  3. `rollback --batch-id 0eade4c9-… --operator d06-drill --i-understand` ⇒
     **reverted=3, conflict=1, skipped=0**（批次 `cc924e06-a554-44c9-83d6-7211cb6deb53`，`evidence/rollback.json`）；
  4. 回退后对账（`evidence/ownership-after-rollback.txt`）：
     - 3 条 backfill 登记行**被删除**（`07a4376f0d41` / `73f80b09ed45` / `63472a725ecc`）；
     - 人工修订行**保留**且标 conflict（`806e84de76f3|d06-outside|backfill|v2`）；
     - 混合 / 无主会话始终无登记行（不恢复 fail-open）；
  5. 回退后只读预演（`evidence/dry-run-after-rollback.json`）：五类计数
     `personal 4→3、conflict 1→2、organization 1、unknown 2`（`v14d06-normal-2` 因保留的
     登记归属与消息归属不同 ⇒ 变为混合冲突态，符合「保留人工修改并登记冲突」语义）。

## 3. 回退步骤（如需在其它环境复现）

```bash
# ① 回退本包提交（测试 + 归档）；生产代码无改动
cd <repo-root>
git revert --no-edit <d06-commits...>

# ② 隔离测试库恢复样本（仅测试库；护栏要求库名恰为 qa_metadata_test_v14d06）
cd backend
source <隔离环境变量>   # TEST_DATABASE_URL=.../qa_metadata_test_v14d06 @5434
PYTHONPATH=$PWD .venv/bin/python \
  ../Harness/changes/2026-12-17-v14-d06/tools/d06_sample_drill.py seed \
  --manifest ../Harness/changes/2026-12-17-v14-d06/evidence/sample-manifest.json
```

## 4. 生产回退约束

- 本包未部署、未连生产、未改生产任何行；
- 若未来依据本包建议做生产「缺依赖隔离」变更，须另开变更并**禁止批量重写生产历史**
  （不得回填伪造指纹；回退只能恢复到变更前行为并保留审计记录）。
