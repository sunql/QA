# V1.4 缺口修复线 2 · 任务对照（tasks）

- **日期**：2026-12-21
- **分支 / 基线**：`fix/v14-gapfix2` / `58b3d15c`（= 当时的 main）
- **范围**：关闭 V1.4 第六/七批**已登记但未关闭**的两个功能缺口：
  ① `UNIT_GROUPING`（单位隔离）；② 术语字典的候选 / 待审技术侧流程。
- **不代签**：不代 G1/G2/G3、不代 P1-09 批准、不发布任何术语。

## 1. 缺口 → 处置对照表

| 编号 | 缺口（登记出处） | 现状事实（基线） | 本包处置 | 结论 | 验收节点 |
|---|---|---|---|---|---|
| **GF2-01** | `UNIT_GROUPING`：绑定无单位属性，SQL 直接对数量求和（ONT-06 `evidence/binding-gaps.json` / `evidence/fixture-truth.json`；ONT-06-fix `tasks.md` `OUT-02` 登记为未关闭） | 绑定表**能**承载单位（本体属性 → 物理列，`procurement_property_binding`），但采购只读查询**不判单位**：待到货汇总 `SUM(OPEN_QTY)` 跨组织跨单位直接相加 | ① 新增**唯一一份**单位能力判定 `app/services/procurement_unit_capability.py`（与 ONT-04 组织/状态判定同构）；② 缺单位属性 ⇒ **fail-closed**（422 + `details.reason=BINDING_MISSING_UNIT`，不猜、不静默加总）；③ 单位不一致 ⇒ 汇总 / 供应商分组 / 明细**一律按单位分开**，多单位时**不给跨单位总量**（`openQty=null` + `mixedUnits=true` + `byUnit` 分桶）；④ 单位一致 ⇒ 汇总照旧并标出单位 | ✅ **关闭**（结构上不再可能跨单位加总） | `app/tests/unit/test_v14_gapfix2_unit_capability.py`（13 用例）+ `app/tests/integration/test_v14_gapfix2_unit_isolation.py`（6 用例） |
| **GF2-02** | 种子可能产出「能算但口径错」的行（`seed_procurement_bindings` 无单位校验） | 种子只校验「工具必需属性」；单位属性缺了也会「补录成功」，工具一调就 422 | 种子新增 `_assertUnitPropertyBound`：**缺单位属性当场失败**（点名缺什么 + 该补本体哪个属性），只对数量口径类（订单行）生效 | ✅ **关闭** | `test_v14_gapfix2_unit_isolation.py::test_seed_fails_fast_when_unit_property_missing` |
| **GF2-03** | ONT-04 受控实例查询与待到货**同一口径**（ONT-04 `object_instance_query.py` 委托同一能力判定） | ONT-04 的汇总同样是 `SUM(OPEN_QTY)`，且此前**不判单位** | ONT-04 委托**同一份**单位判定（`resolveInstanceBindingCapabilities`）：缺单位 ⇒ `InstanceQueryUnavailable(BINDING_MISSING_UNIT)`（503 面）；汇总**按单位分组**返回，多单位时数量字段为 `null` + `mixed_units=true` + `by_unit` 分桶 | ✅ **关闭** | `test_v14_ont04_query_contract.py`（新增 2 例）+ ONT-04 集成回归 |
| **GF2-04** | 术语字典无「候选 → 待审 → 授权确认 → 发布」状态机，无版本 / 生效日 / 回滚 / 评测编号绑定（ONT-06 `gap-ticket.md` §2；验收矩阵 C11 / T07 / E10） | `term_dictionary` 只有 admin 直写（`POST /api/v1/term-dictionary` 挂 `requireAdmin`），**写入即进 NL2SQL 计划 prompt** = 未经确认即发布 | ① 迁移 **0222**：状态机（`APPROVED` / `PENDING_REVIEW` / `REJECTED` / `SUPERSEDED`）+ `version` + `effective_from/to` + `evaluation_ref` + 提交 / 确认留痕 + 顶替链；唯一键 `term` → `(term, version)`（回滚要能并存历史版本）；② **候选隔离**：`buildDictionaryText` 只渲染**已确认且在生效窗口内**的词条 ⇒ 确认前候选**结构上**不进 prompt；③ 待审队列 `GET /term-dictionary/candidates`（**限 admin**：普通用户看候选会当结论）；④ 确认 / 拒绝 / 回滚入口**留好但默认不开放**（`ENABLE_TERM_DICTIONARY_REVIEW` 默认关）；⑤ 确认**必须**绑定评测编号；⑥ 版本 / 生效日 / 回滚：新版确认后旧版 `SUPERSEDED`，回滚恢复旧版 | ⚠️ **技术底座关闭**；**「谁能确认」等治理口径仍待裁决**（见 §3） | `app/tests/integration/test_v14_gapfix2_term_dictionary_review.py`（8 用例） |
| **GF2-05** | 既有 admin 直写路径的语义 | `POST /api/v1/term-dictionary` = 建了就生效 | **保持不变**（未改写口语义、未加开关、未改返回形状）；候选流程是**新增的受治理路径** | ⏸ **保持现状**（是否降级为「建了也要审」= 待裁决项 D2） | `test_v14_gapfix2_term_dictionary_review.py::test_legacy_direct_write_keeps_publishing_immediately` |
| **GF2-06** | P1-09 正式批准题 = 0（`2026-12-17-v14-a04/approved-manifest.json`）；G2 未签署；P1-08 未开工 | 无授权人确认 ⇒ 不得代签 | **不代签、不代发布**：本包**未**创建任何术语候选、**未**发布任何术语；确认入口默认关闭 | ⛔ **真实阻塞**（不在本包） | — |
| **GF2-07** | 生产侧本体是否已有单位属性（`source_column`） | **unknown**（生产绑定现状未知） | 查询层 fail-closed（缺单位 ⇒ 422）+ 种子 fail-fast（点名要补哪个本体属性）⇒ 缺口**响亮**而不是静默算错 | ⚠️ **需运维动作**（生产发版前补本体单位属性，否则待到货 fail-closed） | — |
| **GF2-08** | 其它聚合面（**到货跟踪** / **催货回查** / KPI / 看板）的跨单位口径 | `delivery_tracking_sql.py` 同样 `SUM(OPEN_QTY)` 且无单位维度；催货回查面（`procurement_chase_lookup.py`）同理 | 本包**未扩张**：只覆盖**已登记**缺口所在的待到货面 + 同口径的 ONT-04 受控实例查询；催货回查面的 SQL 差异已在该模块 docstring 里**如实写明**（不再是「逐字一致」） | ⏸ **未登记**（登记为观察项，见 §4 待观察） | — |

