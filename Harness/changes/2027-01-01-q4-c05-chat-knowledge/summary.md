# Q4-C05 · summary ｜ 第二轮：智能问答与企业知识（UI-V14 U2）

**状态：DONE_WITH_CONCERNS**
**候选**：基点 `f263f3dd`（= main）+ **`2841de64`**（代码提交）｜ 分支 `feat/q4-c05-chat-knowledge` ｜ worktree `.worktrees/q4-c05`
**日期**：2027-01-01 ｜ **性质**：按差异开发（UI-V14 第二轮）｜ 不代签、不发布、不合并、不推 main、不开 PR

---

## 1　一句话

在**专用库 5434/qa_metadata_test_q4c05（0235 / 187 表 / 存量口径 125 菜单行、可见叶 50 + `utilities.item.home` = 51、隐藏 20 item 码）**上完成 UI-V14 第二轮：
- 新增并启用样式批次 **`v35-chat-knowledge`**（15 个路由前缀；回退=移除该 id；`/home` 仍归 v33）；
- 模板对齐 **V01 / V18–V29 / V75**（共享 `PageHeader` 唯一 h1 20px/600/#161B22；去双留白；复用既有 i18n 键）；
- **V01 `/chat` 布局**：`height:100% + padding:24`（替代旧壳 `calc(100vh - 160px)`），`AiAppModeView` 同口径；
- 核对核心检查点：**聊天输入不遮最后一条消息**（5 档实测 `inputCoversLastMessage=false`、`scrolledToBottom=true`）、**流式中止及重试无重复**（`streamGen` 代次锁 + `retryMessage`，既有用例全过）、**引用页码可定位**（版本徽标 + `第 N 页 · 章节名` + `#blk-*` 命中）、**切换版本及撤权后预览受控**（正确版本 200 / 跨文档版本 404 / L2 文档非授权 403）；
- 复核文档上传、解析状态、Wiki、冲突与空结果（上传弹窗 + 解析块抽屉 70 行；冲突 0 行 / 建议 0 行 / 覆盖度 528 格全缺失 / 合同条款 0 行）；
- **V71 / V75**（上轮 UI-06 BLOCKED）用**脱敏合成会话**（`q4c05-chat-001` / `q4c05-docqa-001`，真实落库）+ 真实文档补取：V71 回答卡「证据 · 制度条款」2 条可打开引用；V75 从 `/documents`「知识问答」引用点击 → 实际路由 `/preview?documentKey=SAMPLE-EVAL-001&versionId=20#blk-0001`（iframe 命中 `blk-0001`、高亮 1 处）；
- 真实页面取证 **58 张**（新目录 `docs/nav/ui/shots/q4-c05/`）+ **57 组读数** + **24 项 API 探针** + 聊天布局 5 档专项；
- 交付 D04：`docs/nav/evidence/UI-V14.md` **§10 第二轮分表**、路由变更、截图索引、冒烟结论、回退点。

## 2　逐项验收登记（按 05 模板）

