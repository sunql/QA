# NAV-F04 · 48页历史布局复核 ｜ Harness V1.3

> 状态：**证据就绪（EVIDENCE_READY；仅盘点，未改任何产品文件；待 D 审计）** ｜ 责任：**A 线** ｜ 日期：**2027-01-02**
> 任务书：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/任务/NAV-F04_48页历史布局复核.md`
> 总控：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/00_总控与派单顺序.md`
> 基线：`origin/main` = **`96dbb8e6`**（worktree `.worktrees/nav-f04`，分支 `nav/nav-f04`，PR **#408 Draft**）
> 下游：**NAV-F05**（标题边距与模板整改；按 §10 分批「已审/待审清单」接手）
> 纪律：真实浏览器（Playwright）+ 真实隔离后端 + 真实数据（**禁 mock / 静态 HTML / 改 DOM**）；只盘点，**本轮不改任何产品文件**；不写 5433；不代签、不发布、不合并 PR、不推 main、不强推；未改历史证据

---

## 1. 结论摘要

| 指标 | 结果 |
|---|---:|
| 路由并集（菜单映射 68 + 状态/动态路由 + App 全量，去 `/login`/`*`） | **81** 条（1440 实测全量） |
| 浏览器实测记录（1440 + 1920） | **88** 条（81×1440 + 7×1920） |
| 截图（问题/重点路由） | **46** 张（`docs/nav/ui/shots/nav-f04/`，5.1 MB） |
| **已达标**（唯一可见 h1 20px/600 PageHeader + 单层边距 + 无横滚） | **41** |
| **仅缺证据 / 口径待裁定** | **3**（`/ontology`、`/lineage`、`/research/compare`） |
| **P0 阻断**（遮挡/错路由/越权/不可操作） | **0**（本扫描未见实测依据） |
| **P1 视觉**（无唯一 h1 / 双留白或多层边距 / 横向溢出） | **31** |
| **待权限（阻塞）**（隐藏+outOfScope / 无真实数据对象） | **6** |
| 横滚单列（1440）：V11 / V32 / V40 / V43 / V44 / V46 | **6/6 均横滚**；V32 @1920 仍横滚（1804/1596） |
| 与 F03 交互 38 项交集 | **19/19 场景、38/38 行**（18 P1 + 1 仅缺证据 + 0 已达标） |
| 历史「48」 | **原始逐页名单未入版本库 ⇒ 无法逐页对应（登记「无法对应数量」，不凑数）**；见 §3 重建/差异解释 |
| C04-C2 点名 7 项 | **7/7 全部 P1 视觉（未迁移模板）**；见 §6 |

> **P0=0 的判定依据**：81 路由 1440 实测中无 `center-empty`/`authDenied`/`pageerror`/`error`；`/data-quality/generate`、`/data-quality/reports`、`/procurement` 重定向均落到预期目标（无错路由）；`/procurement/rfq`、`/procurement/knowledge` 的 `outOfScope` 为隐藏叶**预期 fail-closed**（C04 已判 PASS，不记 P0）；无遮挡/不可操作实测证据（全部页面 DOM 与截图可渲染、表格/按钮可见）。P0 需实测依据，本轮不凭猜测立 P0。

---

## 2. 任务摘要（任务书要点）

1. 从 C04 记录（`UI-V14.md` C04-C2）、`docs/nav/menu-map.json`、`frontend/src/App.tsx`（含动态路由）取并集，路径别名映射同组件；先核对 `object-workbench`、`data-domains`、`semantic-release`、`ontology-properties`、`discovery-review`、`admin/feature-rules`、`V09`；找不到原始逐页名单就如实登记「无法对应数量」。
2. 增加只读扫描脚本（组件、标题来源、padding 候选），再用真实浏览器测唯一可见 h1、20px/600、外壳与页面实际累计边距、宽度；区分「父级已提供标题」「嵌入页」「真实重复」。
3. 单列 `V11/V32/V40/V43/V44/V46` 1440 与 `V32` 1920 横滚；按 **已达标 / 仅缺证据 / P0阻断 / P1视觉 / 待权限（阻塞）** 五类分组；交 F03 38 项交集与「独占文件清单」。
4. 分批交接 NAV-F05（应用与数据 / 知识问答 / 运维安全系统），每批把「已审/待审清单」写入证据（标注 `供 F05 批次 N`）并提交推送。只盘点，禁止批量修改产品代码。
5. 台账每项有路由与实测或明确阻塞；解释「历史 48」与「当前计数」差异；填报 CSV 副本放证据目录（不覆盖 docs/1230 台账原件）。

---

## 3. 「历史 48」与当前计数的差异解释

| 口径 | 数值 | 来源 / 说明 |
|---|---|---|
| 历史「48」 | **48 个页面文件 / 54 处** | `docs/nav/evidence/UI-01.md:62,176`：「54 处页面仍在根部写 `style={{ padding: 24 }}` / `padding: 16`（如 AdminMenusPage、BusinessObjectPage 详情分支、SemanticReleasePage 等 **48 个文件**）⇒ 实际内容边距 48px（24+24）」。`UI-V14.md` C04-C2 引用为「48 页既有遗留」 |
| 历史原始逐页名单 | **缺失** | 仓库与 git 历史均未保留 UI-01 的逐文件清单（仅 3 个举例文件 + 汇总数）⇒ **原始逐页名单无法对应（登记「无法对应数量」，不凑数）** |
| 历史基线 `f15ac59c` 同口径重放（本轮脚本） | **50 文件 / 58 处** | 以精确同模式 `style={{ padding: 24|16 }}` 扫描 `f15ac59c:frontend/src/pages`（含 denied/空态分支；排除 `feature-access-denied` 分支后为 49 文件 / 56 处）⇒ 与历史汇总 48/54 存在 2/4 差异，说明历史数字为约数/含排除项，**不可强行等同** |
| 当前基线 `96dbb8e6` 同口径重放 | **30 文件 / 34 处** | 自 `f15ac59c` 起 **20 个文件**由 C04/C05/C06 迁移去除外层 padding（AdminMenus/Organizations/Roles/SystemConfig/Tools/Users/WikiCategories/WikiImport/WikiPages/BusinessObject/ContractClause/Dictionary/DocumentRelationReview/ProcurementAgentCatalog/ProcurementChase/ProcurementPendingDelivery/WikiLinks/WorkflowApprovals/Definitions/Instances） |
| 当前浏览器实测（96dbb8e6） | **81 路由**：**双留白/多层边距 21 路由**；无唯一可见 h1 **39 路由**；无 PageHeader **40 路由**；横滚 **6 路由** | 见 `03_classification.json` / `F04页面扫描.filled.csv`；双留白 = 外壳 24 + 页面 24/16（或 Tabs 内层再 24） |
| 当前页面文件静态扫描 | 75 个顶层页面文件：36 个无 PageHeader（含 LoginPage）、36 个含 padding 候选（含非根/内部 padding 误报） | `01_page_files_padding.csv`（候选需浏览器实测确认，不直接当判定） |

