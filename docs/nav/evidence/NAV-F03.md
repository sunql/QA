# NAV-F03 · 19 场景交互补验（Harness V1.3）

> 状态：**DONE（仅补证）** ｜ 责任：D 线（A/C 接缺陷）｜ 日期：2027-01-02
> 任务书：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/任务/NAV-F03_19场景交互补验.md`
> 基线：`origin/main` = `96dbb8e6`（本 worktree HEAD）；**本包只补证与提交交互测试，不改产品代码**
> 台账副本：`docs/nav/evidence/NAV-F03/F03交互38项.filled.csv`（**未覆盖** `docs/1230` 原件）
> 证据目录：`docs/nav/evidence/NAV-F03/`
> 回填（2027-01-02）：F06 权限矩阵已交付（PR #407 head `9107edc2`）；12 行隐藏项结论改为「待业务裁定（F06 R1，DRIFT-Q4D02-02）；F06 矩阵已核」，最终统计 **26 通过 / 12 待业务裁定**（未关闭）— 见 §10。

---

## 1. 分类结论（复用 / 仅补证 / 确需代码修改 / 阻塞）

| 类别 | 结论 |
|---|---|
| **复用** | 授权真实登录与七中心外壳校验脚手架思路（`frontend/e2e/support/navUiReal.ts`）；D04 隔离栈配方（`Harness/changes/2027-01-01-q4-d04-full-site-regression/tools/q4d04_run_stack.sh` / `q4d04_setup.py`）；D04 历史渲染截图 `docs/nav/ui/shots/q4-d04/`（仅作历史图证，**未替代交互验收**）。 |
| **仅补证** | 新增独立真实 Playwright 交互 spec（`frontend/e2e/nav-f03-interaction.spec.ts` + `support/navF03.ts` + `support/navF03Handlers.ts` + 专用 config）；19 场景 × 2 视口（38 行）真实交互实测、断言、截图、读数与填报台账。 |
| **确需代码修改** | **无**（38 行 408 条断言全部通过，未登记产品缺陷；产品代码 0 改动）。 |
| **阻塞** | **隐藏项 6 场景 × 2 视口 = 12 行待 B 线 F06 权限矩阵裁定**（V15/V16/V33/V44/V45/V46，反向授权读数已留，未决项不关闭）；其中 10 行含替代/降级断言待签认（V16/V33/V44/V45/V46）；正向授权条件待 F06 后补测。 |

---

## 2. 基线、隔离环境与合成身份

| 项 | 值 |
|---|---|
| 候选基线 | `96dbb8e6`（`origin/main`；worktree `…/.worktrees/nav-f03`，分支 `nav/nav-f03`） |
| 专用测试库 | 5434 `qa_metadata_test_navf03`（由 `qa_metadata_test_q4d04` 模板克隆；alembic `0235`；`menu_config=125`、`visible=false=22`、`roles=7`） |
| 后端 | `127.0.0.1:8074`，本 worktree 代码（`uvicorn app.main:app`）；`DATABASE_URL=...qa_metadata_test_navf03`；`ENABLE_NAV_CENTERS=true` 等同款开关；`AUTH_MODE=real`；`RATE_LIMIT_ENABLED=false`；向量同步关闭；`SECRET_KEY` 经环境变量注入（取自本机既有本地 env，未落仓库/证据） |
| 前端 | `127.0.0.1:5224`，本 worktree（`vite --host 127.0.0.1 --port 5224 --strictPort`）；`VITE_API_BASE_URL=http://127.0.0.1:8074/api/v1` |
| 写库边界 | **全程未写 5433 `qa_metadata`、未写生产、未发布、未合并 PR**；仅写专用库 `qa_metadata_test_navf03`（合成身份） |
| 视口/语言 | 1440×900、1920×1080；zh-CN、light、DPR 1、100% 缩放 |

### 合成身份（均在专用库创建；口令仅经环境变量/`/tmp` 临时文件传入，**不落仓库/证据/日志**，用毕已删）

