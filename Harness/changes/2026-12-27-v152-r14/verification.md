# R14 · 验证记录（命令 / 退出码 / 实际结果）

> 环境：隔离 PG `localhost:5434/qa_metadata_test_v152_r14` + Neo4j `bolt://localhost:7688`；后端经 `~/.qa-tools/qa_pytest_lock.py` 串行锁；`TEST_DATABASE_URL` 显式导出；未触碰 5433 `qa_metadata` 生产库；未触碰生产 / 共享环境。
> 证据均脱敏：无令牌 / 连接串 / 个人信息 / 受限正文。

## 1. 后端（真实 PostgreSQL + 完整 API 链路）

| # | 命令 | 退出码 | 结果 |
|---|---|---|---|
| B1 | 基线：`test_v15_gov_01_quality_linkage.py`（改造前） | 0 | 19 passed |
| B2 | 新增用例定向：`test_v15_gov_01_quality_linkage.py -k '人工确认 or 两条反馈 or 扫描与复检超时'` | 0 | 3 passed（18 deselected） |
| B3 | 路由门禁定向：`test_governance_write_route_auth.py -k 'confirm-link or governance_routes_are_registered'` | 0 | 2 passed（119 deselected） |
| B4 | 组合回归：`test_v15_gov_01_quality_linkage.py` + `test_v15_ops_01_ai_ops.py` + `test_v15_ops_02_health_api.py` + `test_governance_write_route_auth.py`（`-q -p no:randomly`） | 0 | **194 passed**（154.77s；组合跑于 confirm 硬化前，硬化后 B5 定向复跑通过） |
| B5 | 硬化后复跑：`test_v15_gov_01_quality_linkage.py -k '人工确认'` | 0 | 1 passed（3.51s，20 deselected） |
| B6 | `ruff check` 改动后端文件 | 0 | All checks passed（改动文件；`scanner.py` 导入排序同步整理） |
| B7 | `git diff --check` | 0 | 无空白错误 |
| B8 | 迁移检查：无 alembic 文件改动（head 仍 `0233`） | — | 未新增 / 未修改迁移 |

新增 / 修改后端用例（均在既有测试文件，无新增测试文件）：

- `test_v15_gov_01_quality_linkage.py`（19 → 21）：
  - `test_回链_人工确认整改关联仅可核才写且不误配`
  - `test_回链_两条反馈重放交叉验证与同键异组织不串单`
  - `test_扫描与复检超时未知不记零且不自动关单` 追加「依赖恢复后复检仍开放、重复扫描不增单」断言（节点数不变）
- `test_governance_write_route_auth.py`：`_WRITE_ROUTES` 登记 `POST /api/v1/governance/quality/issues/{issueId}/confirm-link`（参数化 +1 节点，121 passed 文件内）

真实响应样例（脱敏，由测试可选证据目录产出，已归档）：

- `artifacts/confirm-link-sample.json`：确认后 `evidence` / `REVIEWED` 事件 / trace `linkedIssues`（CONFIRMED + versionMatch=true）与拒绝样例（非 admin 403、缺参数 422、案件不存在 404、执行号 / 版本 / 对象不一致 422）。
- `artifacts/quality-link-trace-sample.json`：trace 映射与同对象异版本（CONFIRMED/versionMatch=true 与 POSSIBLE/versionMatch=false）及 `navigation.backLink`（`gov01-quality-link/v1`）。

## 2. 前端（Vitest 组件级 + 构建）

| # | 命令 | 退出码 | 结果 |
|---|---|---|---|
| F1 | 基线定向 4 文件（改造前） | 0 | 4 files / 36 passed |
| F2 | 定向 5 文件（最终改动后）：`GovernanceQualityPanel.test.tsx` / `governanceQualityPanelInteractions.test.tsx` / `governanceQualityApi.test.ts` / `v15_ops_01.test.tsx` / `RetrievalEval.test.tsx` | 0 | 5 files / **68 passed**（27 + 5 + 13 + 16 + 7） |
| F3 | 相关回归 6 文件：`v15_ops_02.test.tsx` / `OpsDashboard.test.tsx` / `UsagePage.test.tsx` / `opsDashboardApi.test.ts` / `opsHealthApi.test.ts` / `i18n.test.ts` | 0 | 6 files / 58 passed |
| F4 | `RetrievalEval.test.tsx`（补 `MemoryRouter` 包裹后，含于 F2） | 0 | 7 passed |
| F5 | `npm run build`（`tsc -b && vite build`，列拆分前 5.17s；列拆分后复建 4.54s） | 0 | 构建成功（4610 modules） |
| F6 | 全量 `npm run test:coverage`（见 §3 最终干净运行） | 0 | 见 §3 |
| F7 | 已知 flaky `ProcurementPendingDeliveryPage.test.tsx` 单独重跑 | 0 | 5 passed（未改该文件） |

