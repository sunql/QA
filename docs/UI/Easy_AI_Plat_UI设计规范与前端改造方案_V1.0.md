# Easy AI Plat UI 设计规范与前端改造方案 V1.0

版本：V1.0 | 状态：设计基线（待实施验证）

工程：[QA-System](https://github.com/sunql/QA/tree/main/frontend)

## 1. 改造目标与原则

建立 Deep Space Blue 企业级设计体系，统一品牌、主题、导航、公共组件及业务页面。保留 React、现有业务 API、数据库、权限、国际化、主题持久化及 `/chat` 默认入口。对外名称 Easy AI Plat，内部部署标识 QA-System 不变。优先改造全局布局和主题，再逐步适配业务页面。

## 2. 当前前端代码分析

依据前述 main 分支源码分析：React 18.3、TypeScript 5.5、Ant Design 5.20、React Router 6、Zustand 4.5、Vite 5.4、ECharts 5.5、i18next、Vitest、Playwright。无需引入新框架。

| 文件（frontend/src 下） | 改造要求 |
|---|---|
| components/common/AppLayout.tsx | 拆分全局布局，替换固定200/80px侧栏 |
| components/common/ThemedRoot.tsx | 统一 AntD Token |
| theme/tokens.ts、cssVariables.ts | 扩展主题变量，逐项写入 |
| theme/chartTheme.ts | 适配图表色板 |
| stores/themeStore.ts、brandingStore.ts、authStore.ts | 保留现有机制 |
| api/menuConfig.ts、types/menuConfig.ts | 保留动态菜单接口和类型 |
| components/common/menuIcons.tsx | 复用图标映射 |
| App.tsx | 保留路由 |
| index.css、styles/dashboard.module.css | 整理全局及页面样式 |

## 3. 总体视觉设计规范

默认浅色工作区、深空蓝导航；暗色主题完整保留。磨砂玻璃仅用于临时浮层，不滥用光效。

| 用途 | Light | Dark（工作区） |
|---|---|---|
| 主色 | #2563EB | #60A5FA |
| 辅助色 | #0EA5E9 | #0EA5E9 |
| 一级导航 | #0B1730 | #070F20 |
| 二级导航 | #142541 | #142541 |
| 页面背景 | #F5F7FC | #0F172A |
| 卡片 | #FFFFFF | #17243A |
| 正文 | #0F172A | #F1F5F9 |
| 次级文字 | #475569 | #CBD5E1 |
| 辅助文字 | #64748B | #94A3B8 |
| 边框 | #E2E8F0 | #334155 |
| 用户消息 | #EAF2FF | #1E3A5F |

字号：品牌18px/600，页面标题24px/600，二级标题18px/600，卡片16px/500，菜单及正文14px，辅助12px，分组11px，指标28–32px。字体 Inter、苹方、微软雅黑、系统无衬线；数字等宽。间距4、8、12、16、20、24、32、40、48px。

## 4. 全局布局详细设计

```mermaid
flowchart LR
 A[72px 一级图标轨] --- B[240px 二级导航]
 B --- C[工作区]
 C --> D[64px TopBar]
 C --> E[Router Outlet]
```

外部留白16px，侧栏圆角20px，双层宽312px，菜单独立滚动，用户入口固定底部。悬停浮层覆盖工作区而不改变宽度。

| 分辨率 | 默认模式 |
|---|---|
| ≥1440px | 双层固定展开 |
| 1024–1439px | 图标轨，点击或悬停展开 |
| 768–1023px | 图标轨，点击覆盖面板 |
| <768px | Drawer |
| 全画布页面 | 图标轨，允许手动展开 |

## 5. 前端组件架构设计

```text
frontend/src/
  components/common/AppLayout.tsx
  components/common/ThemedRoot.tsx
  components/layout/
    AppShell.tsx
    FloatingSidebar.tsx
    ModuleRail.tsx
    SecondaryNav.tsx
    NavGroup.tsx
    NavItem.tsx
    BrandLogo.tsx
    UserDock.tsx
    TopBar.tsx
    BreadcrumbNav.tsx
    PageWorkspace.tsx
    MobileNavigation.tsx
    layout.module.css
  components/ui/
    PageHeader.tsx
    PageContainer.tsx
    SectionCard.tsx
    MetricCard.tsx
    StatusTag.tsx
    FilterBar.tsx
    EmptyState.tsx
    LoadingState.tsx
  navigation/
    navigation.types.ts
    navigationAdapter.ts
    routeMatcher.ts
    pageLayoutConfig.ts
  hooks/useMenuConfig.ts
  hooks/useResponsiveLayout.ts
  stores/layoutStore.ts
  theme/componentTokens.ts
  theme/layoutTokens.ts
  styles/layout.css
  styles/typography.css
  styles/motion.css
```

以上为目标目录；保留现有 pages、api、types、认证及品牌模块。

```tsx
export default function AppLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const menu = useMenuConfig();
  const layout = useResponsiveLayout();
  const active = resolveActiveNavigation(menu.sections, location.pathname);
  return (
    <AppShell mode={layout.mode}>
      <FloatingSidebar sections={menu.sections} loading={menu.loading}
        error={menu.error} onRetry={menu.reload}
        activeSection={active.section} activeItem={active.item}
        onNavigate={navigate} />
      <PageWorkspace mode={resolvePageLayout(location.pathname)}>
        <TopBar activeSection={active.section} activeItem={active.item} />
        <Outlet />
      </PageWorkspace>
    </AppShell>
  );
}
```

AppShell 管理空间；FloatingSidebar 组合导航；ModuleRail 切换模块；SecondaryNav 渲染授权子菜单；BrandLogo 读取品牌；UserDock 复用用户菜单；TopBar 管理面包屑和工具；PageWorkspace 管理滚动；MobileNavigation 管理 Drawer。菜单统一由 useMenuConfig 获取，子组件不重复请求。示例需集成 Props、imports 和现有逻辑后编译。

## 6. CSS 变量与主题管理设计

颜色由 tokens.ts 单一来源生成，ThemedRoot 和 CSS 变量共享。以下为目标浅色变量：

```css
:root {
 --color-primary: #2563eb;
 --color-primary-hover: #1d4ed8;
 --color-accent: #0ea5e9;
 --color-bg-base: #f5f7fc;
 --color-bg-container: #ffffff;
 --color-bg-hover: #f1f5f9;
 --color-border: #e2e8f0;
 --color-text: #0f172a;
 --color-text-secondary: #475569;
 --color-text-tertiary: #64748b;
 --color-success: #059669;
 --color-warning: #d97706;
 --color-error: #dc2626;
 --color-info: #0284c7;
 --nav-rail-bg: #0b1730;
 --nav-panel-bg: #142541;
 --nav-text: #b6c4d9;
 --nav-text-muted: #94a3b8;
 --nav-text-active: #ffffff;
 --nav-active-bg: #2563eb;
 --nav-hover-bg: rgba(255,255,255,.07);
 --nav-divider: rgba(255,255,255,.10);
 --layout-gutter: 16px;
 --rail-width: 72px;
 --nav-panel-width: 240px;
 --sidebar-width: 312px;
 --header-height: 64px;
 --menu-item-height: 42px;
 --menu-group-gap: 32px;
 --user-dock-height: 72px;
 --border-radius: 8px;
 --border-radius-lg: 12px;
 --radius-sidebar: 20px;
 --radius-menu-item: 8px;
 --shadow-sidebar: 0 8px 32px rgba(15,23,42,.12);
 --shadow-card: 0 2px 8px rgba(15,23,42,.04);
 --shadow-popover: 0 12px 40px rgba(15,23,42,.16);
 --motion-fast: 150ms;
 --motion-normal: 220ms;
 --motion-slow: 300ms;
 --motion-text-delay: 80ms;
 --motion-easing: cubic-bezier(.2,0,0,1);
 --z-header: 100;
 --z-sidebar: 200;
 --z-nav-popover: 300;
}
```

避免 document.documentElement.style.cssText 整体覆盖；保留 tokensToCssVars 兼容接口，清理时仅移除自有变量。

```ts
export function applyCssVarsToRoot(token: ThemeToken): void {
  if (typeof document === 'undefined') return;
  const vars = buildCssVariableMap(token);
  Object.entries(vars).forEach(([key, value]) => {
    document.documentElement.style.setProperty(key, value);
  });
}
```

```ts
import type { ThemeConfig } from 'antd';
import type { ThemeToken } from './tokens';
export function buildComponentTokens(token: ThemeToken): ThemeConfig['components'] {
  return {
    Button: { controlHeight: 36, borderRadius: 8, primaryShadow: 'none' },
    Card: { borderRadiusLG: 12, paddingLG: 20 },
    Input: { controlHeight: 36, borderRadius: 8 },
    Select: { controlHeight: 36, borderRadius: 8 },
    Table: { headerBg: token.colorBgBase, headerColor: token.colorTextSecondary,
      borderColor: token.colorBorder, cellPaddingBlock: 12, cellPaddingInline: 16 },
    Modal: { borderRadiusLG: 16 },
    Menu: { darkItemBg: '#142541', darkSubMenuItemBg: '#142541',
      darkItemColor: '#B6C4D9', darkItemSelectedBg: '#2563EB',
      darkItemSelectedColor: '#FFFFFF', darkItemHoverBg: 'rgba(255,255,255,.07)',
      itemHeight: 42, itemBorderRadius: 8, itemMarginBlock: 4 },
  };
}
```

ThemedRoot 中保留现有 locale、AntdApp、明暗 algorithm，传入 components: buildComponentTokens(token)，全局 fontSize 14，映射主色、背景、文字、边框、状态及圆角。以实际 AntD 版本类型检查为准。

## 7. 侧边栏详细交互设计

Logo 40×40px，图标点击区48×44px，图标20px，间距8px，右侧 Tooltip；一级模块对应后端 section，二级菜单对应 children。设置及用户入口固定底部。分组间距32px。

```css
.app-shell { display:flex; gap:var(--layout-gutter); padding:var(--layout-gutter); height:100vh; height:100dvh; box-sizing:border-box; overflow:hidden; background:var(--color-bg-base); }
.floating-sidebar { display:flex; flex-shrink:0; position:relative; width:var(--sidebar-width); min-height:0; border-radius:var(--radius-sidebar); background:var(--nav-panel-bg); box-shadow:var(--shadow-sidebar); transition:width var(--motion-normal) var(--motion-easing); }
.floating-sidebar[data-mode="rail"] { width:var(--rail-width); }
.module-rail { display:flex; flex-direction:column; flex:0 0 var(--rail-width); min-height:0; background:var(--nav-rail-bg); border-radius:var(--radius-sidebar) 0 0 var(--radius-sidebar); }
.secondary-nav { display:flex; flex-direction:column; flex:1; min-width:0; min-height:0; }
.nav-scroll-area { flex:1; min-height:0; overflow-y:auto; overflow-x:hidden; scrollbar-width:thin; }
.nav-group + .nav-group { margin-top:var(--menu-group-gap); }
.user-dock { flex-shrink:0; min-height:var(--user-dock-height); border-top:1px solid var(--nav-divider); }
.page-workspace { display:flex; flex-direction:column; flex:1; min-width:0; min-height:0; overflow:hidden; }
.page-scroll-area { flex:1; min-height:0; overflow:auto; }
.nav-flyout { position:absolute; inset-inline-start:calc(var(--rail-width) + 8px); top:0; bottom:0; width:var(--nav-panel-width); background:rgba(20,37,65,.94); border:1px solid rgba(255,255,255,.22); border-radius:16px; box-shadow:var(--shadow-popover); z-index:var(--z-nav-popover); }
@supports (backdrop-filter:blur(24px)) { .nav-flyout { background:rgba(20,37,65,.86); backdrop-filter:blur(24px); } }
@media(prefers-reduced-motion:reduce) { .floating-sidebar,.secondary-nav { transition:none; } }
```

```ts
import { create } from 'zustand';
import { persist } from 'zustand/middleware';
type SidebarMode = 'auto' | 'expanded' | 'rail';
interface LayoutState {
 sidebarMode: SidebarMode;
 setSidebarMode: (mode: SidebarMode) => void;
}
export const useLayoutStore = create<LayoutState>()(persist(
 set => ({ sidebarMode:'auto', setSidebarMode:sidebarMode=>set({sidebarMode}) }),
 {name:'easy-ai-layout-v1',partialize:state=>({sidebarMode:state.sidebarMode})}
));
```

仅持久化布局偏好；不保存权限菜单和临时状态。折叠时移除隐藏菜单焦点；220ms 展开、80ms 文字延迟；悬停离开延迟关闭；触屏点击；Esc 关闭、焦点恢复、键盘导航。

## 8. 菜单管理与权限映射设计

继续使用 GET /api/v1/menu-config 与 fetchMenuConfig()。后端授权为权威来源，禁止静态兜底和硬编码角色。

```ts
export interface MenuItem {
 code:string; labelKey:string; iconCode:string|null;
 sortOrder:number; permissionCode:string|null; roles:string[]; path:string|null;
}
export interface MenuSection extends MenuItem { children:MenuItem[]; }
export interface MenuConfig { version:string; sections:MenuSection[]; }
```

section.code/labelKey/iconCode/sortOrder 映射一级模块标识、名称、图标、排序；children 映射二级菜单；child.path 跳转；permissionCode、roles 原样保留；version 为配置版本。

| 建议模块 | 功能与现有路由 |
|---|---|
| AI Agent | 智能问答 `/chat`；Agent注册 `/agents`；运行 `/agents/run`；编排 `/agent-orchestrations`；任务 `/agent-tasks` |
| 业务语义 | 本体 `/ontology`；属性 `/ontology-properties`；发现审核 `/discovery-review`；业务对象 `/business-objects`；实体映射 `/entity-mapping`；语义发布 `/semantic-release`；图谱 `/graph` |
| 数据资产 | 数据源 `/datasource`；数据域 `/data-domains`；质量 `/data-quality`；指标目录 `/kpi-catalog`；指标治理 `/kpi-governance`；特征 `/features`；血缘 `/lineage` |
| 文档知识 | 文档 `/documents`；向量 `/vectors`；知识问答 `/wiki-chat`；Wiki词条 `/admin/wiki-pages`；导入 `/admin/wiki-import`；分类 `/admin/wiki-categories`；图谱 `/admin/wiki-graph` |
| 智能分析 | 研究 `/research`；历史 `/research/history`；供应商画像 `/supplier-360`；风险 `/supplier-risk`；报表 `/reports` |
| 采购应用 | Copilot `/procurement/copilot`；询价 `/procurement/rfq`；催交 `/procurement/chase`；待到货 `/procurement/pending-delivery`；知识 `/procurement/knowledge`；Agent `/procurement/agents`；绑定 `/procurement/bindings` |
| 业务流程 | 实例 `/workflow`；审批 `/workflow/approvals`；定义 `/workflow/definitions` |
| 系统管理 | 模型 `/models`；Embedding `/embeddings`；用户 `/admin/users`；角色 `/admin/roles`；组织 `/admin/organizations`；菜单 `/admin/menus`；配置 `/admin/system-config`；审计 `/admin/audit`；工具 `/admin/tools`；状态 `/status`；统计 `/usage` |

此表非全量迁移清单，Wiki 冲突、建议、覆盖率、链接管理及详情路由需完整保留。实际权限编码及分组须核对生产配置。

```ts
import type { MenuConfig, MenuSection } from '../types/menuConfig';
export function buildNavigation(config:MenuConfig):MenuSection[] {
 return [...config.sections].map(section=>({...section,
 children:[...section.children].sort((a,b)=>a.sortOrder-b.sortOrder)}))
 .filter(section=>section.children.length>0)
 .sort((a,b)=>a.sortOrder-b.sortOrder);
}
function normalizePath(path:string):string { return path.replace(/\/+$/, '') || '/'; }
export function isRouteMatch(pathname:string,menuPath:string):boolean {
 const current=normalizePath(pathname),target=normalizePath(menuPath);
 return current===target || (target!=='/' && current.startsWith(`${target}/`));
}
```

匹配授权菜单后按路径长度降序选最精确项；无匹配不错误高亮。详情路由可单独配置归属，但不得增加权限。适配器过滤空分组前须核查是否存在可直接访问的一级菜单。

加载骨架、失败重试、空菜单提示、切换用户清理旧菜单、权限调整重新获取、无效路由记录异常、403明确提示。RequireAuth 只证明登录守卫存在，细粒度路由及 API 权限须另行核查。菜单隐藏不是安全控制。

## 9. 全局公共组件设计

| 组件 | 规范 |
|---|---|
| PageHeader | 标题、说明、右侧操作 |
| PageContainer | 统一边距和最大宽度 |
| SectionCard | 12px圆角、20px内边距 |
| MetricCard | 名称、数字、图标、趋势 |
| FilterBar | 查询、重置、条件 |
| StatusTag | 状态颜色及文字语义 |
| EmptyState | 区分空数据、无权限、未配置 |
| LoadingState | 骨架屏 |
| Button | 主操作蓝色、次操作描边 |
| Table | 淡色表头、横向分隔、悬停高亮 |
| Modal | 16px圆角 |
| Drawer | 详情、编辑、辅助分析 |

```tsx
interface PageHeaderProps { title:string; description?:string; actions?:React.ReactNode; }
export function PageHeader({title,description,actions}:PageHeaderProps) {
 return <div className="page-header"><div className="page-header-info">
 <h1>{title}</h1>{description && <p>{description}</p>}</div>
 <div className="page-header-actions">{actions}</div></div>;
}
```

## 10. 不同业务页面的适配方案

| 模板 | 布局及要求 |
|---|---|
| Dashboard | 欢迎区、指标卡、趋势图、服务状态；新增概览须接真实接口及权限，暂不替换 /chat |
| Standard | 标题、操作、筛选、表格、分页；保留列及批量操作 |
| Canvas | 72px导航、左概念树、中画布、右属性检查器；ResizeObserver 更新图表，保护缩放拖拽 |
| Chat | 左历史、中对话/SQL/图表/报告、右证据；保护 chatStore、流式输出、恢复和用户清理 |
| Form | 配置分组卡、表单说明、操作区；复杂配置使用 Tabs/Drawer |

证据区仅展示真实返回的数据来源、文档引用、本体语义和工具执行信息。不得伪造统计、SQL、引用或推理过程。

```ts
export type PageLayoutMode = 'standard'|'dashboard'|'canvas'|'chat'|'form';
const PAGE_LAYOUTS:Record<string,PageLayoutMode> = {
 '/chat':'chat','/wiki-chat':'chat','/procurement/copilot':'chat',
 '/ontology':'canvas','/graph':'canvas','/lineage':'canvas','/admin/wiki-graph':'canvas',
 '/status':'dashboard','/usage':'dashboard',
 '/models':'form','/embeddings':'form','/admin/system-config':'form',
};
export function resolvePageLayout(pathname:string):PageLayoutMode {
 return PAGE_LAYOUTS[pathname] ?? 'standard';
}
```

详情页及深层路由适配时需扩展匹配逻辑；页面布局不承担权限判断。

## 11. 品牌体系改造

brandName/brandNameEn：Easy AI Plat；brandShortName：EA；brandTitle：Easy AI Plat · 企业智能平台；定位：企业级数据与知识智能平台 / Enterprise Intelligence Platform。复用 brandingStore 和 system_config；修改 branding/defaults.ts、index.html、favicon、登录页、侧栏Logo、用户中心及关于页（如有）。不全仓替换内部名称、容器、镜像或登录态 Key。

## 12. 开发实施计划

预计15–20个工作日（初估），一名前端主导，测试及业务人员配合。

| 工作包 | 工作 | 交付 |
|---|---|---|
| WP01 | 主题及变量 | Design Token |
| WP02 | AppLayout | 全局布局 |
| WP03 | 双层导航 | FloatingSidebar |
| WP04 | 动态菜单路由 | Adapter |
| WP05 | 响应式及状态 | Layout Store |
| WP06 | 公共组件 | UI组件库 |
| WP07 | Dashboard及列表 | 标准模板 |
| WP08 | 本体图谱血缘 | Canvas |
| WP09 | AI问答 | Chat Layout |
| WP10 | 品牌登录 | 品牌体系 |
| WP11 | 测试部署 | 测试报告及版本 |

第1周主题及侧栏；第2周菜单权限及公共组件；第3周业务页面；第4周品牌、测试及部署。UI V1.0 全局主题导航；V1.1 列表表单；V1.2 画布和AI工作区；V1.3 Dashboard及细节。各版本独立提交测试发布。

## 13. 测试及验收要求

- [ ] 全部现有路由可访问，授权菜单与改造前一致，无静态兜底。
- [ ] 菜单失败重试、空菜单、切换用户无残留。
- [ ] 一级二级联动、刷新、深层路由、前进后退高亮正确。
- [ ] 中英文、明暗主题、退出登录、修改密码正常。
- [ ] AI流式输出和会话恢复正常。
- [ ] 图谱缩放拖拽、表格、弹窗、Drawer正常。
- [ ] 无异常横向滚动、双滚动条及遮挡。
- [ ] 品牌动态配置、菜单管理正常。
- [ ] 16px留白、72/240px导航、20px侧栏圆角、42px菜单、32px分组、12px卡片、220ms动画、80ms延迟。
- [ ] WCAG AA正文对比度、键盘访问、减少动画模式。
- [ ] 1920×1080、1440×900、1366×768、1024×768、390×844验证。

复用 AppLayout.test.tsx、ThemedRoot.test.tsx、themeStore.test.ts、brandingStore.test.ts、authStore.test.ts、cssVariables.test.ts、chartTheme.test.ts、procurementPermissions.test.ts。新增 ModuleRail、SecondaryNav、navigationAdapter、routeMatcher、layoutStore、responsiveLayout、menuUserSwitch 单测及 navigation、theme-switch、permission-regression、responsive-layout E2E。

## 14. 开发及部署策略

```bash
git switch main
git pull --ff-only
git switch -c feat/easy-ai-plat-ui-v1
cd frontend
npm ci
npm run dev
# 完成开发后
npm run test
npm run build
npm run test:e2e
```

按仓库 Playwright 配置准备环境。第一阶段只发布前端镜像，沿用现有 Compose，保留原镜像回滚，不调整后端及 PG、Milvus、Neo4j、MinIO。菜单和品牌配置变更须备份并与前端同步回滚。

## 15. AI 编程工具开发任务说明

1. 记录 Git commit，盘点全部路由、权限编码、菜单及页面布局。
2. 基于现有 tokens.ts 升级科技蓝主题，保留暗色，统一 AntD、CSS、图表，修复根节点样式覆盖。
3. 保留 AppLayout 入口，拆分布局组件，实现悬浮双层导航及独立滚动。
4. 复用 fetchMenuConfig，完善路径边界、最长匹配、深层路由及用户切换，不硬编码角色。
5. 新增 layoutStore，支持固定展开、图标轨、悬停、移动 Drawer、键盘及焦点管理。
6. 复用 brandingStore，升级产品名、Logo、登录及标题，保留内部部署标识。
7. 更新单测，执行构建、权限及响应式回归。

第一阶段不得大规模重写业务页面。交付独立分支、修改文件清单、组件架构及变量说明、权限兼容检查、不同分辨率截图、测试结果、已知问题、部署及回滚说明。示例不是已验证的生产补丁。

## 16. 最终改造建议及待确认事项

```mermaid
flowchart TD
 A[产品体验层：Dashboard / AI问答 / 本体 / 数据治理] --> B[公共组件与布局层：导航 / 页面模板 / 公共组件]
 B --> C[统一设计体系层：Token / CSS变量 / 主题 / 品牌 / 动画]
```

先冻结主题、导航、顶部工具栏和菜单适配，再逐步升级业务页面。前述方案基于当时读取的 main 分支核心源码；未逐一核查全部页面、后端 RBAC 和生产菜单配置，未修改、编译或部署代码。菜单分组、目录、尺寸、断点及工期属于建议，统计数据为演示。实施前须核对实际代码和权限。本文为前述方案的 Markdown 整理版，交互式原型以静态结构及文字规范替代，非逐字转录。
