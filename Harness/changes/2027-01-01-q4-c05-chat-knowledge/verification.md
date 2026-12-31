# Q4-C05 · verification（验证与证据）

> 候选：基点 `f263f3dd` + 本包代码提交（`feat/q4-c05-chat-knowledge`）
> 环境：隔离栈 前端 `127.0.0.1:5212` / 后端 `127.0.0.1:8062` → 专用库 `5434/qa_metadata_test_q4c05`（alembic **0235** / **187 表**）
> 共享栈 `5433 / 8000 / 5173`：只读 SELECT、**零写入**、未重启/重建
> 证据：`evidence/`（00–05）、截图 `docs/nav/ui/shots/q4-c05/`（**58 张**）、`docs/nav/ui/run-q4-c05.json`、`docs/nav/evidence/UI-V14.md`（追加第二轮分表）
> 口令只经环境变量 / 本机临时文件（`/tmp/q4c05_pw`，不入库、不进产物）；证据已扫描无凭据

---

## 1　静态检查与定向回归

| 检查 | 命令（cwd = `frontend`） | 退出码 | 结果 |
|---|---|---:|---|
| 类型检查 | `npx tsc -b` | 0 | 零错误 |
| 定向单测 A（13 文件） | `npx vitest run src/tests/navSampleScope.test.tsx src/tests/ChatPage.test.tsx src/tests/ChatPanel.test.tsx src/tests/chatStore.test.ts src/tests/DocumentPreviewPage.test.tsx src/tests/AdminWikiImportPage.test.tsx src/pages/__tests__/AdminWikiPagesPage.test.tsx src/pages/__tests__/AdminWikiCategoriesPage.test.tsx src/pages/__tests__/AdminWikiConflictsPage.test.tsx src/pages/__tests__/AdminWikiCoveragePage.test.tsx src/pages/__tests__/AdminWikiSuggestionsPage.test.tsx src/pages/__tests__/WikiLinksPage.test.tsx src/tests/AdminWikiPagesPage.test.tsx` | 0 | **13 files / 257 tests passed** |
| 定向单测 B（20 文件，追加 C05 关联族） | `npx vitest run <A 的 13 文件> src/tests/chatStore.datasourceSwitchStream.test.ts src/tests/DocumentQaCitation.test.tsx src/tests/DocumentQaCitationAnchor.test.tsx src/tests/DocumentQaCitationImage.test.tsx src/tests/WikiChatCitationList.test.tsx src/tests/wikiChatStore.test.ts src/tests/wikiApi.test.ts src/tests/wikiPagesApi.test.ts src/tests/wikiGraphApi.test.ts src/tests/wikiImportApi.test.ts src/tests/documentApi.test.ts src/tests/DocumentVersion.test.tsx src/pages/__tests__/AdminWikiCategoriesPage.test.tsx src/pages/__tests__/WikiLinksPage.test.tsx src/pages/__tests__/AdminWikiConflictsPage.test.tsx src/pages/__tests__/AdminWikiCoveragePage.test.tsx src/pages/__tests__/AdminWikiSuggestionsPage.test.tsx` | 0 | **20 files / 242 tests passed** |
| 空白检查 | `git diff --check` | 0 | 干净 |
| 凭据扫描 | `grep -rqF "<本地口令>" Harness/changes/2027-01-01-q4-c05-chat-knowledge docs/nav/ui/shots/q4-c05` | — | 0 命中（口令只存本机 `/tmp`，不进产物） |

> 变更的既有测试：`navSampleScope.test.tsx` 三处旧断言（`/chat`、`/documents` 仍 `null`）按本轮启用 `v35-chat-knowledge` 更新为
> 新口径（`/chat`、`/documents` 命中 v35；改以 `/datasource`、`/admin/audit`、`/admin/menus` 断言「未迁移路由仍不在作用域」）；
> 新增 `v35-chat-knowledge` 三组用例。属**按任务书口径修正**，未删弱任何既有断言。

## 2　真实页面取证（非 mock；命令与退出码）

