# NAV-F08 · NAV-R08复核与NAV-08开测裁决（Harness V1.3）

> 状态：**裁决完成 — NO-GO（不启动正式 NAV-08；允许预演）** ｜ 责任：**D 汇总**（A/B/C 签证据）｜ 日期：**2027-01-02**
> 任务书：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/任务/NAV-F08_NAV-R08复核与NAV-08开测裁决.md`
> 候选：**产品 SHA `17854a48`**（`17854a482c7095234fed8bcea2365414029316a5`；main 当前 `757c41a9` 为 docs-only release，产品树相同）
> 证据提交（doc SHA）：本文件所在 `nav/nav-f08` 最终提交（Draft PR **#416**；骨架提交见 `git log`）
> 边界：**仅裁决，不改产品/权限/配置**；不写 5433（仅只读观察一次 5433 菜单计数）；不合并 PR、不推 main、不强推；不改他人 worktree/证据；**不代签**。
> **原则**：仅在授权决策人确认 GO 后按冻结 SHA 启动 NAV-08；**开测不自动签收、不切流、不发布**。

---

## 1. 裁决结论

**NO-GO：当前不具备正式启动 NAV-08（AC-01～AC-13 联合验收）的条件；允许继续隔离预演与用例/证据准备。**

| 条件 | 判定 | 一句话依据 |
|---|---|---|
| S1 同一可部署候选与登记 | **满足**（附：D08/D09 待审草案） | 产品候选 `17854a48` 已汇入 #404/#405/#406/#411/#413(F02/F05+证据)/#408/#410；SHA/镜像/配置/PR/用例版本登记齐（F07）；F07 185 组合无遗漏挂接 |
| S2 CI + 独立必需检查 + R03 撤权 | **满足** | F01 同 SHA 复核 PASS（PR #415/`3ac5fd4f`）：CI `53279910627` 9/9 success；必需 check `165021245192` 落 `17854a48` success；F06 撤权 `verdict=true` |
| S3 15 浏览器用例/390/入口/五档/旧壳 | **满足** | F07 `nav-centers` **15 passed**；V07 五档 PASS（390 页面 390/390、表内可滚至末列）；`/applications`、`/procurement` 五档通过；旧壳真实回退通过 |
| S4 真实隔离服务/身份/权限/知识模型MCP | **未满足** | F06 DEF-NAVF06-01..04（已授叶仍 403）+ OBS-05（API 未授权读 200）未修/未裁；四身份仅合成直授；三级写/真实多身份/知识模型MCP获准环境与数据缺口 |
| S5 快照/冲突/演练/收藏/开测不触发迁移 | **部分满足**（遗留签字/核对/可访问性） | NAV-07 已在 5434 副本完成 dry-run/apply/verify/二次 apply/故障/rollback/verify，2026-12-29 目标库已备份迁移（verify diffs 空）；候选 0 新迁移；**遗留**：备份/快照为本地受控不入库、`item.aiapplication` 归属/P-01–P-06 未签、D 只读观察 5433 现 `menu=126` vs 记录 125 待核对、D09 复核缺文档 |
| S6 AC 计划/p95/P/J/R18/未批数据 | **未满足** | 已交 AC-01–13 计划（`AC-01-13_plan.csv`）；28/40 approved（valid 至 2027-07-01）/12 rejected/12 争议已裁/规则 v1 已发布且正式仅评分已批 28 题；但 **p95 未锁**、P-01–P-06 与 J04/J07/J08 未裁、**G2 正式 2/112 不通过**、G3 15/45+300 题 unknown、L1/L2/L3 主表待验且 Q4 先验有失败/缺陷、G1–G5 未签 |

**阻断/退回清单**：`docs/nav/evidence/NAV-F08/blockers_return.csv`（B01–B11，逐项含退回包、复测条件、负责人、到期/复测）。
**纪律**：本包不代签 F06 R1–R4、D09 裁定、G1–G5、业务签认；任一未决项不得写成通过。

---

## 2. S1–S6 逐项复核（`F08开测裁决.filled.csv`）

### S1 — 同一可部署候选与登记：**满足**（附 D08/D09 待审草案）
- **候选**：产品 `17854a48`（PR #410 合并）；首父链 `757c41a9`(docs release)→`17854a48`(#410 F02)→`a8140403`(#408 F04)→`b7b83d9b`(#413 收录 #407 F06/#409 F03/#412 F05)→`3d3cbb25`(#411 应用中心入口/侧栏固定入口)→`96dbb8e6`(#406 系统参数新增)→`09cdb0cd`(#405 召回 ODS)→`6af8e6e9`(#404 merge-gate)。
- **登记**（`NAV-F07/00_candidate_registration.json` + `Harness/changes/2027-01-02-release-0102-navf01/summary.md`）：
  - 本机 arm64：backend `qa-system-backend:17854a48` `045fd8d36c94`；frontend `qa-system-frontend:17854a48` `bcd9cbed546a`，bundle `index-BZo-dRDY.js`；
  - 发布 amd64 tar：backend `925d869fad9d`、frontend `c78c2f8aae24`（内容自证；bundle `index-CXXgX-YX.js` / `index-DTTlEeDi.css`，同源 17854a48）；
  - 迁移：alembic **0235**（0 新迁移）；菜单快照：`menu_config=125 / hidden=22 / roles=7 / organizations=7`（隔离库 `TEMPLATE q4d04`；admin 导航 7 中心/51 唯一叶入口）；配置/开关与角色/模型（`llm_config=7`，活跃 4）已登记；
  - 用例版本：F03 e2e spec/config/support、nav-ui-real、nav-centers、navF05 guard、F02 measure、coverage.json 的 blob SHA 已登记（F07 registration `testCaseVersions`）。
- **挂接核对**：F02 V07 局部 `scroll.x`（五档 PASS）；F05 31 路由模板（独立复测 73 断言 0 失败）；#411 应用目录固定入口/侧栏固定入口（F07 185 组合实测+旧壳）；`/applications`、`/procurement` 路由可达；隐藏页菜单可见性/授权未改（F06/F07）。
- **缺口/附注**：正式 D08/D09 文档缺失（见 §3 待审草案）；F06 R1–R4 未裁属冻结/权限前置（不改变候选登记本身）。

### S2 — 候选 CI + 独立必需检查 + R03 撤权：**满足**
- **F01 同 SHA 复核（B 线，PR #415 `docs/nav-f01-recheck` @ `3ac5fd4f`）= PASS**（`.worktrees/nav-f01-recheck/docs/nav/evidence/NAV-F01/同SHA复核-17854a48.md` 及 `recheck-17854a48/`）：
  - CI run **`53279910627`**（push/main/head `17854a48`，attempt 1）= **success 9/9**（Frontend typecheck+coverage + Backend unit shard 0–3 + Backend integration shard 0–3；0 failed/0 skipped/0 cancelled）；
  - 必需 check **`merge-gate / failure-set-diff`**（id **`165021245192`**，head `17854a48`）= **completed/success**，title「净新增 0 ⇒ 可合并」；判定闸门 run **`53286477480`**（`judged_kind=main push`、基线 `53272870816`/`a8140403` 失败 0、PR run 失败 0、净新增 0/净丢失 0、`tool_exit_code=0`、核心测试集合 OK）；
  - 同 SHA check-runs 12 条（9 CI success + 1 必需 success + 2 非必需 job 级 success）；分支保护必需上下文唯一 `merge-gate / failure-set-diff`；产品树 `17854a48 == 757c41a9`（仅 2 个 Harness release 文档差异）。
- **R03 撤权用例已验证**（F06）：`NAV-F06.md §4` + `NAV-F06/revocation.json`、`revocation-ui.json`：同 JWT 删除 `item.businessObjects` 直授后导航 3→2 码、旧接口同步、浏览器刷新 DOM 二级导航移除该项、复原授权恢复；`verdict=true`。
- **附注**：F01 复核证据在 Draft PR #415 分支（未并入 main，只读可访问）；B 正式复核结论以其证据为准；本包不代判 F01。

### S3 — 15 浏览器用例/390/入口/五档/旧壳：**满足**
- **原 15 浏览器用例全过**：F07 在候选隔离栈执行 `npx playwright test -c e2e/nav-centers.playwright.config.ts --reporter=list` → **15 passed (19.4s)，exit 0**（`docs/nav/evidence/NAV-F07/nav-centers.log` / `nav-centers.exit`；含 390 顶栏菜单按钮可点击、路由高亮、双视角/单视角、旧收藏、404 旧壳回退）。
- **390 触控已修**：F02 V07 五档复测 `assertionsOk=true`（0 失败，`NAV-F07/v07_recheck/summary.json`）：390 页面 `workspace 390/390`、`ChaseDraft content 342/1220 overflow auto`、maxScrollLeft 878、末列表头「操作」+末列单元格可达；详情弹层 `modalContent 374/374`、`ChaseLine 326/890 auto`；菜单开/关 `toggled=true`。V31 390 移动菜单开→关通过（`V31_390x844_menu.png`）。
- **应用目录与采购工作区可达**：F07 fullsite V69 `/applications` 5 视口实测（h1=1、无横滚）；V70 `/procurement` 5 视口实测 → 落地 `/procurement/copilot`（h1=1、无横滚）；V04–V07 采购页实测通过。
- **五档及旧壳冒烟证据**：F07 185 组合（1440/1920×76 + 1280/1024/390×11）真实实测 + 186 张新截图；旧壳真实实测（`ENABLE_NAV_CENTERS=false`，`old_shell_check.json`：nav API **404 `NAV_CENTERS_DISABLED`**、`center-workspace=0`、旧菜单渲染/h1 正常）+ nav-centers 404 旧壳回退用例通过。

### S4 — 真实隔离服务/身份/权限/知识·模型·MCP：**未满足**（部分先验）
- **已有先验**：F07 自建隔离栈（5434 `qa_metadata_test_navf07`、8076/5226、候选 17854a48 代码）+ 合成 admin/biz/tech/none UI 冒烟（`f05_layout_recheck.json#identity`：admin 7 中心/51 叶；biz 2/5；tech 2/12；none 0/0 `center-empty`）；F06 四身份+hidden_grant 矩阵/撤权/隐藏口径；Q4 D05/D06/D07 隔离库 + 真实模型（oMLX `Qwen3.8-27B-4bit`/`deepseek-chat`）+ MCP 真实 JSON-RPC 先验；Q4 B06 PG 腿 15 例通过。
- **缺口（阻断 S4）**：
  1. **F06 DEF-NAVF06-01..04**：已授叶仍 403（V03 po_design、V07 po_chase、V39 tech `/semantic-release`、V09 hidden_grant）未修/未裁；**OBS-NAVF06-05**：API 层未按菜单授权校验（零授权/未授权读接口 200：`/data-domains`、`/kpi-catalog`、`/data-quality/rules` 等）未裁；F07 身份冒烟亦观察到 tech `/semantic-release` 只读/403 方向。
  2. **四身份仅合成直授**（非真实组织 A/B、多角色混合/撤权/治理员/审计账号矩阵）；"三级写"未在授权隔离部署全链联调；应用最小权限真实身份未提供。
  3. **知识/模型/MCP 测试环境与获准测试数据**：无授权隔离部署（固定镜像/独立库/环境变量）与获准真实数据；Q4 先验伴随缺陷/阻塞（D06 L1 20/23，D-Q4D06-01/02；D07 L3 11/14，D-Q4D07-01；D05 L2 13/17；B06 Oracle/MySQL BLOCKED、300 题 unknown；A05 真实模型跑通但 G2 2/112 失败）。
  4. R18 `blockers.md` B-01..B-09/B-18/B-19 未关闭。

