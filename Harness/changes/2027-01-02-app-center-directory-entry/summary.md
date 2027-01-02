# 变更：app-center-directory-entry

- **日期**：2027-01-02
- **作者**：Claude
- **Phase**：七中心外壳导航体验
- **状态**：in-review
- **关联变更**：[2027-01-02-release-0102-q4v1301](../2027-01-02-release-0102-q4v1301/runbook.md)（生产开启七中心后暴露应用中心二级栏为空）
- **迁移版本**：无
- **MEMORY**：[qa-system-app-center-directory-0102.md](../../../../../.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-app-center-directory-0102.md)

## 1　需求

背景：生产开启七中心后「应用中心」二级栏为空、找不到采购 Copilot（`placement=workspace`
叶永不进二级侧栏；且生产 `center.app` 的 global 叶全隐藏/开关关）；本地因有 global 叶，
点应用中心落到应用设计器，同样找不到采购协同入口。

用户口径（2027-01-02）：
- 在「应用中心」里能**直接看到采购协同入口**；
- **点应用中心先到 `/applications`**（应用目录）。

验收：
- 点应用中心 rail ⇒ 路径 `/applications`（有全局叶、有采购叶、采购-only、有记忆路径都一样）；
- `/applications` 时中心轨高亮 `center.app`、面包屑「应用中心 / 应用目录」；
- 应用中心二级栏固定显示「应用目录」；存在任一有效采购 workspace 叶时再显示「采购协同」，
  点击进入优先级最高页（copilot 优先）；无采购叶不显示采购入口；
- 其余中心入口/默认落地口径不变。

## 2　设计评审

| 方案 | 说明 | 取舍 |
|---|---|---|
| **A. 前端虚拟叶 + 侧栏固定入口（采纳）** | matcher 把 `/applications` 映射为 `center.app` 虚拟叶；`resolveCenterEntryPath` 对 `center.app` 固定返回 `/applications`；`CenterSecondaryNav` 为 `center.app` 渲染固定入口 | 纯前端，不改后端导航契约/菜单数据/授权码；不影响收藏与 E(user) 过滤 |
| B. 后端加真实菜单叶（`/applications`） | 需迁移/seed + 授权 + 改 nav 配置与契约 | 引入需授权的新叶码，改变 E(user) 与收藏语义，过重 |
| C. 把 workspace 叶放进二级侧栏 | 违反 Q4-C04/NAV-06「局部导航不重复」 | 与工作区局部导航重复，拒绝 |

最终决定：**A**（用户指定「直接看到采购协同入口 + 点应用中心先到 /applications」）。

## 3　数据模型变更

无。

## 4　接口契约变更

无（前端路由匹配对 `/applications` 的归属为前端内部约定；虚拟叶码 `center.app.applications`
与固定入口键 `nav.pinned.procurement` 不是菜单授权码，不写库、不参与收藏）。

## 5　实现要点

- `frontend/src/navigation/centerNavigationAdapter.ts`：新增 `APP_CENTER_CODE`；
  `resolveCenterEntryPath` 对 `center.app` 固定返回 `APPLICATION_DIRECTORY_PATH`。
- `frontend/src/navigation/centerRouteMatcher.ts`：新增 `APPLICATION_DIRECTORY_LEAF_CODE` 与
  `applicationDirectoryMatch`；`/applications` ⇒ `center.app` 虚拟叶（labelKey `applicationDirectory.title`）；
  无 `center.app` 授权返回空匹配（不冒充中心，不回落）。
- `frontend/src/components/layout/CenterSecondaryNav.tsx`：`buildPinnedEntries` + `nav-pinned-entries`：
  「应用目录」（始终）+「采购协同」（按 `WORKSPACE_ENTRY_PRIORITY` 取首个有效 workspace 叶，仅其存在时）；
  搜索也覆盖固定入口；固定入口不渲染收藏星。
- i18n 复用既有 `applicationDirectory.title`（应用目录）与 `nav.group.app.procurement`（采购协同），无新增键。

## 6　测试

- `src/tests/navigationAdapterCenters.test.ts`：改为断言 `center.app` 固定 `/applications`
  （含记忆路径 `/procurement/copilot` 也不覆盖）；D3 workspace 优先级用例改用非 `center.app` 中心验证仍生效。
- `src/tests/routeMatcherCenters.test.ts`：新增 `/applications` 归属 `center.app` 虚拟叶 + 无 `center.app` 空匹配。
- `src/tests/AppLayoutCenters.test.tsx`：更新「应用中心点击」断言；新增 4 例：`/applications`
  高亮/面包屑/固定入口、点「采购协同」进 `/procurement/copilot`、有全局叶仍先落 `/applications` 且无采购叶不显示采购入口。
- 运行：受影响 15 个导航/应用目录测试文件 **209 passed**；`npx tsc -b` **exit 0**。

## 7　安全审查

- 纯前端展示/路由匹配改动；固定入口的「采购协同」仅在服务端 `E(user)` 已下发的有效
  workspace 叶中推导（不新增授权、不放宽权限）；无用户输入/存储/网络新面。
  **未发现 CRITICAL/HIGH/MEDIUM**。

## 8　部署验证

- 无迁移；前端发版后硬刷新：生产 admin 点「应用中心」⇒ `/applications`，二级栏显示
  「应用目录」「采购协同」；点「采购协同」⇒ `/procurement/copilot`（工作区局部导航可见四页）。
- 回滚：回退 frontend 镜像/提交即可（无数据改动）。

## 9　关联

- wiki：[frontend.md](../../../wiki/frontend.md)（新增「应用中心固定入口与应用目录落点」节）
- 契约参考：`docs/nav/contract.md` §5.1/§5.3（workspace 叶不渲染二级侧栏、默认落地规则）
- 关联变更：[2027-01-02-release-0102-q4v1301/runbook.md](../2027-01-02-release-0102-q4v1301/runbook.md) §11
- MEMORY：[qa-system-app-center-directory-0102.md](../../../../../.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-app-center-directory-0102.md)