| 身份 | 角色/授权（专用库） | 用途 |
|---|---|---|
| `navf03_admin` | 角色 `admin` | 主执行身份（19 场景主流程） |
| `navf03_business` | 角色 `user` + `permission_grant(USER)`：`item.home,item.dataDomains,item.kpiGovernance,item.ontology,item.businessObjects,item.chat` | 业务视角复核（V30/V33 及隐藏项反向） |
| `navf03_technical` | 角色 `user` + `permission_grant(USER)`：`item.home,item.localImport,item.ontologyProperties,item.discoveryReview,item.semanticRelease,item.features,item.entityMapping,item.adminFeatureRules,item.dataQuality,item.ontology,item.businessObjects,item.chat` | 技术视角复核（V35/V37–V46 及隐藏项反向） |
| `navf03_noauth` | 角色 `user` + 0 授权 | 无授权导航反向读数（API `leafCount=0`） |

---

## 3. 执行命令与退出码

### 3.1 任务书验证命令（原始输出：`docs/nav/evidence/NAV-F03/verify-commands.txt`）

```bash
git grep -n 'NAV_UI_ONLY' -- frontend/e2e
# exit=0：仅命中既有 nav-ui-real.spec.ts:21 注释与 support/navUiReal.ts:151（NAV_UI_ONLY 既有约定）
(cd frontend && npx playwright test -c e2e/nav-ui-real.playwright.config.ts --list)
# exit=0：Total: 77 tests in 1 file
(cd frontend && npx playwright test -c e2e/nav-f03-interaction.playwright.config.ts --list)
# exit=0：Total: 38 tests in 1 file
git diff --check
# exit=0（无空白/冲突标记）
```

### 3.2 交互实测命令（真实栈，禁 mock）

```bash
cd frontend
NAV_UI_BASE_URL=http://127.0.0.1:5224 \
NAV_UI_USERNAME=navf03_admin NAV_UI_PASSWORD="$(<安全渠道>)" \
NAV_UI_SHA=96dbb8e6 \
NAV_UI_BUSINESS_USERNAME=navf03_business NAV_UI_BUSINESS_PASSWORD="$(<安全渠道>)" \
NAV_UI_TECHNICAL_USERNAME=navf03_technical NAV_UI_TECHNICAL_PASSWORD="$(<安全渠道>)" \
NAV_UI_NOAUTH_USERNAME=navf03_noauth NAV_UI_NOAUTH_PASSWORD="$(<安全渠道>)" \
NAV_F03_API_BASE_URL=http://127.0.0.1:8074 \
npx playwright test -c e2e/nav-f03-interaction.playwright.config.ts --workers=1 --reporter=list
```

- 最终整轮：**`38 passed (15.3m)`**，退出码 **0**（`docs/nav/evidence/NAV-F03/exit-code.txt`，原始日志 `run.log`）。
- 初次整轮归档保留：`run-initial.log` / `exit-code-initial.txt`（退出码 1）：其中 V16×2、V38×2 为**测试脚本断言口径问题**（V16 空态文案与带 `ids` 的条件区分；V38 嵌套页签 activeTab 读取取到内层「候选」页签），修正脚本后**仅重跑并通过**，随后做**整轮干净重跑**得 38/38、exit 0。未改产品。

---

## 4. 38 项结果统计

- **总行数**：38（19 场景 × 2 视口），无重无漏（1440×900=19，1920×1080=19；`run-results.json` 键唯一 38）。
- **断言**：**408 条断言全部通过（408/408，0 失败）**。

| 结论 | 行数 | 场景/视口说明 |
|---|---:|---|
| **通过** | **26** | V11–V14、V30、V35、V37–V43 各 ×2 视口 |
| **待 F06** | **12** | V15、V16、V33、V44、V45、V46 各 ×2 视口（隐藏项；反向授权读数已采，正向授权/争议裁定待 B 线 F06） |
| **失败** | 0 | 无产品缺陷；无断言失败 |
| **待签认** | 0（独立结论） | 10 行隐藏项含替代/降级断言待签认（记录于「待 F06」行内，未单独关闭） |
| **阻塞** | 0 | 无环境阻塞（V35 向导 Schema 列表正常加载 23 个 Schema） |

### 4.1 按视口

| 视口 | 通过 | 待 F06 | 失败 | 阻塞 |
|---|---:|---:|---:|---:|
| 1440×900 | 13 | 6 | 0 | 0 |
| 1920×1080 | 13 | 6 | 0 | 0 |