### S5 — 目标库快照/冲突/演练/收藏/开测不触发迁移：**部分满足**
- **已有证据**：
  - `NAV-07-5433-target-snapshot.md`（2026-12-29）：目标库 5433 脱敏快照与备份（dump sha256 `b22763e7…`，备份 19,740,083 B；本地 `backups/pg/qa_metadata_2026-12-29_1622.dump` 与 `backups/nav07/target-snapshot-5433_2026-12-29.json` 存在）→ 发现并处置 `item.aiapplication`→`item.aiApplications` 改名冲突（menu 1 行 + favorite 1 行）→ dry-run `conflicts: []`、apply batch `20261229T082612-bf61c9`（menu 84→125）、verify `row/path/effective/favorite/grant diffs 全空`、`currentMenu == postMenu`；`ENABLE_NAV_CENTERS=true` 已开（三消费者 recreate）。
  - `NAV-07.md §4`（5434 隔离副本）：dry-run 零写入、apply、verify、**二次 apply `netChanges=0`**、故障注入 `before_commit` 零部分提交、**rollback 恢复 preMenu**、verify rolledBack 全空、16 集成用例通过；旧叶码 65/65 保留、授权/收藏指纹不变。
  - **候选 0 新迁移**（0235→0235）⇒ 正式开测不触发生产迁移（前提：开测使用隔离副本，不在 5433 写）。
