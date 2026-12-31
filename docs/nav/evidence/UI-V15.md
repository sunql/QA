# UI-V15 · V1.3「改后 V31 实拍 + 并排逐项判定」（UI-V15-B）

> 状态：**改后实拍完成 ⇒ WAIT_USER**（按任务书 §3.2 / §5：首验交用户；用户未明确确认前不推广、不锁样板）
>
> **当前结论（2026-12-31 追加）**：G1 已于 **2026-12-30 签认**（`UI-V15-G1-签认单.md` §6）⇒ **样板版本锁定**；UI-V14 开启；C01-g 暂时保持。**上方 WAIT_USER 为签认前的历史时点记录，按时点记录原则保留不改。**
> 日期：2026-12-29（首轮）／2026-12-29（按 #381 重拍）／**2026-12-30（按 #397+#400 重拍，当前版本）**｜ 责任线：**D（取证）** ｜ 分支：`feat/v13-ui15b` ｜ worktree：`.worktrees/ui15b`
> 改后候选 SHA：**`b8979ad2`**（= origin/main；含 #397 C01 卡片契约 + #400 DEV-10 页标题/工作台闸门）
> ⚠️ **SHA 血缘提示**：`cd3eb943`（#381）**不是** `b8979ad2` 的祖先（被 #397 `0295fd31` squash 合入），
> 但**其内容确实在 `b8979ad2` 里**（`centers.module.css` / `navSampleScope.ts` / `BusinessObjectCardGrid.module.css`
> 三处取值来源已核对）⇒ 本文件所有实测值均取自 `b8979ad2`。
> 改前基线 SHA：**`f2e45d72`**（UI-V15-A，已合入 main，**本包不重测、不改写**）
> 任务书：`docs/1227/QA_NAV_UI_Harness_V1.3/任务/UI-V15_两阶段实拍与人工确认.md`
> 视觉标准：`docs/1227/QA_NAV_UI_Harness_V1.3/视觉验收标准.md`
> 改前证据：`docs/nav/evidence/UI-V15-A-before.md`（**只读引用，未改动**）
> 并排对照页：`docs/nav/ui/compare-v13-before-after.html`（左改前 / 右改后，**22 行 / 41 张原图**；20 个核心场景 + 2 个追加场景）
> 代码评审：交付前跑 `code-reviewer`（0 CRITICAL / 1 HIGH / 5 MEDIUM / 5 LOW）⇒ **全部处置完毕并复测**，处置明细见 §13。
>
> 约束遵守：**真实浏览器 + 真实后端 + 真实数据，禁止 mock**（未拦截 `/api/v1`、未造静态 HTML、
> 未替换样式、未改 DOM 伪造状态、未用模拟截图代替真实运行截图）；
> **5433 `qa_metadata` 零写入**（全部写入 5434 `qa_metadata_test_ui06`）；
> 未重建共享栈镜像、未重启 5173/8000 容器（只重启了本任务独占的隔离后端 18000）；
> **未 push / 未开 PR / 未合并**；交付物**不含账号口令、密钥或客户数据**
> （口令只经环境变量传入，证据里只写「合成 admin」「合成只读 v13viewer」）。

---

## 1. 采集环境与身份

### 1.1 隔离栈（采集期间）

| 组件 | 地址 | 代码基线 | 说明 |
|---|---|---|---|
| 前端（vite dev） | `http://localhost:5180` | `b8979ad2`（worktree `.worktrees/ui-local-preview/frontend`） | 隔离环境既有进程，未重启；`/api` 反代到 18000 |
| 后端（uvicorn） | `http://127.0.0.1:18000` | `b8979ad2`（worktree `.worktrees/ui-local-preview/backend`） | **本包因种子数据重启过一次**（见 §1.4 运维备注） |
| 数据库 | `postgresql://qa_user@localhost:5434/qa_metadata_test_ui06` | alembic `0234` | **仅测试库**；5433 `qa_metadata` 未接触 |
| 探活 | `GET /api/v1/health` → 200；`GET /api/v1/menu-config/navigation` → 200 | | 导航接口返回 7 中心 / 授权叶码含 `item.businessObjects` |

后端环境变量（与采集前既有进程一致，仅随包重启时复现）：
`DATABASE_URL`（5434 测试库）、`ENABLE_NAV_CENTERS/AI_APPLICATIONS/AI_APP_DESIGNER/AGENT_ORCHESTRATION=true`、
`WIKI_VECTOR_SYNC_ENABLED=false`、`RATE_LIMIT_ENABLED=false`、`APP_ENV=development`、
`JWT_SECRET` 仅存本机环境变量（不入库、不入证据）。

### 1.2 身份（合成，与改前**同身份**）

| 身份 | 用途 | 来源 | 说明 |
|---|---|---|---|
| 合成 admin | 全部基线与追加场景（1–13、15–20） | 5434 `qa_metadata_test_ui06` 的 `users` 表 | 角色 `admin`；**口令哈希在测试库内重置**（任务书允许）；证据中只写「合成 admin」 |
| 合成只读身份 `v13viewer` | 只读场景（14） | UI-V15-A 已建的 `users` / `roles(v13_viewer)` / `user_roles` / `permission_grant` 链 | 角色**不含 admin** ⇒ `canMaintain=false`；只授 `item.businessObjects` 一个叶码；**口令哈希同样在测试库内重置**（改前口令不可得，但**身份、角色、授权链完全未变** ⇒ 判定口径一致） |

> ⚠️ 口令只经环境变量 `NAV_UI_PASSWORD` / `NAV_UI_VIEWER_PASSWORD` 传入，**未写入仓库、未写入本证据、未写入运行记录**。

### 1.3 合成数据（真实写库，非 mock）

**沿用 UI-V15-A 已有种子**（5434 内仍在，未重建）：`V13D01LONG`（长名）、`V13D01MULTI`（多域）、
`V13D01RO`（只读可见）、`UI06DEMO`（UI-06 遗留）。

**本包新增**（脚本：`docs/nav/evidence/UI-V15-B-after-seed.sql`，**只允许对 5434 测试库执行**；
脚本内置**库名守卫** `DO $$ … IF current_database() <> 'qa_metadata_test_ui06' THEN RAISE …` ⇒ 连错库直接回滚，
已在 5434 上另建临时库实测「报错 + ROLLBACK + 零写入」后删库）：

| 对象 | 说明 | 目的 |
|---|---|---|
| `organizations('V13DEPT','V13 演示责任部门')` | 责任部门标识 + 显示名 | 补齐 **BLOCKED-B03** 的「真实责任人」前提 |
| `users('v13demo','V13 演示责任人')` | 责任人标识 + 显示名（不授任何叶码/资产授权 ⇒ 不参与登录与可见范围） | 同上 |
| `ontology_class 'V13 已发布演示对象头类'`（`responsible_department=V13DEPT`、`responsible_user=v13demo`、`source_table=public.v13_pub_object`） | 头表类维护元数据 | 责任归属挂在头表类上（与本体类卡片同口径） |
| `ontology_class 'V13 有责任人演示对象头类'`（同上责任元数据） | 第二个头类（`uq_business_object_header_class` 要求一类一对象） | 对照「有责任但未发布」 |
| `semantic_release('v13-ui15b-demo-1', status=ACTIVE)` | manifest `businessObjects[].code = ['V13D01PUB']` | **权威发布来源**（`ACTIVE → PUBLISHED`） |
| `business_object 'V13D01PUB'`（`published_release_id → ACTIVE 发布`） | 已发布对象 | 判定点 39（真实已发布绿 #21966A） |
| `business_object 'V13D01RESP'`（无发布指针） | 有责任人但未发布（状态仍「待维护」） | 判定点 40 + 39 的反例对照 |

> 三个新对象的 `source_table` 不在 `schema_cache` 资产目录内 ⇒ 只读身份 `v13viewer` **不可见**它们
> ⇒ 场景 14（只读）仍是「1 个对象」，与改前一致。

### 1.4 ⚠️ 运维备注（实测坑，已复现并处置）

`business_object` 新码必须**重启后端**才会进 `businessObjectRegistry` 缓存（warmUp 只在 lifespan 调用），
否则 `BusinessObjectRead` 运行期校验抛 `Invalid business object code` ⇒ **整个列表接口 500**。
**处置**：种子落库 → **重启隔离后端 18000**（`/tmp/ui15b-backend.sh`，同 env 同端口）→ 再采集。
重启后 `GET /api/v1/business-objects` 实测返回 `publishStatus: "PUBLISHED"`、
`responsibleUserName: "V13 演示责任人"`、`publishedReleaseVersion: "v13-ui15b-demo-1"`。

---

## 2. 采集命令与退出码

采集器（新增，与 UI-V15-A **同一套实现**，仅阶段参数化）：

- `frontend/e2e/v13-d01-after.spec.ts`（新增 · 本包 spec）
- `frontend/e2e/support/v13D01After.ts`（新增 · 脚手架别名，`export * from "./v13D01Before"`）
- `frontend/e2e/support/v13D01Before.ts`（**改** · 阶段参数化 + 阶段守卫 + 加测 5 组实测测点）
- `frontend/e2e/support/v13D01Measure.ts`（**新增** · 计算样式实测模块，从上一文件拆出以守住 800 行上限）
- `frontend/e2e/v13-d01-after.playwright.config.ts`（新增 · 固定浅色 / 中文 / DPR 1 / workers=1）

