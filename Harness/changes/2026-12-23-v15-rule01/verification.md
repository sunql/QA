# RULE-01 业务规则与决策表 · 验收证据

> 环境：`backend/`（worktree `.worktrees/v152-b`，分支 `feat/v15-rule01`）；
> 基线 `origin/main` = `8d4cd0bd`；
> `TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152b`
> （**专用库**，5434；迁移演练另用 `qa_metadata_test_v152b_drill`）；
> `TEST_NEO4J_URI=bolt://localhost:7688`；`MILVUS_TEST_DB_NAME=qa_v152b`；
> `MILVUS_URI=http://127.0.0.1:19531`。
> **未连接任何业务源 / 生产库**；**未部署**；**未代签 G1–G5**。

## 0. ⚠️ 迁移号顺延登记（**合并前必读**）

| 项 | 值 |
|---|---|
| 本包迁移（**交付态**） | `0228_v15_rule01_decision_table.py`（`revision="0228"` / `down_revision="0227"`；原拟 0227 与 CHAT-01 撞号 ⇒ 顺延） |
| **冲突** | 并行 **CHAT-01** 包也占用 `0227`（`0227_answer_feedback.py`，同为 0227/0226）⇒ 两者都合并会产生**双 head** |
| **主控已定处置** | **CHAT-01 先合**（PR #295）；**本包顺延为 `0228`**，`down_revision = "0227"`（链：`0226 → 0227(CHAT-01) → 0228(RULE-01)`） |
| **本包动作** | **按 0227 完成开发与本地验证**（本地单 head 才能跑迁移演练）⇒ **交付时未改号** |
| **改号范围（主控执行）** | 仅 `revision` / `down_revision` 两行 + 文件名 + 归档里的编号引用 |
| **顺延对结论的影响** | **无**。顺延只改编号，**不改迁移内容与可逆性** ⇒ 本文件 §3 的演练结论在改号后**仍然成立**（届时把演练脚本里的 `0227/0226` 换成 `0228/0227` 即可） |

⇒ **本包交付时的迁移号是 0227；合并前必须由主控改为 0228。**（见 `summary.md §7`）

## 1. 本包测试

### 1.1 单元（纯函数，无数据库）

```bash
cd backend && export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152b" \
  && export TEST_NEO4J_URI=bolt://localhost:7688 && export MILVUS_TEST_DB_NAME=qa_v152b \
  && export MILVUS_URI=http://127.0.0.1:19531 \
  && .venv/bin/python -m pytest -q -p no:randomly app/tests/unit/test_v15_rule_01_decision_table.py
```

- **退出码 0**，**29 passed**（17.38s）。

### 1.2 集成（真实 PostgreSQL + 完整 API 链路）

```bash
cd backend && <同上环境变量> \
  && .venv/bin/python -m pytest -q -p no:randomly app/tests/integration/test_v15_rule_01_rule_lifecycle.py
```

- **退出码 0**，**9 passed**（13.60s）。

### 1.3 本包合计

```bash
cd backend && <同上环境变量> \
  && .venv/bin/python -m pytest -q -p no:randomly \
       app/tests/unit/test_v15_rule_01_decision_table.py \
       app/tests/integration/test_v15_rule_01_rule_lifecycle.py
```

- **退出码 0**，**38 passed**（27.03s）。

## 2. 相邻回归（既有特征规则 / 规则缓存 / ONT-05 试算 / INT-01 统一查询 / 采购口径）

### 2.1 相邻单元

```bash
cd backend && <同上环境变量> \
  && .venv/bin/python -m pytest -q -p no:randomly \
       app/tests/unit/test_feature_rule_evaluator.py \
       app/tests/unit/test_feature_rule_registry.py \
       app/tests/unit/test_feature_rule_schemas.py \
       app/tests/unit/test_feature_rule_service.py \
       app/tests/unit/test_v14_ont05_policy.py \
       app/tests/unit/test_v15_int_01_unified_semantic_query.py
```

- **退出码 0**，**54 passed**（62.91s）。

### 2.2 相邻集成