- **遗留（未闭，故部分满足）**：
  1. 备份/脱敏快照为**受控本地文件（gitignore 不入库）**，评审可见性有限（仅主机路径可访问）；
  2. `NAV-07.md §7`：`item.aiapplication` 归属确认与 **P-01～P-06** 仍需业务/菜单管理员签字；
  3. **D 只读观察**（2026-01-02，`SELECT` 只读）：5433 `alembic=0235`、`menu_config=126` 行、`hidden=22`、`centers=7`；与迁移记录 **125 行**差 1 行 → 差额来源需 D09/运维现场核对（不擅自推断）；
  4. D09/Q4-D09 正式复核缺文档（§3）；正式 AC-12 仍需在**授权副本**同候选重跑 dry-run/apply×2/verify/故障/rollback 并销毁副本。

### S6 — AC 计划/p95/P/J/R18/未批数据：**未满足**
- **已有**：`docs/nav/acceptance.md` 提供 AC-01～AC-13 负责人/输入/预期（基线 `ac31c5ad` 已过时，见 §4）；本包新增 `AC-01-13_plan.csv`（逐条指定执行人、四身份、输入、预期、数据批准状态、证据目录）。
- **数据批准现状（按仓内最新，取代旧“0/40”）**：
  - 2027-01-01 `3d85b72a`：40 题 **approved 28 / rejected 12**（D-11/D-17 书面驳回 12 题不进正式分母）；**12 项争议 Q1～Q12 已裁定**；真值 `RECONFIRM/PENDING` 清零；28 题 `reviewer_ref=sunql 孙启琳`、`review_valid_until=2027-07-01`、`model_ref=Qwen3.8-27B-4bit`、`signed_fixture_sha256=e004c819…`；
  - R13 规则 `PROCUREMENT_LINE_JUDGEMENT v1` 已批准并发布（生效 **2027-01-01..2028-01-01**，approvedBy=sunql、publishedBy=platuser）；
  - 正式分母 **28×4=112 键**；A05 正式运行 112/112 唯一主记录，**仅评分已批准 28 题（未获批准数据未用于正式评分）**；但按原 G2 口径 **通过 2/112 = 1.79%**（融合 ≥90% ❌、引用 4.00% ≥95% ❌、核心指标 4.00% 100% ❌、安全失败 58/0 ❌；归因 D-Q4A05-01..06 评测接线/题库契约/评分器误判，真实跨组织越权 0）→ **G2 不通过**。
