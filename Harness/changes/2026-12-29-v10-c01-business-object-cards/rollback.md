# C01 · 回滚（rollback）

- **代码提交**：`892ce586`（分支 `feat/c01-business-object-cards`）
- **回滚方式**：`git revert 892ce586`（或丢弃本分支后端未合并）。
- **影响面**：仅前端页面/组件/测试/采集 spec；无数据库迁移、无后端接口/发布语义变化、
  无 i18n 文件改动、无配置/权限变更。

## 1. 按项回退

| 改动 | 回退文件 | 影响 |
|---|---|---|
| 字段契约适配（部门/责任人拆分、只读 B01 字段） | `businessObjectCardMeta.ts` | 卡片/列表/详情同时回到旧单行 responsibility 行为 |
| 卡片独立责任行 + 类型图标 + 业务隐藏 code/域码 | `BusinessObjectCardGrid.tsx` + `.module.css` | 卡片恢复旧呈现（统一图标、合并责任行、显示 code） |
| 列表状态/责任列 + 列宽/省略 | `businessObjectColumns.tsx` | 列表恢复 6 列（业务视角）/7 列（技术视角） |
| 分组选择 + 分组区块 | `BusinessObjectToolbar.tsx`、`.module.css`、`BusinessObjectGroupSections.*`、`businessObjectGrouping.ts`、`businessObjectUiText.ts`；`BusinessObjectPage.tsx` 中 `group` 逻辑 | 分组入口消失；`group=` URL 参数被忽略；列表/卡片恢复平面渲染 |
| 卡片/分组分页 | `BusinessObjectPage.tsx` `cardPagination` 分支 | 卡片恢复仅第一页（回到改前） |
| 详情页头状态/责任 | `ObjectWorkbenchPage.tsx` `summary` prop、`ObjectWorkbenchIntro.tsx` 标签 | 页头恢复改前标签集 |
| 测试/采集器 | `frontend/src/tests/c01BusinessObjectCards.test.tsx`、`frontend/e2e/v13-c01-*.ts` 及 4 个既有测试适配 | 随 revert 一并恢复（既有测试回到旧契约断言） |

> 产物代码未新增/改动任何持久化数据或外部依赖 ⇒ 回退不影响发布服务、不需要数据迁移回滚。

## 2. 隔离测试数据清理（可选）

仅在 5434 的独立库 `qa_metadata_test_c01`（**禁止**对 5433/其他库执行）：

```sql
-- 确认库名后再执行：SELECT current_database();  -- 必须为 qa_metadata_test_c01
DROP DATABASE IF EXISTS qa_metadata_test_c01;
```

隔离进程清理（仅本包端口）：停止 5191（vite）与 18011（uvicorn）；不触碰 5173/8000/5180/18000。
（本包开工时曾为 D01 隔离库重启 18001 以刷新业务对象注册表缓存；该库后被外部进程重置，不在本包边界内。）

## 3. 证据保留

`Harness/changes/2026-12-29-v10-c01-business-object-cards/` 与 `docs/nav/evidence/UI-V08.md` 保留原样；
回滚代码时**不删除**历史证据（只做只读保留，便于后续追溯）。历史 `docs/nav/**` 证据未被覆盖。