| 项 | 期望 | 实际 | 状态 | 证据 |
|---|---|---|---|---|
| 样式批次 v35 | 可分批启用，未迁零影响，前批可用 | `v35-chat-knowledge` 登记 15 前缀 + 启用；命中路由 h1 20px/600 `rgb(22,27,34)`、topbar 64；暗色 22px；`/datasource`/`/admin/audit`/`/admin/menus` 不命中；`/home` 仍 v33 | PASS | `navSampleScope.test.tsx`、`03-capture.json`、`UI-V14.md` §10.5 |
| 模板对齐（PageHeader） | 唯一 h1 20px/600 #161B22、无 h2、无横滚 | V01、V18–V24、V28、V29、V75：`h1Count=1`、`pageHeaderCount=1`、`h2=[]`（V02/V17 既有达标只回归） | PASS | 57 组 measurements、截图 58 张 |
| 去双留白 | 页面不再叠加 24px | V18/V20/V21/V23/V24/V28/V29 去页面 padding；graph/canvas 与 chat 自持 24 | PASS | `03-capture.json` |
| 聊天输入不遮最后一条消息 | `inputCoversLastMessage=false` | 5 档：输入栏顶 806/986/706/674/662，最后消息底 692/872/592/560/548；`scrolledToBottom=true` | PASS | `05-chat-layout.json` |
| 流式中止及重试无重复 | 既有实现 + 用例 | `streamGen` 代次锁 + `retryMessage` 移除失败轮重发；`v15_chat_01.test` 全过（13 文件 257 + 20 文件 242 用例集） | PASS | `verification.md` §1 |
| 引用页码可定位 | 页面/章节 + 版本徽标 + 锚点 | V71 证据 `1 · 供应商准入` / `2 · 合格供方管理` + `版本 17`；V75 `#blk-0001` 命中、`highlightedCount=1` | PASS | `03-capture.json` flows、截图 |
| 切换版本及撤权受控 | 正确版本 200 / 错版本 404 / 撤权 403 | `SAMPLE-EVAL-001` `versionId=20` 200、`21` 404；L2 文档 288 admin 200 / know 403 / noauth 403；`q4c05_know` 读他人会话 403 | PASS | `02-probes.json` |
| 文档上传 / 解析状态 | 弹窗 + 解析块可复核 | 上传弹窗（提示 Alert）+ 解析块抽屉（70 行） | PASS | `V17_documents_upload_modal_1440x900.png`、`V17_documents_parse_drawer_1440x900.png` |
| Wiki / 冲突 / 空结果 | 真实空结果不伪造 | V18 4 行；V20 分类树；V21 链接；V22 图谱空态；V25 冲突 0 行；V26 建议 0 行；V27 528 格全缺失；V29 0 行 | PASS | 各页截图 + `03-capture.json` |
| 角色 / 隐藏项 | 无新增权限；隐藏不可见 | `q4c05_know` 7 叶；`q4c05_noauth` 0 叶「暂无授权菜单」；admin-only 接口 403；隐藏 20 码不在导航；V25–V27 直达页渲染 | PASS（存量口径） | `01-nav-snapshot.json`、`02-probes.json`、`hidden_*` 截图 |
| 窄屏 / 英文 / 暗色 | 无回退 | 390 `scrollWidth=390`、菜单可展开；英文 h1 英文；暗色作用域不生效且正常 | PASS | 截图 ×10+ |
| 类型 / 定向回归 | 0 错 | `tsc -b` 0；定向 13 文件 257 过；追加 20 文件 242 过；`git diff --check` 0 | PASS | `verification.md` §1 |
| 缺证/待验 | 如实 | concerns C1–C8（存量隐藏口径差 / 隐藏页未对齐 / 标题文案 / antd 告警 / 合成会话补取 / env 修正） | 登记不阻断 | `verification.md` §7 |

## 3　六件套与提交

| 文件 | 内容 |
|---|---|
| `baseline.md` | 上游输入、改前基线、差异清单 C05-D-01…D-12、环境纪律 |
| `design.md` | 批次方案、模板对齐、核心检查点、V71/V75 取证方案、不做边界 |
| `tasks.md` | 已完成 T1–T14 / 待验 T15–T16 / 明确不做 |
| `verification.md` | 命令/退出码、真实取证、判据实测、改前改后对照、05 提交记录表、console 归因、concerns |
| `rollback.md` | 最小回退（移除 v35 批次 id）+ 代码 revert + 复核 |
| `summary.md` | 本文件 |
| `tools/` | `q4c05_setup.py` / `q4c05_seed.py` / `q4c05_snapshot.py` / `q4c05_probe.py` / `q4c05_capture.mjs` / `q4c05_chat_layout.mjs` / `q4c05_run_stack.sh` / `q4c05_explore.mjs` |
| `evidence/` | `00-env-snapshot.json`、`01-nav-snapshot.json`、`02-probes.json`、`03-capture.json`、`04-shot-manifest.csv`、`05-chat-layout.json` |
| `logs/` | `backend-8062-excerpt.log`（脱敏 583 行）、`frontend-5212.log`、`capture.log` |
| D04 交付 | `docs/nav/evidence/UI-V14.md` **§10 第二轮分表**；`docs/nav/ui/run-q4-c05.json`；`docs/nav/ui/shots/q4-c05/`（58 张） |

