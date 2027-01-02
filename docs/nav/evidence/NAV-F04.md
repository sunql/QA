# NAV-F04 · 48页历史布局复核 ｜ Harness V1.3

> 状态：**进行中（INGESTING；仅盘点，不改产品）** ｜ 责任：**A 线** ｜ 日期：**2027-01-02**
> 任务书：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/任务/NAV-F04_48页历史布局复核.md`
> 总控：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/00_总控与派单顺序.md`
> 基线：`origin/main` = **`96dbb8e6`**（worktree `.worktrees/nav-f04`，分支 `nav/nav-f04`）
> 下游：**NAV-F05**（标题边距与模板整改；按本文件分批「已审/待审清单」接手）
> 纪律：真实浏览器 + 真实后端 + 真实数据（禁 mock / 静态 HTML / 改 DOM）；只盘点，**本轮不改任何产品文件**；不写 5433；不代签、不发布、不合并 PR、不推 main、不强推

---

## 1. 任务摘要（任务书要点）

1. 从 C04 记录（`docs/nav/evidence/UI-V14.md` C04-C2）、菜单映射（`docs/nav/menu-map.json`）和动态路由（`frontend/src/App.tsx`）取并集；路径别名映射同组件。先核对 `object-workbench`、`data-domains`、`semantic-release`、`ontology-properties`、`discovery-review`、`admin/feature-rules`、`V09`。找不到原始逐页名单就如实登记「无法对应数量」，**不凑数**。
2. 增加只读扫描脚本输出组件、标题来源及 padding 候选；再用真实浏览器（Playwright）测唯一可见 h1、20px/600、外壳与页面实际累计边距、宽度。区分「父级已提供标题」「嵌入页」「真实重复」。
3. 单列 `V11/V32/V40/V43/V44/V46` 的 1440 与 `V32` 的 1920 横滚读数；按 **已达标 / 仅缺证据 / P0阻断 / P1视觉 / 待权限（阻塞）** 五类分组；交与 F03 交互 38 项的交集清单、以及「独占文件清单」。
4. **分批交接 NAV-F05**：每完成一批（应用与数据 / 知识问答 / 运维安全系统等）就把该批「已审/待审清单」写进证据文件（标注 `供 F05 批次 N`）并提交推送。
5. 验收标准：台账每项有路由与实测或明确阻塞；解释「历史 48」与「当前计数」的差异；P0 判定要有实测依据。填报 CSV 副本放 `docs/nav/evidence/NAV-F04/F04页面扫描.filled.csv`（**不覆盖 docs/1230 台账原件**）。

## 2. 起始现状（读取基线 96dbb8e6）

| 项 | 内容 | 来源 |
|---|---|---|
| 历史「48」出处 | `UI-01.md` §4：「54 处页面仍在根部写 `style={{ padding: 24 }}` / `padding: 16`（如 AdminMenusPage、BusinessObjectPage 详情分支、SemanticReleasePage 等 **48 个文件**）⇒ 实际内容边距 48px（24+24）」；同文件 §7 第 5 条：「48 个页面仍自带外层 `padding:24`」 | `docs/nav/evidence/UI-01.md:62,176` |
| 口径性质 | 「48」是 UI-01 基线上的**文件/页面计数（自带外层 padding 的页面文件）**，不是 48 个独立缺陷，也不是矩阵编号页数；`UI-V14.md` C04-C2 引用为「48 页既有遗留」 | `UI-V14.md:188` |
| 原始逐页名单 | **未随仓库保留**（UI-01 证据仅给出 3 个举例文件与「54 处 / 48 文件」汇总数，无逐文件清单）；本轮以静态扫描从当前代码重建并登记「当前计数」，与历史 48 的差异按实测解释 | 待扫描结果 |
| 模板基准 | `PageHeader`（唯一可见 `h1`，作用域内 20px/600 `#161B22`）；外壳 `.workspaceScroll` 已提供 24px 内容边距，页面根节点不得再叠加 padding（`--page-content-padding`） | `frontend/src/components/layout/PageHeader.tsx`；`UI-01.md` §5/§6 |
| 样式批次 | v31–v36 全部启用（覆盖 `App.tsx` 全部业务路由）；本线只读不改 `navSampleScope.ts` | `frontend/src/theme/navSampleScope.ts` |
| C04 点名的 7 项 | `object-workbench`、`data-domains`、`semantic-release`、`ontology-properties`、`discovery-review`、`admin/feature-rules`、`V09`（`/procurement/bindings`）均需逐项核对（路由、组件、标题来源、边距） | `UI-V14.md` C2 |
| F03 交互 38 项 | 19 场景 × 1440/1920：V11–V16（应用）、V30/V33/V35/V37–V46（数据）——本轮交与本扫描的交集与独占文件清单 | `docs/1230/.../台账/F03交互38项.csv` |

