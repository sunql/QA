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

---

## 9. L1 六步（第 3 批增补版 · **与 C01–C09 分两栏**）

> **分栏纪律**：原包 **C01–C09**（§3，已通过）与本包 **L1 六步（L1.01–L1.06）**分别判定；
> 「原包通过」≠「实机联验通过」。本节结论**只到组件 / API 链路级**（真实 PG + 完整 API /
> RTL 组件），**真实部署、浏览器走查、D2 灰度身份与三端回执一律标「待验」**，不代签 G1–G5。
> 变更批次：第 3 批增补版（`L1 专项分工与改动顺序` + `L1 联合验收 · 应用发布、问答及撤权`）。

| 栏 | 范围 | 本轮判定 |
|---|---|---|
| **原包 C01–C09** | 草稿 / 规则引用闸 / 并发 / 回退 / 权限 | 见 §3，**未改动**原包用例与结论（本轮未删改原包用例） |
| **L1 六步（L1.01–L1.06）** | 应用发布 → 问答（含应用视图受权卡片）→ 撤权联合验收 | 见 §9.1（逐条）、§9.2（改动）、§9.3（待验） |

### 9.1 L1 六步逐条

| 编号 | 处置范围 | 本轮做了什么 / 证据 | 状态 |
|---|---|---|---|
| **L1.01** | A4 主责（现场重新解析已发布规则） | 新增 `backend/app/tests/integration/test_v152_app_01_l1_joint.py::test_l1_rule_published_parsed_on_site_and_carried_through_designer`：现场读 `GET /api/v1/business-rules/approved` 与 `GET /api/v1/business-rules/{code}` 互相自洽解析 `code@version` + 摘要，与 B2 稳定摘要 `d51192c9…d2ef` 对账；目录可选（`retired/expired/notYetEffective=false`）→ 预检 `valid=true` → 落草稿 → `designer/selections` 回填保留 `ruleCode/ruleVersion` → validate → publish → 已发布清单 `rules.items=[{code,version}]` → 运行成功。另 `test_l1_rule_hand_typed_unpublished_or_retired_version_is_rejected`：手填**仅 DRAFT** 版本 ⇒ 422 `RULE_NOT_PUBLISHED`（字段级 `rules.*`）；已发布版**退役**后 ⇒ 422 `RULE_RETIRED`。复用：§3.1 真实规则联调 / 草稿恢复 422 回归 / 过期规则拦截。**未做**：/admin/ai-applications 浏览器复制→保存→退出重开→试运行的实机走查与试运行号留痕。 | **API 链路级通过；实机待验** |
| **L1.02** | 规则命中 + 灰度/旧评测 | 新增 `test_l1_rule_boundary_row_real_hit_distinguishes_rule_versions`：用权威口径推导 D1–D7 事实，D2 边界行（承诺日 = 2026-12-14）在 v1 为 `DUE_TODAY`（命中 `due-today`），在 v2（去掉临界交期行）为 `NORMAL_OPEN`（命中 `normal-open`），结论 / 命中行 / 解释均不同；D1 逾期结论不变 ⇒ 证明**真实求值命中**而非配置差异。另 `test_l1_identity_matrix_replay_matches_d2_samples` 复跑 #326 身份矩阵：A=2 行 60 件、A+B=3 行 140 件、无权 403。复用：§3 C04（评测报告与新版本不匹配）、C05/C09（并发只成功一次）。**未做**：D2 灰度身份（甲/乙/丙）、双管理员同修订实机灰度、撤灰后新会话归稳定版、三端回执。 | **规则命中边界通过；灰事实机待验** |
| **L1.03** | A6 入口与切换（本轮未改入口调度） | 复用 `frontend/src/pages/__tests__/v152_app02_entry.test.tsx`（21 例，全绿）：R8 首页卡片 / 深链、R7 深链 `resolve → sessions → query`（不走通用 `sendMessage`/`sendMessageStream`、带版本摘要）、R9 历史恢复只读不新增运行、R6 换账号清缓存等。**本轮按 L1 接线精确改写一条旧断言**（见 §9.2）：seed RunRead 缺运行契约时不再断言「页面里没有『查看明细|下钻』字样」，而断言**无 `查看明细` 按钮** + 显式原因 `chat-analysis-target-unavailable` 含 `LEGACY_RUN_MISSING_CONTRACT`。**未做**：部署环境 /home → 刷新 /chat?appKey + 从智能问答选择同一应用 + 禁用默认数据源的浏览器与网络响应核对。 | **组件/页面级通过；实机待验** |
| **L1.04** | **A3 与 A6 串行接线**（本轮主收尾） | ① 新增应用视图受权卡片 `frontend/src/components/chat/AiAppAnswerCard.tsx`（只呈现：`answerCardFromApplicationRun` + `analysisTargetFromChatMessage` → 既有 `AnswerCard`；缺目标传 `drilldownUnavailableReason`，**不猜默认对象**），接入 `AiAppMessageList.tsx`（与通用 `MessageList` **分开**）。② 映射链路打通：`runReadMessage.ts::messagePatchFromRunRead` 补 `question` 并产出 `analysisTarget`；`analysisTarget.ts` 归一化补 `question`；`aiAppRuntime.ts::mapRunToAssistantFields` 透传 `applicationRun` / `analysisTarget`；`aiAppChatStore.ts` 新答 / 历史恢复 `runToMessages` / 模糊恢复 `recoverAmbiguousRun` 写 `sessionId`；`types/chat.ts` 补 `question`。③ 新增真实 RunRead 夹具 `frontend/src/tests/fixtures/aiAppRunRead.procurement.json`（60 件、D1/D6、runId/executionId、runContract `PO` / `PROCUREMENT_OVERDUE_LINES`、授权组织 A）。④ 新增 6 条组件/映射用例（`src/tests/aiAppChatStore.test.tsx` 的 `L1 应用模式受权卡片接线（真实 RunRead 输入）`）：`messagePatchFromRunRead` 到达受权卡片（数字逐字来自服务端：2 行 / 60 件 / rowKey D1,D6）；**新答路径**与**历史恢复路径**均带运行号 / 执行号 / 目标 / 会话号；应用视图渲染后**下钻 `drilldownChat` / 收藏 `createChatFavorite` / 报告 `createChatExport` 均带同一 `runId`**（+ objectCode/metricCode/question），**反馈 `submitAnswerFeedback` 带同一 `executionId` 与 `sessionId`**；缺运行契约 ⇒ 显式 `LEGACY_RUN_MISSING_CONTRACT`、无 `chat-analysis-panel`（不从文本猜数字）；无 RunRead 时不套空卡。**未做**：真实浏览器点击数字→筛甲→重置→A+B、真实收藏/报告落库、服务端 runId 篡改目标拒绝（A3 服务端鉴权）的实机验证。 | **组件/映射级通过；实机与篡改拒绝待验** |
| **L1.05** | D2 联验（统一路径 / 三端口径） | 新增 `test_l1_unified_path_trace_and_explicit_degradation`：`UNIFIED_SEMANTIC_QUERY_ENTRIES=ai_application` 开启时结果带 `unifiedQuery`（`source=UNIFIED_SEMANTIC_QUERY`、datasetKey、kind、queryHash、authorizedOrganizations、asOfDate）且契约**无** `UNIFIED_QUERY_NOT_BOUND`；关闭后回落直查且契约**显式**记 `UNIFIED_QUERY_NOT_BOUND`，两条路径 `overdueQty` 一致；`monkeypatch` 还原原值。另 `test_l1_identity_matrix_replay_matches_d2_samples` 钉住采购 A=60 / A+B=140 / 无权 403 口径。复用：`test_v15_int_04_apps.py::test_r1_unified_application_query_success_procurement_production_and_trace` 等既有统一查询/生产 73.33%/零分母证据（**本轮未复跑**）。**未做**：UI / REST / MCP 三端六份独立回执、延迟采购回包后切生产、零分母在新候选上的实测、关闭统一入口的界面级降级。 | **API 级通过；三端与延迟实机待验** |
| **L1.06** | D2 联验 + 权限回收 | 新增 `test_l1_unauthorized_identities_are_rejected`：无权身份 403 `APPLICATION_NOT_AUTHORIZED`；删角色授权行后同身份立即 403（撤权立即生效，不降级到通用问答）。复用：`v152_app02_entry.test.tsx` R9 撤权清空受限内容 + 返回通用问答；原包 C07 非管理员拒绝 / C08 关闭向导保留草稿与撤权不恢复。**未做**：登出重登恢复、撤 B / 撤应用授权后旧链接 / 引用 / 报告 / 复制无泄漏的实机验证、回退采购版本并复核生产、向 B4 交脱敏运行标识；`L1-trace.csv` / `L1-exceptions.md` 未生成。 | **撤权拒绝 API 级通过；实机待验** |