### 4.2 逐场景 × 视口明细

| 场景 | 名称 | 路径 | 视角 | 1440×900 | 1920×1080 | 断言 | 关键实测读数（两视口一致） |
|---|---|---|---|---|---|---|---|
| V11 | Agent 注册/管理 | `/agents` | — | 通过 | 通过 | 12/12 ×2 | 状态筛选=draft（16→0 行）→ 应用目录入口唯一（卡片/进入=1）→ 局部导航 4 项无重复 → 后退 URL 保留；跨路由本地条件回默认（C04 C4 既有行为） |
| V12 | Agent 运行 | `/agents/run` | — | 通过 | 通过 | 12/12 ×2 | 选 Agent + 填输入（不点运行）→ 目录入口唯一 → 局部导航 4 项无重复 → 返回 URL 保留 |
| V13 | Agent 编排 | `/agent-orchestrations` | — | 通过 | 通过 | 12/12 ×2 | 编辑弹窗填描述（不保存）→ 目录入口唯一 → 局部导航 4 项无重复 → 返回 URL 保留 |
| V14 | Agent 任务 | `/agent-tasks` | — | 通过 | 通过 | 12/12 ×2 | 选编排配置/模型 + 填任务（不点创建运行）→ 目录入口唯一 → 局部导航 4 项无重复 → 返回 URL 保留 |
| V15 | 研究分析 | `/research` | — | 待F06 | 待F06 | 7/7 ×2 | 隐藏项：admin/业务/技术/无权导航叶均 0，应用目录 0；直达落 `center.qa` 外壳；问题输入可填（不提交）；历史会话往返 `/research/history`→`/research` |
| V16 | 研究对比 | `/research/compare` | — | 待F06 | 待F06 | 7/7 ×2 | 隐藏项：导航/目录均 0；无 ids 显式「暂无可对比的报告」；`?ids=1,2` 参数保留并渲染对比视图（不存在的会话触发 HTTP 422 ×8，记 F06/裁定） |
| V30 | 业务域管理 | `/data-domains` | business | 通过 | 通过 | 12/12 ×2 | 业务视角 h2=业务域管理+业务提示；技术视角 h2=数据域、无业务提示；5 行；编辑弹窗详情（ASSET/资产域）→ 关闭返回保留；业务身份导航叶=1 |
| V33 | 指标治理 | `/kpi-governance` | business | 待F06 | 待F06 | 13/13 ×2 | 隐藏+admin-only：看板 stats/gate testids 齐全，只读刷新有效；业务/技术身份直达均显示「仅管理员可见」；导航叶=0；替代断言待签认 |
| V35 | 本地数据初始化 | `/local-import` | technical | 通过 | 通过 | 10/10 ×2 | 技术视角 datasourceSelect=THBI Oracle（8 选项）；开始导入向导打开并加载 23 个 Schema（不进入导入提交）→ 关闭返回数据源保留；技术身份导航叶=1 |
| V37 | 本体属性管理 | `/ontology-properties` | technical | 通过 | 通过 | 11/11 ×2 | 技术表头（所属类/属性名/数据类型/描述/值域/操作）；关键字筛选 20→13 行；编辑弹窗「编辑属性：ACCCOD_0」关闭后保留筛选；导航同时含 business 投影与 technical 叶（2 presentation，1 码） |
| V38 | 本体发现 | `/discovery-review` | technical | 通过 | 通过 | 12/12 ×2 | 发现源/运行/评审/AI 建模页签切换（视图筛选）；页签返回保留 5 行；登记发现源子流程弹窗打开/关闭后保留当前页签与列表 |
| V39 | 语义发布 | `/semantic-release` | technical | 通过 | 通过 | 11/11 ×2 | 数据域筛选 PROCUREMENT（9→6 行）；详情抽屉打开（URL 带 `releaseId=22`），关闭后移除 `releaseId` 且保留筛选与 6 行；未点激活/回滚/校验/编译草稿 |
| V40 | Feature 目录 | `/features` | technical | 通过 | 通过 | 9/9 ×2 | 特征名筛选生效；特征值弹窗「特征值 - MATERIAL_SHORTAGE_RISK」关闭后保留筛选与行数；未点计算/批量计算/新建 |
| V41 | 编码映射 | `/entity-mapping` | technical | 通过 | 通过 | 8/8 ×2 | 实体类型筛选 SUPPLIER（首行实体类型=SUPPLIER，20 行/页分页）；编辑映射弹窗关闭后保留筛选 |
| V42 | Feature 规则 | `/admin/feature-rules` | technical | 通过 | 通过 | 8/8 ×2 | 4 行；编辑抽屉打开（规则字段回填）→ 关闭返回保留列表与 URL；分页存在（无筛选控件，子流程替代已记录） |
| V43 | 数据质量管理 | `/data-quality` | technical | 通过 | 通过 | 12/12 ×2 | 7 个筛选控件齐全；规则名称筛选（6→1 行）；编辑规则弹窗关闭后保留筛选；页签切换写入 URL `tab=scores`/`tab=rules` |
| V44 | 规则参数 | `/data-quality/rule-params` | technical | 待F06 | 待F06 | 10/10 ×2 | 隐藏项：导航/目录均 0；直达落 `center.qa`；结构化规则表头含配置模式/规则参数；编辑规则弹窗（阈值/严重级别）关闭返回保留；无筛选控件（替代待签认） |
| V45 | 质量生成 | `/data-quality/generate` | technical | 待F06 | 待F06 | 14/14 ×2 | 隐藏项：重定向 `/data-quality?tab=generate`；向导步骤1 选择本体类→步骤2 选择数据源→上一步返回步骤1；**仅到确认落库前，未提交** |
| V46 | 质量报告 | `/data-quality/reports` | technical | 待F06 | 待F06 | 12/12 ×2 | 隐藏项：重定向 `/data-quality?tab=reports`； 0 条报告「暂无报告」；名称筛选输入保留；新建报告页子流程到确认前 → 后退回列表页签保留 |