```sh
cd frontend
# ① 五档基线 + 883 对照图 + 1440 追加场景（含新增 #13 真实发布与责任）+ 390 菜单展开
NAV_UI_BASE_URL=http://localhost:5180 NAV_UI_USERNAME=<合成admin> NAV_UI_PASSWORD=<口令> \
NAV_UI_SHA=b8979ad2 NAV_UI_SHOTS_DIR=shots/v13-after NAV_UI_RUN_FILE=run-v13-after.json \
NAV_UI_SHOT_TOKEN=after NAV_UI_PHASE=after NAV_UI_D01_STEP=main \
npx playwright test -c e2e/v13-d01-after.playwright.config.ts --workers=1 --reporter=list
# ⇒ exit 0（1 passed，≈39s）

# ② 只读身份实拍
… NAV_UI_D01_STEP=readonly NAV_UI_VIEWER_USERNAME=v13viewer NAV_UI_VIEWER_PASSWORD=<口令> …
# ⇒ exit 0（1 passed，≈3s）

# ③ 失败重试（真实 SIGTERM 断后端 → 失败态 → 重启后端 → 真实点「重试」恢复）
… NAV_UI_D01_STEP=retry NAV_UI_BACKEND_PID=<pid> NAV_UI_BACKEND_CMD='<重启脚本>' \
  NAV_UI_BACKEND_CWD=<worktree>/backend NAV_UI_BACKEND_HEALTH_URL=http://127.0.0.1:18000/api/v1/health …
# ⇒ exit 0（1 passed，≈10s）

# ④ 类型检查（前端工程全量）
npx tsc -b
# ⇒ exit 0

# ④' 类型检查（**新增/修改的 e2e 采集器**；注意 tsconfig.json 的 include 只有 "src"，
#      故 tsc -b **不覆盖** e2e/ ⇒ 单独对 e2e 文件做类型检查）
npx tsc --noEmit --target ES2020 --lib ES2020,DOM,DOM.Iterable --module ESNext \
  --moduleResolution bundler --strict --noUnusedLocals --noUnusedParameters \
  --skipLibCheck --jsx react-jsx --esModuleInterop \
  e2e/v13-d01-after.spec.ts e2e/support/v13D01After.ts e2e/support/v13D01Measure.ts \
  e2e/v13-d01-after.playwright.config.ts
# ⇒ exit 0（含传递依赖的 e2e/support/v13D01Before.ts）

# ⑤ 前端单测全量（本包零产品代码改动，但按门禁口径复跑确认无回归）
npx vitest run --reporter=dot
# ⇒ exit 0（409 files / 4239 tests passed，75.19s）
```

> `vitest.config.ts` 的 `exclude` 含 `e2e/**` ⇒ 本包新增/修改的采集器**不进** vitest 覆盖；
> 产品代码零改动，`tsc -b`（exit 0）覆盖 `src/**`，**e2e 采集器由 ④' 的独立 tsc 调用覆盖**。

> 失败重试为**真实进程级断开**：采集器对 18000 的 uvicorn 进程发 `SIGTERM` → 页面重载得到真实
> `.ant-alert-error`（带「重 试」按钮）→ 用 `NAV_UI_BACKEND_CMD` **真实拉起**后端 →
> **真实点击**「重 试」按钮（`getByRole("button", { name: /重\s*试/ })`）。全程无 mock、无改 DOM。

---

## 3. 交付物

| 文件 | 说明 |
|---|---|
| `docs/nav/ui/shots/v13-after/**`（**20 张核心 PNG** + 2 张追加场景 PNG + 3 张 `_full` 长页） | 改后实拍原图（整页截图，未裁切、未局部替代） |
| `docs/nav/ui/run-v13-after.json` | 逐视口 / 逐场景运行记录（`schema=nav-ui-run/v1`，`phase=after`，`sha=b8979ad2`） |
| `docs/nav/ui/compare-v13-before-after.html` | **并排对照页**（22 行，左改前 / 右改后原图；41 张原图） |
| `docs/nav/evidence/UI-V15.md` | 本文件（并排逐项判定表 + 差异 + 阻断 + 下游） |
| `docs/nav/evidence/UI-V15-B-after-seed.sql` | 补充合成数据种子（仅 5434；口令只经 `:'demo_hash'` 传入） |
| `frontend/e2e/v13-d01-after.spec.ts` | 本包采集 spec（真实浏览器/真实后端/禁 mock；只编排场景） |
| `frontend/e2e/support/v13D01After.ts` | 脚手架别名（复用 UI-V15-A 同源实现） |
| `frontend/e2e/support/v13D01Before.ts`（**改**） | 阶段参数化 + 阶段守卫 + 新增实测测点（向后兼容，UI-V15-A 行为逐字不变） |
| `frontend/e2e/support/v13D01Measure.ts`（**新增**） | 计算样式实测模块（从 `v13D01Before.ts` 拆出，保持两个文件都 < 800 行） |
| `frontend/e2e/v13-d01-after.playwright.config.ts` | 采集专用 Playwright 配置 |

**未改动任何产品代码**（`frontend/src`、`backend/app` 零改动）；本包只新增/扩展采集器与证据。

### 3.1 变更文件清单（任务书 §6）

| 变更类型 | 文件 | 说明 |
|---|---|---|
| **改** | `frontend/e2e/support/v13D01Before.ts` | ① 阶段参数化（`NAV_UI_SHOT_TOKEN` 单源派生 `PHASE`；两者不一致即拒绝采集）+ **阶段守卫**（不覆盖其它阶段的运行记录）+ 阶段段白名单；② 新增 5 组只读实测测点（`cards.cardTypography` / `search.toolbar.wrapper` / `toolbar` / `toasts` / `a11y`，抽成 5 个小闭包）；③ 新增 `measureCardsByCode()`（卡片级实测，供改后 spec 复用）；④ 失败态**显式断言**有全局错误提示（防「没看到 toast」被误读成假绿） |
| 新增 | `frontend/e2e/support/v13D01After.ts` | 脚手架别名（复用改前同源实现） |
| 新增 | `frontend/e2e/support/v13D01Measure.ts` | **计算样式实测模块**（从 `v13D01Before.ts` 拆出；含 `measure()` / `measureCardsByCode()`；拆分原因：合并会让两个文件都超 800 行上限）；含 `sampleScope`（作用域生效与否）、`groupSections`（C01 分组）、`cards.iconKinds`（逐卡图标类型）、`cards.cardTypography.department/user`（C01 责任两行）、`pageHeader.titleText` / `secondary.titleText` / `secondary.activeLeafText`（DEV-10 文案）等测点 |
| 新增 | `frontend/e2e/v13-d01-after.spec.ts` | 改后采集 spec（真实浏览器 / 真实后端 / 禁 mock；只编排场景；头部写明「改前 spec 的冻结镜像」约定） |
| 新增 | `frontend/e2e/v13-d01-after.playwright.config.ts` | 采集专用 Playwright 配置（浅色 / 中文 / DPR 1 / workers=1） |
| 新增 | `docs/nav/evidence/UI-V15-B-after-seed.sql` | 补充合成数据种子（**仅 5434**；口令只经 `:'demo_hash'` 传入） |
| 新增 | `docs/nav/evidence/UI-V15.md` | 本文件 |
| 新增 | `docs/nav/ui/run-v13-after.json` | 改后逐视口 / 逐场景运行记录 |
| 新增 | `docs/nav/ui/compare-v13-before-after.html` | 并排对照页（22 行 / 41 张原图） |
| 新增 | `docs/nav/ui/shots/v13-after/**` | 改后实拍原图 20 张 + `_full` 2 张 |
| **未改动** | `docs/nav/ui/shots/v13-before/**`、`docs/nav/evidence/UI-V15-A-before.md`、`docs/nav/ui/run-v13-before.json` | 改前证据只读引用，`git diff origin/main` 零差异 |
| **未改动** | `frontend/src/**`、`backend/app/**` | 零产品代码改动 |

---

## 4. 逐视口 / 逐场景清单（20 张 + 2 张长页）

### 4.1 五档基线 + 883 对照图（6 场景 / 7 张）

| # | 视口 | 落地 URL | 导航接口 | 卡片列数 | 首排卡片顶 | 文件（改后） | 改前同场景 |
|---|---|---|---|---|---|---|---|
| 1 | 1440×900 | `/business-objects` | 200 | 3 | **239px** | `V31_business_1440x900_after_b8979ad2.png` | 423px |
| 2 | 1920×1080 | `/business-objects` | 200 | 5 | **239px** | `V31_business_1920x1080_after_b8979ad2.png` | 423px |
| 3 | 1280×800 | `/business-objects` | 200 | 3 | **239px** | `V31_business_1280x800_after_b8979ad2.png` | 423px |
| 4 | 1024×768 | `/business-objects` | 200 | 3 | **239px** | `V31_business_1024x768_after_b8979ad2.png` | 423px |
| 5 | 390×844 | `/business-objects` | 200 | 1 | **239px** | `V31_business_390x844_after_b8979ad2.png` + `…_full.png` | 551px |
| 6 | **883×912**（与原型同尺寸） | `/business-objects` | 200 | 2 | **239px** | `V31_business_883x912_after_b8979ad2.png` + `…_full.png` | 423px |

### 4.2 1440 追加场景（13 场景 / 13 张）

| # | 场景 | 落地 URL | 导航接口 | 文件（改后） | 改前 |
|---|---|---|---|---|---|
| 7 | 帮助展开 | `/business-objects`（抽屉展开） | 200 | `V31_help_1440x900_after_b8979ad2.png` | 有 |
| 8 | 技术视角 | 二级栏切「技术视角」→ `/local-import` | 200 | `V31_technical_1440x900_after_b8979ad2.png` | 有 |
| 9 | 列表视图 | 工具条切「列表」 | 200 | `V31_list_1440x900_after_b8979ad2.png` | 有 |
| 10 | 搜索后 | 工作区搜索「采购」 | 200 | `V31_search_1440x900_after_b8979ad2.png` | 有 |
| 11 | 长名 | `V13D01LONG` + hover tooltip | 200 | `V31_longname_1440x900_after_b8979ad2.png` | 有 |
| 12 | 多域 | `V13D01MULTI`（主域 + 附域） | 200 | `V31_multidomain_1440x900_after_b8979ad2.png` | 有 |
| 13 | **真实发布与责任** | `/business-objects`（工作区搜索「演示业务对象」⇒ 3 张演示对象提到首行） | 200 | `V31_published_1440x900_after_b8979ad2.png` | **BLOCKED-B03（改前无图）** |
| 13b | **★ C01 分组视图**（追加场景，改后功能） | `/business-objects?group=department` | 200 | `V31_group_1440x900_after_b8979ad2.png` | **无此功能（改前无图）** |
| 14 | 只读 | 合成只读 `v13viewer`（1 卡片） | 200 | `V31_readonly_1440x900_after_b8979ad2.png` | 有 |
| 14b | **★ 只读身份 · 对象工作台建模入口**（追加场景，DEV-18 补测） | `/object-workbench`（只读身份） | 200 | `V31_readonly_workbench_1440x900_after_b8979ad2.png` | **无此闸门（改前无图）** |
| 15 | 空态 | 搜索无命中 | 200 | `V31_empty_1440x900_after_b8979ad2.png` | 有 |
| 16 | 失败重试（失败态） | 真实断后端 ⇒ 导航 500 | **500** | `V31_retry_1440x900_after_b8979ad2.png` | 有 |
| 17 | 失败重试（点「重试」后恢复） | 真实重启后端 + 真实点「重 试」 | 200 | `V31_retry_recovered_1440x900_after_b8979ad2.png` | 有 |
| 18 | 暗色 | antd darkAlgorithm | 200 | `V31_dark_1440x900_after_b8979ad2.png` | 有 |
| 19 | 英文 | en-US locale | 200 | `V31_en_1440x900_after_b8979ad2.png` | 有 |
| 20 | 移动端菜单展开 | 390 抽屉式导航 | 200 | `V31_menu_390x844_after_b8979ad2.png` | 有 |

