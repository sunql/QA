# UI-V06 · 业务对象样板集成（标题 / 帮助 / 工具栏 / 列表 / 发布状态联合实测）

> 状态：**仅补验收证据（C01）** ｜ 候选 **`430080a7`** ｜ 环境：隔离栈 5191/8041 → 5434 `qa_metadata_test_q4c01`（alembic **0235**）
> 日期：2026-12-31 ｜ 责任：Q4-C01 ｜ 上游：B02 ｜ 下游：C04 / D02 / B04
> 纪律：真实浏览器 + 真实后端 + 真实数据（合成种子），**禁止 mock**；5433 只读未写；旧图不改写（新目录 `docs/nav/ui/shots/q4-c01-0235/`）。

## 1. 标题 / 帮助 / 工具栏 / 列表（DOM 实测）

| 项 | 实测 | 证据 |
|---|---|---|
| 页标题（h1） | **业务对象管理** | `evidence/02-admin-main.json` → `measurements.businessObjects1440.pageTitle` |
| 帮助入口 | `[data-testid="ui02-business-object-help-trigger"]` 存在；点击后 `ui02-business-object-help-content` 抽屉可见（四步工作流 + 副作用边界） | `measurements.help` + `q4c01_admin_help_1440x900.png` |
| 工具栏 | `bizobj-toolbar-row`：搜索 `bizobj-search` / 域 `bizobj-domain-select` / 状态 `bizobj-status-select` / 分组 `bizobj-group-select` / 视图切换（列表|卡片）/ 总数「共 13 个」 | 同上 |
| 列表视图表头（业务视角） | 名称 / 主数据域 / 附加数据域 / 状态 / **责任归属** / 图标签 / 描述 / 操作（无「代码」列 ⇒ DEV-20） | `measurements.zhList.headers` + `q4c01_admin_list_1440x900.png` |
| 状态列 | `ont01-list-status-{code}`：B02OBJ01 已发布 / B02OBJ02 已发布 / B02OBJ03 待维护 | `measurements.b02List.listStatus` |
| 责任归属列 | 独立两行（责任部门 / 责任人）；B02OBJ01「采购部门 / 采购CG004」、B02OBJ02 两行均「待维护」、B02OBJ03「采购部门 / 待维护」 | `measurements.b02Cards.cardDept/cardUser`、`q4c01_admin_b02_list_1440x900.png` |
| 分组（按责任部门） | 3 组：采购部门 / 技术部门 / **未维护** | `measurements.zhGroup.groups` + `q4c01_admin_group_department_1440x900.png` |
| 写入口（admin） | `newMenu=true`、`modelingButton=false`、13 张卡片编辑按钮 | `measurements.businessObjects1440.writeEntry` |

## 2. B02 全局+双域对象（卡片 / 列表 / 详情 / 刷新 / 回滚 / 普通用户）

### 2.1 对象与作用域（本包在隔离库真实触发发布动作）

承接 B02 真实编号（`evidence/05-publish-lifecycle.json`、`evidence/00-env-snapshot.json`）：
`B02OBJ01`（主域 PROCUREMENT + 附域 QUALITY）、`B02OBJ02`（PROCUREMENT）、`B02OBJ03`（QUALITY，无覆盖）。
发布序列（草稿 `createDraftFromManifest` → 校验/激活/归档/回滚走**真实 HTTP** `/api/v1/semantic/releases/...`）：

| 发布 | 作用域 | 覆盖 | 状态 |
|---|---|---|---|
| `q4c01-global-v1`（id 25） | 全局 | OBJ01/02 | ARCHIVED（被 v2 顶替） |
| `q4c01-proc-v1`（id 26） | PROCUREMENT | OBJ01 | 激活期间 ACTIVE |
| `q4c01-qual-v1`（id 27） | QUALITY | OBJ01 | 激活期间 ACTIVE |
| `q4c01-global-v2`（id 28） | 全局 | OBJ01/02 | ACTIVE → 回滚时 ARCHIVED |
| `q4c01-global-rollback`（id 29） | 全局（回滚副本） | OBJ01/02 | 激活后 ACTIVE |
| `q4c01-global-restored`（id 30） | 全局 | OBJ01/02 | 最终恢复 ACTIVE |