> 明细与逐条断言见 `docs/nav/evidence/NAV-F03/run-results.json`（每行含 steps/assertions/urls/readings/notes/screenshots）；填报台账见 `F03交互38项.filled.csv`。

---

## 5. 失败项

**无产品失败项**（408/408 断言通过；未向 A/C 线登记缺陷）。

仅记录测试脚本自身的两次首轮断言口径修正（不影响产品，已在 `run-initial.log` 保留原始失败日志并整轮重跑通过）：
1. V16：首版把「无 ids 空态」与「带 `ids` 对比视图」混为一条断言（`ids=1,2` 实际渲染「未生成报告」并伴随 HTTP 422 ×8）；拆为两条断言后通过。
2. V38：首版用 `activeTab` 读取嵌套页签取到内层「候选 (10)」；改为校验外层「评审」tab `aria-selected=true` 且工作区含「发现评审」后通过。

---

## 6. 待 F06 权限争议项（隐藏项，未决不关闭）

隐藏 6 场景 × 2 视口 = **12 行**结论为「待F06」。已采集反向授权读数（两视口一致）：

| 场景 | 菜单码 | admin 导航 | 应用目录入口 | business 导航 | technical 导航 | noauth 导航 | 直达渲染壳层 | 替代断言/备注 |
|---|---|---:|---:|---:|---:|---:|---|---|
| V15 研究分析 | `item.researchSession` | 0 | 0 | 0 | 0 | 0 | `center.qa`（智能问答中心） | 表单输入可设（不提交）；历史会话往返 URL 保留 |
| V16 研究对比 | `item.researchCompare` | 0 | 0 | 0 | 0 | 0 | `center.qa` | `?ids=1,2` 不存在会话触发 HTTP 422 ×8；待签认 |
| V33 指标治理 | `item.kpiGovernance` | 0 | 0 | 0 | 0 | 0 | `center.qa` | admin 看板可读；业务/技术直达均「仅管理员可见」；无筛选/详情，待签认 |
| V44 规则参数 | `item.dataQualityRuleParams` | 0 | 0 | 0 | 0 | 0 | `center.qa` | 直达页可读（编辑弹窗子流程）；无筛选，待签认 |
| V45 质量生成 | `item.dataQualityGenerate` | 0 | 0 | 0 | 0 | 0 | `center.qa`（重定向 tab=generate） | 向导到步骤2（确认落库前停止）；待签认 |
| V46 质量报告 | `item.dataQualityReport` | 0 | 0 | 0 | 0 | 0 | `center.qa`（重定向 tab=reports） | 库内 0 条报告，空态+新建页子流程；待签认 |