## 2. 与 ONT-06 归档的逐条对照

| ONT-06 登记项 | 出处 | 本包结论 |
|---|---|---|
| `UNIT_GROUPING` | `evidence/binding-gaps.json`、`evidence/fixture-truth.json` | ✅ **关闭**：`BINDING_GAPS` 条目加 `status=CLOSED` + `closedBy`（**保留原始登记原文不改写**） |
| `ORG_KEY` / `CLOSED_EXCLUSION` / `NO_DATE_ANOMALY` | 同上 | ⛔ 不在本包范围（由 ONT-06 缺口修复线 1 关闭）；本包基线仍是「未关闭」态 |
| `REVERSAL_REPRESENTATION` | 同上 | ℹ️ 可表示（D6 60 + (-10) = 50），无缺口 |
| C11 / T07 / E10「术语缺失 · 待审 · 确认后重放」 | `gap-ticket.md` | ⚠️ **部分关闭**：候选 / 待审 / 版本 / 回滚 / 评测编号的**机制**已就绪；**确认与发布仍阻塞**（P1-09 `approvedCount=0`、无授权人、G2 未签）⇒ 本包**未**提交 ONT-06 建议的那条候选（「逾交未交齐」），只把口径示例写进归档待人提交 |
| C03 / C04 / C07 / C10 | ONT-06-fix `tasks.md` | ℹ️ 由缺口修复线 1 关闭；本包**未触碰**其口径（仅共用绑定能力判定这一层） |

## 3. 待业务 / 治理裁决清单（**本包不代签**）

| 编号 | 谁需要决定 | 决定什么 | 缺决定时的行为（本包默认） |
|---|---|---|---|
| **D1** | 术语治理责任人（业务 + 治理） | **谁能确认 / 发布术语**（角色 / 岗位 / 是否需双人） | 确认 / 拒绝 / 回滚入口**默认关闭**（`ENABLE_TERM_DICTIONARY_REVIEW` 未开 ⇒ 422 + `ENABLE_TERM_DICTIONARY_REVIEW` 文案）；当前实现的角色要求是 admin（沿用既有写门禁），**不代表已裁决** |
| **D2** | 术语治理责任人 + NL2SQL 计划面 owner | 既有 admin 直写路径是否**降级**为「建了也要审」（即写入不再直接进 prompt） | **保持既有语义**（直写 = 建了就生效）⇒ 「未经确认即发布」的口子**仍然存在**，只是新增了受治理路径 |
| **D3** | 评测 / 质量责任人 | 确认发布时的**评测编号**由谁给、什么口径（题库编号？回归批次？ONT-06 C11 用例号？） | 技术侧强制「确认必须带非空 `evaluationRef`」，但**编号来源与口径未裁决** ⇒ 无人给编号就确认不了（fail-closed） |
| **D4** | 术语治理责任人 | 候选**提交**是否开放给非 admin（业务人员提候选 vs 仅管理员提） | 与既有写门禁一致：**admin** 才能提交候选 |
| **D5** | 本体 / 数据责任人 + 运维 | 生产本体是否补「单位」属性（`source_column` = 订单行表的单位列），以及该列的**权威口径**（标准单位？行单位？换算关系？） | 查询层 fail-closed（422 `BINDING_MISSING_UNIT`）+ 种子 fail-fast ⇒ **不补就报错**，不会算错 |
| **D6** | 采购业务 owner | 「不同单位不直接加总」在**催货单 / KPI / 看板**上的口径（是否也要分单位汇报） | 本包**只**落地待到货与 ONT-04 受控实例查询两面；其它面**未登记缺口**、未改 |

