# Q4-C05 · 第二轮：智能问答与企业知识 · baseline

> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/C线/C05_第二轮：智能问答与企业知识.md`
> 历史号：**UI-V14（第二轮 U2）** ｜ 来源：UI-V14 ｜ 类型：按差异开发
> 分支 `feat/q4-c05-chat-knowledge` ｜ 基点 **`f263f3dd`**（= main，含 C04 v34 批次与侧栏局部导航去重）
> 日期 **2027-01-01** ｜ 本包不代签、不发布、不合并、不推 main、不开 PR

---

## 0. 一句话

UI-V14 第二轮（**智能问答 + 企业知识**）：按 V31 样板与 C02 批次机制新增并启用样式批次
**`v35-chat-knowledge`**（15 个路由前缀）；把本轮 13 个检查点页面的页头对齐到
**共享 `PageHeader`（唯一 h1、作用域内 20px/600/#161B22）**、去掉页面级 `padding:24`
（外壳已 24 ⇒ 消除双留白）；核对核心项「聊天输入不遮最后一条消息 / 流式中止及重试无重复 /
引用页码可定位 / 切换版本及撤权后预览受控」与文档上传、解析状态、Wiki、冲突、空结果；
并补齐 **V71 / V75**（上一轮 UI-06 因无真实模型问题与授权文档被记 BLOCKED）的
**隔离库合成真实会话**取证。

## 1. 上游输入（直接引用，不重复核销）

| 来源 | 结论 | 本包处置 |
|---|---|---|
| Q4-C04（`Harness/changes/2027-01-01-q4-c04-data-center-apps/`） | 启用 `v34-data-center-app-center`（数据中心 13 + 应用中心 6 前缀）；侧栏局部导航去重；V03–V07 模板/403 收口；实测 `/chat`、`/documents` 等未纳入显示 72/22（未迁移零影响） | **复用**；本轮登记并启用 `v35-chat-knowledge`（不重复登记 `/home`，仍归 v33） |
| Q4-C03（`Harness/changes/2026-12-31-q4-c03-app-catalog-home-help/`） | `v33-applications-home`（`/applications`、`/home`）；首页标题消费样板变量；D-08 企业知识文档弹窗登记给 C05 | 引用；本轮补 v35（`/home` 仍 v33） |
| Q4-C02（`Harness/changes/2026-12-31-q4-c02-style-form-workbench/`） | 批次登记表 + 启用清单机制；`PageHeader` / 单点回退 = 移除批次 id | **复用**机制，不新增机制 |
| Q4-C01 / UI-01 / UI-03 | V17 `/documents` 已接 `PageHeader`（UI-01）与知识卡版本/状态中文化（UI-03）；0235 实拍 32 张 | 引用；本轮 V17 只做回归 + 补齐文档问答引用/上传/解析取证 |
| Q4-C07 | 存量口径：可见叶 51 / 隐藏 20 item 码；`item.procurementBindings` 反向可见 | 引用；本轮按存量口径核验 C05 相关 7 个隐藏叶 |
| G1 签认（`docs/nav/evidence/UI-V15-G1-签认单.md`） | 2026-12-30 签认 ⇒ 样板锁定；UI-V14 开启；DEV-17 用户决定保留中文 | 遵守；不重开 G1 |
| UI-06 | V71（无真实模型/获准问题）、V75（无已授权测试文档）记 **BLOCKED** | 本轮在**专用隔离库**用**脱敏合成会话 + 真实文档**补取（非 mock、非前端伪造） |

## 2. 基线事实（`f263f3dd`，改前实测）

| 项 | 事实（实测） | 影响 |
|---|---|---|
| 样式批次 | 已启用 v31/v32/v33/v34；**C05 15 个路由未覆盖**（`/chat`、`/documents`、`/wiki-chat`、`/admin/wiki-*`、`/admin/document-relations-review`、`/retrieval-evals`、`/contract-clauses`、`/preview`） | 本轮登记并启用 v35 |
| 页面标题 | C05 各页多为 `<h2>`（无 `PageHeader`）：V18 知识条目 / V20 分类 / V21 链接 / V22 图谱 / V23 文档关联 / V24（`<strong>`）/ V28 导入 / V29 合同条款 / V19 Wiki Chat（`<h2>`）/ V01 ChatPage（`Title level={4}`）/ V75 预览（`Title level={5}`） | 与视觉标准「页标题 20px/600/#161B22、唯一 h1」不一致 |
| 双留白 | V18/V19/V20/V21/V23/V25–V29 页面根 `<div style={{padding: 24}}>`，外壳 `.workspaceScroll` 已 24px ⇒ 48px | 视觉不一致（C04 同类已修） |
| V01 聊天布局 | `ChatPage` 根节点无内边距（page-mode=chat 外壳 padding 0），容器 `height: calc(100vh - 160px)`（旧壳假设） | 与 V04 同类；本轮改为 `height:100%` + `padding:24` |
| V17 文档管理 | 已接 `PageHeader`（UI-01）；无页面级 padding | 仅回归 |
| V25/V26/V27（隐藏） | 存量 `menu_config.visible=false`（`wikiConflicts`/`wikiSuggestions`/`wikiCoverage`）；`menu-map` 记 `hidden=true` | 仅验证不可见 + 直达页（不开放隐藏菜单） |
| **存量隐藏口径（矩阵差异）** | **7 个 C05 相关叶在 5433 存量为 `visible=false`**：`item.wikiPages`(V18)、`item.wikiGraph`(V22)、`item.retrievalEval`(V24)、`item.wikiImport`(V28)、`item.wikiConflicts`(V25)、`item.wikiSuggestions`(V26)、`item.wikiCoverage`(V27)。03 矩阵仅对 V25/V26/V27 标「隐藏」；V18/V22/V24/V28 标「授权测试角色」 | 按 05 规则「新装库、存量库、投影、开关及权限会改变可见数」，**按存量口径核验**：这 4 页导航不可见、直达可渲染（同 C04 的 V09 处置），**不恢复隐藏菜单**；登记为 concern |
| 存量可见口径 | admin 有效叶去重 **50** + `utilities.item.home` 1 = **51** 可见入口；20 个隐藏 item 码不出现在 admin 导航 | `01-nav-snapshot.json` |
| 数据 | document_catalog **75** / document_version 75 / document_block 2443 / document_parse_run 69；wiki_page **4** / wiki_category 8 / wiki_ontology_link 6 / knowledge_claim 59 / knowledge_conflict **0** / structure_suggestion 3 / retrieval_eval_run 35 / contract_clause_candidate **0** / document_entity_relation_candidate 11 / wiki_import_task 3 / session_message 1742（含 citations 15） | 冲突与合同条款为**真实空结果**（0 行） |
| 合成会话（本包新增） | `q4c05-chat-001`（chat，owner `q4c05_admin`，回答卡带 2 条制度引用 → V01/V71）；`q4c05-docqa-001`（doc_qa，citations 指向 `SAMPLE-EVAL-001`，带 `versionId=20` / `blockIds` → V75） | `tools/q4c05_seed.py`（真实写库、脱敏） |

## 3. 差异清单（改什么 / 判据 / 谁受益）

> M = 本包最小修改；V = 仅核验不改产品；R = 登记不属本包。

| # | 差异 | 判据 | 受益 | 风险 |
|---|---|---|---|---|
| **C05-D-01** M | 样式批次：登记 + 启用 `v35-chat-knowledge`（15 前缀：`/chat`、`/documents`、`/wiki-chat`、`/admin/wiki-pages`、`/admin/wiki-categories`、`/admin/wiki-links`、`/admin/wiki-graph`、`/admin/document-relations-review`、`/retrieval-evals`、`/admin/wiki-conflicts`、`/admin/wiki-suggestions`、`/admin/wiki-coverage`、`/admin/wiki-import`、`/contract-clauses`、`/preview`） | `navSampleScope.test`：命中/不误命中/前批仍命中；实测作用域内顶栏 64、标题 20px/600 `rgb(22,27,34)`；未纳入路由与暗色仍 72/22 | 智能问答 + 企业知识全部路由套用模板 | 低：单点回退（移除批次 id） |
| **C05-D-02** M | 模板对齐：13 个检查点页面的页标题改共享 `PageHeader`（唯一 h1）：V01 `/chat`、V18、V19、V20、V21、V22、V23、V24、V28、V29、V75 `/preview`（V17 既有）；`AdminWikiPagesPage`/`AdminWikiCategoriesPage`/`WikiLinksPage`/`DocumentRelationReviewPage`/`RetrievalEvalPage`/`AdminWikiImportPage`/`ContractClauseReviewPage` 去掉页面级 `padding:24`（消除 48 双留白）；`AdminWikiGraphPage`（page-mode=canvas 外壳 padding 0）保留自身 24 | 实测 h1 20px/600 `rgb(22,27,34)`、`pageHeaderCount=1`、`h2=[]`；无横滚 | 模板一致（UI-V14 第二轮） | 低：只改标题/边距 |
| **C05-D-03** M | V01 `/chat` 布局：根容器 `height:100%`（原 `calc(100vh - 160px)` 旧壳假设）+ `padding:24` + `boxSizing:border-box`；标题 `Title level={4}` → `PageHeader`（actions = 新对话 / 导出 PDF / 术语词典）；`AiAppModeView` 同口径 | 5 档实测：输入面板顶 = 806/986/706/674/662，最后一条消息底 = 692/872/592/560/548，`inputCoversLastMessage=false`、`scrolledToBottom=true`（`05-chat-layout.json`） | 「输入栏不遮挡最后一条消息」检查点 | 低 |
| **C05-D-04** V | 流式中止及重试无重复：`streamGen` 代次锁 + `retryMessage` 移除失败轮再发（P1-3/CHAT-01） | 既有 `chatStore`/`v15_chat_01` 用例全过（13 文件 257 + 追加 20 文件 242） | 检查点 | — |
| **C05-D-05** V | 引用页码可定位：引用卡展示「第 N 页 · 章节」+ 版本徽标；点击按 `versionId` 取锚点 `#blk-*` | 实测 V71 证据区「采购与供应商控制程序.pdf 版本 17 · 1 · 供应商准入 / 2 · 合格供方管理」；V75 弹窗 URL `/preview?documentKey=SAMPLE-EVAL-001&versionId=20#blk-0001`，iframe 内 `highlightedCount=1` | 检查点 | — |
| **C05-D-06** V | 切换版本及撤权受控：`/preview?versionId=` 正确版本 200；跨文档 `versionId` 404；L2 文档对默认密级身份 403、admin 200 | `02-probes.json`：`/documents/SAMPLE-EVAL-001/preview?html=1&versionId=20` 200、`versionId=21` 404；`/documents/288/preview?html=1` admin 200 / know 403 / noauth 403 | 检查点 | — |
| **C05-D-07** V | 文档上传 / 解析状态 / Wiki / 冲突 / 空结果 | V17 上传弹窗（提示 Alert）、解析块抽屉（70 行）；V18 4 行、V20 分类树、V21 链接、V22 图谱空态、V23 10 行、V24 35 行、V28 3 任务、V29 0 行、V25 空态「没有符合条件的冲突」 | 检查点 | — |
| **C05-D-08** V | 角色：`q4c05_know`（user 直授 7 可见 C05 叶 + `item.home` utility）导航 7 叶；`q4c05_noauth` 0 叶「暂无授权菜单」；`q4c05_know` 访问 `/admin/wiki-links` 页面渲染但写面接口 403 | `01-nav-snapshot.json`、`02-probes.json`、`role_*` 截图 | 权限边界 | — |
| **C05-D-09** V | 隐藏项 V25/V26/V27：导航不可见（20 隐藏 item 码不含于 admin 导航）；直达页渲染（不开放隐藏菜单） | `01-nav-snapshot.json` `hiddenItemCodesAbsentFromAdminNav` 20；`hidden_V25/26/27_*` 截图与量测 | 不可见证据 | — |
| **C05-D-10** V | 窄屏 / 英文 / 暗色 | 390：V01/V17 `scrollWidth=390`，`V01_chat_390x844_menu` 菜单可展开（`mobileNav=true`、`item.chat`）；英文：h1 Document Center / Knowledge Pages / Contract Clause Candidate…；暗色：作用域不生效（标题 22px `rgb(241,245,249)`） | 三态无回退 | — |
| **C05-D-11** R | 存量隐藏与矩阵口径差：V18/V22/V24/V28 在 5433 存量为 `visible=false`（矩阵标「授权测试角色」） | 只登记，不恢复隐藏菜单、不开放菜单 | 口径审计 | — |
| **C05-D-12** R | 隐藏页 V25/V26/V27 未做模板对齐（仍是 `<h2>`、无 PageHeader，仅 24 padding）；`/chat` 页标题 `AIChatService` 与侧栏叶标签「SI智脑」不同文案；antd `Tabs.TabPane` / `Modal destroyOnClose` 弃用告警（既有） | 只登记，不改（隐藏页不属本轮达标范围；i18n 控制器专属） | 审计可追溯 | — |

## 4. 环境与纪律

- worktree `.worktrees/q4-c05`；分支 `feat/q4-c05-chat-knowledge`（基点 `f263f3dd`）。
- 专用库 **`5434/qa_metadata_test_q4c05`**（alembic **0235** / **187 表**；由 5433 存量 0235 只读克隆重建
  —— 5433 的 6 张历史 `*_20260930` 备份表不复制，故 187 vs 193）；恒等身份 `q4c05_admin` / `q4c05_know` / `q4c05_noauth`
  （口令仅环境变量 → 本机 `/tmp/q4c05_pw`，不落盘/不进产物）；合成会话 `q4c05-chat-001` / `q4c05-docqa-001`。
- 隔离栈：后端 **8062**、前端 **5212**（独占端口，避 C04 的 8061/5211）；共享栈 **5433/8000/5173 只读、零写入**。
- 硬规则：不改 `frontend/src/i18n/*.ts`；不改共用 SSOT（`UI-V15.md`、`UI-V15-G1-签认单.md`、`NAV-R07.md`、
  `02_四线派单与交付台账.csv`、`verify_nav_baseline.py`）；不改 CI 文件；真实浏览器/接口取证（禁 mock）；
  证据去敏；不代签/不发布/不合并/不推 main/不开 PR。