- 角色 API 反向读数（`GET /api/v1/menu-config/navigation`）：`navf03_business` 叶数 7、`navf03_technical` 叶数 15、`navf03_noauth` 叶数 0，目标隐藏码出现次数均为 **0**。
- **待 F06 后的补测记录**：待 B 线 `docs/nav/evidence/NAV-F06.md` 权限矩阵/`台账/F06权限差异.csv` 落定后，按 F06 裁定对上述 12 行补测正向授权（可达/深链/API）并回填结论；应用目录入口在隐藏口径下依 F06 决定是否应为 0。
- 结论引用：B 线 F06 结论尚未产出（`F06权限差异.csv` 仅表头）→ 本包按任务书**保留待 F06**，未代签。

---

## 7. 交互观察（非失败，交主控/F06 知悉）

1. **隐藏项直达外壳回落**：V15/V16/V33/V44/V45/V46 直达时路由未匹配到 `center.data`/`center.app` 的授权叶，七中心外壳显示为 `center.qa`（智能问答中心）「默认入口」；页面主体仍渲染。上述为实测读数，是否允许及外壳归属需 F06/主控裁定。
2. **跨路由本地筛选不持久**：V11–V14/V15 返回后本地筛选/输入/弹窗回默认（URL 路由保留），与 C04 C4 已登记既有行为一致；本包按 C04 C4 口径（URL/路由保留）判定「返回保留」通过，并已在每行 notes 记录。
3. **V16 不存在会话对比**：`/research/compare?ids=1,2` 对不存在的会话渲染「未生成报告」并弹出「请求失败 (HTTP 422) ×8」；合成 admin 无自有研究会话（`/research/sessions` 返回 `[]`，既有归属隔离）。前端容错与隐藏路由授权待 F06/主控裁定。
4. **V33 替代断言**：隐藏 + admin-only 看板无筛选/详情控件，仅以只读刷新 + stats/gate 读数作为替代断言（待签认）。
5. **V35 向导**：隔离环境向导可加载 23 个 Schema 且未提交；无筛选控件（N/A 记录）。
6. **V37 投影**：`item.ontologyProperties` 在管理员/技术身份导航中返回 2 个 presentation（technical canonical + business-projection「业务属性定义」），同一授权码、不新增授权（与 D04 §4.3 一致）。

---

## 8. 证据文件清单（均在本 worktree，待提交）

| 文件 | 说明 |
|---|---|
| `docs/nav/evidence/NAV-F03.md` | 本报告 |
| `docs/nav/evidence/NAV-F03/F03交互38项.filled.csv` | 38 行填报台账（表头同 `docs/1230` 原件；未覆盖原件） |
| `docs/nav/evidence/NAV-F03/run-results.json` | 38 行逐项结果：steps / assertions / urls / readings / notes / defects / screenshots（脱敏，不含口令） |
| `docs/nav/evidence/NAV-F03/run.log` + `exit-code.txt` | 最终整轮原始日志与退出码（38 passed / exit 0） |
| `docs/nav/evidence/NAV-F03/run-initial.log` + `exit-code-initial.txt` | 首轮原始日志与退出码（脚本断言口径问题，4 failed / exit 1；保留不删改） |
| `docs/nav/evidence/NAV-F03/verify-commands.txt` | 任务书验证命令原始输出与退出码 |
| `docs/nav/evidence/NAV-F03/shots/` | 38 张交互态 PNG（`V*_<视口>_entry|state|direct.png`，真实浏览器截屏） |
| `frontend/e2e/nav-f03-interaction.spec.ts` | 独立真实交互 spec（38 用例 = 19 场景 × 2 视口） |
| `frontend/e2e/nav-f03-interaction.playwright.config.ts` | 专用 Playwright 配置（禁 mock、workers=1） |
| `frontend/e2e/support/navF03.ts` | 场景/视口定义、真实登录、导航/DOM 读数、结果落盘 |
| `frontend/e2e/support/navF03Handlers.ts` | 19 场景交互执行器（条件/入口唯一/局部导航/视角字段/筛选详情返回/隐藏反向） |