## 4. 新增 / 修改文件与 CI 基线

- 新增生产模块：`backend/app/services/procurement_unit_capability.py`（单位能力判定，单份）。
- 新增迁移：`backend/alembic/versions/0224_term_dictionary_review.py`
  （`revision="0224"` / `down_revision="0223"`）。
  ⚠️ **迁移号编排**（2026-12-21 修订）：0222 归 **P1-08**（PR #270，`0222_ai_applications.py`）、
  0223 归 **接线消费线**（`fix/v14-batch47-wiring`，`0223_v14_wiring_execution_context.py`），
  ⇒ 本包用 **0224**；合并后链 = `0224 → 0223 → 0222 → 0221`（**单 head**）。
  **前置条件**：那两条线先合入 main ⇒ 本分支需 rebase 后再跑全套（见 `verification.md` §6）。
- 新增 unit 测试文件：`backend/app/tests/unit/test_v14_gapfix2_unit_capability.py`（unit 走路径哈希分片）。
- 新增 integration 测试文件（**2 个**）：
  - `backend/app/tests/integration/test_v14_gapfix2_unit_isolation.py`
  - `backend/app/tests/integration/test_v14_gapfix2_term_dictionary_review.py`
  ⇒ ⚠️ **需重算 CI 基线**（P0-06 的 T01 baseline.csv 按文件分片，新增 integration 文件会改变分片归属）。
- 触碰 CI 相关面：
  - **迁移**：`0224`（**依赖** 0222 / 0223 先合入；本地跑测试用了**临时占位迁移**，见 `verification.md` §6）；
  - `backend/app/config.py`（新增 `ENABLE_TERM_DICTIONARY_REVIEW`，**默认关**）；
  - `backend/app/domain/models.py`（`term_dictionary` 加治理字段 + 约束）；
  - `backend/app/domain/schemas.py`（读模型加治理字段 + 候选 / 确认 / 拒绝 / 回滚 DTO）；
  - `backend/scripts/seed_procurement_bindings.py`（单位属性 fail-fast）；
  - `backend/alembic/versions/0222_*.py`（迁移）；
  - 路由新增 5 条（`term_dictionary` router 已在 `main.py` / `_testapp.py` 注册 ⇒ **无需改装配**），已登记进 `test_governance_write_route_auth.py` 的写 / 读门禁清单。
- **未**触碰 `main.py` / `_testapp.py`（路由所在 router 已注册）。

## 5. 待观察（**未登记**缺口，本包按纪律不改）

| 观察项 | 事实 | 本包处置 |
|---|---|---|
| 到货跟踪概览（`delivery_tracking_sql.py`） | 同样 `SUM(OPEN_QTY)`，无单位维度 ⇒ 与待到货面**同样的潜在跨单位加总** | **未改**（未登记缺口；该面另有口径与 KPI 绑定，改动需业务裁决）→ 建议下一批登记 |
| 催货回查（`procurement_chase_lookup.py`） | 逐行回查（**不跨行加总**），但不带单位列 ⇒ 催货单上的数量读不出单位 | **未改**（未登记缺口）；已把该面与待到货面的 SQL 差异**如实写进模块 docstring**（不再声称「逐字一致」） |
| KPI / 看板口径 | `kpi_*` 相关聚合面未做单位维度 | **未改**（未登记缺口） |

## 6. 与 #269（ONT-06 缺口修复线 1）的合并解冲突（2026-12-21 rebase）

- **背景**：#269（`7ef00c4c`）与 #270（`081c25c8`）已合入 main（基线 `cde0237b`），
  与本包改的是**同名文件** ⇒ 语义交织，不是纯文本冲突。
- **处置**：先 `git rebase --abort`（协调者的试跑停在第一个提交），再
  `git rebase origin/main` → 8 个文件冲突 → **逐个按语义解**（下表）→ 复测。

### 6.1 逐文件冲突清单与解法