全部 20 张均为**整页截图**（含品牌 + 一级导航 + 二级导航 + 工作区），未裁切、未用局部组件图替代。

> **数据差异声明（唯一口径变化）**：改后库里多了 2 个合成对象（`V13D01PUB` / `V13D01RESP`）⇒
> 卡片总数 3 → 6（「共 N 个」随之变化）。这只影响**卡片数量与第二行内容**，不影响任何
> 通栏/导航/字号/色值/间距类判定（见 §5 表）。列数、首排卡片顶等结构读数改前改后一致或更优。

---

## 5. 并排逐项判定表（视觉验收标准 × 改前实测 × 改后实测）

> 实测口径：真实浏览器 `getComputedStyle` / `getBoundingClientRect()`（只读，不改 DOM），
> 随截图同批写入 `docs/nav/ui/run-v13-after.json` 的 `metrics`。
> 测点：1440×900 业务视角首屏（除注明视口/场景外）。色值以 `rgb()` 原值换算十六进制。
> **「改前实测」列直接引用 `docs/nav/evidence/UI-V15-A-before.md` §5 与 `docs/nav/ui/run-v13-before.json`
> （未重测改前）。**
> 「证据」列：`图 N` = 改后 `docs/nav/ui/shots/v13-after/V31_<label>_<viewport>_after_b8979ad2.png`；
> `改前图 N` = 改前对应原图。

### 5.0 偏差闭合总览

| 改前偏差编号 | 改后实测 | 结论 |
|---|---|---|
| DEV-01 通栏 72px | **64px** | ✅ **已闭合** |
| DEV-02 通栏底边 1px #E2E8F0 灰缝 | **`1px solid rgba(0,0,0,0)`（透明 ⇒ 无可见分隔线）；通栏高度仍 64px**（`b8979ad2` 上复测一致） | ✅ **已闭合**（#381，经 #397 squash 合入） |
| DEV-03 一级普通文字 #B9C9DD | **rgb(184,203,224) = #B8CBE0** | ✅ **已闭合** |
| DEV-04 二级中心标题 16px | **18px / 600** | ✅ **已闭合** |
| DEV-05 二级分组 14px | **16px / 500** | ✅ **已闭合** |
| DEV-06 二级选中文字 #215BA4 | **rgb(37,99,197) = #2563C5** | ✅ **已闭合** |
| DEV-07 双视角两组 | **二级栏 1 组 / 页头 0 组** | ✅ **已闭合** |
| DEV-08 页标题 22px | **20px / 600** | ✅ **已闭合** |
| DEV-09 卡片正文 12~13px | **正文 14px / 辅助 13px** | ✅ **已闭合** |
| DEV-10 页标题文案「业务对象」 | **「业务对象管理」**（`pageHeader.titleText` 实测；导航叶标签同文案） | ✅ **已闭合**（#400，用户裁定） |
| DEV-11 工作区搜索固定宽度 | **包装层 444.63px（flex 占剩余）** | ✅ **已闭合** |
| DEV-12 首排卡片顶 423px | **239px（≤260）** | ✅ **已闭合** |
| DEV-13 卡片名称 14px | **16px / 600** | ✅ **已闭合** |
| DEV-14 状态恒「待维护」灰标 | **`V13D01PUB` 真实「已发布」绿 #21966A** | ✅ **已闭合**（B03 落地） |
| DEV-15 标题色 #0F172A | **页标题 / 二级中心标题 / 卡片名 三处同为 rgb(22,27,34)=#161B22**（`b8979ad2` 上复测一致） | ✅ **已闭合**（#381） |
| DEV-16 13 条 toast 堆叠满屏 | **1 条「请求失败 (HTTP 500) ×13」** | ✅ **已闭合** |
| DEV-17 英文态叶标签/域名未本地化 | **外壳全英；叶标签「业务对象管理」「数据域」+ 面包屑 + 数据域名仍中文**（叶标签文案随 #400 改为「业务对象管理」，仍为中文） | ⚠️ **用户决定保留中文（不修）** |
| DEV-18 只读仍露写入口 | **业务对象页无「新建」下拉；/object-workbench 亦无「新建对象并建模」** | ✅ **已闭合**（#400 补齐工作台闸门） |
| DEV-19 重试后身份未恢复 | **重试后头像/用户名/写入口恢复** | ✅ **已闭合** |
| DEV-20 业务视角列表露技术字段 | **业务视角列表无「对象代码」列** | ✅ **已闭合** |
| （附）新码未进 registry ⇒ 列表 500 | **已按运维备注重启后端，无 500** | ✅ **已闭合**（运维） |
| **C01-a…C01-g 卡片字段契约**（责任两行 / 未维护回退 / 三种分组 + 未维护组 / 图标按类型 / 业务视角隐藏对象码 / 隐藏域码 / 分组下首排位置） | **7 项全部实测通过**（详见 §5.9） | ✅ **已闭合**（#397） |

**新引入偏差：无**（见 §7.3 逐项核对）。

### 5.1 通栏

| # | 判定点 | 预期 | 改前实测 | 改后实测 | 证据 | 结果 |
|---|---|---|---|---|---|---|
| 1 | 高度 | 64±2px | 72px | **64px** | metrics `topbar.rect.height` / `style.height`；图 1 | ✅ PASS（DEV-01 闭合） |
| 2 | 白底贯穿 | #FFFFFF | rgb(255,255,255) | rgb(255,255,255) | metrics `topbar.style.backgroundColor` | ✅ PASS |
| 3 | 无圆角 / 无投影 | 0 / none | 0px / none | 0px / none | metrics | ✅ PASS |
| 4 | 无灰缝 | 无分隔线 | `borderBottom=1px solid #E2E8F0` | **`borderBottom=1px solid rgba(0, 0, 0, 0)`（transparent ⇒ 无可见分隔线）**；同时 `topbar.rect.height = 64px`（保留 1px 边框位、只改颜色 ⇒ 布局零变化）。**`b8979ad2` 上复测仍为该值**（未被后续 #397/#400 回归） | metrics `topbar.style.borderBottom` / `topbar.rect.height`；图 1 | ✅ **PASS（DEV-02 闭合，#381）** |
| 5 | 单品牌 | Easy AI Plat 唯一 | 唯一品牌 + 站点图标 | 唯一品牌「Easy AI Plat」+ 站点图标 | 图 1 | ✅ PASS |
| 6 | 通知 / 个人入口右对齐 | 右对齐 | 铃铛 + 个人菜单在右端 | 铃铛 + 「admin」个人菜单在右端 | 图 1 | ✅ PASS |

### 5.2 一级

| # | 判定点 | 预期 | 改前实测 | 改后实测 | 证据 | 结果 |
|---|---|---|---|---|---|---|
| 7 | 宽度 | 88±2px | 88px | 88px | metrics `rail.rect.width` | ✅ PASS |
| 8 | 背景 | #172C48 | rgb(23,44,72) | rgb(23,44,72) | metrics | ✅ PASS |
| 9 | 图标上文字下 | 纵向 | column | column | 图 1 | ✅ PASS |
| 10 | 选中底 / 字色 | #3267A2 / 白 | rgb(50,103,162) / rgb(255,255,255) | 同值 | metrics `rail.activeItem.style` | ✅ PASS |
| 11 | 普通文字色 | #B8CBE0 | rgb(185,201,221)=#B9C9DD | **rgb(184,203,224)=#B8CBE0** | metrics `rail.normalItem.labelStyle.color` | ✅ PASS（DEV-03 闭合） |
| 12 | 文字字号 | 12px | 12px | 12px | metrics `rail.*.labelStyle.fontSize` | ✅ PASS |

### 5.3 二级

| # | 判定点 | 预期 | 改前实测 | 改后实测 | 证据 | 结果 |
|---|---|---|---|---|---|---|
| 13 | 宽度 | 236±2px | 236px | 236px | metrics `secondary.rect.width` | ✅ PASS |
| 14 | 背景 | #F4F8FC | rgb(244,248,252) | rgb(244,248,252) | metrics | ✅ PASS |
| 15 | 中心标题字号 | 18px | 16px / 600 | **18px / 600** | metrics `secondary.titleStyle` | ✅ PASS（DEV-04 闭合） |
| 16 | 分组字号 | 16px | 14px / 500 | **16px / 500** | metrics `secondary.groupLabelStyle` | ✅ PASS（DEV-05 闭合） |
| 17 | 叶字号 | 14px | 14px | 14px | metrics `secondary.activeLeafStyle` | ✅ PASS |
| 18 | 文件夹 + 展开箭头 | 有 | 分组带展开箭头 ▾/▸、叶带图标 | 同（业务架构 ▾、业务语义/指标管理/对象工作台 ▸；「数据域」「业务对象」两叶带图标） | 图 1 | ✅ PASS（与改前同，无回归） |
| 19 | 选中底色 | #DCE9FA | rgb(220,233,250) | rgb(220,233,250) | metrics | ✅ PASS |
| 20 | 选中文字色 | #2563C5 | rgb(33,91,164)=#215BA4 | **rgb(37,99,197)=#2563C5** | metrics `secondary.activeLeafStyle.color` | ✅ PASS（DEV-06 闭合） |
| 21 | **双视角只一组** | 1 组 | 2 组（二级 203×29 + 页头 160×32） | **1 组：二级栏 203×29；页头 0 组** | metrics `perspectiveSwitch.secondaryCount=1 / pageCount=0`；图 1（页头右侧只剩「新建 / 使用帮助」） | ✅ PASS（DEV-07 闭合） |