关系表落行（0235 写路径）：`B02OBJ01 → {25,26,27,28,29,30}`、`B02OBJ02 → {25,28,29,30}`、`B02OBJ03` 无行。
`published_release_id` 单指针（0234 兼容继续写）：OBJ01/02 = 30，OBJ03 = NULL。

### 2.2 状态矩阵（API × UI 逐项一致）

| 阶段 | B02OBJ01（API） | B02OBJ02（API） | B02OBJ03（API） | UI 卡片文案 |
|---|---|---|---|---|
| 初始（全局 v2 + 两域 ACTIVE） | **PUBLISHED** / id 27 / `q4c01-qual-v1`（域优先，两域取大 id） | **PUBLISHED** / id 28 / `q4c01-global-v2` | **None**（未知） | 已发布 / 已发布 / 待维护 |
| 回滚（`POST /{25}/rollback` → 副本 29） | PUBLISHED / 27 / `q4c01-qual-v1` | **PUBLISHED / 29 / `q4c01-global-rollback`** | None | 已发布 / 已发布 / 待维护 |
| 归档 qual-v1（27） | **PUBLISHED / 26 / `q4c01-proc-v1`**（另一 ACTIVE 域仍覆盖） | PUBLISHED / 29 | None | 已发布 / 已发布 / 待维护 |
| 归档 proc-v1（26） | **PUBLISHED / 29 / `q4c01-global-rollback`**（全局仍 ACTIVE） | PUBLISHED / 29 | None | 已发布 / 已发布 / 待维护 |
| 归档 global-rollback（29） | **ARCHIVED** / 27 / `q4c01-qual-v1` | **ARCHIVED** / 29 | None | 已归档 / 已归档 / 待维护 |
| 恢复（global-restored，30） | PUBLISHED / 30 | PUBLISHED / 30 | None | 已发布 / 已发布 / 待维护 |

⇒ **三作用域交叠派生正确**：前两轮归档后仍 `PUBLISHED`，**最后一个**作用域归档后才 `ARCHIVED`；`None` 不回落成已发布。
截图：`q4c01_b02_after_rollback_1440x900.png`、`q4c01_b02_tier1_archive_1440x900.png`、`tier2`、`tier3`。

### 2.3 卡片 / 列表 / 详情 / 刷新 / 回滚 / 普通用户

| 检查面 | 实测 | 证据 |
|---|---|---|
| 卡片 | 精确过滤 `q=B02` ⇒ 3 张卡片：B02OBJ01 已发布（绿）/ B02OBJ02 已发布 / B02OBJ03 待维护；责任两行独立 | `measurements.b02Cards` + `q4c01_admin_b02_cards_1440x900.png` |
| 列表 | 3 行同状态；「责任归属」两行与状态列一致 | `measurements.b02List` + `q4c01_admin_b02_list_1440x900.png` |
| 详情 | `/business-objects/B02OBJ01` ⇒ `workbench-publish-status`=「状态：已发布」、责任部门=采购部门、责任人=采购CG004；`/business-objects/B02OBJ03` ⇒「状态：待维护」 | `measurements.detail01/detail03` + 两张详情截图 |
| 刷新 | 同一 URL reload：卡片集合与状态逐项一致（sameCards=true, sameStatus=true） | `findings.refresh` + `q4c01_admin_refresh_1440x900.png` |
| 回滚 | §2.2 第 2 行（副本式回滚真实 HTTP 200；旧指针/关系行保留；状态派生一致） | `evidence/05-publish-lifecycle.json` |
| 普通用户 | `q4c01_user`：11 个可见对象（含 3 个 B02）；只读提示条出现；**无**「新建」菜单/建模入口/编辑按钮（0）；详情可读、状态已发布 | `evidence/04-user-noauth-revoke.json` → `measurements.userList/userDetail/userWorkbench` |

## 3. 九个嵌套翻译键 · 运行回归（中英文）