- **缺口（阻断 S6）**：
  1. **导航性能 p95 基线/口径未锁**：方案 §8.2 要求同环境同身份/数据对比旧/新导航加载 p95（阈值建议基线+20% 或 100ms 取宽），但 NAV-01 未锁、当前无真实同候选环境测量；B08 性能预检显示四组资源（PG×4/Milvus×4/Neo4j×4）未分配、恢复窗口未授权 → 正式 12 组性能实测不能开；
  2. **P-01～P-06 仍在 `menu-map.json.conflicts.pendingDecisions` 未逐项裁定**（业务属性授权叶、指标同码、业务治理页、应用目录 P-04、权限汇总页、P-06 写面授权）；
  3. **J04/J07/J08 未裁/未签**（D07 `pending-items.md` P4/P5：J07 无主内容裁定、J08 依赖未知裁定未签；B04 分工 J04→D01+D08）；
  4. **R18**：主表 `L1.csv` 23 待验 / `L2.csv` 14 待验+2 通过+1 失败 / `L3.csv` 14 待验；Q4 先验 `D05 13/17`（1 待验）、`D06 20/23`（3 失败 D-Q4D06-01/02）、`D07 11/14`（3 失败 D-Q4D07-01）；`B06` G3 仅 PG 15/45、Oracle/MySQL BLOCKED、300 题 unknown；**G1–G5 无一签署通过**（G1/G2/G3/G5 阻断、G4 待验；G2 正式已不通过）；
  5. `acceptance.md` / `NAV-08.md` / `UI-06.md §3.2` 仍按旧基线（`ac31c5ad`/`f15ac59c`）记载状态，需 D09 按最新证据更新。

