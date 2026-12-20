# 零外发 / 零真实业务副作用证据

## 证据来源

| 证据 | 路径 / 节点 | 观察 |
|---|---|---|
| 探针实现 | `backend/app/tests/_ont05_probe.py` | 13 张真实业务表计数快照 + HTTP/urllib/ERP-SRM/工作流命令外发拦截 |
| 探针自检 | `test_v14_ont05_sandbox.py::test_t01_探针本地替身可检测违规外发与业务增量` | 本地替身外发被记录、增量被检出（PASS） |
| 沙箱验收 | `test_v14_ont05_sandbox.py`（19 passed） | 15 处零增量断言全部 PASS |
| 幂等/并发/恢复 | `test_v14_ont05_idempotency.py`（7 passed） | 7 处零增量断言全部 PASS |
| C11 专例 | `test_v14_ont05_idempotency.py::test_c11_合法沙箱执行_A可见脱敏时间线_B不可见且零外发` | 模拟结果仅 1 条 `ont05_simulation_result`；真实表零增量；外发尝试 0 |
| C12 专例 | `test_v14_ont05_sandbox.py::test_c12_采购入口与采购动作直调全部在处理前拒绝` | `procurement_chase_draft` = 0；`ont05_simulation_result` = 0；处理器调用 0；外发 0 |
| 抓取证据 | `deliverables/evidence-capture.json` | 隔离测试库实跑 C6/撤销/禁用样例（`env.APP_ENV=test`）；采集结束真实业务表计数：`procurement_chase_draft=0`、`procurement_chase_line=0`、`procurement_rfq_draft=0`、`workflow_instance=0`、`workflow_outbox=0`、`business_command=0`、`audit_log=0` |

## 结论

- 本包所有执行路径只写隔离表：`ont05_*`（模拟账本 `ont05_simulation_result`、隔离审计 `ont05_sandbox_audit` 等）。
- **未**创建采购草稿、真实工作流、催交单、消息、履约任务或 ERP/SRM 请求；**未**写真实 `audit_log` / `audit_outbox`。
- 探针未发现任何外发尝试或真实业务表增量。
- 未部署生产、未放行生产流量、未对外发送/催交/ERP 写回。