**解释**：
1. 「48」是 UI-01 基线上的**页面文件计数**（约数，无逐页名单），不是 48 个独立缺陷，也不是矩阵编号页数；`UI-V14.md` C04-C2 的「48 页」沿用该约数口径。
2. 当前代码已由 C04/C05/C06 迁移掉 20 个文件的外层 padding，故当前同口径只剩 30 文件 / 34 处；但仍有**未迁移模板页**（浏览器实测 31 个 P1 视觉路由，其中 21 个双留白/多层边距，39 个无唯一可见 h1）。
3. 本轮以**当前 81 路由实测**为唯一判定分母，历史 48 无法逐项对合；若 D 需要历史逐页对账，需 UI-01 原始清单（仓库无，登记缺口）。

---

## 4. 隔离环境、身份与代码 SHA

| 项 | 值 |
|---|---|
| 基线 / 运行代码 | `origin/main` = **`96dbb8e63fdfc062ef46b3646d2f1120ffc20def`**；worktree HEAD 在本轮先为证据骨架 `9a10c150`（仅 docs 新增，产品代码树与 `96dbb8e6` 一致）；本证据 PR 分支 `nav/nav-f04` |
| 远端镜像声明 | 本轮**未使用**任何远端/生产镜像；全部为 worktree 本地 uvicorn + vite dev 真实运行 |
| 专用测试库 | `localhost:5434/qa_metadata_test_navf04`（容器 `qa-pg-a1`；`CREATE DATABASE ... TEMPLATE qa_metadata_test_q4d04`；alembic **0235**；menu 125 / visible=false 22 / roles 7 / users **25** = 24 克隆 + 1 合成 admin） |
| 后端 | `127.0.0.1:8071`（uvicorn，worktree 代码；`GET /api/v1/health` → **200** `{"status":"ok","appEnv":"development"}`） |
| 前端 | `127.0.0.1:5221`（vite dev；`VITE_API_BASE_URL=http://127.0.0.1:8071/api/v1`；根 `/` → 200） |
| 开关 | `ENABLE_NAV_CENTERS=true`、`ENABLE_AI_APPLICATIONS=true`、`ENABLE_AI_APP_DESIGNER=true`、`ENABLE_AGENT_ORCHESTRATION=true`、`ENABLE_SEMANTIC_RELEASE=true`、`ENABLE_WORKFLOW=true`、`ENABLE_KNOWLEDGE_FACADE=true`、`ENABLE_KNOWLEDGE_DRAFT=true`、`ENABLE_OBJECT_KNOWLEDGE=true`、`ENABLE_ONTOLOGY_MODELING=true`、`ENABLE_ONTOLOGY_GOVERNANCE=true`、`ENABLE_ANSWER_SAMPLES=true`、`ENABLE_CHAT_ANALYSIS=true`、`ENABLE_GOV_QUALITY_SCAN=true`、`ENABLE_OPEN_API_DOMAIN_PORT=true`、`ENABLE_OPS_METRICS=true`、`ENABLE_SEMANTIC_REGISTRY_NL2SQL=true`、`ENABLE_SEMANTIC_REGISTRY_RAG=true`、`AUTH_MODE=real`、`RATE_LIMIT_ENABLED=false`、`WIKI_VECTOR_SYNC_ENABLED=false`、`KNOWLEDGE_VECTOR_SYNC_ENABLED=false`、`DOCS_EMBEDDING_ENABLED=false`、`CORS_ORIGINS=http://127.0.0.1:5221,http://localhost:5221` |
| 合成身份 | **合成 admin**（用户名 `navf04_admin`，admin 角色；随机口令仅本机 `/tmp` 临时文件经环境变量传入，未落盘/未进产物；证据中只写「合成 admin」；已删除） |
| 共享 5433 / 共享栈 | **只读未触碰**（未写入、未执行 pg_dump）；共享栈 8000/5173 未触碰；仅用 5434 专用库与 8071/5221 端口 |
| 用毕清理 | 已停止本线启动的 uvicorn(8071)/vite(5221)（端口已释放）；已删除临时口令文件与临时日志；无 dump 产生 |

---

## 5. 方法与证据（只读扫描 + 真实浏览器）

### 5.1 新增工具（只读 / 隔离准备 / 采集 / 分类）

| 工具 | 作用 | 退出码 |
|---|---|---:|
| `docs/nav/tools/nav_f04_scan.py` | 解析 `App.tsx` 路由 → 组件文件；扫描标题来源（PageHeader/h1/h2/h3/Title/Card）与 padding 候选；输出 `01_routes_scan.{json,csv}`、`01_page_files_padding.csv` | 0 |
| `docs/nav/tools/nav_f04_setup.py` | 在 `qa_metadata_test_navf04` 幂等创建合成 admin；断言库名，不碰 5433 | 0（`ok navf04_admin id=1005 menu=125 hidden=22 roles=7 alembic=0235`） |
| `docs/nav/tools/nav_f04_run_stack.sh` | 启动隔离后端 8071 / 前端 5221（D04 同款开关；断言 DSN 含 `qa_metadata_test_navf04`） | 0（health 200 / vite ready） |
| `docs/nav/evidence/NAV-F04/nav_f04_measure.mjs` | Playwright 真实浏览器（chromium；真实登录 `navf04_admin`；不改 DOM、不 mock）逐路由实测；输出 `02_browser_measure.json` + 截图 | 0（measured 88 / shots 46 / errors 0） |
| `docs/nav/tools/nav_f04_classify.py` | 合并扫描与实测 → 五类分组 / 填报 CSV / 横滚单列 / F03 交集 / 独占文件 | 0（已达标 41 / 仅缺证据 3 / P0 0 / P1视觉 31 / 待权限阻塞 6） |

### 5.2 浏览器实测字段

- 唯一可见 h1：`document.querySelectorAll("h1")` 可见性过滤（宽高>0、非 display:none/visibility:hidden/opacity:0）；记录文本、字号、字重、颜色、是否位于 `[data-testid="page-header"]`。
- 外壳/页面边距：`[data-testid="center-workspace-scroll"]` 的 computed padding-left 为外壳边距；`scroll.firstElementChild` 链的 padding-left 为页面根边距；另取标题/内容锚点相对工作区左缘的实际偏移（累计左内缩）作经验校核；三层 padding（V45/V46）按 DOM 实测 72px 记录。
- **口径说明（按 D 审计 §6.2）**：以 `effectiveInset`（= 标题/内容锚点 `contentLeftDelta`，无标题时取链累计）作为「实际内容左内缩」的**权威读数**——V45/V46 = **72**（三层：外壳24 + Tabs根24 + tab内容24）、V09 `/procurement/bindings` = **48**（外壳24 + 工作区内容块24）、`/research/history` = **40**（锚点 130 受返回按钮影响，非边距读数）；`cumulativePaddingLeft`（scroll+首子链）仅作 chain 引用记录（V45/V46 = 48、V09 = 24），不可用于判定实际内容左内缩。
- 宽度/横滚：工作区 `scrollWidth/clientWidth`、`documentElement.scrollWidth`；列出越出工作区右缘的顶层元素（tag/宽度/overBy）。
- 异常/阻塞：`outOfScope`、`centerEmpty`、`authDenied`、alerts、toasts、console/pageerror 计数（不用于布局判定，仅辅助）。