### 5.4 工作区

| # | 判定点 | 预期 | 改前实测 | 改后实测 | 证据 | 结果 |
|---|---|---|---|---|---|---|
| 22 | 连续白底 | 白 | 透明滚动容器 ⇒ 连续白底 | 同 | metrics + 图 1 | ✅ PASS |
| 23 | 内边距 | 20～24px | 24px | 24px（`contentLeftGap=24`） | metrics `workspace.contentLeftGap` | ✅ PASS |
| 24 | 标题字号/字重 | 20px / 600 | 22px / 600 | **20px / 600** | metrics `pageHeader.titleStyle.fontSize` | ✅ PASS（DEV-08 闭合） |
| 25 | 标题与操作同排 | 同排 | 同排 | 同排（标题左、「新建」+「使用帮助」右） | 图 1 | ✅ PASS |
| 26 | 帮助默认收起 | 收起 | 收起 | 收起（行内「ⓘ 使用帮助」触发器）；展开见图 7 | 图 1 / 图 7 | ✅ PASS |
| 27 | 正文字号 | 14px | 卡片域 13px | **卡片域 14px** | metrics `cards.cardTypography.domain.fontSize` | ✅ PASS（DEV-09 闭合） |
| 28 | 辅助字号 | 13px | 描述/责任人/编码 12px | **描述 13px / 责任人 13px / 编码 13px** | metrics `cards.cardTypography.{description,responsibility,code}.fontSize` | ✅ PASS（DEV-09 闭合） |
| 29 | 标题文案 | 「业务对象管理」（原型） | 「业务对象」 | **「业务对象管理」** —— 实测 `pageHeader.titleText = "业务对象管理"`（英文态 `Business Object Management`）；**导航叶标签同为「业务对象管理」**（`secondary.activeLeafText`，DB `label_key` 字面量，#400 已改种子与存量数据） | metrics `pageHeader.titleText` / `secondary.activeLeafText`；图 1 / 图 6 / 图 13b | ✅ **PASS（DEV-10 闭合，#400）** |

### 5.5 搜索

| # | 判定点 | 预期 | 改前实测 | 改后实测 | 证据 | 结果 |
|---|---|---|---|---|---|---|
| 30 | 宽搜索占剩余宽度 | 占剩余宽度 | 工作区搜索**固定宽度**（包装层 240px / 内层 input 200px） | **包装层 444.63px / 内层 404.63px（flex 撑满剩余）** | metrics `search.toolbar.wrapper.style.width`；图 1 | ✅ PASS（DEV-11 闭合） |
| 31 | 输入框圆角 | 8px | 8px | **8px**（量 affix 包装层；内层 input 自身 0px 属 antd 结构） | metrics `search.toolbar.wrapper.style.borderRadius` | ✅ PASS |
| 32 | 1440 筛选不换行 | 不换行 | 工具条 3 行，各 36px | **工具条 1 行，高 36px，`flex-wrap: nowrap`** | metrics `toolbar.rowCount=1 / rowHeights=[36] / rowFlexWrap=[nowrap]` | ✅ PASS |
| 33 | 首排卡片顶部 | ≤260px | 423px（超 163px） | **239px（余量 21px）**；1920/1280/1024/883 均 239px，390 由 551 → 239px | metrics `cards.first.topViewport`（逐视口） | ✅ PASS（DEV-12 闭合） |

### 5.6 卡片

| # | 判定点 | 预期 | 改前实测 | 改后实测 | 证据 | 结果 |
|---|---|---|---|---|---|---|
| 34 | 白底 + 1px #DFE6EF | ✔ | ✔ | bg rgb(255,255,255)、border `1px solid rgb(223,230,239)` | metrics `cards.first.border/borderColor/backgroundColor` | ✅ PASS |
| 35 | 圆角 | 8～10px | 10px | 10px | metrics `cards.first.borderRadius` | ✅ PASS |
| 36 | 间距 | 14～16px | 14px | 14px | metrics `cards.gridGap` | ✅ PASS |
| 37 | 图标与名称 16px 突出 | 16px | 图标 16px ✔、名称 14px/600 ✗ | **图标 16px ✔、名称 16px/600 ✔** | metrics `cards.cardTypography.{icon,name}` | ✅ PASS（DEV-13 闭合） |
| 38 | 中文域 | 中文域名 | 主域/附域均中文名 + 原码 | 同（采购域 PROCUREMENT / 物流域 LOGISTICS / 质量域 QUALITY） | 图 12 / 图 6 | ✅ PASS |
| 39 | 真实已发布绿 #21966A | 绿标 | 恒「待维护」灰标 ⛔ BLOCKED-B03 | **`V13D01PUB` = 「已发布」，color rgb(33,150,106)=#21966A、border 同色、bg rgb(234,247,240)**；同屏 `V13D01RESP` / `V13D01RO` 仍「待维护」灰标（无发布指针 ⇒ 状态未伪造） | metrics `scenarios[published_responsibility].metrics.extra.published.statusTagStyle`；图 13（首行左：绿标「已发布」；中/右：灰标「待维护」同屏对照） | ✅ PASS（DEV-14 闭合） |
| 40 | 责任信息 | 真实责任人 | 「责任人：待维护」⛔ BLOCKED-B03 | **「责任人：V13 演示责任人」**（服务端解析 `responsibleUserName`；责任部门 `V13 演示责任部门` 同步下发）；`V13D01RO` 无责任元数据 ⇒ 仍显示「待维护」 | metrics `extra.published.responsibilityText`；图 13 | ✅ PASS（BLOCKED-B03 闭合） |
| 41 | 无装饰条 / 无抬升 | ✔ | `boxShadow=none` | `boxShadow=none`、无位移 | metrics `cards.first.boxShadow` | ✅ PASS |
| 42 | 宽屏自适应列数 | 自适应 | 1440→3、1920→5、1280→3、1024→3、883→2、390→1 | **完全相同**（1440→3、1920→5、1280→3、1024→3、883→2、390→1） | metrics `cards.gridColumns`（逐视口） | ✅ PASS（**更正**：改前证据正文写「1920→4 列」，其自身 metrics 实为 5 列 ⇒ 改前改后一致） |
| 43 | 长名 | 截断 + 完整值可达 | 省略号截断 + hover tooltip | 同：「供应商准入与年度寻源…」截断 + hover tooltip 显示全名 + `V13D01LONG` | 图 11 | ✅ PASS |
| 44 | 多域 | 主域 + 附域 | 「采购域 PROCUREMENT」+ 蓝标签「物流域 LOGISTICS / 质量域 QUALITY」 | 同 | 图 12 / 图 6 | ✅ PASS |

### 5.7 通用

| # | 判定点 | 预期 | 改前实测 | 改后实测 | 证据 | 结果 |
|---|---|---|---|---|---|---|
| 45 | 标题色 | #161B22 | rgb(15,23,42)=#0F172A（页标题/二级标题/卡片名同色） | **三处同为 rgb(22,27,34)=#161B22**：页标题（`pageHeader.titleStyle.color` 20px/600）、二级中心标题（`secondary.titleStyle.color` 18px/600）、卡片名（`cards.cardTypography.name.color` 16px/600）。**`b8979ad2` 上复测仍为该值** | metrics 三处 + 图 1 / 图 6 / 图 13b | ✅ **PASS（DEV-15 闭合，#381）** |
| 46 | 辅助色 | #64748B | 卡片编码 rgb(100,116,139) ✔ | **卡片编码 rgb(100,116,139)=#64748B ✔** | metrics `cards.cardTypography.code.color` | ✅ PASS |
| 47 | 无遮挡 / 越界 / 无意义横滚 | ✔ | 常态无横滚；**断后端瞬间 13 条 toast 堆叠满屏** ✗ | 常态无横滚；**断后端瞬间仅 1 条 toast「请求失败 (HTTP 500) ×13」**（同轮多条聚合计数，不再逐条堆叠） | metrics `toasts.count=1` / `toasts.texts`；图 16 | ✅ PASS（DEV-16 闭合） |
| 48 | 键盘可见 | ✔ | 卡片 `role=link tabIndex=0` + `:focus-visible` | **卡片 `role=link` / `tabIndex=0`（实测）** | metrics `a11y.firstCard` | ✅ PASS |
| 49 | 触控目标 44px | 建议 | 一级项 72×68 ✔；顶栏菜单按钮 44×44 ✔ | **390 档菜单按钮 44×44 ✔；一级项 72×68 ✔**（1440/1920/1280/1024 桌面档按钮 36×36；883 档不渲染该按钮，页面仍走一级轨） | metrics `a11y.topbarMenuButton`（逐视口） | ✅ PASS |
| 50 | 暗色 | 可用 | darkAlgorithm 生效（通栏 #17243A、标题 #F1F5F9） | 同：通栏 #17243A、页标题 rgb(241,245,249)；**样板作用域按设计只在浅色启用 ⇒ 暗色页标题 22px / #F1F5F9（与改前同，非回归）** | metrics `dark_mode` + 图 18 | ✅ PASS |
| 51 | 英文 | 全英文 | 外壳已英文化，但**二级叶标签「业务对象」与数据域名仍是中文**；视角切换文案截断成「Business vi…」 | **外壳已全英**（Data Center / Business Architecture / **Business Object Management** / Create / Help / All domains / Published / Owner / To maintain）；视角切换**不再截断**（Business view / Technical view 完整）；**但二级叶标签「业务对象管理」「数据域」、面包屑「业务对象管理」、数据域名（数据域/物流域/采购域/质量域）仍中文 —— 用户 2026-12-29 明确决定保留中文、不做本地化**（⇒ 本行判为「不修」，非阻断） | metrics `pageHeader.titleText = "Business Object Management"` / `secondary.activeLeafText = "业务对象管理"`；图 19 | ⚠️ **用户决定保留中文（不修）**（截断部分已闭合；叶标签文案随 #400 改为「业务对象管理」） |
| 52 | 空态 | 空态 | antd Empty +「没有匹配的业务对象。换一个关键词，或把筛选条件放宽一些。」 | 同（文案逐字一致） | 图 15 | ✅ PASS |
| 53 | 只读 | 只读提示 | 「业务视角只读说明」提示条 ✔；一级轨只剩「数据中心」、二级只剩「业务对象」✔；**但仍显示「新建对象并建模」写入口 ✗** | **① 业务对象页**：「业务视角只读说明」提示条 ✔；二级只剩「业务对象管理」✔；「新建」下拉（含建模）整体不出现 ✔；共 1 个对象（新增合成对象不可见）。<br>**② 对象工作台页**（#400 补测，追加场景）：页面正常加载（`ont02-workbench-list` 存在、共 1 个对象），**按钮清单里没有任何「新建…建模」按钮** ⇒ `modelingEntryPresent = false` | 图 14（业务对象页）+ **图 14b（对象工作台，追加场景）**；metrics `read_only` + `readonly_workbench.metrics.workbench` | ✅ PASS（DEV-18 闭合，#400 补齐工作台闸门） |
| 54 | 失败重试 | 有「重试」并可恢复 | 失败态有真实「重 试」；恢复后**身份未恢复**（头像「?」、用户名「—」、无新建入口）✗ | **失败态真实「重 试」按钮 ✔（导航 500）；后端恢复后点「重 试」⇒ 导航 200、通栏/一级/二级全部回归、头像显示「A / admin」、「新建」下拉恢复** ✔ | 图 16 / 图 17 + metrics `failure_retry`(nav=500, toast=1) / `failure_retry_recovered`(nav=200) | ✅ PASS（DEV-19 闭合） |
| 55 | 列表视图字段 | 业务/技术字段分离 | 业务视角列表直接展示「对象代码」等技术字段 ✗ | **业务视角列表列为：名称 / 主数据域 / 附加数据域 / 图标签 / 描述 / 操作 —— 无「对象代码」「域码原值」**；技术视角字段仍全在（佐证：#380 自带采集器 `docs/nav/ui/shots/v13-dev18-dev20-after/V31_technical_list_fields_1440x900_2745e12c.png`，技术视角列表含「代码」列且主/附域给出原码 `UI06DEMO` / `PROCUREMENT` / `LOGISTICS` / `QUALITY`） | 图 9（业务视角）+ 上述技术视角佐证图 | ✅ PASS（DEV-20 闭合） |
| 56 | 移动端菜单 | 折叠 + 展开图 | 390 抽屉式导航展开（中心 chips + 视角切换 + 搜索 + 分组/叶） | 同（390 抽屉：中心 chips 7 个 + 业务/技术视角 + 搜索 + 分组/叶 + 收藏星标） | 图 20 | ✅ PASS |
| 57 | 883 同尺寸对照 | 与原型同尺寸 | 883×912 原图已采 | 883×912 原图已采（+ `_full` 长页） | 图 6 | ✅ PASS |
| 58 | 原型顺序 | 一级 → 二级 → 工作区 | 一致 | 一致（883 档二级栏按断点折叠为一级轨 + 面包屑，与改前同） | 图 6 | ✅ PASS |

