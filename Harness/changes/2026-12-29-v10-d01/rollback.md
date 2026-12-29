# D01 · 隔离环境与真实验收授权准备 · rollback

## 1. 变更性质（回退范围）

本包只新增 `Harness/changes/2026-12-29-v10-d01/` 文档、工具与证据；**无业务代码、无迁移、
无 CI/权限/阈值/i18n 改动**。隔离环境侧的写动作仅限：
- 新建 PG 库 `5434/qa_metadata_test_d01` 并迁移到 `0234`（隔离测试实例）；
- 在隔离库内开通隔离测试身份/组织/角色/菜单授权、数据源 `d01_mysql_demo_ro` 与表级授权；
- 新建 Milvus 逻辑库 `qa_d01`；
- 启动隔离后端（18001）与隔离前端（5181）。
**未写 `5433 qa_metadata`、未写生产、未触碰他人环境、未改他人库。**

## 2. 回退步骤（需管理员授权后执行）

| 步骤 | 动作 | 备注 |
|---|---|---|
| R1 停止隔离进程 | 停止 `127.0.0.1:18001`（worktree d01 backend uvicorn）与 `localhost:5181`（vite） | 按端口/PID 精确停止，勿停共享栈 8000/5173 或他人 18000/5180 |
| R2 撤销临时凭证 | 删除仓外 `/tmp/qa_d01/d01.env`、`/tmp/qa_d01/admin.token`、`/tmp/qa_d01/login.out`；如需保留环境则轮换 6 个隔离身份口令 | `/tmp/qa_d01/d01.env` 权限 0600、不提交；销毁临时凭证需管理员授权 |
| R3 撤销/删除隔离数据 | 管理员授权后 `DROP DATABASE qa_metadata_test_d01`（PG 5434）；Milvus 删除逻辑库 `qa_d01` | 仅限 D01 专属；**禁止**动 `5433 qa_metadata`、`qa_metadata_test_ui06`、`dev12`、`dev1820` |
| R4 MySQL 只读账号 | `wms_demo` 上 `qa_readonly` 若为本环境临时开通，由管理员撤销 `SELECT` 或删账号；脚本参考 `scripts/db-readonly-account-setup.sql` | 不自行扩权/删账号；撤销需管理员授权 |
| R5 本地工作树 | 移除 worktree 软链 `frontend/node_modules`（符号链接，未提交）；必要时 `git worktree remove .worktrees/d01` | 不影响主检出目录 |
| R6 分支回退 | 本分支只含新增文档目录；可直接关闭分支/删除提交（未合并前不退 main） | 未开 PR、未合并 |
| R7 证据保留 | **保留** `Harness/changes/2026-12-29-v10-d01/` 与历史 R17/R18/R19/R20 原文件 | 证据原貌只读，不随环境销毁删除 |

## 3. 身份级撤权/回滚（隔离环境内，已实测）

详见 `deliverables/role-permission-matrix.md` §3：
- 角色绑定撤销：`PUT /api/v1/users/{id}/roles {"roleIds":[]}`；回滚重新绑定 roleId。
- 角色+组织撤销：同时 `PUT /api/v1/users/{id}/organizations {"organizationIds":[]}`；回滚还原两者。
- 表级授权撤销：`PUT /api/v1/data-permissions/roles/{roleId} {"datasourceId":1,"fullAccess":false,"tables":[]}`；
  回滚还原 `fullAccess:true` + 原表清单（采购 3 表 / 法务子集 1 表）。
- 管理员：唯一 admin 守卫拦截“移除最后一个 admin”；回滚先恢复甲/乙之一。

## 4. 不可回退/需保持的状态

- 共享 5433 `qa_metadata`：本包未写入，无需回退；只读观察到 head `0234`（version 行数 1）。
- 生产环境：未触碰，无需回退。
- 历史证据（R13/R17/R18/R19/R20）：保持原貌；本包新增 `r18-ledger-hooks.csv` 为覆盖表，不改原 CSV。
- 审批状态：全部为真实读取/派生；无授权变更，无需回退。