### 5.3 标题来源区分（父级已提供标题 / 嵌入页 / 真实重复）

| 类型 | 路由 | 实测依据 | 判定 |
|---|---|---|---|
| **父级已提供标题** | `/procurement/bindings`（V09）、`/procurement/rfq`（V08 隐藏）、`/procurement/knowledge`（V10 隐藏） | `ProcurementWorkspaceLayout` 父级渲染 `Title level=4`「采购协同工作区」20px/600 + 返回按钮 + 工作区导航；页面再渲染自身 h2 | 父级标题存在，但页面自绘 h2 21px/700（非 PageHeader h1）+ 48 双留白 ⇒ **真实重复（双标题）**，P1 视觉；V08/V10 阻塞待 F06 |
| 已达标对照（父级工作区 + 页面 h1） | `/procurement/copilot`（V04）、`/procurement/agents`（V05）、`/procurement/pending-delivery`（V06）、`/procurement/chase`（V07） | 同样父级 h4，但页面已迁 `PageHeader h1` 20px/600，且单层 24 | 已达标（工作区 h4 作导航上下文，非重复缺陷） |
| **嵌入页** | `/data-quality/generate`（V45，重定向 → `/data-quality?tab=generate`）、`/data-quality/reports`（V46，重定向 → `/data-quality?tab=reports`） | `App.tsx` `<Navigate>` 到 DataQualityPage Tabs；无独立组件；实测壳24 + Tabs 根24 + tab 内容24 = **72 三层**；无 h1（tab 内 h2 21px/700） | 嵌入页，随容器 V43 `/data-quality` 一并整改（同文件 `DataQualityPage.tsx`） |
| 页面自身 `Title level=4`（无 PageHeader） | `/ontology`（h4「业务语义管理」20/600）、`/research`（h4「研究分析」20/600）、`/research/history`（h4「历史会话」20/600）、`/agents/run`、`/agent-orchestrations`、`/agent-tasks`（Card 内 h4 20/600） | 无父级页面标题；页面以 antd `Title level=4` 或 Card 内 h4 代替 PageHeader h1 | `/ontology` 仅缺证据（canvas/分栏口径待 D 裁定）；其余 P1 视觉（无唯一可见 h1） |
| **真实重复** | `/procurement/bindings`（父级 h4 + 页面 h2）；隐藏项 V08/V10 同型 | 父级标题 + 页面自绘标题两级并存且页面标题非 h1 20px/600 | P1 视觉（V09）；V08/V10 阻塞 |

### 5.4 命令与退出码（2027-01-02）

| 时间（CST） | 命令（脱敏） | 退出码 | 实际 |
|---|---|---:|---|
| 11:19 | `python3 docs/nav/tools/nav_f04_scan.py` | 0 | routes=82（含 /login、*）、pageRoutes=79、pageFilesScanned=75、outerPadding 候选 36、无 PageHeader 36 |
| 11:20 | `docker exec qa-pg-a1 psql ... CREATE DATABASE qa_metadata_test_navf04 TEMPLATE qa_metadata_test_q4d04` | 0 | 0235 / menu 125 / users 24 / roles 7 |
| 11:20 | `NAVF04_PG_PASSWORD=*** NAVF04_PASSWORD=*** backend/.venv/bin/python docs/nav/tools/nav_f04_setup.py` | 0 | `ok navf04_admin id=1005 menu=125 hidden=22 roles=7 alembic=0235` |
| 11:20 | `nohup bash docs/nav/tools/nav_f04_run_stack.sh backend/frontend` | 0 | uvicorn 8071（PID 59321）；vite 5221（PID 59323）；`/api/v1/health` 200、前端 `/` 200 |
| 11:22–11:25 | `node docs/nav/evidence/NAV-F04/nav_f04_measure.mjs` | 0 | measured 88 / shots 46 / errors 0（真实 admin 登录；无 mock） |
| 11:26 | `python3 docs/nav/tools/nav_f04_classify.py` | 0 | 已达标 41 / 仅缺证据 3 / P0 0 / P1视觉 31 / 待权限阻塞 6 |
| 11:37 | `kill <backend/frontend PIDs>`；`lsof -nP -iTCP:8071 -iTCP:5221` | 0 | 端口已释放（free） |

> 证据脱敏：日志摘录仅含启动行与计数（`logs/backend_excerpt.log`、`logs/frontend_excerpt.log`、`logs/env_snapshot.json`）；不含口令/哈希/连接串；临时口令文件与临时日志已删除；截图仅含合成 admin 与克隆测试数据。

---

## 6. C04-C2 点名 7 项逐项核对（全部实测）

| 项 | 路由 / 场景 | 组件 | h1 实测 | 字号字重 | 外壳+页面边距 | 横滚 | 判定 |
|---|---|---|---|---|---|---|---|
| object-workbench | `/object-workbench`（V34） | `ObjectWorkbenchListPage.tsx` | **0**（无 PageHeader） | h2 21px/700「对象工作台」 | 24+24=**48** 双留白 | 1116/1116 无 | **P1视觉**（批次 1） |
| data-domains | `/data-domains`（V30） | `DataDomainPage.tsx` | **0**（无 PageHeader） | h2 21px/700「业务域管理」 | 24+24=**48** | 无 | **P1视觉**（批次 1） |
| semantic-release | `/semantic-release`（V39） | `SemanticReleasePage.tsx` | **0**（无 PageHeader） | h2 21px/700「语义发布管理」 | 24+24=**48** | 无 | **P1视觉**（批次 1） |
| ontology-properties | `/ontology-properties`（V37） | `OntologyPropertyAdminPage.tsx` | **0**（无 PageHeader） | Title level=3 → h3「本体属性管理」 | 24+24=**48** | 无 | **P1视觉**（批次 1） |
| discovery-review | `/discovery-review`（V38） | `OntologyDiscoveryPage.tsx` | **0**（无 PageHeader） | h2 21px/700「本体发现（…）」 | 24+24=**48** | 无 | **P1视觉**（批次 1） |
| admin/feature-rules | `/admin/feature-rules`（V42） | `AdminFeatureRulesPage.tsx` | **0**（无 PageHeader/无页标题） | 无可见页标题 | 24+24=**48** | 无 | **P1视觉**（批次 1） |
| V09 procurement/bindings | `/procurement/bindings`（V09） | `ProcurementBindingsPage.tsx` | **0**（无 PageHeader） | 父级 h4 20px/600 + 页面 h2 21px/700（真实重复） | 24 + 页面块 24 = **48** | 无（1920 亦无） | **P1视觉**（批次 1；按存量可见） |

> 说明：V09 `item.procurementBindings` 在 `menu-map.json` 存量基线为 hidden=true，但 5433/克隆存量 `visible=true`（UI-V14 C04 存量反向口径）⇒ 本轮按存量可见实测（admin 导航/工作区可见，页面正常渲染），并单列存量口径差（同 D04-C5）。

