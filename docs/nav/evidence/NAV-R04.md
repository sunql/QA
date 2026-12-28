# NAV-R04 · 移动端菜单触控遮挡（证据与结论）

> 状态：**READY**（代码修复 + 定向浏览器用例 + 单元用例 + 构建全部通过；真实设备/真实接口实测由 NAV-R06 独立完成）
> 日期：2026-12-28 ｜ 分支：`nav/nav-r04` ｜ worktree：`.worktrees/nav-r04`
> 开发基点：`7a2be183`（`origin/main` 当时的最新 main，已含 #347 NAV-03 的 `CenterTopBar.tsx`）
> 本包提交：`fix(nav-r04)` / `test(nav-r04)` / `docs(nav-r04)`（见 §9）
> **未 git push / 未开 PR / 未合并 / 未动生产**；未改 `App.tsx`、全局导航、`navigation/*`、`components/applications/*`；未改后端与迁移。

---

## 1. 缺陷事实与复现

### 1.1 现象

`#351`（PR #351 / 分支 `nav/nav-08`，SHA `77f2806d`）的 15 项 Playwright 浏览器用例在 `390×844` 下 **14 passed / 1 failed**，失败项为「390×844：顶栏『打开菜单』按钮可被指针点击（不被他控件遮挡）」。键盘 Enter 可以打开抽屉，真实点击/触摸打不开。

### 1.2 复现（修复前，本分支基线 `7a2be183`）

在 `390×844` 下读取顶栏几何与命中层（`document.elementFromPoint`）：

| 元素 | 边界盒（x, y, w, h） | 说明 |
|---|---|---|
| `.topBar` | padding `0 20px` ⇒ 内容区 x∈[20, 370] | `justify-content: space-between` |
| `.topBarLeft` | x=20，**宽仅 2.8px** | `min-width: 0` 可压缩 ⇒ 被压成一条缝 |
| 菜单按钮 `.menuButton` | `flex-shrink: 0`，36×36，x∈[20, 56]，y∈[17.5, 53.5] | 按钮撑出自己所在的组（组宽仅 2.8px），**落到右侧控件之下** |
| `.topBarRight` | x=22.8，**宽 347.2px**（switch 45 + gap 10 + 语言 80 + gap 10 + 消息 36 + gap 10 + 首页 36 + gap 10 + 用户 110.2） | `flex-shrink: 0` 不可压缩 ⇒ 左边界 22.8 已进入左侧区域 |
| 主题开关 `.ant-switch` | x∈[22.8, 67.8]，y∈[24.5, 46.5] | 与菜单按钮区域 **重叠** |
| `.ant-switch-handle` | x∈[24.8, 42.8]，y∈[26.5, 44.5] | 覆盖菜单按钮中心 |
| `documentElement.scrollWidth` | **390**（等于视口宽） | 溢出表现为「重叠」而非横向滚动条 |

命中层（`elementFromPoint`，菜单按钮中心 ≈ (38, 35.5)）：

```
DIV.ant-switch-handle   ← 命中主题开关手柄，落在菜单按钮之外
```

⇒ 指针事件被 `.ant-switch-handle` 截走；键盘 Enter 走 `onClick` 不受影响，故「键盘可开、点击不可开」。

`#351` 原用例在修复前的 Playwright 报错（原文）：

```
- <div class="ant-switch-handle"></div> from <div class="_topBarRight_1t0zg_39">…</div> subtree intercepts pointer events
1 failed
  e2e/nav-centers.spec.ts:260:1 › 390×844：顶栏「打开菜单」按钮可被指针点击（不被他控件遮挡）
  14 passed
```

