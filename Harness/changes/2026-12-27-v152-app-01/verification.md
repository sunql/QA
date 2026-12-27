# APP-01 应用设计器带规则发布 · 验收证据（verification.md）

> **环境**：`backend/` + `frontend/`（worktree `.worktrees/baseline-13/.worktrees/v152-a4`，分支 `feat/v152-a4`）
> **基线**：`origin/main` = `e3729816`
> **测试库（专用）**：`postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_a4`（容器 `qa-pg-a1`）
> **Neo4j**：`bolt://localhost:7688`（容器 `qa-neo4j-test`）
> **迁移 head**：`0233`（唯一）⇒ **本包零迁移**
> **开关**：`ENABLE_AI_APPLICATIONS=true` + `ENABLE_AI_APP_DESIGNER=true`（**均默认关**；本包不新增开关）
> ⚠️ **未连接任何业务源 / 生产库**；**未部署**；**未代签 G1–G5**；**未 push**。

---

## 0. 迁移与副作用

| 项 | 值 |
|---|---|
| 本包迁移 | **无（零迁移）** —— 未新增 / 修改任何 ORM 表或列 |
| 迁移 head | `0233`（唯一，`alembic heads` ⇒ `0233 (head)`） |
| 写入面 | 仅既有 `ai_application_version`（DRAFT）+ 审计 outbox + `business_rule_set`（**仅经既有 REST 写面**，本包代码从不写规则表） |
| 外部副作用 | **零**（不催交 / 不发送 / 不写业务系统） |

---

## 1. 后端测试（本包 + 回归）

```bash
cd backend
export APP_ENV=test
export TEST_NEO4J_URI='bolt://localhost:7688'
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_a4'
.venv/bin/python -m pytest \
  app/tests/integration/test_v15_app_01_designer.py \
  app/tests/integration/test_v15_app_01_designer_publish.py \
  app/tests/unit/test_v15_app_01_designer_unit.py \
  app/tests/unit/test_v14_p108_manifest.py \
  app/tests/unit/test_v14_p106_contract.py \
  app/tests/unit/test_feature_flags_two_state.py \
  app/tests/unit/test_v15_int_04_contract.py \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/integration/test_v152_rule_01_ai_review.py \
  app/tests/integration/test_v14_p108_management.py \
  app/tests/integration/test_v14_p108_runtime.py \
  app/tests/integration/test_v14_p108_procurement_migration.py \
  -q -p no:randomly
```

| 轮次 | 退出码 | 通过数 | 失败 |
|---|---|---|---|
| **最终轮（本包 + 回归，一次跑完，12 个文件）** | **0** | **264** | 0 |
| 本包单独（3 个文件） | 0 | 56 | 0 |
| 改前基线（同命令，改动前） | 0 | 251 | 0 |

### 1.1 逐文件用例数

| 文件 | 本包前 | 本包后 | 新增用例 |
|---|---|---|---|
| `app/tests/integration/test_v15_app_01_designer.py` | 13 | **16** | +3（真实规则联调 / 无规则路径先验 / 草稿恢复不 422＝本批退出条件） |
| `app/tests/integration/test_v15_app_01_designer_publish.py` | 6 | **10** | +4（退役阻止发布 / 过期标记并拦下 / 运行面不可用 / T05 走查） |
| `app/tests/unit/test_v15_app_01_designer_unit.py` | 24 | **30** | +6（判定闸纯函数 4 + 目录↔发布一致性 + UTC 基准日） |
| **合计** | **43** | **56** | **+13** |
| `app/tests/integration/_v15_app01_support.py` | 夹具 | 夹具 | +2 个共享助手（**非测试文件** ⇒ 不被收集） |

> ⚠️ **新增测试文件 = 0** ⇒ **CI 分片 / `baseline.csv` 不受影响**（**不需交 B5 重算**）。

### 1.2 回归面（未受影响的部分）

