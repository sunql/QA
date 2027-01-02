# NAV-F07 · 全站复测与候选冻结（Harness V1.3）

> 状态：**复测完成 — 技术复测面通过；冻结前置未齐 → 交 NO-GO 清单（不推荐立即无条件冻结，不代签）**
> 责任：**D 主**（四线配合）｜ 日期：**2027-01-02** ｜ 分支：`nav/nav-f07`（Draft PR **#414**）
> 任务书：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/任务/NAV-F07_全站复测与候选冻结.md`
> 候选（**产品 SHA**）：**`17854a48`**（`17854a482c7095234fed8bcea2365414029316a5`，Merge PR #410）
> 证据提交（**doc SHA**）：本文件所在 `nav/nav-f07` 最终提交（PR #414 head；执行期骨架 HEAD `0875cfd9`，产品树未改；`git diff 17854a48..HEAD` 仅 `docs/nav/evidence/NAV-F07*`）
> 边界：只写证据/脚本，**不改产品代码**；不写 5433/生产；不合并 PR、不推 main、不强推；不改他人 worktree/证据；不代签。

---

## 1. 结论摘要

| 项 | 结果 |
|---|---|
| **185 组合无重漏** | **76 场景 × 185 组合**（1440/1920 各 76；1280/1024/390 各 11）→ 全部有候选实测截图（186 张含 V31 菜单）与逐行读数，**无重无漏** |
| **统计（不双计）** | **实测-通过 160 ｜ 复用-通过 5 ｜ 待核 20 ｜ 失败 0 ｜ 批准例外 2 项（不计行）** |
| 待核 20 行构成 | F06 R1 待业务裁定 12 行（V15/V16/V33/V44/V45/V46 ×2）；F06 R2 反向可见 2 行（V09 ×2）；D09 canvas/分栏口径 6 行（V36/V47/V74 ×2） |
| 复用 5 行构成 | V71 `/chat` ×5 视口：答案+引用交互复用 C05 原证据（已附依赖差异/原图/复用理由）；候选页面渲染/导航/无横滚新测截图附后 |
| **强制重测** | **V07 五档 PASS**（390 修复：页面 390/390、表内 342/1220 可滚至末列；五档 assertionsOk=true）；**F03 38 行**：原 spec 重跑 36/38（24 pass + 12 pending_f06）+ V30 2 行旧断言漂移由 D 补测通过 → **26 通过 / 12 待业务裁定 R1**；**F05 31 路由** 73 断言 0 失败（唯一 h1=20/600、inset=24、无页面横滚，6 原横滚页仅表内滚动 7/7 末列可达）；V31 列表与 390 移动菜单、`/procurement` 入口通过 |
| **D04 G1–G7** | G2/G3 **闭合**；G1/G4 **部分闭合**；G5/G6 **未闭合**（引用 F06 不重复裁决）；G7 例外有授权但**缺期限 → 待核** |
| **候选登记** | 产品 `17854a48`；镜像 backend `045fd8d36c94` / frontend `bcd9cbed546a`；bundle `index-BZo-dRDY.js`；alembic **0235**（0 新迁移）；菜单 125/隐藏 22/角色 7/LLM 7；配置同 F05/F06 开关 |
| **CI/门禁观察** | main CI `53279910627`（head `17854a48`）**success 9/9**；必需 check `merge-gate / failure-set-diff`（`165021245192`）**success**「净新增 0 ⇒ 可合并」；gate runs `53286477480`/`53286272234` success；main 尖端后续仅 docs release `757c41a9`（产品树同 17854a48）。**B 线同 SHA 正式复核结论以其证据为准**，本包不代判 F01 |
| **冻结结论** | **NO-GO（暂不推荐无条件冻结）**：技术面 185 组合 0 失败；但 F06 R1–R4 待业务裁定、DEF-NAVF06-01..04 未修、OBS-05 未裁、canvas 口径待 D09、批准例外缺期限、F01 B 同 SHA 复核待出 → 详见 §8 NO-GO 清单 |

---

## 2. 候选登记（`docs/nav/evidence/NAV-F07/00_candidate_registration.json`）

| 项 | 值 |
|---|---|
| 产品候选 SHA | **`17854a482c7095234fed8bcea2365414029316a5`**（PR #410 合并提交）；main 后续 `757c41a9` 为 docs-only release（仅 runbook.md/summary.md 2 文件，产品树相同） |
| 证据 doc SHA | `nav/nav-f07` 最终提交（PR #414 Draft）；执行期骨架 `0875cfd9`；产品树与 17854a48 一致（`git diff --name-status 17854a48..骨架` = 仅 `docs/nav/evidence/NAV-F07.md` 新增） |
| 后端镜像 | `qa-system-backend:17854a48`，Image ID `sha256:045fd8d36c9439e4882d096eca779692d97e9efbf2c79402d4280efc2a0703f4`（短 `045fd8d36c94`）— D `docker image inspect` 实测 |
| 前端镜像 | `qa-system-frontend:17854a48`，Image ID `sha256:bcd9cbed546a096729b2224104b1117e6505bbf180bd6c0f476ed300b62604d1`（短 `bcd9cbed546a`）— D 实测 |
| 前端 bundle | `index-BZo-dRDY.js`（另 `index-DTTlEeDi.css`）— D `docker run ... ls /usr/share/nginx/html/assets` 实测，与主控登记一致 |
| 迁移 | 隔离库 `alembic 0235`；候选相对 96dbb8e6 **无新迁移**（后端零改动） |
| 菜单快照（隔离库克隆 5433 存量） | `menu_config=125`、`visible=false=22`、`roles=7`、`organizations=7`、`users=28`（24 克隆 + 4 合成）、`llm_config=7`（活跃 4：deepseek-chat / Qwen3.8-27B-4bit / MiniMax-M3 / Qwen4-35B-A3B-4bit） |
| 导航 API（真实登录） | admin：7 中心 / 51 唯一叶入口（50 叶 + home）；biz：2 中心 / 5 叶；tech：2 中心 / 12 叶；none：0 中心 / 0 叶（均 HTTP 200） |
| 配置/开关 | `ENABLE_NAV_CENTERS=true` 等 F05/F06 同款开关全开；`AUTH_MODE=real`；`RATE_LIMIT_ENABLED=false`；向量同步三开关 false（详见 registration JSON） |
| 用例版本（git blob@17854a48） | `nav-f03-interaction.spec.ts` `37def716…`、config `4d100477…`、`support/navF03.ts` `8f69f9fc…`、`support/navF03Handlers.ts` `1afa7ffd…`、`nav-ui-real.spec.ts` `79b21d80…`、`nav-centers.spec.ts` `4309664f…`、`navF05PageTemplateGuard.test.ts` `c6c840c8…`、`NAV-F02/measure_navf02.mjs` `ca0c1c36…`、`coverage.json` `430932d7…` |
| CI 观察 | 首次观察：run `53279910627` `status=in_progress`（head `17854a48`，event push/main，attempt 1）；终态（主控补给 + D 复核 `gh run view` / `gh api check-runs/165021245192`）：**completed/success**，9/9 job success（Frontend typecheck+coverage + Backend unit/integration shard 0–3；无 skip/cancel）；必需 check `merge-gate / failure-set-diff`（check `165021245192`，落 `17854a48`）**success**，title「净新增 0 ⇒ 可合并」，基线 `53272870816` 失败 0 / PR `53279910627` 失败 0 / 净新增 0 / 净丢失 0；gate runs `53286477480`、`53286272234` success。**B 线同 SHA 正式 F01 复核以其证据为准。** |

---

## 3. 隔离环境、方法与清理

- **代码**：worktree `.worktrees/nav-f07`（产品树 `17854a48`，`git HEAD 0875cfd9` 仅加证据骨架）；未改产品。
- **专用库**：5434 `qa_metadata_test_navf07`（`CREATE DATABASE ... TEMPLATE qa_metadata_test_q4d04`，0235）。**未写 5433**。
- **后端**：`127.0.0.1:8076`（uvicorn，本 worktree 代码）；**前端**：`127.0.0.1:5226`（vite，`VITE_API_BASE_URL=http://127.0.0.1:8076/api/v1`）。
- **合成身份**（仅专用库；口令临时文件/环境变量，不落仓库/证据/日志）：`navf07_admin`（admin）、`navf07_biz`（user + 6 叶：与 F03 同口径）、`navf07_tech`（user + 12 叶）、`navf07_none`（user 0 授权）。
- **真实浏览器**：Playwright Chromium，浅色中文 1440/1920/1280/1024/390（390 移动上下文 isMobile+hasTouch）；禁 mock / 禁改 DOM / 真实登录。
- **旧壳实测**：另起 `8077/5227`（`ENABLE_NAV_CENTERS=false`，同库同代码）实测旧壳回退后停止。
- **用毕清理**：已停止 8076/5226（及 8077/5227）全部进程；已 `DROP DATABASE qa_metadata_test_navf07 WITH (FORCE)`；已删 `/tmp/navf07_*` 临时口令/脚本/日志；未触碰 5433/生产、未改他人 worktree/证据。

