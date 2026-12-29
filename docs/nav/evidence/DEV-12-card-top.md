# DEV-12 · 业务对象页「首排卡片顶部 ≤260px」复核（实拍判定）

> 状态：**PASS（现状已达标，本包不改产品代码）** ｜ 日期：2026-12-29 ｜ 责任线：D（DEV-12 整改包）
> 分支：`feat/v13-dev12` ｜ 基线：`origin/main` = `187ca568`
> 标准：`docs/1227/QA_NAV_UI_Harness_V1.3/视觉验收标准.md`「桌面样板判定 · **搜索**」行
> —— 「宽搜索占剩余宽度，输入框圆角 8px，**1440 下筛选不换行，首排卡片顶部目标 ≤260px**，超出记录偏差」
> 偏差来源：`docs/nav/evidence/UI-V15-A-before.md` §5.5 第 33 行（DEV-12）：改前基线 `f2e45d72` 实测 **423px**（超 163px）
> 纪律：**真实浏览器 + 真实后端 + 真实数据 + 禁止 mock**（未拦截 `/api/v1`、未造静态 HTML、未替换样式、未改 DOM 伪造状态）；
> **未写入 5433 `qa_metadata`**（全部写入 5434 独立库 `qa_metadata_test_dev12`）；未动 5173/8000/5180/5182/5187/5199 共享栈；
> 未 push / 未开 PR / 未合并。

---

## 1. 结论（先说结果）

**DEV-12 在当前 `origin/main`（`187ca568`）上已达标 ⇒ 本包不改任何产品代码。**

| 判定视口 | 目标 | 改前基线 `f2e45d72` | **现状 `187ca568`** | 结果 |
|---|---|---|---|---|
| **1440×900** | ≤260px | 423px（超 163px） | **239px** | ✅ PASS（余量 21px） |

- **根因已被顺带解决**：423px 的成因是「页面头部把工具条撑成 3 段 4 行」，而这两处都已被后续合入的改动收口：
  - **#371（`928dff6b`，UI-V07 样板搜索与操作栏）** —— 工具条合并为**一行**（域改可搜索单选 + 宽搜索占剩余宽度，主操作并入「新建」下拉）；
  - **#369（视觉样板作用域，`navSampleScope.ts`）** —— 通栏 72px → **64px**、页标题 22px → **20px/600**、标题色 `#0F172A` → `#161B22`。
- 二者合计把页头高度从 **260px 压到 84px**（-176px），再加通栏 -8px ⇒ 首排卡片顶 **423px → 239px**。
- 本包因此只交付 **① 可复现的实测证据 + ② 防回归守卫（e2e 数值断言）**，**零产品代码改动**。

> ⚠️ 与 `docs/nav/evidence/UI-V07.md` §2 第 14 项的关系：该行原为「⏳ 待 D 线实拍（结构推算）」。
> 本包**补齐了该实拍证据**，结论=**PASS**（详见 §5「对 UI-V07 的回填」）。

---

## 2. 采集环境（隔离栈，全部本包自起）

| 组件 | 地址 | 代码基线 | 说明 |
|---|---|---|---|
| 后端（uvicorn） | `http://127.0.0.1:18012` | `187ca568`（worktree `backend/`） | 指向 **5434 `qa_metadata_test_dev12`**（本包自建独立库）；`ENABLE_NAV_CENTERS/AI_APPLICATIONS/AI_APP_DESIGNER/AGENT_ORCHESTRATION=true`、`WIKI_VECTOR_SYNC_ENABLED=false`、`RATE_LIMIT_ENABLED=false`、`APP_ENV=development`；`JWT_SECRET` / `SECRET_KEY` 只存本机环境变量与 gitignore 的 `backend/.env`（**不入库、不入证据**） |
| 前端（vite dev）· 现状 | `http://localhost:5185` | `187ca568`（worktree `frontend/`） | `NAV_UI_BACKEND_URL=http://127.0.0.1:18012` |
| 前端（vite dev）· 改前对照 | `http://localhost:5186` | `f2e45d72`（`.worktrees/v13-dev12-before`） | **同一后端、同一数据库、同一账号、同一份合成数据**，只有前端代码不同 ⇒ 差值只可能来自代码 |
| 数据库 | 5434 `qa_metadata_test_dev12` | — | 本包自建（`CREATE DATABASE` + `alembic upgrade head` 至 `0234`）；**5433 `qa_metadata` 零写入** |

### 2.1 合成身份与数据（真实写库，非 mock）

- **合成 admin**：5434 测试库内 `users` 表（角色 `admin`），口令哈希在**测试库**内重置；口令只经环境变量传入，**不出现在本文件**。
- **合成演示数据**：3 个数据域（采购/质量/物流）+ 6 个业务对象（`DEV12OBJ01`…`DEV12OBJ06`，含长名、多域各 1 条），全部由本包在 5434 库内直接写入。
  ⇒ 卡片区有真实的 6 张卡片、真实的域名与「待完善」状态。