```bash
cd backend && <同上环境变量> \
  && .venv/bin/python -m pytest -q -p no:randomly \
       app/tests/integration/test_feature_rule_api.py \
       app/tests/integration/test_feature_rule_audit.py \
       app/tests/integration/test_feature_rule_migration.py \
       app/tests/integration/test_v14_b04_feature_rule_cache.py \
       app/tests/integration/test_v15_int_01_unified_semantic_query.py \
       app/tests/integration/test_v14_ont05_sandbox.py \
       app/tests/integration/test_v14_ont05_idempotency.py
```

- **退出码 0**，**64 passed**（74.47s）。

### 2.3 采购口径直接受影响者（`ai_application_query._evaluateOverdue`）

```bash
cd backend && <同上环境变量> \
  && .venv/bin/python -m pytest -q -p no:randomly \
       app/tests/unit/test_v14_p108_manifest.py \
       app/tests/integration/test_v14_p108_runtime.py \
       app/tests/integration/test_v15_int_04_apps.py
```

- **退出码 0**，**26 passed**（26.49s）。

### 2.4 ⚠️ 一次**环境假红**（已排除，非代码缺陷）

首轮跑 §2.2 时出现 **22 failed / 42 passed**，全部失败点同一原因：

```
AssertionError: {"success":false,"error":"仅隔离测试沙箱允许执行该操作",
                 "details":{"code":"NOT_SANDBOX_ENV"}}
```

- **根因**：`backend/.env` 里 `APP_ENV=development`（第 49 行）。
  `app/tests/conftest.py` 用 `os.environ.setdefault("APP_ENV", "test")` 设测试环境，
  但 **`.env` 由 `dotenv.load_dotenv(..., override=True)` 先行载入并覆盖**
  ⇒ `setdefault` 不生效 ⇒ `ont05_policy.isSandboxRuntime()` 的
  「APP_ENV=test」这一条不成立 ⇒ 沙箱入口 fail-closed（**这是守卫**正常工作的表现）。
- **处置**：临时去掉 `.env` 里的 `APP_ENV` 行后复跑 §2.2 ⇒ **64 passed（退出码 0）**，
  随后**已把 `.env` 原样恢复**（`APP_ENV=development` 在位）。
- **基线对照（决定性证据）**：在**未改动的基线** `8d4cd0bd`
  （worktree `.worktrees/baseline-1223`，**独立库** `qa_metadata_test_rule01_base`）
  上跑**同样两个文件** ⇒ **同样 22 failed / 4 passed**，失败点同样是
  `NOT_SANDBOX_ENV` ⇒ **该失败在本包改动之前就存在** ⇒ 与 RULE-01 **无关**。
  （对照用的临时库与 worktree 内 `.env` / `.venv` 软链均已清理。）
- **结论**：**与本包改动无关**（本包未改 `ont05_policy`，也未改 `.env`）；
  属**本地环境配置**问题。⇒ 登记为**本地复跑前置条件**（见 §6）。

## 3. 迁移演练（`tools/migration_drill.sh`）

```bash
cd backend && DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152b_drill" \
  bash ../Harness/changes/2026-12-23-v15-rule01/tools/migration_drill.sh
```

- **退出码 0**。7 步全绿：

| 步 | 内容 | 实测 |
|---|---|---|
| 1 | **单 head** | `0227 (head)`（唯一；`alembic heads` 只有一行） |
| 2 | 回到 0226 基线态并取存量表数 | `0226 态 public 表数 = 173` |
| 3 | **`0226 → 0227 → 0226 → 0227` 往返** | 三步全部成功；终态 `0227 (head)` |
| 4 | 存量行零改写 + 对称可逆 | `基线 173 ⇒ 往返后 175` = **基线 + 2 张新表** ✓（0227 只新建两张表 ⇒ 零改写既有表） |
| 5 | 新表与约束就位 | `business_rule_set`、`business_rule_trial_run`；约束 `ck_business_rule_set_status`、`ck_business_rule_set_version_positive`、`uq_business_rule_set_code_version`、`ck_business_rule_trial_run_version_positive`、`uq_business_rule_trial_run_run_id` 全部在位 ✓ |
| 6 | **不静默删数据**（规则集非空 ⇒ `downgrade` 响亮失败） | **退出码 1**；`RuntimeError: business_rule_set 存在 1 行规则（含可能已发布的版本），downgrade 会连表删除 ⇒ 已中止。请先导出…再重跑 downgrade。` ⇒ **未静默删数据** ✓ |
| 7 | 清理演练数据并恢复 head | `0227 (head)` |

