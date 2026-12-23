# RULE-01 业务规则与决策表 · 结论

- **包**：RULE-01（V1.5.1 · B 线 · 数据与语义 · 第 3 批）
- **日期**：2026-12-23
- **分支 / 工作区**：`feat/v15-rule01` / `.worktrees/v152-b`
- **基线 HEAD**：`origin/main` = `8d4cd0bd`
- **状态**：**已实现 + 已本地提交**；**未 push / 未开 PR / 未合并 / 未部署**；
  **未放行生产**；**未代签 G1～G5**。

## 1. 做了什么（一句话）

**给「采购订单行判定」加了一层可版本化、可审批、可回放的决策表**：
决策表带**字段声明 / 条件组合 / 优先级 / 有效期 / 空值语义**，有
**DRAFT → APPROVED → PUBLISHED → ARCHIVED** 生命周期；
**同级冲突阻止发布**；**按版本失效缓存**（跨实例 `pg_notify`）；
输出**命中规则 / 输入来源 / 阈值 / 解释**；
**只判定不执行**（不催交、不发送、不写回 ERP）。

## 2. 四条不可让步的口径（均已用测试钉住）

1. **规则只判定不执行**
   ⇒ 运算符封闭白名单（12 个）+ 条件载荷键白名单 + 脚本特征拒绝；
   求值器只做标量比较，**零外部动作**（`pg_notify` 只是跨实例**缓存失效**广播）。
2. **采购指标只保留一份权威口径**
   ⇒ 净收货 / 未交量 / 关闭状态三个算式**唯一实现**在
   `app/services/procurement_caliber.py`；`ai_application_query`（既有权威口径）
   与 RULE-01 事实装配器**共用同一份代码**（逐字等价抽取）。
   ⇒ **逾期 / 收齐 / 缺日期 / 关闭**四类分类结论**只搬运**权威口径，不重新判定。
3. **草稿不写生效版**
   ⇒ `PUBLISHED` 行不可变；审批绑定 `approved_digest`；发布时复核摘要
   ⇒ 审批后改动 ⇒ **旧批准失效**（409）。
4. **冲突挡住发布**
   ⇒ `PRIORITY_CONFLICT`（同优先级 + 结论相反 + 可同时成立）⇒ 阻断发布；
   互斥行**不**误报；不同优先级由优先级裁决。

## 3. 交付物清单

| 类别 | 路径 |
|---|---|
| 迁移 | `backend/alembic/versions/0228_v15_rule01_decision_table.py`（**已顺延** 0227→0228，见 §7） |
| 领域模型 | `backend/app/domain/business_rule_models.py` |
| 服务 | `backend/app/services/business_rule/rule_model.py`（类型 / 解析 / 校验 / 冲突求解）<br>`backend/app/services/business_rule/rule_evaluator.py`（求值 + 命中解释 + 版本差异）<br>`backend/app/services/business_rule/procurement_rules.py`（采购域模板 + 事实装配）<br>`backend/app/services/business_rule/rule_catalog_service.py`（生命周期 + 试算）<br>`backend/app/services/business_rule/rule_registry.py`（版本注册表 + 跨进程失效）<br>`backend/app/services/procurement_caliber.py`（**唯一**采购算式） |
| API | `backend/app/api/v1/business_rules.py`（11 端点）、`backend/app/schemas/business_rules.py` |
| 既有文件改动 | `backend/app/services/ai_application_query.py`（**行为等价抽取**）<br>`backend/app/domain/models.py`（ORM 注册）<br>`backend/app/main.py` / `backend/app/tests/_testapp.py`（挂载路由，**两处都要挂**） |
| 测试 | `backend/app/tests/unit/test_v15_rule_01_decision_table.py`（**29 条**）<br>`backend/app/tests/integration/test_v15_rule_01_rule_lifecycle.py`（**9 条**） |
| 交付物 | `Harness/changes/2026-12-23-v15-rule01/deliverables/rule-templates.json`（采购决策表模板） |
| 归档 | `Harness/changes/2026-12-23-v15-rule01/`（六件套 + `tools/migration_drill.sh`） |

## 4. 四类规则边界结论

固定日 **2026-12-14**、单位件（详见 `verification.md §5`）：

| 边界 | 结论 | 证据 |
|---|---|---|
| **等于当天不判逾期** | ✅ D2（承诺日 = 12-14）⇒ `DUE_TODAY`，**不是** `OVERDUE` | 集成 C02 + 单测 `test_c02_today_due_row_is_never_overdue` |
| **关闭行排除** | ✅ D7 ⇒ `CLOSED_EXCLUDED`，不进逾期集 | 集成 C02 + 单测 `test_c02_closed_and_missing_date_are_not_overdue` |
| **缺日期标异常** | ✅ D4 ⇒ `MISSING_DATE`（HIGH），**单列不并入逾期** | 同上 |
| **收齐** | ✅ D3 ⇒ `SETTLED`（未交量 = 0） | 同上 |

**命中对账**：组织 A = **2 行 60 件**；追问甲 = **1 行 30 件**；
A+B = **3 行 140 件** ⇒ 与权威口径 `overdueQty` **逐档相等**
⇒ **没有**第二套逾期算法。

**任务书后三步真值**（本包补充 C10）：同日 D1 再收 30 ⇒ A 只剩 D6 的 30 件；
撤 B ⇒ 不泄露旧 140 件；等量调整但行级结果改变 ⇒ 行级 `openQty` 实际值随之改变。

## 5. 未覆盖 / 越线项（如实登记）

