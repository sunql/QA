# UI-V08 · 业务卡片与列表 · 证据（V1.3 Harness · C 线；V1.0 收口 C01 完成）

| 项 | 值 |
|---|---|
| 任务 | UI-V08（V1.3 NAV UI Harness）＋《下一批收口 V1.0》C01 收口 |
| 责任线 | C 线 |
| 基线 / 提交 | main `d3d6731a`；代码提交 `892ce5862f8c73469cf24931bef0e8900539764e`（分支 `feat/c01-business-object-cards`） |
| 完整 Harness 证据 | `Harness/changes/2026-12-29-v10-c01-business-object-cards/`（baseline/design/tasks/verification/rollback/summary + `evidence/`） |
| 下游接收人 | C02（集成/端到端）、控制器/A 线（i18n 9 key）、D 线（UI-G1 签认素材） |

## 1. 结论

- UI-V08 剩余样板视觉与业务语义（字段契约、责任独立、分组、类型图标、两视图一致）已完成；
  复用 #370/#380 的状态/列表/详情/操作，**未新建页面**。
- 范围待确认项：卡片对象码/域码（纳入原标准）→ 业务视角隐藏、技术视角保留；
  列表图谱标签（有用业务标识，UI-V15 已判 PASS）→ 保留并记后续；DEV-10/DEV-17 按任务书不改。
- 真实数据（8 对象矩阵）、1440×900 前后实拍、分组实拍、失败重试（toastCount=1）、
  权限 403/过滤、全量单测 410 files / 4261 tests、`tsc -b` 均通过。

## 2. 变更文件

见 `Harness/changes/2026-12-29-v10-c01-business-object-cards/design.md` §3（与代码提交 `892ce586` 一致）。
未改 `frontend/src/i18n/*.ts`；新增 9 个 i18n key 清单见 `summary.md` §3（当前双语兜底可用）。

## 3. 测试命令与退出码

| 命令（`.worktrees/c01/frontend`） | 退出码 | 结果 |
|---|---:|---|
| `npx vitest run`（16 个相关文件，含 C01 新 20 例） | 0 | 16 files / 219 tests passed |
| `npx vitest run --reporter=dot`（全量） | 0 | 410 files / 4261 tests passed |
| `npx tsc -b` | 0 | 通过 |
| `git diff --check` | 0 | 通过 |
| Playwright after（`-c e2e/v13-c01.playwright.config.ts`，13 场景） | 0 | 1 passed（≈21s） |
| Playwright retry（`-c e2e/v13-c01-retry.playwright.config.ts`，真实断后端） | 0 | 1 passed；toastCount=1 |
| Playwright before（`NAV_C01_PHASE=before`，8 场景） | 0 | 1 passed |

日志：`evidence/vitest-related.log`、`evidence/vitest-full.log`、`evidence/tsc.log`、
`evidence/playwright-c01-after.log`、`evidence/playwright-c01-retry.log`、`evidence/run-c01-*.json`。

## 4. 截图 / 脱敏响应

目录：`Harness/changes/2026-12-29-v10-c01-business-object-cards/evidence/shots/`（整页真实截图）：

- 改前（`d3d6731a`）：card / list / missing_responsibility / empty_search / technical_list /
  long_name / english_custom / detail_both（`*_before_d3d6731a.png`）
- 改后（`892ce586`）：同上 8 场景 + `group_type` / `group_department` / `group_user` /
  `group_department_list`（`*_after_892ce586.png`）
- 失败/重试：`C01_failure_after_892ce586.png`、`C01_retry_recovered_after_892ce586.png`

脱敏 API 响应：`evidence/api-business-objects-list.json`、`api-detail-C01BOTH.json`、
`api-detail-C01GHOST.json`；权限核对：`evidence/authz-check.log`（无口令/密钥）。

## 5. 逐项验收（预期 / 实际 / 证据 / 结果）

详见 `Harness/changes/2026-12-29-v10-c01-business-object-cards/verification.md` §4：

| 预期 | 实际 | 结果 |
|---|---|---|
| 责任部门/责任人独立，缺项各自待维护，不把部门当人 | 卡片/列表/详情两行独立；`C01DEPT` 责任人=待维护 | ✅ PASS |
| 状态按 B01 映射，未知不回落已发布 | PUBLISHED/ARCHIVED/PENDING/DRAFT/null 全部按映射；null→待维护 | ✅ PASS |
| 分组（对象类型/责任部门/责任人 + 未维护组） | 三组实拍 + 列表分组；未维护排最后 | ✅ PASS |
| 两视图/详情一致 | 列表新增状态/责任列；详情页头同套状态/责任 | ✅ PASS |
| 卡片 code / 域 code 范围评估 | 业务隐藏、技术保留（UI-V08 §3.2） | ✅ PASS |
| 长编码/长名不越界 | 卡片省略+tooltip；列表 ellipsis+title；无横滚 | ✅ PASS |
| 切换视图保留筛选 | 既有行为未破坏（测试通过） | ✅ PASS |
| 空责任不覆盖已发布 | `C01BOTH` 及单测 | ✅ PASS |
| 未授权字段不泄漏 | viewer 列表过滤 `[]`；详情/写 403 且无受限元数据 | ✅ PASS |
| 保留原有技术列表操作 | 技术视角仍含代码列/域码/编辑删除 | ✅ PASS |

## 6. 剩余阻断 / 待办

| 项 | 状态 | 责任 |
|---|---|---|
| 控制器补 9 个 i18n key | 非阻断（当前双语兜底；不出现裸 key） | 控制器 / A 线 |
| 五档全量（1920/1280/1024/390/883）重拍 | 本包按 1440×900 验收；五档沿用 UI-V15 既有证据 | C02 / D 线 |
| DEV-10 标题、DEV-17 中文保留 | 用户/任务书决定不改 | 控制器 / 用户 |
| D-B01-01 域/全局交叠、B03-6 存量指针 | B01 已登记已知限制/数据治理项；UI 不二次推断 | 控制器 / D 线 / 业务 |
