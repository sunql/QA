# RULE-01 业务规则与决策表 · 任务与实施记录

| 编号 | 任务 | 状态 | 落点 |
|---|---|---|---|
| **T01** | 建立差异表（入口 / 调用链 / 数据读写 / 权限 / 开关 / 测试） | ✅ | `baseline.md` §1–§2 |
| **Δ** | 首项差异验证（两条同优先级规则给出相反结论） | ✅ | 见 `verification.md` C09；单测 `test_c03_same_priority_conflicting_rows_are_detected` |
| **T02** | 定义类型、运算符、空值及字段范围（**无权字段与脚本表达式**拒绝） | ✅ | `app/services/business_rule/rule_model.py`（`FIELD_CATALOGS` / `RULE_OPERATORS` / `RULE_NULL_POLICIES` / `parseCondition`） |
| **T03** | 把决策表转为安全条件模型（今天到期 / 关闭 / 缺日期三类可区分） | ✅ | `rule_evaluator.py` + `procurement_rules.py`（`PROCUREMENT_RULE_TEMPLATE`） |
| **T04** | 重复、同级冲突和区间重叠校验 | ✅ | `rule_model.py`（`_duplicateIssues` / `_priorityConflictIssues` / `validityOverlaps`）+ 服务层 `_assertNoValidityOverlap` |
| **T05** | 试算历史快照并输出命中路径（无业务写入） | ✅ | `rule_catalog_service.trial` + `business_rule_trial_run` |
| **T06** | 发布后按版本刷新缓存并复查旧实例 | ✅ | `rule_registry.py`（`invalidate` / `reloadCode` / `notifyRuleChanged`） |
| **T07** | 跨模块联验（退回上一版本后查询原题） | ✅ | `verification.md` C06 |
| **T08** | 恢复与交付（撤销激活、恢复前版、跨实例失效缓存、审计） | ✅ | `verification.md` C08 + `rollback.md` |
| **T09** | 任务书 §4「验收顺序」后三步真值（同日再收 / 撤 B 不泄露 / 等量调整行级变化） | ✅ | `verification.md` C10（`test_c10_taskbook_remaining_truth_scenarios`） |
| **T10** | 迁移 `downgrade` 的「不静默删数据」守卫（规则集非空 ⇒ 响亮失败） | ✅ | `0227` 的 `_assertNoPublishedRuleWouldBeLost` + `tools/migration_drill.sh` 第 6 步 |

⚠️ **迁移号顺延**：本包迁移原拟 `0227`，与并行 CHAT-01 包（`0227_answer_feedback.py`）
撞号 ⇒ 合并前由**主控**顺延为 **`0228`**（`down_revision = "0227"`）。
本包**按 0227 完成开发与本地验证**（本地单 head 才能跑迁移演练）⇒ **交付时未改号**。
详见 `summary.md §7` / `verification.md §0`。

## 建设顺序落点（任务书 §2）

| 任务书要求 | 落点 |
|---|---|
| 定义字段、类型、条件组合、优先级、有效期与空值语义 | `rule_model.py`：`CatalogField` / `RuleCondition` / `RuleRow` / `RuleTable`；`RuleFieldSpec.nullable` + 条件级 `nullPolicy`（`skip` / `match`）；优先级数字小者优先；有效期左闭右开 |
| 支持决策表、重复与冲突检查、历史回放和版本差异 | 决策表 = `RuleTable`；重复 = `ROW_DUPLICATED`；冲突 = `PRIORITY_CONFLICT`；历史回放 = `trial`（可带 `compareVersion`）；版本差异 = `diffTables` / `GET /{code}/diff` |
| 审批后发布，按版本失效缓存，输出命中规则、输入来源、阈值和解释 | `approve`（四眼 + 摘要绑定）→ `publish`（冲突闸门 + `pg_notify`）→ `RuleHit.traces`（field / operator / expected / actual / **source**） |
| 先覆盖逾期、临界交期、收齐和缺日期四类 | `PROCUREMENT_RULE_TEMPLATE` 六行（逾期 / 临界交期 / 收齐 / 缺日期 / 关闭排除 / 正常未交） |

## 改动清单

### 新增

| 文件 | 作用 |
|---|---|
| `backend/app/services/business_rule/__init__.py` | 包入口 |
| `backend/app/services/business_rule/rule_model.py` | 类型 / 解析 / 校验 / 冲突求解 |
| `backend/app/services/business_rule/rule_evaluator.py` | 求值 + 命中解释 + 版本差异 |
| `backend/app/services/business_rule/procurement_rules.py` | 采购域规则模板 + 事实装配器 |
| `backend/app/services/business_rule/rule_catalog_service.py` | 生命周期（草稿 / 审批 / 发布 / 下线 / 回退 / 试算） |
| `backend/app/services/business_rule/rule_registry.py` | 版本注册表 + 跨进程失效通知 |
| `backend/app/services/procurement_caliber.py` | **共享**采购算式（净收货 / 未交量 / 关闭状态） |
| `backend/app/domain/business_rule_models.py` | ORM（`business_rule_set` / `business_rule_trial_run`） |
| `backend/app/schemas/business_rules.py` | API 契约 |
| `backend/app/api/v1/business_rules.py` | REST 端点 |
| `backend/alembic/versions/0227_v15_rule01_decision_table.py` | 迁移 0227 |
| `backend/app/tests/unit/test_v15_rule_01_decision_table.py` | 引擎单测（29 条） |
| `backend/app/tests/integration/test_v15_rule_01_rule_lifecycle.py` | 真实 PG + 完整 API 链路（9 条） |
| `Harness/changes/2026-12-23-v15-rule01/**` | 本归档（六件套 + 交付物 + 迁移演练脚本） |

### 修改

| 文件 | 改动 |
|---|---|
| `backend/app/services/ai_application_query.py` | **行为等价抽取**：净收货 / 未交量 / 关闭状态改为调用 `procurement_caliber`（唯一实现）；其余逻辑逐字不动 |
| `backend/app/domain/models.py` | 末尾追加 `business_rule_models` 的 import（drift / autogenerate 看得见表） |
| `backend/app/main.py` / `backend/app/tests/_testapp.py` | 挂载 `business_rules` 路由（与 `main.py` 同构） |

### 明确**未**改动

`baseline.csv`、`object_instance_query.py`、`pending_delivery_*.py`、
`unified_semantic_query.py`、`feature_rule_*.py`、`knowledge/draft_*.py`、
其它线契约（A 问答 / C 本体草稿入口 / D 认证授权审计）、生产环境。