### 9.2 本轮 L1 改动与新增（与 C01–C09 分栏；不改原包结论）

| 类别 | 文件 | 说明 |
|---|---|---|
| 新增（前端） | `frontend/src/components/chat/AiAppAnswerCard.tsx`（45 行） | 应用模式受权卡片：只呈现服务端 RunRead；缺目标给 `drilldownUnavailableReason`，不猜默认对象 |
| 新增（测试夹具） | `frontend/src/tests/fixtures/aiAppRunRead.procurement.json` | 真实 RunRead 输入（采购 60 件 / D1,D6 / runContract / runId / executionId） |
| 新增（后端测试） | `backend/app/tests/integration/test_v152_app_01_l1_joint.py`（715 行，7 例） | L1 专项 API 链路用例（见 §9.1）。**新增测试文件 ⇒ 交 B5 重算 CI 分片 / `baseline.csv`** |
| 修改（前端生产） | `AiAppMessageList.tsx` / `aiAppRuntime.ts` / `aiAppChatStore.ts` / `analysisTarget.ts` / `runReadMessage.ts` / `types/chat.ts` | 应用视图接入受权卡片；新答 / 历史 / 模糊恢复写 `sessionId`；RunRead → `analysisTarget` 透传 `question`（不重算数字、不凭文本猜目标） |
| 修改（前端测试） | `frontend/src/tests/aiAppChatStore.test.tsx` | 新增 6 条 L1 用例（真实 RunRead → 受权卡片 / 新答 / 历史 / 下钻·收藏·报告·反馈同一运行关联 / 缺目标显式原因 / 无 RunRead 不套空卡） |
| 修改（旧断言） | `frontend/src/pages/__tests__/v152_app02_entry.test.tsx`（R7 用例） | **旧前提变更**：原断言 `queryByText(/查看明细\|下钻/)` 不存在；L1 接线后应用视图渲染受权卡片、缺契约时给显式原因。改为：`queryByRole("button", { name: "查看明细" })` 仍不存在 + `chat-analysis-target-unavailable` 存在且含 `LEGACY_RUN_MISSING_CONTRACT`（**未回退中文 / 未回退接线**） |