---

## 3. D08 联合结论 / D09 导航裁定核验（缺正式文档 → 待审草案）

| 项 | 现状 | 处理 |
|---|---|---|
| D08 正式联合结论（Q4-D08 四层决策） | 仅有任务书 `docs/1230/QA_Harness_第四批开发工作包_V1.3/D线/D08_联合验收、冻结及上线建议.md`；无正式产出报告/目录；`Harness/changes/` 无 Q4-D08 | **缺文档** → 提交 `NAV-F08/d08_d09_pending_draft.md` 待审草案（未签、不虚构）；四层草案均 NO-GO（技术合并可接受；业务路径/版本冻结/生产发布 NO-GO） |
| D09 导航裁定（S1–S6/NAV-R08/AC 更新） | 任务书存在；`docs/nav/start-decision.md` **不存在**；`docs/nav/evidence/NAV-R08.md` **不存在**；`acceptance.md`/`NAV-08.md` 未更新 | **缺文档** → 待审草案含 S1–S6 与本包 NO-GO 建议；**不代签**，由 D09 正式执行并更新 `start-decision.md`/`NAV-R08.md`/`acceptance.md`/`NAV-08.md` |

- 历史参考（非本批正式结论）：`UI-06.md §3.2` 曾对 `f15ac59c` 给出 S1–S6 全未满足 NO-GO（V1.1 时期）；R18 `G1-G5.md` 为 2026-12-27 候选 `fe2fe77e` 的旧判定；均不直接外推为 `17854a48` 的结论，本包已按最新证据重核。

---

## 4. `acceptance.md` / UI-06 与最新替代证据对照（不改原文件，供 D09 更新）