| 冲突文件 | #269 侧（HEAD） | 本包侧 | 解法 | 两边语义都保住的证据 |
|---|---|---|---|---|
| `app/services/pending_delivery_query.py` | SQL builder 拆到 `pending_delivery_sql.py`；装配层新增无日期异常行（`missingDateLines/missingDateQty/missingDateRows`） | 单位维度：汇总按单位分桶、`openQty=null`+`mixedUnits`+`byUnit`、明细带单位、回答文案不给合并总量 | **取 #269 的装配骨架**，把单位维度**重新落到装配层**（`_unitBuckets` / `_qtyByUnit` / `_summaryByUnit`）；单位分桶**同时承载** #269 的无日期两列（数量也按单位 ⇒ 不跨单位加总） | ONT-06 四套件全绿；`summary` 字段 = #269 的 6 个字段 + 单位新增 3 个（**加性**，既有字段语义不变） |
| `app/services/pending_delivery_sql.py`（#269 **新增**，本包未冲突） | 组织 / 状态 / 来源能力闸门 `_requireCapabilities` | 单位能力闸门 | **并列两套闸门**（见 §6.2），四个数量型 builder 各自传单位能力 | 缺单位 ⇒ `BINDING_MISSING_UNIT`；缺组织 ⇒ `BINDING_MISSING_ORG_KEY`（两侧各自钉住，互不遮蔽） |
| `app/services/object_instance_query.py` | 委托 `procurement_query_utils.resolveQueryBindingCapabilities`（单一实现） | 单位能力进 `InstanceBindingCapabilities` + 汇总按单位分组 | **取 #269 的委托结构**，在其之上加单位能力（同一 dataclass 多一个字段）+ 汇总 `GROUP BY UNIT` | ONT-04 集成回归全绿；组织/状态缺失仍报原原因码 |
| `scripts/seed_procurement_bindings.py` | `REQUIRED_CAPABILITY_GROUPS_BY_CLASS`（组织 / 状态 / 来源） | 单位属性 fail-fast | **两套并存**：能力组（#269）+ `_assertUnitPropertyBound`（本包，单位专属文案与原因码） | 种子用例：缺单位 ⇒ 点名单位属性 + `BINDING_MISSING_UNIT`（不与组织键混淆） |
| `app/tests/integration/_v14_ont06_fixture.py` | 组织 / 状态 / 来源绑定；`BINDING_GAPS` 只剩 `UNIT_GROUPING`；新增 `RESOLVED_GAPS` | 单位绑定 + 缺口关闭留痕 | 取 #269 的夹具与台账结构：把 `UNIT_GROUPING` **移入 `RESOLVED_GAPS`** 并追加关闭信息（保留原始登记原文）；`ORDER_COLUMNS` 补 `UNIT` | ONT-06 真值用例断言「缺口表为空 + 五条都在 `RESOLVED_GAPS`」 |
| `test_pending_delivery_summary_api.py` / `test_seed_procurement_bindings_api.py` / `test_agent_tools_procurement.py` / `test_pending_delivery_contract.py` | 夹具补组织 / 状态 / 来源键 | 夹具补单位键 | **两侧都要**（合并保留） | 四个套件全绿 |

### 6.2 能力判定的最终形态（**并列**，不是合并进同一函数）

```
采购只读口径能力 = 两套**并列**闸门，各自原因码独立：
  ① _requireCapabilities(order, receipt)        ← #269：组织 / 状态 / 来源键
        BINDING_MISSING_ORG_KEY / _STATUS / _SOURCE_KEY
  ② _requireUnitCapability(order, receipt)      ← 本包：逐行单位
        BINDING_MISSING_UNIT / BINDING_UNIT_KEY_MISMATCH
```

**为什么并列而不是塞进 `resolveQueryBindingCapabilities`**：
1. #269 的能力闸门是**跨面**的（待到货 + ONT-04 共用），把单位塞进去 ⇒
   **所有**调用方（含**催货回查面**）都被迫要求单位绑定 ⇒ 超出本包登记范围
   （催货面是**观察项**，未登记）；
2. 并列后「缺单位」与「缺组织/状态/来源」能被**分别识别**（原因码互不遮蔽）；
3. **单位判定仍是单份**（`procurement_unit_capability.resolveUnitCapability`），
   待到货面与 ONT-04 受控实例查询**都调它** ⇒ 不会两套漂移；
4. 催货回查面**不传**单位能力 ⇒ 维持既有行为（该面未登记缺口）。

### 6.3 迁移号（rebase 后复核）

- main 现含 **0222**（#270 P1-08 的 `0222_ai_applications.py`）；
- **0223**（接线消费线 #271）**尚未合入 main**（`git fetch origin main` 复核：`cde0237b`）
  ⇒ 本包**保持** `0224` / `down_revision="0223"`（等 #271 先合）；
- 本地验证用**临时占位迁移**（0223 空迁移）跑通链：`0221 → 0222(真) → 0223(占位) → 0224(本包)`，
  `alembic heads` = **0224 (head)**；占位迁移**已删除、不进提交**。