### 3.1 任务书验证命令与退出码

| 命令 | 退出码 | 实际 / 证据 |
|---|---:|---|
| `git rev-parse HEAD` | 0 | 执行期分支 HEAD `0875cfd917208e942e2e7014e07f3a59cd2453da`（骨架；产品候选 `17854a48`）→ `git_head.txt` |
| `(cd frontend && npx playwright test -c e2e/nav-centers.playwright.config.ts --reporter=list)` | **0** | **15 passed (19.4s)**（含七中心三栏/五档/双层视角/旧壳 404 回退/错误态等；浏览器层 mock 属既有命令）→ `nav-centers.log` / `nav-centers.exit` |
| `(cd frontend && npm run build)` | **0** | `✓ built in 4.94s`（仅既有 chunk 体积提示）→ `build.log` / `build.exit` |
| `git diff --check` | **0** | 无空白错误 → `git_diff_check.txt` / `.exit` |

---

## 4. 三键关联：76 场景 × 185 组合（`F07候选185行.filled.csv`）

- 台账副本：`docs/nav/evidence/NAV-F07/F07候选185行.filled.csv`（185 行、12 列，表头同 `docs/1230` 模板；**未覆盖原件**）。
- 逐行关联：场景 × 视口 × 历史版本（历史结果/历史图保留）→ 变化范围 → 候选 SHA `17854a48` → 候选实测读数/复用依据 → 证据（新截图 + 读数 JSON + 强制项专项证据）→ 缺陷或例外 → 复核人（D 线）→ 结论。
- 截图：`docs/nav/ui/shots/nav-f07/` **186 张**（185 组合各 1 张全屏 PNG + `V31_390x844_menu.png`；26 MB；**未覆盖旧图**）。

