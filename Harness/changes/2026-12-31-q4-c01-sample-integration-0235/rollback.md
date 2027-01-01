# Q4-C01 · rollback ｜ 样板集成补验与 0235 回归

> 本包**零产品代码改动、零迁移改动、零 CI 面改动、零 5433 写入** ⇒ 回退面仅限
> ① 停止本包隔离栈；② 本包证据文件（移除/保留均可）；③ 隔离测试库（可丢弃）。

## 1. 产品侧回退

- **无产品变更 ⇒ 无需产品回退**。`frontend/src/**`、`backend/app/**`、`alembic/versions/**`、`.github/**` 均未改。
- 本包未合并、未 push、未开 PR；如需撤销本包结论 → 回退本包提交即可（证据目录 + 五份 `docs/nav/evidence/UI-V0*.md` + `docs/nav/ui/shots/q4-c01-0235/` + `docs/nav/ui/run-q4-c01-0235.json`）。

## 2. 隔离栈与测试库

### 2.1 暂停隔离栈（可随时复起）

```bash
# 本包端口：8041（后端）/ 5191（前端），独占，不影响共享栈
kill "$(lsof -ti tcp:8041)" "$(lsof -ti tcp:5191)" 2>/dev/null || true
```

- 共享栈（8000/5173/5433）**未被本包启动/重建/写入**，无需回退。

### 2.2 隔离库数据复原（如需要）

- 专用库：`localhost:5434/qa_metadata_test_q4c01`（本包独占；**不是**共享 5433）。
- 复原到本包初始状态（0235 存量克隆）：
  1. `DROP DATABASE IF EXISTS qa_metadata_test_q4c01; CREATE DATABASE qa_metadata_test_q4c01;`
  2. `pg_dump -h localhost -p 5434 -U qa_user -d qa_metadata_test_q4c07 | psql -h localhost -p 5434 -U qa_user -d qa_metadata_test_q4c01`
  3. 如需要本包种子：`Q4C01_PASSWORD=*** backend/.venv/bin/python tools/q4c01_setup.py`
- 本包执行过的写操作（全部仅在隔离库）：
  - 三合成身份 `q4c01_admin/user/noauth`（users / user_roles / permission_grant / data_permission_asset_grant）；
  - 3 个 B02 对象 + 3 个头表类（`B02OBJ01/02/03`、`B02HeaderA/B/C`）+ 1 条附域；
  - 6 个 `q4c01-*` 语义发布与关系行；撤权实验后**已重跑 setup 恢复**（列表 11 / 详情 200）。
- 专有库可整体丢弃，无生产影响。

### 2.3 撤权实验的复原记录

- `q4c01_user`：资产授权 8 行被 `q4c01_asset_grant.py revoke` 删除 → 已由 `q4c01_setup.py` 重新授予；
  菜单直授被 `PUT /users/{id}/permissions {menuCodes: []}` 清空 → 已由 `q4c01_setup.py` 恢复 12 码。
- 复核：`evidence/04-user-noauth-revoke.json` → `findings.revoke.restored`（listStatus 200 / listCount 11 / detailStatus 200）。

## 3. 失败现场与状态保留

- 采集器修正记录（N1–N4）保留在 `verification.md` §6；旧截图与新截图均保留（新目录，不覆盖）。
- 后端原始 SQL 日志（17MB，含 SQL echo）**已删除**，仅留脱敏摘录 `logs/backend-8041-excerpt.log`（不含口令/token/hash）。
- 旧证据只读文件（`UI-V15.md` / `v13-after/**` 等）未被修改。

## 4. 回退验证清单

| 项 | 状态 |
|---|---|
| 产品代码 diff 为空 | ✅ |
| 5433 写入 = 0 | ✅（`00-env-snapshot.json` 前后一致） |
| 旧截图 md5 未变 | ✅（未触碰 `docs/nav/ui/shots/v13-after/**`） |
| 隔离库撤权状态已恢复 | ✅ |
| 隔离栈可一键停止 | ✅（§2.1） |