---

## 9. 剩余风险与复测

1. **F06 未决**：12 行隐藏项未关闭；须 F06 权限矩阵产出后补测正向授权并回填，HOLD 期间不得宣称 38 行全通过。
2. **V16 HTTP 422**：不存在的对比会话触发 422 toast ×8，需主控/F06 裁定是否属缺陷或仅数据条件。
3. **替代断言待签认**：V16/V33/V44/V45/V46（10 行）的替代/降级断言需有权人签认；未签认前保持「待 F06」不关闭。
4. **C04 C4 既有行为**：跨路由本地筛选不持久（仅 URL/路由保留），如产品要求持久化属新需求（D09 裁定）。
5. **F05 碰触行**：任务书要求 F05 模版整改后相关行在 F07 重跑；本包未改产品，候选变更后须按同 spec 复跑（复测 SHA 待填）。
6. **环境清理**：本包隔离后端 8074 / 前端 5224 进程已按收尾要求停止；`/tmp` 临时口令文件已删除；专用库 `qa_metadata_test_navf03` 保留（可复核），未触碰 5433 生产库/生产环境。
7. **未做事项**：未改产品、未发布、未合并 PR、未推 main、未强推、未删改历史证据、未代签。

---

## 10. F06 裁定前回填（2027-01-02）

> 输入：B 线 **NAV-F06**（Draft PR **#407**，分支 `nav/nav-f01-f06`，head **`9107edc2`**，只读引用）
> 引用文件：`docs/nav/evidence/NAV-F06.md`、`docs/nav/evidence/NAV-F06/f03-permission-matrix.csv`、`NAV-F06/nav-visibility-matrix.csv`、`NAV-F06/hidden-diff.csv`、`NAV-F06/targeted-api-probes.json`
> 回填范围：F03 38 行中 12 行隐藏项（V15/V16/V33/V44/V45/V46 × 1440×900 & 1920×1080）；**不关闭未决项、不代签**。

### 10.1 F06 矩阵要点（仅引用，不展开 F06 其他项）

- **设计隐藏 7** vs **存量有效隐藏 17**：交集 6；仅设计隐藏 1 = V09 `item.procurementBindings`（存量可见反向）；**仅存量隐藏 11** = V15/V16/V18/V22/V24/V28/V33/V44/V45/V46/V61（对应 `DRIFT-Q4D02-02`）。F03 的 6 个隐藏场景全部属于「仅存量隐藏 11」。
- F06 本包**未改任何 `menu_config.visible`、未代签**；该口径差列入 **R1**（选项 A：按存量口径豁免 / 选项 B：存量行 `visible` 对齐设计 seed），**待业务负责人裁定（D09）**。
- F06 实测与本包 F03 反向授权读数**一致**：6 场景均为存量隐藏；9 个身份（含 `hidden_grant` 直授）导航均不可见；导航 API 不含目标码；本包 `/applications` 应用目录入口均为 0；深链可渲染/重定向且无高亮；无权身份空态；V33 非 admin 提示「仅管理员可见」且直调 `/admin/kpi/governance-summary` 403（admin 200）；V16 无业务 API。
- F06 额外发现 `DEF-NAVF06-01..04`（已授叶仍 403）与 `OBS-NAVF06-05`（API 层未授权读 200）、`OBS-06/07` 属 F06 阻断/待裁定面，**不在 F03 38 行范围**，本包仅引用不展开。

### 10.2 12 行逐项回填（实际结果/缺陷或裁定/证据链接/结论）

统一结论口径（**不写通过/关闭**）：**「待业务裁定（F06 R1，DRIFT-Q4D02-02）；F06 矩阵已核」**。原 F03 实测读数、断言结果与截图全部保留，仅在 12 行追加 F06 回填读数/裁定/证据链接。