---

## 7. 五类分组（81 路由 @1440）

### 7.1 已达标（41）— 复用，不改（F05 仅登记引用）

`/models`、`/embeddings`、`/chat`、`/datasource`、`/usage`、`/ops-dashboard`、`/status`、`/graph`、`/vectors`、`/admin/audit`、`/admin/tools`、`/admin/users`、`/admin/roles`、`/admin/organizations`、`/admin/menus`、`/admin/system-config`、`/admin/ai-applications`、`/wiki-chat`、`/admin/wiki-pages`、`/admin/wiki-import`、`/admin/wiki-graph`、`/admin/wiki-links`、`/admin/wiki-categories`、`/business-objects`、`/applications`、`/procurement`（重定向 → `/procurement/copilot`）、`/procurement/agents`、`/procurement/chase`（**注：V07 属 F02 独占，390 失败归 F02；本轮 1440/1920 布局达标**）、`/procurement/copilot`、`/procurement/pending-delivery`、`/workflow`、`/workflow/approvals`、`/workflow/definitions`、`/documents`、`/preview`、`/dictionaries`、`/contract-clauses`、`/admin/document-relations-review`、`/retrieval-evals`、`/profile`、`/change-password`

- 共同实测：唯一可见 h1 = PageHeader h1，`20px/600` `rgb(22,27,34)`，无横滚；边距单层 24（chat/canvas 模式：`/chat` `/wiki-chat` `/admin/wiki-graph` 外壳 0 + 自持 24；`/graph` canvas 模式 0/0）。存量隐藏项（V18/V22/V24/V28/V61/V68）为 admin 直达实测，可见性口径另属 D09（不影响 F04）。
- 复用判定：不改页面；F05 不纳入整改清单。

### 7.2 仅缺证据 / 口径待裁定（3）

| 路由 | 场景 | 实测 | 待补证据 / 裁定 |
|---|---|---|---|
| `/ontology` | V36/V74 | 外壳 0 + 页根 24 单层；无 PageHeader；Title level=4 → h4「业务语义管理」20px/600；无横滚 | canvas/分栏模式（`data-page-mode` 自有滚动）；D04 V36 通过；**canvas 页是否要求唯一 h1/PageHeader 待 D 裁定**（UI-01 约定含「分栏页可放右栏顶部」） |
| `/lineage` | V47 | canvas 模式：外壳 0 + 页根 16；无 PageHeader；Card 标题「数据血缘」16px/600；无横滚 | canvas 模式；D04 V47 通过；是否补 PageHeader/唯一 h1 待 D 裁定 |
| `/research/compare` | V16 | 空态（无真实对比报告：`ant-empty`「暂无可对比的报告」）；无页标题；单层 24；无横滚 | 空态无法判断有数据态标题/边距；需真实对比报告数据后补证据（F03 亦列 V16 待验） |

### 7.3 P0 阻断（0）

- **0 项**。本扫描未发现遮挡、错路由、越权或不可操作（见 §1 判定依据）。`/procurement/rfq`、`/procurement/knowledge` 的 `outOfScope` 为存量隐藏叶预期 fail-closed，不记 P0；如需权限裁定归 F06。

### 7.4 P1 视觉（31）— 确需代码修改（本线不改，交 F05 分批）

| 路由 | 场景 | 问题（实测） | 批次 |
|---|---|---|---|
| `/agents` | V11 | 无 h1；单层 24；**横滚 1185/1116 (+69)** | 1 |
| `/agents/run` | V12 | 无 h1（Card 内 h4 20/600）；单层 24 | 1 |
| `/agent-orchestrations` | V13 | 无 h1（Card 内 h4 20/600）；单层 24 | 1 |
| `/agent-tasks` | V14 | 无 h1（Card 内 h4 20/600）；单层 24 | 1 |
| `/research` | V15 | 无 h1（h4「研究分析」20/600）；**24+16=40** | 1 |
| `/research/history` | — | 无 h1（h4「历史会话」20/600）；24+16=40 | 1 |
| `/data-domains` | V30 | 无 h1（h2 21/700）；24+24=48 | 1 |
| `/kpi-governance` | V33 | 无 h1（h2 21/700）；单层 24 | 1 |
| `/local-import` | V35 | 无 h1（Card 标题 16/600）；单层 24 | 1 |
| `/ontology-properties` | V37 | 无 h1（h3）；24+24=48 | 1 |
| `/discovery-review` | V38 | 无 h1（h2 21/700）；24+24=48 | 1 |
| `/semantic-release` | V39 | 无 h1（h2 21/700）；24+24=48 | 1 |
| `/features` | V40 | 无 h1；单层 24；**横滚 1326/1116 (+210，操作列右溢)** | 1 |
| `/entity-mapping` | V41 | 无 h1/无页标题；单层 24 | 1 |
| `/admin/feature-rules` | V42 | 无 h1/无页标题；24+24=48 | 1 |
| `/data-quality` | V43 | 无 h1；24+24=48；**横滚 1331/1116 (+215)** | 1 |
| `/data-quality/rule-params` | V44 | 无 h1（h2 21/700）；24+24=48；**横滚 1502/1116 (+386)** | 1 |
| `/data-quality/generate` | V45 | 嵌入页：无 h1（h2 21/700）；**三层 72** | 1 |
| `/data-quality/reports` | V46 | 嵌入页：无 h1（h2 21/700）；**三层 72**；**横滚 1432/1116 (+316)** | 1 |
| `/data-quality/rules/batch-create` | — | 无 h1（h3）；24+24=48 | 1 |
| `/data-quality/reports/new` | — | 无 h1（h2 21/700）；24+24=48 | 1 |
| `/data-quality/reports/compare` | — | 无 h1（h3）；单层 24 | 1 |
| `/kpi-catalog` | V32 | 无 h1；单层 24；**横滚 1440 1804/1116 (+688)、1920 1804/1596 (+208)** | 1 |
| `/object-workbench` | V34 | 无 h1（h2 21/700）；24+24=48 | 1 |
| `/business-objects/:code` | V73 | 详情分支无 h1（h2 21/700）；24+24=48（列表 `/business-objects` 已达标） | 1 |
| `/procurement/bindings` | V09 | 无 h1（父级 h4 + 页面 h2 真实重复）；24+页面块24=48 | 1 |
| `/home` | V02 | h1 20/600 但非 PageHeader；**24+24=48 双留白** | 2 |
| `/admin/wiki-conflicts` | V25 隐藏 | 无 h1（h2 21/700）；24+24=48 | 2 |
| `/admin/wiki-suggestions` | V26 隐藏 | 无 h1（h2 21/700）；24+24=48 | 2 |
| `/admin/wiki-coverage` | V27 隐藏 | 无 h1（h2 21/700）；24+24=48 | 2 |
| `/documents/workbook-review/:catalogId` | 动态 | 无 h1；24+24=48（真实 catalogId=303） | 2 |