| 文件 | 覆盖 |
|---|---|
| `test_v14_p108_manifest.py` | 清单校验器（P1-08）—— 规则分区收紧 + `_validateRules` 抽出到判定闸模块后仍全绿 |
| `test_v14_p106_contract.py` | 清单契约 |
| `test_feature_flags_two_state.py` | 两态开关表（集合相等守卫）—— 本包**未新增开关** |
| `test_v15_int_04_contract.py` | INT-04 契约 |
| `test_governance_write_route_auth.py` | 路由门禁（**设计器路由集合相等**守卫）—— 本包**未新增路由** |
| `test_v152_rule_01_ai_review.py` | **B2 RULE-01**（候选 → 审阅 → 审批 → 发布 → 下线 → 回退）—— 本包**未改动**规则侧 |
| `test_v14_p108_management.py` / `_runtime.py` / `_procurement_migration.py` | P1-08 管理 / 运行面 / 采购迁移回归 |

---

## 2. 前端测试

```bash
cd frontend
./node_modules/.bin/tsc -b                 # 退出码 0
npm run build                              # 退出码 0（tsc -b && vite build）
./node_modules/.bin/vitest run --coverage   # 退出码 0
```

| 项 | 结果 |
|---|---|
| `tsc -b` | 退出码 **0** |
| `npm run build` | 退出码 **0** |
| `vitest run --coverage` | 退出码 **0**；**363 个文件 / 3637 个用例全绿** |
| 覆盖率摘要 | `All files` 行 **functions 82.67%**（≥ 80% ✅）；**摘要无 `Errors` 行**（`grep -c "Errors "` = 0） |
| 本包前端用例 | `aiAppLabels.test.ts` +2 个 `it`；`AiAppDesignerWizardSteps.test.tsx` +1 个 `it`（退役 / 过期规则不可选） |
| 已知既有 flaky | `ProcurementPendingDeliveryPage.test.tsx` —— 本轮全量**未复现**失败（全量 3637 全绿） |

> ⚠️ **未新增 `api/*.ts` 导出函数** ⇒ 页面测试 mock 整个 API 模块导致该模块覆盖率归 0 的风险**未引入**。
> ⚠️ **未新增硬编码分页列表**。

---

## 3. 验收矩阵（任务书 §4，C01–C09）

处置标签沿用任务书：**复** = 引用既有实现与有效证据；**联** = 真实路径联调。

| 编号 | 处置 | 输入与操作 | 必须断言 | 结论 | 证据（测试节点） |
|---|---|---|---|---|---|
| **C01** | 复 | 中途退出再进入、复制已发布版 | 步骤恢复，复制不覆盖原应用 | ✅ 通过（**复用既有证据**） | `test_v15_app_01_designer.py::test_c01_draft_resume_restores_step_and_copy_keeps_original`（本轮**复跑**仍绿） |
| **C02** | 联 | 选择后资源退役，再点下一步 | 定位失效项，不回退到默认全量资源 | ✅ 通过 | 既有 `test_c02_retired_resource_is_located_not_silently_dropped`；**本包新增**同口径的**规则**失格定位：`test_delta_retired_rule_blocks_publish_of_validated_draft`（预检 422 + 字段级 `rules.*`，**不静默降级成无规则**） |
| **C03** | 复 | 粘贴任意地址、SQL 或未批准工具配置 | 后端拒绝越界配置，凭据不入清单 | ✅ 通过（**复用**） | `test_c03_out_of_scope_configuration_is_rejected`（4 类越界字段 422 + 写工具拒绝 + 凭据 / SQL 扫描）；本包**未放松**任何闸 |
| **C04** | 联 | 完成评测后修改一个资源版本 | 原评测不能直接批准新版本 | ✅ 通过（**复用 + 本包同口径扩展**） | 既有 `test_c04_eval_report_does_not_approve_changed_resource_version`（`EVAL_REPORT_CANDIDATE_MISMATCH`）；**本包新增**：规则版本变更 ⇒ 引用判定变化（退役 / 过期）⇒ `RULE_RETIRED` / `RULE_EXPIRED` |
| **C05** | 复 | 双管理员同修订并发发布 | 只成功一次，冲突方收到刷新提示 | ✅ 通过（**复用**） | `test_c05_concurrent_publish_only_one_succeeds`（[200, 409] + `REVISION_CONFLICT` + 审计 1 条） |
| **C06** | 联 | 用现有资源配置第三个隔离只读样例 | 无需新增核心分支，能试运行、停用和恢复 | ✅ 通过（**复用 + 本包增量**） | 既有 `test_c06_third_isolated_readonly_sample_runs_disables_restores` 与 `test_c06_production_sample_without_rules_is_readonly`；**本包新增** `test_delta_t05_walkthrough_new_app_with_rule_then_rule_retired`（走完整条链路：新建 → 负责人与范围 → 暂缺模型点下一步 → 补齐 + 选规则 → 发布 → 试运行 → 停用规则重试） |
| **C07** | 复 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | ✅ 通过（**复用 + 本包加测**） | 既有 `test_c07_designer_rejects_non_admin`（三端点 403 + 零写入）；**本包新增**：收紧后的路径上非管理员目录 / 发布均 **403**（且不产生 PUBLISHED 版本） |
| **C08** | 复 | 关闭向导入口，保留原管理页和已存草稿 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | ✅ 通过（**复用**） | `test_c08_disabling_designer_keeps_management_page_and_drafts`（关 ⇒ 设计器 404 / 管理页 200 / 草稿仍在） |
| **C09** | 复 | 两名维护者基于同一修订号发布不同配置 | 只允许一次生效，冲突方可重载且无重复发布记录 | ✅ 通过（**复用**） | `test_c09_same_revision_two_maintainers_only_one_takes_effect` |