### 4.1 统计（禁止双计）

| 结论 | 行数 | 说明 |
|---|---:|---|
| **实测-通过** | **160** | 候选真实浏览器逐行实测（页面渲染/URL/导航叶/可见 h1/inset/横滚/状态交互 + 强制专项） |
| **复用-通过** | **5** | V71 `/chat` 5 视口：答案+引用交互复用 C05 原证据（原图 `q4-c05/V71_answer_citations_<vp>.png`；依赖差异：ChatPage/聊天组件相对 C05 后未改，仅共享外壳 F05/#411 变更；复用理由：交互逻辑未变）；候选页面渲染/导航/无横滚新测截图附后 |
| **待核** | **20** | ① F06 R1 待业务裁定（DRIFT-Q4D02-02）12 行：V15/V16/V33/V44/V45/V46 ×2（页面渲染导航实测通过但不关闭）；② F06 R2 反向可见口径 2 行：V09 ×2；③ D09 canvas/分栏口径 6 行：V36/V47/V74 ×2（V74 另复现 StrictMode 网络异常 toast，既有 C04 C3） |
| **失败** | **0** | 185 组合全部通过候选页面渲染/导航/无横滚实测（center-empty 仅 none 身份预期；V08/V10 outOfScope 预期；V74 toast 为既有观察） |
| **批准例外** | **2 项（不计行）** | D5（V31 分组首排 274px 暂保持，用户 2026-12-30）；DEV-17（英文态叶标签/数据域名保留中文，用户 2026-12-29/30）— **缺期限/复测条件，已列冻结前置待核**（G7） |

| 视口 | 实测-通过 | 复用-通过 | 待核 | 失败 |
|---|---:|---:|---:|---:|
| 1440×900 | 65 | 1 | 10 | 0 |
| 1920×1080 | 65 | 1 | 10 | 0 |
| 1280×800 | 10 | 1 | 0 | 0 |
| 1024×768 | 10 | 1 | 0 | 0 |
| 390×844 | 10 | 1 | 0 | 0 |
| **合计** | **160** | **5** | **20** | **0** |

