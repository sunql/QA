# UI-V07 · 样板搜索与操作栏（V31 业务对象页）

> 状态：**DONE（代码与测试交付）** ｜ 日期：2026-12-29 ｜ 责任线：C
> 任务书：`docs/1227/QA_NAV_UI_Harness_V1.3/任务/UI-V07_样板搜索与操作栏.md`
> 标准：`docs/1227/QA_NAV_UI_Harness_V1.3/视觉验收标准.md`「桌面样板判定 · 搜索」行
> 分支：`feat/v13-v07` ｜ 基线：`origin/main` = `d9f5f8f1`
> 代码提交：`8585abdd`（首版）+ `2adde15b`（评审修正）｜ 证据提交：见 §9
> ⚠️ 本包只交**代码 + 测试**；1440/390 实拍由 **D 线（UI-V15-A）**在同一候选上完成，本包不出图。

## 1. 改前 → 改后（结构）

| 项 | 改前 | 改后 |
|---|---|---|
| 工具条结构 | 三段独立换行的 `Space`（①新建/建模/视图 ②全部域+各域按钮 ③搜索+状态+总数） | **一行** `flex` 容器：左区=域选择+宽搜索，右区=状态/视图/数量 |
| 搜索宽度 | 固定 `width: 240` | **占剩余宽度**（`flex: 1 1 auto`，`min-width: 100px`），无 240px 硬编码 |
| 数据域 | 一排按钮（20 个域 ⇒ 撑成两行，首排卡片被推低） | **可搜索单选下拉**（`Select showSearch`，中文名 + 原始 code 都可搜） |
| 主操作 | 「新建业务对象」按钮 + 「新建对象并建模」按钮并列 | 合并为**「新建」下拉**（新建业务对象 + 建模向导两个条目） |
| 建模入口授权 | 无门槛（恒显示） | **独立授权**（`canModel` 单独判定，缺省沿用旧口径=显示；无维护权时独立成按钮） |
| 全部域 | 「全部域」按钮（无法清空） | 下拉 `allowClear` ⇒ **可清空**，清空回落全部域 |
| 状态/视图/数量 | 在第三段左侧 | **靠右**（`margin-left: auto` 的右区）；状态槽位 190px（≥旧实现的 180px ⇒ 「待完善（未绑本体类）」不截断） |
| 窄屏 | 三段全量铺开（390 下裁切） | <1024px：只留搜索 + **条数** + 「筛选」入口，域/状态/视图收进**筛选面板**（底部抽屉） |
| 输入框圆角 | antd 主题 token | 显式 `var(--border-radius, 8px)`（全局 token 已是 8px） |

## 2. 验收逐项（预期 / 实际 / 证据 / 结果）

