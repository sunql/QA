# V1.0 A01 · UI 样板全局导航与视觉收口 · summary

- **单号**：A01 ·《QA Harness 下一批收口 V1.0》A 线 · W1
- **日期**：2026-12-29（UTC 记录）
- **分支 / 基线**：`feat/a01-ui-nav-visual`，基线 `origin/main` `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`
  （worktree `.worktrees/a01`；主检出目录未改动）
- **状态**：**DONE_WITH_CONCERNS** —— 技术回归/导航/路由/权限/开关/1440×900 实测完成（82/82 checks）；
  DEV-02/15 修复已在 PR #393 的 #381（`cd3eb943`）但**尚未合入 main**（按口径不重复造，登记外部依赖）；
  DEV-10 待用户裁定；DEV-17 用户已决定保留中文；`/object-workbench` 普通身份建模入口可见（写面全 403，无越权）记 UI-V10 后续。
- **代码/迁移/CI**：**无产品代码改动、无迁移、无 i18n/权限/阈值/CI 改动**；仅新增
  `Harness/changes/2026-12-29-v10-a01-ui-nav-visual/`（六件套 + tools + evidence）。
- **远端**：已提交并推送 `feat/a01-ui-nav-visual`；**未开 PR、未合并、未生产发布**（PR 由控制器创建/合并）。

## 1. 需求

按《QA Harness 下一批收口 V1.0》A01 任务书：复核 DEV-01–20 与既有 58 项台账（已满足项填回归证据、
不重造）；验证七中心/29 组/页面菜单注册及启用开关（不硬编码数量）；验证路由刷新、返回、当前中心高亮、
折叠/展开、菜单权限、无重复透视入口；在 1440×900 实际部署入口测量 64px 全局区、首排卡片顶基线约
239px、灰缝/标题层级/工具栏/列表首屏/溢出/toast 单发；确认普通用户建模入口服务端 403（若有越权立即阻断）。

**结论**：全部技术实测通过（82/82 checks；前端单测/tsc/E2E 全绿；后端 pytest 316 passed / exit 0）；
**无产品代码整改清单**（未发现新增真实缺口或越权）；仅 3 类外部/待决项登记于 `verification.md` §7
（#381/PR #393 依赖、DEV-10 WAIT_USER、UI-V10 建模入口可见性）。

## 2. 设计评审（≥2 候选）

详见 `design.md` §2。关键取舍：
- 基线取 `origin/main` `d3d6731a`（不 merge W0 分支；#381 按控制器口径只读参照、不重复造）；
- D01 共享隔离库被并发 pytest 清空 ⇒ 自建独立库 `qa_metadata_test_a01` + `18002/5182`（旧壳反例 `18003/5183`），
  不碰共享栈 `5173/8000/5433`、他人环境 `5180/18000`；
- 视觉证据不重拍/覆盖 UI-V15-B（`docs/nav/ui/shots/v13-after/**`，PR #393），本包独立采 1440×900 原图 + 计算样式；
- 用真实浏览器 + 真实后端/DB（不拦截 `/api/v1`）；mock E2E 仅作逻辑回归；菜单数量以实际接口为准。

## 3. 数据模型变更

无。无迁移；未改 `backend/alembic/versions/**`。隔离库 `qa_metadata_test_a01` 走既有 `alembic upgrade head`（`0234`，186 表）。

## 4. 接口契约变更

无 HTTP API/DTO/状态机变更；未改 `frontend/src/i18n/*.ts`。新增本包工具/产物契约：
- `tools/a01_verify_nav_visual.mjs`（真实浏览器只读采集/断言；输出 metrics JSON + 1440×900 原图）；
- `tools/a01_seed.sql`（仅 `qa_metadata_test_a01`，库名守卫；合成 `A01PUB`/`A01LONG`）；
- `evidence/a01-nav-visual-metrics-d3d6731a.json`（`schema=v10-a01-nav-visual/v1`，82 checks）、
  `evidence/screenshot-manifest.json`、`evidence/navigation-admin-a01.json` 等。

## 5. 实现要点

- **零产品代码改动**：`frontend/src/**`、`backend/app/**` 与 `origin/main` 一致；本包只新增 `Harness/changes/2026-12-29-v10-a01-ui-nav-visual/`。
- 视觉实测（1440×900，admin）：通栏 64px；一级轨 88px/#172C48；二级栏 236px/#F4F8FC/标题 18/600/分组 16/500；
  页标题 20/600/#161B22；工具栏 1 行 36px（nowrap）；宽搜索 445.5px；首排卡片 top=**239px**；卡片 7 张/3 列/
  gap 14px；`A01PUB` 真实已发布绿 #21966A + 责任人；`A01LONG` 长名 + 附域；业务视角列表无对象代码列；无横滚；toast 常态 0。