- 无重漏核对：CSV 唯一键（场景×视口）= 185；场景集合 = coverage.json 76 场景；视口分布 = 1440/1920×76 + 1280/1024/390×11；每条均有新截图与 `fullsite_measure.json` 读数。
- 共享外壳影响面：`#411` 改 `CenterSecondaryNav.tsx`/`centerNavigationAdapter.ts`/`centerRouteMatcher.ts`（应用中心入口/侧栏固定入口），F05 改 31 路由模板 → 影响全部页面外壳/导航 → 本次对 185 组合全部重新实测页面渲染/导航/截图（未默认「未变」）。
- 185 组合候选实测总体：**无页面横滚**（1440/1920/1280/1024/390 全部 `scrollWidth==clientWidth`）；`consoleErrors` 为空（无 pageerror 记录）；`centerEmpty` 仅 none 身份（身份回归另列，185 行用 admin）；`outOfScope` 仅 V08/V10（隐藏采购遮罩预期）；`V72` 授权弹窗可打开；`V73` 落地 `/business-objects/QUOT`；`V75` 落地 `/preview?documentKey=DOC-WIKI-3E0C1374E234`（h1=1 渲染）；`V76` 设计器打开=true。

---

## 5. 强制重测与专项结果

### 5.1 V07 五档（F02 修复复测；G2 闭合）

证据：`NAV-F07/v07_recheck/baseline_after_17854a48.json`、`summary.json`、`after/*.png`、`measure.log`（D 在 17854a48 运行 F02 `measure_navf02.mjs baseline`，phase=after，真实浏览器）。

| 视口 | 工作区 scroll/client | ChaseDraft content client/scroll，overflow-x | maxScrollLeft；末列可达 | 详情弹层（modalContent / modalBody / ChaseLine） | 断言 |
|---|---|---|---|---|---:|
| 1440×900 | 1116/1116 | 1068/1220，auto | 152；表头「操作」+末列可达 | 900/900；852/852；852/890 auto | ok |
| 1920×1080 | 1596/1596 | 1548/1548，auto | 0；末列可达 | 900/900；852/852；852/890 auto | ok |
| 1280×800 | 956/956 | 908/1220，auto | 312；末列可达 | 900/900；852/852；852/890 auto | ok |
| 1024×768 | 936/936 | 888/1220，auto | 332；末列可达 | 900/900；852/852；852/890 auto | ok |
| **390×844** | **390/390** | **342/1220，auto** | **878；表头「操作」+末列可达** | **374/374；326/326；326/890 auto** | ok |

- 390 菜单开/关：`toggled=true`（open 时 mobileNavOpen=true → closed 时 false），`openAssertion.ok=true` / `closedAssertion.ok=true`；截图 `after/V07_procurement_chase_390x844_menu_open/closed_after_17854a48.png`。
- 五档 `assertions.ok=true`，`failures=[]`；请求仅 `POST /auth/login`（无催货写接口调用）；**历史失败行（V07 390：823/390）已修复**。

### 5.2 F03 38 行交互重跑（17854a48）

- 命令：`npx playwright test -c e2e/nav-f03-interaction.playwright.config.ts --workers=1 --reporter=list`；证据目录 `F07/f03_rerun/`（`run.log`、`exit-code.txt`、`run-results.json`、`shots/` 38 张）。
- **原始结果**：`36 passed / 2 failed`（退出码 **1**）；`run-results.json` 状态：**pass 24 / pending_f06 12 / fail 2**。
- **2 行失败均为 V30（1440/1920）同一旧断言**：「业务/技术字段分离（技术视角 h2=数据域）」——F05 已将 `/data-domains` 技术标题改为 PageHeader **h1「数据域」**，旧 spec 仍读 `h2` ⇒ 断言漂移，**不是产品缺陷**。
- **D 补充复测**（`v30_supplement.json`，真实浏览器）：
  - business：h1=「业务域管理」20px/600 inPH + Alert「业务域决定业务对象的主域与授权范围…」；
  - technical：h1=「数据域」20px/600 inPH、无提示；
  - 其余 V30 交互断言（筛选/编辑弹窗/关闭返回保留）在原重跑中均通过。
- **F03 最终口径（与 D 审计映射一致）**：**26 通过 / 12 待业务裁定（F06 R1，DRIFT-Q4D02-02；不关闭）**——24 pass + V30 2 行补充确认通过 = 26；pending 12 = V15/V16/V33/V44/V45/V46 ×2。
- 建议（非阻断）：F03 spec 的 V30 技术标题断言应改为读取 PageHeader h1（或兼容 h1/h2），留待 F03/F07 后续用例维护；本包不改测试资产/产品。