⚠️ **纪律**：本脚本会反复升降迁移 ⇒ **不得与 pytest 并发**（并发会造成
「表被临时删掉 ⇒ unit 夹具 TRUNCATE 报 `UndefinedTableError`」的**假红**）。

⚠️ **未跑**：生产库的迁移演练（**本批不放行生产** ⇒ 生产项 = `unknown`）。

### 3.1 `downgrade` 的「不静默删数据」守卫（本包新增）

迁移 0227 的 `downgrade()` 先调 `_assertNoPublishedRuleWouldBeLost()`：
`business_rule_set` **行数 > 0 ⇒ 直接抛 `RuntimeError`**（响亮失败，
**不自动删行 / 不改状态 / 不导出到别处**），空表才正常降级。
做法与 `0157_semantic_release_domain_version` 的降级守卫同款。

## 4. 验收矩阵逐条举证（任务书 §4）

| 编号 | 任务 | 测试节点 | 断言 | 实测 |
|---|---|---|---|---|
| **C01** | 无权字段和脚本表达式 | `test_c01_unauthorized_field_and_script_rejected_on_create_and_edit`（集成）<br>`test_c01_unauthorized_field_is_rejected` / `test_c01_script_expression_key_is_rejected` / `test_c01_script_expression_value_is_rejected` / `test_c01_unknown_operator_is_rejected` / `test_c01_ordered_operator_on_string_field_is_rejected`（单测） | 建草稿 **与** 编辑草稿**两条路径都拒绝**；未知运算符、有序比较用在字符串字段上均拒绝 | ✅ 通过 |
| **C02** | 今天到期、关闭、缺日期 | `test_c02_four_categories_and_hit_reconciliation`（集成）<br>`test_c02_four_categories_are_distinguishable` / `test_c02_today_due_row_is_never_overdue` / `test_c02_closed_and_missing_date_are_not_overdue` / `test_c02_hit_explanation_contains_row_source_and_threshold`（单测） | **不逾期 / 排除 / 异常**三类可区分；命中解释含**命中行 / 输入来源 / 阈值** | ✅ 通过 |
| **C03** | 两条同优先级规则给出矛盾判断 | `test_c03_same_priority_conflict_blocks_publish`（集成）<br>`test_c03_duplicate_rows_are_detected` / `test_c03_same_priority_conflicting_rows_are_detected` / `test_c03_mutually_exclusive_same_priority_rows_are_not_a_conflict` / `test_c03_different_priority_rows_are_not_a_conflict`（单测） | **显示冲突行**（`PRIORITY_CONFLICT` 带 `rowIds`）且**阻止发布**（409 / 校验不通过） | ✅ 通过 |
| **C04** | 改变草稿阈值重放旧题 | `test_c04_threshold_change_replay_shows_diff_without_business_writes`（集成） | **展示差异与来源**（`diff.changedCount ≥ 1`、逐条 `from`/`to`；命中解释里 `trace.source` 以 `procurement.caliber` 开头）；**无业务写入**（数据集行数不变；规则集只 +1 版本行；试算留痕 **恰好 1 行**） | ✅ 通过 |
| **C05** | 两实例一热一冷 | `test_c05_two_instances_converge_and_stale_version_not_reused`（集成） | 热实例 `resolve` 命中、冷实例**未就绪 ⇒ 不给结论**（不可评估 ≠ 空命中）；发布新版本后**真实 `LISTEN` 收到 `pg_notify`**；两实例重载后**版本号与结论逐条一致**；**已下线的旧版本在缓存里查不到**（`getVersion(code, 1) is None`） | ✅ 通过 |
| **C06** | 退回上一版本后查询原题 | `test_c06_rollback_restores_original_conclusions`（集成） | 改阈值 ⇒ 结论变化；回退 ⇒ **结论逐条复原**（`after == before`，命中行 `rowId` 也复原）；**未重建第二套逾期计算**（事实装配只搬运权威口径分类） | ✅ 通过 |
| **C07** | 权限不足或依赖不可用 | `test_c07_permission_denied_does_not_expand_authority`（集成） | 非 admin 建草稿 / 审批 / 发布 / 回退 ⇒ **403 拒绝**；**不扩权**、**不把未知状态当成功** | ✅ 通过 |
| **C08** | 撤销新规则激活、恢复前版并跨实例失效缓存 | `test_c08_retire_rollback_audit_and_cache_invalidation`（集成） | 回退后**重跑关键正反例 ⇒ 与原结论一致**；审计 `business_rule_set` 的 `transition` 序列齐全（`DRAFT/APPROVED/PUBLISHED/ARCHIVED/ROLLBACK`）；规则集行状态 = `[(1,PUBLISHED), (2,ARCHIVED)]`；**无新增业务副作用** | ✅ 通过 |
| **C09** | 两条同优先级规则给出相反结论（Δ 首项差异验证） | 同 C03 | 阻止含未决冲突的发布；**保留两条规则来源**（`rowIds` 两边都在）；**外部调用为零**（见 §5.1 自查） | ✅ 通过 |
| **C10**（本包补充） | 任务书 §4「验收顺序」后三步真值 | `test_c10_taskbook_remaining_truth_scenarios`（集成） | 同日 D1 再收 30 ⇒ **A 只剩 D6 的 30 件**；撤 B ⇒ **不泄露旧 140 件**；等量调整但行级结果改变 ⇒ **行级 `openQty` 实际值随之改变**（不是按总量蒙对） | ✅ 通过 |

