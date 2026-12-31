# Q4-C06 · design（方案与边界）

> 任务书 §1/§2/§3 ⇒ 第三轮推广 + 核心检查点的实现选择与边界。

## 1　样式批次：复用 C02 机制，不新增机制

`navSampleScope.ts` 既有结构不变，只加一条登记（`NAV_CONFIG_OPS_SECURITY_PATH_PREFIXES` + 批次行）与一个启用 id：

```ts
export const NAV_CONFIG_OPS_SECURITY_PATH_PREFIXES: readonly string[] = [
  "/workflow",              // 覆盖 /workflow/definitions、/workflow/approvals
  "/datasource", "/dictionaries", "/admin/system-config",
  "/models", "/embeddings", "/admin/tools",
  "/graph", "/vectors", "/status", "/usage", "/ops-dashboard",
  "/admin/audit", "/admin/organizations", "/admin/users",
  "/admin/roles", "/admin/menus",
  "/profile", "/change-password",
];
"v36-config-ops-security": [...NAV_CONFIG_OPS_SECURITY_PATH_PREFIXES], // 登记（只归属）
NAV_SAMPLE_SCOPE_ENABLED_BATCHES = [..., "v36-config-ops-security"];   // 启用（单点）
```

- 前缀匹配沿用 `exact || startsWith(prefix + "/")` ⇒ `/models-other`、`/graph-other`、`/profile-other`、
  `/admin/roles-other`、`/change-password-other` 不误命中（测试已断言）。
- 前批 v31–v35 不重复登记、仍命中。
- **回退 = 从启用清单移除批次 id**（任务书 §5「仅关闭当前批次范围」）；前批不受影响。
- 本轮纳入后，`App.tsx` 的业务路由除 `/login` 外**全部**落入某个已启用批次。

## 2　模板对齐（PageHeader + 去双留白）

依据：V31 样板 & UI-01 的 `PageHeader`（唯一 h1；作用域内 `--page-title-font-size:20px`、`--page-title-color:#161b22`）；
外壳 `.workspaceScroll` 已给 24px 内容边距。C04/C05 已同口径对齐两轮。本轮只对齐改前缺失的 17 页，**全部复用既有 i18n 键（不改 i18n）**：

| 页面 | 标题键（既有） | 改动 |
|---|---|---|
| V48 `/workflow/definitions` | `workflowDefinition.title` | `<h2>` + 手写标题行 → `PageHeader`（help=`HelpDrawer` 原位迁入 help 槽；create/状态筛选/刷新入 `toolbar`）；去 `padding:24`；表格 `scroll.x=max-content` |
| V49 `/workflow` | `workflow.title` | `<h2>` → `PageHeader`（actions=提交/状态筛选/刷新）；去 `padding:24`；表格 `scroll.x` |
| V50 `/workflow/approvals` | `workflow.approvalsTitle` | 两分支（authBlocked/正常）`<h2>` → `PageHeader`；去 `padding:24`；表格 `scroll.x` |
| V52 `/dictionaries` | `dictionaryConfig.title` | 无标题 → `PageHeader`（actions=新增/刷新/只读提示）；去 `padding:24`；保留 Tabs |
| V53 `/admin/system-config` | `systemConfig.title` | 无标题 → `PageHeader`（actions=刷新）；去 `padding:24`；表格 `scroll.x` |
| V54 `/models` | `pages.modelConfig` | `Title level=4` + flex 标题行 → `PageHeader`（actions=刷新/新增模型）；表格 `scroll.x` |
| V55 `/embeddings` | `pages.embeddings` | 同上（actions=刷新/新增服务）；表格 `scroll.x` |
| V56 `/admin/tools` | `agentTools.title` | 无标题 → `PageHeader`（actions=新建/刷新）；去 `padding:24`；表格 `scroll.x` |
| V57 `/graph` | `menu.item.graph` | 无标题 → `PageHeader`（toolbar=Segmented/搜索/刷新，两分支）；表格 `scroll.x` |
| V58 `/vectors` | `menu.item.vectors` | 无标题 → `PageHeader`（title） |
| V59 `/status` | `appLayout.menu.status` | 无标题 → `PageHeader`（actions=刷新） |
| V60 `/usage` | `menu.item.usage` | 无标题 → `PageHeader`（actions=刷新） |
| V61 `/ops-dashboard` | `opsDashboard.title` | 无标题 → `PageHeader`（title；工具条 `OpsToolbar` 原样保留） |
| V63 `/admin/organizations` | `menu.item.adminOrganizations` | 无标题 → `PageHeader`（actions=新建/刷新；help=`HelpDrawer` 原位迁入 help 槽）；去 `padding:24` |
| V64 `/admin/users` | `menu.item.adminUsers` | 无标题 → `PageHeader`（actions=新建/刷新）；去 `padding:24`；列宽显式化 + `scroll.x=1210`（修 1440 溢出） |
| V67 `/profile` | `auth.profile.title` | Card `title/extra` → `PageHeader`（actions=修改密码）；Card 留正文 |
| V68 `/change-password` | `auth.changePassword.title` | Card `title` → `PageHeader`；Card `maxWidth:480`（去 `margin:24 auto` 自加空白） |