### 5.3 F05 31 路由模板复测（含 6 原横滚页）

证据：`F07/f05_layout_recheck.json`、`F05_recheck` 前置独立复测（已合入 main：`docs/nav/evidence/NAV-F03/F05_recheck.md`）、`F07/f05_layout_recheck.log`。

- **31 条 F05 路由 × 1440/1920 + `/business-objects`、`/applications` 回归 = 66 项布局检查 + 7 项表内横滚检查 = 73 断言，0 失败**：
  - 唯一可见 h1=1（30 页 20px/600 inPH；`/home` 自有 h1 20px/600 非 PageHeader 且 pageHeaderCount=0）；`effectiveInset=24`；页面无横滚（1116/1116、1596/1596）；
  - V31 `/business-objects` 无回归（h1 业务对象管理 20/600 inPH、inset 24、无横滚，列表/新建/筛选保留）；`/applications` h1 应用目录 20/600 inPH、24、无横滚。
- **6 原横滚页 + V32@1920 表内滚动 7/7**（与 C `03_c_table_scroll.json` 逐值一致）：

| 键 | 页面 scroll/client | 表内容 client/scroll | overflow-x | maxScroll | 末列表头/可达 |
|---|---|---|---|---:|---|
| `/agents@1440` | 1116/1116 | 1068/1320 | auto | 252 | 操作 / true |
| `/features@1440` | 1116/1116 | 1068/1300 | auto | 232 | 操作 / true |
| `/kpi-catalog@1440` | 1116/1116 | 1068/1780 | auto | 712 | 操作 / true |
| `/kpi-catalog@1920` | 1596/1596 | 1548/1780 | auto | 232 | 操作 / true |
| `/data-quality@1440` | 1116/1116 | 1068/1400 | auto | 332 | 操作 / true |
| `/data-quality/rule-params@1440` | 1116/1116 | 1068/1680 | auto | 612 | 操作 / true |
| `/data-quality/reports@1440` | 1116/1116 | 1068/1360 | auto | 292 | 操作 / true |

### 5.4 V31 / 移动菜单 / 采购入口 / 状态行（V69–V76）

| 项 | 候选实测 |
|---|---|
| V31 `/business-objects` 列表与 390 移动菜单 | 5 视口全实测（见 CSV）；390：页面 390/390 无横滚；移动菜单开=true→关=false（`V31_390x844_menu.png`）；h1=业务对象管理 20/600；列表/新建/筛选保留 |
| 采购入口 `/procurement`（V70） | 5 视口实测：重定向落地 `/procurement/copilot`、h1=1、无横滚（1440 `1116/1116`，390 `390/390`） |
| V69 `/applications` | 5 视口实测：h1=应用目录 20/600 inPH、无横滚、无 5xx |
| V71 `/chat`（答案+引用） | 页面渲染实测 h1=1/inset24/无横滚；答案+引用交互**复用** C05 原证据（依赖差异/原图/理由见 §4） |
| V72 `/admin/roles` 授权弹窗 | 1440/1920：`modalOpen=true`（弹窗可见；隐藏 20 项提示保留） |
| V73 对象详情 | 1440/1920：落地 `/business-objects/QUOT`，h1=「报价」20/600 inPH，无横滚 |
| V74 草稿页签 | 1440/1920：`/ontology?tab=drafts` 渲染；h1=0（canvas 口径待 D09）；**toast「网络异常，请稍后重试」复现**（既有 StrictMode 观察 C04 C3）；无横滚 |
| V75 文档预览 | 1440/1920：`/preview?documentKey=DOC-WIKI-3E0C1374E234`（真实文档），h1=1 渲染，无横滚 |
| V76 设计器打开态 | 1440/1920：`/admin/ai-applications` → 点击进入设计器 → `[data-testid="ai-app-designer"]` 可见（designerOpen=true），无横滚 |

### 5.5 旧壳 / 新壳 / 真实身份回归

