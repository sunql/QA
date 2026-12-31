# Q4-C03 · rollback

## 1　本包改了什么（回退面）

| 类别 | 内容 | 回退办法 |
|---|---|---|
| **样板作用域批次** | `navSampleScope.ts`：登记 `v33-applications-home` 并加入启用清单 | **按路由撤销启用清单**（任务书 §5）：从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除 `v33-applications-home` ⇒ `/applications`、`/home` 立刻回到旧壳；**不需要回滚代码，也不改菜单持久化数据** |
| **应用目录布局** | `ApplicationDirectoryPage.tsx` + 新 `ApplicationDirectoryPage.module.css`：自适应网格 / PageHeader / CardSurface / 工程文案清理 / 三态区分 / 帮助操作步骤 | `git revert <本包提交>`（或单文件还原到 `430080a7`） |
| **首页** | `HomeFavoritesCard.tsx`（默认 8 项 + 展开/收起）、`HomeGreetingBar.tsx`（问答入口）、`HomeDashboardPage.module.css`（标题变量 + 折叠按钮样式） | `git revert <本包提交>` |
| **测试** | 4 个测试文件（新增/按新口径更新） | 与组件**同批**回退（否则测试与实现口径不一致） |
| **专用库** | 5434/qa_metadata_test_q4c03 的 seed（rbac/menu/ai 菜单）与 favorites、admin must_change_password=false | 本包**独占**测试库，无需回退；共享栈 5433 **零写入** |
| **隔离服务** | 后端 8025 / Vite 5185 已停；临时配置已删 | 无需回退 |

## 2　回退步骤

1. **样式层最小回退**：编辑 `frontend/src/theme/navSampleScope.ts`，从
   `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除 `"v33-applications-home"`。
   - 效果：`/applications`、`/home` 不再挂样板变量（旧壳回退成立），其余批次
     （v31 / v32）不受影响。
2. **代码层回退**：`git revert <本包提交>`（组件 + 测试同批）。
   - 注意：若先做了步骤 1 再 revert，需同时确认 `NAV_SAMPLE_SCOPE_BATCHES` 中
     `v33-applications-home` 的登记行一并回退（revert 会一起带走）。
3. **回退后复核**：
   - `cd frontend && npx tsc -b` 零错误；
   - `npx vitest run src/tests/applicationDirectory.test.tsx src/tests/applicationDirectoryNavigation.test.tsx src/tests/HomeDashboardPage.test.tsx src/tests/navSampleScope.test.tsx` 全过
     （注：回退会恢复旧断言——旧测试按本包新口径改过，revert 会一并恢复旧测试文件）。
4. **共享栈 / 镜像**：本包**未重建前端镜像**，共享栈仍是旧 bundle ⇒ 无需重建或回滚镜像。
   若已另行重建，按 `docker compose` 常规 recreate 流程切回上一前端镜像 tag。

## 3　取证失败时的处置

保留失败现场（测试输出、`tsc` 输出、实拍截图、`probe-*.json`）**原样不动**，停止相关
写入；按 §2 逐项回退；**不得**改写已落盘的证据使其好看。

## 4　不得回退的东西

- `baseline.md` 的差异清单与三态判定口径 —— 是实测/审计结果；
- `verification.md` §3 的「既有测试按新口径更新」记录 —— 是任务书要求的口径变更证据。
