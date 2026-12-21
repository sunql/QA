# V1.4 缺口修复线 2 · 结论（summary）

- **日期**：2026-12-21
- **分支 / 基线**：`fix/v14-gapfix2` / `58b3d15c`
- **一句话**：把两个**已登记未关闭**的缺口做到底 ——
  `UNIT_GROUPING` 从「登记」变成「结构上不可能再犯」；
  术语字典从「写入即发布」变成「候选隔离 + 待审可见 + 确认入口留好但默认不开放」，
  **但不代签、不代发布**。

## 1. 两项缺口各自的结论

| 缺口 | 结论 | 依据 |
|---|---|---|
| **`UNIT_GROUPING`（单位隔离）** | ✅ **关闭**（技术侧） | ① 绑定**能**承载单位（复用既有 `procurement_property_binding`，**未新建权威表**）；② 缺单位属性 ⇒ **fail-closed**（422 + `BINDING_MISSING_UNIT`，不猜、不静默加总）；③ 单位不一致 ⇒ 汇总 / 供应商分组 / 明细**一律按单位分开**，多单位时**不给跨单位总量**；④ 单位一致 ⇒ 汇总照旧并标出单位；⑤ 种子对缺单位属性 **fail-fast**；⑥ ONT-04 受控实例查询**委托同一判定**（判定单份，不两套漂移） |
| **术语候选 / 待审流程** | ⚠️ **技术底座关闭；治理口径仍待裁决** | ① 迁移 `0222` 补状态机 + 版本 + 生效窗口 + 评测编号 + 留痕；② **候选隔离是结构性的**（prompt 只渲染已确认且在生效窗口内的词条 ⇒ 确认前候选**根本没有进 prompt 的路径**）；③ 待审队列**限 admin**（普通用户看候选会当结论）；④ 确认 / 拒绝 / 回滚入口**留好但默认不开放**（`ENABLE_TERM_DICTIONARY_REVIEW` 默认关）；⑤ 确认**必须**绑定评测编号；⑥ 版本 / 回滚：新版确认后旧版 `SUPERSEDED`，回滚恢复旧版；⑦ **既有 admin 直写语义保持不变** |

## 2. 明确**没有**做的事（不代签）

- 未创建任何术语候选、**未发布**任何术语；ONT-06 建议的「逾交未交齐」只作为
  **归档里的候选模板**（`candidate-template.json`）存在，**未入库、未进 prompt**；
- 未代替 G1 / G2 / G3，未代替 P1-09 批准（P1-09 `approvedCount=0` 仍是硬阻塞）；
- 未把模拟结果计入 G3；未知一律写 `unknown`（生产侧单位属性 / 绑定现状 = **unknown**）；
- 未部署、未连生产、未写生产任何行、未催交 / 未发送 / 未 ERP 写回；
- 未 push、未开 PR、未合并。

## 3. 落地清单（文件）

| 类别 | 文件 |
|---|---|
| 新增生产模块 | `backend/app/services/procurement_unit_capability.py` |
| 新增迁移 | `backend/alembic/versions/0224_term_dictionary_review.py`（`revision=0224` / `down_revision=0223`；链 `0224→0223→0222→0221` 单 head。⚠️ 0222 归 P1-08、0223 归接线消费线 ⇒ **需那两条线先合入后 rebase 再跑全套**） |
| 改生产代码 | `pending_delivery_query.py` / `pending_delivery_rows.py` / `object_instance_query.py` / `object_instance_service.py` / `term_dictionary_service.py` / `api/v1/term_dictionary.py` / `domain/models.py` / `domain/schemas.py` / `schemas/object_knowledge.py` / `services/messages_zh.py` / `config.py` / `scripts/seed_procurement_bindings.py` |
| 新增测试 | `unit/test_v14_gapfix2_unit_capability.py`（13）+ `integration/test_v14_gapfix2_unit_isolation.py`（6）+ `integration/test_v14_gapfix2_term_dictionary_review.py`（8） |
| 改既有测试 | `unit/test_v14_ont04_query_contract.py` / `unit/test_pending_delivery_contract.py` / `integration/_v14_ont04_support.py` / `integration/_v14_ont06_fixture.py` / `integration/test_pending_delivery_summary_api.py` / `integration/test_seed_procurement_bindings_api.py` / `integration/test_governance_write_route_auth.py` |