- **新壳（ENABLE_NAV_CENTERS=true）**：185 组合 + 专项全部在七中心壳实测（7 中心、50 唯一叶+home、3 投影；侧栏固定入口/#411 生效），无旧壳泄漏。
- **旧壳实测**（另起 8077/5227，`ENABLE_NAV_CENTERS=false`，同库同代码）：`GET /menu-config/navigation` → **404** `{detail:{code:"NAV_CENTERS_DISABLED",message:"新导航未启用"}}`；页面 `/business-objects` 渲染 LegacyShell（`center-workspace=0`、`center-rail=0`；旧菜单「AI 智能体 / 企业 Wiki / 采购协同 / 本体配置 / 业务指标 …」可见、h1「业务对象管理」、页面正常）→ 证据 `old_shell_check.json`。`nav-centers.spec.ts` 15 passed 亦含 404 旧壳回退断言。
- **真实身份 UI 冒烟**（`f05_layout_recheck.json#identity`）：

| 身份 | 导航 API | UI 冒烟结果 |
|---|---|---|
| `navf07_admin`（admin） | 200；7 中心 / 51 叶 | `/home` h1=问候 20/600；`/business-objects` h1=业务对象管理 20/600；无横滚 |
| `navf07_biz`（业务 6 叶） | 200；2 中心 / 5 叶 | `/data-domains` h1=业务域管理 + 业务提示；`/business-objects` 业务只读提示；`/kpi-governance` 直达提示「仅管理员可见」且无导航入口（存量隐藏/F06 R1 口径） |
| `navf07_tech`（技术 12 叶） | 200；2 中心 / 12 叶 | `/local-import` h1=本地数据初始化；`/data-quality` h1=数据质量管理；`/semantic-release` h1=语义发布管理 + 只读提示（**F06 DEF-NAVF06-03：已授叶 API 403 仍属 F06 阻断项，本包只记录**） |
| `navf07_none`（0 授权） | 200；0 中心 / 0 叶 | `/home` 与 `/data-domains` 均 `center-empty`「暂无授权菜单」（无导航、无越权高亮）；另观察到「仅 admin 可访问审计 API ×2」提示（既有/F06 OBS 引用） |

---

## 6. D04 G1–G7 汇总（`docs/nav/evidence/NAV-F07/g1_g7_summary.json`）

| 组 | 事项 | 状态 | 候选实测 / 说明 |
|---|---|---|---|
| **G1** | 待验 19 场景 38 行交互检查点 | **部分闭合** | F03 重跑：原 spec 36/38（24 pass + 12 pending_f06）+ V30 2 行旧断言漂移由 D 补测 → **26 通过 / 12 待业务裁定（F06 R1）**；12 行不关闭 |
| **G2** | V07 390 横向溢出（历史失败 1 行） | **闭合** | F02 修复；F07 五档复测 assertionsOk=true；390 页面 390/390、表内 342/1220 auto、maxScroll 878、末列可达；弹层无横溢；菜单开/关通过 |
| **G3** | 既有横向溢出（V11/V32/V40/V43/V44/V46 及 V32 1920） | **闭合** | F05 6 页改表内 `scroll.x`；F07 表内 7/7 可滚至末列「操作」，页面无横滚；V32@1920 1596/1596 |
| **G4** | 模板对齐（无 PageHeader/双留白） | **部分闭合** | F05 31 路由 73 断言 0 失败（h1=1 20/600、inset24、无横滚）；`/home` 保留自有 h1 与指标卡；**canvas `/ontology`（V36/V74）、`/lineage`（V47）与 V16 空态待 D09/F06 → 8 行待核** |
| **G5** | 存量隐藏口径差（DRIFT-Q4D02-02） | **未闭合** | F06 矩阵已交付（7/17/6/1/11）；F03/F07 12 行（V15/V16/V33/V44/V45/V46）保持「待业务裁定 R1」；V09 反向可见待 R2 |
| **G6** | 既有权限/观察项 | **未闭合（引用 F06，不重复裁决）** | StrictMode toast 在 V74 1440/1920 复现（C04 C3/D04-C6 既有观察）；**分页白名单欠账 5 页仍硬编码 `pagination={{ pageSize }}`**（V63 AdminOrganizations、V64 AdminUsers、V56 AdminTools、V54 ModelConfig、V55 EmbeddingProviders，代码核验仍为 1 处/页）；F06 DEF-NAVF06-01..04 与 OBS-NAVF06-05 仍待业务/安全裁定，未修 |
| **G7** | 批准例外 2 项 | **待核（授权有、期限缺）** | D5：C01-g 分组首排 274px 暂保持（用户 2026-12-30）；DEV-17：英文态叶标签/数据域名保留中文（用户 2026-12-29/30）。均未写明到期/复测条件 → 按 F07 口径列入冻结前置待核（不重开整改） |