## 3. 隔离环境（A 线专用）

| 项 | 值 | 状态 |
|---|---|---|
| 专用测试库 | `localhost:5434/qa_metadata_test_navf04`（容器 `qa-pg-a1`；`POSTGRES_USER=qa_user`） | 待建（`CREATE DATABASE ... TEMPLATE qa_metadata_test_q4d04`） |
| 后端 | `127.0.0.1:8071`（uvicorn，worktree 代码 `96dbb8e6`；`AUTH_MODE=real`、`ENABLE_NAV_CENTERS=true`、D04 同款开关、`RATE_LIMIT_ENABLED=false`、向量同步关闭） | 待启 |
| 前端 | `127.0.0.1:5221`（vite dev；`VITE_API_BASE_URL=http://127.0.0.1:8071/api/v1`） | 待启 |
| 合成身份 | 专用测试库内合成 admin（随机口令仅本机临时文件/环境变量，不落盘、不进产物；证据只写「合成 admin」） | 待建 |
| 共享 5433 | **只读**（不写）；共享栈 8000/5173 未触碰 | 纪律 |
| 资源清理 | 用毕停前后端、删除临时口令与 dump | 纪律 |

## 4. 执行计划与进度

| 步骤 | 内容 | 状态 |
|---|---|---|
| S0 | 证据骨架 + 起始现状 + push + Draft PR | 进行中 |
| S1 | 只读静态扫描脚本（`docs/nav/tools/nav_f04_scan.py`）：路由全集（App.tsx）、组件、别名、标题来源、padding 候选 → JSON/CSV | 待做 |
| S2 | 建隔离库 + 合成 admin + 起前后端（8071/5221），核对代码 SHA | 待做 |
| S3 | Playwright 真实浏览器逐路由实测（1440；指定页 1920）：唯一可见 h1、字号字重、外壳+页面累计边距、宽度/横滚、标题来源分类 | 待做 |
| S4 | 五类分组 + 横滚单列 + F03 交集 + 独占文件清单；填 `F04页面扫描.filled.csv` | 待做 |
| S5 | 分批交接 NAV-F05（应用与数据 / 知识问答 / 运维安全系统）并逐批 commit+push | 待做 |
| S6 | 收尾：停服务、删临时口令/dump、脱敏复核、最终报告 | 待做 |

## 5. 当前状态

- **已读**：总控、任务书、F05/F03 任务书、`F04页面扫描.csv` 表头、`UI-V14.md`（C04-C2 / 全部三轮）、`UI-V14-FULLSITE.md`、`UI-01.md` §4/§6、`UI-06.md` 前 120 行、`menu-map.json` 结构、`App.tsx`、`PageHeader.tsx`、`navSampleScope.ts`、D04 工具（`q4d04_setup.py` / `q4d04_run_stack.sh` / `q4d04_capture.mjs`）与 D04 185 行证据表、F03 38 行台账。
- **尚未执行**：静态扫描、隔离环境搭建与实测尚未开始（本骨架提交后开始 S1/S2）。
- **结论**：待扫描与浏览器实测后回填（不预填、不代签）。

---

## 6. 逐页台账（待回填）

> 填报副本：`docs/nav/evidence/NAV-F04/F04页面扫描.filled.csv`（列同台账模板，不覆盖 `docs/1230` 原件）。

_待 S1–S3 完成后回填。_

## 7. 横滚单列（V11/V32/V40/V43/V44/V46@1440 与 V32@1920）

_待浏览器实测回填。_

## 8. 五类分组

_待实测回填：已达标 / 仅缺证据 / P0阻断 / P1视觉 / 待权限（阻塞）。_

## 9. 与 F03 交互 38 项的交集 + 独占文件清单

_待扫描回填。_

## 10. 给 NAV-F05 的分批交接清单

_每批完成后回填并标注 `供 F05 批次 N`：_

- 供 F05 批次 1（应用与数据）：_待填_
- 供 F05 批次 2（知识问答）：_待填_
- 供 F05 批次 3（运维安全系统）：_待填_

## 11. 证据索引

| 类 | 路径 |
|---|---|
| 本文件 | `docs/nav/evidence/NAV-F04.md` |
| 证据目录 | `docs/nav/evidence/NAV-F04/` |
| 静态扫描脚本 | `docs/nav/tools/nav_f04_scan.py`（待新增） |
| 真实浏览器采集脚本 | `docs/nav/evidence/NAV-F04/nav_f04_measure.mjs`（待新增） |
| 填报台账副本 | `docs/nav/evidence/NAV-F04/F04页面扫描.filled.csv`（待新增） |
| 截图 | `docs/nav/ui/shots/nav-f04/`（待采集，体积受限） |

## 12. 风险与阻塞

_待执行中登记。_