---

## 3. 复现命令

```sh
# ── ① 建隔离库（仅 5434；⛔ 禁止对 5433 qa_metadata 执行）──
PGPASSWORD=*** psql -h localhost -p 5434 -U qa_user -d postgres \
  -c "CREATE DATABASE qa_metadata_test_dev12;"
# 迁移：backend/.env 的 DATABASE_URL 指向该库后
cd backend && alembic upgrade head

# ── ② 起隔离后端（18012；避开 8000/18000）──
cd backend && SEED_ADMIN_PASSWORD='<本地合成口令>' RATE_LIMIT_ENABLED=false \
  python -m uvicorn app.main:app --host 127.0.0.1 --port 18012

# ── ③ 起隔离前端（现状 5185 / 改前对照 5186；避开 5173/5180/5182/5187/5199）──
cd frontend && NAV_UI_BACKEND_URL=http://127.0.0.1:18012 \
  npx vite --config e2e/vite.nav-ui-real.config.ts --port 5185 --strictPort

# ── ④ 采集（现状 ⇒ 期望 GREEN）──
cd frontend
NAV_UI_BASE_URL=http://localhost:5185 NAV_UI_USERNAME=admin NAV_UI_PASSWORD='<本地合成口令>' \
NAV_UI_SHA=187ca568 NAV_UI_SHOTS_DIR=shots/dev12-187ca568 \
NAV_UI_RUN_FILE=run-dev12-cardtop-187ca568.json \
npx playwright test -c e2e/v13-dev12.playwright.config.ts --workers=1 --reporter=list
# ⇒ exit 0（1 passed，≈8s）

# ── ⑤ 改前对照（f2e45d72 ⇒ 期望 RED，复现 423px）──
NAV_UI_BASE_URL=http://localhost:5186 … NAV_UI_SHA=f2e45d72 \
NAV_UI_SHOTS_DIR=shots/dev12-f2e45d72 NAV_UI_RUN_FILE=run-dev12-cardtop-f2e45d72.json \
npx playwright test -c e2e/v13-dev12.playwright.config.ts --workers=1 --reporter=list
# ⇒ exit 1（1 failed：Expected <= 260, Received 423）← **这就是 TDD 的 RED**
```

> 账号口令**只经环境变量传入**，不入仓库、不入本文件。

---

## 4. 实测结果（计算样式 + 截图）

### 4.1 逐视口首排卡片顶部

| 视口 | 改前 `f2e45d72` | **现状 `187ca568`** | Δ | 目标 ≤260 | 判定 |
|---|---|---|---|---|---|
| 1440×900 | 423px | **239px** | −184px | ≤260 | ✅ PASS |
| 1920×1080 | 423px | **239px** | −184px | ≤260 | ✅ PASS |
| 1280×800 | 423px | **239px** | −184px | ≤260 | ✅ PASS |
| 1024×768 | 423px | **239px** | −184px | ≤260 | ✅ PASS |
| 883×912（原型同尺寸对照） | 423px | **239px** | −184px | ≤260 | ✅ PASS |
| 390×844（移动档） | 507px | **321px** | −186px | 标准未对移动档给 260px 目标 | ℹ️ 记录（见 §4.3） |

> 390 档不套 260px：标准的 ≤260px 目标写明是「**1440 下**」的判定值；移动端另有「无遮挡 / 不裁切」判定（属 UI-V15-A 的 390 场景集）。
> 即便按同一数值口径看，390 也从 507px 降到 321px（−186px）。

### 4.2 垂直占用的来源拆解（1440，真实计算样式）

| 测点 | 改前 `f2e45d72` | 现状 `187ca568` | 变化来源 |
|---|---|---|---|
| 通栏高度 | 72px | **64px** | #369 样板作用域（`--header-height: 64px`） |
| 页头整体高度 `page-header` | 260px | **84px** | **#371 工具条合并为一行**（主因，−176px） |
| 工作区搜索框宽度 | 200px | **404.63px**（1440） | #371「宽搜索占剩余宽度」（同时收口 DEV-11） |
| 页标题字号 / 字重 | 22px / 600 | **20px / 600** | #369 样板作用域（收口 DEV-08） |
| 页标题色 | `rgb(15,23,42)` `#0F172A` | **`rgb(22,27,34)` `#161B22`** | #369 样板作用域（收口 DEV-15） |
| 工作区左内边距 | 24px | 24px | 不变（标准 20~24px） |
| 卡片列数 / 间距 | 3 列 / 14px | 3 列 / 14px | 不变 |