---

## 7. 新增路由表（`docs/nav/evidence/NAV-F07/new_routes.csv`）

- 候选 `App.tsx` 相对 `96dbb8e6` **零改动**（无新增路由）；相对更早基线 `b63c7a93` 的新增静态根路由仍为历史已列 2 条（F04 §4.1 已核）：
  - `/applications`（V69 应用目录，#411 入口联动）— 5 视口实测通过；
  - `/procurement`（V70 采购工作区入口，重定向 `/procurement/copilot`）— 5 视口实测通过。
- 已有动态路由 6 条另表登记（非新增）：`/business-objects/:code`（V73 实测 `/business-objects/QUOT`）、`/research/:id`、`/research/:id/report`、`/data-quality/reports/:id`、`/data-quality/reports/share/:token`、`/documents/workbook-review/:catalogId`（F05 批次 2 已整改并复测 `/303`）。

---

## 8. 冻结结论与 NO-GO 清单（不代签）

**结论：技术复测面 PASS（76 场景/185 组合无重漏、0 失败、160 实测/5 复用/20 待核），但按总控「阻断清零 + 例外有授权和期限」门槛未满足 → 当前为 NO-GO（不推荐立即无条件冻结），交下列清单待关闭后可推荐冻结。**

| # | NO-GO / 前置项 | 现状 / 证据 | 责任/关闭条件 |
|---|---|---|---|
| N1 | **F06 R1** 存量隐藏口径差 `DRIFT-Q4D02-02`（11 码） | 12 行（V15/V16/V33/V44/V45/V46）保持待业务裁定；F06 矩阵已核 | 业务负责人（D09）裁定选项 A（按存量口径豁免）或 B（对齐设计 seed）；裁定后按 F06 矩阵复测并回填，12 行方可关闭 |
| N2 | **F06 R2** V09 反向可见口径 | V09 2 行待核（页面/导航实测通过，但设计 hidden/存量 visible 未裁） | 业务负责人（D09）裁定 A/B；若 B 需另包修 DEF-04 |
| N3 | **F06 R3 / DEF-NAVF06-01..04**：已授叶仍 403（V03 po_design / V07 po_chase / V39 tech / V09 hidden_grant） | F06 记为阻断项；F07 身份冒烟亦见 tech `/semantic-release` 只读/403 观察；未修改 | 业务裁定二选一（有效叶放行只读 API 或明确 admin-only 且禁授非 admin）+ 另包最小修复后同 SHA 复测 |
| N4 | **F06 R4 / OBS-NAVF06-05**：API 层未按菜单授权校验（未授权/零授权读接口 200） | F06 已测（`/data-domains`、`/kpi-catalog`、`/data-quality/rules` 等对 none 200）；本包只引用 | 业务/安全负责人裁定边界；若判缺陷另包加统一 `requireMenuLeaf` 依赖 + 同 SHA 复测 |
| N5 | **D09 canvas/分栏口径**：`/ontology`（V36/V74）、`/lineage`（V47）无 PageHeader/唯一 h1 | F04 仅缺证据项；F07 6 行待核；页面渲染/导航/无横滚实测通过；V74 StrictMode toast 复现（既有 C04 C3） | 主控/D09 明确沿用 canvas 例外登记或要求统一（若统一则另排 F05 后续批）；V74 toast 归因/接受 |
| N6 | **G7 批准例外缺期限**：D5 274px、DEV-17 英文保留中文 | 用户已授权决定，未写到期/复测条件；F07 已标待核（冻结前置） | 业务补范围/期限/复测条件声明（或主控确认长期豁免）；不重开整改 |
| N7 | **F01 同 SHA 正式复核** | D 已记录候选 CI 9/9 success + merge-gate check `165021245192` success；**B 线正式复核证据待出** | B 线在 `17854a48` 出 F01 复核结论（本包不代判） |
| N8 | （非阻断建议）F03 用例维护 | V30 旧 spec 断言 `tech h2=数据域` 与 F05 PageHeader h1 不一致 | F03/F07 后续维护适配 h1/h2；属测试资产漂移，非产品缺陷 |

> 若主控把 N1–N6 以「有权批准范围裁定」逐项签认（写清范围/依据/责任人/风险/到期/复测），且 B 线 F01 同 SHA 复核通过，则本候选的技术复测面已具备推荐冻结条件（185 组合 0 失败、强制项全过）。本包不代签。

