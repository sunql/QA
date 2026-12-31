# Q4-B04 · rollback（联合候选锁定与三轮 CI）

## 1　本包改了什么

**只有文档/证据**（无产品代码、无迁移、无 CI/基线文件、无镜像、无配置、无数据库写入）：

| 提交 | 内容 | 可回退性 |
|---|---|---|
| `d1cdc8ea` | `Harness/changes/2026-12-31-q4-b04-candidate-lock/K清单.md` | 删文件即可 |
| 本目录其余提交 | 六件套 + `artifacts/` | 删目录即可 |

## 2　回退步骤

```bash
# 在分支 feat/q4-b04-candidate-lock 上（不推 main 的前提下）
git revert --no-commit <本包证据提交>   # 或直接：git rm -r Harness/changes/2026-12-31-q4-b04-candidate-lock/
git commit -m "revert(q4-b04): 回退 B04 证据（无产品改动）"
```

- 不影响 main、不触发 CI（未 push）；无数据库/迁移/权限回滚面。
- 三轮 CI 只是对既有 run `52962902434` 的 `gh run rerun` 观测，**没有改变仓库内容**；
  回退证据不会撤销 GitHub 上的 attempt 记录（记录本身保留，属历史）。
- **若后续 K 被重锁**（任务书 §5）：
  > 改动纳入候选时重新定版，按影响补验；评分或安全变更重跑正式矩阵。
  - 任何**晚于 `e3255fdb` 的新提交**纳入候选 ⇒ K 重锁（重取 SHA/镜像/依赖/开关）并**重新执行同 SHA 三轮**；
  - 评分或安全相关变更 ⇒ 重跑正式矩阵（A05/A06 等由主责包执行）；
  - UI 全站迁移（U1–U4）晚于 K ⇒ 保持独立验证或重锁后复验，不能宣称旧 K 包含新 UI。

## 3　未做回退演练的面（说明）

- 本包未构建/替换任何镜像，故无镜像回退项；共享栈镜像维持原状（后端 `9e55e022a071`、前端 `da2a4f9626e0`）。
- 本包未写 5433；隔离库 `qa_metadata_test_q4b04` 仅有只读查询，无写入可回退。
- 本包未改 `.github/ci-core-test-set.json` / CI 基线 `baseline.csv`，故无基线回退项。
