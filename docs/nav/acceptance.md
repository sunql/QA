# NAV-08 · 联合验收与发布判定（AC-01～AC-13 验收台账）

> 状态：**准备完成（用例与台账就绪），未正式签收**
> 日期：2026-12-28 ｜ 分支：`nav/nav-08` ｜ worktree：`.worktrees/nav-08`
> 候选基线（本分支 HEAD）：`ac31c5adecd096294a149608f86d3c930da496d1`（= 当前 main，含 NAV-01/03/06）
> 任务书核对基准：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（已过时；相对它 `frontend backend` 137 files changed / +19624 / −2532，含 NAV-01/03/06 与 V1.5.2 补单）
> 本台账逐 AC 记录前置、输入、预期、实际、证据、责任人、重测 SHA 与状态。**未合入包对应条目不写 PASS**；真实环境/真实身份缺失项写 `待验` / `BLOCKED`，**不代签 G1–G5、不自动发布**。
> 详细证据与命令见 [`docs/nav/evidence/NAV-08.md`](./evidence/NAV-08.md)。

---

## 1. 候选与包合入状态（只按实际 git 记录，不把 PR 标题当合入）

| 包 / PR | 当前状态 | 证据 | 本台账口径 |
|---|---|---|---|
| NAV-01 `#344` | **已合入 main** | `0c51b4f7`（`docs(nav-01)`）；`docs/nav/contract.md`、`menu-map.json`、fixtures、`verify_nav_baseline.py` 在本 worktree | 可复用为契约/样本前置 |
| NAV-03 `#347` | **已合入 main** | `2089a597`（`feat(nav-03)`）；七中心壳/路由匹配/旧壳回退在本 worktree | 可复用；浏览器用例已对其执行 |
| NAV-06 `#346` | **已合入 main** | `ac31c5ad`（`feat(nav-06)`，本分支 HEAD）；局部组件已合入，但 `/applications` 与采购工作区挂接未进 `App.tsx` | 组件单测可参考；挂接待验 |
| NAV-02 `#348` | **未合入（在途 PR）** | `.worktrees/nav-02` 证据：`b940e2e9`（feat），57 + 17 passed；本 worktree 不含其提交 | 依赖条目**待验（待 PR 合并后重测）** |
| NAV-05 `#345` | **未合入（在途 PR）** | `.worktrees/nav-05` 证据：`83515589`/`760b0522`/`970bd52d`，52 新增用例、160 passed | 依赖条目**待验（待 PR 合并后重测）** |
| NAV-04 `#350` | **未合入（在途 PR）** | `.worktrees/nav-02/.worktrees/nav-04` 证据：`bf7482f1`/`f6a9d9f2`，80 + 63 passed；`admin-menu-tree.spec.ts` 未执行 | 依赖条目**待验（待 PR 合并后重测）** |
| NAV-07 `#349` | **未合入（在途 PR）** | `.worktrees/nav-02/.worktrees/nav-07` 证据：`b7d12b8a`（feat），38 passed + 隔离库 `qa_metadata_test_nav07` 演练；目标库 apply 未执行 | 依赖条目**待验（待 PR 合并后重测）**；目标库 apply **BLOCKED** |
| 其他在途 `#334/#337/#338/#339/#342` | **已合入 main** | main 历史含 `7bb420f0`(#334)、`24f0e513`(#337)、`fd303918`(#338)、`d17921ab`(#339)、`d35e53fa`/`ddf96084`(#342) | 仅作背景，不替代 NAV 专项验收 |
| 本包 NAV-08 | 用例 + 台账，**未签收** | 本文件 + `frontend/e2e/nav-centers.spec.ts` + `evidence/NAV-08.md` | 见 §5 正式启动/签收结论 |

> 候选 SHA 尚未冻结：正式签收要求 **02～07 的 P0 汇合到同一候选版本**后再登记重测 SHA；上表各在途 PR 的工作树证据只作前置先验，**不是已签收证据**。

---

## 2. AC-01～AC-13 验收表（方案 §8.1）

状态枚举：`PASS` / `FAIL` / `BLOCKED` / `待验`。未合入 PR 依赖行统一标 `待验（待 PR 合并后重测…）`。

| AC | 验收场景 / 通过标准 | 前置 | 输入 | 预期 | 实际 | 证据（测试 / 路径 / 命令） | 责任人 | 重测 SHA | 状态 |
|---|---|---|---|---|---|---|---|---|---|
| **AC-01** | 管理员有效菜单完整：68 基线叶 + 适用灰度/自定义项均映射或签字；根轨仅有权七中心 | NAV-01（已合）、NAV-02 `#348`、NAV-07 `#349`；目标库脱敏快照与现场签字 | seed `b63c7a93`（12 类 65 项 + 3 可选 = 68）；参考备份 84 行（13 类 71 叶，含自定义 `item.aiapplication`）；`menu-map.json` | 68 有效叶 + 自定义项全部有归属或签字例外；映射 diff=0；根轨仅 `center.*` 七中心 | NAV-01：`verify_nav_baseline.py` exit 0（12 类/65 基础/3 可选/68 唯一码/隐藏 7/退役 3）；NAV-02（未合）：新导航样本与 fixtures 逐字段一致，旧/新有效叶码同一 E(user)；**目标库授权/收藏/菜单脱敏快照缺失，自定义 `item.aiapplication` 与 `item.aiApplications` 冲突未签字** ⇒ 不能签 | `docs/nav/evidence/NAV-01.md §2/§6`；`docs/nav/menu-map.json.conflicts`；`docs/nav/fixtures/nav02/*.response.json`；`.worktrees/nav-02/docs/nav/evidence/NAV-02.md §2/§4`；`python3 -I docs/nav/tools/verify_nav_baseline.py`（exit 0） | D（验收）/ B（授权口径）/ 业务·菜单管理员（签字） | 待候选冻结（当前 `ac31c5ad`） | **待验（待 PR #348/#349 合并后重测；目标库快照与现场签字阻塞）** |
| **AC-02** | 普通权限：未授权中心/组/叶不显示；直接 API 访问仍拒绝；数据范围不能扩大 | NAV-02 `#348`（递归导航/授权兼容）；真实测试身份/测试库 | 真实 PG 用户 direct∪role∪org 并集、空授权、撤权、admin/stub、隐藏叶；API 负向请求 | 未授权项不出现；空集≠全部；admin 仍受 visible/开关约束；`/tree` 非 admin 403；数据范围不扩大 | NAV-02（未合）在隔离库 `qa_metadata_test_nav02` 验证：4 文件 57 passed + 关联 17 passed；含授权并集/空授权/隐藏/开关/收藏同口径与 `/tree` 403 回归。**真实环境身份矩阵与负向请求未执行**（R18 B-01/B-02） | `.worktrees/nav-02/docs/nav/evidence/NAV-02.md §2/§4`（`test_navigation_user_grants_union_and_empty_auth_is_empty`、`test_navigation_admin_still_subject_to_visibility_and_flags`、`test_tree_non_admin_forbidden`、`test_new_nav_old_menu_favorites_and_visible_codes_share_one_effective_set`、`test_old_menu_config_projection_does_not_restore_revoked_grant`） | B（NAV-02）/ D（真实身份复验） | 待候选冻结 | **待验（待 PR #348 合并后重测；真实身份与环境阻塞）** |
| **AC-03** | 隐藏项：祖先隐藏、叶子隐藏、关闭旗标的入口均不被迁移意外打开 | NAV-02 `#348`、NAV-07 `#349`；现场隐藏状态核对 | seed 7 自身隐藏；参考备份 21 有效隐藏（17 自身 + 4 祖先）；`abnormal/hidden-ancestor.json`；灰度 `ENABLE_AI_APPLICATIONS` / `ENABLE_AGENT_ORCHESTRATION` | 有效可见叶码差异 = 0 或签字例外；隐藏祖先整子树不出现；未知/关闭 flag fail-closed | NAV-02（未合）：隐藏祖先/根/开关用例通过（异常 fixtures 参数化），旧接口投影不恢复撤权；NAV-07（未合）：`hiddenAncestorLeaves` 等效隐藏（4 项）与 `RETIRED_VISIBLE` 冲突用例通过。**备份与 seed 漂移（21 vs 7、`section.research` 隐藏、`item.procurementBindings` 可见、`item.adminFeatureRules` 旧挂载）未现场签字**；生产旗标状态未知 | `.worktrees/nav-02/.../NAV-02.md §4`；`docs/nav/fixtures/abnormal/hidden-ancestor.json`；`.worktrees/nav-02/.worktrees/nav-07/.../NAV-07.md §5/§7`；`docs/nav/menu-map.json.conflicts.onSiteVerification` | B（NAV-02）/ D（NAV-07）/ 运维（旗标） | 待候选冻结 | **待验（待 PR #348/#349 合并后重测；隐藏漂移与旗标现场确认阻塞）** |
| **AC-04** | 三级树：组可展开/折叠、父链正确；管理员编辑校验环/孤儿/深度/任意非法 path | NAV-02 `#348`、NAV-04 `#350`；测试服务（`admin-menu-tree.spec.ts` 需真实后端） | 三层菜单行/管理 API 请求；非法环/四级/叶子挂子项/非法 path/code 篡改/删除引用；浏览器七中心三级导航 | 合法形状可创建/换组且 id/code/授权/收藏不变；非法形状 422 无部分写入；**禁止危险级联删除**；UI 分组可折叠且 `aria-expanded` 正确 | NAV-04（未合）：`test_menu_tree_api.py` 22、`test_rbac_api.py` 47、`test_menu_config_delete_guard.py` 11（合计 80 passed）；前端 3 文件 52 passed（`menuTree` 28 / `menuGrantModal` 14 / `AdminMenusPage` 10）。NAV-04 的 Playwright `admin-menu-tree.spec.ts` **未执行**（5173 被共享 docker 栈占用，未碰共享栈）。NAV-08 浏览器 mock 用例 14 passed（含 1920/1440/1280 分组折叠、1024 键盘、390 Drawer 内容）；**390 顶栏遮挡缺陷 1 failed**（见 §3/§4） | `.worktrees/nav-02/.worktrees/nav-04/docs/nav/evidence/NAV-04.md §3/§4`；`frontend/e2e/nav-centers.spec.ts`；`npx playwright test -c e2e/nav-centers.playwright.config.ts`（14 passed / 1 failed） | B（NAV-04）/ A（NAV-03 缺陷）/ D（E2E） | 待候选冻结 | **待验（待 PR #348/#350 合并后重测；NAV-04 E2E 待隔离后端复跑）** |
| **AC-05** | 路由兼容：原 path、动态详情、旧书签、收藏、重定向、query tab 均可定位；无误高亮 | NAV-03（已合）；真实导航接口依赖 NAV-02 `#348` | 旧 path/详情/redirect/query 深链/未知路径/未授权路径；旧叶 code 收藏 | 最长路径/query/详情命中正确叶；未知与未授权不高亮不回落；旧收藏仍以旧 code 为键 | NAV-03（已合）组件测试覆盖路由矩阵（`routeMatcherCenters.test.ts` 32 例、`AppLayoutCenters.test.tsx` 24 例等，5 文件 94 passed 本轮复跑 exit 0）；NAV-08 浏览器 mock 用例通过：`/data-quality?tab=reports`、`/data-quality/generate`→`?tab=generate`、`/data-quality/rules/batch-create`、`/ontology?tab=drafts&draftKey=`、`/preview`、`/workflow/definitions`、未知路径兜底 `/home` 不高亮、未授权 `/ontology` 不高亮、旧收藏星标与 PUT、404 回退旧壳 | `docs/nav/evidence/NAV-03.md §4/§5`；`frontend/e2e/nav-centers.spec.ts`（路由高亮/未授权/旧收藏/404 回退用例，浏览器 mock）；`npx vitest run src/tests/routeMatcherCenters.test.ts ...`（exit 0） | A（NAV-03）/ D（E2E）/ B（NAV-02 真实接口） | 待候选冻结 | **待验（待 PR #348 合并后重测；当前仅 fixtures/mock 证据）** |
| **AC-06** | 视角：单视角用户仅拥有授权入口；双视角切换同一资产；无重复实体 | NAV-05 `#345`、NAV-02 `#348` | 仅业务/仅技术/双视角/无权限身份；同一对象 `SUPPLIER` 读模型；navigation fixtures | 单视角不渲染切换器；双视角默认业务；切换保留/回落合法；同一 code 不复制实体；视角不作为授权 | NAV-05（未合）：`dataPerspective.test.tsx` 34 + `dataPerspectiveWorkbench.test.tsx` 18（共 52）通过；同对象 code/revision/版本一致，业务字段白名单/技术字段只读；**真实浏览器与真实多身份未执行**。NAV-08 浏览器 mock：双视角切换（`/business-objects`→`/local-import`→`/data-domains`）与单视角隐藏切换器通过（仅壳内视角，非真实服务） | `.worktrees/nav-05/docs/nav/evidence/NAV-05.md §4–§6/§10`；`frontend/e2e/nav-centers.spec.ts`（双视角/单视角用例） | C（NAV-05）/ D（真实环境）/ B（NAV-02 推导） | 待候选冻结 | **待验（待 PR #345/#348 合并后重测；真实身份与真实库同 ID 版本待验）** |
| **AC-07** | 业务维护：无相应动作权限不能写字段；技术字段不因业务修改被覆盖 | NAV-05 `#345`；P-06 业务/技术写面授权方案未决；真实权限环境 | 非 admin/业务维护者写请求；业务视角字段编辑 payload；草稿阻塞 | 无权限写入 403 且数据不变；业务保存不含 `sourceColumn`/`dataType` 等技术键；草稿未发布不进入直写 | NAV-05（未合）：前端白名单/技术字段保护/只读降级与后端既有 `requireAdmin`/作用域/`expectedRevision`/`assertNoOpenDraft` 核对，`dataPerspectiveWorkbench` 覆盖；**P-06 未决，未开放非 admin 写面，不能签为“业务维护闭环通过”**；真实负向 API 403 实测待验 | `.worktrees/nav-05/docs/nav/evidence/NAV-05.md §6/§8/§10`；`docs/nav/contract.md §11`；`docs/nav/menu-map.json.conflicts.pendingDecisions`（P-06） | C（NAV-05）/ B（权限方案）/ 安全（评审） | 待候选冻结 | **待验（待 PR #345 合并后重测；P-06 未决阻断）** |
| **AC-08** | 应用：采购为一个应用；应用内权限独立且工作区路径不丢；设计/运行开关受控 | NAV-06（已合局部组件）；NAV-03 挂接 `/applications` 与 `/procurement` 工作区布局；P-04 评审；NAV-02 `#348` 真实接口 | 采购最小权限用户（仅催货等）、设计授权、无权限；两开关矩阵；采购旧路径/深链/收藏 | 卡片仅由有效 workspace 子功能推导；无权限看不可见；设计/运行互不推导；旧路径/深链/收藏保留；无空入口 | NAV-06（已合组件）：定向 47 passed（新增 35：`applicationDirectory*.test.tsx`）、`npm run build` exit 0；**组件未接入 `App.tsx`（`/applications` 与 `/procurement` 工作区布局尚未挂接）**；真实浏览器/多身份未执行；P-04 待评审 | `docs/nav/evidence/NAV-06.md §3/§4/§7/§8` | C（NAV-06）/ A（NAV-03 挂接）/ D（真实浏览器） | 待候选冻结 | **待验（待挂接与 P-04 评审；真实采购 E2E 未执行）** |
| **AC-09** | 知识问答：文档进入知识资产、检索及引用有效版本、权限不变 | 真实环境（独立部署/文档权限身份/检索与模型服务）；R18 三条业务路径台账 | 两种文档权限身份、导入/检索/引用版本/撤权；R18 L1/L2/L3 台账 | 文档进入知识资产；引用有效版本；撤权后不可读；L1/L2/L3 对应步骤通过 | 本包未改知识业务代码；NAV-08 浏览器 mock 仅验证导航到文档/预览路由（`/preview`→`item.documents`）。R18 台账：L1 23 / L2 17 / L3 14 行**全部待验**（无授权隔离部署/真实身份/浏览器/模型）；无真实端到端引用版本证据 | `Harness/changes/2026-12-27-v152-r18/L1.csv`、`L2.csv`、`L3.csv`、`blockers.md`（B-01/B-02/B-03/B-06） | D（E2E）/ C（文档）/ 发布·环境方 | 未冻结（无候选） | **BLOCKED（真实环境/真实身份/真实模型与文档权限未提供；R18 台账全待验）** |
| **AC-10** | 智能问答：结构化/非结构化融合能力及原有问答功能不退化 | 真实模型/融合环境；业务批准题库与规则 | 40 题 × 4 模式；真实模型端点/凭据；R13 获准规则 | 融合正确率 ≥90%、引用准确率 ≥95%、越权 0；原有问答不退化 | R17 台账：40 题业务批准 **0/40**（全 `candidate`）、12 项争议 **0/12 裁定**、R13 规则空表、正式 40×4 **0/160**；既有候选预跑 24/32（75%，official=false）**不计正式**。R18 G2 判定 **阻断（不可签）**。无真实模型/凭据 | `Harness/changes/2026-12-27-v152-r17/summary.md §2/§5`、`pending-signatures.md`、`disputes.csv`；`Harness/changes/2026-12-27-v152-r18/G1-G5.md §2`；`Harness/changes/2026-12-22-v15-int03/issues.md`（I-01/I-02） | A5（R17）/ 业务负责人 / 法务·采购·数据·安全 / A（问答） | 未冻结（无候选） | **BLOCKED（业务批准 0/40、12 项争议未裁、真实模型/凭据缺失；R17/R18 既有阻塞）** |
| **AC-11** | 运维安全系统：流程、模型、工具、监控、审计、用户/组织/角色/菜单、个人信息入口正常 | 七中心导航（NAV-02 `#348`）+ 真实环境与真实身份功能冒烟 | 运维/安全/系统管理各中心叶与页面；真实登录身份 | 各入口可达且功能正常；无权入口不显示；旧入口（首页/知识/运维/审计/系统管理）正常 | NAV-08 浏览器 mock：七中心轨顺序与切换（`center.ops`→`/models` 等）、折叠、面包屑、空/错态通过（14 passed）；**真实环境功能冒烟未执行**（R18 B-01/B-02/B-03） | `frontend/e2e/nav-centers.spec.ts`（三栏/390/路由用例）；`Harness/changes/2026-12-27-v152-r18/blockers.md` B-01–B-03 | D（E2E）/ A/B/C（各页面）/ 发布·环境方 | 待候选冻结 | **待验（真实环境/真实身份未提供；仅浏览器 mock 与组件证据）** |
| **AC-12** | 迁移回滚：dry-run、两次 apply、verify、rollback 都通过；不删除码/授权，不覆盖未批准字段 | NAV-07 `#349`；**目标库现场核对与脱敏快照（NAV-01 结论②）**；生产库操作另行授权 | 隔离旧 12 类 65 项夹具（77 行，`qa_metadata_test_nav07`）；目标库 `qa_metadata` @5433 当日备份 | 隔离演练全部通过且指纹一致；目标库演练证据完整；回滚恢复原父级/可见性且并发改动不覆盖；**禁止 DELETE 码/授权** | NAV-07（未合）：隔离库演练完成——dry-run zero write、apply（created 41 / moves 65 / menu 77→118 / grants 与 favorites 指纹不变）、verify、二次 apply netChanges=0、故障注入零部分提交、rollback 恢复 preMenu 指纹、verify rolledBack 全通过（`test_nav_migration.py` 16 例；相关 38+57+129+29 passed）。**目标库 apply 未执行，阻塞于 NAV-01 结论②（缺脱敏快照/现场冲突/P-01～P-06）**；未经授权不得迁移生产库 | `.worktrees/nav-02/.worktrees/nav-07/docs/nav/evidence/NAV-07.md §3–§5/§7`；`docs/nav/migration-manifest.md`（NAV-07）；`docs/nav/evidence/NAV-01.md §6 结论②` | D（NAV-07/08）/ B（复核）/ 运维·授权管理员（备份与现场签字） | 待候选冻结 | **待验（待 PR #349 合并后重测）；目标库 apply：BLOCKED（未经确认不得迁移生产库）** |
| **AC-13** | CI：所有现行必需检查和 Merge Gate 通过，无未经登记新失败；无基线作弊 | 02～07 P0 合入同一候选 SHA；远端 CI 权限 | 候选冻结 SHA；`.github/workflows/ci.yml` / `merge-gate.yml` 实际运行；本轮本地构建/测试 | `merge-gate / failure-set-diff` 与 Frontend/Backend 必需 job 在**候选 SHA** 绿灯；无未经登记新失败；放宽阈值/跳过测试 = 0 | 本轮本地：`npm run build` exit 0；`npx tsc -b` exit 0；靶向 vitest 5 files / 94 tests exit 0；NAV-08 e2e 浏览器 mock **14 passed / 1 failed**（390 顶栏遮挡，新发现缺陷见 §3/§4）。**尚无 02～07 汇合的候选 SHA，无候选 PR/CI 证据**；R18 记录的历史候选 `fe2fe77e` 必需 check failure 不可外推到当前 main。未修改覆盖率/基线/门禁 | 本地日志见 `docs/nav/evidence/NAV-08.md §4`；`Harness/changes/2026-12-27-v152-r18/G1-G5.md §1`；`.github/workflows/ci.yml`、`merge-gate.yml` | B5（门禁/基线）/ D（候选冻结与复跑） | 待候选冻结 | **待验（02～07 汇合同一候选 SHA 后核对必需检查；当前无候选 CI）** |

> 状态计数（本轮）：`PASS 0 / FAIL 0 / BLOCKED 2（AC-09、AC-10） / 待验 11（AC-01～AC-08、AC-11～AC-13）`。
> 其中独立登记的 UI 缺陷 1 项（§3/§4）不计入 AC 通过；任何 AC 均**未**以 mock/fixtures 证据签为 PASS。

---

## 3. 浏览器用例执行结果（本轮，浏览器层 mock）

- 用例：`frontend/e2e/nav-centers.spec.ts`（13 个 `test` 定义，其中三档桌面视口参数化 → **15 个执行用例**）
- 配置：新增 `frontend/e2e/nav-centers.playwright.config.ts`（专用端口 5175；`reuseExistingServer:false`；**未修改**根 `playwright.config.ts` 或既有 spec）。原因：本机 5173 被共享 docker `qa-frontend` 占用，复用会跑到旧构建/共享数据面（与 `ont10.playwright.config.ts` 同一先例）。
- 命令：`cd frontend && npx playwright test -c e2e/nav-centers.playwright.config.ts`
- 结果：**14 passed / 1 failed**（exit 1）
  - 通过：1920×1080 / 1440×900 / 1280×800 三栏布局与选中态/面包屑/分组折叠/无横向溢出；1024×768 图标轨浮层 + Tab 顺序 + Esc 恢复焦点 + Enter/Space 键盘；390×844 Drawer 内容与键盘开关；路由高亮（深链/重定向/详情/旧书签/未知不高亮/未授权不高亮）；旧收藏 code 星标与全量 PUT；双视角切换与单视角隐藏切换器；空授权空态；5xx / 网络错误 + 重试 + 不回退旧壳；404 旧壳回退与旧收藏。
  - **失败（缺陷，非用例问题）**：`390×844：顶栏「打开菜单」按钮可被指针点击（不被他控件遮挡）`
    - 现象：390 宽下 `CenterTopBar` 右侧控件（主题 Switch/LanguageSwitch/MessageBell/首页快捷/用户菜单）总宽超出可用宽度且 `topBarRight{flex-shrink:0}`，左侧菜单按钮/品牌被挤压覆盖；点击菜单按钮时被 `.ant-switch-handle` 拦截 `pointer events`（`locator.click` 超时）。
    - 影响：**390×844 档 Drawer 无法用指针打开**，仅能键盘打开；不满足方案 §2.4 / §8.2 移动端验收。
    - 证据：`frontend/e2e/nav-centers.spec.ts:261/270` 失败日志（`<div class="ant-switch-handle"> ... intercepts pointer events`）；失败时截屏保留于运行期 `frontend/test-results/.../test-failed-1.png`（未入库）。
    - 归属：**A 线 NAV-03（`CenterTopBar` / `centers.module.css`）**；本包不改共享导航/theme，登记退回 A 线修复后重跑本用例。
- 说明：该 spec 仅验证**浏览器层 mock**（fixtures / `menu-map.json` 推导的合成响应），**不是**真实后端/真实账号/真实库的联验证据；真实环境仍按 §4 待验/阻塞。

---

## 4. 阻塞 / 待核清单（单列）

| # | 阻塞 / 待核项 | 现状与影响 | 证据 | 责任人 | 关闭 / 复跑条件 |
|---|---|---|---|---|---|
| ① | **目标库授权脱敏快照缺失 + 现场冲突未关闭** | ① 无当前目标库（5433 `qa_metadata`）授权/收藏/菜单脱敏快照（仅 2026-12-27 20:14 参考备份，早于 #343，非授权副本）；② 自定义 `item.aiapplication` 与可选 `item.aiApplications` 同路由 `/admin/ai-applications`（1 条收藏引用、无授权引用）归属未定；③ 隐藏漂移：备份 21 有效隐藏 vs seed 7，`section.research` 备份 hidden、`item.procurementBindings` 备份 visible；④ `item.adminFeatureRules` 备份仍挂 `section.analytics`（`collapse_analytics_menu` 是否已执行未知）；⑤ 退役码 `item.supplier360`×2、`item.supplierRisk`×2 仍被授权引用（禁 DELETE，只隐藏/回滚）；⑥ 生产旗标 `ENABLE_AI_APPLICATIONS` / `ENABLE_AGENT_ORCHESTRATION`（及新 `ENABLE_NAV_CENTERS`）状态未知 | `docs/nav/evidence/NAV-01.md §6 结论②与 §8`；`docs/nav/menu-map.json.conflicts.onSiteVerification` / `customItems` / `retired`；`.worktrees/nav-02/.worktrees/nav-07/docs/nav/evidence/NAV-07.md §7`；`Harness/changes/2026-12-27-v152-r18/blockers.md` B-01/B-02 | D（只读导出/核对）+ 授权管理员 + 业务/菜单管理员 + 运维 | 目标库脱敏导出（含当前 SHA/时间、逐用户有效叶码）；自定义项归属书面签字；隐藏/父级/旗标逐项 diff 签字；未确认项不迁移 |
| ② | **NAV-07 目标库 apply 阻塞** | 迁移工具/隔离演练已完成，但**目标库 apply 未执行**；未经书面确认与授权**不得迁移生产库 / 不得对 5433 写入**；本包未连接/未写入 5433 | `NAV-07.md §4/§7`；`docs/nav/evidence/NAV-01.md §6 结论②` | D（NAV-07 执行/演练）+ B（复核）+ 运维/授权管理员（备份） | ① 全部关闭 + 目标库当日备份 + 书面授权；先只读 `dry-run` conflicts=[]；再 `apply`/`verify`/回滚演练证据（按 `NAV-07.md §7` 命令与指纹） |
| ③ | **真实浏览器 / 真实身份 / 真实模型 / MCP 环境** | 无授权隔离部署（独立部署 SHA/镜像/独立库实例）、真实身份矩阵（组织 A/B、管理员、普通、撤权、治理员、审计）、真实浏览器走查、真实模型凭据（8888 无 key/401）、真实 MCP 客户端/Bearer、外部告警通道、恢复窗口 | `NAV-03.md §6/§7`；`NAV-05.md §10`；`NAV-06.md §8`；`NAV-04.md §7 #1`；`Harness/changes/2026-12-27-v152-r18/blockers.md` B-01–B-09、B-18/B-19 | 发布负责人 / 环境方 / D1 / A·B·C 线 | 提供隔离部署 + 真实账号（脱敏别名）+ 凭据 + 恢复窗口后，按本台账与 R18 L1/L2/L3 逐项复跑并归档截图/网络日志 |
| ④ | **40 题业务批准 0/40、12 项争议未裁与 G1–G5 未签** | R17：40 题全 `candidate`（批准 0/40、`reviewer_ref` 空）、12 项争议 Q1～Q12 全部未裁定、R13 获准规则 `rules: []`、正式 40×4 = 0/160；R18：G1–G5 五项“通过”列均为 0（G1/G2/G3/G5 阻断、G4 待验），未代签 | `Harness/changes/2026-12-27-v152-r17/summary.md §2/§5`、`pending-signatures.md`、`disputes.csv`、`artifacts/freeze-manifest.json`；`Harness/changes/2026-12-27-v152-r18/G1-G5.md §2/§5`、`blockers.md` B-04/B-05/B-16/B-17 | 业务负责人（采购/法务/数据/安全/会话）+ A5 + D 总控 + 四线 | 逐题签核并填 `reviewer_ref`；12 项争议裁定回写审批册；R13 规则独立审批发布；收齐 R12/R17/R19/R20/恢复对账后逐项签 G1–G5；**本包不代签** |
| ⑤ | **导航加载性能 p95 基线未锁** | 方案 §8.2 要求同环境对照 p95（建议不超过基线 +20% 或 100ms，取较宽者），由 NAV-01 锁定测试环境及阈值；NAV-01 未锁定（合同/映射未含性能基线），本包无同身份同数据真实环境可测 p95；NAV-02 仅在测试中断言 3→30 节点保持 3 条 SQL（无 p95） | `docs/1227/.../参考/Easy_AI_Plat_七大中心UI设计与重构实施方案_V1.0.md §8.2`；`NAV-02.md §2 #6/§4` | D（测量）+ B（查询计数回归）+ 环境方 | 锁定测试环境/身份/数据与阈值（NAV-01 补证或书面阈值）；在真实候选上对比旧/新导航加载 p95 与请求/查询次数，记录脱敏 trace |
| ⑥ | **J07/J08、P-01～P-06 待确认** | R18 权限裁定：J04 策略未裁、**J07「经授权治理人员」角色不存在**、**J08 存量无依赖历史口径未决**；NAV 未决项：**P-01** 业务属性授权叶、**P-02** 指标同码呈现、**P-03** 业务治理独立页、**P-04** 应用目录 `/applications`、**P-05** 权限设置汇总页、**P-06** 业务/技术写面授权 | `docs/nav/menu-map.json.conflicts.pendingDecisions`；`docs/nav/contract.md §11/§12`；`Harness/changes/2026-12-27-v152-r18/blockers.md` B-14；`Harness/changes/2026-12-27-v152-r18/G1-G5.md §3` | 产品 / B / C / 安全评审 / D1 / D2 / A5 / 业务负责人 | 逐项书面定稿入 manifest/迁移计划；裁定前按契约保守口径处理，不得静默放宽权限；J07/J08 未签不认定已解决 |
| ⑦ | **本轮新发现 UI 缺陷：390×844 顶栏遮挡** | `CenterTopBar` 在 390×844 下右侧控件（主题/Language/消息/首页/用户）覆盖左侧菜单按钮与品牌，`.ant-switch-handle` 拦截指针事件 ⇒ Drawer 无法用指针打开（键盘可） | `frontend/e2e/nav-centers.spec.ts:261/270` 失败日志（14 passed / 1 failed）；`docs/nav/evidence/NAV-08.md §3` | **A 线 NAV-03（owner）**；D 复测 | 修复 `CenterTopBar`/`centers.module.css` 移动端布局；复跑 `nav-centers.spec.ts` 15/15 通过；不得以放宽用例/删除断言通过 |

---

## 5. 发布 / 退回判定与本阶段结论

| 判定 | 结论 | 依据 |
|---|---|---|
| **本阶段（NAV-08 准备工作）是否完成** | **用例与验收台账已就绪**（DONE_WITH_CONCERNS） | 新增 `nav-centers.spec.ts` + 专用配置 + 测试支撑 `e2e/support/navCentersMock.ts` + 本台账 + 证据；本地 build/tsc/靶向 vitest 通过；浏览器 mock 14/15 通过，1 项新缺陷已登记 |
| **是否具备正式启动（联合签收）条件** | **否 / 不具备正式签收条件** | 02/04/05/07 的 PR（#348/#345/#350/#349）尚未合入同一候选；07 目标库 apply 阻塞（§4①②）；真实浏览器/身份/模型/MCP 环境缺失（③）；40 题批准 0/40、12 争议未裁、G1–G5 未签（④）；性能 p95 未锁（⑤）；未决项 P-01～P-06/J07/J08（⑥）；并新增 390 顶栏缺陷（⑦）。**可先继续用例完善、隔离预演与缺陷修复，不进入正式签收。** |
| **可否合并（本包）** | 可独立提交/供 B5 登记（仅新增 e2e 用例/配置与 `docs/nav/**`，未改业务代码/阈值/基线）；**不等于 NAV 专项可合并发布** | `git status` 仅本包文件；`npm run build` exit 0；`npx tsc -b` exit 0；vitest 5 files/94 tests exit 0 |
| **可否灰度 / 发布** | **否（不通过）** | 任一 AC BLOCKED/待验；真实环境缺失；G1–G5 未签；新缺陷未修复；**不自动发布、不动生产** |
| **正式签收前置** | ① 02～07 P0 合入**同一候选 SHA** 并登记；② 07 目标库脱敏快照 + 现场冲突签字 + 隔离/目标库迁移回滚演练证据完整（获授权后）；③ 真实环境/真实身份/真实模型/MCP 就绪；④ 40 题批准 + 12 争议裁定 + R13 规则发布；⑤ R18 全部阻塞关闭并按同 SHA 重跑受影响链路；⑥ 候选 SHA 的 CI 必需检查（含 `merge-gate / failure-set-diff`）与三轮完整 CI 通过；⑦ 390 顶栏缺陷修复并复跑 15/15；⑧ G1–G5 由有权人签署（本包不代签） | 本台账 §2–§4；`NAV-08_联合验收与发布判定.md` 验收条件 |

## 6. 纪律与边界声明

- 未新增 `api/*.ts` 导出函数；未新增硬编码分页列表；未改覆盖率阈值/CI 基线/门禁/保护规则；未改后端代码与 alembic 迁移（head 维持 `0233`）。
- 未改 `App.tsx` / 共享导航 / theme / 其他包代码；未改既有 spec/配置（仅新增本包 e2e spec 与专用 config，并报告原因）。
- 未 push / 未开 PR / 未合并；未连接/写入 5433 `qa_metadata`；未动生产；未提交令牌、生产快照或真实用户明细。
- 所有未执行/外部阻塞项保持 `待验` / `BLOCKED` 并给出责任人与复跑条件；**未伪造 PASS、未代签 G1–G5**。
