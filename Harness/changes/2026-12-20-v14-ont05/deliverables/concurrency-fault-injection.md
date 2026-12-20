# 并发与故障注入脚本说明（C07 / C08 / C10）

## 注入点（仅进程内 monkeypatch，不经 API 暴露）

| 注入点 | 位置 | 用途 |
|---|---|---|
| `CLAIM_BARRIER` | `backend/app/services/ont05_execution_service.py` | 两个独立 HTTP 客户端在 `UPDATE ... WHERE status='DRAFT'` 抢占前同步（`arrived==2` 才释放；串行执行会 5s 超时 ⇒ 测试失败，禁止串行冒充并发） |
| `TEST_AFTER_CLAIM_HOOK` | 同上 | 事务 1 提交 `CLAIMED` 后抛错 ⇒ 模拟「抢占后中断」；意图保持 `CLAIMED` |
| `TEST_AFTER_COMMIT_HOOK` | 同上 | 事务 2 提交 `COMMITTED` 后抛错 ⇒ 模拟「提交后丢响应」；库内已落模拟结果 |
| 直接 DB 停用能力 | `C10` 用例另一会话 `UPDATE ont05_capability SET status='DISABLED'` | 绕过 API 失效路径，验证旧缓存 / 旧链接不能绕过最终执行点复查 |

## 绑定用例

| 场景 | 节点 |
|---|---|
| 两会话同意图并发（一条结果、一次处理、重复方查回同一结果） | `app/tests/integration/test_v14_ont05_idempotency.py::test_c07_两会话同意图并发只产生一条结果且处理器仅调用一次` |
| 提交后丢响应，换 requestId 查回原 simulationId | `...idempotency.py::test_c08_提交后丢响应换requestId查回原结果不重复执行` |
| 抢占后中断 + 禁用动作 + 恢复（BLOCKED，无新执行） | `...idempotency.py::test_c10_抢占后中断再禁用动作恢复时不执行且可核查` |
| 抢占后中断 + 状态不可证明（FROZEN，不盲重试） | `...idempotency.py::test_c10_抢占后状态不可证明时冻结待核查不盲重试` |

## 复跑脚本

见同目录 `run_concurrency_fault_injection.sh`（串行锁 + 独立测试库 + 真 PG；执行前检查僵尸 pytest）。
