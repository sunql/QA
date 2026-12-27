# NAV-01 · 证据与结论（基线盘点与契约冻结）

> 状态：**DONE_WITH_CONCERNS**（交付物完成、契约可开发；目标库迁移结论②**不签通过**，缺当前目标库授权快照与现场确认）
> 日期：2026-12-28 ｜ 分支：`nav/nav-01` ｜ worktree：`.worktrees/nav-01`
> 实际基线（`origin/main` / `HEAD`）：`b63c7a93ec13d42e19a763e635ea518b5863f409`
> 任务书核对基准：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（已过时，见 §2）
> 候选分支：`nav/nav-01`（从 `b63c7a93` 派生；交付提交见 git log，提交信息 `docs(nav-01): ...`）
> 本包仅写 `docs/nav/**`，未改业务代码 / seed / 测试 / 迁移，未执行 seed，未连接或写入 5433 `qa_metadata`，未 push/合并。

---

## 1. 交付物清单（改动文件）

| 文件 | 说明 |
|---|---|
| `docs/nav/menu-map.json` | 68 个有效 item code（65 基础 + 3 可选）+ 3 个退役码单列 + 7 中心 / 34 分组 / 3 投影别名 / 默认页规则 / 冲突与现场核对项 / 候选差异 |
| `docs/nav/contract.md` | 冻结契约：新接口、旧接口兼容、`ENABLE_NAV_CENTERS`、元数据落点、权限、路由、状态与异常、fixtures、02 待改项、写面权限边界 |
| `docs/nav/fixtures/navigation.{business,technical,procurement,empty}.json` | 业务 / 技术 / 采购 / 空授权四份最小响应（合成，`_synthetic:true`） |
| `docs/nav/fixtures/abnormal/{cycle,missing-parent,hidden-ancestor,duplicate-code}.json` | 异常树样本（合成） |
| `docs/nav/fixtures/README.md` | fixtures 口径与 synthetic 声明 |
| `docs/nav/tools/verify_nav_baseline.py` | 只读核对工具（AST 解析 seed、比对 menu-map/fixtures；不连接 DB） |
| `docs/nav/evidence/NAV-01.md` | 本文件 |

未新增/修改任何业务模块、seed 脚本、测试用例、alembic 迁移；未执行 seed。

---

## 2. 基线漂移与实库核对

### 2.1 `fe2fe77e` → `b63c7a93` 差异

`git rev-parse HEAD origin/main` 二者均为 `b63c7a93ec13d42e19a763e635ea518b5863f409`。相对任务书基准 `fe2fe77e`，`frontend backend` 共 82 文件变更（+9954/−2356），其中与 NAV-01 直接相关：

| 变更 | 影响 |
|---|---|
| **#343 `refactor(menu): 收口智能分析分区`**（`7931358b`）改 `backend/scripts/seed_menu_config.py` | 13 类 68 项 → **12 类 65 项**；移除 `section.analytics` 与 `item.supplier360` / `item.supplierRisk` / `item.reports`；`item.adminFeatureRules` 改挂 `section.bizConfig`（sort_order 365，可见） |
| #343 新增 `backend/scripts/collapse_analytics_menu.py` | 存量库幂等收口：`section.analytics` 隐藏墓碑、`item.adminFeatureRules` 改挂、3 退役项 `visible=False`；**只 UPDATE 不 DELETE** |
| #343 改 `frontend/src/App.tsx` | 删除 `/supplier-360`、`/supplier-risk`、`/reports` 三个路由及对应页面/API/测试 |
| 其它 78 个文件 | 与本包映射无关的 V1.5.2 补单（R12～R20、CI 基线等） |

### 2.2 实测基线数字（`b63c7a93` seed，非沿用旧数）

工具输出：`python3 -I docs/nav/tools/verify_nav_baseline.py` → exit 0。