已知环境波动记录（均与本次改动无关、单独复跑通过，均未改相关测试文件）：

- 首次全量并发运行失败：`RetrievalEval.test.tsx` 5 例（原因：页面内子组件 `OpsFeedbackPanel` 新用 `useSearchParams`，既有测试夹具缺 `MemoryRouter` ⇒ **已补夹具**，属本次改动需要，F4 通过）。
- 第二次全量并发运行失败：`TermDictionaryManager.test.tsx` 1 例（`/必填项/` 多元素，并行负载下既有 flaky）；单独/与 OntologyPage 复跑 46 passed。
- 第三次全量并发运行失败：`TermDictionaryManager.test.tsx` 1 例 + `OntologyPage.test.tsx` 1 例（15s 超时，并行负载下既有 flaky）；单独复跑 46 passed。
- 故最终干净运行使用 `--minWorkers=1 --maxWorkers=2` 降低本机并行负载（其它 4 条线同时跑 pytest）；输出见 §3。

## 3. 前端全量覆盖率（最终干净运行）

- 命令：`cd frontend && npm run test:coverage -- --minWorkers=1 --maxWorkers=2 > /tmp/r14_fe_cov6.log 2>&1`（代码提交 `d532cc05`；含列定义拆分后的最终源）
- 退出码：**0**
- 摘要：**Test Files 368 passed (368)；Tests 3717 passed (3717)**；Duration 398.02s
- 覆盖率：`All files | Stmts 89.24% | Branch 82.79% | Funcs 82.94% | Lines 89.24%`（functions ≥ 80% 通过）
- 检查：摘要**无 `Errors` 行**（`grep -n 'Errors'` 无命中）；无失败用例。

## 4. 场景预期 vs 实际（T02–T07 正反例）

| 场景 | 预期 | 实际（测试断言） | 结果 |
|---|---|---|---|
| 反馈 → 质量：授权回链 | href / 导航 URL 精确等于 `gov01-quality-link/v1` 路径，保留 objectKey/versionKey/executionId/caseId；关联问题追加 issueId | `v15_ops_01.test.tsx` 站内导航用例通过；`GovernanceQualityPanel.test.tsx` 精确过滤用例通过 | 通过（组件） |
| 质量 → 反馈：返回原反馈 | `/retrieval-evals?caseId=N`；深链 / 刷新自动打开对应 trace；非法 caseId 不请求 | `GovernanceQualityPanel.test.tsx`、`v15_ops_01.test.tsx` 深链用例通过 | 通过（组件） |
| 切换记录 / 迟到响应 | 旧 trace 立即清空；慢响应不得覆盖新记录；旧详情不残留 | `v15_ops_01.test.tsx` 双 deferred 用例；`GovernanceQualityPanel.test.tsx` 切换用例通过 | 通过（组件） |
| 关联强度展示 | 仅 CONFIRMED+versionMatch=true 称「经确认」；POSSIBLE / 版本不一致中文区分，不出现裸枚举 | `v15_ops_01.test.tsx` 四态用例；`GovernanceQualityPanel.test.tsx` 四态用例（DOM 无 CONFIRMED/POSSIBLE） | 通过（组件） |
| 限制跳转 | 外域 / 协议相对 / 其它协议 / 编码绕过 / 伪造对象 / 未知查询串 / 重复键全部拒绝；缺回链安全退路 | `governanceQualityLink 安全校验` 6 组 + 组件循环用例通过 | 通过（组件） |
| 详情端重新鉴权 | 不可见 / 撤权 404/401/403 无标题 / 版本 / 链接 / 反馈案件 | 后端 `test_回链_…` + 前端详情 404/403 用例通过 | 通过（隔离） |
| 固定关联（人工确认） | 可核才写；非 admin 403；不匹配 422；不存在 404；幂等；不改状态；POSSIBLE 不冒充 | `test_回链_人工确认整改关联仅可核才写且不误配` 通过；路由门禁守卫通过 | 通过（隔离） |
| 两条反馈交叉 | 同题目原案 + 重放按执行号隔离，不串单；旧运行 / 旧案保留；跨组织空集 / 404 | `test_回链_两条反馈重放交叉验证与同键异组织不串单` 通过 | 通过（隔离） |
| 撤权清理 | 清详情 / 列表 / 追溯 / 旧指标；导出入口收起；无旧链接 | 前端三组件撤权用例 + 后端真实会话撤权用例通过 | 通过（隔离 + 组件） |
| 复发 / 超时 / 恢复 | 旧运行保留、复测另编号、重复扫描不增单、复发重开、超时 ERROR 不关单、恢复后仍命中保持开放、确认不改状态 | `test_c05_*` / `test_c06_*` / `test_回链_问题详情…` / `test_扫描与复检超时…` 通过 | 通过（隔离） |
| 键盘 / 长文本 / 空态 / 失败重试 | 详情按钮聚焦 + Enter 可打开；长标题完整渲染；空数据空态；列表 / 详情 / 追溯 / 导出失败有中文提示 + 重试 | 前端组件用例通过 | 通过（组件级） |

