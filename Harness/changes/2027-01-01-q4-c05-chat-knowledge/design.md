# Q4-C05 · design（方案与边界）

> 任务书 §1/§2/§3 ⇒ 第二轮推广 + 核心检查点的实现选择与边界。

## 1　样式批次：复用 C02 机制，不新增机制

`navSampleScope.ts` 既有结构不变，只加一条登记（`NAV_CHAT_KNOWLEDGE_PATH_PREFIXES` + 批次行）与一个启用 id：

```ts
export const NAV_CHAT_KNOWLEDGE_PATH_PREFIXES: readonly string[] = [
  "/chat", "/documents", "/wiki-chat", "/admin/wiki-pages", "/admin/wiki-categories",
  "/admin/wiki-links", "/admin/wiki-graph", "/admin/document-relations-review",
  "/retrieval-evals", "/admin/wiki-conflicts", "/admin/wiki-suggestions",
  "/admin/wiki-coverage", "/admin/wiki-import", "/contract-clauses", "/preview",
];
// 登记（只归属，不决定启用）
"v35-chat-knowledge": [...NAV_CHAT_KNOWLEDGE_PATH_PREFIXES],
// 启用（单点）
NAV_SAMPLE_SCOPE_ENABLED_BATCHES = [..., "v35-chat-knowledge"]
```

- **`/home` 不重复登记**（v33-applications-home，C03 已覆盖；避免前缀归属二义）。
- 前缀匹配沿用 `exact || startsWith(prefix + "/")` ⇒ `/chat-other`、`/documents-other`、`/preview-other`、
  `/contract-clauses-other`、`/wiki-chat-other` 不误命中（测试已断言）。
- **回退 = 从启用清单移除批次 id**（任务书 §5「仅关闭当前批次范围」）；前批（v31–v34）不受影响。
- 未纳入本轮的 `/datasource`、`/admin/audit`、`/admin/menus` 等留待 C06。

## 2　模板对齐（PageHeader + 去双留白）

依据：V31 样板 & UI-01 的 `PageHeader`（唯一 h1、`--page-title-font-size` / `--page-title-color` 作用域变量；
外壳 `.workspaceScroll` 已给 `--page-content-padding:24`）。C04 已在 V03–V07 做过同型对齐，本轮同口径：

| 页面 | 改动 |
|---|---|
| V01 `/chat`（`ChatPage`） | 标题行 `Title level={4}` + `Space` → `PageHeader title={t("pages.chat")} actions={新对话 / 导出 PDF / 术语词典}`；根容器 `height: calc(100vh - 160px)` → `height:100% + padding:24 + boxSizing:border-box`（page-mode=chat 外壳 padding 0，页面自持 24）。`AiAppModeView`（`/chat?appKey=…`）同口径 |
| V18 `AdminWikiPagesPage` | `<div style={{padding:24}}><h2>` → `<div><PageHeader title actions={刷新/新建条目/批量删除}>`；按钮从工具栏 `Space` 提到 `actions` |
| V19 `WikiChatPage` | `<div style={{padding:16}}><h2>Wiki Chat</h2>` → `padding:24` + `<PageHeader title="Wiki Chat">`（`wikiChat.title` 独立中文键，页面原本硬编码，不引新 i18n） |
| V20 `AdminWikiCategoriesPage` | `<div style={{padding:24}}><h2>` + 说明段 → `<div><PageHeader title toolbar={说明}>` |
| V21 `WikiLinksPage` | `<h2>` → `PageHeader`；去自身 padding |
| V22 `AdminWikiGraphPage` | `<h2>` + 标题行 `Space`（含「显示孤立条目 / 重算社区」）→ `PageHeader actions`；保留自身 `padding:24`（page-mode=canvas 外壳 padding 0） |
| V23 `DocumentRelationReviewPage` | `<h2>` → `PageHeader`；去自身 padding |
| V24 `RetrievalEvalPage` | `<strong>` 标题行 → `PageHeader title toolbar(compareHint) actions(刷新/对比运行)` |
| V28 `AdminWikiImportPage` | `<h2>` → `PageHeader`；去自身 padding |
| V29 `ContractClauseReviewPage` | `<h2>` → `PageHeader`；去自身 padding |
| V75 `DocumentPreviewPage` | `Typography.Title level={5}` → `PageHeader`（不改 iframe `calc(100vh - 140px)`） |
| V17 `DocumentsPage` | UI-01 已接 `PageHeader` —— **不改**（只回归） |
| V02 `/home` | C03 已消费样板变量（vn 33）—— **不改**（只回归） |
| V25/V26/V27（隐藏页） | **不改**（隐藏项只查不可见 + 直达页；登记 C05-D-12） |

