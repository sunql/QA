# Q4-C03 · 总结

任务：**Q4-C03 应用目录、首页与帮助分区** ｜ W1 ｜ 按差异开发 ｜ 历史号 **UI-V11 / UI-V13 / UI-V12**
日期 2026-12-31 ｜ 分支 `feat/q4-c03-app-catalog-home-help` ｜ 基点 `430080a7`（= main）
**状态：DONE_WITH_CONCERNS（实现与真实页取证完成；英文态/受限账号/完整键盘巡检实拍待 C04 复拍）**

## 1　一句话

以 V31 样板与 C02 批次机制为准补三块差异：
**应用目录**（自适应网格 + 共享页头/卡片 + 工程文案清理 + 未授权/空目录/失败三态 + 帮助改操作步骤）、
**首页**（常用默认 8 项可展开 + 「智能问答」问答入口 + 标题消费样板变量）、
**帮助**（目录帮助操作步骤 + 风险提示保留/分类登记）；共用 1 个样板批次 `v33-applications-home`。

## 2　逐项验收登记

| # | 期望 | 实际 | 状态 | 证据 |
|---|---|---|---|---|
| 1 | 目录自适应网格、单卡不拉满整行 | `repeat(auto-fill,minmax(280px,1fr))`；实拍网格 3 列 1068px、单卡 346.7px | PASS | `verification.md` §2.1、`shots/applications-admin-1440x900.png` |
| 2 | 目录/管理分开、设计运行授权互不推导、采购仅一张授权卡 | 既有测试全过（含「互不推导」「仅催货叶」）；C07 场景①③引用 | PASS | `verification.md` §1、C07 |
| 3 | 移除开关名/沿用原页面等工程文案；内部标识不展示 | 页面无 `沿用原` / `ENABLE_AGENT_ORCHESTRATION` / `应用标识` | PASS | `verification.md` §2.1、单测 |
| 4 | 分清未授权、空目录、加载失败 | 三态 testid/文案分离（`unauthorized` / `empty` / 错误+重试） | PASS | `verification.md` §2.1、§3 |
| 5 | 帮助为操作步骤；帮助关闭焦点返回 | 抽屉 3 条步骤；Esc 后焦点回触发按钮 | PASS | `probe-c03.json` `helpText`/`focusAfterEsc` |
| 6 | 首页常用默认 6～8 项并可展开 | 默认 8 项；12 项实拍 8→12→8，按钮文案切换 | PASS | `probe-home-favorites.json`、`shots/home-favorites-*` |
| 7 | 首页突出可用问答入口、收藏与最近使用分开 | 问候条「智能问答」→ `/chat`；常用/近期两卡独立 | PASS | §2.3、`HomeDashboardPage.test.tsx` |
| 8 | 首页与目录同身份无矛盾（口径核对） | 同 store/端点；「首页空而目录可用」= 已发布应用 vs 菜单入口口径差，非矛盾 | PASS（已核对） | `verification.md` §2.3 |
| 9 | 管理员统计按权限显示 | 后端按可见数据源/密级过滤；前端只展示下发值 | PASS（代码审查）；受限账号实拍**待验** | `baseline.md` C03-D-16 |
| 10 | 首页/目录/帮助暗色、窄屏无回退 | 暗色截图 ×2；390 窄屏单列无横向溢出 | PASS | `shots/*dark*`、`shots/applications-390x844.png` |
| 11 | 中英文无回退 | 复用既有键；**英文态实拍未做** | **待验** | `tasks.md` T12 |
| 12 | 键盘全链路 | 仅验证 HelpDrawer Esc 焦点返回 | **待验** | T14 |
| 13 | 类型 / 定向回归 | `tsc -b` 0；11 文件 131 用例全过 | PASS | `verification.md` §1 |

## 3　六件套与提交

| 文件 | 内容 |
|---|---|
| `baseline.md` | 基线、上游输入、既有复用、差异清单（C03-D-01…D-20） |
| `design.md` | 三块差异的实现选择与边界 |
| `tasks.md` | 已完成 / 待验 / 明确不做 |
| `verification.md` | 命令、结果、真实页实拍、既有测试口径更新、UI-V12 分类表、越界核查 |
| `rollback.md` | 最小回退（移除启用清单批次 id）与代码回退 |
| `summary.md` | 本文件 |
| `evidence/` | 2 个 probe JSON + 8 张真实页截图 |

| 提交 | 内容 |
|---|---|
| `705da944` | 前端实现 + 测试（目录网格/页头/卡片/文案/三态/帮助步骤；首页折叠/问答入口/标题变量；批次登记；4 个测试文件） |
| 本目录提交 | 六件套 + `evidence/`（文档提交） |

## 4　按 05「每包提交记录」表

| 任务/条款 | 实际 SHA 与镜像 | 角色/数据/规则版本 | 命令、输入及预期 | 实际与退出码 | 证据链接 | 结论、责任人及复验条件 |
|---|---|---|---|---|---|---|
| Q4-C03 代码（UI-V11/13/12） | `705da944`（无镜像重建） | admin（本地 seed）/ 专用库 `qa_metadata_test_q4c03`（alembic 0235）/ 存量口径 | 见 `verification.md` §1–§2 | `tsc -b` 0；定向 vitest 11 文件 131 过；实拍 1440/390/暗色 | `evidence/` | **PASS（DONE_WITH_CONCERNS）**；待 C04/D 线补英文态、受限账号、完整键盘复拍 |
| 帮助与提示（UI-V12） | 同 `705da944` | 同上 | 目录帮助步骤/焦点；风险提示保留 | 见 §2 | `probe-c03.json`、`verification.md` §4 | PASS（范围页）；D-08 归 C05/U2 |

## 5　需下游知道的三件事

1. **样板批次**：`v33-applications-home`（`/applications`、`/home`）已启用；`/procurement`
   故意留给 C04；回退=从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除该 id。
2. **既有测试按任务书新口径更新 3 处**（帮助步骤、未授权/空目录分离）；属需求口径变更，
   非掩盖（`verification.md` §3）。
3. **口径核对结论**：首页「我的 AI 应用」与目录「已发布应用」同源同 store；台账截图的
   「首页空而目录可用」是口径差（已发布应用 vs 菜单授权入口），非权限矛盾，未改首页口径。

## 6　不在本包范围（已登记）

D-08 企业知识文档弹窗（C05/U2）；`/procurement/*`、`/admin/ai-applications` 模板与截图
（C04/U1）；NAV-06/NAV-R05/UI-02 仅补证据（C07/D04）；存量隐藏数差 3 码对账（D09）。