| # | 预期 | 实际 | 证据 | 结果 |
|---|---|---|---|---|
| 1 | **1440 下标题与搜索共两行** | 页头 `data-testid="page-header"` 只有 2 个子节点：`headingRow`（标题+操作）+ `toolbar`（搜索行）；工具条行只有 2 个子节点（左区/右区） | `ui07BusinessObjectToolbar.test.tsx` ›「1440：标题与操作一行、搜索一行（页头共两行）」 | ✅ PASS |
| 2 | **20 个域不增加行数** | 域不再渲染成按钮（行内 `queryAllByRole("button")` 长度 = 0），只有 1 个 `bizobj-domain-select`（可搜索单选）；候选项 21 条（全部域 + 20 域） | `ui07BusinessObjectToolbar.test.tsx` ›「20 个数据域不铺成一排按钮（可搜索单选下拉），行数不变」 | ✅ PASS |
| 3 | **仅新建（无建模权）** | `canMaintain=true, canModel=false` ⇒ 下拉里只有「新建业务对象」，无建模条目 | `ui07BusinessObjectToolbar.test.tsx` ›「仅新建（无建模权）：下拉里只有「新建业务对象」」 | ✅ PASS |
| 4 | **仅建模（无维护权）** | `canMaintain=false, canModel=true` ⇒ 不出现「新建」下拉，只留 `bizobj-modeling-button` | `ui07BusinessObjectToolbar.test.tsx` ›「仅建模（无维护权）：不出现「新建」，只留建模入口」 | ✅ PASS |
| 5 | **无写权限** | 无维护权 ⇒ `bizobj-new-menu` 不存在（页面级：非 admin 身份实测）；只读提示 `nav05-business-object-readonly` 仍在；搜索/筛选仍可用 | `ui07BusinessObjectPage.test.tsx` ›「无写权限：「新建」入口整个不出现（只读提示仍在），建模入口按现有口径保留」；`BusinessObjectPage.test.tsx` ›「非 admin 看不到写入口」；`dataPerspective.test.tsx` ›「非 admin 业务视角保持只读」 | ✅ PASS |
| 6 | **零结果** | 显示真实空态文案 + `ont01-total` 为「共 0 个」（加载中/出错时**不显示**条数，避免假零） | `ui07BusinessObjectPage.test.tsx` ›「零结果：显示真实空态与零计数（不是假零）」 | ✅ PASS |
| 7 | **390 下无裁切（窄屏收进筛选面板）** | `mobile` 档：行内只剩搜索 + 条数 + 「筛选」入口；域/状态/视图**不在行内**；点开后 3 个控件都在抽屉内 | `ui07BusinessObjectToolbar.test.tsx` ›「窄屏只留搜索 + 条数 + 筛选入口，筛选控件收进面板」 | ✅ PASS |
| 8 | **宽搜索占剩余宽度（无 240px）** | 运行期无 240 内联样式；CSS `.searchSlot { flex: 1 1 auto }`；源码与样式均无 `240` 宽度硬编码 | `ui07BusinessObjectToolbar.test.tsx` ›「搜索框不再固定 240px（宽搜索占剩余宽度），圆角沿用全局 8px」（含 CSS 源级守卫） | ✅ PASS |
| 9 | **输入框圆角 8px** | CSS 显式 `border-radius: var(--border-radius, 8px)`（全局 token 实测 = 8px） | `ui07BusinessObjectToolbar.test.tsx` ›「…圆角沿用全局 8px」中的圆角断言；`src/theme/cssVariables.test.ts` 既有断言 | ✅ PASS |
| 10 | **全部域可清空** | 点清空图标 ⇒ `onDomainChange("")` ⇒ 回落全部域（页面级：URL 的 `domain=` 参数被去掉，结果集不再按域收窄） | `ui07BusinessObjectToolbar.test.tsx` ›「全部域可清空：清空后回落到全部域」；`ui07BusinessObjectPage.test.tsx` ›「全部域可清空：清空后 URL 去掉 domain 筛选并回落全部域」 | ✅ PASS |
| 11 | **状态 / 视图 / 数量靠右** | 右区含状态选择 + 列表/卡片切换 + `ont01-total` | `ui07BusinessObjectToolbar.test.tsx` ›「一行容器：域选择 + 宽搜索在左，状态 / 视图 / 数量在右」 | ✅ PASS |
| 12 | **保留代码与名称检索** | 输入「supplier」「供应商」都能命中；无匹配时空态 | `ui07BusinessObjectPage.test.tsx` ›「检索保留代码与名称两条路径（不区分大小写）」 | ✅ PASS |
| 13 | **重置与分页语义不变** | 换筛选 ⇒ URL 写 `domain=...` 且旧 `page=3` 被重置 | `ui07BusinessObjectPage.test.tsx` ›「换筛选 ⇒ 回第 1 页（重置与分页语义不变）」 | ✅ PASS |
| 14 | **首排卡片顶部 ≤260px** | 页头从「3 行 + 工具条 3 段」压到「2 行」⇒ 垂直占用减少 ≈ 2×(32+12)px | 结构推算（见 §1）+ **D 线实拍复核：1440 实测 239px ≤ 260px**（`docs/nav/evidence/DEV-12-card-top.md` §4） | ✅ PASS（D 线实拍回填，2026-12-29） |
| 15 | **无死键泄漏到界面** | 新键缺失时按当前语言回落（中文「新建」/ 英文「Create」），界面不出现裸 key；用 `i18n.exists` 判存在 ⇒ 缺键不刷开发控制台 | `ui07BusinessObjectToolbar.test.tsx` ›「i18n 缺键时按当前语言回落（界面不出现裸 key）」 | ✅ PASS |

> ⚠️ 第 14 项原按任务书 §5「缺证据保持待验」：像素级首排卡片位置需 D 线实拍确认，本包只交结构。
> **2026-12-29 已由 DEV-12 包实拍回填**：1440 实测 239px ≤ 260px ⇒ PASS（证据：`docs/nav/evidence/DEV-12-card-top.md`）。

## 3. 变更文件

