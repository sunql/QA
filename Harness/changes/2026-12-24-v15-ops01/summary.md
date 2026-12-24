# OPS-01 结论（summary）

- **包**：OPS-01 · AI 运营、评测与反馈（V1.5.1 · D 线 · 第 3 批 · 18 包最后一个）
- **分支**：`feat/v15-ops01`（worktree `.worktrees/v153-e`），**未 push、未开 PR、未合并**
- **基线**：`05bd638d`（`origin/main`）
- **迁移**：`0232`（单一 head；`down_revision = "0229"`）
- **新增开关**：`ENABLE_OPS_METRICS`（**默认关** ⇒ 回退 = 关开关）
- **状态**：开发与验证完成；**生产验证 / 真浏览器 E2E / 导出端点 / CI 基线重算 / 降级精确判定** 为外部阻塞或未覆盖项

---

## 1. 做了什么（一句话）

把「问答量 / 活跃用户 / 无答案 / 检索命中 / SQL 成功率 / 响应时间 / Token / 成本」
按**应用 / 版本 / 模型 / 期间**聚成一套**统一分母、统一去重键、统一失败分类**的运营
指标（零分母显示「无数据」而不是 0%），并把 CHAT-01 的用户反馈接进一条
**导入 → 归因 → 争议裁定 → 题目审批 → 版本对比 → 修复重放 → 关闭**的闭环
（重放不重复入题、未批准样本不进正式分母），全部以**默认脱敏**的只读运营视图
挂到运行看板 / 用量页 / 评测页。

## 2. 关键设计取舍

| 取舍 | 决定 | 理由 |
|---|---|---|
| 去重键 | **执行号 `execution_id`**（问答量按执行计，Token/成本按**每次真实调用**计） | 一次回答会触发多次模型调用 ⇒ 按调用行数算问答量会把一次回答算成 N 次；Token 合并即少计费 |
| 事实合并 | 三张来源表**各自读取后按执行号归并**（不 JOIN） | 执行号列类型不同（UUID ↔ 文本），直接 JOIN 会把「一次执行多次调用」放大成多行 ⇒ 问答量算重 |
| 零分母 | 比率 `value = null` + `state = NO_DATA` | 0 会被读成「成功率 0%」，是静默失真 |
| 失败分类 | 五类**互斥**、判定优先级固定（取消 → 无答案 → 拒绝 → 降级 → 已回答） | 「取消独立统计」是 C01 硬要求；互斥才可复算 |
| 降级 | **代理口径**（`semantic_release_id IS NULL`）并**明写会高估** | 仓库无逐执行降级标记列 ⇒ 与其编一个精确值，不如给代理口径 + 写接口需求给 A 线 |
| 反馈导入 | **幂等**：只取未导入的反馈 + `(sample_key, execution_id)` 唯一 | C09「重复导入不重复累计」；按 id 前 N 条取会让新反馈永远轮不到 |
| 重放 | **新案件 + 同一 `sample_key`**；原案件状态不变 | G5「不能把重复执行算新增题」；原案件保持 APPROVED ⇒ 仍在分母内；首个失败不被覆盖 |
| 正式分母 | **DISTINCT `sample_key`**（仅 APPROVED） | 重放与误批准都**不会**把分母 +1（唯一题数口径） |
| 正式重放前置 | **必须先批准**（否则 409） | C04「未审批时尝试正式回放」；未批的题不该进正式名册 |
| 权限 | 运营指标读面**登录即可但受限账号只看本人**；反馈闭环读写**全部 admin** | C06/C07；受限范围同时收敛**流水表与应用运行表**（只过滤消息表会越权看到他人执行） |
| 脱敏 | **服务端不下发**正文（明细根本没有正文字段） | 「默认脱敏」必须是服务端闭合，不是「前端不显示」 |
| 开关 | `ENABLE_OPS_METRICS` **默认关**，路由始终注册、关闭时 404 | 回退 = 关开关，**数据与审批历史保留**；不新增路由组开关（避免两态表形态分裂） |
| 迁移 | 取号 **0232**（`down_revision = "0229"`） | 任务书写 head=0231，但 **ONT-08(0230)/GOV-01(0231) 未合入主线**，实测 head=0229 ⇒ 取 0232 避免撞号 |
| 评分器 | **一字未改**（`p1_09_review.py` 不动） | A 线持有题目与评分逻辑；D 只做运营界面/权限/指标 |

## 3. 验证结论（详见 `verification.md`）

- 后端本包新增：**41 passed**（unit 19 + integration 22），退出码 0；
- 守卫回归：开关两态表 **28 passed**、治理路由鉴权 **95 passed**；
- 相邻能力回归（模型默认值 / 评分器重算 / 用量缺口）：**passed**；
- 前端：`npx tsc -b` exit 0、`npm run build` exit 0、
  `npm test` **335 files / 3283 tests passed** exit 0；
- 迁移：`alembic heads` = `0232 (head)`（**单一 head**）；`git diff --check` 干净。

## 4. 真实阻塞（如实登记，不代签）