> 所有页面标题均**复用既有 i18n 键**（`wikiPages.title`、`wikiCategories.title`、`wikiLinks.title`、
> `wikiGraph.title`、`documentRelationReview.title`、`retrievalEval.title`、`wikiImport.title`、
> `contractClauses.title`、`documentPreviewPage.title`、`pages.chat` 等）⇒ **未改 `frontend/src/i18n/*.ts`**。

## 3　核心检查点（只核验，不改业务语义）

| 检查点 | 依据 / 实测 |
|---|---|
| 聊天输入不遮最后一条消息 | `ChatPage` 结构：`MessageList`（flex:1 + overflowY auto）→ `ChatPanel`（flex 0 底部）；`05-chat-layout.json` 五档实测 `lastMessage.bottom < inputPanel.y`，且 `scrolledToBottom=true`（无缝可滚动） |
| 流式中止及重试无重复 | `chatStore` `streamGen` 代次锁 + `retryMessage` 先移除失败轮再发；既有用例 `v15_chat_01.test`（错误后重试只出现一张卡片/不重复用户问题/旧流迟到不覆盖）通过 |
| 引用页码可定位 | `DocumentQaCitationList`：「第 N 页 · 章节名」副标题 + 版本徽标（版本未知/版本 N）+ 点击按 `versionId` 取锚点 `#blk-*` 进 `/preview`；`AnswerEvidencePanel` 证据区显示 `1 · 供应商准入`；
  V75 实测 `/preview?documentKey=SAMPLE-EVAL-001&versionId=20#blk-0001`，`highlightedCount=1` |
| 切换版本及撤权后预览受控 | 后端 `previewDocument`：`versionId` 强制目录归属（跨文档 404）；`getDocument` 密级闸（默认 L0/L1，L2 文档 403）。`02-probes.json` 实测 |
| 文档上传 / 解析状态 | V17 `DocumentUploadModal`（提示 Alert）、`DocumentParseDrawer` 解析块（实测打开 70 行） |
| Wiki / 冲突 / 空结果 | V18 4 行 / V20 分类树 / V21 链接 / V22 图谱空态 / V25 冲突 0 行「没有符合条件的冲突」 / V26 建议 0 行 / V27 覆盖度 528 格全缺失 / V29 合同条款 0 行 |

## 4　V71 / V75（UI-06 上轮 BLOCKED）的取证方案

上一轮 UI-06 因「无真实模型/获准问题」「无已授权测试文档」记 BLOCKED。本轮**不用 mock**，在专用隔离库
落**脱敏合成会话**（真实入库、真实 HTTP 链路）：

1. `q4c05-chat-001`（channel=chat，`user_id=q4c05_admin`）：问 + 答；assistant 行的 `citations` JSONB
   含 2 条引用（`DOC-784B23A7F7A5`《采购与供应商控制程序.pdf》L1，`versionId=17`，`pageNumber` 1/2，`sectionName`）。
   → `/chat` 载入历史会话后，回答卡走 `legacyCard`（**显式降级** `REAL_RUN_FIELDS_MISSING`，不伪装完整），
   证据区「制度条款」列出 2 条可打开引用（`版本 17` + `1 · 供应商准入` + 「打开」）。
2. `q4c05-docqa-001`（channel=doc_qa）：assistant 行 citations 指向 `SAMPLE-EVAL-001`
   （xlsx / L1 / OFFICE / `versionId=20` / `blockIds=[b_1_0001,b_1_0002]`）。
   → `/documents` →「知识问答」Tab → 载入该会话 → 点引用 → `window.open('/preview?documentKey=SAMPLE-EVAL-001&versionId=20#blk-0001')`
   → `/preview` 页 iframe 内命中 `blk-0001` 并高亮 1 处。

> 合成会话与真实文档均在专用库 `qa_metadata_test_q4c05` 内（`tools/q4c05_seed.py`，幂等可重跑）；
> 共享 5433 **零写入**。会话不含客户文本（脱敏）。

## 5　不做 / 边界

- 不改 `frontend/src/i18n/*.ts`；不改 `App.tsx` 路由表；不改菜单种子/菜单持久化数据；不跑迁移。
- 不恢复隐藏菜单（V18/V22/V24/V28 存量 `visible=false` 保持隐藏：不放开、不置可见）。
- 不改业务语义（权限、会话归属、密级闸、版本归属）。
- 不重建镜像 / 不重启共享栈（5433/8000/5173 只在只读场景做对照）；不改 5433。
- 不改共用 SSOT / CI 文件；不改旧截图（新图落新目录 `docs/nav/ui/shots/q4-c05/`）。
- 隐藏页 V25/V26/V27 的模板对齐不做（登记 C05-D-12）。