> V51 / V62 / V65 / V66 已有 `PageHeader`（UI-05 落地）—— **不改**（只回归）。
> `Title`/`Typography` 未再使用处已清理 import；tsc 0 错。

## 3　核心检查点（只核验/修差异，不改业务语义）

| 检查点 | 设计 / 实测机关 |
|---|---|
| 连接信息脱敏 | ① API 响应无 `password`/`api_key`/`secret` 字段（`evidence/02-probes.json` → `sensitiveFieldScan` 全空）；② `/system/status` 端点经 `ops_health/sanitize.sanitizeEndpoint` 脱敏（userinfo/query 已剥）；③ 数据源「测试连接」失败文案不回显口令（探针用合成口令发起真实失败连接，`passwordInResponse=false`，后端日志 0 命中）；④ 数据源/模型/Embedding 表单密码/密钥字段为 `Input.Password`（`type=password`） |
| 长参数和图表不撑破布局 | 长文本列 `ellipsis:true` + 表格 `scroll.x`（本地滚动不给页面横滚）；V60 图表 `echarts-for-react` 默认 `autoResize`，多视口实测 canvas 随视口缩放（`03-capture.json` → `V60_usage_chart_*`）；V51/V62/V66 五档视口无横滚（V66 修 Radio 换行后） |
| 筛选与时间清楚（V62） | 既有 UI-05 筛选（实体类型/动作/日期范围/操作人 + 更多筛选）；本轮修后端 500（`entity_id` 可空）使列表/详情真实可加载；空 `entityId` 渲染 `—` |
| 审计详情完整且无越权 | 展开行渲染 `beforeJson/afterJson`；`GET /audit*` 对非 admin 一律 403（探针 `q4c06_ops`/`q4c06_noauth` → 403） |
| 授权半选、禁用、保存反馈清楚、树可滚动（V63–V68/V72） | `MenuGrantModal` 既有半选/隐藏保留/脏确认；本轮：隔离库合成角色部分授权以实测半选（`indeterminate>0`）；树滚动（授权树 `maxHeight:50vh` 既有 + 组织树/菜单树补 `maxHeight:60vh; overflow:auto`）；保存反馈真实 toast（`V72_save_feedback`） |
| 普通用户不可访问管理入口 | `q4c06_noauth` 导航 0 叶（「暂无授权菜单」）；`q4c06_ops` 非 admin 调管理 API 全 403；直达 `/admin/*` 页无数据/被拒（不伪造成功） |
| 日志和错误不显示秘密 | 后端日志全文扫合成口令 0 命中；前端页面 `bodyContainsSecret=false`（`03-capture.json` 74+ 组）；API 响应 `secretHits=[]` |
| 隐藏/下线项保留不可见证据 | `item.changePassword`(V68)、`item.opsDashboard`(V61) 存量 `visible=false`：导航快照缺席 + 直达页截图 `hidden_*` |

## 4　后端最小缺陷修复（C06-D-05）

`audit_log.entity_id` 在 DB 上可空（`\d audit_log`：nullable），存量数据含 219 行 NULL（如 `research_checkpoint`）。
`AuditLogRead.entity_id: int` 必填 ⇒ 只要分页窗口覆盖到 NULL 行，`GET /audit` 整响应 500（V62 全不可用）。
修复：`app/domain/schemas.py` → `entity_id: int | None = None`；前端 `types/audit.ts` → `number | null`，
`AdminAuditPage` 对 null 用 `common.dash`（`—`）显示。**不动** 查询/筛选/权限/导出语义。
（属「缺陷先复现后最小修改」；复现见 `verification.md` §3.1。）

## 5　不做 / 边界

- 不改 `frontend/src/i18n/*.ts`；不改 `App.tsx` 路由表；不改菜单种子/持久化数据；不跑迁移。
- 不恢复隐藏菜单（V61 opsDashboard / V68 changePassword 存量隐藏保持隐藏）。
- 不改业务语义（权限、401/403、审计只读、工作流定义只在 DRAFT 可编辑等）。
- 不改共享栈 / 5433；不重建镜像；不批量迁移无关页面的分页模板（ModelConfig/Embedding/AdminTools/AdminUsers/AdminOrganizations 的硬编码分页仍是既有白名单欠账，登记为 concern，不在本轮扩大改动面）。
- 旧截图/旧 SSOT 零改写（新图落 `docs/nav/ui/shots/q4-c06/`；UI-V14.md 追加 §11 第三轮分表）。