| 指标 | 实测值 | 说明 |
|---|---:|---|
| seed 一级类 | **12** | 无 `section.analytics` |
| seed 基础叶 | **65** | `seed_menu_config.ITEMS` |
| 可选灰度叶 | **3** | `item.aiApplications`（`ENABLE_AI_APPLICATIONS`）、`item.agentOrchestration` + `item.agentTasks`（`ENABLE_AGENT_ORCHESTRATION`） |
| 唯一 item code | **68** | 65 + 3；无重复 code、无重复 path、无缺失 parent |
| 全部行（12+68） | 80 | 其中 `seed_menu_config`+`seed_agent_orchestration` = 79 行（基线快照测试口径） |
| 有效隐藏（b63c7a93） | **7** | 全部为**自身** `visible=false`；祖先隐藏 **0** |
| 有效隐藏 code | 7 条 | `item.wikiConflicts`、`item.wikiSuggestions`、`item.wikiCoverage`、`item.procurementRfq`、`item.procurementBindings`、`item.procurementKnowledge`、`item.changePassword` |
| 退役码（不在 seed） | **3** | `item.supplier360`、`item.supplierRisk`、`item.reports`（#343 下线，单列 `menu-map.json.retired`，disposition=下线） |

旧口径说明：`fe2fe77e` 为 13 类 68 项；隐藏 11 = 7 自身隐藏 + 4 个被隐藏祖先 `section.analytics` 连带隐藏（`supplier360` / `supplierRisk` / `reports` / `adminFeatureRules`）。#343 后 `adminFeatureRules` 改挂可见分区、3 退役项与 `section.analytics` 退出 seed ⇒ **当前基线有效隐藏 = 7**，旧「11 个」不再适用。

### 2.3 候选 `menu-map.candidate.json` 对齐差异

候选 71 条（基于 fe2fe77e 的 68 基础 + 3 可选），与 `b63c7a93` 实测集合差：

| 类别 | 结果 |
|---|---|
| 候选有、当前 seed 无（缺失） | 3 条：`item.reports`、`item.supplier360`、`item.supplierRisk`（#343 已下线，**不可迁移**，单列 `retired`） |
| 当前 seed 有、候选无（新增） | 0 条 |
| code 改名 | 0 条 |
| 改路由（公共 68 码） | 0 条（3 条退役码路由已在 App.tsx 删除） |
| 重复 code / 重复 path | 0 / 0 |
| 父级差异 | `item.adminFeatureRules`：候选 `oldParent=section.analytics`（旧），当前 seed `section.bizConfig`；隐藏标记随之由 true→false |
| 展示名调整 | 34 条（候选方案展示名 vs seed label_key/i18n 渲染值；均非 code 变更，清单见 `menu-map.json.diffs.labelChanges`；如 `item.chat` SI智脑→智能问答、`item.documents` 文档中心→文档管理、`item.ontology` 本体管理→本体类/模型管理） |

### 2.4 App.tsx 路由核对（含重定向 / 参数详情 / 灰度）

- 68 个有效 item code 的 path 全部在 `frontend/src/App.tsx` 有路由：**66 精确路由 + 2 重定向**（`/data-quality/generate` → `/data-quality?tab=generate`、`/data-quality/reports` → `/data-quality?tab=reports`），缺失 0。
- 灰度 3 项路由均已在 App.tsx：`/admin/ai-applications`（`ENABLE_AI_APPLICATIONS`）、`/agent-orchestrations`、`/agent-tasks`（`ENABLE_AGENT_ORCHESTRATION`，后端整组路由也由该开关控制注册）。
- 额外 App 路由 13 条（无独立菜单码）：`/login`、`/`（→`/home`）、`*`（→`/` 兜底）、`/data-quality/rules/batch-create`、`/data-quality/reports/{new,compare,:id,share/:token}`、`/business-objects/:code`、`/documents/workbook-review/:catalogId`、`/preview`、`/research/{history,:id,:id/report}`。映射规则已冻结在 `contract.md` §7。
- 已删除路由：`/supplier-360`、`/supplier-risk`、`/reports`（#343）。

### 2.5 参考备份只读核对（**非授权测试副本**，不导入 5433）

本机 `~/qa-local-backups/qa_metadata_20261227_2014.sql`（2026-12-27 20:14，**早于 #343 合并 00:22**）仅作只读解析，未导入任何库：