> 问题归并：31 = 无唯一可见 h1 **30**（其中 20 同时双留白/多层）+ `/home` 双留白且非 PageHeader 1 + 横滚 6（V11/V32/V40/V43/V44/V46，4 个与无 h1/双留白重叠）⇒ 具体以逐行 `F04页面扫描.filled.csv` 为准。

### 7.5 待权限（阻塞）（6）

| 路由 | 场景 | 阻塞原因 | 解除条件 / 责任 |
|---|---|---|---|
| `/procurement/rfq` | V08 存量隐藏 | 采购工作区 `outOfScope`（隐藏叶不在 admin 有效叶）；DOM 仍见父级 h4 + 页面 h2 + 48 边距（遮罩态）；D04 按隐藏 PASS | F06 权限裁定/授权测试角色后复测 → 归 F05 批次 1 待定 |
| `/procurement/knowledge` | V10 存量隐藏 | 同上 | 同上 |
| `/data-quality/reports/:id` | 动态 | 专用库 `evaluation_report` **0 行**；实测「评估报告 id=2 不存在」 | D/C 提供真实评估报告对象后复测 |
| `/data-quality/reports/share/:token` | 动态 | `evaluation_report_share` **0 行** / 无真实 token；实测「共享链接无效或已过期」 | 同上（真实已分享 token） |
| `/research/:id` | 动态 | `research_session` 真实 id 仍报「研究会话不存在」（session claim 校验）；无可用对象 | 权限/数据拥有人确认后复测（B/C） |
| `/research/:id/report` | 动态 | 同上 | 同上 |

> 阻塞项均未计入 P1/P0；证据保留空态/错误态读数与截图，不伪造成功态。

---

## 8. 横滚单列：V11/V32/V40/V43/V44/V46 @1440 与 V32 @1920

证据：`docs/nav/evidence/NAV-F04/02_browser_measure.json`、`03_scroll_readings.csv`；截图 `docs/nav/ui/shots/nav-f04/{agents,kpi_catalog,features,data_quality,data_quality_rule_params,data_quality_reports}_1440x900.png`、`kpi_catalog_1920x1080.png`。

| 场景 | 路由 | 视口 | scrollWidth / clientWidth | 溢出量 | 最宽越界元素 | 横滚 |
|---|---|---|---:|---:|---|---|
| V11 | `/agents` | 1440×900 | 1185 / 1116 | +69 | `table` w=1161（overBy 69） | **是** |
| V32 | `/kpi-catalog` | 1440×900 | 1804 / 1116 | +688 | `table` w=1780（overBy 688；列宽合计 1780 无 `scroll.x`） | **是** |
| **V32** | `/kpi-catalog` | **1920×1080** | **1804 / 1596** | **+208** | `table` w=1780（overBy 208） | **是** |
| V40 | `/features` | 1440×900 | 1326 / 1116 | +210 | 操作列 `ant-space` w=266 右溢（overBy 210；按钮不换行） | **是** |
| V43 | `/data-quality` | 1440×900 | 1331 / 1116 | +215 | `table` w=1283（overBy 215） | **是** |
| V44 | `/data-quality/rule-params` | 1440×900 | 1502 / 1116 | +386 | `table` w=1454（overBy 386） | **是** |
| V46 | `/data-quality/reports` | 1440×900 | 1432 / 1116 | +316 | `table` w=1360（overBy 316） | **是** |

补充读数（同一实测）：V40/V43/V44/V46/V11/V09 在 **1920×1080 均无横滚**（1596/1596 或 1596/1596）；仅 V32 1920 仍横滚。证据：`02_browser_measure.json` 对应 key。与 D04 G3 既有登记一致（C04 C1 同族），归后续 UI 包/F05 局部处理（表格 `scroll.x` 取列宽合计；禁止全局覆盖 Ant）。

---

## 9. 与 F03 交互 38 项的交集 + 独占文件清单

### 9.1 与 F03 交互 38 项的交集（19/19 场景、38/38 行）

逐行见 `docs/nav/evidence/NAV-F04/03_f03_intersection.csv`。摘要：

| 场景 | 路由 | F03 行数 | F04 分类 | 关键问题 |
|---|---|---:|---|---|
| V11 | `/agents` | 2 | P1视觉 | 无 h1；横滚 1185/1116 |
| V12 | `/agents/run` | 2 | P1视觉 | 无 h1（h4） |
| V13 | `/agent-orchestrations` | 2 | P1视觉 | 无 h1（h4） |
| V14 | `/agent-tasks` | 2 | P1视觉 | 无 h1（h4） |
| V15 | `/research` | 2 | P1视觉 | 无 h1（h4）；40 边距 |
| V16 | `/research/compare` | 2 | **仅缺证据** | 空态无真实数据；单层 24 |
| V30 | `/data-domains` | 2 | P1视觉 | 无 h1；48 |
| V33 | `/kpi-governance` | 2 | P1视觉 | 无 h1（h2） |
| V35 | `/local-import` | 2 | P1视觉 | 无 h1（Card 标题） |
| V37 | `/ontology-properties` | 2 | P1视觉 | 无 h1（h3）；48 |
| V38 | `/discovery-review` | 2 | P1视觉 | 无 h1；48 |
| V39 | `/semantic-release` | 2 | P1视觉 | 无 h1；48 |
| V40 | `/features` | 2 | P1视觉 | 无 h1；横滚 1326/1116 |
| V41 | `/entity-mapping` | 2 | P1视觉 | 无 h1/无页标题 |
| V42 | `/admin/feature-rules` | 2 | P1视觉 | 无 h1/无页标题；48 |
| V43 | `/data-quality` | 2 | P1视觉 | 无 h1；48；横滚 1331/1116 |
| V44 | `/data-quality/rule-params` | 2 | P1视觉 | 无 h1；48；横滚 1502/1116 |
| V45 | `/data-quality/generate` | 2 | P1视觉 | 嵌入页；无 h1；三层 72 |
| V46 | `/data-quality/reports` | 2 | P1视觉 | 嵌入页；无 h1；三层 72；横滚 1432/1116 |

**交集结论**：
- 交集 = **19/19 场景（38/38 行）**；其中 **18 场景 P1视觉**（拟入 F05 批次 1）、**1 场景 V16 仅缺证据**（空态无真实数据，不排代码整改，待补证据）。
- **F03 的 38 行全部落在 F05 整改/复测关注面** ⇒ 按总控「F04 每批清单经 D 核对、F03 留下该批改前证据即开 F05」「F05 碰触的行在 F07 重跑」：F05 开工前 F03 必须先保存该批改前基线（同账号同视口），F05 后由 F03/F07 重跑这些行；本线不改产品、不动 F03 脚本。

### 9.2 独占文件清单

逐文件见 `docs/nav/evidence/NAV-F04/03_exclusive_files.csv`（含路由、场景、分类、独占性、F05 批次、备注）。要点：