**页头 260px → 84px 的构成**：改前页头 = 标题行 + 「使用帮助」独占行 + 「新建/建模/列表卡片」行 + 「全部域 + 各域按钮」行 + 「搜索/状态/数量」行（**5 行**）；
改后页头 = 标题行（标题 + 操作 + 帮助 + 视角切换**同排**）+ 工具条**一行**（**2 行**）。

### 4.3 截图（整页，未裁切、未用局部组件图替代）

| 场景 | 改前 `f2e45d72` | 现状 `187ca568` |
|---|---|---|
| 1440×900 首屏 | `docs/nav/ui/shots/dev12-f2e45d72/DEV12_cardtop_1440x900_f2e45d72.png` | `docs/nav/ui/shots/dev12-187ca568/DEV12_cardtop_1440x900_187ca568.png` |
| 1920×1080 | `docs/nav/ui/shots/dev12-f2e45d72/DEV12_cardtop_1920x1080_f2e45d72.png` | `docs/nav/ui/shots/dev12-187ca568/DEV12_cardtop_1920x1080_187ca568.png` |
| 1280×800 | `docs/nav/ui/shots/dev12-f2e45d72/DEV12_cardtop_1280x800_f2e45d72.png` | `docs/nav/ui/shots/dev12-187ca568/DEV12_cardtop_1280x800_187ca568.png` |
| 1024×768 | `docs/nav/ui/shots/dev12-f2e45d72/DEV12_cardtop_1024x768_f2e45d72.png` | `docs/nav/ui/shots/dev12-187ca568/DEV12_cardtop_1024x768_187ca568.png` |
| 883×912 | `docs/nav/ui/shots/dev12-f2e45d72/DEV12_cardtop_883x912_f2e45d72.png` | `docs/nav/ui/shots/dev12-187ca568/DEV12_cardtop_883x912_187ca568.png` |
| 390×844 | `docs/nav/ui/shots/dev12-f2e45d72/DEV12_cardtop_390x844_f2e45d72.png` | `docs/nav/ui/shots/dev12-187ca568/DEV12_cardtop_390x844_187ca568.png` |

**运行记录（含逐视口 `metrics` 全量计算样式）**：
- `docs/nav/ui/run-dev12-cardtop-f2e45d72.json`（改前）
- `docs/nav/ui/run-dev12-cardtop-187ca568.json`（现状）

### 4.4 390 档剩余 321px 的构成（**不属本包范围，仅记录**）

390 下页头 166px = 标题行 + 「新建 / 使用帮助」行 + **视角切换行**（业务视角 / 技术视角）+ 窄屏工具条行。
其中「视角切换」在 390 是**独立一行**（1440 与标题同排），这属于 **DEV-07（双视角只一组）** 的整改范围：
二级栏与页头各有一组视角切换器（`perspective-switch` 与 `nav05-perspective-switcher`），
若按 DEV-07 收口为**只保留一组**并并入标题行，390 首排卡片顶还能再降一行（≈44px）。
**本包不动它**（DEV-07 属视觉收口包 / UI-V01 作用域，且会牵动二级栏结构）。

---

## 5. 对 `UI-V07.md` 的回填（补齐其 §2 第 14 项「待 D 线实拍」）

`docs/nav/evidence/UI-V07.md` §2 第 14 项原文：

> | 14 | **首排卡片顶部 ≤260px** | 页头从「3 行 + 工具条 3 段」压到「2 行」 ⇒ 垂直占用减少 ≈ 2×(32+12)px | 结构推算（见 §1）+ D 线实拍复核 | ⏳ 待 D 线实拍 |

**实测复核结果：✅ PASS（1440 实测 239px ≤ 260px）**，证据见本文件 §4。
⇒ UI-V07 §2 第 14 项可由「⏳ 待 D 线实拍」改为「✅ PASS（D 线实拍 239px，见 `DEV-12-card-top.md`）」。

---

## 6. 变更文件

**新增**
- `frontend/e2e/v13-dev12-cardtop.spec.ts` —— **DEV-12 数值防回归守卫**（真实浏览器 + 真实后端；逐视口读 `getBoundingClientRect().top`；
  断言 1440/1920/1280/1024/883 的首排卡片顶 ≤260px；390 只记录）。**这是本包唯一的「测试」交付物。**
- `frontend/e2e/v13-dev12.playwright.config.ts` —— 采集专用 Playwright 配置（固定浅色 / 中文 / DPR 1 / workers=1 / 不起 webServer 时指向隔离前端）。
- `docs/nav/evidence/DEV-12-card-top.md` —— 本文件。
- `docs/nav/ui/shots/dev12-f2e45d72/**`、`docs/nav/ui/shots/dev12-187ca568/**` —— 12 张整页实拍图。
- `docs/nav/ui/run-dev12-cardtop-f2e45d72.json`、`docs/nav/ui/run-dev12-cardtop-187ca568.json` —— 逐视口运行记录 + 计算样式实测。