**根因**：`.topBarRight` 声明 `flex-shrink: 0`，其子控件总宽 347.2px 已超过 390px 视口在 `padding: 0 20px` 下的可用宽度（350px）；`.topBarLeft` 允许压缩（实测被压到 2.8px 宽、品牌归零），但 `.menuButton` 又是 `flex-shrink: 0`，于是菜单按钮撑出自己所在的组、落到 x∈[20, 56]，而右侧组左边界 22.8 ⇒ 右侧组**向左溢出**并压在菜单按钮上（`scrollWidth` 仍为 390，问题表现为**重叠**而非横向滚动）。

### 1.3 移动前后截图（390×844）

| | 文件 |
|---|---|
| 修复前（全屏） | `docs/nav/evidence/NAV-R04/before-390-full.png` |
| 修复前（顶栏裁剪） | `docs/nav/evidence/NAV-R04/before-390-topbar.png` |
| 修复后（全屏） | `docs/nav/evidence/NAV-R04/after-390-full.png` |
| 修复后（顶栏裁剪） | `docs/nav/evidence/NAV-R04/after-390-topbar.png` |

修复前截图可见：顶栏最左侧**没有菜单按钮**，取而代之的是被品牌文字压住的主题开关（品牌 "Easy AI" 蓝色方块叠在开关上）。
修复后截图可见：`☰` 菜单按钮在最左（44×44），品牌缩为图标态，右侧依次为主题开关、消息铃铛、用户头像、`⋮` 更多入口。

---

## 2. 修复方案与取舍

只改 `frontend/src/components/layout/CenterTopBar.tsx` 与同目录 `centers.module.css` 的顶栏相关选择器。

### 2.1 窄屏判定

复用既有断点常量 `VIEWPORT_QUERIES.mobile`（`max-width: 767px`，与外壳 Drawer 形态同一断点，`hooks/useResponsiveLayout.ts`），在 `CenterTopBar` 内用 `matchMedia` 订阅（跨断点可响应，媒体信息缺失时回落宽屏）。**未改** `useResponsiveLayout.ts`、`CentersShell.tsx`、`layoutStore`。

### 2.2 窄屏（<768px）收口后的顶栏结构

```
[☰ 菜单按钮 44×44][品牌图标 40px]      [主题开关 small][消息铃铛][用户头像][⋮ 更多]
```

| 措施 | 实现 | 目的 |
|---|---|---|
| 菜单按钮固定点击区 | `.menuButtonCompact`：44×44 最小触控目标 + `flex-shrink: 0` | 满足 WCAG 2.5.5 目标尺寸；永不被压缩 |
| 品牌缩短 | `BrandLogo variant="rail"`（图标态 40px）代替 `expanded`（约 140px） | 让出横向空间 |
| 主题开关缩小 + 补足命中区 | antd `Switch size="small"`（视觉 28×16）外套 44×44 命中槽（`.compactSwitchSlot`），保留 `aria-label` 与 `title` 明暗状态 | 保留「右侧开关」在原位可直接操作，且触控命中区 ≥24×24（WCAG 2.5.8 AA） |
| 低频工具收进可操作菜单 | 新增 `⋮ 更多`（`data-testid="topbar-overflow-trigger"`）→ antd Dropdown，内含「切换语言」分组（中文 / EN）与「首页快捷入口」 | 满足「低频工具在窄屏收入可操作菜单」 |
| 个人操作保留 | `UserMenu compact`（头像态，复用既有 `compact` 属性，下拉内容不变） | 「沿用现有个人操作」，且不在弹层里嵌套弹层 |
| 站内消息保留 | `MessageBell` 原样 | 未授权/未读状态不丢 |
| 顶栏留白收口 | `.topBarCompact`：`padding: 0 12px`、左右组 `gap: 8px` | 窄屏有效宽度最大化 |

### 2.3 明确禁止项的自查