---

## 9. 证据索引与退出码

目录：`docs/nav/evidence/NAV-F07/`；截图：`docs/nav/ui/shots/nav-f07/`（186 张）。

| 文件/目录 | 说明 |
|---|---|
| `../NAV-F07.md` | 本报告 |
| `00_candidate_registration.json` | 候选登记（SHA/镜像/bundle/DB/菜单/迁移/配置/角色/模型/用例 blob/CI 观察） |
| `F07候选185行.filled.csv` | **185 行填报副本**（不覆盖原件）；`rows_stats.json` 统计 |
| `fullsite_measure.json` / `.log` | 185 组合真实浏览器逐行读数（URL/h1/inset/scroll/导航叶/状态交互/截图路径） |
| `f03_rerun/` | F03 38 行在 17854a48 重跑：`run.log`、`exit-code.txt`（**1**；V30 2 行旧断言漂移说明见 §5.2）、`run-results.json`（24 pass / 12 pending_f06 / 2 fail）、`shots/` 38 张 |
| `v30_supplement.json` | V30 业务/技术视角补充复测（business h1 业务域管理+提示 / technical h1 数据域 无提示） |
| `v07_recheck/` | V07 五档复测：`baseline_after_17854a48.json`、`summary.json`、`measure.log`、`after/*.png`（含 390 菜单开/关图） |
| `f05_layout_recheck.json` / `.log` | F05 31 路由 + 回归 1440/1920、7 表内横滚、`/procurement`、身份冒烟（73 断言 0 失败、4 身份） |
| `old_shell_check.json` | 旧壳真实回退实测（enabled=false：nav API 404 + LegacyShell 渲染） |
| `new_routes.csv` | 新增路由另表（2 静态 ×5 视口 + 6 动态登记） |
| `g1_g7_summary.json` | D04 G1–G7 汇总 |
| `nav-centers.log` / `.exit`（0；15 passed）；`build.log` / `.exit`（0）；`git_diff_check.txt` / `.exit`（0）；`git_head.txt`、`execution_branch_head.txt` | 任务书验证命令原始输出与退出码 |
| `docs/nav/ui/shots/nav-f07/` | 185 组合新截图 + `V31_390x844_menu.png`（186 张，26 MB；未覆盖旧图） |

关键退出码：`nav-centers` **0**；`npm run build` **0**；`git diff --check` **0**；`V07 recheck` **0**（assertionsOk=true）；F03 rerun **1**（唯一原因：V30 2 行旧 spec 断言漂移，已补测并说明）；全站 185 实测脚本退出 **0**（185 键、0 失败）。

---

## 10. 剩余风险

1. **N1–N6 未闭前不可宣称冻结完成**：R1/R2 裁定前 12+2 行保持待核；DEF-01..04 与 OBS-05 未修；canvas 口径待 D09；例外缺期限。
2. **F03 重跑原始退出码为 1**：因 V30 旧 spec 断言读 `h2` 而 F05 改为 PageHeader `h1`；D 已在真实浏览器补测确认产品行为正确；但若外部按退出码硬判会误读，需结合 `v30_supplement.json` 与 §5.2 说明。
3. **V71 交互复用**：答案+引用交互未在候选重新调用真实模型（复用 C05 原证据）；如需新候选 LLM 答案证据需获准模型/问题环境另跑。
4. **V74 StrictMode toast**：候选 1440/1920 均复现「网络异常，请稍后重试」（既有 C04 C3 观察）；非本轮引入，按 G6 既有观察登记。
5. **暗色/英文/1024 全量**：F07 本轮 185 组合按浅色中文五档口径 + F05 前置独立复测已做 7 路由暗色/英文/1024；若要求全站 76×3 暗色/英文/1024 证据，需另行扩大（当前按任务书五档口径执行）。
6. **数据与环境**：隔离库由 `q4d04` 克隆（0235）；动态/隐藏页以库存数据为准（如 V75 用真实文档 `DOC-WIKI-3E0C1374E234`、V73 `/business-objects/QUOT`、V74 空/草稿态）；合成身份仅专用库，未登录存量用户。
7. **未做事项**：未改产品/测试资产；未合并 PR、未推 main、未强推；未写 5433/生产；未代签任何 F06 R1–R4 / D09 裁定。
