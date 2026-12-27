# 规则发布与引用 · 交接说明（rule-publish.md）

**交接方**：A4 · APP-01 应用设计器带规则发布（V1.5.2 第 3 批）
**接收方**：A1（INT-04 双应用真实数据）、B2（RULE-01 决策表）、D1（INT-07 权限与撤权）
**协议版本**：`v152-app01/1.0`（上游规则协议 `v152-rule01/1.0`）
**基线**：`origin/main` = `e3729816` · 迁移 head `0233` · **零迁移**

---

## 1. 一句话

应用设计器现在可以**引用一张当前已发布的 RULE-01 决策表并发布**；
规则**退役 / 过期 / 尚未生效**时，设计器**先禁用**（界面给中文说明），
服务端**再拒绝**（字段级原因码）⇒ **旧草稿与旧审批不得直接发布**。

## 2. 稳定版号（直接消费 B2，不重做）

| 项 | 值 |
|---|---|
| 规则编码 | `PROCUREMENT_LINE_JUDGEMENT` |
| 版本 | `1` |
| 定义摘要 | `d51192c962ff0bf04548f29f9983c2a2caf6fb35cdee786eb5d635261cedd2ef` |
| 名称 | 采购订单行判定（逾期 / 临界交期 / 收齐 / 缺日期） |
| 领域 | `procurement` |
| 可引用状态 | **`PUBLISHED`**（且在有效期内） |
| 来源 | B2 交接件 `Harness/changes/2026-12-27-v152-rule-01/deliverables/a4-stable-version.json` |

> 本包在集成测试里用**生产定义模板**（`app/services/business_rule/procurement_rules.py`
> 的 `PROCUREMENT_RULE_TEMPLATE`，= B2 的 `samples.validRuleDefinition`）经**真实 REST 链路**
> 发布，断言摘要等于上表 ⇒ 跨包版本对账已自动钉住。

## 3. 引用契约

### 3.1 选择键（前端 → 后端）

```jsonc
{
  "ruleCode": "PROCUREMENT_LINE_JUDGEMENT",   // 决策表编码
  "ruleVersion": 1                            // 版本号（≥1）
}
```

其余字段见 `designer-resume.json` → `designer.selectionsContract.allowedSelectionKeys`。
⚠️ `extra="forbid"`：**多一个键就是 422**（含恢复草稿时的响应信封键）。

### 3.2 清单分区（服务端推导，形状不变）

```jsonc
"rules": {
  "items": [{ "code": "PROCUREMENT_LINE_JUDGEMENT", "version": 1 }],
  "emptyReason": null            // 空集时必填（空集不代表全量）
}
```

### 3.3 可引用判定（唯一一处：`app/services/ai_application_rule_guard.py`）

| 序 | 条件 | 原因码 | 界面表现 |
|---|---|---|---|
| 1 | `status = ARCHIVED` | `RULE_RETIRED` | 下拉项**禁用**，标「已退役 · 不可选」 |
| 2 | `status ∈ {DRAFT, APPROVED}` | `RULE_NOT_PUBLISHED` | 不出现在目录 |
| 3 | `effective_to ≤ 今天` | `RULE_EXPIRED` | 下拉项**禁用**，标「已过期 · 不可选」 |
| 4 | `effective_from > 今天` | `RULE_NOT_EFFECTIVE` | 下拉项**禁用**，标「尚未生效 · 不可选」 |
| — | 以上都不命中 | — | 可选，标「已发布」 |

- **有效期左闭右开** `[effective_from, effective_to)`，空边界 = 长期有效；
- **基准日取 UTC**（`datetime.now(UTC).date()`）⇒ 目录与发布**同一把尺**；
- 与 B 线运行时解析（`business_rule_registry.resolve`）**逐条对齐**。

## 4. 拒绝样例（下游可直接复现）

| 场景 | 请求 | 预期 | 证据用例 |
|---|---|---|---|
| 规则退役后发布已校验草稿 | `POST /{appKey}/versions/{n}/publish` | **422**，`errors` 含 `reason=RULE_RETIRED`，PUBLISHED 版本数 = 0 | `test_v15_app_01_designer_publish.py::test_delta_retired_rule_blocks_publish_of_validated_draft` |
| 规则退役后的预检 | `POST /designer/preview` | **422**，字段级定位 `rules.*`，**不静默降级成无规则** | 同上 |
| 规则退役后的运行面 | `GET /{appKey}/resolve` | **409** `VERSION_RESOURCES_UNAVAILABLE`，`errors` 含 `RULE_RETIRED` | `test_v15_app_01_designer_publish.py::test_delta_retired_rule_makes_published_app_unavailable_at_runtime` |
| 规则已过期 | `POST /designer/preview` | **422**，原因码 `RULE_EXPIRED`；目录项 `expired=true` | `test_v15_app_01_designer_publish.py::test_delta_expired_rule_is_flagged_and_blocked` |
| 非管理员 | 目录 / 预检 / 保存 / 发布 | **403**（零写入） | `test_c07_designer_rejects_non_admin` + 本包新增断言 |
| 恢复草稿时回传整个信封 | `POST /designer/drafts`（`selections` = 整个信封） | **422**（`extra=forbid` 未放松） | `test_v15_app_01_designer.py::test_delta_resumed_draft_neither_422s_next_step_nor_loses_owner_scope` |