## 5. 四类规则边界结论（任务书真值）

固定工厂当地日期 **2026-12-14**、单位**件**；D1–D7 取自任务书 §4。

| 样本 | 组织/行 | 供应商 | 承诺日 | 订购与收货 | 任务书结论 | 本包实测结论 | 命中对账 |
|---|---|---|---|---|---|---|---|
| **D1** | A / PO01-10 | 甲 | 12-13 | 100，收 40+30 | **逾期 30** | `OVERDUE` | A 集合内 |
| **D2** | A / PO01-20 | 甲 | 12-14 | 50，收 10 | **今天到期，不逾期** | `DUE_TODAY` | 不计入逾期 |
| **D3** | A / PO02-10 | 乙 | 12-12 | 60，收 60 | **已结清** | `SETTLED` | 不计入逾期 |
| **D4** | A / PO03-10 | 乙 | **无** | 20，收 0 | **缺日期异常** | `MISSING_DATE`（HIGH，**单列**） | 不并入逾期 |
| **D5** | B / PO01-10 | 甲 | 12-12 | 100，收 20 | 逾期 80，**A 不可见** | `OVERDUE`（仅在 A+B 授权内） | A 集合内**不可见** |
| **D6** | A / PO04-10 | 乙 | 12-11 | 80，收 60，**冲销 10** | **逾期 30** | `OVERDUE`，`openQty = 80 − (60−10) = 30` | A 集合内 |
| **D7** | A / PO05-10 | 乙 | 12-10 | 20，收 0 | **已关闭，排除** | `CLOSED_EXCLUDED`（INFO） | **不参与判定** |

### 5.1 四条边界的判定依据