| 步骤 | 命令 / 输入 | 退出码 / 结果 |
|---|---|---|
| 专用库数据准备（克隆） | 由 5433 存量 0235 **只读** `pg_dump --data-only` → 5434 `qa_metadata_test_q4c05`（`session_replication_role=replica` 恢复；**只读 5433，零写入**） | 0：菜单 125 / 用户 23 / roles 7 / 菜单隐藏 22；与 5433 同口径 |
| 合成身份 | `Q4C05_PASSWORD=*** Q4C05_PG_PASSWORD=*** backend/.venv/bin/python tools/q4c05_setup.py` | 0：`q4c05_admin`(admin) / `q4c05_know`(user, 直授 8 码) / `q4c05_noauth`(user, 0 码) |
| 合成会话（脱敏） | `Q4C05_PG_PASSWORD=*** backend/.venv/bin/python tools/q4c05_seed.py` | 0：`q4c05-chat-001`（chat，2 条，assistant 带 citations）、`q4c05-docqa-001`（doc_qa，2 条，citations 指向 `SAMPLE-EVAL-001`） |
| 环境快照 | `backend/.venv/bin/python tools/q4c05_snapshot.py` | 0：专用库 0235/187 表/menu 125/users 26；5433 只读对照 0235/193/125/23 |
| API 探针 | `backend/.venv/bin/python tools/q4c05_probe.py` | 0：3 身份导航快照 + 24 API 状态矩阵；admin 唯一叶 50（+home=51），20 隐藏 item 码不出现 |
| 采集 | `node tools/q4c05_capture.mjs`（cwd=`frontend`，加载 playwright-core；Chromium headless；`Q4C05_PASSWORD_FILE=/tmp/q4c05_pw`） | 0：`captured shots=58 measurements=57 consoleErrors=11`（console 逐类归因见 §6；0 pageerror） |
| 聊天布局量测 | `node tools/q4c05_chat_layout.mjs` | 0：5 档 `inputCoversLastMessage=false`、`scrolledToBottom=true`（`05-chat-layout.json`） |
| 截图总数 | `docs/nav/ui/shots/q4-c05/` | **58 张**（与 `evidence/04-shot-manifest.csv`、`docs/nav/ui/run-q4-c05.json` 逐文件对账） |

**进程**：后端 `tools/q4c05_run_stack.sh backend`（8062）与前端 `... frontend`（5212）后台运行，取证后停止（见 `rollback.md`）；日志裁剪为 `logs/backend-8062-excerpt.log`（脱敏 583 行）、`logs/frontend-5212.log`、`logs/capture.log`。

## 3　核心判据实测摘要

