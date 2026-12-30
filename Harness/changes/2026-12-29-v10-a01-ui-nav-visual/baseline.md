# V1.0 A01 · UI 样板全局导航与视觉收口 · baseline

- **单号**：A01 ·《QA Harness 下一批收口 V1.0》A 线 · W1
- **日期**：2026-12-29
- **分支 / 基线**：`feat/a01-ui-nav-visual`，基线 `origin/main` = `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`
  （worktree `.worktrees/a01`；主检出目录未改动）
- **状态**：DONE_WITH_CONCERNS（技术回归/导航/权限/开关实测完成；2 项视觉偏差依赖 PR #393 的
  #381 修复合并；DEV-10 待用户裁定；DEV-17 用户已决定保留中文；无产品代码改动）
- **代码/迁移/CI**：**无产品代码改动、无迁移、无 i18n/权限/阈值改动**；仅新增
  `Harness/changes/2026-12-29-v10-a01-ui-nav-visual/`（六件套 + tools + evidence）。
- **远端**：提交并推送 `feat/a01-ui-nav-visual`；**未开 PR、未合并、未生产发布**。

## 1. 输入与规则

| 类别 | 路径 |
|---|---|
| 总控 | `docs/1227/QA_Harness_下一批收口_V1.0/00_总控与派单顺序.md` |
| 任务书 | `docs/1227/QA_Harness_下一批收口_V1.0/A线/A01_UI样板全局导航与视觉收口.md` |
| 核查/复用 | `docs/1227/QA_Harness_下一批收口_V1.0/01_最新代码核查与复用清单.md` |
| 视觉标准/原型 | `docs/1227/QA_Harness_下一批收口_V1.0/参考/视觉验收标准_V1.3.md`、`参考/最早确认UI原型.png` |
| 规则 | `CLAUDE.md`、`Harness/rules/` |
| 历史证据（只读未改） | `docs/nav/evidence/UI-V15-A-before.md`、`docs/nav/evidence/UI-V15-A-before-seed.sql`、`docs/nav/evidence/UI-B03.md`、`docs/nav/ui/run-v13-before.json` |

## 2. 候选与环境快照（实测）

| 项 | 实测值 | 说明 |
|---|---|---|
| 前置 G380 | `#380` 已合并进 main（`d3d6731a`）；`#369/#370/#371/#372/#373/#374/#380` 均在 main | 按 `04_任务派单台账.csv` 记录 G380 已满足 |
| `#381`（DEV-02/DEV-15 余项） | **未合入 main**；代码在 `origin/feat/v10-w0-batch-b03` 的 `cd3eb943`（PR **#393** OPEN，CI pending） | 本包**未重复造**；按控制器口径作为「已修复」参照只读引用（`git show cd3eb943`） |
| `#382` UI-V15-B 改后实拍 | 同在 `origin/feat/v10-w0-batch-b03`（`docs/nav/evidence/UI-V15.md`、`docs/nav/ui/shots/v13-after/**`、`docs/nav/ui/run-v13-after.json`） | 只读复核，**未重拍/未覆盖** |
| A01 产品代码 | 与 `origin/main` `d3d6731a` 完全一致（`frontend/src`、`backend/app` 零改动） | 本包只做回归 + 证据 |
| 隔离环境（自建，避免并发踩踏） | 后端 `http://127.0.0.1:18002`（worktree 源码 `d3d6731a`）；前端 `http://localhost:5182`（vite dev，`/api` 代理 18002） | 见 §3 环境说明 |
| 元数据库 | PG `localhost:5434 / qa_metadata_test_a01`（alembic head `0234`，186 表） | 独立测试库；**未写 5433 `qa_metadata`** |
| 旧壳反例栈 | 后端 `18003`（同库、`ENABLE_NAV_CENTERS=false`、`ENABLE_ONTOLOGY_MODELING=true`）+ 前端 `5183` | 开关关闭/缺省反例 |
| 开关（常规栈） | `ENABLE_NAV_CENTERS=true`、`APP_ENV=development`、`AUTH_MODE=real`、`WIKI_VECTOR_SYNC_ENABLED=false`、`RATE_LIMIT_ENABLED=false` | 其它 AI/编排开关缺省关 |
| 身份 | D01 工具在 A01 隔离库开通 6/6 PASS：`d01_admin_a`、`d01_admin_b`、`d01_buyer_proc`、`d01_legal_proc`、`d01_user_plain`、`d01_reviewer_b` | 口令仅经环境变量；证据不含口令 |
| 合成数据 | 5 条基础业务对象（`seed_business_objects`：SUPPLIER/MATERIAL/PO/GR/IQC）+ 2 条 A01 合成对象（`A01PUB` 已发布、`A01LONG` 长名+附域+责任人） | 种子：`tools/a01_seed.sql`（库名守卫，仅 `qa_metadata_test_a01`） |
| 浏览器 | Chromium **151.0.7922.34**（Playwright bundled）；浅色 / 中文 / 100% / DPR 1 / 1440×900 | 由采集器记录于 metrics JSON |
| 共享栈 | `5173/8000/5433` 未触碰；`5180/18000`（他人隔离）未触碰；D01 栈 `5181/18001` 未修改 | 只读观察 |

