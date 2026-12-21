# tasks · 绑定补组织/状态键

| # | 任务 | 状态 | 节点 |
|---|---|---|---|
| T1 | recon：组织/状态/单位三类能力在既有绑定机制里能否承载 | ✅ | `summary.md` §A（`COM_CODE`/`PO_UOM` 生产已存在） |
| T2 | 三类能力**一次判定**、原因码互不遮蔽 | ✅ | `unit/test_v14_binding_orgkeys.py::TestAggregatedCapabilityResolution`（8 例） |
| T3 | 候选名单扩展 + 顺序敏感（向后兼容） | ✅ | `unit/…::TestCandidateNameOrdering`（5 例） |
| T4 | 单位码单一来源（不另抄） | ✅ | `unit/…::test_unit_reason_codes_come_from_the_unit_module` |
| T5 | 待到货工具面接线（保持既有错误形状） | ✅ | `pending_delivery_sql` / `pending_delivery_query`；既有 199 例回归 |
| T6 | ONT-04 受控实例查询面接线（503 形状） | ✅ | `object_instance_query.resolveInstanceBindingCapabilities` |
| T7 | 通用 JOIN 构形兜底**不扩张**未登记能力 | ✅ | `_receiptJoin` 兜底 → `_requireQueryCapabilities`（催货面 6 条红已修） |
| T8 | 归档与复跑记录 | ✅ | 本目录六件套 |