- 行形态：`menu_config` 84 行 = **13 一级类**（含隐藏的 `section.analytics`）+ **71 叶**（65 seed + 3 退役 + 2 编排可选 + 1 自定义）。
- 关键发现（已写入 `menu-map.json.conflicts.onSiteVerification`）：
  1. **自定义节点 `item.aiapplication`**（label 应用设计器，path `/admin/ai-applications`，`parent=section.bizConfig`，visible=true，`created 2026-12-26`）与可选码 `item.aiApplications` **同路由不同码**；`user_menu_favorite` 有 1 条引用；`permission_grant` 无引用。⇒ `conflicts.customItems`，disposition=待定，确认前不迁移；且备份中不存在 `item.aiApplications`。
  2. `section.research` 在备份中 `visible=false`（seed 默认 true）；`item.adminFeatureRules` 仍挂 `section.analytics`（收口脚本尚未应用窗口）；备份有效隐藏 **21**（17 自身隐藏 + 4 祖先隐藏），seed 默认仅 7 自身隐藏 ⇒ 存在 11 个 seed-visible 但备份 hidden 的项（`wikiGraph`/`wikiPages`/`retrievalEval`/`wikiImport`/`researchSession`/`researchCompare`/`kpiGovernance`/`opsDashboard`/`dataQualityGenerate`/`dataQualityReport`/`dataQualityRuleParams`），以及 `item.procurementBindings` seed-hidden 但备份 visible。
  3. `item.agentOrchestration` / `item.agentTasks` 已存在（`agentmg` 下），需核对生产 `ENABLE_AGENT_ORCHESTRATION` 开关。
  4. 授权：`permission_grant` 96 行（75 ORGANIZATION / 21 USER，12 个主体，44 个 code，含 12 个有效隐藏码；仍引用退役码 `item.supplier360`×2、`item.supplierRisk`×2、`item.reports`×0）⇒ 禁止 DELETE（FK CASCADE）。
  5. 收藏：`user_menu_favorite` 26 行（1 用户，26 个 code，含 `item.aiapplication`；无退役码引用）。
- 结论：备份仅作参考；**不是当前目标库的授权测试副本**（早于 #343、旗标状态未知、含生产数据）。

---

## 3. 复用项与缺口

| 模块 | 已有能力（复用） | 缺口（归属下游） |
|---|---|---|
| `seed_menu_config.py` / `seed_ai_applications_menu.py` / `seed_agent_orchestration_menu.py` | 12 类 65 项 + 3 可选；UI 优先 upsert；`collapse_analytics_menu.py` 存量收口 | 非中心/分组结构；NAV-07 改挂 seed/迁移；编排脚本注释仍写「83 行」实为 79（文案校正） |
| `seed_permission_grant.py` + `test_menu_baseline_snapshot.py` | 授权基线、结构不变量守卫 | 退役码引用已由 #343 清理；实库仍需导出 |
| `menu_visibility.py` (`resolveVisibleMenuCodes`) | direct∪role∪org 与首页收藏唯一判定落点 | 未接功能开关过滤；祖先追溯调用 `leaf_codes` 有截断缺陷（02 待改） |
| `menu_config_service.py` | `list_sections`（旧两层）、`list_menu_tree`（管理树）、`list_admin_rows` | `leaf_codes` 对 `path IS NULL` 置 `parentById=None` ⇒ **三级截断祖先链**；`list_sections` 仅两层；`list_menu_tree` 孤儿提升为根；`leaf_codes` 无重复码守卫（全部登记为 **NAV-02 待改项**，本包未改） |
| `api/v1/menu_config.py` + `schemas/menu_config.py` | 旧 `GET /menu-config`、管理 CRUD、`/admin`、`/tree`；鉴权 `getCurrentUser`/`getAdminOnlyActor` | 无新导航接口；无 `ENABLE_NAV_CENTERS`；无旧父级投影（02） |
| `config.py` | 现有 `ENABLE_AI_APPLICATIONS` / `ENABLE_AGENT_ORCHESTRATION` / `ENABLE_WORKFLOW` 等开关模式 | 无任何 `ENABLE_NAV_*`（本契约冻结新增 `ENABLE_NAV_CENTERS`） |
| `frontend/src/App.tsx` | 68 有效路径全覆盖、2 重定向、详情路由、灰度路由 | 无七中心；路由匹配需扩展（NAV-03） |
| `navigation/navigationAdapter.ts` / `routeMatcher.ts` | 路径边界 + 最长匹配 + 未知路径返回 null；`normalizePath` | 无递归树/祖先链/query 深链/detail 路由/重定向（NAV-03） |
| `layoutTokens.ts` / `AppLayout.tsx` / `ModuleRail/SecondaryNav/NavGroup/NavItem` | 外壳、菜单 hook、收藏、响应式、加载/空/错态 | 目标 token 与七中心三级导航（NAV-03） |
| 写面接口（业务对象/工作台/指标/本体/发布/治理/应用） | 既有鉴权 guard（见 §5 写面边界） | 业务维护者细粒度动作权限未具备（NAV-05 不得只改前端） |

