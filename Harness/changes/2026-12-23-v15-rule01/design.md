# RULE-01 业务规则与决策表 · 设计

## 0. 一句话

**「规则只判定不执行；采购口径只有一份；冲突挡住发布；版本切换后各实例结论一致；
回退恢复原结论。」**

## 1. 架构

```
                     ┌──────────── 规则集（版本化）────────────┐
 建模 / 业务配置 ──► │ business_rule_set                       │
                     │  · definition  = 字段声明 + 决策行       │
                     │  · digest / approved_digest（审批绑定） │
                     │  · effective_from / effective_to        │
                     │  · status = DRAFT→APPROVED→PUBLISHED→ARCHIVED
                     └───────────────┬──────────────────────────┘
                                     │ 发布（冲突闸门 + 区间闸门）
                                     ▼
   事实（facts）──►  rule_evaluator  ──►  结论 + 命中解释
   （权威口径给的）    （纯比较）         （命中行 / 输入来源 / 阈值 / 解释）
                                     │
                                     ▼
                     business_rule_registry（进程内缓存，按 code 重载）
                                     ▲
                       pg_notify（写事务内广播，提交才送达）
```

## 2. 三个不可让步的口径

### 2.1 规则只判定不执行（安全边界）

- 条件运算符是**封闭白名单**（`eq / ne / lt / le / gt / ge / between / in / not_in /
  is_null / is_not_null / eq_field / ne_field`），**没有**表达式求值入口；
- 条件载荷的**键**是白名单（未知键 ⇒ 按「脚本表达式」拒绝）；
- 字符串取值命中脚本特征（`lambda` / `eval(` / `import ` / `os.` / `select ` /
  `subprocess` / `=>` …）⇒ 拒绝；
- 求值器只做标量比较，**不 import IO / 网络 / 外部动作**；
  ⇒ 规则**不可能**催交、发消息、写回 ERP。

### 2.2 采购指标只保留一份权威口径

| 算式 | 唯一实现 | 谁在用 |
|---|---|---|
| 净收货（含冲销） | `app/services/procurement_caliber.py::netReceivedQty` | 采购口径 `ai_application_query` **与** RULE-01 装配器**共用** |
| 未交量（下限 0） | `procurement_caliber.openQtyOf` | 同上 |
| 关闭状态判定 | `procurement_caliber.isClosedStatus` / `closedStatusSet` | 同上 |
| **逾期 / 未交 / 缺日期 / 已关闭 / 已结清**分类 | `ai_application_query._evaluateOverdue`（**既有权威口径**） | RULE-01 **只搬运**，不重新判定 |

⇒ RULE-01 的事实装配器 `buildProcurementFacts` 的**分类结论一律取自权威口径**
（`caliber` 入参），装配器只补「未交量 / 承诺日 / 供应商 / 单位」等**原始字段**。

⇒ **「临界交期」不是第二套逾期口径**：它是给权威口径里「未逾期且有承诺日」的行
加一个**业务标签**（承诺日 = 当天）。承诺日 = 当天的行在权威口径里必然**不是逾期**
⇒ 「等于当天不判逾期」由构造保证，并由单测 + 集成测���双重断言。

### 2.3 草稿不写生效版

`PUBLISHED` 行**不可变**：编辑只改 `DRAFT` 行；审批绑定 `approved_digest`；
发布时复核摘要 ⇒ 审批后改动 ⇒ **旧批准失效**（409）。

## 3. 校验与冲突（决定「能不能发布」）

| 检查 | 代码 | 严重度 | 阻断阶段 |
|---|---|---|---|
| 字段不在受控目录 | `FIELD_NOT_AUTHORIZED` | error | 建草稿 / 编辑 / 审批 / 发布 |
| 脚本 / 表达式 | `SCRIPT_EXPRESSION_REJECTED` | error | 同上 |
| 运算符不在白名单 | `OPERATOR_NOT_ALLOWED` | error | 同上 |
| 类型不匹配（有序比较用在字符串上等） | `OPERATOR_TYPE_MISMATCH` | error | 同上 |
| 取值形状 / 类型 | `VALUE_SHAPE_INVALID` / `VALUE_TYPE_MISMATCH` | error | 同上 |
| 条件完全相同的决策行 | `ROW_DUPLICATED` | **conflict** | **发布**（草稿可先存） |
| **同优先级、结论相反、且可同时成立** | `PRIORITY_CONFLICT` | **conflict** | **发布** |
| 条件相同、结论不同（低优先级者永不命中） | `ROW_SHADOWED` | warning | 不阻断 |
| 有效期区间非法 | `VALIDITY_RANGE_INVALID` | error | 建草稿 / 编辑 / 审批 / 发布 |
| **同一 code 的已发布版本区间相交** | `VALIDITY_OVERLAP`（409） | — | **发布** |

### 3.1 「可同时成立」怎么判（不靠随机采样）

对每个字段累积**取值约束**（必须为空 / 必须非空 / 允许点集 / 排除集 / 上下界），
两行的条件按字段合并；合并后出现矛盾（互斥点集、越界、空与非空冲突…）⇒ **不可能同时成立**
⇒ 不算冲突。跨字段条件按「字段独立」假设 ⇒ 保守（宁可多报冲突，不漏报）。