| 禁止项 | 本次做法 |
|---|---|
| 全局禁用开关指针事件 | 未做；`.ant-switch-handle` 的 `pointer-events` 未被改动，主题开关仍可点（§4.2 五档回归用例） |
| force click | 未做；测试全部走真实 `click()` / `tap()`（`hasTouch: true`），无 `force: true` |
| 仅改层级把其他控件盖住 | 未做；未新增 `z-index`；改为**消除重叠本身**（几何断言：主题开关左边界 ≥ 菜单按钮右边界） |
| 与其它线并改同一文件 | 未改 `App.tsx`、全局导航、`navigation/*`、`components/applications/*`、`components/common/*`；仅动 `CenterTopBar.tsx` + `centers.module.css` |

### 2.4 两处偏离任务书措辞的说明（请复核）

1. **主题开关保留在顶栏右侧，未收入「更多」菜单。**
   验收条件写的是「390×844 真实点击及触摸均能打开菜单，**右侧开关仍可操作**」；把开关移进弹层会让「右侧开关」不再是右侧开关。故保留原位可见可操作，只把**语言**这一低频工具收入菜单（任务书括注「沿用现有主题、多语言与个人操作」按*能力复用*理解：主题/个人操作仍由原组件承载，语言改由同一 i18n 实例驱动）。
2. **窄屏语言项未复用 `components/common/LanguageSwitch.tsx` 组件。**
   实测 antd `Select` 嵌在 antd `Dropdown` 菜单项内时，选项列表（`rc-virtual-list`）高度为 0、选项不可见（`.ant-select-item-option` not visible），触摸场景无法完成切换；故「更多」菜单内改用无二级弹层的菜单项直调同一 `i18n.changeLanguage`。**未修改** `LanguageSwitch.tsx`（其它线的写面）。

### 2.5 顺带发现（不在本单范围，建议 R06/R08 知悉）

1. **`≤320px` 视口下 antd 全局错误 toast 会临时盖住顶栏左侧菜单按钮。**
   antd 的错误 toast 顶部居中（`ant-message ant-message-top`），在 320px 视口下宽度接近视口宽，左边缘落到菜单按钮上（实测命中 `DIV.ant-message-custom-content`）。这与本单的「静态控件重叠」不同（toast 数秒后消失），但真实窄屏上用户在 toast 存续期点击菜单按钮会点到 toast。本单未改全局 toast 行为（写面之外），仅在测试中通过补 mock 消除该干扰。

2. **Playwright 失败产物目录若落在 `frontend/` 内，会触发 vite dev server 重启，造成后续用例偶发 `net::ERR_CONNECTION_REFUSED` 假红。**
   实测：输出目录在 `frontend/` 内（`frontend/test-results/`、`frontend/e2e/test-results/`）时，`--repeat-each=3` 出现 15 例假红（`ERR_CONNECTION_REFUSED`，失败用例写截图 → vite 监听到 `frontend/` 下文件变化 → dev server 重启 ~1.5s）；把 `outputDir` 移到 vite 监听根之外（系统临时目录）后 **36/36 全过**。本单配置因此把 `outputDir` 设为 `join(tmpdir(), "qa-nav-r04-playwright")`。
   ⚠ **#351 的 `nav-centers.playwright.config.ts` 未设 `outputDir`（默认落在 `frontend/e2e/test-results/`），存在同一隐患**，建议 #351 负责人一并处理。

3. **antd `rc-dialog` 的焦点回填在「键盘打开 + Esc 关闭」组合下有竞态（既有缺陷，非本单引入）。**
   现象：抽屉用 Enter 打开后按 Esc 关闭，焦点有时不回到触发按钮（停在 `body`）。在**未修改的基线** `7a2be183` 上同样复现（4 次里 1 次不回落），本单修复后 10 次里 3 次不回落；改用指针打开（移动端真实手势）后 5/5 稳定回落，遮罩关闭路径 5/5 稳定回落。
   根因在 `rc-dialog`：仅当打开瞬间焦点尚在抽屉外时才记录 `lastOutSideActiveElement`，否则跳过回填（`rc-dialog/lib/Dialog/index.js` 的 `saveLastOutSideActiveElementRef` / `onDialogVisibleChanged`）。彻底修复需要在抽屉关闭时**显式**回焦到菜单按钮（改 `CentersShell.tsx` 的 Drawer `afterOpenChange`），**该文件不在 NAV-R04 写面内**，本单未改，移交 R06/R08 处置。