---

## 4. 命令与退出码（含任务书 §验证命令）

在 worktree 根 `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/nav-01` 执行：

| # | 命令 | 退出码 | 输出摘要 |
|---|---|---:|---|
| 1 | `git grep -nE "item[.]|SECTION_CODE" -- backend/scripts/seed*menu*.py` | **0** | 77 行（3 个 seed 脚本的条目/分区常量与文案） |
| 2 | `git grep -n "path=" -- frontend/src/App.tsx` | **0** | 81 行（路由 path 声明） |
| 3 | `python -m json.tool docs/nav/menu-map.json >/dev/null` | **0** | JSON 合法 |
| 4 | `for f in docs/nav/fixtures/*.json docs/nav/fixtures/abnormal/*.json; do python -m json.tool "$f" >/dev/null; done` | **0** | 8 个 fixture 全部合法 |
| 5 | `python3 -I docs/nav/tools/verify_nav_baseline.py` | **0** | 全部基线断言通过（12 类 / 65 基础 / 3 可选 / 68 唯一码 / 隐藏 7 / 候选差 3 退役 / fixtures synthetic 标记） |
| 6 | `git diff --stat fe2fe77e0ed325085945ef8c921f41dd30149e36..origin/main -- frontend backend` | **0** | 82 files changed, 9954 insertions, 2356 deletions |
| 7 | `git rev-parse HEAD origin/main` | **0** | 两者均 `b63c7a93ec13d42e19a763e635ea518b5863f409` |

说明：本包按任务边界仅交付 `docs/nav/**` 与只读工具，未新增/修改测试用例、未运行 pytest（后端测试需独立测试库且本包无代码改动；`test_nav_migration.py` 归 07、`nav-centers.spec.ts` 归 08、导航组件测试归 03，见总控 §参考清单）。未跳过任何指定测试来伪造通过。

---

## 5. 契约冻结关键决定（详见 `contract.md`）

| 决定 | 值 |
|---|---|
| 新接口 | `GET /api/v1/menu-config/navigation`；响应 `{version:"nav-v1", configVersion:"nav-config-v1", centers, utilities, warnings}`；leaf 含 `labelKey/path/placement/presentations/presentationId/canonical/aliasOf/flag/focusTarget` |
| 旧接口兼容 | `GET /api/v1/menu-config` 两层 DTO 形状不变；迁移前按现逻辑；迁移后用 `oldParent` 冻结投影 + 实时 `E(user)` 重建；空授权返回 `sections:[]`，绝不把三级树塞入旧 DTO |
| 新开关 | **`ENABLE_NAV_CENTERS`**，默认 `false`；后端 `Settings.enableNavCenters` 请求期读取；关闭时新接口 404 `NAV_CENTERS_DISABLED`；前端收到 404 回退旧壳（旧接口），5xx/网络错误显式错误+重试，不静默回退 |
| 展示元数据落点 | **版本化配置文件** `backend/app/nav/nav_config_v1.json`（随代码、无 alembic 迁移）；含 `configVersion / perspectives / nav_placement / presentation_id / focus_target`；alembic head 维持 `0233`，CI surface 不变；若未来需 DB 动态维护，归属 **NAV-07** 独立评审迁移 |
| 权限范围 | `E(user) = (admin/stub ? LEAVES : direct∪role∪org) ∩ 自身+全祖先 visible ∩ 开关 ∩ DB 存在且 path 非空`；**空集≠全部**；admin 同样受 visible/开关约束；视角不是权限 |
| 路由匹配 | 归一化 → 注册重定向（`/`→`/home`、`/data-quality/generate|reports`→query tab）→ query 深链（`/data-quality?tab=…`、`/ontology?tab=…`）→ 最长路径边界匹配 → 详情/内页映射（`/preview`→`item.documents` 等）→ 未授权/隐藏/未知**不高亮**，不回落到首项 |
| 状态与异常 | 200/401/404(flag off)/500；环/缺父/重复码/非注册根全部排除（fail-closed），孤儿绝不提升；健康分支保留 + `warnings`；前端 loading/empty/error+retry/换人清空 |