**本轮验证命令与结果**（worktree `…/.worktrees/v152-a4l1`，`feat/v152-a4-l1`，基线 HEAD `e7e4f8fc`）：

```bash
# 前端（tsc + 全量覆盖率）
cd frontend
npx tsc -b                                                # 退出码 0
npx vitest run --coverage > /tmp/a4l1_fe.log 2>&1; echo "EXIT=$?"   # EXIT=0
# 结果：Test Files 363 passed (363) / Tests 3643 passed (3643)
#       All files stmts 88.97 | branch 82.85 | functions 82.72 | lines 88.97
#       grep -c "^ *Errors " = 0
# 已知既有 flaky 单独重跑：ProcurementPendingDeliveryPage.test.tsx → 5 passed（未改该文件）
#
# 后端（专用库 qa_metadata_test_v152_a4l1 @5434；不碰 5433；同机串行）
cd backend
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_a4l1' \
.venv/bin/python -m pytest app/tests/integration/test_v152_app_01_l1_joint.py -q
# 结果：7 passed, 1 warning in 34.15s，退出码 0
```

**A4 主责的执行断点（如实登记，交 A3）**：`test_l1_rule_reference_is_stored_but_not_evaluated_by_execution_end`
证明已发布清单确实存了 `rules.items[{code,version}]`，但执行端（`ai_application_runtime.runQuery` /
`ai_application_result_adapter.buildRunContract`）**尚未消费**规则引用（结果与契约里无 `ruleCode` /
`ruleVersion`），运行结果仍来自数据集口径（`OVERDUE_OPEN_LINES`、`overdueQty=60`）。
⇒ 「发布后实际命中」在运行端**尚无法证明**；A3 接线执行端后本用例应改写为「运行结果含规则结论」。

