# Q4-C03 · design（方案与边界）

> 任务书 §1/§2/§3 ⇒ 三块差异的实现选择与「为什么」。

## 1　共用样式：复用 C02 批次机制，不新增机制

C02 已把样板作用域改为：

| 导出 | 职责 |
|---|---|
| `NAV_SAMPLE_SCOPE_BATCHES` | 批次 id → 路由前缀清单（**只登记归属**） |
| `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` | **启用清单**（单点修改处） |

本包新增：

```ts
export const NAV_APPLICATIONS_PATH_PREFIX = "/applications";
export const NAV_HOME_PATH_PREFIX = "/home";
// 登记表
"v33-applications-home": [NAV_APPLICATIONS_PATH_PREFIX, NAV_HOME_PATH_PREFIX],
// 启用清单
"v33-applications-home",
```

- **前缀匹配**沿用 C02 的 `exact || prefix/` ⇒ `/applications-other`、`/home-other` 不误命中
  （新测试已断言）。
- **`/procurement` 不进本批**：采购工作区（V04–V10）归 C04 应用中心轮次；本批只覆盖
  「应用目录（V69）与首页」。
- **回退**：从启用清单移除 `v33-applications-home` 即整体回到旧壳（§5 要求「仅回滚本包
  目录和首页适配，不改变菜单持久化数据」）。

## 2　应用目录（UI-V11）

### 2.1 布局：自适应网格（单卡不拉满整行）

- 旧实现：`<Space direction="vertical">` ⇒ 卡片占满 1068px 内容宽度；单卡在宽屏上被拉成
  长条，违背 V31 样板「轻边框卡片网格」与验收「单卡不拉满整行」。
- 新实现：`ApplicationDirectoryPage.module.css` 的 `.grid`
  `display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 14px;`
  与 V31 `BusinessObjectCardGrid.module.css` 同构（260px→本页取 280px 以容纳采购子页标签）。
- 各分区（已发布应用 / 采购协同 / 应用设计 / Agent 管理 / 研究分析）的卡片都进
  `.grid`，单卡只占一列（实拍：网格 1068px = 3 × 346.7px；单卡 346.7px）。
- 窄屏（390px）：网格自动退化为单列 342px，无横向溢出（实拍 `scrollWidth=390`）。

### 2.2 页头与卡片：对齐共享模板

- 页头改用共享 `PageHeader`：`title` 唯一 h1（消费 `--page-title-font-size` / `--page-title-color`）；
  `actions` = 帮助抽屉触发（与 V31 同位置）；`toolbar` = 副标题（沿用原副标题文案）。
- 卡片统一 `CardSurface`（UI-03 共享外观）：已发布卡、入口卡由 antd `Card` 改为
  `CardSurface`，采购卡已是 `CardSurface`；名称/正文/辅助分别消费
  `--card-name-font-size`（16px 作用域内）/ `--card-name-color` / `--card-body-font-size` /
  `--card-aux-font-size`，全局回退值仍为 14/14/13px。
- testid 全部保留（`application-directory-*`），既有 20+ 用例继续按原选择器核验。

### 2.3 工程文案清理（不改 i18n）

`frontend/src/i18n/*.ts` 是控制器专属 ⇒ **本包零 i18n 改动**：

- 入口卡原来渲染 `t(entry.descriptionKey)`（含「沿用原 … 页面」「ENABLE_AGENT_ORCHESTRATION
  开关控制」）⇒ 停止渲染该描述，只保留入口名 + 「进入」按钮；按钮的 `title`/`data-hint`
  也改为入口名（不再把开关名塞进 tooltip）。
- 已发布卡原来展示「应用标识：{appKey}」（内部稳定键）⇒ 移除该行；保留应用名、版本、
  应用说明与「进入应用」。
- 帮助正文原为工程说明（服务端运行目录/有效菜单授权叶推导）⇒ 改为 3 条操作步骤：
  1. 已发布应用 → 进入应用
  2. 采购协同 → 进入采购协同
  3. 应用设计 / Agent 管理 / 研究分析 → 进入
  文案全部由**既有键**拼装（`applicationDirectory.sections.*` / `*.enter`），不新增文案。