### 2.1 D01 隔离库并发踩踏说明（如实记录）

开工后先在 D01 交付栈（`5181→18001`，PG `5434/qa_metadata_test_d01`）完成首轮 V31 实拍；随后发现
该库被**并发进程**清空（`users=0`、`roles=0`、`menu_config=0`，同时刻本机有其它线的 `pytest` 进程在跑），
D01 栈登录变为 401。为避免与他包互相干扰，A01 **自建独立隔离库** `qa_metadata_test_a01` 与独立端口
`18002 / 5182`（以及旧壳反例 `18003 / 5183`），重新执行：`alembic upgrade head` →
后端 lifespan 自动 seed（admin/菜单 106 行/数据域/本体类）→ D01 `provision_identities.py` 6/6 PASS →
`seed_business_objects` + `a01_seed.sql` → 重启后端（registry warmUp）。全部证据来自该独立栈。
**未对 D01 库/共享栈/5433 执行数据或结构修改**（早期仅正常登录尝试产生会话记录；发现 D01 库被并发清空后改用自建库；5433 未连接写入）。

## 3. 基线与缺口（只做未完成项或回归）

| 类别 | 基线实测结论 | 本包动作 |
|---|---|---|
| DEV-01/03/04/05/06/07/08/09/11/12/13/14/16/18/19/20 + BLOCKED-B03 | 已在 #369/#370/#371/#380 落地 | **回归**（本包独立实测 82/82 检查 + 既有 UI-V15.md 证据只读引用），不重新改造 |
| DEV-02 通栏灰缝 / DEV-15 余项（二级中心标题 + 卡片名 #161B22） | main `d3d6731a` **仍复现**（实测 `1px solid rgb(226,232,240)`；两处 `rgb(15,23,42)`）；修复已在 `#381 cd3eb943`（PR #393 未合） | **不重复造**；登记为外部依赖（`pendingExternal381`）；合并 #393 后应自动闭合 |
| DEV-10 页标题文案「业务对象」vs 原型「业务对象管理」 | 仍在；原型声明为风格延展 | **WAIT_USER**（不自行决定） |
| DEV-17 英文态叶标签/域名保留中文 | 用户 2026-12-29 已决定保留中文、不做本地化 | **不修**（非缺口） |
| 建模入口可见性（`/object-workbench`） | 普通身份 `d01_buyer_proc` 可见「新建对象并建模」按钮（既有注释已登记） | 验证服务端全部写面 **403**（无越权）；可见性记录为 **UI-V10 后续** |
| 导航/路由/权限/开关 | 7 中心 / 29 组 / 57 唯一页（60 呈现）+ 1 utility；刷新/返回/高亮/折叠/视角唯一/权限矩阵/开关反例 | 本包 **真实环境实测**（82/82 PASS） |

### 3.1 菜单数量口径（以已迁移入口为准，不硬编码）

- 本包实测（新装目标树 + `ENABLE_NAV_CENTERS=true`，admin）：**7 中心 / 29 组 / 57 个唯一页码
  （60 个页面呈现，因 `item.ontology`、`item.ontologyProperties` 在数据中心双视角有别名呈现）
  + 1 个 utility（`item.home`）**，`warnings=0`。
- 任务书提到的「53 页」来自 `docs/nav/evidence/NAV-07-5433-target-snapshot.md` 对 **5433 存量迁移库**
  的实算（该库存在 20 个自隐藏/隐藏祖先叶与退役码；本隔离库为新装树：65 个 item 中 7 个隐藏、
  58 个可见 → 57 中心页 + 1 utility）。两者差异属**数据基线不同**，不是注册缺失；
  `29 组` 与 `7 中心` 一致。本包断言以实际导航接口/可执行入口为准，不硬编码数量。

## 4. 复用清单

- 复用 `#380` 的视觉样板作用域（`frontend/src/theme/navSampleScope.ts`）与七中心壳
  （`CentersShell` / `CenterRail` / `CenterSecondaryNav` / `CenterTopBar`）。
- 复用既有测试：`frontend/src/tests/navSampleScope.test.tsx`、`v13Dev07UniquePerspectiveSwitch.test.tsx`、
  `navigation*.test.ts`、`businessObject*.test.ts`、`globalErrorToast.test.ts`、
  `navRetryRestoresIdentity.test.tsx`；`frontend/e2e/nav-centers.spec.ts`（mock 逻辑回归）、
  `frontend/e2e/nav-ui-real.spec.ts`（真实后端 12 行）、`docs/nav/ui/coverage.json`。
- 复用 D01 `tools/provision_identities.py`（仅对新隔离库 18002 执行）。
- 复用 `backend/scripts/seed_business_objects.py`。
- **未**修改 `frontend/src/i18n/*.ts`、**未**修改历史证据文件、**未** merge W0 分支。
