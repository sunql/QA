# NAV-R01 · 证据与结论（递归接口与第 348 号 PR 收口）

> 任务书：`docs/1227/QA_Harness_NAV-R01-NAV-R08_V1.1/NAV-R01_递归接口与第348号PR收口.md`
> 总控：`docs/1227/QA_Harness_NAV-R01-NAV-R08_V1.1/00_总控与派单顺序.md`
> 状态：**DONE（只交证据，未发现 #348 引入的接口缺陷 ⇒ 不制造空 PR）**
> 记录时间：2026-12-28 09:51 CST ｜ 记录人：B 线（NAV-R01）

---

## 0. 任务书旧状态与本单真实前提的差异（先核，不照抄）

| 任务书写的内容 | 本单核到的真实状态 | 处理 |
|---|---|---|
| 核对基线 `ac31c5ad` | `ac31c5ad` 已被 `916936fc`（#348 squash 合并）取代；当前 main HEAD = `7a2be183` | 以 `7a2be183` 为准 |
| 「立即接续 #348」，PR HEAD `8325ae5b`，未合并 | **#348 已于 2026-12-27T23:57:03Z 合并**，merge commit `916936fc6a70c2cca36647368b91fad5d2899aa1`（squash，单父 `ac31c5ad`） | 本单改为**核查合并结果**，不是再去合 |
| 「若仍排队或运行，记录链接继续做契约比对」 | 已合并 ⇒ 走「核查主线包含路由和授权逻辑后直接交接」 | 本文件第 2～6 节 |
| #350 底座早于 #348 | `origin/nav/nav-04` HEAD `ba6a889a` 的 merge-base 已是 main HEAD `7a2be183`（**主控已合入并解冲突**） | 本单只做**回灌核查**，不改该分支 |
| 「九项基础检查」 | PR 头 9 项全 success；合并 SHA 上 6 个 backend 分片 `cancelled`；当前 main HEAD 仍在跑 | 见第 1 节，**历史结论不覆盖新 SHA** |

---

## 1. HEAD / 合并 SHA / PR / 检查链接

