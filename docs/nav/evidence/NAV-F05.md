# NAV-F05 · 标题边距与模板整改 ｜ Harness V1.3

> 状态：**进行中（IN_PROGRESS；A 线公共层锁接口 + 2 个样板页验证）** ｜ 责任：**A 线（公共层/样板）+ C 线（余下页面）** ｜ 日期：**2027-01-02**
> 任务书：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/任务/NAV-F05_标题边距与模板整改.md`
> 总控：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/00_总控与派单顺序.md`
> 上游审计：D 线 `F04_batch_audit.md`（`.worktrees/nav-f03/docs/nav/evidence/NAV-F03/F04_batch_audit.md`，Draft PR #409，只读引用，未改 D 分支）
> F03 改前基线：commit **`7484ac38e4fea98f4dcf1cc277e319e166cca2cd`**（`nav/nav-f03` / Draft PR #409；批次 1 覆盖 18 场景 / 36 行必须 F07 重跑）
> 基线：`origin/main` = **`96dbb8e6`**；worktree `.worktrees/nav-f05`，分支 `nav/nav-f05`
> 纪律：条件开发；REUSE 与仅补证行不改；V07 `ProcurementChasePage.tsx` 由 F02 独占（F05 不改）；禁止全局覆盖 Ant 或更改菜单权限；不碰 `menu_config.visible`/授权；不合并 PR、不推 main、不强推；D5（分组首排 274px）与 DEV-17（英文保留中文）已批准例外不重开

---

## 1. 任务范围与分批计划

| 批次 | 范围 | 数量 | 执行分工 | 状态 |
|---|---|---:|---|---|
| **批次 1（应用与数据）** | 26 P1 视觉（D 审计 §4.1 确认）+ 3 仅缺证据（不排）+ 6 阻塞（不排）+ 8 已达标（复用） | 43 路由 | **A：公共层 API/共享翻译锁定 + 2 个样板页**（`/agent-orchestrations` 无标题页、`/data-domains` 双留白页）；**C：余下 24 页** | 进行中（A 样板 2 页） |
| **批次 2（知识问答）** | 5 P1 视觉（D 审计 §5.1 确认，附约束）+ 12 已达标（复用） | 17 路由 | C 页面（A 提供公共层接口与标题 key 清单） | 待 C |
| **批次 3（运维安全系统）** | 0 P1；21 已达标（复用，登记回归边界） | 21 路由 | 无整改 | 登记 |

- 合计 43 + 17 + 21 = **81 路由**（与 F04 实测分母一致）。
- **F05 不改**：3 仅缺证据（`/ontology`、`/lineage`、`/research/compare`，待 D 口径/数据）、6 阻塞（V08/V10 待 F06；`/data-quality/reports/:id`、`/share/:token`、`/research/:id`、`/research/:id/report` 待数据/权限）、批次 3 全部已达标、所有 REUSE 行。
- **已批准例外不重开**：D5（分组首排 274px）、DEV-17（英文态叶标签/数据域名保留中文）。

---

## 2. 起始现状（基线 96dbb8e6）

- F04 证据：`docs/nav/evidence/NAV-F04.md` + `NAV-F04/`（81 路由真实浏览器实测；`03_classification.json` / `F04页面扫描.filled.csv`）。D 独立复测 88/88 一致（0 差异），无 P1 退回；仅修正 A 文档批次 1 路由数 41→43（已在 `nav/nav-f04` `f64dd253` 修正）。
- 样板改前读数（来自 F04 `02_browser_measure.json`，D 复测一致）：
  - `/agent-orchestrations`（V13）：`visibleH1Count=0`、`pageHeaderCount=0`；标题为 Card 内 `Title level=4` → h4「Agent 编排配置」20px/600；`shellPaddingLeft=24`、`rootPaddingLeft=0`、`effectiveInset=24`；无横滚（1116/1116）；1920 无横滚（1596/1596）。
  - `/data-domains`（V30）：`visibleH1Count=0`、`pageHeaderCount=0`；h2「业务域管理」21px/700（业务视角）；`shellPaddingLeft=24`、`rootPaddingLeft=24`、`effectiveInset=48`（双留白）；无横滚（1116/1116）；1920 无横滚（1596/1596）。
- 公共层现状：`PageHeader` 已有 `title/actions/help/toolbar/className` 插槽（唯一 `<h1>`，作用域内 20px/600 `#161B22`）；`layoutTokens` 已有 `--page-content-padding=24` / `--page-title-font-size` / `--page-section-gap=16` / `--page-header-gap=12`；`navSampleScope` v31–v36 已启用并覆盖全部 81 路由；外壳 `.workspaceScroll` 已提供 24px 内容边距。

---

## 3. 本步计划（A 线）

| 步骤 | 内容 | 状态 |
|---|---|---|
| S0 | 证据骨架 + 分批计划 + push + Draft PR | 进行中 |
| S1 | 公共层 API / token / 共享翻译锁定（向后兼容；补齐缺失标题 key） | 待做 |
| S2 | 样板页 1 `/agent-orchestrations`（无标题页）整改到 PageHeader | 待做 |
| S3 | 样板页 2 `/data-domains`（双留白页）去双留白 + PageHeader | 待做 |
| S4 | 测试：`vitest run PageHeader navSampleScope` + 受影响测试 + `tsc -b` + `npm run build` + `git diff --check` | 待做 |
| S5 | 隔离栈真实浏览器改后实测（专用库 `qa_metadata_test_navf05`、8075/5225）：改前/改后读数 + 同视口 PNG + 回归抽查 | 待做 |
| S6 | 证据回填 + 交 C 的 24+5 页清单与标题 key 要点；清理（停进程、删临时口令、DROP 专用库） | 待做 |

---

## 4. 公共层 API 锁定说明

_待 S1 完成后回填：新增/变更 props、样式 token、i18n 命名约定、页面整改清单与每页所需标题 key。_

## 5. 样板页改前/改后读数与测试

_待 S2–S5 完成后回填。_

## 6. 给 C 线的交接清单（批次 1 余 24 页 + 批次 2 5 页）

_待 S1/S6 完成后回填。_

## 7. 证据索引

| 类 | 路径 |
|---|---|
| 本文件 | `docs/nav/evidence/NAV-F05.md` |
| 证据目录 | `docs/nav/evidence/NAV-F05/` |
| 截图 | `docs/nav/ui/shots/nav-f05/`（待采集） |
| F04 上游证据 | `docs/nav/evidence/NAV-F04.md`、`docs/nav/evidence/NAV-F04/` |
| D 审计（只读引用） | `.worktrees/nav-f03/docs/nav/evidence/NAV-F03/F04_batch_audit.md`（PR #409；基线 commit `7484ac38`） |

## 8. 风险与未决

_待执行中登记。_