实现位置：`frontend/src/i18n/zh-CN.ts` / `en-US.ts` 的 `businessObject` 嵌套结构（本包**未改** i18n 文件）；渲染在 `businessObjectColumns.tsx` / `BusinessObjectToolbar.tsx` / `BusinessObjectPage.tsx`。运行实测（真实浏览器 DOM，`evidence/02-admin-main.json` → `findings.i18nZh` / `i18nEn`）：

| 键 | 中文实测 | 英文实测 | 结果 |
|---|---|---|---|
| `columns.responsibility` | 列表表头「责任归属」 | 列表表头 **Responsibility** | ✅ |
| `colHint.status` | 表头问号 `aria-label`「发布状态来自权威发布指针：已发布 / 已归档 / 草稿 / 待维护（未知）。」 | 「Publish status comes from the authoritative release pointer: Published / Archived / Draft / To maintain (unknown).」 | ✅ |
| `colHint.responsibility` | 「责任部门与责任人各自独立展示（来自头表类维护元数据）；缺哪项哪项显示「待维护」，部门不会被当作责任人。」 | 「Responsible department and owner are shown independently (from the header class metadata); whichever is missing shows To maintain, and a department is never shown as the owner.」 | ✅ |
| `group.label` | 分组下拉 `aria-label` / Tooltip =「分组」 | **Group** | ✅ |
| `group.none` | 选项「不分组」 | **No grouping** | ✅ |
| `group.type` | 选项「按对象类型」 | **By object type** | ✅ |
| `group.department` | 选项「按责任部门」 | **By department** | ✅ |
| `group.user` | 选项「按责任人」 | **By owner** | ✅ |
| `group.unassigned` | 分组标题「未维护」 | **Unassigned** | ✅ |

截图：`q4c01_admin_list_1440x900.png` / `q4c01_admin_group_department_1440x900.png`（zh）、`q4c01_admin_en_list_1440x900.png` / `q4c01_admin_en_group_1440x900.png`（en）。
（DEV-17 用户已决定叶标签/数据域名保留中文，不属本包缺陷。）

## 4. 旧图核对：#403 的 25 张原图 / 22 场景 × `b8979ad2` → `430080a7`

- 旧证据：`docs/nav/ui/shots/v13-after/` 中 `*_after_b8979ad2.png` 共 **25 张**（22 场景 = 6 五档/883 基线 + 16 追加场景；含 3 张 `_full`）；判定表 `UI-V15.md` §5 共 **68 行**（67 PASS + DEV-17 用户决定不修）。
- 逐场景映射（22 行）：`Harness/changes/2026-12-31-q4-c01-sample-integration-0235/evidence/10-old-shots-mapping.csv`。

**候选差异（`b8979ad2..430080a7`，8 个提交；`b8979ad2` 是 `430080a7` 的祖先）**：

| 领域 | 变更 | 对旧图的影响 |
|---|---|---|
| 发布链 | `79c0e598`（#403）：新增迁移 **0235** `business_object_release_publication` + 重写 `business_object_publish.py` 读侧（关系表 ∪ 单指针 `UNION ALL`、多作用域域优先派生） | 旧图基于 **0234 单指针**；**不能证明 0235 多作用域发布链** ⇒ 发布/状态/回滚类场景必须按 0235 重拍（已做，§2） |
| 前端 C02 | `430080a7`：`navSampleScope.ts` 批次化（`v31-business-objects` + 新增 `v32-object-workbench` 启用）；`BusinessObjectFormModal` 桌面双列/移动单列 + 取消保护；`ObjectWorkbenchIntro/Page` 分区与 admin 闸门；`BusinessObjectPage` 取消重置 + 详情携带 `perspective` | `/object-workbench` 样式**真实变更**（旧 `readonly_workbench` 图不再代表新候选）；表单弹窗不在旧 22 场景内（需 C04 补拍表单） |
| 其它 | A02/A03 不涉及前端页面；W0 证据/台账不改产品代码 | 旧图仍可作历史基线，但不得当作 0235 新证据 |