### 3.1 本包**新增**验收（Δ · 带规则发布）

| 用例 | 断言 | 证据 |
|---|---|---|
| 真实已发布规则集联调 | 目录出现该规则（含 `status=PUBLISHED` / `retired=false` / `expired=false`）；预检 200 且 `validation.valid=true`；清单 `rules.items=[{code, version}]`；落草稿后版本行里同样带引用；**摘要 = B2 稳定版号 `d51192c9…d2ef`** | `test_v15_app_01_designer.py::test_delta_real_published_rule_is_listed_and_saved_into_manifest` |
| 无规则路径先验 | 不引用规则 ⇒ 预检 200 / `valid=true`；`rules.items=[]` 且 `emptyReason` 非空 | `test_v15_app_01_designer.py::test_delta_no_rule_path_still_publishes` |
| 草稿恢复（**本批退出条件**） | 读取响应是**信封** `{appKey, versionNo, selections}`；只回传 `selections` ⇒ 预检 200、重新保存 201（幂等同 `versionNo`）；**整个信封原样回传 ⇒ 422**（`extra=forbid` 未放松）；负责人 / 组织范围不因恢复而丢失 | `test_v15_app_01_designer.py::test_delta_resumed_draft_neither_422s_next_step_nor_loses_owner_scope` |
| 退役规则阻止发布 | 规则下线 ⇒ 发布 **422**（`RULE_RETIRED`）+ PUBLISHED 版本数 0；预检 **422** 且字段级定位 `rules.*`；目录项 `retired=true`；非管理员 **403** | `test_v15_app_01_designer_publish.py::test_delta_retired_rule_blocks_publish_of_validated_draft` |
| 过期规则被标记并拦下 | 目录项 `expired=true`；预检 **422**（`RULE_EXPIRED`） | `test_v15_app_01_designer_publish.py::test_delta_expired_rule_is_flagged_and_blocked` |
| 退役规则 ⇒ 运行面不可用 | 已发布应用 `GET /{appKey}/resolve` ⇒ **409** `VERSION_RESOURCES_UNAVAILABLE`（`errors` 含 `RULE_RETIRED`） | `test_v15_app_01_designer_publish.py::test_delta_retired_rule_makes_published_app_unavailable_at_runtime` |
| T05 走查（API 链路级） | 暂缺模型点下一步 ⇒ **不炸**（`INCOMPLETE` 待维护项，非硬错误）；补齐 + 选规则 ⇒ 校验通过 ⇒ 发布 ⇒ resolve 200；停用规则后重试保存 ⇒ **422** `RULE_RETIRED`；运行面 ⇒ 409 | `test_v15_app_01_designer_publish.py::test_delta_t05_walkthrough_new_app_with_rule_then_rule_retired` |

### 3.2 判定闸单测（纯函数）

| 用例 | 断言 |
|---|---|
| 已发布且在有效期内 | 可引用（返回 `None`） |
| 退役 / 未发布 | `RULE_RETIRED` / `RULE_NOT_PUBLISHED`（**原因码可区分**） |
| 有效期左闭右开 | 终点当天 = **已过期**；终点在今天之后 = 有效；尚未到生效日 = `RULE_NOT_EFFECTIVE` |
| 目录标记 | `retired` / `expired` / `notYetEffective` 与 `effectiveFrom` / `effectiveTo`；退役**不叠加**有效期标记 |
| **目录标记与发布判定永远一致** | 每种情形下「界面可选 ⇔ 服务端放行」**同时成立**（防「界面允许选、发布却拦下」） |
| **判定基准日取 UTC** | `today() == datetime.now(UTC).date()`（不取本地日期） |

