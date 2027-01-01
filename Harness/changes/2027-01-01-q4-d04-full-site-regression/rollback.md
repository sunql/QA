# Q4-D04 · rollback（回退办法）

> 本包性质为归档与裁决：**无产品代码改动**（`frontend/src/**`、`backend/app/**`、迁移、菜单种子零改动）。

## 1. 本包提交回退

- 唯一改动为文档/证据/工具/截图（`docs/nav/evidence/UI-V14-FULLSITE.md`、`docs/nav/ui/shots/q4-d04/**`、`Harness/changes/2027-01-01-q4-d04-full-site-regression/**`）。
- 回退：`git revert <本包提交>`（或本地不上合即无影响）。
- 外部本地文件（不入库）：`docs/1230/.../10_UI逐视口取证.csv` 与 `06_投影与停用项复核.csv` 已被回填；如需还原为「待核对」，从 `evidence/*.filled.csv` 反查原始行（原表全部为「待核对」/空结论）。
- 运行时：本包未起常驻服务；隔离栈 8064/5214 已停止；`/tmp/q4d04_pw` 与克隆 dump 已删除；专用库 `5434/qa_metadata_test_q4d04` 可丢弃（不影响共享 5433）。

## 2. 按批次回退范围（任务书 §5；不属于本包执行，供 D08 裁决引用）

移除 `frontend/src/theme/navSampleScope.ts` 的 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 中对应批次 id（保留兼容开关与其他批次），需要时再 `git revert` 对应代码提交：

| 批 | 最小回退（样式批次 id） | 代码回退 | 回退后重验 |
|---|---|---|---|
| v34（U1） | 移除 `v34-data-center-app-center` | `git revert 4374ff62` + `git revert 2193b1f5` | 跨页入口（`/applications`、`/procurement`、`/business-objects`）；旧壳回到 72/22/默认分隔线 |
| v35（U2） | 移除 `v35-chat-knowledge` | `git revert 2841de64` | `/home`（v33）仍命中；`/chat` 等回旧壳 |
| v36（U3） | 移除 `v36-config-ops-security` | `git revert ac20e838`；`git revert 54cb7511`（V62 后端可独立） | 旧收藏 `["item.home","item.chat","item.documents"]`；`*` → `/home`；旧壳 |
| D04（本包） | —（无代码） | `git revert <本包提交>` | 无运行时影响 |

共同要求：
1. 数据/菜单零写入（三轮与本包均未写菜单表/未跑迁移）；隔离库可丢弃。
2. 回退后复核：`cd frontend && npx tsc -b` 0；对应轮次 `vitest` 定向集（见各轮 `verification.md`/`rollback.md`）。
3. 跨页入口与旧壳重验：按 `UI-V14-FULLSITE.md` §7.2；旧壳回退兼容开关为 `ENABLE_NAV_CENTERS`（默认 `false` ⇒ 404 `NAV_CENTERS_DISABLED` + 前端旧壳），**不得删除**。
