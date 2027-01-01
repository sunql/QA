# Q4-C05 · rollback

## 1　本包改了什么（回退面）

| 类别 | 内容 | 回退办法 |
|---|---|---|
| **样式批次** | `frontend/src/theme/navSampleScope.ts`：登记并启用 `v35-chat-knowledge`（15 个前缀） | **按批次撤销启用清单**（任务书 §5）：从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除 `"v35-chat-knowledge"` ⇒ 智能问答/企业知识路由立刻回到旧壳变量（72/22/无透明分隔线）；v31–v34 与未迁移页不受影响。**无需回滚代码** |
| **模板对齐** | `AdminWikiPagesPage.tsx` / `AdminWikiCategoriesPage.tsx` / `WikiLinksPage.tsx` / `AdminWikiGraphPage.tsx` / `DocumentRelationReviewPage.tsx` / `RetrievalEvalPage.tsx` / `AdminWikiImportPage.tsx` / `ContractClauseReviewPage.tsx` / `WikiChatPage.tsx` / `DocumentPreviewPage.tsx` / `ChatPage.tsx` / `components/chat/AiAppModeView.tsx`（PageHeader + 去双留白 + V01 布局） | `git revert <代码提交 SHA>`（连同测试一起回退）；如只回退 V01 布局，单独还原 `ChatPage.tsx` 到 `f263f3dd` |
| **测试** | `frontend/src/tests/navSampleScope.test.tsx`（更新 3 处旧断言 + 追加 v35 三组用例） | 与实现同批回退（否则测试口径与实现不一致） |
| **隔离库/服务** | `5434/qa_metadata_test_q4c05` 的克隆 + `q4c05_*` 身份 + 合成会话 `q4c05-chat-001`/`q4c05-docqa-001`；后端 8062 / 前端 5212 | 本包独占；服务取证后已停；共享 5433 **零写入**，无需回退 |
| **证据/文档** | `Harness/changes/2027-01-01-q4-c05-chat-knowledge/`、`docs/nav/evidence/UI-V14.md` 追加 §10、`docs/nav/ui/shots/q4-c05/`（58 张）、`docs/nav/ui/run-q4-c05.json` | 文档性证据，按 05 不删不改（保留失败现场/时点记录） |

## 2　回退步骤

1. **样式层最小回退（推荐首选）**：编辑 `frontend/src/theme/navSampleScope.ts`，从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除 `"v35-chat-knowledge"`。
   - 效果：本轮 15 个前缀退出样板作用域；前批（v31/v32/v33/v34）仍启用；**仅关闭当前批次范围**。
2. **代码层回退**：
   ```bash
   git revert <代码提交 SHA>   # feat(q4-c05) 提交（含测试）
   ```
3. **回退后复核**：
   ```bash
   cd frontend && npx tsc -b
   npx vitest run src/tests/navSampleScope.test.tsx src/tests/ChatPage.test.tsx \
     src/tests/DocumentPreviewPage.test.tsx src/pages/__tests__/AdminWikiPagesPage.test.tsx \
     src/pages/__tests__/AdminWikiCategoriesPage.test.tsx src/pages/__tests__/WikiLinksPage.test.tsx \
     src/tests/AdminWikiImportPage.test.tsx
   ```
   （注：若连同测试 revert，旧断言自动恢复；只做步骤 1 时 v35 新用例会失败 ⇒ 需同步移除/跳过 v35 用例。）
4. **共享栈 / 镜像**：本包**未重建前端/后端镜像、未重启共享栈** ⇒ 无需镜像回滚。
   若后续另行为本包构建镜像，按 `docker compose` 常规 recreate 切回上一 tag（K 冻结镜像）。
5. **服务停止**：
   ```bash
   pkill -f "uvicorn app.main:app --host 127.0.0.1 --port 8062" || true
   pkill -f "vite --host 127.0.0.1 --port 5212" || true
   ```
   （本包取证完成后已停；临时口令文件 `/tmp/q4c05_pw` 用后 `rm`）

## 3　取证失败时处置

保留失败现场（采集日志、截图、JSON、backend 日志摘要）**原样不动**，停止写入，按 §2 回退；**不得**改写已落盘证据使其好看。

## 4　不得回退

- `docs/nav/evidence/UI-V14.md` 的 §10 第二轮分表与 concerns（时点记录）；
- `verification.md` §6 的 console 归因与 §7 的登记项；
- 旧截图与既有 SSOT（本包未改）。
