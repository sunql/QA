# Q4-C04 · design（方案与边界）

> 任务书 §1/§2/§3 ⇒ 第一轮推广 + 四项核心检查点的实现选择与边界。

## 1　样式批次：复用 C02 机制，不新增机制

`navSampleScope.ts` 的既有结构不变，只加一条登记 + 一个启用 id：

```ts
// 登记（只归属，不决定启用）
"v34-data-center-app-center": [
  ...NAV_DATA_CENTER_PATH_PREFIXES,   // 13 个：/data-domains /kpi-catalog /kpi-governance /local-import
                                      // /ontology /ontology-properties /discovery-review /semantic-release
                                      // /features /entity-mapping /admin/feature-rules /data-quality /lineage
  ...NAV_APP_CENTER_PATH_PREFIXES,    // 6 个：/admin/ai-applications /procurement /agents
                                      // /agent-orchestrations /agent-tasks /research
],
// 启用
NAV_SAMPLE_SCOPE_ENABLED_BATCHES = [..., "v34-data-center-app-center"]
```

- 已在 v31/v32/v33 覆盖的 `/business-objects`、`/object-workbench`、`/applications`、`/home` 不重复登记（避免前缀归属二义）。
- 前缀匹配沿用 `exact || startsWith(prefix + "/")` ⇒ `/procurement-other`、`/agents-other`、`/research-other`、`/data-quality-other`、`/ontology-other` 不误命中（测试已断言）。
- **回退 = 从启用清单移除批次 id**（§5「仅关闭当前批次范围」）；前批不受影响（`evidence/05-scope-isolation.json` 实测未纳入路由仍 72/22）。
- 未纳入本轮的 `/chat`、`/documents`、`/datasource`、`/admin/*`（除 `/admin/feature-rules`、`/admin/ai-applications`）等留待 C05/C06 轮次。

## 2　局部导航不重复（V03–V06 检查点）

**问题**：`CenterSecondaryNav` 通过 `applicationWorkspace` 插槽把 `placement=workspace` 采购叶渲染进二级侧栏；同时 `ProcurementWorkspace`（页面内）渲染相同的一组叶 ⇒ **两套局部导航**；且 V03（设计中心）侧栏也混入采购叶。

**契约依据**：`docs/nav/contract.md` §4.2 步骤 6 / `docs/nav/evidence/NAV-03.md` §9：「workspace 叶保留在所属中心分组树中，**前端不渲染到二级侧栏**，只用于应用卡片与工作区局部导航/路由匹配」。

**做法**：
- `CenterSecondaryNav.tsx`：删除 `workspacePages` 计算与 `showWorkspaceSlot` 渲染块（含占位 `workspace-slot-placeholder`）；侧栏只渲染 `global` 叶与分组。
- `navigationSlots.tsx`：移除 `applicationWorkspace` 插槽字段与默认注册（`DEFAULT_NAVIGATION_SLOTS = {}`），删除不再使用的 `ApplicationWorkspaceSlot.tsx`。
- **局部导航唯一来源 = `ProcurementWorkspace` 的 `procurement-workspace-nav`**（有效叶、契约顺序、高亮、收藏、返回目录全部保留）；路由匹配 / 面包屑 / 中心默认入口 / 收藏权限语义不受影响（workspace 叶仍在导航树中）。
- 测试口径更新：`navigationWorkspaceSlot.test.tsx` 重写为「侧栏不重复渲染 workspace 叶」契约测试；`AppLayoutCenters.test.tsx` 的「占位/自定义槽」断言按新口径更新（不再有占位/侧栏局部导航）。这属于**按契约修正口径**，不是掩盖。

## 3　V03 模板对齐与设计面收口

- **模板**：`Typography.Title level=3` + 手写标题行 ⇒ 共享 `PageHeader`：
  - `title` = `aiApplications.title`（唯一 h1，20px/600/#161B22，作用域内）；
  - `actions` = 刷新 / 新建应用 / `HelpDrawer`（帮助入口与传统一样在标题行右侧）；
  - `toolbar` = 副标题；原「副作用边界」Alert（`ai-app-page-intro`）保留原位（UI-02 决定默认可见）。
- **运行者不可进入设计面**：`loadList`/`refreshAll` 捕获 **403** 后置 `authDenied=true`，页面只渲染 `PageHeader`（标题+副标题）+ 拒绝 Alert（`data-testid="ai-app-auth-denied"`），**不渲染**新建应用/刷新/帮助/详情/设计器与新建弹窗；服务端 `GET /ai-applications`、`/designer/catalog`、`/ai-applications/{key}` 保持 403（fail-closed，双层）。非 403 错误（超时/5xx/422）仍按原样显示错误 Alert 并可重试。
- 设计器打开态（V76）：`AiAppDesignerWizard` 原样复用；实测 Steps 在 1440/1920 下 `scrollWidth == clientWidth`（1042/1042、1522/1522）无裁切；关闭（取消）后 `dialog` 详情与「已选中」标签保留（页内状态保留）。

## 4　V04 / V05 / V06（及 V07）模板对齐

| 页面 | 改动 | 为什么 |
|---|---|---|
| V04 `ProcurementCopilotPage` | 原 `Space + h2` 标题区 ⇒ `PageHeader`（`title` 随场景切换；返回按钮「场景」入 `actions`） | 唯一 h1 + 20/600/#161B22；不改变 chat 布局（外壳该路由 `page-mode=chat` padding 0，页面自带 24 内边距） |
| V05 `ProcurementAgentCatalogPage` | 去掉外层 `padding:24`；标题 `PageHeader`；卡片 `Card` ⇒ `CardSurface`（名称消费 `--card-name-font-size`） | 外壳已提供 24 ⇒ 消除 48 双留白；卡片统一轻边框外观（UI-03 共享容器） |
| V06 `ProcurementPendingDeliveryPage` | 去掉外层 `padding:24`（含 403 分支）；标题/副标题 ⇒ `PageHeader` + toolbar | 同上；业务逻辑（筛选/分页/接口/`useTablePagination`）零改动 |
| V07 `ProcurementChasePage` | 补 `PageHeader`（标题复用 `applicationDirectory.leaf.chase`「催货管理」；刷新入 actions）；`common.action` ⇒ `common.actions` | 同批模板一致；消除 raw i18n key（不改 i18n） |

> 说明：V05/V06/V07 的页面均位于 `ProcurementWorkspace`（局部导航壳）内；外壳已给工作区 24px 内容边距，故页面根节点不再叠加 padding（符合 UI-01 §6.1「外壳独占页面内容边距」）。

## 5　不做 / 边界

- 不改 `frontend/src/i18n/*.ts`（全部复用既有键：`common.actions`、`applicationDirectory.leaf.chase` 等）。
- 不改 `App.tsx` 路由表、不改菜单种子/菜单持久化数据、不改迁移。
- 不改 5433（只读 SELECT 克隆到专用库）；不改共享栈容器/镜像；不启动/重建共享栈。
- 不改共用 SSOT（`UI-V15.md`、`UI-V15-G1-签认单.md`、`NAV-R07.md`、`02_四线派单与交付台账.csv`、`verify_nav_baseline.py`）与 CI 文件。
- 不改变权限语义（设计面 admin-only、催货写面 admin-only、隐藏项不可见 + 直达越范围提示 均按既有契约，不做放宽/收紧）。
- 未做的模板批量整改（V32 等数据页双留白/无 PageHeader、既有横向溢出、草稿 dev 噪音、跨路由筛选持久化）登记在 `verification.md` §7 / `UI-V14.md` §7。
