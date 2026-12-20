# ONT-06 → P1-10 交接：采购内部只读结果（同快照）

- **快照/基线**：`e8a82983`（`feat/v14-ont-06`）；本包无生产代码改动
- **数据快照**：D1–D7@工厂当地日期 `2026-12-14`（`evidence/fixture-truth.json`）
- **身份**：`ont06-a`（A）/ `ont06-ab`（A+B）/ `ont06-none`（无采购权限）
- **文档版本**：`fixtures/fixture-versions.json`（PDF v1/v2、Excel 附表 v1/v2 + 定位）
- **条款文本**：v1 第 1 页第二条（逾期判定）；v1/v2 条款仅口径、不虚构处罚
- **真值与现测**：`order-clause-reconciliation.md` / `evidence/reconciliation.csv`

## 1. 可复用给 P1-10 的内部结果（REST/MCP 对照用同一快照）

| 问题 | 身份 | 真值预期 | 内部确定性端点实测 | 备注 |
|---|---|---|---|---|
| 截至今天哪些订单逾期未交齐？ | A | 2 行 60 件（D1、D6） | 3 行 80 件（含 D7） | 绑定缺口（不改预期） |
| 只看供应商甲 | A | 1 行 30 件（D1） | 1 行 30 件（D1） | 一致 |
| 切 A+B | A+B | 3 行 140 件（D1+D5+D6） | 4 行 70 件 | 跨组织同号碰撞 + D7 |
| 同日 D1 补收 30 后同参再问 A | A | 仅 D6 30 件（D1 交齐 0） | 未清缓存仍旧值 30（缺口） | 清缓存=0，复原=30 |
| A+B 回答后撤 B 再读 | A+B | 仅 A 或拒绝 | 新查询仅 A；**历史会话仍含旧 B/140** | 历史未重验缺口 |

## 2. 协议无关事实（供 REST/MCP 对照）

- 只读入口响应只有任务引用字段（`runId/status/stepsUrl/conversationId/resumed`），
  不提供业务执行动作；
- 写到业务表/队列/外发的探针增量均为 0（`evidence/zero-write-proof.json`）；
- 超时只发 `copilot_error(errorType=timeout)`，不伪装成功（`evidence/timeout-proof.json`）。

## 3. 未交付/阻塞（P1-10 侧注意）

- P1-08 采购只读应用**未交付** ⇒ 生产应用真值 **unknown**（不能写 0）；
- G1/G2 未签署 ⇒ 本交接仅**内部证据**，不替代 G4 双应用对照/签署；
- 与 P1-10 共用文件责任人未约定前，本包不改 P1-10 文件/路由/迁移。
- 缺口：见 `gap-ticket.md`、`p1-09-failed-samples.jsonl`、`rollback.md` §3。