### 9.3 L1 待验清单（责任人 / 复跑条件；不代签 G1–G5）

| 项 | 状态 | 责任人 | 复跑条件 |
|---|---|---|---|
| L1.01 浏览器复制应用 / 保存 / 退出重开 / 试运行与试运行号留痕 | **待验** | A4 + 发布负责人 | 部署隔离环境，开 `ENABLE_AI_APPLICATIONS` + `ENABLE_AI_APP_DESIGNER`，真实 PUBLISHED 规则 + 真实只读数据集；录屏 + 网络响应写 `L1-trace.csv` |
| L1.02 D2 灰度身份（甲/乙/丙）、双管理员同修订、旧批准失效、撤灰归稳定版 | **待验** | A4 + D2 | D2 提供用户 / 灰度身份 / 三端回执；同一候选（含 #320/#328 合入）+ B2 已发布规则；实机灰度后补 `L1-trace.csv` |
| L1.03 /home → /chat?appKey 刷新、从智能问答切同一应用、禁默认数据源 | **待验** | A6 + D2 | 部署环境 + 真实应用；核对 `resolve / sessions / query` 网络响应与版本摘要，无通用请求兜底、无重复会话 |
| L1.04 真实界面点击数字 / 筛甲 / 重置 / A+B、收藏与报告落库、篡改目标被拒（服务端 runId 鉴权） | **待验** | A3 + A6 + D2 | 部署环境 + 服务端 runId 鉴权可用 + 真实采购数据集；按 D1–D7 锚点验证 60/30/60/140；保存行键 / 规则 / 引用 / runId 证据 |
| L1.05 界面 / REST / MCP 三端六份回执、延迟采购回包切生产、零分母、关闭统一入口界面级降级 | **待验** | D2 + A5 / B4 | 部署环境 + 开 `UNIFIED_SEMANTIC_QUERY_ENTRIES` 含 `ai_application` + MCP 就绪 + 身份矩阵；逐端记录运行号与映射；**禁止伪造同一 runId** |
| L1.06 登出重登、撤 B / 撤应用授权后旧链接 / 引用 / 报告 / 复制无泄漏、回退版本、交 B4 脱敏标识 | **待验** | D2 + A4 + B4 | 部署环境 + 可撤权身份矩阵；回退采购版本后复核生产；向 B4 递交一份获准运行脱敏标识；补 `L1-exceptions.md` |
| A3 恢复（中断生成报告 worker 后按原幂等键恢复，半成品不可见） | **待验** | A3 | 可销毁实例可中断 worker；无独立环境则标 **A3.C06 待验** |
| `L1-trace.csv` / `L1-exceptions.md` 与脱敏附件 | **未生成** | A4 汇总 + 消费包回填 | 实机证据齐备后生成；不得含令牌 / 连接串 / 个人信息 / 受限原文 |
| 新增测试文件交 B5 重算 CI 分片 / `baseline.csv` | **待交 B5** | A4 → B5 | `backend/app/tests/integration/test_v152_app_01_l1_joint.py`（新增 integration 文件，7 例）⇒ B5 统一重算（本包不改 `baseline.csv`） |
| G1–G5 签署 | **未代签** | 业务 / 安全 / 发布负责人 | — |