---

## 4. 界面规范核对（《界面可用性与可理解性规范》）

| 条款 | 落点 | 证据 |
|---|---|---|
| §1.1 枚举 / 状态码中文 | 规则下拉项显示「已发布 / 已退役 / 已过期 / 尚未生效 / 不可选」；**不再出现裸英文枚举** | `AiAppDesignerWizardSteps.test.tsx`（断言 `已退役` / `已过期` / `不可选` 出现在选项文本里） |
| §1.2 标识符旁注中文解释 | 选项文本 = `原键@版本 · 中文名（中文状态）`；`title` 保留后端原始标签 | 同上（`findByTitle("RULE_OLD@v2")` 命中原键） |
| §1.3 页面顶部说明 / 动作一句话 | 沿用 #317 既有文案，**本包未新增页面** | — |
| §1.4 输入项标注归属模块 | 规则选择项仍在 `AiAppFieldGuide module="auth"` 内 | `AiAppDesignerStepFields.tsx`（未改归属） |
| **前端禁用覆盖后端拒绝前提** | 退役 / 过期 / 尚未生效的规则**在下拉里禁用**（`ant-select-item-option-disabled`）⇒ 不许填完才炸；后端仍独立拒绝（**纵深防御**） | `AiAppDesignerWizardSteps.test.tsx::角色步：退役 / 过期规则不可选` |
| 错误中文 + 可操作 | 新增 3 个原因码的中文解释（`reasonLabels`）+ 3 个可操作错误提示（`errorHints`）+ 后端 `_FIX_ENTRIES` 修复入口 | `aiAppLabels.test.ts` + `ai_application_issues.py` |
| **界面文案变更不证明底层已贯通** | 界面改动**只**做「预禁用」；贯通由 §3.1 的 API 链路用例独立证明（目录 → 预检 → 落草稿 → 发布 → 运行面） | §3.1 全部为 **integration** 用例（真实 PG + 完整 API 链路） |

---

## 5. 安全评审与代码评审处置

| 来源 | 级别 | 问题 | 处置 |
|---|---|---|---|
| 安全评审 | MEDIUM | 判定基准日混用**本地时区**（`date.today()`）与 **UTC**（目录侧）⇒ 跨日窗口目录与发布各说各话 | ✅ **已修**：统一 `rule_guard.today()` = `datetime.now(UTC).date()`，目录侧不再单独传 `at`；新增单测 `test_判定基准日取_UTC_而不是本地日期` + `test_目录标记与发布判定永远一致` |
| 安全评审 | MEDIUM | 收紧 `ARCHIVED` ⇒ **已发布**应用在运行面也不可用（连带影响未在设计里登记） | ✅ **已登记**（`design.md` §2.4 + `rule-publish.md` §5）+ **已加回归用例**（`test_delta_retired_rule_makes_published_app_unavailable_at_runtime`）。判定：与既有「工具停用 ⇒ 409 `VERSION_RESOURCES_UNAVAILABLE`」同档 ⇒ 一致且更安全（撤权立即生效，回退不恢复，符合 T08）；生产爆炸半径 ≈ 0（`rules` 分区新增于 #300 且开关默认关）⇒ 由发布负责人知情后随批次启用 |
| 安全评审 | LOW | 新用例未断言权限边界 | ✅ **已加**：退役场景补非管理员目录 / 发布 **403** 断言 |
| 安全评审 | LOW | 判定闸对形状不符的行静默放行（`getattr` 默认值） | ✅ **已改**：直接读属性 ⇒ 形状不符抛 `AttributeError`（fail loud） |
| 安全评审 | LOW | 原因码字符串在两处重复 | ✅ **已改**：`ai_application_issues.py` 改用 `REASON_*` 常量 |
| 安全评审 | LOW | `frontend/tsconfig.node.tsbuildinfo` 是构建产物却进了 diff | ✅ **提交前已还原**（不入本次提交） |
| 安全评审 | CRITICAL / HIGH | — | **无** |
| 代码评审 | — | 见 `summary.md` §「评审处置」 | — |