**新增**
- `frontend/src/pages/business-object/BusinessObjectToolbarActions.tsx` —— 「新建」下拉 + 建模单独授权（与标题同排）。
- `frontend/src/pages/business-object/BusinessObjectToolbarActions.module.css` —— 菜单条目说明气泡覆盖整行。
- `frontend/src/pages/business-object/BusinessObjectToolbar.module.css` —— 单行布局 / 弹性搜索 / 面板竖排。
- `frontend/src/pages/business-object/businessObjectToolbarText.ts` —— 新文案（i18n 键 + 双语兜底，见 §5）。
- `frontend/src/pages/business-object/useNarrowViewport.ts` —— 窄屏判定（复用 `hooks/useResponsiveLayout` 断点）。
- `frontend/src/tests/ui07BusinessObjectToolbar.test.tsx` —— 本包**组件级**测试（13 例）。
- `frontend/src/tests/ui07BusinessObjectPage.test.tsx` —— 本包**页面级**测试（6 例）。

**修改**
- `frontend/src/pages/business-object/BusinessObjectToolbar.tsx` —— 重写为单行工具条（域可搜索单选 + 宽搜索 + 右区；窄屏形态抽成 `NarrowToolbar`）。
- `frontend/src/pages/BusinessObjectPage.tsx` —— 主操作移到标题行；工具条只留搜索/筛选。
- `frontend/src/tests/businessObjectUsability.test.tsx`、`frontend/src/tests/BusinessObjectPage.test.tsx`、
  `frontend/src/tests/dataPerspective.test.tsx`、`frontend/src/pages/__tests__/ont_01.test.tsx`
  —— **机械适配**（写入口从按钮变下拉、域筛选从按钮变下拉），断言语义未放松。

**未改（越界即违约）**
- `frontend/src/i18n/*.ts`（A 线独占）—— 新文案走兜底 + §5 清单。
- `frontend/src/pages/business-object/BusinessObjectCardGrid.tsx`（B 线在改卡片契约）。

## 4. 验证命令与退出码

| 命令（`frontend/`） | 退出码 | 结果 |
|---|---|---|
| `npx vitest run src/tests/ui07BusinessObjectToolbar.test.tsx src/tests/ui07BusinessObjectPage.test.tsx src/tests/businessObjectUsability.test.tsx` | 0 | 3 files / 38 tests 全绿 |
| `npx vitest run src/tests/BusinessObjectPage.test.tsx src/tests/dataPerspective.test.tsx src/pages/__tests__/ont_01.test.tsx` | 0 | 全绿（适配后） |
| `npx vitest run`（全量） | 0 | **402 files / 4184 tests 全绿** |
| `npx vitest run --coverage` | 0 | 阈值达标：lines 90.84% / **functions 84.08%** / branches 83.44% / statements 90.84%（门槛 80%） |
| `npx tsc -b` | 0 | 类型通过 |
| `git diff --check` | 0 | 无空白问题 |
| `npm run lint` | — | **无法执行**：仓库无 `eslint.config.*`（ESLint 10 要求 flat config），属**既存**问题，非本包引入 |

新增文件覆盖率（functions）：`BusinessObjectToolbar.tsx` 87.5% ｜ `BusinessObjectToolbarActions.tsx` 100% ｜
`businessObjectToolbarText.ts` 100% ｜ `useNarrowViewport.ts` 100%（lines 80%，未覆盖的是旧 Safari 的
`addListener` 回退分支）。

## 5. 需要控制器补的 i18n 键（A 线独占翻译文件，本包未改）

| 键 | zh-CN | en-US | 备注 |
|---|---|---|---|
| `businessObject.newMenu` | 新建 | Create | 「新建」下拉触发按钮；**已入字典**（控制器 2026-12-29 补，见 #369） |
| `businessObject.filters.openPanel` | 筛选 | Filters | 窄屏「筛选面板」入口与抽屉标题；**已入字典**（同上） |

补键位置：`frontend/src/i18n/zh-CN.ts` → `businessObject`（顶层与 `filters` 内），`frontend/src/i18n/en-US.ts` 同构。

> **已闭合（控制器 2026-12-29）**：两个键已写入中英字典，临时双语兜底文件
> `frontend/src/pages/business-object/businessObjectToolbarText.ts` 随之**删除**
> （文案单一事实源 = 字典；#369 已合入）。

## 6. 权限口径（未引入新授权判定）

- 写入口可见性**只**由既有的 `canMaintainObjects`（= 角色含 `admin`，与服务端 `requireObjectMaintenance` 同口径）决定。
- 建模入口**独立授权**：`BusinessObjectToolbarActions` 的 `canModel` 单独判定；页面侧**显式传 `canModel`**，
  值沿用**改动前口径**（建模向导入口此前不按维护权隐藏，`ObjectWorkbenchListPage` 同款）。
  ⇒ 非 admin 仍可见「新建对象并建模」——这是**改前既有行为**，本包未新增授权判定，也未收窄。
  若需按只读收口，请控制器指定授权来源后再改 `BusinessObjectPage.tsx` 的这一处。