| 边界 | 结论 | 依据 |
|---|---|---|
| **等于当天不判逾期** | ✅ D2 承诺日 = 12-14 = 当天 ⇒ `DUE_TODAY`，**不是** `OVERDUE` | 权威口径里「承诺日早于当天」才进 `rows`（逾期集）；D2 落 `NORMAL_OPEN` ⇒ 决策表 `due-today` 行（`expectedDate eq_field asOfDate` 且 `openQty > 0`）命中。**构造上不可能同时命中 `overdue` 行**（后者要求 `authoritativeOutcome == OVERDUE`） |
| **关闭行排除** | ✅ D7 ⇒ `CLOSED_EXCLUDED`，不进逾期集 | 权威口径 `excludedClosed` 优先于逾期判定；决策表 `closed-excluded` 行 priority 10（最高）先命中 |
| **缺日期标异常** | ✅ D4 ⇒ `MISSING_DATE`（severity HIGH），**单列不并入逾期** | 权威口径 `anomaliesNoDate` 与 `rows`（逾期集）**互斥**；决策表 `missing-date-anomaly` 行 priority 20 |
| **收齐** | ✅ D3 ⇒ `SETTLED`（未交量 = 0） | 权威口径 `settled` 集；决策表 `settled` 行 `openQty le 0` |

### 5.2 命中对账（三档口径）

| 口径 | 任务书期望 | 实测 |
|---|---|---|
| 组织 A | **2 行 60 件** | ✅ `(2, 60)` |
| 追问甲（组织 A + 供应商「甲」） | **1 行 30 件** | ✅ `(1, 30)` |
| 扩大至授权 A+B | **3 行 140 件** | ✅ `(3, 140)` |

⇒ 与权威口径 `caliber["overdueQty"]` **逐档相等**（30 / 140）⇒ 决策表**没有**引入第二套逾期算法。

## 6. 自查（不派子代理）

| 检查项 | 方法 | 结论 |
|---|---|---|
| **规则只判定不执行** | 对 `app/services/business_rule/` + `api/v1/business_rules.py` + `domain/business_rule_models.py` + `schemas/business_rules.py` + `procurement_caliber.py` 全量 grep 外部动作关键词（`send` / `notify` / `email` / `erp` / `srm` / `http` / `requests.` / `aiohttp` / `urllib` / `subprocess` / `os.system` / `chase` / `催交` / `催货` / `任务创建`） | ✅ 命中项**只有** `pg_notify`（跨实例**缓存失效**广播，非业务动作）与**拒绝名单里的危险 token 字面量**（`subprocess` 等作为**要拦截的特征串**）⇒ **无任何外部动作** |
| **表达式只输出判定与理由** | 运算符是**封闭白名单**（`RULE_OPERATORS` 12 个）；条件载荷键是**白名单**（`CONDITION_KEYS`）；取值命中脚本特征 ⇒ 拒绝 | ✅ 求值器只做**标量比较**，无 `eval` / `exec` / 动态导入入口 |
| **同级冲突确实阻止发布** | `rule_model._priorityConflictIssues` ⇒ `PRIORITY_CONFLICT`（severity=`conflict`）⇒ `ValidationReport.hasBlocking` 为真 ⇒ `publish()` 抛 `ValidationError` | ✅ 单测 + 集成测**双重断言**（C03） |
| **缓存按版本失效** | `BusinessRuleRegistry` 按 `(code, version)` 存；`invalidate(code)` **按 code 精确失效**；`reloadCode` 按 code 重载；`resolve(code, at)` 按**有效期区间**挑生效版本 | ✅ C05 / C08 断言「已下线版本查不到」+「两实例版本与结论一致」 |
| **采购指标只保留一份权威口径** | 全仓 grep `netReceived` ⇒ **唯一实现**在 `app/services/procurement_caliber.py`；`ai_application_query` 与 RULE-01 事实装配器**共用**该实现 | ✅ 无第二套口径；`unified_semantic_query.py` **未被本包改动**（它的 `overdueOnly` 是**查询参数透传**，不是采购逾期算法） |
| **行为等价（口径抽取）** | `ai_application_query._evaluateOverdue` 的净收货 / 未交量 / 关闭状态三段算式**逐字**搬到 `procurement_caliber`；抽取时保留「关闭状态集合**不丢弃空白项**」「空状态**纯集合成员判断**」两处边角语义 | ✅ 抽取后**修正**过一处：初版 `closedStatusSet` 过滤了空白项、`isClosedStatus` 对空状态提前返回 ⇒ 与原口径**不等价**（原口径是纯 `in` 判断）⇒ 已改回逐字等价；相邻回归 §2.3 守住 |
| **静态检查** | `ruff check --ignore B008`（本包全部文件） | ✅ **0 错**（`All checks passed!`）。⚠️ `B008` 说明见 §7 |