| 旧台账记载（`acceptance.md` / `NAV-08.md` / `UI-06.md`） | 最新仓内事实（候选 `17854a48` / main `757c41a9`） | 影响 |
|---|---|---|
| NAV-02 #348 / NAV-05 #345 / NAV-04 #350 / NAV-07 #349「未合入（在途 PR）」 | 均已并入 main（`916936fc`/`2adf3b65`/`3bb03b9a`/`bb657e10` 等，`#354`/`#349`/`#350` 已合） | AC-01～AC-08 的「未合入」阻断消失，但仍需同候选真实证据 |
| 390×844 顶栏遮挡缺陷（`nav-centers` 14 passed/1 failed） | 已修复；F07 在 `17854a48` 重跑 `nav-centers` **15 passed**，V07 五档 PASS | S3/AC-04/AC-05 缺陷闭合 |
| AC-10：40 题业务批准 0/40；12 争议未裁；R13 规则空；正式 40×4=0/160 | **28 approved / 12 rejected**（D-11/D-17）；12 争议 Q1–Q12 已裁；R13 规则 v1 已发布（2027-01-01..2028-01-01）；正式 **28×4=112 键已跑**，G2 **2/112=1.79% 不通过**（D-Q4A05-01..06） | AC-10 仍 **不通过/BLOCKED**（由“未跑”变为“已跑但不通过”） |
| AC-09/11 R18 L1/L2/L3 全待验 | 主表仍待验（L2 L2.06 已更新 2 通过/1 失败）；Q4 D05/D06/D07 隔离先验 13/17、20/23、11/14（含缺陷） | AC-09 仍 BLOCKED/待验；不得以先验代正式 |
| AC-12 目标库 apply 未执行 / 快照缺失 | 2026-12-29 已完成目标库备份/改名/apply/verify（menu 84→125，diffs 空）；候选 0 新迁移；本地备份/快照存在 | S5 主体有证据；遗留签字/现场核对/可访问性（B08） |
| 性能 p95 未锁；P-01–P-06/J07/J08 待决 | 仍未锁/未决（menu-map `pendingDecisions` 全 6 项仍在；D07 P4/P5 未签；B08 四组资源/恢复窗口未授权） | S6 仍不满足 |
| AC-13 无候选 CI | 候选 CI `53279910627` 9/9 success + 必需 check `165021245192` success；F01 同 SHA PASS | AC-13 满足（产品树不变则无需重跑） |
| S1/S2/S3 未满足（旧） | S1/S2/S3 已满足（见 §2；附 S1 D08/D09 待审草案、S2 PR #415 分支证据） | S1–S3 可判满足 |

> `docs/nav/acceptance.md` 和 `docs/nav/evidence/NAV-08.md` 属 D09 交付面；按 F08 任务边界本包**仅对照不修改**，建议 D09 正式更新状态与重测 SHA。

---

## 5. AC-01～AC-13 计划要点（完整表：`NAV-F08/AC-01-13_plan.csv`）

- **四身份口径**（逐条 AC 在 CSV 指定）：**仅业务**（biz，1 中心 business 视角）、**仅技术**（tech，technical 视角）、**双视角**（dual，business+technical）、**无权限**（none，空授权）；admin/ops/审计按需补充；真实身份矩阵仍未提供（见 S4）。
- **逐项要点**（状态/缺口详见 CSV 与 `blockers_return.csv`）：
  - AC-01 菜单完整：**待验**（脱敏快照已取；`item.aiapplication` 归属/P-01–P-06 签字待补；5433 126 vs 125 核对）。
  - AC-02 普通权限：**部分先验**（F06 四身份+撤权+F07 UI 冒烟；OBS-05/真实隔离矩阵待）。
  - AC-03 隐藏项：**矩阵已核/待 R1–R2**（12+2 行不关闭）。
  - AC-04 三级树：**待验**（需同候选真实后端管理树 E2E）。
  - AC-05 路由兼容：**部分先验**（F07 185 组合 + nav-centers 15 passed；同候选真实四身份全矩阵待）。
  - AC-06 视角：**部分先验**（F07 合成四身份冒烟；真实同对象/多身份版本待）。
  - AC-07 业务写面：**阻断**（P-06 未裁；OBS-05 API 边界未裁；真实负向 403 待）。
  - AC-08 应用：**部分先验**（`/applications`、`/procurement` 五档实测；真实采购最小权限/开关矩阵待；DEF-01/02 未修）。
  - AC-09 知识问答：**BLOCKED**（文档权限身份与端到端引用版本未证；D06/D07 缺陷未修；R18 主表未落正式）。
  - AC-10 融合问答：**不通过/BLOCKED**（G2 正式 2/112；须修 D-Q4A05-01..06 并同候选全量 112 键重跑）。
  - AC-11 运维安全：**部分先验**（admin 185 组合实测；F07 四身份部分冒烟；DEF-01..03 与真实功能冒烟待）。
  - AC-12 迁移回滚：**核心演练/目标记录通过**（隔离副本 dry-run/apply×2/verify/故障/rollback + 5433 2026-12-29 记录）；正式须授权副本同候选复跑并销毁，签字/快照可访问性待补。
  - AC-13 CI：**满足**（CI 9/9 + 必需 check success + F01 PASS；无跳过/新失败）。