**修改**
- `docs/nav/evidence/UI-V07.md` —— §2 第 14 项由「⏳ 待 D 线实拍」改为「✅ PASS（D 线实拍 239px）」；§7 剩余阻断表中该行改为已闭合；指向本文件。

**未改（刻意）**
- `frontend/src/**` —— **零产品代码改动**（现状已达标；不为「有产出」而改）。
- `frontend/src/i18n/*.ts` —— A 线独占，本包无新文案（无需补键）。
- `backend/app/**` —— 后端未改；只新增了本包**自己的** 5434 测试库与种子数据（不在仓库内）。

---

## 7. 验证命令与退出码

| 命令（`frontend/`） | 退出码 | 结果 |
|---|---|---|
| `npx playwright test -c e2e/v13-dev12.playwright.config.ts`（现状 `187ca568`，端口 5185） | **0** | **1 passed**（≈8s）⇒ GREEN |
| `npx playwright test -c e2e/v13-dev12.playwright.config.ts`（改前 `f2e45d72`，端口 5186） | **1** | **1 failed**：`Expected: <= 260 / Received: 423` ⇒ **RED 复现** |
| `npx vitest run src/tests/ui07BusinessObjectToolbar.test.tsx src/tests/ui07BusinessObjectPage.test.tsx src/tests/BusinessObjectPage.test.tsx src/tests/navSampleScope.test.tsx src/tests/navSampleScopeApply.test.tsx` | **0** | **5 files / 52 tests 全绿**（既有守卫，确认本包未动产品代码） |
| `npx tsc -b` | **0** | 类型通过 |
| `npx tsc -p e2e/tsconfig.json --noEmit` | 非 0（**既存**） | 本包新增 spec **无报错**；报错全在 `e2e/p1_08.spec.ts` 与 `e2e/v13-d03-ontology-class-card.spec.ts`（**既存**问题，非本包引入） |

**TDD 轨迹**：RED = 同一份 spec 在 `f2e45d72` 上失败（423px）；GREEN = 同一份 spec 在 `187ca568` 上通过（239px）。
本包**未改任何实现代码** ⇒ GREEN 由**已合入的 #369 / #371** 达成，本包交付的是**把该结论固化下来的守卫与证据**。

---

## 8. 风险与遗留

| 项 | 级别 | 说明 |
|---|---|---|
| 守卫依赖真实后端与合成身份 | 低 | `v13-dev12-cardtop.spec.ts` 需要 `NAV_UI_USERNAME` / `NAV_UI_PASSWORD` / `NAV_UI_BASE_URL`；与仓库既有实拍 spec（`v13-d01-before.spec.ts` 等）同款，**不进 CI**（CI 无 playwright 步骤），只作人工/专项复核用 |
| 240px 余量不大 | 中 | 现状 239px，距 260px 目标仅 **21px** 余量。任何让页头多出一行（约 32px + 12px 间距）的改动都会重新超标 ⇒ 结构守卫（`ui07BusinessObjectPage.test.tsx`「页头共两行」）与本包数值守卫**需同时看** |
| 1440 与 1920 同为 239px | 低 | 说明首排卡片顶**不随视口宽度变化**（页头高度与通栏高度恒定）⇒ 宽屏不会更差 |
| 390 档 321px 未收敛 | 低（不在本包范围） | 根因是 390 下「视角切换」独占一行（DEV-07 双视角两组问题），若收口为「只一组 + 并入标题行」可再降 ≈44px。**本包不动**（牵动二级栏结构，属 UI-V01 作用域） |
| 与 UI-V15-A 证据的关系 | 低 | UI-V15-A 的 423px 是**改前**基线（`f2e45d72`）；本包在**同一后端、同一数据、同一账号**下复现了 423px 并证明现状为 239px ⇒ 两份证据自洽，不冲突 |
| 未 push / 未合并 | — | 分支 `feat/v13-dev12` 仅本地提交，等控制器裁决 |

---

## 9. 下游接收人

| 接收人 | 需要处理 |
|---|---|
| **控制器** | ① 合并本分支（仅证据 + 守卫，零产品代码）；② 复核 §8「240px 余量只有 21px」是否需要把守卫阈值上移（例如把 260px 目标收紧成 250px 的内部红线，**标准值本身不改**） |
| **视觉收口责任包（UI-V01 作用域）** | §4.4 的 390 档 321px 与 **DEV-07（双视角两组）** 同源，建议一并收口 |
| **C 线 / D 线** | 本包的 `v13-dev12-cardtop.spec.ts` 可直接复用为后续「样板路由像素级复核」的通用守卫（改 `NAV_UI_SHA` / `NAV_UI_SHOTS_DIR` 即可采另一批） |