- **独占页面文件（可排 F05）**：`AdminFeatureRulesPage`、`AgentRegistryPage`、`AgentRuntimePage`、`AgentOrchestrationPage`、`AgentTaskPage`、`DataDomainPage`、`DataQualityRuleParamsPage`、`DataQualityRuleBatchCreatePage`、`DataQualityReportCreatePage`、`DataQualityReportComparePage`、`DiscoveryReview`(OntologyDiscoveryPage)、`EntityMappingPage`、`FeatureCatalogPage`、`HomeDashboardPage`、`KpiCatalogPage`、`KpiGovernancePage`、`LocalImportInitPage`、`OntologyPropertyAdminPage`、`ProcurementBindingsPage`、`SemanticReleasePage`、`WorkInstructionReviewPage`、`object-workbench/ObjectWorkbenchListPage`、`research/ResearchListPage`、`research/ResearchHistoryPage`、`research/ResearchComparePage`、`AdminWikiConflictsPage`、`AdminWikiSuggestionsPage`、`AdminWikiCoveragePage` 等。
- **半独占/注意**：
  - `BusinessObjectPage.tsx`：同文件含已达标列表路由 V31（`/business-objects`）与 P1 详情分支 V73（`/business-objects/:code`）⇒ **只改详情分支，禁止回归 V31**。
  - `DataQualityPage.tsx`：同文件承载 V43 容器与 V45/V46 嵌入页（`/data-quality/generate`、`/data-quality/reports` 重定向）⇒ 须一次设计（去双留白 + Tabs 内层 + PageHeader + 表格 `scroll.x`），不另开文件。
- **不列改（他线独占/公共层锁定）**：
  - `ProcurementChasePage.tsx`（V07）归 **F02 独占**；本轮 1440/1920 已达标（390 溢出属 F02 缺陷），F05 不改。
  - 公共层 `PageHeader.tsx`、`pageHeader.module.css`、`theme/layoutTokens.ts`、`theme/navSampleScope.ts`、i18n 文件：归 A 线公共层/锁定，本轮未改；F05 共享层变更需独立回归与回退。
- **阻塞文件**：`ProcurementRfqPage`（V08）、`ProcurementKnowledgePage`（V10）待 F06；`DataQualityReportDetailPage`、`DataQualityReportPublicSharePage`、`research/ResearchSessionPage`、`research/ResearchReportPage` 待真实数据/权限；`OntologyPage`、`LineagePage` 待 D 口径裁定。

---

## 10. 给 NAV-F05 的分批交接清单

> 规则：以下「已审」= F04-A 已按实测确认（待 **D 复核** 后才可开 F05）；「待审/阻塞」= 未满足开工条件，不排 F05 或需 D/F06 裁定。每批开工前 F03 留该批改前证据；F05 改后同账号同视口复测（1440/1920）+ 浅暗色/长名称/窄屏/返回状态（F05 任务书 §3）；REUSE/仅补证行不改。

### 供 F05 批次 1（应用与数据）

**批次范围**：应用中心 + 数据中心（**43 路由**：P1 26 / 仅缺证据 3 / 阻塞 6 / 已达标 8；26+3+6+8=43，43+17+21=81）。

**已审 — 待 F05 整改（26 P1视觉）**：

| # | 路由 | 场景 | 组件文件 | 问题（最小改动候选） |
|---:|---|---|---|---|
| 1 | `/admin/feature-rules` | V42 | `frontend/src/pages/AdminFeatureRulesPage.tsx` | 无 h1/无页标题；24+24=48 → 去页根 padding + PageHeader |
| 2 | `/agent-orchestrations` | V13 | `frontend/src/pages/AgentOrchestrationPage.tsx` | 无 h1（Card 内 h4 20/600）；单层 24 → 提为 PageHeader h1（保留说明/操作） |
| 3 | `/agent-tasks` | V14 | `frontend/src/pages/AgentTaskPage.tsx` | 无 h1（Card 内 h4 20/600）；单层 24 → 同上 |
| 4 | `/agents` | V11 | `frontend/src/pages/AgentRegistryPage.tsx` | 无 h1；横滚 1185/1116 (+69) → PageHeader + 表格局部 `scroll.x` |
| 5 | `/agents/run` | V12 | `frontend/src/pages/AgentRuntimePage.tsx` | 无 h1（Card 内 h4 20/600）；单层 24 → PageHeader |
| 6 | `/business-objects/:code` | V73 | `frontend/src/pages/BusinessObjectPage.tsx` | 详情分支无 h1（h2 21/700）；48；**只改详情分支，勿动 V31 列表** |
| 7 | `/data-domains` | V30 | `frontend/src/pages/DataDomainPage.tsx` | 无 h1（h2 21/700）；48 → PageHeader + 去根 padding |
| 8 | `/data-quality` | V43 | `frontend/src/pages/DataQualityPage.tsx` | 无 h1；48；横滚 1331/1116 (+215) → Tabs 容器页；统一设计（与 V45/V46 同文件） |
| 9 | `/data-quality/generate` | V45 | `frontend/src/pages/DataQualityPage.tsx`（重定向） | 嵌入页；无 h1；三层 72 → 随容器 V43 收敛为单层 24 + PageHeader |
| 10 | `/data-quality/reports` | V46 | `frontend/src/pages/DataQualityPage.tsx`（重定向） | 嵌入页；无 h1；三层 72；横滚 1432/1116 → 同上 + 报告表 `scroll.x` |
| 11 | `/data-quality/reports/compare` | — | `frontend/src/pages/DataQualityReportComparePage.tsx` | 无 h1（h3）；单层 24 → PageHeader |
| 12 | `/data-quality/reports/new` | — | `frontend/src/pages/DataQualityReportCreatePage.tsx` | 无 h1（h2 21/700）；48 → PageHeader + 去根 padding |
| 13 | `/data-quality/rule-params` | V44 | `frontend/src/pages/DataQualityRuleParamsPage.tsx` | 无 h1（h2 21/700）；48；横滚 1502/1116 (+386) → PageHeader + 去根 padding + `scroll.x` |
| 14 | `/data-quality/rules/batch-create` | — | `frontend/src/pages/DataQualityRuleBatchCreatePage.tsx` | 无 h1（h3）；48 → PageHeader + 去根 padding（保留三段分支 padding 语义） |
| 15 | `/discovery-review` | V38 | `frontend/src/pages/OntologyDiscoveryPage.tsx` | 无 h1（h2 21/700）；48 → PageHeader + 去根 padding |
| 16 | `/entity-mapping` | V41 | `frontend/src/pages/EntityMappingPage.tsx` | 无 h1/无页标题；单层 24 → PageHeader（标题补 i18n 键需公共层协调） |
| 17 | `/features` | V40 | `frontend/src/pages/FeatureCatalogPage.tsx` | 无 h1；横滚 1326/1116 (+210) → PageHeader + 操作列不换行/表格局部滚动 |
| 18 | `/kpi-catalog` | V32 | `frontend/src/pages/KpiCatalogPage.tsx` | 无 h1；单层 24；横滚 1440 1804/1116、1920 1804/1596 → PageHeader + 表格 `scroll.x` 取列宽合计 1780 |
| 19 | `/kpi-governance` | V33 | `frontend/src/pages/KpiGovernancePage.tsx` | 无 h1（h2 21/700）；单层 24 → PageHeader（标题复用既有键） |
| 20 | `/local-import` | V35 | `frontend/src/pages/LocalImportInitPage.tsx` | 无 h1（Card 标题 16/600）；单层 24 → PageHeader（卡片与操作保留） |
| 21 | `/object-workbench` | V34 | `frontend/src/pages/object-workbench/ObjectWorkbenchListPage.tsx` | 无 h1（h2 21/700）；48 → PageHeader + 去根 padding |
| 22 | `/ontology-properties` | V37 | `frontend/src/pages/OntologyPropertyAdminPage.tsx` | 无 h1（h3）；48 → PageHeader + 去根 padding |
| 23 | `/procurement/bindings` | V09 | `frontend/src/pages/ProcurementBindingsPage.tsx` | 无 h1（父级 h4 + 页面 h2 真实重复）；48 → PageHeader + 去页面块 padding（保留工作区局部导航） |
| 24 | `/research` | V15 | `frontend/src/pages/research/ResearchListPage.tsx` | 无 h1（h4 20/600）；24+16=40 → PageHeader + 去页根 16 |
| 25 | `/research/history` | — | `frontend/src/pages/research/ResearchHistoryPage.tsx` | 无 h1（h4 20/600）；24+16=40 → 同上（保留返回/对比行） |
| 26 | `/semantic-release` | V39 | `frontend/src/pages/SemanticReleasePage.tsx` | 无 h1（h2 21/700）；48 → PageHeader + 去根 padding |

