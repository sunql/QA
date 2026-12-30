# V1.0 A01 · rollback

## 1. 产品代码 / 配置 / 数据

- **产品代码零改动**：本分支相对 `origin/main`（`d3d6731a`）只新增
  `Harness/changes/2026-12-29-v10-a01-ui-nav-visual/`（六件套 + tools + evidence）。
- **未修改**：`frontend/src/**`、`backend/app/**`、`frontend/src/i18n/*.ts`、`backend/alembic/versions/**`、
  菜单配置、权限/阈值/CI、`docs/nav/**` 历史证据。
- **未写入**：`5433 qa_metadata`、生产环境、共享栈 `5173/8000`、他人隔离环境 `5180/18000`；
  D01 库 `qa_metadata_test_d01` 仅早期正常登录尝试（会话记录），未执行菜单/业务数据/结构修改。
- 唯一写入是 A01 **自建隔离库**：PG `5434 / qa_metadata_test_a01`（+ pytest 库 `qa_metadata_test_a01_pt`）。

## 2. 代码回退

- 关闭/撤销分支即可：
  ```sh
  git worktree remove .worktrees/a01      # 视需要保留证据时先归档 Harness/changes/ 目录
  git branch -D feat/a01-ui-nav-visual
  git push origin --delete feat/a01-ui-nav-visual   # 仅当已推送且需撤回
  ```
- 本包无迁移/权限/i18n 变更，无需数据回滚或发布回滚步骤。

## 3. 环境清理（临时进程与隔离库）

> 采集结束后已停止本包临时进程（18002/18003/5182/5183）；隔离库保留供复检，不需要时可按此清理：

```sh
# 1) 停止本包独占端口（绝不 kill 5173/8000/5180/18000/18001/5433）
for p in 5182 5183 18002 18003; do
  pid=$(lsof -nP -iTCP:$p -sTCP:LISTEN | awk 'NR>1{print $2}' | head -1)
  [ -n "$pid" ] && kill "$pid"
done
# 2) 删除 A01 隔离数据库（5434 测试实例）
psql -h localhost -p 5434 -U qa_user -d postgres -c 'DROP DATABASE IF EXISTS qa_metadata_test_a01'
psql -h localhost -p 5434 -U qa_user -d postgres -c 'DROP DATABASE IF EXISTS qa_metadata_test_a01_pt'
```

- 临时 launcher 脚本：`/tmp/a01_start_backend.sh`、`/tmp/a01_start_legacy_backend.sh`、
  `/tmp/a01_start_frontend.sh`、`/tmp/a01_start_legacy_frontend.sh`、`/tmp/a01_run_pytest.sh`（仓外，可删）。
- 证据目录保留在 git 分支内，复检可重跑 `tools/a01_verify_nav_visual.mjs`（需按 `verification.md` §1 重新起隔离栈）。

## 4. 回退验证

- 回退后 `git diff origin/main..HEAD -- frontend backend` 应为空（除 `Harness/changes/` 外无文件）。
- 无共享栈/生产副作用：`5433` 无写入、共享镜像未重建。