判定粒度 = 决策行的**合取分支**（`whenAll` × `whenAny` 的展开）⇒ OR 条件也被正确处理。

### 3.2 优先级语义

`priority` **数字小者优先**；同优先级的矛盾结论 ⇒ 冲突（阻止发布）；
不同优先级 ⇒ 由优先级裁决（**不算**冲突，但会给出 `ROW_SHADOWED` 提示）。

## 4. 缓存与跨实例一致性

- `BusinessRuleRegistry`：进程内快照，``{code: {version: RuleTable}}``；
  `warmUp` 整快照原子替换；`invalidate(code)` **按 code 精确失效**（不动其它规则）；
  `reloadCode(session, code)` 按 code 重载；
- 写事务内 `pg_notify('business_rule_registry', {code, version, reason})`
  （**提交才广播，回滚不广播**）；
- 重载失败 ⇒ **保留旧快照** + 标记降级 ⇒ 消费方返回「不可评估」，**不把空规则当无命中**；
- `resolve(code, at)` 按**有效期区间（左闭右开）**挑生效版本 ⇒ 版本切换后各实例给出
  **同一版本 + 同一结论**；已下线的版本**不会**留在缓存里（⇒ 不能复用失效规则）。

## 5. 生命周期

```
DRAFT ──approve(四眼：审批人 ≠ 创建人)──► APPROVED ──publish(冲突 + 区间闸门)──► PUBLISHED
  ▲                                       │                                       │
  └──────────── 重新编辑（摘要变更）◄──────┘                          retire / rollback
                                                                            │
                                                                            ▼
                                                                        ARCHIVED
```

- **发布**：写 `PUBLISHED` + 有效期区间 ⇒ 广播 ⇒ 本进程按 code 重载；
- **下线（retire）**：归档当前已发布版本（区间右端点 = 当天）；
- **回退（rollback）**：归档新版本 + **恢复前版为 `PUBLISHED`**（定义未变 ⇒ 结论复原）
  ⇒ 跨实例按 code 重载 ⇒ 旧结论回来。

## 6. 数据模型（迁移 0227 ⇒ ⚠️ 合并前顺延为 0228）

| 表 | 作用 | 关键列 |
|---|---|---|
| `business_rule_set` | 决策表的一个版本 | `code` / `version` / `status` / `definition`(JSONB) / `digest` / `approved_digest` / `effective_from` / `effective_to` / `created_by` / `approved_by` / `published_by` |
| `business_rule_trial_run` | 试算 / 历史回放留痕 | `run_id` / `rule_code` / `rule_version` / `snapshot_digest` / `result`(JSONB) / `created_by` |

⚠️ **存量行零改写**（只新建两张表）；`downgrade` 删表 ⇒ **回退前须先导出**
（见 `rollback.md`）。

⚠️ **迁移号顺延**：本迁移原拟 `0227`，与并行 **CHAT-01** 包
（`0227_answer_feedback.py`，同为 0227/0226）**撞号** ⇒ 两者都合并会产生
**双 head**。主控已定：**CHAT-01 先合**（PR #295），**本包合并前顺延为
`0228`**（`down_revision = "0227"`）。⇒ 本包**按 0227 完成开发与本地验证**
（本地单 head 才能跑迁移演练），**交付时未改号**；顺延只改编号，
**不改迁移内容与可逆性** ⇒ `verification.md §3` 的演练结论**仍然成立**。
详见 `summary.md §7` / `verification.md §0`。

## 7. 接口

| 方法 | 路径 | 权限 | 作用 |
|---|---|---|---|
| GET | `/api/v1/business-rules` | 登录 | 列规则集全部版本 |
| GET | `/api/v1/business-rules/{code}` | 登录 | 看某规则集全部版本 |
| POST | `/api/v1/business-rules` | **admin** | 建草稿 |
| PUT | `/api/v1/business-rules/{code}` | **admin** | 编辑草稿 |
| POST | `/api/v1/business-rules/{code}/approve` | **admin** | 审批（四眼） |
| POST | `/api/v1/business-rules/{code}/publish` | **admin** | 发布 |
| POST | `/api/v1/business-rules/{code}/retire` | **admin** | 下线 |
| POST | `/api/v1/business-rules/{code}/rollback` | **admin** | 回退 |
| POST | `/api/v1/business-rules/{code}/evaluate` | 登录 | 对事实求值 |
| POST | `/api/v1/business-rules/{code}/trial` | **admin** | 试算 / 历史回放（可对比版本） |
| GET | `/api/v1/business-rules/{code}/diff` | 登录 | 两版本结构差异 |

## 8. 候选方案对比（设计评审）

| 方案 | 取舍 |
|---|---|
| **A. 复用 `feature_rule` 表**（加字段扩语义） | ✗ 该表是「单特征 × 阈值档」，没有条件组合 / 优先级 / 有效期；改动会污染既有求值器与 9 条既有集成用例 |
| **B. 把规则集塞进 INT-02 草稿层** | ✗ 需改 C 线三处白名单 + DB CHECK + semantic manifest 形状 ⇒ 违反「不改其他线契约」 |
| **C. 新建版本化决策表 + 自己的生命周期**（**本包采用**） | ✓ 零改动既有表与求值器；保留「草稿不写生效版」不变量；后续可整体迁入 INT-02 |