## 7. 静态检查与 lint

| 检查 | 命令 | 退出码 |
|---|---|---|
| lint（本包文件） | `cd backend && .venv/bin/python -m ruff check --ignore B008 <本包文件>` | **0**（`All checks passed!`） |
| 行尾 / 空白 | `git diff --check` | **0** |

⚠️ **`B008` 说明**：`B008`（`Depends()` 写在参数默认值里）在 **FastAPI 路由里是仓内既有惯例**
（`ontology_governance.py` / `object_workbench.py` / `feature_rules.py` 等同样触发），
且 CI **没有** ruff 门禁 ⇒ 本包**不**为了消 B008 而偏离既有写法。
其余规则（F401 / UP035 / I001 / B905 / SIM102 / SIM103）本包**全部清零**。

⚠️ `alembic check`：本包两张新表**零漂移**（`business_rule_set` /
`business_rule_trial_run` 与 ORM 逐字对齐）。仓内**既有**漂移与本包无关
⇒ 本包**不越界修**，登记在此。

## 8. CI 基线

- **未修改** `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv`。
- **本包新增测试文件清单（2 个）**：
  - `backend/app/tests/integration/test_v15_rule_01_rule_lifecycle.py`
  - `backend/app/tests/unit/test_v15_rule_01_decision_table.py`
- ⇒ **需重算基线**：integration 分片按**排序后下标 mod 4** 切 ⇒ 新增 integration
  文件会使其后所有文件归属**轮转一位** ⇒ 交 **B 线 INT-08** 在本批全部新增
  文件合并后**统一重算一次**（本包**不自行改分片**）。
  `unit/` 分片是**路径 sha256 哈希** ⇒ 新增 unit 文件**不**移动其它文件归属。

## 9. 真实阻塞（责任人 / 复跑条件）

| # | 阻塞项 | 责任人 | 缺件 | 复跑条件 |
|---|---|---|---|---|
| **B1** | **迁移号顺延**（0227 → 0228，`down_revision` → `"0227"`） | **主控**（并行的 CHAT-01 包先合） | 无（改号本身无缺件） | CHAT-01（PR #295）合入 main 后，本包 rebase 到含 CHAT-01 的 main ⇒ 改号 ⇒ 重跑 §3 迁移演练（脚本内 `0227/0226` 同步换成 `0228/0227`）⇒ §3 结论**预期不变**（只改编号） |
| **B2** | **CI 基线需重算**（本包 +1 integration 文件 ⇒ 分片轮转） | **B 线 INT-08** | 无 | 本批全部新增 integration 文件合并后**统一重算一次** |
| **B3** | 本地 `backend/.env` 的 `APP_ENV=development` ⇒ 遮蔽 conftest 的 `setdefault("APP_ENV","test")` ⇒ **ONT-05 沙箱类用例本地假红**（22 条） | **本地环境维护者**（非本包） | 无 | 复跑 ONT-05 沙箱类用例前：临时去掉 `.env` 的 `APP_ENV` 行（或设 `APP_ENV=test`），或直接以 CI 结果为准。**基线 `8d4cd0bd` 上同样复现 ⇒ 与本包改动无关**（§2.4） |
| **B4** | **生产侧未知项全部 `unknown`**：迁移演练、生产数据量、生产权限核对、生产回退 | 发布负责人 | 生产放行批次 | 本批**不放行生产** ⇒ 待放行批次由发布负责人安排 |
| **B5** | 「历史引用可按权查看」「撤权后历史重验」属 **A 线 INT-03 / D 线 INT-07** | A 线 / D 线 | 引用锚点 + 撤权重验样本 | 引用同版证据；本包**未新增验证**，**不计入本包验收** |
| **B6** | 「**不同实例**结果一致」本包用**两个进程内 `BusinessRuleRegistry` 实例 + 真实 `pg_notify` `LISTEN`** 证明 | — | 真实多副本容器部署验证 | 需要**多副本**部署环境才能做端到端验证 ⇒ 属部署批次；本包已覆盖「通知送达 + 两实例按 code 重载 ⇒ 版本与结论一致」 |
| **B7** | G1–G5 签署 | 主控 / 业务负责人 | — | **本包不代签** |