| 阻塞 | 现状 | 责任人 | 复跑条件 |
|---|---|---|---|
| **生产环境验证** | 只有隔离环境证据，本包**不触碰生产** | 发布负责人 | 灰度窗口 + 开关开启审批 |
| **真浏览器 E2E** | 本环境无浏览器；前端证据为组件级渲染 + tsc + build + vitest；**spec 未写** | 前端负责人 | 补 `e2e/v15_ops_01.spec.ts` 后 `npm run test:e2e` |
| **导出端点（导出沿用同等权限，C06 的一半）** | **未实现**（配额紧张期不扩大攻击面） | 本包 / 主控 | 端点须复用 `OpsScope.forUser` + 补同权限用例 |
| **降级（DEGRADED）精确判定** | 代理口径（未绑定语义发布）**会高估** | **A 线**（接口需求见 `tasks.md` §4） | A 线在执行侧落显式降级标记后改判定并重跑 C02 / C05 |
| **模型默认值不被覆盖（C03 的一部分）** | 属模型配置面，本包未改模型创建路径 | A 线 | 引用 `test_v14_d04_model_defaults.py` |
| **迁移头改接** | `0232.down_revision = "0229"`；主线合入 0230 / 0231 后需改为 `"0231"`，否则两个 head | **主控** | 合入 0230 / 0231 后改接并跑 `alembic heads` |
| **CI 基线重算** | 本包新增 2 个后端测试文件 ⇒ CI 预期报 `CI_SURFACE_CHANGED`（exit 6）；**本包未改 `baseline.csv`** | INT-08 | 按 P0-06 流程重算分片与基线 |
| **G3 / G5 签署** | 本包只交运营侧证据（对账 / 分母 / 闭环样例）；题库回放与签署**不在本包** | A 线 + 主控 | 按总控 §5.2 汇总 |

## 5. 交接（按「复用 / 补测 / 实际修改 / 仍阻塞」）

**复用（零改动）**
- `backend/app/services/token_usage_service.py`（计量流水）—— 只读聚合；
- `backend/scripts/eval/p1_09_review.py`（P1-09 评分器）—— **A 线持有，本包未改**；
- `answer_feedback`（迁移 0227，CHAT-01）—— 只读导入；
- `ai_application_run` / `ai_application_version`（应用与版本维度的事实来源）；
- `session_message.execution_id` / `session_token_usage.execution_id`（去重键）；
- `backend/app/services/ops_health/`（OPS-02 服务健康）—— 不重复造探针；
- `frontend/src/pages/{OpsDashboardPage,UsagePage,RetrievalEvalPage}.tsx` —— **在原页面上扩展**；
- 仓库通用分页模板 `useTablePagination()`。

**补测（只加断言，不改实现）**
- `backend/app/tests/unit/test_feature_flags_two_state.py` —— 登记 `ENABLE_OPS_METRICS` 服务闸门两态；
- `backend/app/tests/integration/test_governance_write_route_auth.py` —— 登记
  6 条反馈写面（admin）+ 4 条反馈读面（admin）+ 3 条运营读面（登录即可）；
- `frontend/src/tests/UsagePage.test.tsx` —— 因用量页新增运营面板，补 API mock 并把
  「刷新」按钮查询由 `getByRole` 改为 `getAllByRole(...)[0]`（页面现在有**两个**刷新按钮：
  页面级 + 运营面板级；**断言意图未削弱**，仍点页面级按钮并断言 `listSessions` 被重新拉取）。

**实际修改（本包新增）**
- 后端：`services/ops_metrics/{vocabulary,facts,aggregate,service}.py`、
  `services/ops_feedback/{service,comparison}.py`、
  `domain/ops_metrics_schemas.py`、`domain/ops_feedback_models.py`、
  `api/v1/ops_metrics.py`、`api/v1/ops_feedback.py`、
  `alembic/versions/0232_ops_feedback_case.py`、`app/config.py`（开关）、
  `app/main.py` + `app/tests/_testapp.py`（路由装配）；
- 前端：`types/opsMetrics.ts`、`types/opsFeedback.ts`、`api/opsMetrics.ts`、
  `api/opsFeedback.ts`、`components/ops/OpsMetricsPanel.tsx`、
  `components/ops/OpsFeedbackPanel.tsx`、三个页面扩展、`i18n/{zh-CN,en-US}.ts`。

**仍阻塞**：见 §4。

## 6. 交付物清单

| 交付物 | 位置 |
|---|---|
| **指标字典** | `backend/app/services/ops_metrics/vocabulary.py`（SSOT）+ `GET /api/v1/ops-metrics/dictionary`（下发） |
| **权限矩阵** | `design.md` §8 + `test_governance_write_route_auth.py`（守卫钉死） |
| **反馈闭环样例** | 本目录 `verification.md` §5.3 / §5.4（重复导入、未批重放拒绝、重放不重复入题、首个失败保留） |
| **回退手册** | `rollback.md` |
| **验收矩阵** | `tasks.md` §2（C01–C09 逐行回填） |

## 7. 提交列表

| 提交 | 内容 |
|---|---|
| `01fff81d` | 运营指标聚合内核（口径字典 SSOT + 执行事实归并 + 零分母无数据） |
| `327e26b0` | 反馈闭环 + 运营端点（迁移 0232 / 开关默认关 / admin 门禁 / 守卫登记） |
| `d484aa2e` | 前端运营与反馈面板（看板 / 用量 / 评测页扩展） |
| （本提交） | 归档六件套 + 验证记录 |

> ⚠️ **未 push、未开 PR、未合并** —— 由主控统一处理。