| 判据 | 实测 | 结论 |
|---|---|---|
| 样式批次 v35 | 命中 `v35-chat-knowledge` 的 15 前缀；作用域内 topbar 64、h1 20px/600 `rgb(22,27,34)`；暗色仍 22px `rgb(241,245,249)`、未纳入路由（`/datasource`、`/admin/audit`）不受影响；前批 v31–v34 仍命中 | **PASS** |
| V01 `/chat` | h1「AIChatService」20px/600 `rgb(22,27,34)`、`pageHeaderCount=1`、`h2=[]`；5 档 `scrollWidth==clientWidth`（1116/1116；1280→996；1024→936；390→390）；内容 padding 24 | **PASS** |
| V01/V71 输入栏不遮最后一条消息 | 5 档：输入栏顶 806/986/706/674/662，最后一条消息底 692/872/592/560/548 ⇒ `inputCoversLastMessage=false`；消息列表 `scrolledToBottom=true` | **PASS** |
| V71 答案与授权引用 | `/chat` 载入 `q4c05-chat-001` → 回答卡（显式降级 `REAL_RUN_FIELDS_MISSING`）+「证据 · 制度条款」2 条：`采购与供应商控制程序.pdf 版本 17`（位置 `1 · 供应商准入` / `2 · 合格供方管理`）+「打开」；无客户文本 | **PASS** |
| V75 已授权文档预览 | 从 `/documents`「知识问答」会话引用点击 → 弹窗实际路由 `/preview?documentKey=SAMPLE-EVAL-001&versionId=20#blk-0001`（`pathname=/preview`）；页 h1「文档预览」；iframe 命中 `blk-0001`、`highlightedCount=1`；直开 1440/1920 截图亦正常 | **PASS** |
| 切换版本受控 | `/documents/SAMPLE-EVAL-001/preview?html=1&versionId=20` → 200；跨文档/不存在 `versionId=21` → **404**（归属强制） | **PASS** |
| 撤权受控 | L2 文档 `/documents/288/preview?html=1`：admin 200；`q4c05_know` 403「您无权查看此文档」；`q4c05_noauth` 403；会话归属：`q4c05_know` 读 `q4c05-chat-001` → 403「会话不存在或不属于当前用户」 | **PASS** |
| 流式中止及重试无重复 | 代码：`streamGen` 代次锁（旧流迟到失权）+ `retryMessage` 原地重试（先移除失败轮）；用例 `v15_chat_01.test` 全过 | **PASS**（既有实现 + 用例） |
| 引用页码可定位 | 引用卡「第 N 页 · 章节名」+ 版本徽标；V71 证据区显示 `1 · 供应商准入` 等；点击进 `/preview#blk-*`（V75 命中 `blk-0001`） | **PASS** |
| V02 `/home` | h1（问候语）`20px/600` `rgb(22,27,34)`；无横滚（1116/1596）；7 行卡片；本页属 v33（C03）不改 | **PASS**（回归） |
| V17 `/documents` | h1「文档中心」20px/600；20 行表格；4 Tab（文档目录/文档关联/语义检索/知识问答）；上传弹窗（提示 Alert）、解析块抽屉（70 行） | **PASS** |
| V18 `/admin/wiki-pages` | h1「知识条目」20px/600；4 行；无横滚 | **PASS** |
| V19 `/wiki-chat` | h1「Wiki Chat」20px/600；`padding:24`；无横滚 | **PASS** |
| V20 `/admin/wiki-categories` | h1「Wiki 分类管理」20px/600 + 说明 toolbar；分类树渲染；无横滚 | **PASS** |
| V21 `/admin/wiki-links` | h1「Wiki ↔ Ontology 链接管理」20px/600；类/属性/指标；无横滚 | **PASS** |
| V22 `/admin/wiki-graph` | h1「知识图谱」20px/600；隐藏/重算按钮入 actions；图谱空态 + 知识社区/图洞察；无横滚 | **PASS** |
| V23 `/admin/document-relations-review` | h1「文档关联待复核」20px/600；10 行；无横滚 | **PASS** |
| V24 `/retrieval-evals` | h1「检索评估」20px/600 + toolbar 对比提示 + actions；35 行；无横滚 | **PASS** |
| V28 `/admin/wiki-import` | h1「知识导入」20px/600；4 步 Steps + 3 任务行；无横滚 | **PASS** |
| V29 `/contract-clauses` | h1「合同条款候选复核」20px/600；**空结果** 0 行（筛选/刷新在） | **PASS** |
| V25/V26/V27 隐藏项 | 导航不可见（`item.wikiConflicts/wikiSuggestions/wikiCoverage` 不在 admin 50 叶 / 20 隐藏 item 码不在导航）；直达页可渲染（冲突 0 行「没有符合条件的冲突」、建议 0 行、覆盖度 528 格） | **PASS（按存量口径）** |
| 角色 / 无授权 | `q4c05_know` 导航 7 叶（chat/documents/wikiChat/wikiCategories/wikiLinks/documentRelationReview/contractClauses + utility home）；`q4c05_know` 调 `/admin/wiki-links` 写面 API 403（`仅 admin 可访问审计 API`）；`q4c05_noauth` 导航 0「暂无授权菜单」 | **PASS（fail-closed）** |
| 窄屏 / 英文 / 暗色 | 390：V01/V17 `scrollWidth=390`；`V01_chat_390x844_menu` 菜单可展开（`mobileNav=true`、`item.chat`）；英文 h1：Document Center / Knowledge Pages / Contract Clause Candidate…；暗色：作用域不生效（22px `rgb(241,245,249)`）且页面正常 | **PASS** |
| 未迁移路由零影响 | `/datasource`、`/admin/audit`、`/admin/menus` 不命中任何批次（测试断言） | **PASS**；**回退 = 移除 v35 批次 id** |