### 2.4 三态区分：未授权 / 空目录 / 加载失败

判定（在 `DirectoryContent` 内、且 `!isBusy && !hasError && !hasContent` 时）：

| 条件 | 渲染 | testid / 文案 |
|---|---|---|
| `leaves` 中**没有任何有效叶**（`visible !== false && code`） | 未授权空态 | `application-directory-unauthorized` + `appLayout.menuEmpty`（「暂无授权菜单」） |
| 有授权叶、但均不构成目录条目（如只有 `item.chat`） | 空目录空态 | `application-directory-empty` + `applicationDirectory.empty`（「暂无可用应用」） |
| 菜单/叶/已发布应用/编排请求失败 | 既有错误 Alert + 重试（**不显示空态**） | `application-directory-*-error` / 既有 testid |

- 语义依据：`navigation` 来源的叶已由服务端按「授权 ∩ 祖先可见 ∩ 开关」过滤 ⇒ 空数组
  就是「无授权」；legacy 来源同样来自真实菜单 ⇒ 空菜单即无授权。
- 不把「加载失败」当空结果：`hasError` 分支优先且互斥。

## 3　首页（UI-V13）

### 3.1 常用功能默认 8 项 + 展开/收起

- `FAVORITE_DEFAULT_VISIBLE = 8`（落在「6～8」区间上限）；展示 `codes.slice(0, 8)`。
- `codes.length > 8` 时渲染切换按钮（`data-testid="home-favorites-toggle"`，
  `aria-expanded`）：
  - 收起态：`chartExport.showAll`（「显示全部 {total} 项」）
  - 展开态：`chartExport.showTopN`（「只看前 {limit} 项」）
  - **复用既有键**（同上，i18n 零改动）。
- 收藏 ⭐ 的取消逻辑未改（仍以全量数组保存）；展开/收起仅是展示状态。

### 3.2 问答入口与标题

- `HomeGreetingBar` 右侧新增主按钮（`home-qa-entry`）：文案 `nav.centerShort.qa`
  （「智能问答」/「Q&A」）→ `navigate("/chat")`。不新增权限、不改路由。
- `.greetingName` 改消费 `--page-title-font-size`（回退 24px）与 `--page-title-color`
  （回退原正文色），并统一 `font-weight: 600` ⇒ `/home` 在样板作用域内与 V31 标题
  层级一致；暗色/未启用作用域时走原值。
- 「收藏与最近使用分开」既有实现已满足（常用功能卡 vs 近期提问卡），本包不改。

### 3.3 首页应用与目录同源（只核验）

两者共用 `useAiAppDirectory`（`useAiAppDirectoryStore` → `GET /me/ai-applications`）。
台账截图「首页空而目录可用」是**口径差异**：首页卡只展示已发布 AI 应用；目录还聚合
菜单授权入口（采购协同/设计/Agent/研究）。本包在真实页面同一身份下复核该解释，不
改首页口径（避免在两处重复建目录）。

## 4　帮助与风险提示（UI-V12）

- 公共组件 `HelpDrawer` 复用不改；本包只改目录帮助**正文**（操作步骤）与入口文案。
- 风险提示全部保留在原位置（不迁入帮助）：
  - 失败/无权：目录各请求错误 Alert + 重试、采购工作区 `out-of-scope` 警告、无权 Result；
  - 首页降级：待办不可用「需使用正式账号查看」、收藏保存失败 toast、应用加载失败重试；
  - 授权/删除/共享影响/表单校验：本包三块页面**均无**删除、共享写入、授权变更表单
    （这些入口在管理页，属 C04/C06 轮次），本包未改动其任何提示。

## 5　不做

- 不改 `frontend/src/i18n/*.ts`；
- 不改 `applicationDirectoryModel.ts` 的权限/开关裁决（fail-closed 口径保持）；
- 不改 `ProcurementWorkspace.tsx`、`AiApplicationsPage.tsx`（C04）；
- 不改 `docs/nav/evidence/*`、`02_四线派单与交付台账.csv`、`verify_nav_baseline.py`、
  `.github/` 与 CI 基线；
- 不处理 D-08（C05/U2）。
