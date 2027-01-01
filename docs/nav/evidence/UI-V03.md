# UI-V03 · 七中心一级导航（次序 + 授权隐藏）

> 状态：**仅补验收证据（C01）** ｜ 候选 **`430080a7`** ｜ 环境：隔离栈 5191/8041 → 5434 `qa_metadata_test_q4c01`（0235）
> 日期：2026-12-31 ｜ 责任：Q4-C01 ｜ 上游：B02 ｜ 下游：C04 / D09

## 1. 七中心次序（真实导航接口 + DOM 双重核对）

`GET /api/v1/menu-config/navigation`（admin，HTTP 200）与页面 DOM `[data-rail-center]` 序列**逐项一致**：

| 序 | 中心 code | sortOrder | 短标签（rail） | aria-label |
|---:|---|---:|---|---|
| 1 | `center.qa` | 10 | 智能问答 | 智能问答中心 |
| 2 | `center.app` | 20 | 应用中心 | 应用中心 |
| 3 | `center.knowledge` | 30 | 企业知识 | 企业知识中心 |
| 4 | `center.data` | 40 | 数据中心 | 数据中心 |
| 5 | `center.ops` | 50 | 配置运维 | 配置及运维中心 |
| 6 | `center.security` | 60 | 安全中心 | 安全中心 |
| 7 | `center.system` | 70 | 系统管理 | 系统管理中心 |

- 证据：`evidence/01-nav-snapshot.json`（接口快照）、`evidence/02-admin-main.json` → `measurements.shell1440.railButtons`（DOM 实测，含 active/aria-current/label）。
- 截图：`docs/nav/ui/shots/q4-c01-0235/q4c01_admin_shell_1440x900.png`（admin 七中心）、`q4c01_admin_mobile_menu_390x844.png`（390 展开七中心 chips）。

## 2. 授权隐藏（三身份实测）

| 身份 | 授权设计 | 导航接口实测 | DOM 实测 |
|---|---|---|---|
| `q4c01_admin` | admin 旁路 | 7 中心 / 50 个去重叶 + `item.home` utility；`warnings` 13 | rail 7 项，`[data-rail-center][data-active=true]` = `center.data` |
| `q4c01_user` | 角色 `user` + 直授 12 个码（含 1 个存量隐藏叶 `item.kpiGovernance` + `item.home`） | **1 中心 `center.data`**；10 个去重叶（`item.kpiGovernance` **不出现**）；`item.home` utility | rail 仅 1 项 |
| `q4c01_noauth` | 角色 `user` + 直授 1 个**存量隐藏叶** `item.dataQualityReport`，无其它授权 | **0 中心**、0 叶、无 utility；`warnings` 13 | 无 rail；`center-empty` =「暂无授权菜单」 |

- **关键判据：直授隐藏叶不使其可见** —— `q4c01_noauth` 被直授 `item.dataQualityReport`（存量 `menu_config.visible=false`），导航仍为空；
  `q4c01_user` 被直授 `item.kpiGovernance`（同为存量隐藏），有效叶中无该码。
- admin 未出现的 17 个存量隐藏叶（与 `UI-V00.md` §4 同一清单）：
  `item.changePassword` / `item.dataQualityGenerate` / `item.dataQualityReport` / `item.dataQualityRuleParams` / `item.kpiGovernance` /
  `item.opsDashboard` / `item.procurementKnowledge` / `item.procurementRfq` / `item.researchCompare` / `item.researchSession` /
  `item.retrievalEval` / `item.wikiConflicts` / `item.wikiCoverage` / `item.wikiGraph` / `item.wikiImport` / `item.wikiPages` / `item.wikiSuggestions`。
  `item.procurementBindings` **可见**（存量反向，与 C07 口径一致）。
- 截图：`q4c01_admin_shell_1440x900.png`（七中心）、`q4c01_user_shell_1440x900.png`（仅数据中心 + 只读提示条）、
  `q4c01_noauth_shell_1440x900.png`（「暂无授权菜单」）、`q4c01_user_revoked_menu_1440x900.png`（清空菜单直授 ⇒ 空壳）。
- 撤权后实测（`evidence/04-user-noauth-revoke.json`）：`PUT /api/v1/users/{id}/permissions` `{menuCodes: []}` → 204；随后 `GET /menu-config/navigation` 返回 `centers: []`。

## 3. 判据汇总

| 判据 | 结论 |
|---|---|
| 七中心次序 = qa → app → knowledge → data → ops → security → system | **PASS**（接口 sortOrder 10…70 与 DOM 序列一致） |
| 未授权中心/叶不显示 | **PASS**（user 仅 1 中心；noauth 0 中心） |
| 直授隐藏叶不被迁移意外打开 | **PASS**（`item.dataQualityReport` / `item.kpiGovernance` 均不出现） |
| 撤权即时生效 | **PASS**（菜单直授 set-replace 后 re-fetch 为空树） |
| 存量口径 = 可见 51 / 隐藏 17 | **PASS**（见 UI-V00 §4） |
