# APP-01 应用设计器带规则发布 · 设计（design.md）

## 1. 一句话

把 **RULE-01 已发布决策表**接进应用配置并能发布：**引用闸收紧到「当前已发布 + 在有效期内」**，
界面**先禁用**不可选规则并给中文说明，**后端再拒绝**（纵深防御）。

## 2. 判定闸：唯一一处、两处复用

```
                    ┌──────────────────────────────────────────┐
                    │ app/services/ai_application_rule_guard.py │
                    │  ruleReferenceProblem(row, at)            │
                    │  ruleValidityState(row, at)              │
                    │  ruleCatalogFlags(row, at)               │
                    └───────────┬──────────────────┬───────────┘
                                │                  │
              ┌─────────────────▼───┐   ┌──────────▼─────────────────────┐
              │ 设计器推导（预检）    │   │ 发布前清单校验                │
              │ ai_application_      │   │ ai_application_manifest.py     │
              │ designer_build.py    │   │  ::_validateRules             │
              │ （向导「下一步」）    │   │ （publish / gray / rollback）  │
              └─────────────────────┘   └────────────────────────────────┘
```

⚠️ **为什么必须同一处**：预检放行、发布拦下 ⇒ 用户填完才炸（违反《界面可用性与可理解性规范》）。
两处若各写一份，迟早漂移；`ruleReferenceProblem` 是纯函数 ⇒ 可单测（不触库）。

### 2.1 判定顺序（先状态，后有效期）

| 序 | 条件 | 原因码 | 中文含义 |
|---|---|---|---|
| 1 | `status = ARCHIVED` | `RULE_RETIRED` | 已退役（归档）⇒ 旧草稿 / 旧审批**不得**直接发布 |
| 2 | `status ∉ {PUBLISHED, ARCHIVED}`（DRAFT / APPROVED） | `RULE_NOT_PUBLISHED` | 尚未发布 |
| 3 | `effective_to ≤ 今天` | `RULE_EXPIRED` | 已过有效期 |
| 4 | `effective_from > 今天` | `RULE_NOT_EFFECTIVE` | 尚未生效 |
| — | 以上都不命中 | — | 可引用 |

### 2.2 有效期口径

**左闭右开** `[effective_from, effective_to)`，**空边界 = 长期有效**；
与 `app/services/business_rule/rule_registry.py::BusinessRuleRegistry.resolve`
的运行时解析**逐条对齐**（同一天、同一比较符、同一空边界语义）。

> ⚠️ 判定用的是**当天（今天）**，不是应用的业务基准日（`query.defaultAsOfDate`）。
> 理由：规则版本是**发布态资源**（应用现在发布、现在运行）⇒ 引用必须落在**当前有效**的版本上；
> 业务时点是另一条轴（采购口径的 2026-12-14）。两轴混用会让「明天才生效的规则」被今天的应用引用。

### 2.3 基准日：**UTC 一把尺**（安全评审 M1 已修）

判定基准日统一取 **`datetime.now(UTC).date()`**（`rule_guard.today()`）：

- ⚠️ **不能**用 `date.today()`（本地时区）：本地与 UTC 相差 8 小时（东八区）时，
  跨日窗口会出现「目录说没过期、发布说已过期」⇒ 正是本模块要消灭的「预检放行、发布拦下」；
- 目录侧与发布侧都走**同一个** `today()` ⇒ 单测 `test_目录标记与发布判定永远一致` 钉住该不变式。

### 2.4 收紧的**连带影响**：退役规则 ⇒ 已发布应用在运行面也不可用

`validateManifest` 不只在发布时调用，也在**运行面**调用
（`ai_application_resolution.py::_assertResourcesAvailable`）
⇒ 规则退役后，引用它的**已发布**应用会返回 409 `VERSION_RESOURCES_UNAVAILABLE`。

| 判断 | 结论 |
|---|---|
| 是否与既有约定一致 | **一致**：工具被停用（`TOOL_DISABLED`）时同一路径已返回 409 `VERSION_RESOURCES_UNAVAILABLE`（见既有 `test_v14_p108_runtime.py`） |
| 是否违反「空集 ≠ 全量 / 不把未知状态当作成功」 | **不违反**：退役规则若被静默忽略 ⇒ 应用按「无规则」继续运行 ⇒ 结论失真 |
| 与 T08「退回旧版本不恢复已撤权限」 | **一致**：撤权立即生效，回退不恢复 |
| 生产爆炸半径 | ≈ 0：规则引用分区（`rules`）是 APP-01（#300）新增且设计器默认关 ⇒ 生产暂无引用规则的应用 |

⇒ **保留该行为**，但**显式记录**（本文 + `summary.md` 的行为变更登记 + 运行面回归用例
`test_delta_retired_rule_makes_published_app_unavailable_at_runtime`），
由发布负责人知情后再随批次启用（`ENABLE_AI_APP_DESIGNER` 默认关）。