写面核对（`contract.md` §11）：业务对象写需维护范围（`hasMaintenanceGrant` admin 口径）；对象工作台字段/KPI 写 `requireAdmin`；KPI 目录/治理写 `getAdminOnlyActor`/`requireAdmin`；本体发现写/语义发布整组 `requireAdmin`（发布另有 `ENABLE_SEMANTIC_RELEASE`）；治理质量写 admin 且 scan 受 `ENABLE_GOV_QUALITY_SCAN`；AI 应用设计/发布写 `requireAdminUser`（DB 级 admin）且受 `ENABLE_AI_APPLICATIONS` / `ENABLE_AI_APP_DESIGNER`。⇒ NAV-05 业务视角首期只读/建议，写面开放需单独授权评审（P-06）。

---

## 6. 两项独立结论

### 结论①：契约是否可供开发 —— **通过（可开发）**

- 依据：新/旧接口 DTO、`ENABLE_NAV_CENTERS`、元数据落点、权限公式、路由规则、状态/异常处理、四类最小 fixtures + 4 类异常样本均已冻结并落入 `contract.md` / `fixtures/`；`menu-map.json` 对 68 个有效码逐条给出归属、分组、顺序、位置、视角、开关、隐藏、父链与处置，退役 3 条与自定义冲突单列，无静默跳过；核对工具 exit 0。
- 可启动：NAV-02（B）、NAV-03 mock 部分（A）、NAV-05 局部组件/只读适配（C）、NAV-06 局部设计（C）、NAV-07 只读工具与演练数据准备（D）、NAV-08 用例编写（D）。NAV-02 可用 `fixtures/navigation.*.json` 与 `fixtures/abnormal/*.json` 建测；NAV-03 用 fixtures mock；真实联调待 02/03。
- 约束：未决项 P-01～P-06（`menu-map.json.conflicts.pendingDecisions`）按契约保守口径处理，不得静默放宽权限；NAV-02 必须修复 §10 的 `leaf_codes` 三级截断 / `list_sections` 两层 / 孤儿提升 / 开关过滤。

### 结论②：目标库是否可迁移 —— **不签通过（缺证 + 现场冲突）**

- 缺证：本包无权连接 5433 `qa_metadata`，**没有当前目标库授权测试副本**；仅有本机 2026-12-27 20:14 参考备份，早于 #343 合并且非授权脱敏导出。
- 现场冲突（均已在 `menu-map.json.conflicts` 列出）：
  1. 自定义 `item.aiapplication` 与 `item.aiApplications` 同路由 `/admin/ai-applications`，且被收藏引用；需确认并入/保留，禁止自动删除或改名；
  2. 备份隐藏/可见状态与 seed 默认多处漂移（21 有效隐藏 vs 7；`section.research` 隐藏；`item.procurementBindings` 可见），且 `item.adminFeatureRules` 仍挂 `section.analytics`（需确认目标库是否已执行 `collapse_analytics_menu`——本包只读，不得替其执行）；
  3. 生产旗标 `ENABLE_AI_APPLICATIONS` / `ENABLE_AGENT_ORCHESTRATION` 状态未知，影响可选入口与旧接口投影；
  4. 退役码仍被授权引用（`supplier360`×2、`supplierRisk`×2），迁移只能隐藏/回滚、禁止 DELETE；授权/收藏全量快照需目标库重新导出并脱敏留存。
- 现场核对待办与责任人（详见 `menu-map.json.conflicts.onSiteVerification`）：

