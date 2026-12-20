# ONT-05 探针报告（T01 / T02 / T08）

## 探针实现

- 位置：`backend/app/tests/_ont05_probe.py`
- 覆盖的真实业务表计数（执行前保存，执行后逐一比对）：
  `procurement_chase_draft` / `procurement_chase_line` / `procurement_chase_decision` /
  `procurement_rfq_draft` / `procurement_rfq_decision` /
  `workflow_definition` / `workflow_instance` / `workflow_step` / `business_command` /
  `approval_task` / `workflow_outbox` / `audit_outbox` / `audit_log`
- 外发拦截（记录尝试并抛 `ONT05_PROBE_OUTBOUND_BLOCKED`，不真连网）：
  - `httpx.AsyncHTTPTransport.handle_async_request`（应用侧异步 HTTP；**不**拦截测试自身 `ASGITransport`）
  - `httpx.HTTPTransport.handle_request`（同步 HTTP）
  - `urllib.request.urlopen`
  - `SimulatedErpSrmAdapter.sendChase` / `sendRfq`（ERP/SRM 命令端口）
  - `SimulatedCommandHandler.execute` / `compensate`（工作流命令外发）
- 处理器计数：`app/services/ont05_simulation.py::simulationProcessor.calls`（断言 0 或恰为 1）。
- 隔离测试账本计数：`ont05_simulation_result`（断言 0 或 1）。

## 探针自检（本地替身）

节点：`app/tests/integration/test_v14_ont05_sandbox.py::test_t01_探针本地替身可检测违规外发与业务增量`

- 本地替身调用 `urllib.request.urlopen("http://127.0.0.1:9/ont05-probe-selftest")` ⇒ 被探针拦截并记入
  `networkAttempts`（断言 `startswith("urllib:")`）。
- 本地替身构造 `{procurement_chase_draft: 0} → {procurement_chase_draft: 1}` 增量 ⇒ `countDiff` 检测出 diff。
- 结果：**PASS**（探针自身可检测违规调用）。

## 零增量断言覆盖

- `test_v14_ont05_sandbox.py`：15 处 `probe.assertZeroRealDelta(...)`（覆盖 C01–C06、T03、T04、C12 非沙箱/采购；
  C12 总开关 404 不执行处理；T01 自检为本文件例外）。
- `test_v14_ont05_idempotency.py`：7 处 `assertZeroRealDelta(...)`（C07–C11 全部 7 个节点）。
- 每个断言都同时校验：
  1) 真实业务表计数逐表零变化；
  2) `networkAttempts` / `outboundAttempts` 为空；
  3) `simulationProcessor.calls == 预期（0 或 1）`；
  4) `ont05_simulation_result` 条数 == 预期（0 或 1）。
- 执行结果：全部 **PASS**（见 `verification.md`）。

## 已知边界（如实披露）

- 探针覆盖 HTTP 客户端 + 命令端口 + 真实业务表；**未**对原始 `socket.connect` 做全局拦截（会干扰 PG 驱动）。
  任务书要求的外部写链路（ERP/SRM、工作流命令、采购发送、HTTP 客户端）均已覆盖。
- 生产环境计数未采样（`unknown`，不写 0）。