**关键实测数字（`03-capture.json`）**：57 组 measurements；`h1Count=1` 且 `pageHeaderCount=1` 覆盖 V01/V17–V29（V02 home 自带问候 h1、隐藏页 V25–27 未迁）。

## 4　按 05「每包提交记录」表

| 任务/条款 | 实际 SHA 与镜像 | 角色/数据/规则版本 | 命令、输入及预期 | 实际与退出码 | 证据链接 | 结论、责任人及复验条件 |
|---|---|---|---|---|---|---|
| Q4-C05 代码（UI-V14 第二轮 / V01、V02、V17–V29、V71、V75） | 分支 `feat/q4-c05-chat-knowledge`（基点 `f263f3dd`，**提交 SHA 见 summary.md §3**；无镜像重建） | 3 合成身份（`q4c05_admin/know/noauth`）+ 专用库 `qa_metadata_test_q4c05`（0235 / 187 表 / 125 菜单行 / 存量口径可见叶 51 / 隐藏 20）/ 无规则版本变更 | `tsc -b` 0；定向 vitest 13 文件 257 过 + 20 文件 242 过；真实栈采集 58 张 + 57 组读数 + API 探针 + 聊天布局 5 档 | 全部 exit 0；0 pageerror；1 次上传弹窗/解析抽屉复测 | `verification.md` §1–§3；`evidence/`；`docs/nav/ui/shots/q4-c05/`；`docs/nav/evidence/UI-V14.md` §10 | **PASS（DONE_WITH_CONCERNS）**；复验条件：同 `qa_metadata_test*` 副本重跑 `tools/q4c05_*`；concerns 见 §7 |
| 检查点：聊天输入不遮最后消息 / 流式中止及重试无重复 / 引用页码可定位 / 切换版本及撤权受控 | 同上 | admin / `q4c05_know` / `q4c05_noauth` | 见 §3 | PASS | `05-chat-layout.json`、`02-probes.json`、`V71_answer_citations_*`、`V75_preview_from_test_doc_1440x900.png` | **PASS**；D 线复拍签收（D04） |
| 检查点：分类、版本、复核状态与引用可追溯（V17–V29） | 同上 | admin / know | 见 §3 | PASS（空结果按真实数据：冲突 0、合同条款 0、建议 0、覆盖度 528 全缺失） | `03-capture.json`、51 张页面截图 | **PASS**；D 线复拍签收（D04） |
| 权限（B 线复核） | 同上 | 3 身份 | 导航快照 + API 403 矩阵 | admin 50 叶+home；know 7 叶；noauth 0；`/admin/wiki-links`、`/document-relations-review`、`/contract-clauses` 对非 admin 403；L2 文档 403 | `01-nav-snapshot.json`、`02-probes.json` | **PASS（按存量口径）**；B 线复核签名另办 |
| V71 / V75（上轮 UI-06 BLOCKED） | 同上 | admin + 合成会话 `q4c05-chat-001` / `q4c05-docqa-001` | 见 §3 | PASS（真实落库合成会话 + 真实文档；非 mock） | `V71_answer_citations_*`、`V75_preview_from_test_doc_1440x900.png`、`03-capture.json` flows | **PASS**；D 线复拍签收（D04） |

## 5　改前 / 改后对照（按矩阵视口）

- 改前基线（只引用，未改旧图）：`docs/nav/ui/shots/before/`（`V01_default_*_before_f15ac59c.png`、`V02/V17–V24/V28/V29`）；
  以及本轮改前实测（登录后的 `q4c05_explore` 读数：各页 h2、无 PageHeader、双留白）。