## 4. 风险与后续

1. **生产 fail-closed 风险（最高）**：待到货 / ONT-04 现在**要求**订单行绑定带单位属性；
   生产本体若没有单位属性 ⇒ 这两个面会 422。⇒ **发版前必须先补本体单位属性**
   （待裁决 D5），否则要么先补、要么明确接受该面不可用。
2. **并行线冲突**：与缺口修复线 1 同基线并行，改了同名文件 ⇒ 合并需人工解冲突
   （见 `rollback.md` §4）。
2b. **迁移号编排**：本包用 `0224`（0222 = P1-08 PR #270；0223 = 接线消费线）⇒
   **本分支不能单独 `alembic upgrade head`**（链缺号）⇒ 必须在那两条线合入后 rebase 再跑全套；
   本地验证用的是**临时占位迁移**（未提交，见 `verification.md` §6）。
3. **CI 基线**：新增 **2 个 integration 测试文件** ⇒ **需重算 CI 基线**（P0-06 T01）。
4. **治理待裁决 6 条**（`tasks.md` §3）：谁能确认 / 既有直写是否降级 / 评测编号口径 /
   候选提交权限 / 生产单位属性 / 其它聚合面的分单位口径。
5. **ONT-06 其它 3 条 gap**（ORG_KEY / CLOSED_EXCLUSION / NO_DATE_ANOMALY）由线 1 关闭；
   本包基线上它们仍是「未关闭」态 ⇒ 合并两条线后才算全闭合。

## 5. 归档

`Harness/changes/2026-12-20-v14-gapfix2/`：
`baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md`
\+ `candidate-template.json`（候选口径模板，**未提交**）。

## 6. 与 #269 的合并解冲突（2026-12-21 rebase 到 `cde0237b`）

- **rebase 冲突**：8 个文件（`pending_delivery_query.py` / `object_instance_query.py` /
  `_v14_ont06_fixture.py` / `seed_procurement_bindings.py` + 4 个测试夹具）⇒
  **逐个按语义解**，不是文本取舍；详细清单见 `tasks.md` §6。
- **两边语义都保住的形态**：
  - #269 的**采购口径**（来源→组织→订单行分组、关闭行排除、无日期单列、
    缓存新鲜度、撤权历史重验）**原样保留**；
  - 本包的**单位口径**（缺单位 ⇒ 422 `BINDING_MISSING_UNIT`；单位不一致 ⇒
    按单位分开 + `openQty=null` + `mixedUnits=true` + `byUnit` 分桶；单位一致 ⇒
    汇总照旧并标出单位）**在 #269 的骨架上重新落地**（SQL builder 已迁到
    `pending_delivery_sql.py` ⇒ 单位维度落到该文件；装配层落到 `pending_delivery_query.py`）；
  - **能力判定最终形态 = 并列两套闸门**：`_requireCapabilities`（#269：组织/状态/来源）
    + `_requireUnitCapability`（本包：单位）⇒ 缺哪一项**分别**可识别，原因码互不遮蔽；
    单位判定仍是**单份**（`procurement_unit_capability`），两个面都调它。
- **缺口台账合流**：#269 的 `BINDING_GAPS`（只剩 `UNIT_GROUPING`）+ `RESOLVED_GAPS`
  ⇒ 本包把 `UNIT_GROUPING` **移入 `RESOLVED_GAPS`**（附关闭信息，原始登记原文保留）
  ⇒ **五条缺口全部关闭**（ONT-06 真值用例改为断言「缺口表为空 + 五条都在已关闭表」）。
- **迁移号**：main 已有 **0222**（#270）；**0223**（#271 接线消费线）**未合入** ⇒ 本包保持
  `0224` / `down_revision="0223"`；本地用**临时占位迁移**（未提交、已删）跑通链。
- **未 push / 未开 PR / 未合并**；rebase 后新增 1 个提交（合流适配）。