| 项 | 归属 | 说明 |
|---|---|---|
| 规则集迁入 **INT-02 草稿层**（单一写入口） | **C 线**（INT-02） | INT-02 的 `KIND_*` / `_resolve` / DB CHECK / manifest 形状**三处硬编码白名单** ⇒ 需 C 线放开 kind。⇒ §6 接口需求 |
| 「**历史引用可按权查看**」「撤权后历史重验」 | **A 线 INT-03 / D 线 INT-07** | 本包**只引用既有证据**，**未新增验证** ⇒ 不计入本包验收 |
| 「**不同实例**结果一致」的**容器级**验证 | 部署批次 | 本包用**两个进程内 registry 实例 + 真实 `pg_notify` `LISTEN`** 覆盖；多副本端到端需部署环境 |
| 「**真实模型**端到端问答回放」 | **A 线 INT-03** | 本包只做**判定层**，不涉及模型 |
| **采购催交 / 审批 / 任务创建 / ERP 写回** | **不做**（by design） | 任务书明示「采购只读，禁止真实催交…和 ERP/SRM 写入」⇒ 本包**只判定不执行** |
| `unified_semantic_query.py`（INT-01） | **登记不改** | 本包只做**规则判定层**，不改任何查询口径；其 `overdueOnly` 是**参数透传**，非采购逾期算法 ⇒ 无第二套口径 |
| `feature_rule_*`（既有特征规则） | **复用模式不改** | 本包**复用**其注册表模式（warmUp / 精确失效 / 写事务内 `pg_notify`），**零改动**其行为与求值器 |

## 6. 交出去的**接口需求**（需主控裁决 / 下游接线）

1. **给 C 线（INT-02）**：业务规则集若要进「单一草稿写入口」，
   需 INT-02 放开 `draft_manifest.KIND_*` / `draft_change_service._resolve` /
   DB CHECK `ck_business_rule_change_target_kind` ⇒ **本包不擅自改 C 线契约**。
2. **给 A 线（INT-03）**：本包交付「规则判定层」的**命中解释**结构
   （`hit.traces`：field / operator / expected / actual / **source**），
   可直接作为问答链的「判定来源」引用。
3. **给 APP-01**：规则**选择器**（按 code + 有效期区间挑版本）
   的入口是 `BusinessRuleRegistry.resolve(code, at)` ⇒ APP-01 取选择器时用此入口。
4. **给 ONT-08**：本包只交**候选**（`deliverables/rule-templates.json` 的决策表模板），
   不代 ONT-08 做发布。
5. **给 B 线 INT-08**：**本包新增 2 个测试文件（1 个 integration）⇒ 需重算 CI 基线**
   （见 §8）。

## 7. ⚠️ 迁移号**顺延**登记（**合并前必读**）

| 项 | 值 |
|---|---|
| 本包迁移（**交付态**） | `0228_v15_rule01_decision_table.py`（`revision="0228"` / `down_revision="0227"`） |
| **冲突** | 并行 **CHAT-01** 包也占用 `0227` ⇒ 两者都合并会产生**双 head** |
| **主控已定处置** | **CHAT-01 先合**（PR #295）；**本包顺延为 `0228`**，`down_revision = "0227"` |
| **本包动作** | 按 0227 完成开发与本地验证（本地单 head 才能跑演练）⇒ **交付前已由主控顺延为 0228 并 rebase 到含 0227 的 main** |
| **改号范围** | `revision` / `down_revision` 两行 + 文件名 + 归档里的编号引用 |
| **对演练结论的影响** | **无**（只改编号，迁移内容与可逆性不变）⇒ `verification.md §3` 结论**仍然成立** |

⇒ **交付时的迁移号是 0228**（`down_revision="0227"`）；迁移内容未变 ⇒ 演练结论不变。

## 8. CI 基线

- **未修改** `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv`。
- **本包新增测试文件清单（2 个）**：
  - `backend/app/tests/integration/test_v15_rule_01_rule_lifecycle.py`
  - `backend/app/tests/unit/test_v15_rule_01_decision_table.py`
- ⇒ **需重算基线**（integration 分片按**排序后下标 mod 4** 切 ⇒ 新增 integration
  文件会使其后所有文件归属**轮转一位**）⇒ 交 **B 线 INT-08** 在本批全部新增
  文件合并后**统一重算一次**（本包**不自行改分片**）。
  `unit/` 分片是**路径 sha256 哈希** ⇒ 新增 unit 文件**不**移动其它文件归属。

## 9. 纪律自查

| 项 | 状态 |
|---|---|
| 未改 `baseline.csv` | ✅ |
| 未触碰生产 | ✅（无部署、无发版、无生产连接；迁移演练只跑 `qa_metadata_test_v152b_drill`） |
| 未代签 G1～G5 | ✅ |
| 数字未知写 `unknown` | ✅（生产相关数字全部 `unknown`） |
| 未用删除历史 / 关闭测试规避问题 | ✅（无 `skip` / `xfail`；未删任何用例；回退走归档式，**不删历史版本行**） |
| 未修改其他线的契约 | ✅（A / C / D 线全部**只登记**为接口需求；INT-01 / INT-02 / 特征规则**只复用**） |
| 采购只读边界 | ✅（**不实现**任何催交 / 审批 / 任务创建 / 发送 / ERP 写回；本包只判定不执行） |
| 未 push / 未开 PR / 未合并 | ✅（仅本地 commit） |
| 迁移号顺延（**主控统一改号**） | ✅（交付态 = **0228**，`down_revision="0227"`，见 §7） |