## 3. 目录与界面（规范 §1.1 / §1.2 / §1.4）

### 3.1 后端目录（`ai_application_designer_catalog.py`）

规则项新增**提示标记**（只读派生，不改规则表）：

| 字段 | 含义 | 用途 |
|---|---|---|
| `effectiveFrom` / `effectiveTo` | ISO 日期或 `null`（长期有效） | 悬浮说明 / 反查 |
| `retired` | 已退役（归档） | 显示「已退役」 |
| `expired` | 已过有效期 | 显示「已过期」 |
| `notYetEffective` | 尚未到生效日 | 显示「尚未生效」 |

> 退役优先：退役规则已由「已退役」说明，**不再叠加**有效期标记（避免出现「已退役 · 已过期」）。

### 3.2 前端下拉项（`aiAppCatalogOptions.ts` + `aiAppLabels.ts`）

- 标签 = **原键 + 中文名 + 中文状态**：`PROCUREMENT_LINE_JUDGEMENT@1 · 采购订单行判定（已发布）`
  （保留原键便于反查接口 / 日志；状态走 i18n ⇒ 不出现裸英文枚举）；
- `disabled` = **不可选**（退役 / 过期 / 尚未生效 / 非 PUBLISHED）⇒
  **前端禁用覆盖后端拒绝前提**（不许填完才炸）；
- 不可选时追加中文标记「不可选」；
- `title` 保留后端原始标签（悬浮可见原键）。

### 3.3 原因码的中文解释

| 层 | 位置 | 内容 |
|---|---|---|
| 后端修复入口 | `app/services/ai_application_issues.py::_FIX_ENTRIES` | `RULE_RETIRED` / `RULE_EXPIRED` / `RULE_NOT_EFFECTIVE` 各一条**可操作**说明 |
| 前端原因码中文 | `frontend/src/i18n/*.ts` `reasonLabels` | 「该决策表已退役 / 已过期 / 尚未生效」 |
| 前端错误码中文 | `frontend/src/i18n/*.ts` `errorHints` | 「请改选当前已发布的版本」等**可操作**文案 |

## 4. 不变的契约（不得放松）

| 契约 | 落点 | 保持方式 |
|---|---|---|
| 选择键 DTO `extra="forbid"` | `AiAppDesignerSelections` | **未动**；本包新增用例钉住「整个信封原样回传 ⇒ 422」 |
| 前端只回填 `selections`（逐字段白名单） | `AiAppDesignerWizard.tsx`（#309） | **未动**；本包做**后端契约侧**回归 |
| 清单模型不变（`rules` 仍是可选分区，形状不变） | `ai_application_manifest.py` | **未动**形状，只改判定 |
| 空集必带 `emptyReason`（空集 ≠ 全量） | 既有校验器 | **未动** |
| 规则失格 ⇒ **不静默降级成「无规则」** | `ai_application_designer_build.py` | 失格时**不写** `manifest["rules"]`（沿用既有写法）⇒ 绝不出现「选了规则却按无规则发布」 |

## 5. 交接字段（给 A1 / B2 / D1）

见 `deliverables/designer-resume.json`（机器可读契约）与 `deliverables/rule-publish.md`（人读说明）。

## 6. 风险与对策

| 风险 | 对策 |
|---|---|
| 收紧规则校验 ⇒ 既有应用里引用了 ARCHIVED 规则的应用**发布会被拦** | 有意为之（发布前重验是既有契约）；拦截是 **422 + 字段级原因码**，用户改选当前版本即可，不丢数据 |
| **收紧连带影响**：退役规则 ⇒ 已发布应用在**运行面**也不可用 | 与既有「工具停用」同一档（409 `VERSION_RESOURCES_UNAVAILABLE`）⇒ 一致且更安全；已显式登记（§2.4）+ 运行面回归用例钉住；开关默认关 ⇒ 渐进启用 |
| 目录新增字段 ⇒ 前端类型不同步 | 后端 Pydantic（`AiAppDesignerRuleItem`）与前端 TS 接口**同步加字段**，且前端对缺失字段按「可选」处理（旧目录载荷不炸） |
| 有效期判定与 B 线运行时口径漂移 | 判定集中在**一个**模块，并写单测钉住边界（终点当天 = 已过期；终点在今天之后 = 有效） |
| **判定基准日**混用本地时区与 UTC ⇒ 跨日窗口目录与发布各说各话 | 统一 `rule_guard.today()`（UTC）；单测 `test_判定基准日取_UTC_而不是本地日期` + `test_目录标记与发布判定永远一致` 钉住 |
| 判定闸对**形状不符**的行静默放行 | 直接读属性（不用 `getattr` 默认值）⇒ 形状不符抛 `AttributeError`（fail loud），不静默当成「长期有效」 |
| 引入新的 CI 分片 / 基线变化 | **未新增任何测试文件**（全部用例进既有 3 个文件）⇒ CI 基线不受影响 |
