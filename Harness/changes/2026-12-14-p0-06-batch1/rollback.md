# P0-06 第一批（V1.2）— rollback.md

## 1. 本批的「回退」面

本批**没有改任何代码 / CI 配置 / 数据库结构**（只新增了 `Harness/changes/2026-12-14-p0-06-batch1/`
下的核对记录与 `baseline.csv`）。⇒ 回退 = 删除该目录（或 `git revert` 本批的文档提交），
无需恢复应用 / 数据库 / 配置。

## 2. 测试环境的清理（可销毁的专用库）

| 资源 | 操作 |
|---|---|
| `qa_metadata_test_p006`（本批专用测试库） | 用完可 `DROP DATABASE qa_metadata_test_p006`；未动共享库 `qa_metadata_test` |
| Neo4j 测试实例 | 未写入业务数据（gate 单测不依赖 Neo4j 内容） |

## 3. 恢复核对

- 若需从本批状态回到起点：`git checkout origin/main`（`898105f4`），工作树只有未跟踪的
  `docs/`（用户文档，不动）。
- 已核对：本批分支 HEAD = `origin/main` + 一个文档提交（无 `backend/` / `.github/` 文件变更）
  ⇒ 应用回退前后行为完全一致。

## 4. 遗留风险

| 风险 | 处置 |
|---|---|
| 本地共享库 `qa_metadata_test` 的 alembic_version 是 `0212`（来自未合入的 T04 分支） | 与 main 基线（0210）不一致；用专用库 `qa_metadata_test_p006` 规避。T04 合并后即一致 |
| gate job 日志 404 | 已记「待核」；Check Run summary 已足以判定 #602 为 `CI_SURFACE_CHANGED` |
