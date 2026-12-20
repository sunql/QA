# 回退（切回）验证 —— A02 · V1.4

> 任务书 §6：「回退验证：恢复前一适配器和独立开关，**禁止覆盖原执行记录**。」
> 总控 §5：「切换由发布负责人另行授权。两项通过后按 Chat、Agent、API 逐个评审。」

---

## 1. 回退手段

| 手段 | 内容 | 需要重启？ | 覆盖原执行记录？ |
|---|---|---|---|
| **逐入口开关** | `V14_A02_RETRIEVAL_PORT_{CHAT_SYNC,CHAT_STREAM,AGENT,API}` = `0` | **不需要**（每次调用现读） | **不覆盖** |
| **总闸** | `V14_A02_RETRIEVAL_PORT` = `0` ⇒ 四个入口一起回旧路径 | **不需要** | **不覆盖** |
| **代码回退** | 回退本包提交（`git revert`） | 需要发版 | 不覆盖（历史执行号是**数据**，不被代码回退影响） |

⚠️ **回退**只改「检索要不要走 A02 的端口契约 + 要不要计数」；
**检索实现**（`entry_adapter.retrieveEntryEvidence`）、**权限判定**、**密级闸**、
**fail-closed** 全部**不动** ⇒ 回退**不产生任何权限面变化**。

⚠️ **不覆盖原执行记录**：切回只影响**下一次**调用；已落库的
`session_message.execution_id` / `evidence.execution_id` / `session_token_usage.execution_id`
**一行都不动**（回退**不写**任何行；只影响「新检索是否走端口」）。

---

## 2. 逐入口切回记录（隔离环境实测）

产物：`rollback-drill.csv`（**实跑生成**；默认模式断言产物 == 当前行为，漂移即红）。
复跑命令：

```bash
cd backend
V14_A02_WRITE_ARTIFACTS=1 python3 /tmp/qa_pytest_lock.py .venv/bin/python \
  -m pytest -q -p no:randomly app/tests/integration/test_v14_a02_rollback_drill.py
```

| 入口 | 开关 | 版本（跑演练时的代码 SHA） | 恢复耗时（切回后首个请求） | 残余缓存 | 新旧双写 | 备注 |
|---|---|---|---|---|---|---|
| Chat 同步 | `V14_A02_RETRIEVAL_PORT_CHAT_SYNC` | `f75bfa21` | **40 935 µs** | `request-scoped-only` | **no** | 落库计数一致 `(消息 2, 查询状态 1, 证据 0)`；阶段计数 `{chat_sync:plan:1, chat_sync:answer:1}` |
| Chat 流式 | `V14_A02_RETRIEVAL_PORT_CHAT_STREAM` | `f75bfa21` | **40 772 µs** | `request-scoped-only` | **no** | 事件序 == 旧基线（13 帧） |
| Agent | `V14_A02_RETRIEVAL_PORT_AGENT` | `f75bfa21` | **14 716 µs** | `request-scoped-only` | **no** | 计数 `{agent:answer:1}`；切回后工具检索走旧路径 |
| 直接 API | `V14_A02_RETRIEVAL_PORT_API` | `f75bfa21` | **287 µs** | `request-scoped-only` | **no** | 响应体与 `x-retrieval-status` / `x-retrieval-incomplete` **逐字不变** |

> ⚠️ **恢复耗时的口径**：切回**之后第一个请求**的墙钟耗时（微秒）。
> Chat 两入口的耗时含一次完整问答（计划 + SQL + 图表 + 回答 + 落库）；
> Agent 含一次工具直调；API 只含一次只读检索（故最短）。
> ⚠️ **该列是实测值 ⇒ 每次运行都不同** ⇒ 产物的漂移守卫**不逐字比较该列**
> （只校验「> 0 且 < 60 秒」）；其余列**逐字比较** ⇒ 行为漂移即红。
> ⚠️ **version 列**同理不逐字比较：产物在代码提交**之后**入库 ⇒ 记的 SHA 必然比
> 当前 HEAD 少一个提交（它记的是「跑演练时的代码版本」）。

---

## 3. 残余缓存

| 缓存 | 位置 | 生命周期 | 切回后的影响 |
|---|---|---|---|
| 两阶段共享检索结果 | `ExecutionContext.shared["retrieval:<topK>:<keys>:<question>"]` | **请求级**（请求结束即消失） | 切回后旧路径**不读**该键 ⇒ 无影响 |
| 阶段计数 | `ExecutionContext.shared["v14_a02.retrievalCounts"]` | **请求级** | 切回后**继续计数**（计数与开关无关）⇒ 仍可回答「检索了几次」 |
| 证据收集器痕迹 | `ExecutionContext.evidenceCollector` | **请求级** | 不落库（仅内存） |
| A01 侧的统一编排缓存 | A01 归属 | 进程级 | 本包**不触碰**；旧路径不读它 |

⇒ **切回不需要失效任何缓存**（开关判定**每次调用现读**）——
`test_switch_is_read_per_call_not_cached` 断言：同一进程内 1 → 0 后**下一次**请求即回旧路径。

---

## 4. 新旧路径不得双写（核对）

| 核对面 | 方法 | 结果 |
|---|---|---|
| 结构 | `retrieveForPhase` 是**单一入口函数**：开 ⇒ 协调器内部调**一次** `retrieveEntryEvidence`；关 ⇒ 直接调**一次** ⇒ 一次检索 = 一次调用 | **不可能双写** |
| 落库次数 | 切回前后比 `session_message` / `session_query_state` / `evidence` 计数 | **一致** |
| 事件序 | 切回前后都比 `chat-event-baseline.json` | **一致**（13 帧） |
| API 响应 | 切回前后比响应体与 `X-Retrieval-*` 响应头 | **逐字一致** |
| 执行号 | 切回后新请求**另起**执行号；旧执行号**仍在库** | 未覆盖原记录 |

---

## 5. 回退后仍需保证的口径

| 口径 | 回退后是否保持 | 依据 |
|---|---|---|
| 事件顺序 / 键集 | **保持**（与旧基线逐字一致） | `test_event_order_matches_legacy_baseline_with_port_switch` |
| 计量 | **保持**（开关不参与计量路径） | `test_model_requests_match_metering` |
| 权限检查 | **保持**（端口层**不做**任何权限判定；判定仍在 `entry_adapter` / `permission`） | `retrieval_port_binding.py` docstring + A01 既有 129 passed |
| 执行号 / 幂等 | **保持**（本包不碰幂等与取号） | `test_repeated_request_does_not_duplicate_messages` |

---

## 6. 未覆盖的回退面

| 面 | 状态 | 原因 |
|---|---|---|
| 生产切回演练 | **未执行** | 本包不部署生产；切换由发布负责人在 G1/G2 通过后另行授权 |
| 「候选超时」触发切回 | **未执行** | 统一编排超时的判定在 A01 侧；本包只验「切回动作」本身 |
| 跨副本切回（多实例） | **未执行** | 本包开关是**环境变量** ⇒ 多副本需**逐副本**改环境变量 + 重启（与 A01 旁路同款口径，已在 runbook 写明） |