| 场景 | 视口 | F06 结论（逐项引用） | 与 F03 原实测对照 | 回填结论 |
|---|---|---|---|---|
| **V15** `/research` | 1440×900 | 存量隐藏（仅存量隐藏 11 码之一，`DRIFT-Q4D02-02`）；9 身份导航均 ✗（含 hidden_grant 直授）；深链 `/research` 渲染无高亮、none 空态；API `/datasources:200`、`/models:200` | 一致：F03 admin/biz/tech/noauth 导航叶均 0；应用目录入口 0；直达落 `center.qa` 外壳并渲染；未发现矛盾 | 待业务裁定（F06 R1，DRIFT-Q4D02-02）；F06 矩阵已核 |
| **V15** `/research` | 1920×1080 | 存量隐藏（仅存量隐藏 11 码之一，`DRIFT-Q4D02-02`）；9 身份导航均 ✗（含 hidden_grant 直授）；深链 `/research` 渲染无高亮、none 空态；API `/datasources:200`、`/models:200` | 一致：F03 admin/biz/tech/noauth 导航叶均 0；应用目录入口 0；直达落 `center.qa` 外壳并渲染；未发现矛盾 | 待业务裁定（F06 R1，DRIFT-Q4D02-02）；F06 矩阵已核 |
| **V16** `/research/compare` | 1440×900 | 存量隐藏；9 身份导航均 ✗；深链 `/research/compare` 渲染无高亮、none 空态；无业务 API | 一致：F03 导航 0/目录 0；无 ids 空态「暂无可对比的报告」；补充条件 `?ids=1,2` 触发 HTTP 422 ×8 属 F03 额外条件读数（F06 未涉） | 待业务裁定（F06 R1，DRIFT-Q4D02-02）；F06 矩阵已核（替代断言待签认） |
| **V16** `/research/compare` | 1920×1080 | 存量隐藏；9 身份导航均 ✗；深链 `/research/compare` 渲染无高亮、none 空态；无业务 API | 一致：F03 导航 0/目录 0；无 ids 空态「暂无可对比的报告」；补充条件 `?ids=1,2` 触发 HTTP 422 ×8 属 F03 额外条件读数（F06 未涉） | 待业务裁定（F06 R1，DRIFT-Q4D02-02）；F06 矩阵已核（替代断言待签认） |
| **V33** `/kpi-governance` | 1440×900 | 存量隐藏 + 管理面 admin-only；9 身份导航均 ✗；admin `/admin/kpi/governance-summary:200`、非 admin 直调 **403**；biz/tech 提示「仅管理员可见」，none 空态 | 一致：F03 admin 看板 stats/gate 可读；biz/tech 直达均为「仅管理员可见」；导航 0/目录 0 | 待业务裁定（F06 R1，DRIFT-Q4D02-02）；F06 矩阵已核（替代断言待签认） |
| **V33** `/kpi-governance` | 1920×1080 | 存量隐藏 + 管理面 admin-only；9 身份导航均 ✗；admin `/admin/kpi/governance-summary:200`、非 admin 直调 **403**；biz/tech 提示「仅管理员可见」，none 空态 | 一致：F03 admin 看板 stats/gate 可读；biz/tech 直达均为「仅管理员可见」；导航 0/目录 0 | 待业务裁定（F06 R1，DRIFT-Q4D02-02）；F06 矩阵已核（替代断言待签认） |
| **V44** `/data-quality/rule-params` | 1440×900 | 存量隐藏；9 身份导航均 ✗；深链渲染无高亮、none 空态；`/dq-rule-params/rules:200`（含无授权身份 → 见 F06 OBS-05 引用） | 一致：F03 导航 0/目录 0；编辑弹窗子流程/返回保留读数不变 | 待业务裁定（F06 R1，DRIFT-Q4D02-02）；F06 矩阵已核（替代断言待签认） |
| **V44** `/data-quality/rule-params` | 1920×1080 | 存量隐藏；9 身份导航均 ✗；深链渲染无高亮、none 空态；`/dq-rule-params/rules:200`（含无授权身份 → 见 F06 OBS-05 引用） | 一致：F03 导航 0/目录 0；编辑弹窗子流程/返回保留读数不变 | 待业务裁定（F06 R1，DRIFT-Q4D02-02）；F06 矩阵已核（替代断言待签认） |
| **V45** `/data-quality/generate` | 1440×900 | 存量隐藏；9 身份导航均 ✗；深链重定向 `/data-quality?tab=generate` 渲染无高亮、none 重定向空态；`/ontology/classes:200` | 一致：F03 观察重定向至 `?tab=generate`、向导步骤 1→2（确认落库前停止） | 待业务裁定（F06 R1，DRIFT-Q4D02-02）；F06 矩阵已核（替代断言待签认） |
| **V45** `/data-quality/generate` | 1920×1080 | 存量隐藏；9 身份导航均 ✗；深链重定向 `/data-quality?tab=generate` 渲染无高亮、none 重定向空态；`/ontology/classes:200` | 一致：F03 观察重定向至 `?tab=generate`、向导步骤 1→2（确认落库前停止） | 待业务裁定（F06 R1，DRIFT-Q4D02-02）；F06 矩阵已核（替代断言待签认） |
| **V46** `/data-quality/reports` | 1440×900 | 存量隐藏；9 身份导航均 ✗；深链重定向 `/data-quality?tab=reports` 渲染无高亮、none 重定向空态；`/data-quality/reports:200`（含无授权身份 → F06 OBS-05 引用） | 一致：F03 观察重定向至 `?tab=reports`、空态「暂无报告」、新建页子流程 | 待业务裁定（F06 R1，DRIFT-Q4D02-02）；F06 矩阵已核（替代断言待签认） |
| **V46** `/data-quality/reports` | 1920×1080 | 存量隐藏；9 身份导航均 ✗；深链重定向 `/data-quality?tab=reports` 渲染无高亮、none 重定向空态；`/data-quality/reports:200`（含无授权身份 → F06 OBS-05 引用） | 一致：F03 观察重定向至 `?tab=reports`、空态「暂无报告」、新建页子流程 | 待业务裁定（F06 R1，DRIFT-Q4D02-02）；F06 矩阵已核（替代断言待签认） |