## 5. 行为变更登记（发布负责人须知）

| 变更 | 影响 | 处置 |
|---|---|---|
| 规则**退役 / 过期**不再能进入应用清单 | 引用了这类规则的历史草稿 / 已发布应用会被拦 | **有意为之**：与「工具停用 ⇒ 应用资源不可用」同档（409 `VERSION_RESOURCES_UNAVAILABLE`）⇒ 撤权立即生效，回退不恢复（符合 T08） |
| 生产爆炸半径 | ≈ 0 | `rules` 分区是 APP-01（#300）新增且 `ENABLE_AI_APP_DESIGNER` **默认关** ⇒ 生产暂无引用规则的应用；**启用前**建议核对目标库有无此类历史应用 |
| 判定基准日 | UTC | 与目录同源；不做本地时区兜底（避免跨日窗口两处各说各话） |

## 6. 给各接收方的具体动作

### A1（INT-04 双应用真实数据）
- 用**同一业务样本**（采购 D1–D7，基准日 2026-12-14，单位件）核对：
  规则集 `PROCUREMENT_LINE_JUDGEMENT@1` 的结论（`OVERDUE` / `DUE_TODAY` / `SETTLED` /
  `MISSING_DATE` / `CLOSED_EXCLUDED` / `NORMAL_OPEN`）与 A1 的真实回答字段**同源同版**；
- 关联键：`ruleCode@ruleVersion` + 规则摘要 `d51192c9…d2ef`；
- 当前边界：A4 只负责**引用与发布**，**不执行**决策表（`business_rule_registry` 尚未被
  `ai_application_runtime` 消费）⇒ 执行链仍归 B2。

### B2（RULE-01 决策表）
- 本包**消费**你的 `v152-rule01/1.0` 协议与稳定版号，**未改动**任何规则侧契约；
- 你的交接件里「运行时要求当前 PUBLISHED」的口径，本包已落到**代码与界面**两侧；
- 请回执：稳定版号在目标环境 `GET /api/v1/business-rules/approved` 可见
  （`code=PROCUREMENT_LINE_JUDGEMENT`、`version=1`、`status=PUBLISHED`）。

### D1（INT-07 权限与撤权）
- 设计器四端点仍是 **admin-only**（`requireAdminUser` + `requireAdmin` + 服务层
  `requireApplicationAdmin`）⇒ 本包**未放宽**任何权限；
- 新增字段（`effectiveFrom` / `effectiveTo` / `retired` / `expired` / `notYetEffective`）
  **只读派生**自本来就返回的规则行，不含规则定义正文、不含凭据；
- 请在权限矩阵补一行：**规则退役后，已发布应用的运行面可用性**（409 `VERSION_RESOURCES_UNAVAILABLE`）。

## 7. 复跑条件

```bash
cd <worktree>/backend
docker exec qa-pg-a1 sh -c 'psql -U "$POSTGRES_USER" -d postgres \
  -c "DROP DATABASE IF EXISTS qa_metadata_test_v152_a4;" \
  -c "CREATE DATABASE qa_metadata_test_v152_a4 OWNER qa_user;"'
APP_ENV=test \
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_a4' \
.venv/bin/python -m pytest \
  app/tests/integration/test_v15_app_01_designer.py \
  app/tests/integration/test_v15_app_01_designer_publish.py \
  app/tests/unit/test_v15_app_01_designer_unit.py -q -p no:randomly
```

前端：

```bash
cd <worktree>/frontend
./node_modules/.bin/vitest run --coverage   # 看退出码；functions ≥ 80%
```

## 8. 待验（本包**未**做，不代签）

| 项 | 原因 | 复跑条件 |
|---|---|---|
| 浏览器真机走查（T05） | 无部署环境（本包不触碰生产） | 部署后的隔离环境 + 真实只读数据集 + 真实已发布规则 |
| 生产启用 | 开关默认关 | 发布负责人签字后随批次打开 `ENABLE_AI_APPLICATIONS` + `ENABLE_AI_APP_DESIGNER` |
| 应用运行面**执行**决策表 | 本包只做引用与发布；执行链归 B2 | B2 交出执行契约后另立包 |
| G1–G5 签署 | 超出本包权限 | 业务 / 安全 / 发布负责人 |
| 生产历史应用核对（有无引用 ARCHIVED 规则的应用） | 需生产只读查询 | 生产负责人提供目标库只读核对窗口 |