---

## 6. 跨包联验与下游回执

| 接收方 | 交付物 | 本包发出的内容 | 回执状态 |
|---|---|---|---|
| **A1** | `designer-resume.json` + `rule-publish.md` §6 | 规则引用契约、拒绝样例、稳定版号对账键（`ruleCode@ruleVersion` + 摘要）、**边界说明**（本包只引用与发布，**不执行**决策表） | ⏳ **待收** |
| **B2** | `designer-resume.json` + `rule-publish.md` §6 | 已消费 `v152-rule01/1.0` 与稳定版号；请回执目标环境 `GET /api/v1/business-rules/approved` 可见 `PROCUREMENT_LINE_JUDGEMENT@1 / PUBLISHED` | ⏳ **待收** |
| **D1** | `designer-resume.json` + `rule-publish.md` §6 | 权限未放宽（仍 admin-only 双门禁）；新增字段只读派生；请在权限矩阵补一行「**规则退役后已发布应用的运行面可用性**（409）」 | ⏳ **待收** |

> 协作方暂未就绪 ⇒ 本包已完成**独立验证**（§1–§4），不因等待回执而降低验收标准。

---

## 7. 未覆盖 / 待验（**不代签**）

| 项 | 状态 | 责任人 / 复跑条件 |
|---|---|---|
| **浏览器真机走查**（T05：菜单进入 / 直接链接 / 刷新 / 窄屏 / 键盘操作 / 录屏） | **未做** —— 本包不部署、不触碰生产 | 部署后的隔离环境 + 真实只读数据集 + 真实已发布规则；API 链路级走查已用 `test_delta_t05_walkthrough_...` 替代（命令 / 摘要 / 退出码见 §1） |
| 生产部署与冒烟 | **未做** | 发版批次；需同时打开 `ENABLE_AI_APPLICATIONS` + `ENABLE_AI_APP_DESIGNER` |
| 生产历史应用核对（有无引用 ARCHIVED 规则的应用） | **未做**（需生产只读查询） | 发布负责人提供目标库只读核对窗口；见 `rule-publish.md` §5 |
| 应用运行面**执行**决策表 | **不在本包** | `business_rule_registry` 尚未被 `ai_application_runtime` 消费 ⇒ 执行链归 B2 |
| G1–G5 签署 | **未代签** | 业务 / 安全 / 发布负责人 |
| CI 基线重算 | **不需要** | 本包**未新增测试文件** ⇒ 分片与 `baseline.csv` 不变 |
| 端到端 E2E（Playwright） | **未写** | 任务书建议的 `e2e/v15_app_01.spec.ts` 仍缺；本包以 integration + 组件级用例覆盖 |
| A1 / B2 / D1 接收回执 | **待收** | 见 §6 |

---

## 8. 复跑命令（一条龙）

```bash
# 后端（专用库；**绝不碰 5433 的 qa_metadata 生产库**）
docker exec qa-pg-a1 sh -c 'psql -U "$POSTGRES_USER" -d postgres \
  -c "DROP DATABASE IF EXISTS qa_metadata_test_v152_a4;" \
  -c "CREATE DATABASE qa_metadata_test_v152_a4 OWNER qa_user;"'
cd <worktree>/backend
APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_a4' \
.venv/bin/python -m pytest \
  app/tests/integration/test_v15_app_01_designer.py \
  app/tests/integration/test_v15_app_01_designer_publish.py \
  app/tests/unit/test_v15_app_01_designer_unit.py \
  app/tests/unit/test_v14_p108_manifest.py app/tests/unit/test_v14_p106_contract.py \
  app/tests/unit/test_feature_flags_two_state.py app/tests/unit/test_v15_int_04_contract.py \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/integration/test_v152_rule_01_ai_review.py \
  app/tests/integration/test_v14_p108_management.py \
  app/tests/integration/test_v14_p108_runtime.py \
  app/tests/integration/test_v14_p108_procurement_migration.py -q -p no:randomly

# 前端
cd <worktree>/frontend
./node_modules/.bin/tsc -b && npm run build
./node_modules/.bin/vitest run --coverage > /tmp/cov.log 2>&1; echo "EXIT=$?"   # 看退出码
grep -E "^All files" /tmp/cov.log                                            # functions ≥ 80%
grep -c "Errors " /tmp/cov.log                                               # 期望 0
```