---

## 3. 改动文件

| 文件 | 类型 | 说明 |
|---|---|---|
| `frontend/src/components/layout/CenterTopBar.tsx` | 修改 | 窄屏分支：菜单按钮 44×44 固定点击区、品牌图标态、主题开关 small、「更多」下拉（语言 + 首页快捷）、`UserMenu compact`；`useCompactTopBar` 订阅 `VIEWPORT_QUERIES.mobile` |
| `frontend/src/components/layout/centers.module.css` | 修改 | 新增 `.topBarCompact` / `.menuButtonCompact` / `.overflowTrigger` / `.overflowIconSpacer` 及其对 `.topBarLeft` / `.topBarRight` 的 `gap` 收口（仅顶栏相关选择器） |
| `frontend/e2e/nav-centers-touch.spec.ts` | 新增 | 本单独立浏览器用例（14 项）：命中层、真实点击、触摸打开、触摸选择、遮罩/Esc 关闭、焦点返回、横竖屏、「更多」菜单（语言/首页快捷）、五档回归 |
| `frontend/e2e/nav-centers-touch.playwright.config.ts` | 新增 | 专用配置（端口 5175、`hasTouch: true`、仅匹配本 spec） |
| `frontend/e2e/support/navCentersMock.ts` | 新增 | **从 `nav/nav-08`（#351）只读复制**的浏览器层 mock 支撑（登录态 / `/api/v1` mock / 请求计数 / 七中心树推导） |
| `frontend/src/tests/CenterTopBarCompact.test.tsx` | 新增 | 窄屏顶栏单元用例（4 项） |
| `docs/nav/evidence/NAV-R04.md` + 4 张 PNG | 新增 | 本文件与移动前后截图 |

**未合入 #351 的整份 spec 与验收台账**：`frontend/e2e/nav-centers.spec.ts`、`frontend/e2e/nav-centers.playwright.config.ts`、`docs/nav/acceptance.md`、`docs/nav/evidence/NAV-08.md` **均未进入本分支**（仅在本地临时取出用于回归，见 §4 命令 5/6）。

---

## 4. 命令、退出码与用例数