| 对象 | SHA | 状态 | 结论来源 |
|---|---|---|---|
| 本分支（worktree `nav/nav-r01`） | `7a2be183eb737211175a92cbf8fec8db02ab62b0` | 与 `origin/main` 一致（未 rebase/merge/checkout main） | `git rev-parse HEAD` / `git rev-parse origin/main` |
| [#348](https://github.com/sunql/QA/pull/348) | head `8325ae5b` → merge `916936fc` | **MERGED**（2026-12-27T23:57:03Z，squash） | `gh pr view 348 --json state,mergedAt,mergeCommit` |
| #348 合并 SHA 在 main 上 | `916936fc`（父 `ac31c5ad`） | 已在 main，**是当前 main HEAD `7a2be183` 的直接父** | `git cat-file -p 7a2be183` |
| #350 承载分支 | `origin/nav/nav-04` = `ba6a889a` | merge-base = main HEAD `7a2be183` | `git merge-base` |
| #349 承载分支 | `origin/nav/nav-07` = `f6871f76` | merge-base = `b63c7a93`（**早于 #348**，落后 main 5 个提交） | `git merge-base` |

### 1.1 三段 CI 结论必须分开读（不得互相覆盖）

**(a) PR 上当时的结论（`8325ae5b`，历史）**

| 检查 | 结论 |
|---|---|
| Backend / unit shard 0～3 | success ×4 |
| Backend / integration shard 0～3 | success ×4 |
| Frontend / typecheck + coverage | success |
| **merge-gate / failure-set-diff** | **failure** —— 原因 `CI_SURFACE_CHANGED`（PR 改了 `backend/app/config.py`，闸门判「CI 相关面变更 ⇒ 两次 run 的失败集合不可比 ⇒ 须人工确认」）；**基线与 PR 两侧「失败 0 条」** |

⇒ 这是**闸门工具对「PR 改了 config.py」的保守判定**，不是测试失败。#348 后续仍以 squash 方式合入 main。

**(b) 合并 SHA 上现存的结论（`916936fc`，main 侧历史）**

| 检查 | 结论 |
|---|---|
| Frontend / typecheck + coverage | success |
| Backend / unit shard 1 / 3 | success ×2 |
| Backend / unit shard 0 / 2、integration shard 0～3 | **cancelled ×6**（新 push 触发的 `cancel-in-progress`） |
| **merge-gate / failure-set-diff** | **failure** —— 原因 **`STALE_RUN`**（退出码 3）：判据 run 跑的是 `916936fc`，而 branch main head 已是 `7a2be183` ⇒ run 已过期；6 个 cancelled job 判「不可用」⇒ 必须用最新 run 重跑对差。**两侧失败集合均为 0 条** |

> ⚠ **同一 SHA 上还挂着 2 个独立名 `failure-set-diff` 的 check，但它们判的不是 #348**（`event=workflow_run`，由 main 的 push 触发后转去判 PR）：
> - [52199376603](https://github.com/sunql/QA/actions/runs/52199376603) → **success**（`tool_exit_code=0`），但其内部 `HEAD_SHA=7bddd890` / `RUN_BRANCH=nav/nav-05` ⇒ **判的是 #345**，**不是 #348 的合并 SHA 绿**；
> - [52194150599](https://github.com/sunql/QA/actions/runs/52194150599) → **failure**（`tool_exit_code=2`），内部 `HEAD_SHA=f6871f76` / `RUN_BRANCH=nav/nav-07` ⇒ **判的是 #349**。
>
> ⇒ **不能把这两个绿/红挂到 #348 头上**。合并 SHA `916936fc` 自身**没有**成功的独立必需检查。

**(c) main 现存结论（`7a2be183`，截至 2026-12-28 09:51 CST 刷新）**

- CI run [52199672196](https://github.com/sunql/QA/actions/runs/52199672196)（event=push，head `7a2be183`，created 01:05:48Z）：**仍 in_progress**（交付前最后一次刷新：10:0x CST）
  - Frontend / typecheck + coverage → **success**
  - Backend / unit shard 2 → **success**
  - 其余 Backend / unit shard 0、1、3 与 integration shard 0～3 → **7 项仍 in_progress**（**非 failed**；交付瞬间的快照，状态随时会变）
- 闸门 `failure-set-diff`：3 次 completed/**failure** + 1 次 in_progress。**这 3 次判的不是 main HEAD**，逐条归属如下（按 `RUN_EVENT` / `RUN_BRANCH` / `HEAD_SHA` 读日志确认）：

  | run | 判的是谁 | tool_exit_code | 按 `backend/app/utils/ci_failure_set.py:713` 的语义 |
  |---|---|---|---|
  | [52199715607](https://github.com/sunql/QA/actions/runs/52199715607) | **main @ `916936fc`**（`RUN_EVENT=push`, `RUN_BRANCH=main`） | **3** | 运行错误（含 **run 已过期**）⇒ 须复跑 |
  | [52200087934](https://github.com/sunql/QA/actions/runs/52200087934) | **#350**（`RUN_BRANCH=nav/nav-04`） | **6** | `CI_SURFACE_CHANGED`（**须人工确认**，不是净新增失败；`core_check_exit_code=0`） |
  | [52204055177](https://github.com/sunql/QA/actions/runs/52204055177) | **#349**（`RUN_BRANCH=nav/nav-07`，`HEAD_SHA=f6871f76`） | **1** | 净新增失败（`core_check_exit_code=0`；日志中未见 traceback ⇒ 更可能是**真有净新增失败**，须 R02 读工具报告确认） |
  | [52202283649](https://github.com/sunql/QA/actions/runs/52202283649) | — | in_progress | — |

- ⇒ **main HEAD `7a2be183` 目前没有成功的 `merge-gate / failure-set-diff` 结论**（main 侧的 push 闸门结论停留在 `916936fc` 且已过期），S2 的「独立必需检查对同 SHA 成功」**未满足**。责任线：**D 线 R02**（本单只登记，不越权处置）。

> 结论口径：**历史错误不能覆盖新 SHA**。#348 的代码质量结论由 (a) 的 9/9 success 支撑；main 的候选结论必须看 (c)，当前**未定论**。

---

## 2. 复用项（不重复开发）

| 复用对象 | 位置 | 复用内容 |
|---|---|---|
| 递归导航服务 | `backend/app/services/nav_service.py`（449 行）、`menu_structure.py`（251）、`nav_metadata.py`（236）、`legacy_menu_projection.py`（121） | 构树、异常 fail-closed、祖先可见性、旧父级投影 |
| 唯一可见性判定落点 | `backend/app/services/menu_visibility.py:113`（`resolveMenuAccess`） | 新导航 / 旧接口 / 首页收藏三处共用同一份 `E(user)` |
| 新接口 | `backend/app/api/v1/menu_config.py:84`（`GET /navigation`）、`:48`（`GET ""` 旧接口） | 路由与 DTO |
| 开关 | `backend/app/config.py:383`（`enableNavCenters`，别名 `ENABLE_NAV_CENTERS`，默认 `false`）；两态开关表登记见 `backend/app/tests/unit/test_feature_flags_two_state.py:134` | 请求期读取（`nav_metadata.navCentersEnabled`） |
| 展示元数据 | `backend/app/nav/nav_config_v1.json`（1667 行，`configVersion=nav-config-v1`） | 随代码的版本化配置（无迁移） |
| 证据 | `docs/nav/evidence/NAV-02.md`（#348 自带） | 本单**只补「合并后主线复核 + #350 回灌核查」**，不重写 NAV-02 的实现证据 |

---

## 3. 改动

**无代码改动。** 本单未发现 #348 引入的接口缺陷，按总控「无代码缺口时只回报证据，无需空 PR」处理，**不制造空 PR**。

- 未改 `backend/`、`frontend/` 任何文件
- 未改 `docs/nav/contract.md`、`docs/nav/fixtures/*`、`docs/nav/menu-map.json`
- 本次唯一新增文件：`docs/nav/evidence/NAV-R01.md`（本文件）
- 未 push、未开 PR、未合并、未动生产、未连接/写入 5433 `qa_metadata`

---

## 4. 环境与数据来源

| 项 | 值 |
|---|---|
| worktree | `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/nav-r01` |
| 分支 | `nav/nav-r01`（HEAD `7a2be183`） |
| Python | `backend/.venv/bin/python` = CPython 3.12.16（venv 软链到主工作区，**运行时已把 `sys.path` 钉到本 worktree 的 `backend/`**，避免串味） |
| 依赖 | `pytest-asyncio` / `pytest-cov` / `respx` / `coverage` / `ruff` 已具备（未新增安装） |
| 测试库 | `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_navr01`（**5434 独立测试库**；本次复用该已存在的库，表结构由 `alembic upgrade head` 产生 —— 实测 `alembic_version=0233`、public 表 186 张，与契约「alembic head 维持 `0233`，CI surface 不变」一致） |
| 禁触 | **5433 `qa_metadata`（生产）全程未连接、未写入** |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688`（独立测试实例） |
| Milvus | `MILVUS_TEST_DB_NAME=qa_test_navr01`（隔离库名） |
| 并发互斥 | 全程经 `~/.qa-tools/qa_pytest_lock.py`（fcntl.flock）包装，**未无锁直跑、未跳过** |
| 数据来源 | 全部为**测试库合成数据**（`app/tests/_nav_menu_support.py` 的 `seedBusinessMigratedTree` 等）；无生产数据、无真实用户、无真实授权 |
| 脱敏 | 报告中不出现账号密码/令牌；DB 密码已掩码 |

---

## 5. 测试数与退出码

### 5.1 权威回归（一次跑完，退出码已捕获）

```bash
cd backend && export TEST_NEO4J_URI='bolt://localhost:7688' \
  export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_navr01' \
  export MILVUS_TEST_DB_NAME='qa_test_navr01' \
  python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest -q \
    app/tests/integration/test_menu_config_api.py \
    app/tests/integration/test_home_favorites_api.py \
    app/tests/integration/test_menu_tree_api.py \
    app/tests/integration/test_menu_config_service.py \
    app/tests/unit/test_feature_flags_two_state.py
```

| 项 | 值 |
|---|---|
| 退出码 | **0** |
| 结果 | **90 passed**, 1 warning（pymilvus `pkg_resources` 既有告警）, 113.45s |
| 用例分布 | integration 3 文件 + integration 1 文件 + unit 1 文件 |

> 任务书给的三文件组合（`test_menu_config_api` / `test_home_favorites_api` / `test_menu_tree_api`）单独跑过一次：**46 passed**（同环境同库，未单独捕获退出码；上表的退出码 0 取自 5 文件的完整回归）。

### 5.2 覆盖到的契约要点（对应任务书执行清单第 3 条）

| 契约点 | 用例（`backend/app/tests/integration/`） | 结果 |
|---|---|---|
| 关闭开关 ⇒ 404 `NAV_CENTERS_DISABLED`；旧接口照常 | `test_menu_config_api.py:195 test_navigation_disabled_by_default_returns_404_code` | pass |
| 开启后旧两层 DTO 不变 | `test_menu_config_api.py:537 test_old_menu_config_post_migration_uses_legacy_projection` | pass |
| 旧投影**不复活**已撤权入口 | `test_menu_config_api.py:585 test_old_menu_config_projection_does_not_restore_revoked_grant` | pass |
| 旧投影缺父 fail-closed | `test_menu_config_api.py:617 ..._missing_legacy_parent_is_fail_closed` | pass |
| 祖先隐藏 ⇒ 整棵子树排除、无告警 | `test_menu_config_api.py:649 test_navigation_hidden_root_does_not_leak_leaves` | pass |
| 空授权 ≠ 全部 | `test_menu_config_api.py:292 ..._empty_auth_is_empty` | pass |
| admin 仍受 visible/开关约束 | `test_menu_config_api.py:358 ..._admin_still_subject_to_visibility_and_flags` | pass |
| 异常树（重复码/缺父/环）fail-closed | `test_menu_config_api.py:416 ..._abnormal_trees_match_fixture_expectations` | pass |
| 业务/技术视角样本逐字段一致 | `test_menu_config_api.py:208 / :219` | pass |
| 收藏与旧菜单/可见码同口径 | `test_home_favorites_api.py:240 / :330 / :381` | pass |
| 普通用户读 `/tree` 被拒 | `test_menu_tree_api.py:76 test_tree_non_admin_forbidden` | pass |
| 管理树孤儿不提升为根 | `test_menu_tree_api.py:236 test_tree_does_not_promote_orphans_to_root` | pass |

### 5.3 真实 PG 只读探针（补充实测值，非测试断言）

`/tmp/navr01_probe2.py`（临时脚本，不入库）：真实 PG + 完整 HTTP 链路，输出见第 6、7 节。

---

## 6. 新旧响应字段差异（实测，真实 PG）

同一用户、同一时刻、同一份 `E(user)`，两条接口的实测字段集：

### 6.1 顶层与节点字段集

| 接口 | 顶层键 | 节点键 |
|---|---|---|
| **新** `GET /api/v1/menu-config/navigation` | `version`, `configVersion`, `centers`, `utilities`, `warnings` | center：`code,kind,labelKey,shortLabelKey,iconCode,sortOrder,perspectives,defaultPerspective,children`<br>group：`code,kind,labelKey,sortOrder,perspectives,children`<br>page：`code,kind,labelKey,iconCode,sortOrder,path,placement,flag,presentationId,canonical,aliasOf,focusTarget,presentations` |
| **旧** `GET /api/v1/menu-config` | `version`, `sections`（**键集不变**） | section：`code,labelKey,iconCode,sortOrder,permissionCode,roles,path,children`（children 为**平面叶子**）<br>child：`code,labelKey,iconCode,sortOrder,permissionCode,roles,path` |

实测关键值：

| 项 | 实测值 |
|---|---|
| 新接口 HTTP | `200`，响应头 `Cache-Control: no-store` |
| 新接口 `version` / `configVersion` | `nav-v1` / `nav-config-v1`（**与旧 `2026-09-01` 不混用**） |
| 旧接口 `version` | `2026-09-01`（= `MenuConfigService.DEFAULT_VERSION`，契约 §6 要求不变） |
| 旧接口 section 集合（迁移后） | `section.aiAgent`, `section.bizConfig`, `serviceconfig` —— **synthetic 旧父级元数据，不出现新 `center.*`/`group.*` 行** |
| 新接口 utilities | `item.home`（`placement=utility`，不进 centers） |
| 新接口 warnings | `[]`（健康树） |

### 6.2 字段差异判定表（逐项对照 contract.md）

| 契约条款 | 要求 | 实现 | 判定 |
|---|---|---|---|
| §4.1 顶层 5 字段 | `{version, configVersion, centers, utilities, warnings}` | 一致 | ✅ |
| §4.1 Page 13 字段 | 见上表 | 一致（`focusTarget` 缺省即缺省，`presentations` 长度 1） | ✅ |
| §4.1 Group 无 `iconCode`/`shortLabelKey` | Group 只有 6 字段 | 一致 | ✅ |
| §6 旧 DTO 字段/键名不变 | `{version, sections[...{code,labelKey,iconCode,sortOrder,permissionCode,roles,path,children}]}` | 一致（`permissionCode`/`roles` 保留，`path` 仍为 `null`） | ✅ |
| §6 旧 DTO 不得塞三层 | children 为平面叶子 | 一致 | ✅ |
| §2.1 开关关闭 ⇒ 404 + `{detail:{code,message}}` | `NAV_CENTERS_DISABLED` | 实测 `404` + `{"detail":{"code":"NAV_CENTERS_DISABLED","message":"新导航未启用"}}`，**旧接口同时 200** | ✅ |
| §2.1 开关不改变旧接口 | 旧接口两态都可用 | 迁移后走 `legacy_menu_projection`，迁移前走原 `list_sections` | ✅ |
| §4.2 step 5 视角过滤 | 只输出可用视角的 presentation | 双视角 ⇒ 同一 `code` 多投影（`canonical=false` + `aliasOf=code`），**去重叶码不增加** | ✅ |
| §4.2 step 6 utility/workspace | utility → utilities；workspace 留在所属分组树 | 一致 | ✅ |
| §8.2 隐藏祖先 | 子树排除、**不产生 warning** | 实测 warnings=`[]`，叶集合同步收缩 | ✅ |
| §5.2.1 空集 ≠ 全部 | 空授权 ⇒ `centers:[]`/`utilities:[]` | 实测 `{centers:[],utilities:[],warnings:[]}`，旧接口 `sections:[]` | ✅ |

### 6.3 fixtures 与实现的逐字段比对（判定「实现缺陷」还是「过期样本」）

| 样本 | 比对对象 | 方法 | 结果 |
|---|---|---|---|
| `docs/nav/fixtures/navigation.business.json` | `nav_config_v1.json` 元数据 | 脚本逐字段比 `placement/flag/presentationId/canonical/perspective/focusTarget/labelKey` | 6 叶 **全部 OK**；且 `test_menu_config_api.py:208` 用 `resp.json() == fixture` **整响应相等**断言 |
| `docs/nav/fixtures/navigation.technical.json` | 同上 | 同上 | 12 叶 **全部 OK**；`:219` 整响应相等断言 |
| `docs/nav/fixtures/navigation.procurement.json` | 同上 | 同上 | 4 叶 **全部 OK**（`placement=workspace`） |
| `docs/nav/fixtures/navigation.empty.json` | 空授权语义 | 探针 | 一致（`centers=[]`/`utilities=[]`/`warnings=[]`） |
| `docs/nav/fixtures/nav02/navigation.business.v1.response.json` | 真实链路 v1 响应 | 整响应相等断言（`test_menu_config_api.py:208`） | 一致 |
| `docs/nav/fixtures/nav02/menu-config.legacy.v2.response.json` | 真实链路 v2 旧投影 | `test_menu_config_api.py:537` | 一致（`version:"2026-09-01"` + 3 个旧 section + 平面叶子） |
| `docs/nav/fixtures/abnormal/*.json` | 环/缺父/重复码/隐藏祖先 | `test_menu_config_api.py:416` | 一致 |

⇒ **未发现「过期样本」**；4 个 NAV-01 样本与 2 个 NAV-02 样本当前全部与实现一致。

---

## 7. 可见码集合 / 收藏一致性结论（真实 PG 实测）

### 7.1 唯一判定落点（代码事实）

`backend/app/services/menu_visibility.py` 是**唯一**产出「有效叶码」的模块：

| 调用方 | 位置 | 取数 |
|---|---|---|
| 新导航 | `nav_service.py:411` | `resolveMenuAccess(...)` |
| 旧接口（迁移后） | `legacy_menu_projection.py:118` | `resolveMenuAccess(...)` |
| 旧接口（迁移前） | `api/v1/menu_config.py:79` | `resolveMenuAccess(...)` → `list_sections(allowed_codes=...)` |
| 首页收藏 / 汇总 | `api/v1/home.py:73`、`services/home_favorites_service.py:180` | `resolveVisibleMenuCodes(...)` → 内部即 `resolveMenuAccess` |

⇒ 结构上不存在「新旧分叉」的可能。

### 7.2 三方集合实测（同一请求时刻）

| 场景 | 新导航去重叶码 | 旧接口叶码 | `resolveVisibleMenuCodes` | 收藏 | 三方相等 |
|---|---|---|---|---|---|
| admin/stub（全部可见） | `item.businessObjects, item.dataDomains, item.home, item.kpiCatalog, item.kpiGovernance, item.objectWorkbench` | 同左 | 同左 | `item.home` | ✅ |
| 有限授权用户（direct∪role∪org：`item.home` / `item.businessObjects` / `item.kpiCatalog`） | `item.businessObjects, item.home, item.kpiCatalog` | 同左 | 同左 | `item.home`（**子集 ⊆ 可见集**） | ✅ |
| 空授权用户 | `[]` | `[]`（`sections:[]`） | `[]` | `[]` | ✅ |
| 隐藏祖先（`group.data.business.architecture` → `visible=false`） | `item.home, item.kpiCatalog, item.kpiGovernance, item.objectWorkbench`（**architecture 组两叶消失**） | 同左 | 同左 | — | ✅，且 `warnings=[]` |

⇒ **可见码集合与收藏一致性成立**：新导航、旧接口、收藏三处口径完全一致；撤权后下一请求立即生效（`test_home_favorites_api.py:330` 覆盖），**旧入口不复活**。

---

## 8. `missingLegacyProjectionCodes` 缺口清单（交 D 线 NAV-R08）

计算口径：`app/services/nav_metadata.py:206 missingLegacyProjectionCodes(codes)`（`oldParent` 缺失或 `oldParent` 不在 `legacySections`）。

| 数据来源 | 叶码数 | 缺口 |
|---|---|---|
| `backend/app/nav/nav_config_v1.json` 的 `leaves` | 68 | **0** |
| `scripts/seed_menu_config.py` 的 `ITEMS`（现行种子） | 65 | **0** |
| `scripts/seed_ai_applications_menu.py`（`item.aiApplications`） | +1 | **0**（`oldParent=agentmg` ∈ `legacySections`） |
| `scripts/seed_agent_orchestration_menu.py`（`item.agentOrchestration` / `item.agentTasks`） | +2 | **0**（`oldParent=agentmg`） |

**⇒ 缺口清单为空（0 条），不构成 NAV-07 切换的前置阻塞。**

需要 D 线（NAV-R08）登记的**三条非缺口备注**（供切换前核对，不阻断）：

| 备注 | 事实 | 影响 |
|---|---|---|
| 3 个退役码有 `legacyParents` 但不在 `leaves` | `item.reports` / `item.supplier360` / `item.supplierRisk` | 契约 §6.5 设计如此：仍被有效授权且未隐藏时由同一 `E(user)` 口径决定；`collapse` 后隐藏。**当前 `nav_config_v1.json` 的 `leaves` 无这 3 码 ⇒ 新导航不会渲染它们**，需与 NAV-07 的「collapse 迁移」时点对齐 |
| `legacySections` 含 `section.analytics`，但现行 `seed_menu_config.SECTIONS` 已无该 section | `backend/scripts/collapse_analytics_menu.py` 存在 | 旧投影元数据里留着已折叠 section 的快照；若目标库仍残留该 section 的叶码，旧接口会把它投影出来（属**期望行为**），但目标库迁移后应确认该 section 已折叠 |
| `legacySections` 共 13 个 | — | 旧接口 section 集合由「**有 ≥1 有效叶**」决定（契约 §6.3），实测只返回 3 个（`section.aiAgent` / `section.bizConfig` / `serviceconfig`），无空 section |

---

## 9. #350（`origin/nav/nav-04`）回灌核查结论

**结论：无回灌（NO REGRESSION）。** 只报告，未改该分支（按任务书要求）。

### 9.1 结构性结论

| 检查 | 结果 |
|---|---|
| merge-base(main, nav-04) | `7a2be183` = **main HEAD** ⇒ main HEAD 是 nav-04 的祖先 |
| `git merge-tree --write-tree origin/main origin/nav/nav-04` | **零冲突**（可直接 fast-forward 合入） |
| nav-04 落后 main | **0 个提交** |
| nav-04 是否含 #348 合并 SHA `916936fc` | **是** |
| NAV-02 读路径文件在 main 与 nav-04 之间 | **逐字节相同**：`backend/app/services/nav_service.py`、`menu_visibility.py`、`menu_structure.py`、`nav_metadata.py`、`legacy_menu_projection.py`、`backend/app/nav/nav_config_v1.json`、`backend/app/api/v1/menu_config.py`、`backend/app/schemas/navigation.py`、`backend/app/config.py` **全部 0 行差异** |

### 9.2 三个重点文件/块的逐点核查（精确 file:line，均为 `origin/nav/nav-04` 上的行号）

**① `backend/app/services/menu_config_service.py` —— NAV-02 的 `menu_structure` 导入与 `leaf_codes` 祖先链逻辑「仍在」**

| 行号 | 内容 | 判定 |
|---|---|---|
| `backend/app/services/menu_config_service.py:36` | `from app.services.menu_structure import MenuRowData, analyzeMenuStructure` | ✅ 导入仍在 |
| `backend/app/services/menu_config_service.py:178` | `async def leaf_codes(self, *, only_visible: bool = True) -> frozenset[str]:` | ✅ 方法仍在 |
| `backend/app/services/menu_config_service.py:214` | `structure = analyzeMenuStructure(rows)` | ✅ 改用统一结构分析 |
| `backend/app/services/menu_config_service.py:220` | `if row.path is not None and structure.is_visible_chain(row.id)` | ✅ **任意深度祖先可见性链未被截断**（契约 §10.1 的老坑未复活） |
| `backend/app/services/menu_config_service.py:264` | `# else: 缺父孤儿不提升为根、也不挂到任何节点（连同其子树不可达）` | ✅ `list_menu_tree` 的孤儿语义未回灌 |

**② `backend/app/tests/integration/test_menu_tree_api.py` —— NAV-02「管理树孤儿不提升为根」用例「仍在」**

| 行号 | 内容 | 判定 |
|---|---|---|
| `backend/app/tests/integration/test_menu_tree_api.py:234` | `# NAV-02: 管理树孤儿不提升为根` | ✅ 注释仍在 |
| `backend/app/tests/integration/test_menu_tree_api.py:238` | `async def test_tree_does_not_promote_orphans_to_root(` | ✅ 用例仍在（`parent_id=999` 孤儿 + 子树均不返回） |

**③ `frontend/src/i18n/*` —— NAV-04 / NAV-05 / NAV-06 三块是否齐全**

| 块 | main 侧位置 | nav-04 侧 | 判定 |
|---|---|---|---|
| NAV-06（`// --- NAV-06 ---` + `procurement` / `workspace` / `leaf` / `entries`） | `frontend/src/i18n/zh-CN.ts:7087` 起，`procurement:7119` / `workspace:7126` / `leaf:7136` / `entries:7152`；`en-US.ts:7115` 起 | **未改动**（diff 只追加文件末尾） | ✅ 齐全 |
| NAV-05（`nav05: {`） | `frontend/src/i18n/zh-CN.ts:7175-7176`；`en-US.ts:7214-7215` | **未改动** | ✅ 齐全 |
| NAV-04（`nav04: {`） | main 侧**没有**（#350 未合） | `frontend/src/i18n/zh-CN.ts:7296-7297`（`// --- NAV-04 ---` / `nav04: {`）；`en-US.ts:7337-7338` | ✅ 以**纯追加**方式新增（zh +75 行 / en +75 行），未删改任何既有键 |

⇒ i18n 差异为**单向追加**，main 已有键**一个都没丢**。

### 9.3 #350 与 NAV-02 的**真实重叠面**（nav-04 自有改动，非回灌，但需 B 线知晓）

nav-04 只改了 3 个后端文件与 2 个 i18n 文件；与 NAV-02 的重叠仅在 `menu_config_service.py`，且只动**管理写面**：

| 面 | nav-04 的改动 | 对 NAV-02 读路径的影响 |
|---|---|---|
| `MenuAdminService.create/update/delete` | 改为「advisory lock + `SELECT … FOR UPDATE` + 提交后完整状态统一校验（`app/services/menu_admin_validation.py`，新文件，276 行）」 | **无**（读路径不经过 AdminService） |
| 旧的 `section 不能移动到其它 section 下` / `叶子项必须挂在 section 下，不能置顶` 规则 | 被「中心→分组→页面」三层规则取代（`MAX_MENU_DEPTH=3`、`MAX_TOP_LEVEL_CENTERS=7`、`CYCLE` 检测） | **无**（管理写面语义变更，属 NAV-04 设计） |
| `_would_create_menu_cycle`（递归 CTE） | 被 `menu_admin_validation.validateMenuTree` 的 `_detectCycleGroups` 取代 | **无**（新模块自带环检测） |
| `MenuRowRead` / `MenuConfigTreeNode` | 追加 `kind` / `legacy_root` / `has_grants` / `favorite_count`（**均带默认值 ⇒ 纯增量**） | 管理端响应多 4 个可选键；**契约 §6 冻结的旧 DTO（`MenuConfigRead`/`MenuSectionRead`/`MenuItemRead`）未被触碰** ⇒ 不违反「不得改变旧 DTO 必填字段或键名」 |
| `MenuConfigUpdate` | 追加 `code` 字段（显式传不同值 ⇒ 422） | 管理写面请求契约扩张，非读路径 |
| `PermissionService.setSubjectMenus` | 授权替换时推进 `policy_version`（`bumpPolicyVersion`），outbox `before` 改为记录旧码集 | 与 NAV-R03 的「撤权后不复活」一致（撤权即时失效），**方向正确** |

> 建议（B 线主责自行决定是否执行，本单不改 #350 分支）：
> 1. #350 可**直接 fast-forward 合入**（零冲突、0 落后）；
> 2. 前端若消费 `/menu-config/admin` 或 `/menu-config/tree`，需容忍新增的 `kind`/`legacy_root`/`has_grants`/`favorite_count` 四个键（纯增量，风险低）；
> 3. 若 B 线希望进一步降低风险，可在合入前用 `git merge-tree` 再核对一次 `backend/app/services/menu_visibility.py` 与 `nav_service.py` 仍为 0 差异（本单已在 `7a2be183` 上核过，合并后需在新 SHA 上复核一次）。

---

## 10. #349（`origin/nav/nav-07`）顺带核查（只登记，处置归 D 线）

`origin/nav/nav-07` 的 merge-base 是 `b63c7a93`（**早于 #348**），且它**自身带着一份 NAV-02 的实现文件**（因为它派生自 squash 前的 NAV-02 分支）：

- `git merge-base --is-ancestor 916936fc origin/nav/nav-07` ⇒ **NO**（不含 #348 的合并结果）
- 落后 main **5 个提交**

**但合并不回灌实现**：`git merge-tree --write-tree origin/main origin/nav/nav-07` 产出的合并树 `a285f996`，与 `origin/main` 相比，`backend/app/services/**`、`backend/app/api/v1/menu_config.py`、`backend/app/nav/**`、`backend/app/schemas/navigation.py`、`backend/app/config.py` **0 行差异** ⇒ NAV-02 读路径**不会被覆盖**。

**仅 2 个测试文件冲突**（需人工解）：
- `backend/app/tests/integration/test_home_favorites_api.py`
- `backend/app/tests/integration/test_menu_config_api.py`

⇒ 责任线：**D 线（R03/R02）**。最小恢复动作：解这 2 个测试文件的冲突时**以 main 侧（`916936fc` squash 后的版本）为准**，nav-07 只带它自己的新增用例。

---

## 11. 未决项与责任线

| # | 未决项 | 责任线 | 最小恢复动作 |
|---|---|---|---|
| U1 | main HEAD `7a2be183` **没有成功的 `merge-gate / failure-set-diff`**（基础 CI 8 个 backend 分片仍 in_progress；main 侧 push 闸门结论停留在 `916936fc` 且已过期 exit 3） | **D 线 R02** | 等 [run 52199672196](https://github.com/sunql/QA/actions/runs/52199672196) 的 8 个 backend 分片跑完，再取该 SHA 的闸门结论；**不得用 `916936fc` 的历史结论代替** |
| U2 | #349（`nav/nav-07`）落后 main 5 个提交、不含 `916936fc`；合入时有 2 个测试文件冲突；其闸门 run `tool_exit_code=1`（疑似净新增失败） | **D 线 R03/R02** | 先读工具报告定位净新增失败；解冲突时以 main 侧为准（见第 10 节） |
| U2b | #350（`nav/nav-04`）闸门 `tool_exit_code=6`（`CI_SURFACE_CHANGED`，须人工确认，非净新增失败） | **D 线 R02** | 判定 #350 的 CI 相关面变更是否有影响后放行（`--allow-ci-changes` 或等价豁免）；内容层面本单已核为无回灌 |
| U3 | 3 个退役码在 `legacyParents` 有条目但不在 `leaves`（新导航不渲染）；`section.analytics` 已在旧元数据但 DB 已折叠 | **D 线 R08**（目标库核对） | 切换前核对目标库是否已 collapse 这 3 码与 `section.analytics`；见 `docs/nav/evidence/NAV-08.md` 台账 |
| U4 | `ENABLE_NAV_CENTERS` 默认 **false** ⇒ 生产当前仍走旧壳；本单**未**改任何部署配置 | **B 线 + 运维** | 真正启用前须先完成 NAV-07 中心树迁移（契约 §2.1 运维前置：「先 07 迁移，再开 `ENABLE_NAV_CENTERS`」） |
| U5 | 新导航**只读**，不构成权限边界（隐藏 ≠ 安全边界，契约 §5.2.3） | **B 线** | 与 R03 的撤权验证一并复核写面守卫 |

---

## 12. 下游是否可启动

| 下游 | 可否启动 | 依据 / 前置 |
|---|---|---|
| **R05**（应用目录与采购工作区挂接） | ✅ **可启动** | 读路径接口已在 main `7a2be183`：`GET /api/v1/menu-config/navigation` 200、`/api/v1/menu-config` 旧 DTO 不变；`nav_config_v1.json` 随代码发布。**必须以 `7a2be183`（或之后）为准读接口**，不要再以 #348 的 PR 分支为准 |
| **R06**（七中心真实导航与管理授权联调） | ✅ **可启动（读路径）**；管理写路径依赖 #350 | 读路径已具备；写路径（`/admin`、`/tree`）依赖 #350 合入（现分支 `ba6a889a` 可直接 fast-forward，零冲突）。完整回归仍需 R04、R05 |
| **R07**（双视角及采购业务实测） | ✅ **可启动** | `nav_config_v1.json` 的 `perspectives` / `navPlacement` / `focusTarget` 已就位；R05、R06 读路径可用后即可真实联调；撤权回归等 R06 写路径 |
| **#350（nav/nav-04）** | ✅ **可继续并可合入**（内容层面）；⚠️ **其自身闸门仍 exit 6 待 R02 人工确认** | 无回灌（第 9 节）；零冲突、0 落后；闸门 run [52200087934](https://github.com/sunql/QA/actions/runs/52200087934) 的 `tool_exit_code=6` = `CI_SURFACE_CHANGED`（**不是净新增失败**，`core_check_exit_code=0`）⇒ 需 R02 判定 CI 相关面变更是否有影响后再放行 |
| **#349（nav/nav-07）** | ⚠️ **可继续，但合入前必须解 2 个测试文件冲突；且其闸门 run exit 1（疑似净新增失败）须先定位** | 实现不被回灌（第 10 节）；闸门 run [52204055177](https://github.com/sunql/QA/actions/runs/52204055177) `tool_exit_code=1`（`core_check_exit_code=0`，日志无 traceback）⇒ **责任线 D 线 R03/R02**；建议先合入 main 最新或解冲突时以 main 侧为准 |
| **NAV-08 正式开测（S1～S6）** | ❌ **仍 NO-GO** | **S2 未满足**（U1：main 同 SHA 无成功独立必需检查）；S1（同一候选）、S3（390 用例）、S4（真实联调）、S5（目标库）、S6（AC 归属）亦未齐 |

> 本单**不**宣告联合验收 GO；只确认「#348 的读路径能力已在主线且可用」，以及「#350 无旧实现回灌」。

---

## 13. 证据索引（可复核）

| 证据 | 位置 / 链接 |
|---|---|
| #348 PR | https://github.com/sunql/QA/pull/348 |
| #348 合并 SHA | `916936fc6a70c2cca36647368b91fad5d2899aa1` |
| PR 头 CI run | https://github.com/sunql/QA/actions/runs/52178078915 |
| 合并 SHA 的 CI run | https://github.com/sunql/QA/actions/runs/52191364076 |
| main HEAD CI run | https://github.com/sunql/QA/actions/runs/52199672196 |
| #349 闸门 run（tool_exit_code=1） | https://github.com/sunql/QA/actions/runs/52204055177 |
| 契约 | `docs/nav/contract.md`（冻结于 `b63c7a93`） |
| NAV-01 基线证据 | `docs/nav/evidence/NAV-01.md` |
| NAV-02 实现证据（#348 自带） | `docs/nav/evidence/NAV-02.md` |
| 本单证据 | `docs/nav/evidence/NAV-R01.md` |
| 样本 | `docs/nav/fixtures/navigation.{business,technical,procurement,empty}.json`、`docs/nav/fixtures/nav02/*.response.json`、`docs/nav/fixtures/abnormal/*.json` |
| 回归日志 | `/tmp/navr01_pytest.log`（90 passed，EXIT_CODE=0） |
| 只读探针输出 | `/tmp/navr01_probe2.out`（探针脚本 `/tmp/navr01_probe2.py`，临时文件，未入库） |