| 待办 | 责任人 | 完成条件 |
|---|---|---|
| 目标库脱敏导出 `menu_config` 全量行、祖先状态、`permission_grant`、`user_menu_favorite`、功能旗标（原始快照留受控环境） | D（运维/迁移）+ 授权管理员 | 输出当前 SHA/时间与逐用户有效叶码基线 |
| 确认 `item.aiapplication` 归属（并入 `item.aiApplications` 或保留自定义）及收藏迁移 | 业务/菜单管理员 + C | 写入签字 manifest |
| 确认生产隐藏状态漂移（17 vs 7 自身隐藏、`section.research`）与是否已应用 `collapse_analytics_menu` | 业务/菜单管理员 + D | 现场 diff 签字；未确认项不迁移 |
| 核对 `ENABLE_AI_APPLICATIONS` / `ENABLE_AGENT_ORCHESTRATION` / 新 `ENABLE_NAV_CENTERS` 环境值 | 运维 + B | 记录环境配置与开关清单 |
| 确认未决产品/授权项 P-01～P-06（业务属性授权、指标同码、业务治理页、应用目录、权限汇总页、业务写面） | 产品 + C + B | 书面定稿入 manifest |
| 迁移前授权/收藏/有效叶码对照（差异=0 或签字例外）与回滚演练 | D（NAV-07） | NAV-07 验收通过、独立签字后才能对目标库 apply |

> 现场核对关闭前，NAV-07 可准备只读工具与干跑脚本，但**不得对目标库执行 apply/迁移**；`contract.md` 可先行供 02/03/05/06 开发。

---

## 7. 下游可启动范围与阻塞

- **NAV-02（B）**：立即启动。按 `contract.md` §4/§5/§6/§8 实现 `GET /api/v1/menu-config/navigation`、`ENABLE_NAV_CENTERS`、元数据文件加载、任意深度祖先可见性、异常排除（环/缺父/重复码/非注册根/未知 flag）、旧接口旧父级投影；修复 `leaf_codes`/`list_sections`/`list_menu_tree` 既有缺陷；用 `fixtures/abnormal/*.json` 写单测。
- **NAV-03（A）**：立即启动 mock 部分。按 `contract.md` §4/§7/§8 用四份 `fixtures/navigation.*.json` 开发七中心三级外壳、视角切换、路由匹配（query 深链/redirect/详情/未知不高亮）、loading/empty/error/retry、旧壳回退；真实联调依赖 02。
- **NAV-05（C）**：立即启动局部组件/只读适配。按 `menu-map.json` 业务组（业务架构/业务语义/指标/对象工作台/业务治理）与 `contract.md` §11 写面边界开发；P-01/P-02/P-03/P-06 待确认项按只读/有权入口处理；真实接口依赖 02，挂接依赖 03。
- **NAV-06（C）**：01 后可设计应用目录/采购工作区局部导航（workspace 叶、卡片由有效子功能推导）；P-04 需评审；真实联调依赖 02/03；核对 `ENABLE_AI_APPLICATIONS` 与 `ENABLE_AI_APP_DESIGNER` 开关。
- **NAV-07（D）**：可立即准备只读核对工具、mapping manifest 草案、新装 seed 调整设计与演练数据；**目标库迁移阻塞于结论②**（现场核对 + 授权测试副本）。
- **NAV-08（D）**：可先编写用例设计；正式签收需 02～07 P0 集成与 07 演练证据。
- **NAV-04（B）**：待 02 完成后串行开始。

## 8. 阻塞 / 遗留

1. 目标库实库授权快照缺失（结论②不签通过；非代码契约阻塞）。
2. 备份发现自定义 `item.aiapplication` 冲突与多处可见性/父级漂移待现场确认。
3. 生产功能旗标状态未知（影响可选入口/旧投影/开关切换）。
4. 未决产品/授权项 P-01～P-06。
5. 已登记 NAV-02 待改项：`leaf_codes` 三级截断、`list_sections` 两层、`list_menu_tree` 孤儿提升、重复码守卫缺失、开关过滤未接入。
6. 文档小漂移：`seed_agent_orchestration_menu.py` 文件头仍写「83 行」，当前合计 79 行（非行为缺陷，NAV-07 可校正）。

## 9. 脱敏与合规声明

- 交付文件仅含菜单码/路径/展示名与聚合计数，不含任何真实用户 ID/姓名/邮箱/令牌/生产快照明细；参考备份中的用户/收藏/授权仅做了**聚合统计**（行数/主体数/code 数）用于风险提示，原始数据留在本机受控备份，未复制进仓库。
- 全部 fixtures 标注 `_synthetic: true`，不冒充生产数据。
- 未 git push / 开 PR / 合并 / 动生产 / 执行 seed / 连接 5433 `qa_metadata`。