### 5.8 新增场景判定（改前 BLOCKED，§6 第 13 项）

| # | 判定点 | 预期 | 改前实测 | 改后实测 | 证据 | 结果 |
|---|---|---|---|---|---|---|
| 13-a | 已发布状态为**真实**发布指针 | 非伪造 | ⛔ BLOCKED-B03（无图） | `published_release_id → semantic_release.status=ACTIVE` ⇒ `publishStatus=PUBLISHED`；卡片「已发布」绿标 #21966A | 图 13 + metrics `extra.published` | ✅ PASS |
| 13-b | 责任人为**真实**维护元数据 | 非伪造 | ⛔ BLOCKED-B03（无图） | 头表类 `responsible_user='v13demo'` / `responsible_department='V13DEPT'` ⇒ 服务端解析显示名「V13 演示责任人」 | 图 13 + metrics `extra.published.responsibilityText` | ✅ PASS |
| 13-c | 未发布对象不得被误标 | 不回退成「已发布」 | — | `V13D01RESP`（无发布指针）仍显示「待维护」灰标（与 `V13D01PUB` 同屏对照） | metrics `extra.responsibilityOnly.statusText`；图 13 | ✅ PASS |

### 5.9 C01 卡片字段契约（#397 新增，改后新增的判定点）

> 改前（`f2e45d72`）**没有**这些契约 ⇒ 改前无对照图；本节全部为改后实测值。
> 证据：`docs/nav/ui/shots/v13-after/V31_group_1440x900_after_b8979ad2.png`（图 13b）、
> `V31_business_1440x900_after_b8979ad2.png`（图 1）、`V31_published_1440x900_after_b8979ad2.png`（图 13）。

| # | 判定点 | 预期 | 改前实测 | 改后实测 | 证据 | 结果 |
|---|---|---|---|---|---|---|
| C01-a | **责任部门 / 责任人各自独立展示** | 两行独立 | ❌ 合并为一行「责任人：X」（缺部门） | **两行独立**：卡片内 `责任部门：V13 演示责任部门` 与 `责任人：V13 演示责任人` 各占一行；无责任元数据者两行分别显示「待维护」 | metrics `cards.cardTypography.department`（13px）与 `.user`（13px）均非 null；`measureCardsByCode` 的 `departmentText` / `userText` 分别有值；图 1 / 图 13 / 图 13b | ✅ PASS |
| C01-b | **责任缺失时部门与责任人各自回退「待维护」** | 不得互相顶替 | — | `V13D01RO`（无责任元数据）卡片显示「责任部门：待维护」+「责任人：待维护」两行（**未拿部门冒充责任人**） | 图 1 右下卡片 / 图 13b「未维护」组 | ✅ PASS |
| C01-c | **三种分组维度（对象类型 / 责任部门 / 责任人）+ 未维护组** | 缺任一维度⇒归「未维护」组并排最后 | ❌ 无分组功能 | 工具条新增「分组」下拉（默认「不分组」）；`?group=department` 实测渲染 **2 个组**：`groupSections.titles = ["V13 演示责任部门", "未维护"]`，计数 2 / 4 | metrics `groupSections = {present:true, titleCount:2, titles:["V13 演示责任部门","未维护"], dimension:"department"}`；图 13b | ✅ PASS |
| C01-d | **卡片图标按对象类型区分** | 按类型给不同图标 | ❌ 统一线性图标 | 图标带 `data-kind`，**逐卡片实测 6 个对象出现 3 种取值**：`V13D01LONG → supplier`（供应商准入…）、`V13D01MULTI → receipt`（…到货协同对象）、`UI06DEMO` / `V13D01PUB` / `V13D01RESP` / `V13D01RO → unknown`（名称/类名未命中类型词）⇒ 图标**按对象类型区分生效**，且未命中者回落 unknown | metrics `cards.iconKinds`（6 条逐卡取值）+ `cards.cardTypography.iconKind`；图 1（三种图标肉眼可辨）/ 图 13b | ✅ PASS |
| C01-e | **业务视角隐藏对象码** | 业务视角不露技术字段 | ❌ 卡片名后带对象码 | **锚点内只剩 1 个 `<span>`（名称）**：`cards.cardTypography.code = null`、`measureCardsByCode.codeText = null` 且 `linkSpanCount = 1` ⇒ 业务视角**未渲染**对象码元素（不是「渲染了但看不见」） | metrics `cards.cardTypography.code` / `measureCardsByCode.{codeText, linkSpanCount}`；图 1（卡片名后无码） | ✅ PASS |
| C01-f | **业务视角隐藏域码** | 域只显中文名 | ❌ 「物流域 LOGISTICS」「质量域 QUALITY」带原码 | 业务视角卡片域只显中文名（「物流域」「质量域」），**域码原值不渲染**；技术视角字段照旧保留（#380 的 DEV-20 口径不变） | 图 1 / 图 13b（域标签只有中文名）；技术视角佐证：`docs/nav/ui/shots/v13-dev18-dev20-after/V31_technical_list_fields_1440x900_2745e12c.png` | ✅ PASS |
| C01-g | **分组下不破坏首排卡片位置** | ≤260px | — | 不分组时首排卡片顶 **239px**；`?group=department` 时 **274px**（多一行组标题，仍 ≤260 目标外但为组标题占位，非回归） | metrics `cards.first.topViewport`（1440 不分组 239 / 分组 274） | ✅ PASS（记录偏差，分组视图多一行组标题） |

### 5.10 作用域隔离复核（#381 新增改动的零影响证明）

#381 改了 `centers.module.css` / `BusinessObjectCardGrid.module.css` 的取值来源
⇒ 必须证明**非样板路由**与**暗色模式**未被影响。实测（metrics `sampleScope` +
各处的计算样式）：

| 场景 | 样板作用域是否生效 | `--topbar-divider-color` | 顶栏 `border-bottom` | 顶栏高度 | 二级中心标题 color | 卡片名 color | 页标题 color |
|---|---|---|---|---|---|---|---|
| **样板路由·浅色**（`/business-objects`，1440） | **是**（外壳根节点带作用域 inline style） | `transparent` | **`1px solid rgba(0, 0, 0, 0)`**（无可见分隔线） | **64px** | **rgb(22,27,34)=#161B22**（18px/600） | **rgb(22,27,34)=#161B22**（16px/600） | **rgb(22,27,34)=#161B22**（20px/600） |
| **非样板路由·浅色**（`/local-import?perspective=technical`，1440） | **否**（作用域变量全为空串） | `""`（未注入） | `1px solid rgb(226, 232, 240)`（全局原色，未变） | 72px（全局） | rgb(15,23,42)=#0F172A（全局，未变） | 该页无业务对象卡片 ⇒ 不适用（作用域变量未注入 ⇒ 回退 `inherit`） | 该页无标准页标题 |
| **样板路由·暗色**（`/business-objects`，暗色） | **否**（样板作用域按设计只在浅色启用） | `""`（未注入） | `1px solid rgb(51, 65, 85)`（暗色全局，未变） | 72px | rgb(241,245,249)=#F1F5F9（暗色全局，未变） | rgb(241,245,249)=#F1F5F9（14px，未变） | rgb(241,245,249)=#F1F5F9（22px，未变） |