## 5. 真实浏览器 / 真实部署走查（待验，不伪造）

> 任务书 §5：需要界面验收时用**真实登录、不拦截 HTTP**，记录操作和返回，不能以 mock 或 API 代签。本环境无隔离后端 + 前端联调栈与真实浏览器账号 ⇒ **待验**。

| 项 | 状态 | 原因 | 责任人 | 最小复跑条件 / 命令 |
|---|---|---|---|---|
| 桌面 & 窄屏布局、可聚焦、键盘进入 / 返回、长文本、无数据、失败重试 | **待验** | 仅有 Vitest jsdom 组件级证据；无真实浏览器环境与真实管理员 / 普通用户账号 | 前端 / 发布负责人 | 起隔离前后端栈（隔离 PG 5434 测试库 + 独立前端端口），用真实登录（不拦截 HTTP）在 `/retrieval-evals`、`/data-quality?tab=governanceQuality`、`/ops-dashboard`、`/usage` 走：反馈追溯 → 打开质量台账 → 问题详情 → 去反馈页；记录真实请求 / 状态码 / 截图 / 返回；刷新 / 后退 / 深链各一次 |
| 两方向页面完成 | **待验** | 同上 | 前端 / 发布负责人 | 同上；确认 POSSIBLE / versionMatch=false 不显示为已确认，非法回链走安全退路 |
| 外部告警 / 恢复窗口（真实外发、真实恢复） | **待验（单列）** | 无外部告警凭据与独立恢复窗口 | 运维 / 安全 / 发布负责人 | 签约与凭据后配置通道并留真实回执；**本单未触发真实通知** |
| 真实部署撤权账号旧链接 / 复制 / 导出 | **待验** | 需真实部署与可撤权隔离身份 | 安全 / 发布负责人 | 撤权后访问统计 / 详情 / 旧链接 / 复制 / 导出；期望 401/403 且无旧数据（隔离证据见 `access-denial-recurrence.md`） |
| A5 真实原题 / 复测运行与业务真值 | **待验** | A5 回放与业务真值未交付 | A5 / 业务 | A5 以原题 / 相同口径 / 可比快照新会话重放并给出真值；L3.04 双条件签署 |
| J07 无主内容 / J08 依赖未知 | **待验（保守隔离）** | D1 / D2 / A5 未裁定 | D1 / D2 / A5 / 治理负责人 | 裁定后按当前权限复验并回填；见 `J07-J08.md` |

## 6. 交付回执

- 代码提交（本地，未 push / 未开 PR / 未合并）：`d532cc05` `feat(r14): V1.5.2 R14 反馈回链消费与人工确认整改关联契约`（17 files，含定向测试）。
- 归档提交：`docs(r14): V1.5.2 R14 归档与交接件`（本归档目录；见 `git log`）。
- 覆盖率摘要：见 §3（最终干净运行）。