## 10. 测试结果汇总

| 套件 | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 本包单元 | §1.1 | **0** | **29 passed** |
| 本包集成 | §1.2 | **0** | **9 passed** |
| 本包合计 | §1.3 | **0** | **38 passed** |
| 相邻单元（特征规则 / ONT-05 / INT-01） | §2.1 | **0** | **54 passed** |
| 相邻集成（同上 + 特征规则迁移 + B04 缓存） | §2.2 | **0** | **64 passed** |
| 采购口径直接受影响者 | §2.3 | **0** | **26 passed** |
| 迁移演练（7 步） | §3 | **0** | 7 步全绿（含**不静默删数据**响亮失败） |
| ruff（本包文件） | §7 | **0** | 通过 |
| `git diff --check` | §7 | **0** | 通过 |

**未跑 / 跳过 / 依赖不齐（单列）**：

| 项 | 原因 | 复跑条件 |
|---|---|---|
| 全量 `unit` / 全量 `integration` 套件 | `Harness/rules/测试规范.md` 禁止把全量套件当门禁（本地会挂死 / 耗时超限） | CI 分片执行 |
| **生产**迁移演练 / 生产数据核对 / 生产权限核对 | 本批**不放行生产** ⇒ 生产项 = `unknown` | 生产放行批次由发布负责人安排 |
| **多副本容器级**「不同实例结果一致」 | 本包用两个进程内 registry 实例 + 真实 `pg_notify` 覆盖；容器级需部署环境 | 部署批次 |
| **真实模型**端到端问答回放 | 属 A 线 INT-03 | A 线交付后引用其同版证据 |
| G1–G5 签署 | **本包不代签** | 主控 / 业务负责人 |

## 改号后复跑（2026-12-23 · 迁移号 0227→0228 顺延后）

- **迁移演练 7 步全绿**（隔离库 `qa_metadata_test_v152b_drill`）：
  1. 单 head 校验 ⇒ `0228 (head)`；
  2. 回到 0227 基线态 ⇒ public 表数 **174**；
  3. `upgrade 0228 → downgrade 0227 → upgrade 0228` 往返 ⇒ `0228 (head)`；
  4. 表数 174 → **176 = 基线 + 2 张新表** ⇒ **对称可逆 ✓**（存量零改写）；
  5. 新表 `business_rule_set` / `business_rule_trial_run` + **5 个约束**全部在位；
  6. **不静默删数据**：规则集非空时 `downgrade` **退出码 1 响亮失败**，错误信息含**导出指引**
     （`select code, version, status, definition, digest, effective_from, effective_to from business_rule_set`）；
  7. 清理演练数据并恢复 head ⇒ `0228 (head)`。
- ⚠ **演练脚本自身缺陷已修**：原脚本第 2 步直接 `downgrade 0227`，**空库（无版本号）会报**
  「not a valid downgrade target」⇒ 只在「库已停在某版本」时可用。已补
  `alembic upgrade head` 前置 ⇒ **空库可跑**（本次即在新建空库上跑通）。

### 改号后测试库需重建（一次性）

改号前在本测试库跑过旧编号（0227）的迁移 ⇒ `alembic_version` 记着 `0227`（已改名）⇒
改号后 `upgrade head` 认为 0228 未应用 ⇒ 重建表 ⇒ `DuplicateTableError: relation
"business_rule_set" already exists`。
⇒ **处置**：drop + recreate `qa_metadata_test_v152b` ⇒ 复跑 **38 passed**（0 failed）。
（**测试库卫生问题，非代码缺陷**；已在 CI 独立库场景不复现。）
