# Q4-C04 · rollback

## 1　本包改了什么（回退面）

| 类别 | 内容 | 回退办法 |
|---|---|---|
| **样式批次** | `frontend/src/theme/navSampleScope.ts`：登记并启用 `v34-data-center-app-center` | **按批次撤销启用清单**（任务书 §5）：从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除 `"v34-data-center-app-center"` ⇒ 数据中心 / 应用中心路由立刻回到旧壳变量（72/22/无透明分隔线）；v31/v32/v33 与未迁移页不受影响。**无需回滚代码、不改菜单持久化数据** |
| **局部导航去重** | `CenterSecondaryNav.tsx`（删侧栏 workspace 渲染块）、`navigationSlots.tsx`（移除 `applicationWorkspace` 槽与默认注册）、删除 `ApplicationWorkspaceSlot.tsx` | `git revert 2193b1f5`（连同测试一起回退；恢复旧侧栏行为与旧断言） |
| **页面模板对齐 / 设计面收口** | `AiApplicationsPage.tsx`（PageHeader + authDenied）、`ProcurementCopilotPage.tsx`、`ProcurementAgentCatalogPage.tsx`、`ProcurementPendingDeliveryPage.tsx` | 同上（`git revert 2193b1f5`）；如仅回退设计面收口，单独还原 `AiApplicationsPage.tsx` 到 `b8305d86`（PageHeader 保留需手改） |
| **V07 补齐** | `ProcurementChasePage.tsx`（PageHeader + `common.actions`）、`chasePageDirtyMarker.test.tsx` | `git revert 4374ff62`（独立提交，可单独回退） |
| **测试** | 新增/更新 8 个测试文件 | 与实现同批回退（否则测试口径与实现不一致） |
| **隔离库/服务** | `5434/qa_metadata_test_q4c04` 的克隆 + `q4c04_*` 身份 + 2 合成对象；后端 8061 / 前端 5211 | 本包独占；服务取证后已停；共享栈 5433 **零写入**，无需回退 |

## 2　回退步骤

1. **样式层最小回退**（推荐首选）：编辑 `frontend/src/theme/navSampleScope.ts`，从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除 `"v34-data-center-app-center"`。
   - 效果：本轮 19 个前缀退出样板作用域；前批（v31/v32/v33）仍启用；**仅关闭当前批次范围**。
2. **代码层回退**：
   ```bash
   git revert 4374ff62   # V07（可选，单独可回）
   git revert 2193b1f5   # R-01～R-06 + 测试
   ```
   - 注意：若已做步骤 1，再 revert 会一起移除 `NAV_SAMPLE_SCOPE_BATCHES` 里的 `v34` 登记行（正常）。
3. **回退后复核**：
   ```bash
   cd frontend && npx tsc -b
   npx vitest run src/tests/navSampleScope.test.tsx src/tests/navigationWorkspaceSlot.test.tsx \
     src/tests/AppLayoutCenters.test.tsx src/pages/__tests__/p1_08.test.tsx \
     src/tests/ProcurementPendingDeliveryPage.test.tsx src/tests/procurementAgentCatalogPage.test.tsx \
     src/tests/chasePageDirtyMarker.test.tsx
   ```
   （注：若连同测试 revert，旧测试文件恢复旧断言；只做步骤 1 时测试仍会期望 v34 命中 ⇒ 需同步移除/跳过 v34 新用例。）
4. **共享栈 / 镜像**：本包**未重建前端/后端镜像、未重启共享栈** ⇒ 无需镜像回滚。若后续另行为本包构建镜像，按 `docker compose` 常规 recreate 切回上一 tag（K 冻结镜像 `qa-system-frontend:k-e3255fdb` / `qa-system-backend:k-e3255fdb`）。

## 3　取证失败时处置

保留失败现场（采集日志、截图、JSON、backend 日志摘要）**原样不动**，停止写入，按 §2 回退；**不得**改写已落盘证据使其好看。

## 4　不得回退

- `UI-V14.md` 的逐行核对表与 concerns；
- `verification.md` §6 的 console 归因与 §7 的登记项；
- 旧截图与既有 SSOT（本包未改）。
