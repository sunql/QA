# UI-V04 · 二级菜单与唯一当前视角

> 状态：**仅补验收证据（C01）** ｜ 候选 **`430080a7`** ｜ 环境：隔离栈 5191/8041 → 5434 `qa_metadata_test_q4c01`（0235）
> 日期：2026-12-31 ｜ 责任：Q4-C01 ｜ 上游：B02 ｜ 下游：C04 / C07

## 1. 二级菜单（数据中心）

- 二级栏标题 `[data-testid="center-secondary-title"]` = **「数据中心」**；
- 业务视角叶（当前可展开）：`业务架构`（数据域 / 业务对象管理）、`业务语义`、`指标管理`、`对象工作台`；
- 当前叶高亮唯一：`[data-nav-item][aria-current="page"]` = **`item.businessObjects`**（页头面包屑「数据中心 / 业务架构 / 业务对象管理」）；
- 二级栏搜索框 `[data-testid="center-secondary-search"]` 存在；
- 截图：`docs/nav/ui/shots/q4-c01-0235/q4c01_admin_shell_1440x900.png`。

## 2. 唯一当前视角（业务 / 技术）

实测（`evidence/02-admin-main.json` → `measurements.shell1440` / `technicalPerspective`、`findings.perspective`）：

| 测点 | 业务视角（/business-objects） | 技术视角（切换后） |
|---|---|---|
| `[data-testid="perspective-switch"]` 数量（壳内） | **1** | **1** |
| 页内 `[data-testid="nav05-perspective-switcher"]` 数量 | **0**（让位给二级栏 ⇒ 唯一入口，DEV-07） | — |
| 视角按钮 | `business` active=true / aria-pressed=true；`technical` false | `technical` active=true / aria-pressed=true；`business` false |
| 当前叶（唯一） | `item.businessObjects` | `item.localImport` |
| 落地 URL | `/business-objects` | `/local-import?perspective=technical` |
| 二级中心标题 | 数据中心 | 数据中心 |

- 唯一当前视角判定：`[data-testid="perspective-switch"] [data-perspective][data-active="true"]` 恰 **1 个**（且 `aria-pressed="true"` 恰 1 个）；
  `[data-nav-item][aria-current="page"]` 恰 1 个。
- 视角随路径保留（Q4-C02）：从 `/business-objects` 进入详情后 URL 为 `/business-objects/B02OBJ01?perspective=business`（`evidence/02-admin-main.json` → `measurements.detail01.url`）。
- 截图：`q4c01_admin_technical_1440x900.png`（技术视角）、`q4c01_admin_shell_1440x900.png`（业务视角）。

## 3. 判据汇总

| 判据 | 结论 |
|---|---|
| 二级菜单分组 + 叶项可渲染 | **PASS** |
| 视角切换入口唯一（壳内 1，页内 0） | **PASS**（`perspectiveSwitchers=1, pageSwitchers=0`） |
| 当前视角唯一（恰 1 个 active / aria-pressed） | **PASS** |
| 当前叶唯一（aria-current=page 恰 1） | **PASS** |
| 单视角/无权不渲染切换器 | 未单独制造单视角身份（`q4c01_user` 为双视角授权）；**待验**（可在 C04 补单视角身份） |
| 视角参数随详情路径保留 | **PASS**（`?perspective=business`） |
| C02 `v32-object-workbench` 批次启用后工作台样式生效 | **PASS**（`/object-workbench` 实测 `hasList=true`、`q4c01_admin_workbench_1440x900.png`；`/business-objects` 样式变量仍生效） |