| 提交 | 内容 |
|---|---|
| **`2841de64`** | `feat(q4-c05): 第二轮 智能问答与企业知识（v35 批次 + PageHeader 模板对齐 + Chat 布局）` —— 14 文件（navSampleScope + 12 页面组件 + 测试） |
| 本目录提交 | 六件套 + tools + evidence + logs + UI-V14.md §10 + 58 张截图 + run manifest |

## 4　需下游知道的事

1. **批次与回退**：`v35-chat-knowledge` 已启用（15 前缀）；回退 = 从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除该 id（前批 v31–v34 不受影响）。未纳入路由（`/datasource`、`/admin/audit`、`/admin/menus` 等）留待 C06。
2. **共享组件改动**：无共享组件语义改动（仅各页面用 `PageHeader`）；`ChatPage` 容器高度/内边距改动（`height:100% + padding:24`）——若其它页面依赖 `calc(100vh - 160px)` 旧假设需按其自身 page-mode 处理。
3. **存量隐藏口径**：7 个 C05 相关叶在 5433 存量为 `visible=false`（含矩阵标「授权测试角色」的 V18/V22/V24/V28）⇒ 按存量口径核验（导航不可见、直达可渲染），**未恢复隐藏菜单**（concern C1）。
4. **V71/V75 证据方式**：专用库合成脱敏会话（`q4c05-chat-001` / `q4c05-docqa-001`）走真实链路；未调用真实 LLM（回答卡显式降级 `REAL_RUN_FIELDS_MISSING`）。若 D 线要真实模型答案，另在获准环境复拍（concern C5）。
5. **证据**：58 张新图落新目录 `docs/nav/ui/shots/q4-c05/`；旧图/旧 SSOT 零改写；共享 5433 零写入；产物无凭据。

## 5　concerns（不阻断放行，如实登记）

| # | concern | 性质 | 责任 / 复验条件 |
|---|---|---|---|
| C1 | **存量隐藏与矩阵口径差**：V18/V22/V24/V28 在 5433 存量 `visible=false`（03 矩阵标「授权测试角色」） | 存量数据口径（非本轮引入） | D 线/D09 裁定；若放开则导航可见 |
| C2 | 隐藏页 V25/V26/V27 未做模板对齐（仍 `<h2>`）；`/admin/wiki-graph` 保留自身 `padding:24`（canvas 需要） | 本轮不做 | D04 裁定 |
| C3 | `/chat` 页标题 `AIChatService` 与侧栏叶标签「SI智脑」文案不同 | 存量 i18n/菜单数据 | 控制器/菜单数据流程 |
| C4 | antd `Tabs.TabPane`（9 条）/ `Modal destroyOnClose`（2 条）弃用告警 | 既有 | 后续 UI 包 |
| C5 | V71/V75 以合成会话补取（非真实 LLM）；回答卡显式降级标记 | 隔离库证据方式 | 如需真实模型答案，另环境复拍 |
| C6 | 隔离库克隆自 5433 只读（5433 零写入）；187 表（未复制 6 张历史备份表） | 纪律确认 | — |
| C7 | 本地 `backend/.env` 的 `ORACLE_ZJTH_PASSWORD` 与 `TEST_DATABASE_URL` 原为同一行粘连 ⇒ 补换行（gitignore，不入库） | 本地环境修复 | — |
| C8 | V02 `/home` 未改（C03 v33 已消费样板变量） | 已达标 | — |