- 导航：7 中心 / 29 组 / 57 唯一页（60 呈现）+ 1 utility（`item.home`），warnings=0；刷新/返回/高亮/折叠展开/
  技术视角深链/双视角唯一（secondary=1 / page=0）全 PASS；6 身份权限矩阵 + 未授权路由无高亮；
  `ENABLE_NAV_CENTERS=false` → 404 `NAV_CENTERS_DISABLED` + 旧壳回退；AI/编排默认关；`ENABLE_ONTOLOGY_MODELING`
  默认关 404 / 开启 buyer 403。
- 普通用户建模入口：`d01_buyer_proc` 在 `/business-objects` 无新建/建模（只读提示）；在 `/object-workbench`
  可见「新建对象并建模」按钮，但服务端写面全部 **403**（business-objects、ontology/classes、ontology/properties、
  object-workbench fields/kpis）⇒ 无越权；记 UI-V10 后续。
- 关键环境事实：D01 共享库 `5434/qa_metadata_test_d01` 采集期间被并发清空（users=0/menu_config=0）；
  A01 自建隔离库/端口完成全部证据。

## 6. 测试 / 验证

- 前端 `npx tsc -b` → exit 0（`evidence/frontend-tsc.log`）。
- 前端全量 `npx vitest run --reporter=dot` → exit 0（**409 files / 4239 tests passed**，`evidence/frontend-vitest-full.log`）；
  定向 37 files / 472 tests → exit 0（`evidence/frontend-vitest-targeted.log`）。
- `nav-centers` E2E → exit 0（**15 passed**，`evidence/frontend-e2e-nav-centers.log`）；
  `nav-ui-real` 真实后端 12 行 → exit 0（V31 2 passed + 余 9 passed；42 张原图；`evidence/frontend-e2e-nav-ui-real-*.log`）。
- A01 真实采集器 `a01_verify_nav_visual.mjs` → exit 0（**82/82 checks**；`evidence/a01-nav-visual-metrics-d3d6731a.json`）。
- 后端 pytest（锁；`qa_metadata_test_a01_pt`；8 个导航/种子/开关/门禁文件）：**exit 0 / 316 passed**（5:48；1 既有 pymilvus warning）
  （`evidence/backend-nav-pytest.log`、`.exit`）。
- 逐项 58 项 / DEV-01–20 / 1440×900 测量 / 权限/开关矩阵见 `verification.md` §3–§6。

## 7. 安全审查

- 未触发 product security-reviewer（无产品代码/权限/迁移/i18n 改动）；已执行证据秘密扫描：
  对全部文本证据扫描 10 个隔离口令/密钥/JWT 值 → **0 命中**；无 token/口令入库入证据。
- 写探针使用空 body（鉴权先于校验；即使门禁失效也不会落库）；非 admin 全部写面实测 403；
  最小权限 `d01_user_plain` 菜单 2 中心/2 页、管理面 403；未见越权路径。
- 未扩大权限、未隐式发布、未自动合并、未生产写入；未写 `5433 qa_metadata`。

## 8. 部署验证

无部署（本包不发布）。开发版隔离栈验证：前端 `5182` → 后端 `18002`（真实连接，`/api/v1/health` 200）；
旧壳反例 `5183 → 18003`（`ENABLE_NAV_CENTERS=false`，导航 404 + 旧壳正常）；`5433/5173/8000/5180/18000` 未触碰。
回退与环境清理见 `rollback.md`。

## 9. 关联

- 任务书：`docs/1227/QA_Harness_下一批收口_V1.0/A线/A01_UI样板全局导航与视觉收口.md`
- 总控/核查/交接：`00_总控与派单顺序.md`、`01_最新代码核查与复用清单.md`、`02_依赖与接口交接.md`、`03_验收与证据总表.md`
- 视觉标准/原型：`docs/1227/QA_Harness_下一批收口_V1.0/参考/视觉验收标准_V1.3.md`、`参考/最早确认UI原型.png`
- 六件套：`baseline.md`、`design.md`、`tasks.md`、`verification.md`、`rollback.md`、`summary.md`
- 历史只读：`docs/nav/evidence/UI-V15-A-before.md`、`origin/feat/v10-w0-batch-b03:docs/nav/evidence/UI-V15.md`（PR #393，未合）
- 下游：C02（样板端到端集成，待 #393 合入后最终视觉结论）、D02（UI-G1 仍 WAIT_USER）、控制器（合并顺序：先 #393 再本包）
- 提交/推送：分支 `feat/a01-ui-nav-visual`；提交见 `git log -1 --oneline`（本文件所在提交）；已推送（未开 PR/未合并）