**已审 — 仅缺证据/待裁定（3，本批不改，等裁定/数据）**：
- `/ontology`（V36/V74，`OntologyPage.tsx`）— canvas/分栏口径待 D 裁定；
- `/lineage`（V47，`LineagePage.tsx`）— canvas 口径待 D 裁定；
- `/research/compare`（V16，`research/ResearchComparePage.tsx`）— 空态无真实数据，补证据后再定。

**待审 — 阻塞（6，本批不排 F05）**：
- `/procurement/rfq`（V08）、`/procurement/knowledge`（V10）— 隐藏 + outOfScope，待 F06；
- `/data-quality/reports/:id`、`/data-quality/reports/share/:token` — 真实报告/分享数据为 0 行，待 D/C 数据；
- `/research/:id`、`/research/:id/report` — 会话 claim/真实对象不可用，待权限/数据确认。

**已达标（8，复用不改）**：`/admin/ai-applications`、`/applications`、`/business-objects`、`/procurement`、`/procurement/agents`、`/procurement/chase`（V07 属 F02，不入 F05）、`/procurement/copilot`、`/procurement/pending-delivery`。

**交接注意**：F03 交互 38 项中 18 个场景在本批（V11–V15、V30、V33、V35、V37–V45；V46 亦在）⇒ 开工前 F03 先存改前证据；按文件分批提交，公共层（PageHeader/layoutTokens/i18n）由 A 锁接口后 C 改页；`DataQualityPage.tsx` 需一次性覆盖 V43/V44?（V44 独立文件）/V45/V46。

---

### 供 F05 批次 2（知识问答）

**批次范围**：智能问答中心 + 企业知识中心（17 路由：P1 5 / 仅缺证据 0 / 阻塞 0 / 已达标 12）。

**已审 — 待 F05 整改（5 P1视觉）**：

| # | 路由 | 场景 | 组件文件 | 问题（最小改动候选） |
|---:|---|---|---|---|
| 1 | `/home` | V02 | `frontend/src/pages/HomeDashboardPage.tsx` | h1 20px/600 为自定义问候（非 PageHeader）；外壳24 + 页根24 = **48 双留白** → 去页面外层 24（保留问候区内部留白）；若需统一标题则 `PageHeader` 标题/问候并存口径需 D 确认（保持 V02 `h1=1 20px/600`） |
| 2 | `/admin/wiki-conflicts` | V25（存量隐藏，直达） | `frontend/src/pages/AdminWikiConflictsPage.tsx` | 无 h1（h2「冲突检测」21px/700）；24+24=**48** → PageHeader + 去根 padding；**不恢复隐藏菜单**（C05 C2/C1） |
| 3 | `/admin/wiki-suggestions` | V26（存量隐藏，直达） | `frontend/src/pages/AdminWikiSuggestionsPage.tsx` | 无 h1（h2「结构化建议」21px/700）；24+24=**48** → 同上 |
| 4 | `/admin/wiki-coverage` | V27（存量隐藏，直达） | `frontend/src/pages/AdminWikiCoveragePage.tsx` | 无 h1（h2「覆盖度看板」21px/700）；24+24=**48** → 同上 |
| 5 | `/documents/workbook-review/:catalogId` | —（动态子路由，catalogId=303 真实数据） | `frontend/src/pages/WorkInstructionReviewPage.tsx` | 无 h1；24+24=**48** → PageHeader + 去根 padding（保留版式告警与复核操作） |

**已审 — 仅缺证据/待裁定（0）**：无。

**待审 — 阻塞（0）**：无。

**已达标（12，复用不改）**：`/admin/document-relations-review`、`/admin/wiki-categories`、`/admin/wiki-graph`、`/admin/wiki-import`（注：环境 SECRET_KEY Fernet toast 观察见 §12，非布局）、`/admin/wiki-links`、`/admin/wiki-pages`、`/chat`、`/contract-clauses`、`/documents`、`/preview`（V75 上下文）、`/retrieval-evals`、`/wiki-chat`。

**交接注意**：
- 本批 P1 仅 4 个独占页面 + `/home`；其中 V25/V26/V27 为存量隐藏页（C05 C2 已登记未对齐），**F05 只改页面模板，不改菜单可见性/授权**（隐藏口径由 F06/D09 裁定）；若 D 决定隐藏页不投入整改，可批准范围裁剪（须写范围/依据/责任人/风险/到期/复测）。
- `/home` 是 V02（C05 责任包）已判通过页，F05 若改须 F03/F07 回归指标卡与 V02 证据。
- `/documents/workbook-review/:catalogId` 为 76 场景外动态子路由（F03 38 项未含）；F05 改后需用真实 catalogId 303 复测（1440/1920 + 告警态）。
- 本批无 F03 38 项交集（V02 不在 38 行；V25–27 为隐藏上下文），无需 F03 改前基线，但 F05 改后仍由 F07 统一候选复测。


---

### 供 F05 批次 3（运维安全系统）

**批次范围**：配置运维中心 + 安全中心 + 系统管理（21 路由：P1 **0** / 仅缺证据 0 / 阻塞 0 / 已达标 **21**）。

**已审 — 待 F05 整改（0）**：**无**。本批全部路由 1440 实测已达标（唯一可见 h1 = PageHeader `20px/600`，单层 24，无横滚），**F05 无页面整改任务**（复用、不改）。

**已达标（21，复用不改）**：`/admin/audit`、`/admin/menus`、`/admin/organizations`、`/admin/roles`（含 V65/V72 授权弹窗上下文）、`/admin/system-config`、`/admin/tools`、`/admin/users`、`/change-password`（V68 隐藏直达）、`/datasource`、`/dictionaries`、`/embeddings`、`/graph`（canvas 模式 h1 达标）、`/models`、`/ops-dashboard`（V61 隐藏直达）、`/profile`、`/status`、`/usage`、`/vectors`、`/workflow`、`/workflow/approvals`、`/workflow/definitions`。