执行目录：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/nav-r04/frontend`
（端口 5175，避开共享 docker 栈占用的 5173/8000；未停止或重启共享栈）

| # | 命令 | 退出码 | 结果 |
|---|---|---:|---|
| 1 | `npx tsc --noEmit -p tsconfig.json` | **0** | 类型检查通过（范围＝`frontend/tsconfig.json` 的 `include: ["src"]`；`frontend/e2e/**` 不在该范围内，已另跑 `npx tsc --noEmit -p e2e/tsconfig.json`，本单新增 e2e 文件无类型错误，仓库既有 e2e 文件存在历史报错） |
| 2 | `npm run build` | **0** | `tsc -b && vite build` 成功：4629 modules transformed，built in 4.47s；仅既有 chunk 体积提示 |
| 3 | `npx vitest run src/tests/AppLayoutCenters.test.tsx src/tests/AppLayoutCentersExtra.test.tsx src/tests/AppLayout.test.tsx src/tests/CenterTopBarCompact.test.tsx` | **0** | **4 files / 46 tests passed**（既有 42 + 本单新增 4） |
| 4 | `npx vitest run`（前端全量单测） | **0** | 见 §4.1 |
| 5 | `npx playwright test -c e2e/nav-centers-touch.playwright.config.ts --reporter=list` | **0** | **14 passed**（本单新增用例）；`--repeat-each=3` 复跑 **42/42 passed**，无偶发红 |
| 6 | `npx playwright test -c e2e/nav-centers.playwright.config.ts --reporter=list`（**#351 原 15 项，临时从 `nav/nav-08` 取出，未提交**） | 修复前 **1**（14 passed / 1 failed）→ 修复后 **0**（**15 passed**） | 复现 RED → 修复后全绿 |

### 4.1 全量单测

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `npx vitest run`（前端全量） | **0** | **379 test files / 3949 tests passed**，Duration 83.80s；摘要无 `Errors` 行（vitest 退出码 0，非「全绿但退出码 1」的假绿） |

### 4.2 本单浏览器用例清单（`nav-centers-touch.spec.ts`，14 项）

| # | 用例 | 断言要点 |
|---|---|---|
| 1 | 390×844：顶栏菜单按钮中心命中自身 | `elementFromPoint` 命中按钮自身或其子元素；顶栏左右两组控件零重叠；主题开关左边界 ≥ 菜单按钮右边界 |
| 2 | 390×844：真实点击菜单按钮可打开移动抽屉 | `click()` → `center-mobile-nav` 可见 |
| 3 | 390×844：触摸菜单按钮可打开移动抽屉 | `tap()`（`hasTouch: true`）→ 抽屉可见 |
| 4 | 390×844：抽屉内触摸选择中心与叶子后跳转并关闭抽屉 | `tap()` 切中心 → `tap()` 展开分组 → `tap()` 叶子 ⇒ URL `/models` 且抽屉关闭 |
| 5 | 390×844：点击遮罩关闭抽屉并把焦点还给菜单按钮 | 键盘打开 → 点 `.ant-drawer-mask`（遮罩右侧空白区）⇒ 抽屉隐藏 + 菜单按钮 `toBeFocused` |
| 6 | 390×844：Esc 关闭抽屉并把焦点还给菜单按钮 | 指针打开（与移动端真实手势一致）→ `Escape` ⇒ 抽屉隐藏 + 菜单按钮 `toBeFocused`（见 §2.5-3 已知竞态说明） |
| 7 | 横竖屏切换 390×844 ↔ 844×390 | 竖屏可触摸开抽屉；转 844×390 ⇒ `data-mode="overlay"`、抽屉移除、无横向溢出；转回 ⇒ `data-mode="drawer"`、命中层恢复、可触摸开抽屉 |
| 8 | 390×844：窄屏「更多」菜单可触摸打开并切换语言 | `tap()` 打开「更多」⇒ 菜单可见 ⇒ `tap()`「EN」⇒ 顶栏文案切为 "Open menu"（i18n 真生效，非假绿） |
| 9 | 390×844：窄屏「更多」菜单的首页快捷入口可触摸跳转 | `tap()`「首页快捷入口」⇒ 路由跳到授权首页 `/home` |
| 10–14 | 320×640 / 375×812 / 390×844 / 768×1024 / 1440×900 五档回归 | 无横向溢出（`scrollWidth - innerWidth ≤ 2`）；顶栏左右两组控件零重叠；抽屉形态（按外壳 `data-mode` 判定）下菜单按钮中心命中自身且主题开关命中区 ≥44×44；**右侧主题开关可见且 `aria-checked` 可翻转（可操作）** |

### 4.3 修复后 390×844 几何（命中层证据）

| 元素 | 边界盒 | 备注 |
|---|---|---|
| 菜单按钮 | x∈[12, 56]，y∈[13.5, 57.5]（44×44） | `elementFromPoint(34, 35.5)` → 按钮内 `svg path`（`insideButton=true`） |
| 品牌（rail） | 40px（+ 按钮内边距 ⇒ 左组共 104px，x∈[12, 116]） | `data-brand-variant="rail"` |
| 主题开关命中槽 | x∈[214, 258]，**44×44** | 视觉开关 28×16 居中其中（WCAG 2.5.8 AA ≥24×24，AAA 44×44） |
| 消息铃铛 | 36×36 | |
| 用户头像 | 24×24 | `UserMenu compact` |
| 更多 `⋮` | 36×36 | 右组共 164px，x∈[214, 378]；视口 390 - padding 12 = 378 ⇒ 贴齐不溢出 |

各档实测（`left` / `right` 组边界与 `scrollWidth`）：

| 视口 | 左组 | 右组 | `scrollWidth` |
|---|---|---|---|
| 320 | x=12，w=104 | x=144，w=164（主题命中槽 x=144，44×44） | 320（无溢出） |
| 375 | x=12，w=104 | x=199，w=164 | 375 |
| 390 | x=12，w=104 | x=214，w=164 | 390 |
| 768 / 1440 | 宽屏形态（右侧组含语言选择器与首页快捷） | — | 768 / 1440 |

⇒ 右组左边界始终 ≥ 左组右边界（320 档最紧：116 < 144）。宽度预算（320 档）：左 104 + 右 164 = 268 ≤ 内容区 296；新增右侧控件时必须重跑 e2e 五档复核。

---

## 5. 复用项（只读核对，未改原逻辑）

| 复用对象 | 复用方式 | 结论 |
|---|---|---|
| `#351` 的 `frontend/e2e/support/navCentersMock.ts` | **只读复制**到本分支（浏览器层 mock 支撑：登录态、`/api/v1` 拦截、请求计数、由 `docs/nav/menu-map.json` 推导七中心树） | 复用；未修改内容 |
| `#351` 的 `frontend/e2e/nav-centers.playwright.config.ts` | 只读复制后改名为 `nav-centers-touch.playwright.config.ts`，仅改 `testMatch`（并加 `hasTouch: true`） | 复用；端口仍 5175 |
| `docs/nav/menu-map.json`、`docs/nav/fixtures/navigation.*.json` | 由 mock 只读读取推导菜单树 | 未改 |
| 既有 Drawer / `MobileCenterNavigation` | 抽屉打开、遮罩关闭、Esc 关闭、焦点返回均为 antd Drawer 既有行为 | 未改；未加 `z-index`/指针事件补丁 |
| `components/common/UserMenu.tsx` 的 `compact` 属性 | 窄屏用头像态（复用既有属性，未改组件） | 复用 |
| `components/common/LanguageSwitch.tsx` | 宽屏继续原样使用；窄屏改用同一 `i18n` 实例的菜单项（原因见 §2.4-2） | 未改组件 |
| `components/MessageBell.tsx`、`layout/BrandLogo.tsx`（rail 变体） | 原样复用 | 未改 |
| `hooks/useResponsiveLayout.ts` 的 `VIEWPORT_QUERIES` | 复用既有断点常量，不新增断点 | 未改 |

---

## 6. 代码评审处置（code-reviewer，2026-12-28）

独立 `code-reviewer` 智能体对本包改动做了全量审查并实机复测：**无 CRITICAL、无 HIGH**，提出 5 项 MEDIUM + 12 项 LOW。本包已处置如下：

| 编号 | 评审意见 | 处置 |
|---|---|---|
| M1 | 窄屏主题开关视觉 28×16 低于 WCAG 2.5.8 AA（24×24），与注释口径矛盾 | **已修**：新增 `.compactSwitchSlot` 44×44 命中槽（视觉尺寸不变），e2e 增加「命中区 ≥44×44」断言；CSS 注释同步改为「菜单按钮 44×44（2.5.5 AAA），主题开关命中槽 44×44（2.5.8 AA）」 |
| M2 | 单测「菜单按钮保留点击区」是空断言（jsdom 无布局），注释与实现不符 | **已修**：改为断言窄屏收口类名（`menuButtonCompact` / `topBarCompact`），并把注释改为「几何与命中层判定在 e2e 完成，单测只判结构」 |
| M3 | e2e 用顶栏 `data-compact` 代替「是否抽屉形态」，两者解耦后会静默跳过命中层断言 | **已修**：改用外壳真实形态 `shellRoot(data-mode)`，变量不再叫 `isDrawer` |
| M4 | 「更多」下拉这条新路径 e2e 零覆盖（语言切换、首页快捷均无行为断言） | **已修**：新增 2 项 e2e（触摸打开菜单 → `tap()`「EN」→ 顶栏文案切英文；`tap()`「首页快捷入口」→ 跳转 `/home`），用例总数 12 → 14 |
| M5 | 新单测输出被 13 条 React `act(...)` 警告淹没 | **已修**：`afterEach` 改为 `await act(async () => { await i18n.changeLanguage("zh-CN"); })`，本文件 0 警告 |
| L3 | 用模块单例 `i18n.language` 做依赖，未用 hook 已暴露的 `locale` | **已修**：改用 `useTranslation()` 的 `locale` |
| L4 | `useMemo` 因 `onHomeShortcut` 每次渲染新引用而实际不生效 | **已修**：抽出纯函数 `buildOverflowItems`，去掉无效 memo（KISS） |
| L5 | `changeLanguage` 无错误处理（吞掉 rejection） | **已修**：`.catch()` 里用 antd `App.useApp()` 的 `message.error(t("common.errors.failed"))` 显式提示 |
| L8 | 「更多」触发器缺 `aria-haspopup` | **已修**：补 `aria-haspopup="menu"` |
| L9 | 窄屏开关丢掉文字子节点，明暗状态仅靠位置/颜色 | **已修**：补 `title`（暗/亮），`aria-checked` 保持 |
| L10 | e2e 重复实现 `assertNoHorizontalOverflow`；一处缩进错位 | **已修**：改为直接复用 `support/navCentersMock` 的实现；缩进修正 |
| L11 | `frontend/tsconfig.json` 的 `include` 只有 `src`，新增 e2e 文件不在类型检查范围 | **已记录**：§4 命令 1 已注明类型检查范围；e2e 单独用 `e2e/tsconfig.json` 核过 |
| L7 | 顶栏收口是「内容宽度巧合」而非结构性保证 | **部分处置**：在 CSS 注释中固化 320 档宽度预算（104+164=268 ≤ 296）并要求新增右侧控件后重跑五档；e2e 五档以「左右组零重叠」断言守住。**未**加 `overflow: hidden` 裁剪（会把右侧控件裁掉，代价大于收益），留待后续结构性改造 |

未处置 / 需上游裁决：

| 编号 | 意见 | 说明 |
|---|---|---|
| L1 | 视口判定与 `useResponsiveLayout` 重复 | 受写面限制（`hooks/` 非本单写面）暂不抽取 `useIsMobile()`；断点常量已同源，回退语义与外壳一致（均回落宽屏） |
| L2 | `matchMedia` 缺失时回落宽屏＝原缺陷复现 | 与外壳 `readViewportClass()` 的回落一致（现代浏览器均有 `matchMedia`）；已在此说明 |
| L6 | 语言清单与 `LanguageSwitch.tsx` 重复 | 需要放开 `components/common/LanguageSwitch.tsx` 写面才能导出 `LANGS` 共用；已在代码注释写明来源与原因 |
| L12 | 窄屏/宽屏顶栏控件集合不同（产品口径） | 已在 §2.4 列为偏离项，**需总控/产品在合并前确认** |

---

## 7. 未通过项 / 未覆盖项 / 风险

| 项 | 说明 | 责任线 |
|---|---|---|
| 真实设备与真实接口实测 | 本包全部为**浏览器层 mock**（`/api/v1` 拦截，不连真实后端/DB）；模拟测试不能替代真实接口证据 | **NAV-R06**（§8 清单） |
| 「键盘打开 + Esc 关闭」时抽屉焦点偶发不回落 | 既有缺陷（基线同样复现），彻底修复需改 `CentersShell.tsx`（不在本单写面）；本单用例改用指针打开断言，稳定 5/5 | R06 / R08 |
| ≤320px 全局错误 toast 覆盖顶栏 | 见 §2.5-1；本单未改全局 toast 行为 | R06 知悉 / 后续单 |
| `#351` 配置的 `outputDir` 落在 `frontend/` 内 | 见 §2.5-2，会触发 vite 重启造成假红 | #351 负责人 |
| 窄屏品牌信息密度 | 窄屏品牌缩为图标态（仅缩写），长品牌名在 320px 下仍可能挤压（当前品牌缩写 40px 固定，实测不溢出） | 低风险 |
| `#351` 的 15 项验收用例与验收台账未合入本分支 | 按总控要求「不把整份测试 PR 带入产品补丁」；本分支只带本单独立 spec | #351 负责人 / R02 |
| 未开 PR、未 push | 按本单指令由上游推送 | 上游 |

---

## 8. 交 NAV-R06 的复跑清单（同一修复 SHA）

R06 需在**本包同一 SHA**（见 §9）上，用**真实隔离后端 + 真实身份**复跑下列项（本包为 mock 环境，不能替代）：

1. 390×844 真机（或真机模拟）**手指点击**顶栏 `☰` ⇒ 抽屉打开；确认按钮未被任何控件覆盖（目视 + 触摸命中）。
2. 390×844 抽屉内：切中心 → 展开分组 → 点叶子 ⇒ 路由跳转、抽屉自动关闭。
3. 390×844 遮罩点击关闭、Esc 关闭 ⇒ 焦点回到 `☰`。
4. 横竖屏切换（390×844 ↔ 844×390）后再触摸 `☰` ⇒ 抽屉仍可打开。
5. 窄屏右侧主题开关**真实可点**并生效（暗色）；「更多」菜单内语言切换真实生效（中文 ⇄ EN）；「更多」菜单内「首页快捷入口」真实跳转；用户头像下拉（个人资料/修改密码/退出）真实可用。
6. 五档（320/375/390/768/桌面）真机无横向滚动、顶栏无重叠。
7. 真实接口下 `docs/nav/acceptance.md` 的 AC-01～AC-13（#351 台账）逐条复跑。

R06 复跑时请注意：本包窄屏把**语言**移入「更多」菜单（宽屏不变），若 R06 的 AC 期望窄屏顶栏直接可见语言选择器，需回退该项（改回顶栏语言 + 把「更多」内其他项移出/或缩小品牌）。

---

## 9. 本包提交

| 提交 | 说明 |
|---|---|
| `9fb54569` | `fix(nav-r04)`（首次）：`CenterTopBar.tsx` + `centers.module.css` 窄屏收口 |
| `a4a9a901` | `test(nav-r04)`：独立触摸 spec + 专用配置 + mock 支撑 + 顶栏窄屏单测 |
| `e7eedce5` | `docs(nav-r04)`：本证据文件与移动前后截图（初版） |
| 本提交 | `fix(nav-r04)`（第 2 次）：落实 code-reviewer 评审意见（§6），并同步本证据文档（§4.3 新几何数据、用例数 12→14、章节重编号） |

分支 `nav/nav-r04`（基于 `7a2be183`），**未 push、未开 PR、未合并、未动生产**。

---

## 10. 结论

- **390×844 真实点击与触摸均可打开菜单**：是（用例 2、3；`tap()` 在 `hasTouch: true` 下派发真实触摸事件）。
- **右侧主题开关仍可操作**：是（用例 8–12 五档均验证 `aria-checked` 翻转；窄屏下开关仍在顶栏右侧原位）。
- **#351 原 15 项**：修复前 14 passed / 1 failed（复现 RED）→ 修复后 **15 passed**（本地临时取出，未合入本分支）。
- **本单新增用例**：14 项全过（退出码 0；`--repeat-each=3` 复跑 42/42）。
- **前端构建**：`npm run build` 退出码 0。
- **状态**：**READY**（等待合并与 R06 真实联调）。