- 改后新图（**新目录，未改写任何旧图**）：`docs/nav/ui/shots/q4-c05/`（**58 张**；逐文件见 `evidence/04-shot-manifest.csv` 与 `docs/nav/ui/run-q4-c05.json`）。
- 逐视口记录：`evidence/03-capture.json`（57 组 measurements：h1 字号/字重/色、pageHeader 数、h2 列表、顶栏、滚动宽 vs 客户宽、表格行数、告警/toast、移动导航等）。

| 场景 | 1440×900 | 1920×1080 | 其他视口 / 主题 |
|---|---|---|---|
| V01 `/chat` | ✅ `V01_chat_1440x900.png` | ✅ `.._1920x1080.png` | 1280 ✅ / 1024 ✅ / 390 ✅ / 390 菜单 ✅ / 暗色 ✅ / 英文 ✅ |
| V02 `/home` | ✅ `V02_home_1440x900.png` | ✅ `.._1920x1080.png` | — |
| V17 `/documents` | ✅ `V17_documents_1440x900.png` | ✅ `.._1920x1080.png` | 1280 ✅ / 1024 ✅ / 390 ✅ / 暗色 ✅ / 英文 ✅ / 上传弹窗 ✅ / 解析抽屉 ✅ / 知识问答引用 ✅ |
| V18–V24、V28、V29 | ✅ 各 1 张 | ✅ 各 1 张 | V18/V19/V29 暗色/英文 ✅ |
| V71 `/chat` 答案与引用 | ✅ `V71_answer_citations_1440x900.png` | ✅ `.._1920x1080.png` | 1280 ✅ / 1024 ✅ / 390 ✅ |
| V75 `/preview` | ✅ `V75_preview_1440x900.png`、`V75_preview_from_test_doc_1440x900.png` | ✅ `.._1920x1080.png` | — |
| 隐藏项 V25/V26/V27 | ✅ `hidden_V25/26/27_*_direct_1440x900.png`（直达页 + 侧栏无该叶） | — | 导航快照 `01-nav-snapshot.json` |
| 角色 | `role_know_chat_1440x900.png`、`role_know_wiki_links_403_1440x900.png`、`role_noauth_chat_1440x900.png` | — | — |

**窄屏菜单（390）**：`V01_chat_390x844_menu.png` —— 菜单展开（`mobileNav=true`、二级叶 `item.chat`）；`V01_chat_390x844.png` 为默认态。
**暗色**：`V01/V17/V18/V19/V29_*_dark_1440x900.png`；暗色下样板作用域不生效（标题 22px `rgb(241,245,249)`）。
**英文**：`V01/V17/V18/V19/V29_*_en_1440x900.png`；页面标题随 i18n 英文（Document Center / Knowledge Pages / Contract Clause Candidate Review / Wiki Chat）；叶标签仍中文 = **DEV-17 用户决定保留中文**（G1 已记，不修）。

## 6　console error 归因（采集期 11 条，0 pageerror）

| 组 | 次数 | 归因 | 定性 |
|---|---:|---|---|
| antd `Tabs.TabPane` deprecated 警告 | 9 组 | DocumentsPage 使用 `Tabs.TabPane`（既有页面，非本轮引入） | 非缺陷（既有弃用提示） |
| antd `Modal destroyOnClose` deprecated 警告 | 2 组 | 文档关联复核页既有 Modal 使用 `destroyOnClose` | 非缺陷（既有弃用提示） |
| 页面 error / 未捕获异常 | 0 | — | — |

> 采集期未见 API 4xx/5xx 引发的 console 错误（`role_know_wiki_links` 的 403 来自 `q4c05_know` 主动访问 admin-only 链接 API：`02-probes.json` 列 403，页面以空态/失败态呈现，未伪造成功）。

## 7　待验 / 观察 / concerns