**重拍完成**：14/22 场景（含 3 张 `_full` 对应场景的展开态）在 0235 + 430080a7 下重拍（§1/§2 + `evidence/10-old-shots-mapping.csv`）；
**未重拍 / 需 C04 复拍**：1280x800、1024x768(+full)、883x912(+full)、长名（`V13D01LONG` 种子不在本库）、多域（`V13D01MULTI` 种子不在本库）、空态、暗色、390 默认态。

## 5. 复核：真实登录 / 导航 / 过滤 / 分页 / 返回 / 撤权 403 / 失败重试（请求 + trace）

| 项 | 实测 | 证据 |
|---|---|---|
| 真实登录 | 三身份 `POST /api/v1/auth/login` → 200（Bearer JWT；token 脱敏）；页面走真实登录表单 | `evidence/09-http-trace.json`、`evidence/04-user-noauth-revoke.json` |
| 导航 | 7 中心 / 1 中心 / 0 中心；当前叶唯一 `aria-current=page` | UI-V03 / UI-V04 |
| 过滤 | 域=QUALITY ⇒ B02OBJ01 + B02OBJ03（2 行）；搜索 `q=B02` ⇒ 3 张卡片 | `measurements.qualityFilter` / `b02Cards` |
| 分页 | 列表视图 10 条/页：第 1 页 10 行 → 第 2 页 3 行（`QUOT/SUPPLIER/ZZ_DEMO_OBJ`），URL `?view=list&page=2` | `findings.pagination` + `q4c01_admin_pagination_page2_1440x900.png` |
| 返回 | 卡片→详情→浏览器后退：回 `/business-objects?q=B02`，3 张卡片保留（筛选保留） | `findings.back` + `q4c01_admin_back_1440x900.png` |
| 撤权 403 | ① 撤资产授权（DB 删 8 行授权）⇒ `GET /business-objects/SUPPLIER`、`/B02OBJ01` **403** `{"error":"无权访问该业务对象"}`；列表可见 0；页面显示「无法访问该业务对象」拒绝页；② 再清空菜单直授 ⇒ 导航中心 []、空壳「暂无授权菜单」；随后重跑 setup 恢复（列表 11 / 详情 200） | `evidence/04-user-noauth-revoke.json` + `q4c01_user_revoked_403_1440x900.png` / `_list_` / `_menu_` |
| 失败重试 | 进程级 SIGTERM 杀 8041 → reload ⇒ 真实错误态「菜单加载失败 网络异常，请稍后重试 + 重试按钮」；真实重启后端 + 真实点击「重试」⇒ 恢复 13 个对象 | `evidence/06-failure-retry.json` + `q4c01_retry_failure_1440x900.png` / `q4c01_retry_recovered_1440x900.png` |
| 请求 trace | 浏览器网络日志（method/path/status，**不含 token/body**）：`03-network-log-admin.json`（362 条）、`07-network-log.json`（728 条）；HTTP 级脱敏轨迹：`09-http-trace.json` | — |
| 0235 实际版本 | `alembic_version=0235`；`alembic current` = `0235 (head)`；193 表 | `evidence/00-env-snapshot.json`、`logs/alembic-current.log` |

## 6. 判据汇总

| 判据 | 结论 |
|---|---|
| 0235 实际版本已记录 | **PASS**（0235 / 193 表） |
| B02 全局+双域对象：卡片/列表/详情/刷新/回滚/普通用户 | **PASS** |
| 三作用域交叠派生（最后归档才 ARCHIVED） | **PASS**（§2.2） |
| 「未知」不回落成已发布 | **PASS**（B02OBJ03 始终 None / 待维护） |
| 九嵌套翻译键中英文运行回归 | **PASS**（§3，9/9） |
| 真实登录/导航/过滤/分页/返回/撤权 403/失败重试 | **PASS**（§5） |
| 旧图 25 张 / 22 场景核对 + 新候选差异 | **PASS**（映射见 CSV；14/22 已重拍） |
| 未重拍项 | 8 项（1280/1024/883/长名/多域/空态/暗色/390 默认）⇒ **待 C04 现场复拍** |
| 单视角用户视角切换器隐藏 | **待验**（未造单视角身份） |
| 0235 写路径在 5433 生产态 | **未触发**（B03-6 既有事实；本包只在隔离库触发，未写 5433） |