- 无维护权时「新建」下拉**整个不出现**（不给必然 403 的入口），搜索/筛选/只读提示不受影响。

## 7. 剩余阻断 / 待办

| 项 | 责任 | 说明 |
|---|---|---|
| ~~1440/390 实拍与像素级复核（第 14 项、圆角、卡片顶部 ≤260px）~~ | **D 线（UI-V15-A）** | **已闭合（2026-12-29，DEV-12 包）**：1440/1920/1280/1024/883 实测首排卡片顶 **239px ≤ 260px**；见 `docs/nav/evidence/DEV-12-card-top.md`。390 实测 321px（移动档另有判定） |
| `businessObject.newMenu` / `businessObject.filters.openPanel` 入字典 | 控制器（A 线） | ✅ **已闭合**（2026-12-29，#369）：两键已入字典，兜底文件已删 |
| 建模入口在只读身份下的显隐 | 待控制器裁定 | 见 §6；改前既有口径，非本包引入 |
| 卡片状态/责任字段契约 | B 线（UI-B03） | 本包不碰卡片；工具条只消费既有 `ont01-total` |
| `npm run lint` 不可用 | 仓库级 | 缺 `eslint.config.*`（既存），与本包无关 |

## 8. 下游接收人

- **D 线（UI-V15-A 实拍）**：按本文件 §2 的 15 项与 §1 结构表核对 V31 路由的 1440 与 390 视口；
  同视口前后图由 D 线出（禁止以局部组件截图替代整页）。
- **控制器**：合并本分支后统一补 §5 的两个 i18n 键；转交时保留 §6 的权限口径说明。

## 8.5 代码评审处理记录（内部 code-reviewer 复核）

| 级别 | 意见 | 处理 |
|---|---|---|
| HIGH | 状态筛选槽位 140px 会截断「待完善（未绑本体类）」（旧实现 180px） | ✅ 已改 190px；域选择槽位 200 → 240px |
| MEDIUM | 窄屏把「共 N 个」只藏在面板里 | ✅ 条数移到窄屏行内 |
| MEDIUM | `canModel` 从未接线 ⇒「独立授权」只是名义 | ✅ 页面侧显式传 `canModel` 并注明沿用改前口径（**不新增授权判定**，见 §6） |
| MEDIUM | i18n 缺键每次渲染 `console.warn` | ✅ 改用 `i18n.exists` 判存在再取值 |
| MEDIUM | `useNarrowViewport` 另挂 resize 监听 ⇒ 与仓库 hook 重复 | ✅ 只留断点 media 监听，并补旧 Safari `addListener` 回退 |
| MEDIUM | 工具条主函数 80 行 > 50 | ✅ 窄屏形态抽成 `NarrowToolbar` |
| MEDIUM | 测试断言依赖 antd 内部类名 / document 级下拉查询 | ✅ 下拉按**文案**定位；读源码改 `?raw` / `node:url`（与运行目录无关） |
| MEDIUM | `items.push` 原地改数组（违反不可变） | ✅ 改为展开拼装 |
| LOW | 菜单说明气泡只覆盖文字 | ✅ 菜单标签 `display: block` 覆盖整行 |
| LOW | 圆角规则覆盖到无边框的内层 `.ant-input` | ✅ 只作用于 `.ant-input-affix-wrapper` |
| LOW | 窄屏筛选入口缺 `aria-haspopup` | ✅ 补 `aria-haspopup="dialog"` |
| LOW | 测试文件 543 行 | ✅ 拆成组件级 + 页面级两个文件 |

## 9. 提交记录

| 提交 | 内容 |
|---|---|
| `8585abdddf3c41334d0b888a14457377010c1594` | `feat(ui-v07): V1.3 样板搜索与操作栏……` —— 首版代码 + 测试 |
| `2adde15b` | `fix(ui-v07): 评审意见修正……` —— 状态槽位不再截断、窄屏留条数、i18n 缺键不刷控制台、测试拆分 |
| 本文件所在提交 | `docs(nav): UI-V07 样板搜索与操作栏证据记录` —— 仅本证据文件 |

- 分支 `feat/v13-v07`：**未 push、未开 PR、未合并**（按任务书 §6「失败退 C」与总控「禁止自行合并」）。
- 复现基线：`git checkout feat/v13-v07 && cd frontend && npm ci && npx vitest run --coverage`。