- **性能样本与 p95 口径**：**未锁定**（方案 §8.2；NAV-01 未含；B08 四组资源/恢复窗口未授权；开测前需锁定测试环境/身份/数据/样本量与阈值并产出同候选旧/新导航 p95 与查询次数）。
- **R18 依赖**：主表 L1/L2/L3 与 Q4 D05/D06/D07 先验/缺陷见 B09；AC-09/10/11 受影响；G1–G5 未签，不代签。
- **目标副本迁移/故障回滚**：NAV-07 已证（B08 遗留）；正式测试不触发生产迁移（候选 0 新迁移）。
- **业务批准有效期**：28 approved 题 `review_valid_until=2027-07-01`（过期需重签，且不得使用 12 题 rejected 或未批准数据评分）；R13 规则生效 `2027-01-01..2028-01-01`；**未获批准数据不得用于正式评分**（A05 正式只评分 approved 28 题，已遵守）。

---

## 6. 阻断/退回清单（`NAV-F08/blockers_return.csv`）

| 编号 | 阻断/缺口 | 退回包/责任包 | 复测/关闭条件 | 负责人 | 到期/复测 |
|---|---|---|---|---|---|
| B01 | F06 R1 存量隐藏口径差（DRIFT-Q4D02-02） | F06/B + D 档案 | 业务裁定 A/B 后按 F06 矩阵复测回填 12 行 | 业务负责人（D09） | 待裁；裁定后同候选复测 |
| B02 | F06 R2 V09 反向可见口径 | F06/B | 业务裁定 A/B | 业务负责人（D09） | 待裁；裁定后复测 |
| B03 | F06 R3 / DEF-01..04 已授叶仍 403 | F06/B + 另包修复 | 业务裁定 + 最小修复后同候选复测四场景 | 业务 + B 修复包 | 修复后复测 |
| B04 | F06 R4 / OBS-05 API 未按菜单授权 | F06/B + 安全 | 裁定边界；若缺陷加统一依赖并负向 API 复测 | 业务/安全 + B | 修复后复测 |
| B05 | D09 canvas/分栏口径（V36/V47/V74） | D09/主控 | 明确维护例外或统一；V74 toast 归因 | 主控/D09 | 裁定后复测 |
| B06 | G7 例外缺期限（D5/DEV-17） | 主控/业务 | 补范围/期限/复测条件 | 业务/主控 | 补齐后关闭 |
| B07 | S4 真实隔离环境/四身份/三级写/知识模型MCP | A/B/C + 发布/环境 | 授权隔离部署+真实身份矩阵+获准数据环境逐项复跑 | A/B/C+环境方 | 就绪后复测 |
| B08 | S5 签字/现场核对/证据可访问 | D/B/运维/D09 | 核对 5433 126 vs 125；补签；授权副本复演并销毁 | D09+运维+业务 | 完成后关闭 |
| B09 | S6 p95/P-01–06/J04/J07/J08/R18/G1–G5 | D/C + 业务/安全 + B5/A5 | 锁 p95；逐项裁定；修 D-Q4A05/D06/D07；重跑 112 键与 L1–L3；G1–G5 签署 | D/C+业务/安全+B5/A5 | 逐项关闭后复测 |
| B10 | D08/D09 正式文档缺失 | D 线/主控 | 正式执行并签认，或主控书面指定草案；更新 acceptance/start-decision/NAV-08 | D 线/主控 | 签认后关闭 |
| B11 | F01 复核证据在 PR #415 分支 | B 线/主控 | 合并或确认保留 commit `3ac5fd4f` 可达 | 主控/B | 关闭或确认保留 |