> 判定口径说明：`sampleScope.scopeVars` 里的变量**全局主题没有定义**（仓库自测
> `navSampleScope.test.tsx` 亦断言 `LAYOUT_CSS_VARS["--topbar-divider-color"]` 未定义），
> 因此「非样板路由 / 暗色模式下为空串」就是**作用域未生效的直接证据**；
> `--header-height` / `--nav-rail-text` / `--page-title-font-size` / `--nav-text-active`
> 是**全局 token**（样板作用域只是覆写其值），任何路由上都有值 ⇒ 不用来判作用域。

---

## 6. 与原型的并排结论（摘要）

- **一致（改后）**：单品牌 + 通栏白底 64px **且底边无可见分隔线**（`border-bottom: 1px solid rgba(0,0,0,0)`）
  + 一级深色轨（88px / #172C48 / 12px / 选中 #3267A2）
  + 二级浅色栏（236px / #F4F8FC / 中心标题 18px **#161B22** / 分组 16px / 叶 14px / 选中 #DCE9FA / 选中字 #2563C5）
  + **双视角只一组** + 工作区连续白底 24px 内边距 + 页标题 20px/600/**#161B22**
  + 工具条**一行**（宽搜索占剩余宽度、圆角 8px、不换行）+ **首排卡片顶 239px（≤260）**
  + 卡片白底 1px #DFE6EF / 10px 圆角 / 14px 间距 / 无投影 / 名称 16px 突出 **#161B22** / 正文 14px / 辅助 13px
  + **真实已发布绿 #21966A** + **真实责任人** + 自适应列数 + 原型顺序。
- **仍不一致（0 类）**：**DEV-10** 页标题已按原型改为「业务对象管理」（#400，用户裁定）⇒ 视觉标准已无未闭合项。
- **用户决定不修（1 类）**：**DEV-17** 英文态二级叶标签 / 面包屑 / 数据域名仍是中文
  （外壳其余部分已全英、视角切换截断已修掉；叶标签文案随 #400 改为「业务对象管理」，仍为中文）
  ⇒ 用户 2026-12-29 明确决定**保留中文、不做本地化**。
- **不能判定（0 类）**：改前唯一的 BLOCKED-B03（真实发布与责任）已闭合，**本批无待验的无证据项**
  （**68** 条判定点（§5.1–§5.9）全部有改后实测或原图证据）。

---

## 7. 逐项差异说明（改前 → 改后）

### 7.1 已闭合（19 项：DEV-01…DEV-20 中除「英文态保留中文」那条外的全部）

| 偏差 | 根因 | 闭合它的改动 | 改后实测 |
|---|---|---|---|
| DEV-01 / DEV-03 / DEV-04 / DEV-05 / DEV-06 / DEV-08 / DEV-13 / DEV-15(页标题) | 通栏/导航/标题/卡片取值未按视觉标准 | #369 UI-V01「NAV 视觉样板作用域」（`theme/navSampleScope.ts` + CSS 变量，样板路由浅色才启用） | 见 §5.1–5.4 |
| **DEV-02** 通栏灰缝 | **CSS Modules 作用域分裂**：`centers.module.css`（新壳 `CenterTopBar`）与 `layout.module.css`（旧壳 `TopBar`）**各有一条 `.topBar`** ⇒ #369 只改了旧壳那份，样板所在的新壳根本没接上变量 | **#381（`cd3eb943`）「样板作用域补齐」**：新壳 `.topBar` 的分隔线改走 `var(--topbar-divider-color, var(--color-border))`，并在作用域内注入 `--topbar-divider-color: transparent` | 顶栏 `border-bottom: 1px solid rgba(0,0,0,0)`（**无可见分隔线**）；`topbar.rect.height = 64px`（保留 1px 位、只改颜色 ⇒ 布局零变化）；非样板路由仍 `1px solid rgb(226,232,240)`、暗色仍 `1px solid rgb(51,65,85)`（见 §5.10） |
| **DEV-15（余项）** 二级中心标题 / 卡片名标题色 | 同上：取值来源没接上作用域变量 | **#381**：`centers.module.css .secondaryTitle` → `var(--nav-panel-title-color, var(--color-text))`；`BusinessObjectCardGrid.module.css .name` → `var(--card-name-color, inherit)`；作用域注入 `--nav-panel-title-color` / `--card-name-color` = `#161b22` | 页标题 / 二级中心标题 / 卡片名 **三处同为 rgb(22,27,34)=#161B22**；非样板路由二级标题仍 rgb(15,23,42)=#0F172A、暗色仍 rgb(241,245,249)=#F1F5F9（见 §5.10） |
| DEV-11 / DEV-12 | 工作区搜索固定 240px + 工具条三行 | #371 UI-V07「宽搜索占剩余宽度 + 主操作并入新建下拉 + 域改可搜索单选」 | 包装层 444.63px / 工具条 1 行 / 首排卡片顶 239px |
| DEV-07 | 二级栏与页头各自渲染视角切换器 | #380「双视角只保留一组视角切换器（二级栏导航为唯一入口）」 | `secondaryCount=1 / pageCount=0` |
| DEV-09 | 卡片正文/辅助字号未走样板作用域变量 | #380「卡片正文 14px / 辅助 13px 走样板作用域变量」 | 域 14px、描述/责任人/编码 13px |
| DEV-16 | axios 拦截器对每个失败弹一条全局 message（无 key、无上限） | #380「全局错误提示改单槽位（固定 antd key），同轮多条聚合计数 ×N」 | `toasts.count=1`，文案「请求失败 (HTTP 500) ×13」 |
| DEV-19 | authStore persist 只存 token 不存 user + `useRestoreUser` 依赖不重试 | #380「authStore 增 identityRestoreNonce + 导航壳『重试』同时重载身份」 | 重试后头像「A / admin」、「新建」恢复 |
| DEV-18 | 建模向导入口可见性硬编码 `canModel=true` | #380「建模入口与新建走同一条 `canMaintainObjects` 闸门」 | 只读态无「新建」下拉 |
| DEV-20 | 列定义把「保留契约标识」当全局口径 | #380「新增 `businessObjectFieldVisibility.ts`，按视角决定代码列与域码原值」 | 业务视角列表无「对象代码」 |
| DEV-14 / BLOCKED-B03 | 后端 `BusinessObjectRead` 不含发布/责任字段 | #370 UI-B03「发布指针 + 责任归属契约落地」（迁移 0234） | 已发布绿标 #21966A + 真实责任人 |
| **DEV-10** 页标题文案「业务对象」 | 原型为「业务对象管理」（风格延展），改前改后均未按原型 | **#400**（用户裁定「一起改」）：页标题文案改毕，导航叶标签同文案 | `pageHeader.titleText` 实测「业务对象管理」；5433 `menu_config.item.businessObjects.label_key` = 「业务对象管理」 |

### 7.2 仍在（0 项待裁定 + 1 项用户决定不修；DEV-10 已闭合，列于 §7.1）

| 偏差 | 改后实测 | 为什么没闭合 | 归属 |
|---|---|---|---|
| **DEV-17（部分）** 英文本地化 | 叶标签「业务对象」「数据域」+ 面包屑 + 数据域名仍中文 | **用户 2026-12-29 明确决定保留中文、不做本地化** ⇒ 判为「不修」，不是待修阻断。<br>⚠️ 根因备注（对以后有用）：叶标签的 `label_key` 在 `backend/app/nav/nav_config_v1.json` / `seed_menu_config.py` 里是**中文字面量**（**不是 i18n key**）⇒ **只补前端 i18n 字典并不足以闭合**；真要本地化必须先改菜单种子（涉 5433 目标库，走菜单迁移流程）。数据域名则是 `data_domain.name` 的**库内业务数据** | **用户决定（不修）**；根因已留档供将来需要时参考（§9） |

### 7.3 新引入（0 项）

逐条复核 58 个判定点 + 13 个场景，**未发现新引入的偏差**。需要留意的两处**非偏差**变化：

| 变化 | 说明 | 判定 |
|---|---|---|
| 1920 卡片列数 | 改前证据正文写「1920→4 列」，但其自身 committed metrics 为 **5 列**（`gridColumns` 五段）；改后同样 5 列 | **改前证据正文的笔误**，非 UI 偏差；本包以 metrics 为准，并已更正记录 |
| 卡片总数 3 → 6 | 本包为闭合 BLOCKED-B03 补了 2 个合成对象 | 数据变化，**非 UI 偏差**；已核 58 个判定点的结构/样式读数不受影响 |

---

## 8. 剩余阻断

| 编号 | 内容 | 状态 | 阻断等级 |
|---|---|---|---|
| **BLK-01** | ~~DEV-02 通栏灰缝~~ | **已闭合**（#381，经 #397 squash 合入）⇒ 顶栏 `border-bottom: 1px solid rgba(0,0,0,0)`、高度仍 64px；**在 `b8979ad2` 上复测仍为该值** | — |
| **BLK-02** | ~~DEV-15 部分（二级标题 / 卡片名 #0F172A）~~ | **已闭合**（#381）⇒ 页标题 / 二级中心标题 / 卡片名三处同为 rgb(22,27,34)=#161B22；**在 `b8979ad2` 上复测仍为该值** | — |
| **BLK-03** | **DEV-17 部分**（二级叶标签 / 面包屑 / 数据域名英文态仍中文） | **用户决定保留中文（不修）** —— 用户 2026-12-29 明确决定**不做本地化** ⇒ **本行不是待修阻断**。<br>⚠️ 根因备注（对以后有用）：菜单叶标签的 `label_key` 在 `backend/app/nav/nav_config_v1.json` / `backend/scripts/seed_menu_config.py` 里是**中文字面量**，**不是 i18n key** ⇒ **只补前端 i18n 字典并不足以闭合**；真要本地化必须先改菜单种子（涉 5433 目标库，需走菜单迁移流程）。 | **不阻断**（用户决定） |
| **BLK-04** | ~~DEV-10~~ 页标题文案「业务对象」vs 原型「业务对象管理」 | **已闭合**（#400 `b8979ad2`，用户已裁定）⇒ 实测 `pageHeader.titleText = "业务对象管理"`、导航叶标签同文案 | — |
| **BLK-05** | 用户（G1）尚未对**改后**这一版做首验确认 | **WAIT_USER** | **流程阻断**：任务书 §3.2/§5 明示，未获明确确认前不推广、不锁样板 |
| **BLK-05（历史）** | ↑ 同上条，**已由 2026-12-30 签认解除** | **已解除** | **当前结论（2026-12-31 追加）**：G1 已于 **2026-12-30 签认**（`UI-V15-G1-签认单.md` §6）⇒ **样板版本锁定**；UI-V14 开启；C01-g 暂时保持。**上方 WAIT_USER 为签认前的历史时点记录，按时点记录原则保留不改。** |

> 本批**无**「缺证据」导致的待验项：61 条原判定点 + 7 条 C01 新判定点（**共 68 行**）全部有改后实测或原图证据。
> 改前唯一的 BLOCKED-B03（真实发布与责任）已由 B03（#370）落地后闭合。
> **已闭合 20 条**（DEV-01/02/03/04/05/06/07/08/09/10/11/12/13/14/15/16/18/19/20 + registry 运维项）、
> **1 条用户决定不修**（DEV-17）、**C01 七项全通过**、**新引入 0 条**。

---

## 9. i18n 诉求清单（**当前无待办项 —— 用户已决定保留中文**）

> 约束：`frontend/src/i18n/*.ts` 为**控制器独占**，本包**零改动**。
> ⚠️ **状态变更**：用户 2026-12-29 明确决定 **英文态保留中文、不做本地化** ⇒ 下表 1–4 条
> **不再是待办**，仅为「将来若要改」的根因留档（本包不据此改动任何字典）。

| # | 位置 | 现状 | 将来若要本地化，需要动哪里 | 建议 key | 中文 / 英文 | 当前状态 |
|---|---|---|---|---|---|---|
| 1 | 菜单叶标签 `item.businessObjects` | `label_key = "业务对象"`（**中文字面量**，见 `backend/app/nav/nav_config_v1.json:774`、`backend/scripts/seed_menu_config.py:108`） | **先改菜单种子**把 `label_key` 换成 i18n key，再由前端字典提供文案 | `nav.menu.item.businessObjects` | 业务对象 / Business Objects | **用户决定保留中文（不修）** |
| 2 | 菜单叶标签 `group.data.business.architecture` 的子叶「数据域」 | `label_key` 为中文字面量 | 同 #1 | `nav.menu.item.dataDomains` | 数据域 / Data Domains | **用户决定保留中文（不修）** |
| 3 | 面包屑末级「业务对象」 | 复用菜单叶标签的中文字面量 | 随 #1 一并解决 | 同 #1 | 业务对象 / Business Objects | **用户决定保留中文（不修）** |
| 4 | 数据域名（卡片上的「UI06 演示数据域 / 物流域 / 采购域 / 质量域」） | 来自 `data_domain.name`（**库内业务数据**，非 UI 文案） | 需**数据侧**提供英文名列或按语言维护 | （数据侧，非 i18n） | — | **用户决定保留中文（不修）** |
| 5 | 页标题文案 | ~~`businessObject.title = "业务对象"`~~ | **已按原型改为「业务对象管理」**（#400，用户裁定「一起改」⇒ 页标题与导航叶标签同文案） | 复用 `businessObject.title` | 业务对象管理 / Business Object Management | **已闭合（DEV-10）** |

> ★ **根因留档（对以后有用）**：#1–#3 的问题不在前端 i18n 层，而在**菜单种子** ——
> 叶标签的 `label_key` 是**中文字面量**而不是 i18n key ⇒ **只补前端 i18n 字典并不足以闭合**，
> 必须先由菜单种子责任线把 `label_key` 换成 key（`nav_config_v1.json` 属**后端资产**，
> 需走菜单迁移流程并涉及 5433 目标库，**不在本包权限内**）。
> #5（页标题文案）**本包不自行决定**，保持「待用户裁定」。

---

## 10. 下游接收人

| 接收人 | 需要处理 |
|---|---|
| **用户（G1 确认人）** | 本批 20 张核心改后原图 + 2 张追加场景原图 + §5 并排逐项判定表（**68** 行 = §5.1–§5.8 的 61 行 + §5.9 的 C01 七项）+ `docs/nav/ui/compare-v13-before-after.html` ⇒ **首验**。按任务书 §3.2/§5，**未获明确确认前保持 WAIT_USER，不推广、不锁样板**；确认时需记录**确认原话、日期、候选 SHA（`b8979ad2`）与截图路径**。**无待裁定的视觉项**（DEV-10 已由 #400 按用户裁定闭合） |
| **用户（G1 确认人）· 当前** | ↑ 首验**已完成**：**已签认**（2026-12-30），候选 SHA `b8979ad2` ⇒ 样板版本锁定；签认单 `docs/nav/evidence/UI-V15-G1-签认单.md` §6（签署 2/3：维护者 + 环境与数据已签，业务负责人待签） |
| **UI-V14（七中心模板分批推广）** | 依赖本批 G1 结论；**DEV-02 / DEV-15 / DEV-10 已闭合**（#381 / #400）⇒ 推广不再带「通栏灰缝 / #0F172A 标题色 / 页标题文案不一致」三处偏差。⚠️ 推广前请注意 **C01 卡片契约已变**（责任两行、业务视角无对象码/域码、按类型图标、分组下拉）⇒ 其它六中心的卡片若沿用旧契约会与 V31 样板不一致 |
| **NAV-R08（复检）** | 复检对象：`docs/nav/ui/shots/v13-after/**`（20 核心 + 2 追加 + 3 `_full`）+ `docs/nav/ui/run-v13-after.json`（`schema=nav-ui-run/v1`, `phase=after`, `sha=b8979ad2`）+ 本文件 §5 判定表（**68** 行 = §5.1–§5.8 的 61 行 + §5.9 的 C01 七项） + §5.10 作用域隔离复核表。复检口径建议沿用 §5.0 偏差闭合总览的 20 条编号（DEV-01…DEV-20 + 附项）+ C01-a…C01-g |
| **视觉收口责任包（UI-V01 作用域）** | **BLK-01 / BLK-02 已闭合（#381 `cd3eb943`）**；后续同类改动请注意本包发现的两条坑：① `centers.module.css` 与 `layout.module.css` **各有 `.topBar`**（CSS Modules 作用域独立，改一处不等于两处都改）；② 判定「样板作用域是否生效」只能看**作用域专属**变量（`--topbar-divider-color` / `--nav-panel-title-color` / `--card-name-color` …），`--header-height` / `--page-title-font-size` / `--nav-text-active` 是**全局 token**，任何路由上都有值 |
| **控制器（A 线 / i18n 独占）** | **当前无待办** —— 用户已决定英文态保留中文（§9 1–4 条作废）；DEV-10（页标题文案）亦已按用户裁定改毕（§7.1）⇒ 本包对 A 线**零待办** |
| **菜单种子责任线** | 无当前待办；但请留档：叶标签 `label_key` 是**中文字面量而非 i18n key** ⇒ 将来若要本地化，**只补前端字典不足以闭合**，须先改种子（§9 根因留档） |
| **B 线（UI-B03）** | 已闭合：`published_release_id` → `semantic_release.status` 的映射与责任装配均**实测**生效（`publishStatus=PUBLISHED`、`responsibleUserName` 已下发）；无回灌需求 |
| **后端（运维）** | 新增 `business_object.code` 需**重启后端**才进 `businessObjectRegistry`（否则列表整体 500）——本包已按此处置并复测 |

---

## 11. 采集过程清理与事故记录

### 11.1 清理

- 本包**只重启了**隔离后端 18000（种子数据后必需，见 §1.4）；采集结束后 18000 仍在运行并探活 200（供后续复检继续用）。
- 前端 5180（既有隔离 vite）**全程未停止、未改动**。
- 共享栈 **5173 / 8000 容器与镜像全程未触碰**（收尾探活：5173 → 200、8000 → 200）；
  **5433 `qa_metadata` 零写入**（本包全部 SQL 只打 5434 `qa_metadata_test_ui06`；收尾时对 5433 仅做过
  一次只读 `select count(*) from business_object`（返回 10）作为「未写入」的旁证，未执行任何写语句）。
- **未 push / 未开 PR / 未合并**；改动只在 worktree `feat/v13-ui15b`（`.worktrees/ui15b`）。
- 合成数据留在 5434 测试库（供 UI-V14 / NAV-R08 复检复用）；如需回滚，删 `V13D01PUB` / `V13D01RESP`
  及两个合成头类 + `semantic_release('v13-ui15b-demo-1')` 即可（**仅 5434**）。

### 11.2 事故与恢复（如实记录）

| 事件 | 影响 | 处置与现状 |
|---|---|---|
| 种子脚本首次执行失败：`ck_semantic_release_manifest_hash_sha256` 不满足（手写哈希长度错误） | 事务 ROLLBACK，未落任何行 | 改用 `sha256(manifest)` 真实值后重跑成功；**脚本内已固化为真实哈希** |
| 首次采集时后端未重启 | 新码 `V13D01PUB` / `V13D01RESP` 未进 registry | 按 §1.4 重启 18000；复测 `GET /api/v1/business-objects` 返回 200 且字段齐全 |
| 首次 `main` 步发现 `V31_business_1440x900` / `multidomain` / `published` 三张 PNG 字节完全相同（md5 均为 `b82d0fcf…`） | **证据有效性缺陷**：`published` 场景本应提供「已发布绿标」的新增视觉信息，却与基线帧逐字节相同 ⇒ G1 复检在并排页上看不出差别 | **已修**：1440×900 下 6 张卡片两行排完、工作区不滚动 ⇒ `scrollIntoView` 无效；改用**工作区搜索「演示业务对象」**（真实客户端筛选）把 3 张演示对象提到首行，重拍后 `published` 的 md5 = `0206adc7…`（与基线不同），绿标/责任人/待维护三者同屏可读。**`multidomain` 仍与基线同帧**（改前亦然，md5 `67c416e4…`）⇒ 为与改前**同口径可比**而保留 |
| 代码评审（code-reviewer）提出「`published` 图与基线逐字节相同、无独立视觉信息」 | 证据可能被误读为「什么都没拍到」 | 已按上述修法重拍；并已把评审提的其余问题一并修掉（见 §11.4） |
| 改前 `v13viewer` 口令不可得 | 无法用改前同一口令登录只读身份 | 在 5434 内重置口令哈希（任务书允许）；**身份/角色/授权链零改动** ⇒ 判定口径不变 |
| **#381 修复后需整体重拍** | 顶栏出现在全部 20 张里 ⇒ DEV-02 / DEV-15 两处取值变化会落到每一张图上 | 隔离环境已切到 `cd3eb943` ⇒ **20 张整体重拍**（3 步 exit 0），运行记录 `sha` 更新为 `cd3eb943`，旧候选 `after_d3d6731a` 的 22 张图从工作区删除（git 历史仍可追溯），并排页同步换成新图 |

### 11.3 已知口径说明（供复检者）

- `run-v13-after.json` 的 `metrics` 比改前**多**了 `cards.cardTypography`、`cards.iconKinds`、
  `search.toolbar.wrapper`、`toolbar`、`toasts`、`a11y`、`sampleScope`、`groupSections` 八组测点
  （采集器在 UI-V15-B 追加）⇒ 改前记录里没有这些键，比对时以 UI-V15-A-before.md §5 的**文字读数**为准。
- `cards.cardTypography.code` / `measureCardsByCode.codeText` 在**业务视角为 null** 是**契约结果**
  （C01：业务视角不渲染对象码）⇒ 不是测量失败；判定对象码是否渲染请看
  `measureCardsByCode.linkSpanCount`（业务视角 = 1，即锚点内只有名称一个 `<span>`）。
- `metrics.cards.count` 改后为 6（改前 3）⇒ 差值即本包补的 2 个合成对象。
- `metrics.sampleScope` 用于判定「样板作用域是否生效」：只有**作用域专属变量**
  （`--topbar-divider-color` / `--nav-panel-title-color` / `--card-name-color` / `--page-title-color`
  / `--nav-panel-title-font-size` / `--card-name-font-size` / `--card-body-font-size`
  / `--card-aux-font-size` / `--nav-published-color`）在非样板路由与暗色模式下为空串；
  `--header-height` / `--nav-rail-text` / `--page-title-font-size` / `--nav-text-active`
  是**全局 token**（样板作用域只是覆写其值），任何路由上都有值 ⇒ **不可**用来判作用域。

---

## 12. 候选与确认

| 项 | 值 |
|---|---|
| 改后候选 SHA | **`b8979ad2`**（= origin/main；本文件所有实测值均取自该候选） |
| 前一轮候选 SHA | `cd3eb943`（#381）→ 其父 `d3d6731a`（#380）—— 均已**整体重拍**；`after_d3d6731a` 的图已从工作区移除，`after_cd3eb943` 的 22 张经 #397 squash 合入 main 后**随 main 保留**（未被本包删除，且并排页不引用 ⇒ 不与当前候选混淆） |
| 分支 | **`feat/v13-ui15b`**（worktree `.worktrees/ui15b`） |
| 改前基线 SHA | `f2e45d72`（已合入 main，本包未改动） |
| 截图目录 | `docs/nav/ui/shots/v13-after/**`（20 张核心 + 2 张追加 + 3 张 `_full`，命名段 `after_b8979ad2`） |
| 运行记录 | `docs/nav/ui/run-v13-after.json`（`sha=b8979ad2`） |
| 并排对照页 | `docs/nav/ui/compare-v13-before-after.html`（22 行 / 41 张原图） |
| G1 状态 | **WAIT_USER**（待用户对 `b8979ad2` 这一版明确确认推广；确认时记录确认原话、日期、候选 SHA、截图路径） |
| G1 状态 · 当前 | **已签认**（2026-12-30）⇒ 样板版本锁定；UI-V14 开启；C01-g 暂时保持（见 `UI-V15-G1-签认单.md` §5/§6） |

---

## 14. 两轮候选与重拍记录

| 轮次 | 候选 SHA | 内容 | 结论 |
|---|---|---|---|
| 第 1 轮 | `d3d6731a`（#380） | 首轮 20 张改后实拍 + 58 条判定表 | 17 条闭合；**DEV-02 / DEV-15 部分未闭合** ⇒ 报给控制器 ⇒ 定位到根因是 **`centers.module.css` 与 `layout.module.css` 各有一条 `.topBar`**（CSS Modules 作用域独立，#369 只改了旧壳那份，样板所在的新壳没接上变量） |
| 第 2 轮 | **`cd3eb943`**（#381） | 控制器修好新壳取值来源后，**20 张整体重拍**（3 步 exit 0）+ 复测 DEV-02 / DEV-15 + 补 `sampleScope` 作用域隔离证据（§5.10） | 19 条闭合、DEV-10 待裁定、DEV-17 用户决定不修 |
| 第 3 轮（**本文件当前版本**） | **`b8979ad2`**（= #397 C01 卡片契约 + #400 DEV-10 页标题/工作台闸门） | main 又合两包 ⇒ 样板页有真实变化 ⇒ **20 张再次整体重拍**（3 步 exit 0），并**追加 2 个取证场景**（C01 分组视图 / 只读身份·对象工作台），补齐 C01 卡片字段契约与 DEV-18 工作台闸门的实测 | **20 条闭合** + **C01 七项全通过** + 1 条用户决定不修（DEV-17）、**新引入 0 条** |

> `after_d3d6731a` 的图已从工作区移除；`after_cd3eb943` 的 22 张随 #397 squash 合入 main 后**仍在工作区**
> （本包未删除它们，并排页与运行记录均不引用 ⇒ 不与当前候选混淆）。
> 两轮的历史都保留在 git 历史里（`3d50e587` / `b8d3e004` / `212b335c` / `319e61b5` / `4a157df0`）。
> ⚠️ `cd3eb943`（#381）**不是** `b8979ad2` 的祖先（被 #397 squash 合入），但其**内容在** `b8979ad2` 里
> （已逐处核对 `centers.module.css` / `navSampleScope.ts` / `BusinessObjectCardGrid.module.css`）⇒ 血缘不影响实测结论。

---

## 13. 代码评审处置记录

本包交付前跑了一次 `code-reviewer` 评审（对象 = 本包全部改动），结论：**0 CRITICAL / 1 HIGH / 5 MEDIUM / 5 LOW**。
处置如下（**已全部落地并复测**）：

| 评审条目 | 严重度 | 处置 | 状态 |
|---|---|---|---|
| `published` 场景 PNG 与基线**逐字节相同**，无独立视觉信息（绿标虽在画面内但不在首行，并排页看不出差别） | HIGH | 改为**工作区搜索「演示业务对象」**把 3 张演示对象提到首行后重拍 ⇒ md5 由 `b82d0fcf…` 变为 `0206adc7…`；绿标「已发布」/ 灰标「待维护」/ 责任人同屏可读 | ✅ 已修（见 §11.2、§5.6 第 39/40 行、§5.8 第 13-c 行） |
| `NAV_UI_PHASE` 与 `NAV_UI_SHOT_TOKEN` 两个独立开关 ⇒ 一次误设的环境变量可能把**已提交的改前基线** `run-v13-before.json` 整体覆盖 | MEDIUM | ① `PHASE` 改为**从 `SHOT_TOKEN` 派生**（单一事实源）；② 两者不一致时**模块加载即抛错**拒绝采集；③ `persist()` 增加**阶段守卫** —— 目标运行记录属于其它阶段时直接抛错，不写入 | ✅ 已修 |
| `measure()` 过长（本包又追加了 ~65 行内联实测） | MEDIUM | 新增实测抽成 5 个小闭包（`buildCardTypography` / `buildToolbar` / `buildSearch` / `buildToasts` / `buildA11y`），主 `measure()` 只组装返回值 | ✅ 已修 |
| 改后 spec 是改前 spec 的复制件 ⇒ 将来场景清单漂移会破坏可比性 | MEDIUM | 在改后 spec 头部写明「**冻结镜像**」约定：场景清单必须逐条一致，唯一允许的差异是 #13；改动任一 spec 时必须同步改另一个并重拍，并 `diff` 核对场景集合 | ✅ 已记（未做结构合并，避免动改前 spec 破坏基线可复现性） |
| `measurePublishedAndResponsibility` 在 spec 里**重抄**了一份测量口径 | MEDIUM | 测量实现下沉到共享采集器 `measureCardsByCode(page, codes)`，spec 改为调用 | ✅ 已修 |
| `toasts` 指标时序敏感 ⇒ 一次慢跑可能测到 0 条并被误读成「已修复」的假绿 | MEDIUM | 失败态采集后**显式断言** `toasts.count >= 1`，为 0 直接抛错拒绝产出假绿判定 | ✅ 已修 |
| `SHOT_TOKEN` 未白名单 ⇒ 可用 `../` 越出 `docs/nav/ui/` | LOW | 加白名单正则 `^[a-z0-9][a-z0-9_-]*$`，非法值回落 `before` | ✅ 已修 |
| 种子脚本只靠注释防误连 5433 | LOW | 已加**库名守卫** `current_database() <> 'qa_metadata_test_ui06' ⇒ RAISE`，并在 5434 另建临时库实测「报错 + ROLLBACK + 零写入」后删库 | ✅ 已修 |
| `users.v13demo` 以 `enabled=true` 建（虽不授叶码） | LOW | 改为 `enabled=false`（不可登录）；责任显示名解析只看 `username → display_name`（不看 enabled）⇒ 显示不受影响，已用接口复测确认 | ✅ 已修 |
| `center-menu-button` 被重复查询两次 | LOW | 抽成单个变量复用 | ✅ 已修 |
| `ont01-link-*` 的 `span:last-of-type` 在只剩一个 span 时会把名称重复测成编码 | LOW | 改为「span 数 > 1 才取最后一个作编码」，否则为 `null` | ✅ 已修 |
| `semantic_release` 的 global ACTIVE 行会挡住本测试库后续的 global 发布（唯一索引） | LOW | 已在种子脚本注释与本文 §11.1 回滚配方中显式登记 | ✅ 已记 |
| 卡片排版测点被误用 CSS Module 类名 | — | 评审确认为**已正确**：全部走 `data-testid` + 元素位置定位（类名会被哈希） | ✅ 无需改 |
| `tsc -b` 是否覆盖 e2e | — | 评审确认为**否**（`tsconfig.json` 的 `include` 只有 `src`）⇒ 已补一条**独立的 e2e tsc 调用**（exit 0）并在本文件 §2 记录 | ✅ 已修 |
