# P1-03.T04 第一批（执行号写入链）验证记录

测试库：`postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test`
（`alembic_version` = `0210`，含 T03 的四个新列），`TEST_NEO4J_URI=bolt://localhost:7688`。

## 1. 新增用例（`app/tests/integration/test_p103_t04_execution_link.py`，9 passed）

| 组 | 用例 | 断言 |
|---|---|---|
| 载体语义 | `test_record_then_peek` / `test_clear_resets` / `test_later_record_overwrites` | 登记 / 读取 / 清空 / **覆盖式**（后一次执行覆盖前一次） |
| 消息行 | `test_assistant_row_carries_execution_id` | assistant 行带上执行号；**user 行不带**（执行号描述回答的执行依赖） |
| | `test_no_execution_means_unknown` | 无执行 ⇒ 执行号 NULL = 未知 |
| 证据行 | `test_evidence_row_carries_execution_id` | 证据行带上执行号 |
| | `test_evidence_without_execution_is_null` | 无执行 ⇒ NULL |
| 会话状态 | `test_query_state_carries_execution_and_fingerprint` | `last_execution_id` + `policy_fingerprint` 同时落上 |
| | `test_query_state_without_execution_is_null` | 两列 NULL = 未知 |

⚠️ 载体用例是**同步**的 ⇒ 本文件**不设**模块级 `pytestmark = asyncio`，
改在三个需要 DB 的类上单独标注（否则 pytest 会警告「标记了 asyncio 但不是
async 函数」）。

## 1b. 开发期实测到的一处**真回归**（已修 + 已钉成用例）

第一次跑回归时 `test_chat_api.py::TestChatApi::test_follow_up_query_injects_stored_context`
红了。**表面上**栈顶是 `LlmClientError: Embedding 调用失败: Connection error`
（那是 `_buildFewShot` 里被 try/except 吞掉后打印的**告警栈**，不是失败原因）；
真正的失败在更下面：

```
asyncpg.exceptions.UniqueViolationError: duplicate key value violates unique
constraint "uq_session_message_session_execution"
DETAIL: Key (session_id, execution_id)=(s1, 270aebf8-…) already exists.
```

⇒ **根因是本批自己的代码**：初版把「无号则生成」放在 `_runQueryWithRetry` 里
⇒ ContextVar 在同一任务内**跨轮存活**（生产里每个请求一个新任务，测试里
ASGITransport 两个请求在同一任务）⇒ **第二轮复用了第一轮的执行号** ⇒ 同一
`(session_id, execution_id)` 出现两条 assistant 行 ⇒ 撞 0210 的唯一键。

⇒ **修法**：生成点从「查询函数」移到「**轮**」——
`beginExecution()` 只在**本轮真正要跑查询的那一处**调用（同步单步 /
流式单步），`_runQueryWithRetry`（重试内部）**不再生成** ⇒ 同一轮复用、
下一轮另起一个号。多步口径不受影响（编排层落 run id，各步骤不覆盖它）。

⇒ **钉成用例**：`test_two_turns_in_one_session_get_distinct_execution_ids`
（同一会话两轮 ⇒ 两个不同执行号 ⇒ 两条 assistant 行都能落）。

★ 这也说明「唯一键」确实在**兜住**真实的不一致（而不是摆设）—— 若没有它，
这两条 assistant 行会带着同一个号静默落库，后面按执行号回溯就会把两轮
混成一次执行。

## 2. 回归

| 批次 | 套件 | 结果 |
|---|---|---|
| 写入链 + 既有写入点 | `test_p103_t04_execution_link` / `test_p103_dependency_contract`（T01 快照落库）/ `test_evidence_sql_hook` / `test_evidence_metric_result` | 见下 |
| chat / 多步 / 历史 / 可见性 | `test_chat_api` / `test_chat_multi_step` / `test_chat_service_state` / `test_p0_09_t02_visible_history` | 见下 |

### 开发期实测到的一处缺陷（已修）

第一次跑回归时 `test_evidence_metric_result::test_l1_match_and_success_records_metric_result`
**红了**：

```
WARNING evidence_record_service.py:198 evidence 落库失败 session_id=chat-mr-1 sql=:
  persistMetricResultEvidence() got an unexpected keyword argument 'executionId'
```

根因：`_persistBestEffort` 现在统一传 `executionId=`，而 METRIC_RESULT 的
落库函数签名没跟上。⇒ 补上（**指标结果也是数字 ⇒ 同样该带执行号**，
与任务书「数字关联执行记录」一致）。

★ 顺带暴露了一个**既有事实**：`METRIC_RESULT` 证据此前**根本没有**执行号这
一维（payload 有 `metric_code` / `period`，没有版本，也没有执行关联）⇒ 印证
「指标版本」这一维确实还没做（见 summary「未做」）。

## 3. 迁移

无新增（复用 T03 的 **0210**：四个可空列 + 唯一键 + 三个索引）。

## 4. 静态检查

```
ruff check（execution_recorder / chat_usage / multi_step_persist_hooks /
            evidence_record_service / chat_context / 新测试）→ 新增 0 条告警
```

- `chat_usage.py`：改前改后各 4 条（一致）。
- `multi_step_persist_hooks.py`：改前 0 条 → 改后 0 条（中间一版 import 位置
  触发了 I001，已修）。
- `chat_context.py`：改前改后各 3 条（一致）。
- `evidence_record_service.py`：改前改后各 2 条（一致）。
- 其余文件全绿。

## 5. 边界

- **本批未满足 T04 的完成判据**（结论↔证据多对多 + 绑定校验）—— 本批只把
  「数字 ↔ 执行记录」这半边接通；剩余半边见 summary「未做」。
- **执行号缺失 ≠ 隔离**：它只是「能不能回溯到执行」的事实，不改放行行为。
- **存量行恒 NULL**：不回填（回填 = 伪造当时指纹，判据 A 禁止）。