| # | 事项 | 状态 | 责任 / 复验条件 |
|---|---|---|---|
| C1 | **存量隐藏与矩阵口径差**：`item.wikiPages`(V18)、`item.wikiGraph`(V22)、`item.retrievalEval`(V24)、`item.wikiImport`(V28) 在 5433 存量为 `visible=false`（03 矩阵标「授权测试角色」而非隐藏）。本轮按 05 规则「按存量口径核验」：4 页导航不可见、直达页可渲染；**未恢复/未放开隐藏菜单** | 存量数据口径（非本轮引入） | D 线/D09 裁定是否需菜单数据流程（同 C04 V09 先例）；复验条件：若放开则导航可见 |
| C2 | 隐藏页 V25/V26/V27 未做模板对齐（仍 `<h2>` 无 PageHeader）；`/admin/wiki-graph` 仍带自身 `padding:24`（canvas 模式外壳 padding 0，**不算双留白**） | 本轮不做（隐藏项只查不可见；graph 为 canvas 模式需要自身留白） | 如 D04 要求统一，另开差异项 |
| C3 | `/chat` 页标题 `AIChatService`（`pages.chat`）与侧栏叶标签「SI智脑」文案不同（存量 i18n + 菜单数据，未改 i18n/菜单） | 存量口径（同 C04 C7 族） | 菜单数据/控制器 i18n 流程；本轮不改 |
| C4 | antd `Tabs.TabPane` / `Modal destroyOnClose` 弃用告警（既有 9+2 条 console warning） | 既有，未改 | 后续 UI 包统一清理 |
| C5 | 上一轮 UI-06 的 V71/V75 BLOCKED 本轮用**脱敏合成会话**（`q4c05-chat-001` / `q4c05-docqa-001`）在专用库取证；未调用真实 LLM（回答卡显式标记 `REAL_RUN_FIELDS_MISSING` 降级，不伪装完整） | 已补取（隔离库、真实链路、非 mock） | 若需「真实模型答案」证据，另由获准模型/问题在真实环境复拍 |
| C6 | 隔离库由 5433 只读克隆（`pg_dump --data-only`）后**仅**写入本包身份/合成会话；5433 全程零写入。`qa_metadata_test_q4c05` 由 187 表（5433 的 6 张历史 `*_20260930` 备份表不复制） | 纪律确认 | — |
| C7 | 本地 `backend/.env` 的 `ORACLE_ZJTH_PASSWORD` 与 `TEST_DATABASE_URL` 原为**同一行粘连**（工作区准备遗留）⇒ 本机补一个换行（`.env` 是 gitignore，**不入库**） | 本地环境修复 | 不影响仓库/其他工作树 |
| C8 | 本轮 `V02 /home` 未改（C03 v33 已消费样板变量：问候 h1 20px/600） | 已达标（回归证据） | — |

## 8　证据索引（本包）

| 类 | 路径 |
|---|---|
| `evidence/00-env-snapshot.json` | 专用库 0235/187 表/menu 125/users 26；5433 只读对照 0235/193/125/23 |
| `evidence/01-nav-snapshot.json` | 3 身份导航快照（centers/leaves/utilities/warnings；C05 叶 present/absent） |
| `evidence/02-probes.json` | 24 项 API 状态矩阵（含版本切换 200/404、撤权 403、会话归属 403）+ 菜单统计 |
| `evidence/03-capture.json` | 57 组 measurements + flows（V71 布局 / V75 popup URL 与 iframe 命中）+ consoleErrors |
| `evidence/04-shot-manifest.csv` | 58 张截图清单（file/fullPage/url/viewport） |
| `evidence/05-chat-layout.json` | 聊天布局 5 档专项（空会话 + 载入会话） |
| 截图 | `docs/nav/ui/shots/q4-c05/`（58 张） |
| 运行清单 | `docs/nav/ui/run-q4-c05.json` |
| 工具 | `tools/{q4c05_setup.py,q4c05_seed.py,q4c05_snapshot.py,q4c05_probe.py,q4c05_capture.mjs,q4c05_chat_layout.mjs,q4c05_run_stack.sh,q4c05_explore.mjs}` |
| 日志（脱敏） | `logs/{backend-8062-excerpt.log,frontend-5212.log,capture.log}` |
