# Q4-C03 · tasks

## 1　已完成

- [x] **T1** 基线与差异清单（C03-D-01…C03-D-20）登记，含判据 / 受益 / 风险（`baseline.md` §3）
- [x] **T2** 样板作用域批次登记 + 启用：`v33-applications-home` → `/applications`、`/home`
      （`frontend/src/theme/navSampleScope.ts`），相邻前缀不误命中
- [x] **T3** 应用目录**自适应网格**（`repeat(auto-fill, minmax(280px, 1fr))`）+ 卡片统一
      `CardSurface` + 共享 `PageHeader`（`ApplicationDirectoryPage.tsx` / 新 `.module.css`）
- [x] **T4** 应用目录**工程文案清理**：入口卡去掉「沿用原…/ENABLE_* 开关」描述；已发布卡
      去掉内部「应用标识 appKey」；帮助正文改为 3 条用户操作步骤（**i18n 零改动**）
- [x] **T5** 应用目录**三态区分**：未授权（`application-directory-unauthorized`，`appLayout.menuEmpty`）
      / 空目录（`application-directory-empty`，`applicationDirectory.empty`）/ 加载失败（既有错误+重试）
- [x] **T6** 首页**常用功能默认 8 项 + 展开/收起**（`FAVORITE_DEFAULT_VISIBLE = 8`，复用既有键）
- [x] **T7** 首页**可用问答入口**（问候条右侧「智能问答」→ `/chat`）+ 标题消费样板变量
- [x] **T8** 测试更新与新增：
      - `applicationDirectory.test.tsx`：UI-02 帮助断言改操作步骤；空态拆分为未授权/空目录；
        新增网格/单卡不拉满整行/工程文案清理用例
      - `applicationDirectoryNavigation.test.tsx`：navigation 空叶改未授权态 + 新增空目录用例
      - `HomeDashboardPage.test.tsx`：收藏 8 项折叠 + 问答入口跳转 `/chat`
      - `navSampleScope.test.tsx`：批次登记/启用/命中/不误命中
- [x] **T9** 定向回归：11 文件 **131 passed**；`npx tsc -b` 零错误；`git diff --check` 干净
- [x] **T10** **真实页面实拍**（隔离栈 5434 专用库 + 后端 8025 + Vite 5185 + Playwright Chromium）：
      应用目录 1440 / 帮助抽屉 / 暗色 / 390 窄屏；首页 1440 / 收藏 8→12→8 / 暗色；真实 API PUT 收藏
      （`evidence/` 截图 + `probe-*.json`）
- [x] **T11** 六件套归档（`baseline/design/tasks/verification/rollback/summary`）

## 2　未完成 / 待验（**本包不代签**）

- [ ] **T12** **英文态（en-US）实拍**：应用目录/首页切换英文后未做截图（自动化单测覆盖了复用键，
      i18n 文案由既有键提供；真实英文界面待 C04 第一轮 D 线复拍）
- [ ] **T13** **受限账号实拍**（非 admin / 仅催货 / 仅设计）：本包专用库仅 seed 了 admin 账号；
      权限矩阵由既有单测 + C07 已取证场景覆盖，**受限账号首页/目录实拍**记为待验
- [ ] **T14** 键盘全链路（Tab 顺序/焦点环）实拍：仅验证了 HelpDrawer Esc 后焦点返回触发按钮
      （`focusAfterEsc = ui02-app-directory-help-trigger`）；完整键盘巡检待 C04 复拍
- [ ] **T15** 首页中/暗色与五档视口（仅做了 1440 浅/暗 + 目录 390）逐视口截图归档
- [ ] **T16** 交 C04 的「V11/13/12 模板及应用入口清单」汇总页：本包在本目录保留模板与入口清单
      事实（`baseline.md` §3、`verification.md` §5），是否另建 `docs/nav/evidence/UI-V11.md` 等
      **未新建**（避免与 D04/D09 共用 SSOT 抢占；按 05 规则由 D 线归口）

## 3　明确不做

- ❌ 不改 `frontend/src/i18n/*.ts`（控制器专属；全包复用既有键）
- ❌ 不改 `applicationDirectoryModel.ts` 权限/开关裁决、`ProcurementWorkspace.tsx`、`AiApplicationsPage.tsx`
- ❌ 不改 `docs/nav/evidence/UI-V15.md`、`UI-V15-G1-签认单.md`、`NAV-R07.md`、
      `02_四线派单与交付台账.csv`、`docs/nav/tools/verify_nav_baseline.py`
- ❌ 不改 `.github/workflows/`、CI 基线文件、`.github/ci-core-test-set.json`
- ❌ 不写 5433（共享 dev/prod 同库）；本包只写自己的 5434 专用库
- ❌ D-08 企业知识文档弹窗（C05/U2）；`/procurement/*` 与 `/admin/ai-applications` 模板（C04/U1）