> 12 行逐行更新已写入 `docs/nav/evidence/NAV-F03/F03交互38项.filled.csv` 的「实际结果/缺陷或裁定/证据链接/结论」四列（保留原实测读数与截图链接，追加 `NAV-F06.md`、`f03-permission-matrix.csv`、`hidden-diff.csv`、`nav-visibility-matrix.csv` 等证据）。

### 10.3 最终统计（回填后）

| 结论 | 行数 | 场景/视口 |
|---|---:|---|
| **通过** | **26** | V11–V14、V30、V35、V37–V43 × 1440×900/1920×1080（可见项，交互断言 408/408 通过；其中 13 场景在 F05 批次 1 范围，待 F07 重跑） |
| **待业务裁定（F06 R1，DRIFT-Q4D02-02）；F06 矩阵已核** | **12** | V15/V16/V33/V44/V45/V46 × 两视口（存量隐藏；**未关闭**；其中 10 行替代断言待签认） |
| 失败 | 0 | 无产品缺陷 |
| 阻塞 | 0 | 无环境阻塞 |
| 合计 | **38** | 19 场景 × 2 视口无重漏 |

**口径**：F06 矩阵已交付；F03 剩余未决 = **F06 R1 业务裁定（DRIFT-Q4D02-02）**（选项 A 按存量口径豁免 / 选项 B 对齐设计 seed）+ 10 行替代断言待签认。业务裁定落地后按 F06 矩阵复测并回填；在此之前 12 行不关闭、不写通过。

### 10.4 与 F03 原实测一致性核对结论

- **无矛盾**。6 场景导航不可见、应用目录入口 0、直达渲染/重定向、V33 非 admin 提示与 403 方向、V45/V46 重定向目标均与 F06 矩阵一致。
- 差异仅属**测试条件/合成身份授权集合**不同，不影响结论：① F03 的合成业务/技术身份直授集合（6/12 叶）与 F06 的 biz/tech（4/7 叶）不同，但目标隐藏码可见性均为 0；② F03 额外测试了 V16 `?ids=1,2` 不存在会话（HTTP 422 ×8），F06 未覆盖该条件；③ F03 观察到隐藏直达落 `center.qa` 外壳，F06 记录为「深链渲染无高亮」，二者不冲突。
- 基线说明：F03 改前基线（commit `7484ac38`，`run-results.json` + 38 截图 + 原 filled CSV）仍为 F05 批次 1 改前快照；本次 F06 回填只更新当前分支 CSV 的 12 行四列，不改 `run-results.json`/截图，也不改基线提交历史内容。