> **放行条件**：上述 B01–B10 逐项关闭（签字/裁定/证据）且 B11 证据可达后，由**授权决策人**在 F08 裁决单确认 GO，方可按冻结候选 SHA 启动 NAV-08 AC-01–AC-13；开测不自动签收、不切流、不发布。当前 **NO-GO**。

---

## 7. 验证命令与退出码（`NAV-F08/verify_commands.log`）

| 命令 | 退出码 | 实际 |
|---|---:|---|
| `git grep -nE 'AC-0[1-9]|AC-1[0-3]' -- docs/nav/acceptance.md` | 0 | 命中 AC-01～AC-13 台账行（13 条，见日志） |
| `git grep -nE 'S[1-6]' -- docs/nav/evidence/UI-06.md` | 0 | 命中 §3.2 S1–S6 与 §6 复跑条件（见日志） |
| `git diff --check` | 0 | 无输出 |

---

## 8. 证据索引与剩余风险

目录：`docs/nav/evidence/NAV-F08/`

| 文件 | 说明 |
|---|---|
| `../NAV-F08.md` | 本裁决报告 |
| `F08开测裁决.filled.csv` | 6 行 S1–S6 填报副本（不覆盖 `docs/1230` 原件） |
| `AC-01-13_plan.csv` | AC-01～AC-13 计划（执行人/四身份/输入/预期/数据批准/证据目录/准备状态） |
| `blockers_return.csv` | B01–B11 阻断/退回表（责任/复测条件/到期） |
| `d08_d09_pending_draft.md` | D08/D09 缺文档待审草案（未签，不虚构结论） |
| `verify_commands.log` | 任务书验证命令原始输出与退出码 |

关键引用：`docs/nav/evidence/NAV-F07.md`、`NAV-F07/00_candidate_registration.json`、`NAV-F01/同SHA复核-17854a48.md`（PR #415 分支）、`NAV-F06.md`、`NAV-F03/F05_recheck.md`、`NAV-07.md`、`NAV-07-5433-target-snapshot.md`、`docs/nav/acceptance.md`、`UI-06.md`、`Harness/changes/2027-01-01-q4-a05-formal-fusion-acceptance/summary.md`、`2027-01-01-q4-d05/d06/d07/summary.md`、`2027-01-01-q4-b06/summary.md`、`2026-12-31-q4-b08-perf-preflight/summary.md`、`Harness/changes/2027-01-02-release-0102-navf01/{summary.md,runbook.md}`。

剩余风险：
1. **NO-GO 状态下若强行开测**：将违反 S1–S6 准入与总控「阻断清零、例外有授权和期限才推荐冻结」；本包不授权、不代签。
2. **证据时效**：F01 同 SHA 复核位于 Draft PR #415 分支；`acceptance.md`/`NAV-08.md`/`UI-06.md` 仍为旧基线，需 D09 更新；S5 快照/备份为受控本地文件；5433 只读观察 126 行 vs 迁移记录 125 行待核对。
3. **业务批准有效期**：28 approved 题有效至 `2027-07-01`，R13 规则有效至 `2028-01-01`；正式开测须在有效期内，过期需重签；12 题 rejected 不得进入正式评分分母。
4. **R18 旧主表与 Q4 新证据口径差**：主表仍大量待验，Q4 隔离先验不等同 R18 正式通过；G1–G5 未签。
5. **未执行事项**：本包未启动任何服务/浏览器、未修改产品/权限/配置、未写 5433、未改 `acceptance.md`/`NAV-08.md`/他人证据、未合并 PR、未推 main。