**交接注意**：
- 无 P1、无阻塞、无 F05 改动；仅作为 F05 回归边界（`REUSE` 行不改）。
- 存量隐藏 `ops-dashboard`（V61）、`change-password`（V68）为 admin 直达实测达标；仍保持隐藏（不改菜单/授权）。
- 本批无 F03 38 项交集。


## 11. 阻塞 / 待裁定汇总（跨线）

| # | 事项 | 归属 | 说明 |
|---|---|---|---|
| B1 | `/procurement/rfq`（V08）、`/procurement/knowledge`（V10）隐藏 + 采购工作区 outOfScope | **F06/B 线** | 存量 `visible=false`；admin 工作区有效叶不含；实测遮罩下仍见 h4+h2+48；裁定/授权后可补量，再决定是否排 F05 |
| B2 | 动态路由真实数据：`/data-quality/reports/:id`（evaluation_report 0 行）、`/share/:token`（share 0 行）、`/research/:id`、`/research/:id/report`（会话不存在） | **D/C 线（数据/权限）** | 需真实对象/授权后才可测有数据态；当前仅空态/错误态证据 |
| B3 | canvas/分栏页标题口径：`/ontology`（h4 20/600）、`/lineage`（Card 标题 16/600） | **D 裁定** | UI-01 允许 canvas 模式自有滚动；是否要求唯一 h1/PageHeader 待裁定 |
| B4 | V16 `/research/compare` 空态 | **D/C** | 空态无法判断标题/布局；需真实对比报告数据 |
| B5 | V09 存量可见 vs `menu-map` hidden 口径差（同 D04-C5/DRIFT） | **D09** | 本轮按存量可见实测（P1），未改菜单/权限 |
| B6 | 历史 48 原始逐页名单缺失 | **D 审计** | 无法逐页对应；本轮给出重建口径与当前 81 路由实测 |

---

## 12. 剩余风险与观察（不阻断、不外推）

1. **P0=0 的证据边界**：本扫描针对布局（唯一 h1、字号字重、边距、宽度/横滚、遮挡类页面状态）；未做交互（F03）与暗色/英文/五档全量（F07），不能把「布局达标」外推为交互通过。
2. **环境观察（非布局缺陷）**：隔离栈未配置合法 `SECRET_KEY`（Fernet），`/admin/wiki-import` 与 `/procurement/pending-delivery` 出现 toast「SECRET_KEY 不是合法的 Fernet 密钥」；与 D04 同环境口径，不影响布局读数；建议 F07/正式环境配置合法密钥（B/D 线环境事项）。
3. **克隆数据噪声**：后端日志出现 legacy `OUTSIDE_CENTER` 告警（11609 行，源自克隆库旧 section 行），不影响 admin 导航（50 叶 + home）与页面实测；不属 F04 缺陷。
4. **V07 390 失败**：属 F02 独占（D04 失败 1 行 823/390），本轮未复测；不得在 F05 改动 `ProcurementChasePage.tsx`。
5. **横滚为既有问题**：V11/V32/V40/V43/V44/V46 与 C04 C1/D04-C3 一致；F05 仅在页面局部处理（表格 `scroll.x` 取列宽合计/操作列），禁止全局覆盖 Ant 或改菜单权限。
6. **截图体积**：46 张 5.1MB（仅问题/重点路由）；未覆盖全部 81 路由截图（全量读数在 JSON；既有 D04 71 张图未删改）。
7. **证据 SHA**：本报告基线与运行代码 `96dbb8e6`；PR 分支后续仅有 docs/证据/只读工具提交，产品代码未变（`git diff 96dbb8e6 -- . ':(exclude)docs' ':(exclude)Harness'` 为空，见 §13 自检）。

---

## 13. 证据索引与自检

| 类 | 路径 |
|---|---|
| 本文件 | `docs/nav/evidence/NAV-F04.md` |
| 只读静态扫描输出 | `docs/nav/evidence/NAV-F04/01_routes_scan.json`、`01_routes_scan.csv`、`01_page_files_padding.csv` |
| 浏览器实测原始读数（88 条） | `docs/nav/evidence/NAV-F04/02_browser_measure.json` |
| 台账填报副本（81 行，模板列，不覆盖 docs/1230 原件） | `docs/nav/evidence/NAV-F04/F04页面扫描.filled.csv` |
| 五类分组结构化结果 | `docs/nav/evidence/NAV-F04/03_classification.json` |
| 横滚单列 | `docs/nav/evidence/NAV-F04/03_scroll_readings.csv`（+ 本文件 §8） |
| F03 交集 | `docs/nav/evidence/NAV-F04/03_f03_intersection.csv` |
| 独占文件清单 | `docs/nav/evidence/NAV-F04/03_exclusive_files.csv` |
| 工具（只读/隔离） | `docs/nav/tools/nav_f04_scan.py`、`nav_f04_setup.py`、`nav_f04_run_stack.sh`、`nav_f04_classify.py`、`docs/nav/evidence/NAV-F04/nav_f04_measure.mjs` |
| 日志（脱敏） | `docs/nav/evidence/NAV-F04/logs/env_snapshot.json`、`backend_excerpt.log`、`frontend_excerpt.log` |
| 截图（46 张） | `docs/nav/ui/shots/nav-f04/`（新目录，未改写历史截图） |

**自检**：`git diff --check` 0；未改产品文件（仅 `docs/nav/evidence/NAV-F04*`、`docs/nav/tools/nav_f04_*`、`docs/nav/ui/shots/nav-f04/`）；未写 5433；未删改历史证据；未合并/未推 main。

---

## 14. 复测与回退

- 本线只产出证据：**无需回退产品代码**；撤回 = 回退/关闭 PR #408（仅 docs/工具/截图）。
- 退出条件（供 F07 统一候选复测）：F05 改后对每批 P1 路由做 1440（+ V32 1920 / V11/V40/V43/V44/V46 1440）复测：唯一可见 h1 `20px/600`、边距单层 20–24、横滚 `scrollWidth==clientWidth`；阻塞项在 F06/数据解除后补量；canvas 口径与历史 48 对账由 D 裁定后关闭。

---

## 15. 执行进展（分批）

- 2027-01-02：证据骨架 + PR #408 Draft（`9a10c150`）
- 2027-01-02：S1 静态扫描 / S2 隔离环境+合成 admin / S3 真实浏览器实测 / S4 分组+CSV（本提交）
- 2027-01-02：**供 F05 批次 1（应用与数据）交接**（本提交，§10 批次 1）
- 2027-01-02：**供 F05 批次 2（知识问答）交接**（本提交）
- 2027-01-02：**供 F05 批次 3（运维安全系统）交接** + 收尾清理（停 8071/5221、删除临时口令与临时日志、`/tmp/navf04*` 已清空；状态 EVIDENCE_READY，待 D 审计）
