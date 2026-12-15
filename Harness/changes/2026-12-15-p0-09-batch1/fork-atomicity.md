# P0-09 复制（fork）原子性与可见性过滤

> 覆盖任务书 T02（复制前逐条过滤）/ T03（副本写入与归属登记同事务）与 X01。

## 1. 修复前的问题（RED 实证）

### 1.1 复制未按可见性过滤（T02）

`session_fork_service.forkSessionCopy` 此前**直接 SELECT 源会话全部消息行**并整行复制
（含 `content` / `sql_generated` / `citations` / `chart_option` / `query_plan` /
`steps_snapshot` / `agent_trace`）。失权（部分撤权 / 策略收窄 / 文档失权）的回答
**也会被复制进个人副本** —— 而副本是新会话、没有 `session_query_state` ⇒ 归因不到
数据源 ⇒ 读副本时那条回答不会进入「无法归因 ⇒ 隔离」分支 ⇒ **副本成为绕过
可见性过滤的通道**。

RED（修复前）：`test_t02_fork_copies_only_visible_answers` 失败 ——
副本里出现 `HIDDEN_ANSWER` 原文与其 `FINANCE.ORDER_DETAIL` SQL；
`test_t02_fork_of_all_hidden_session_returns_empty_result` 失败 ——
全部不可见时仍建出副本（空壳）。

### 1.2 副本写入与归属登记分属两个事务（T03 / X01）

旧实现：

```
await session.commit()                 # 消息行已落库
await claimSessionOwnership(...)       # 独立短会话 + 独立 commit
```

归属登记失败（DB 故障 / 唯一冲突 / 注入故障）时，**消息行已提交** ⇒ 留下
「有消息、无归属登记」的孤立副本（副本 id 进了会话列表却没有任何归属事实）。

RED（修复前）：`test_x01_fork_registration_failure_leaves_no_orphan` 失败 ——
注入登记故障后 `session_message` 里仍有 `fork-%` 行。

## 2. 修复后

### 2.1 复制前逐条可见性过滤

- 新增 `session_fork_service._hiddenAssistantIds`：复用 `HistoryVisibility`
  （`/messages`、PDF 导出、续问上下文、证据过滤**共用同一求值器**）逐条判定
  assistant 行当前是否可见；`user` 缺省 ⇒ 不判（与既有「无身份不判」同口径）。
- 不可见的 assistant 行在副本里写**中性占位**（`ISOLATED_HISTORY_CONTENT`），
  并清空 `sql_generated` / `citations` / `chart_*` / `table_option` /
  `visual_rationale` / `query_plan` / `steps_snapshot` / `agent_trace` ——
  与页面 / PDF 所见**同一份可见集合**。
- 源会话**零改动**（只 SELECT）。
- 全部消息当前不可见 ⇒ `copiedMessages=0` ⇒ 路由按既有口径 404（受控无结果），
  **不建空副本、不写归属登记**。

### 2.2 副本写入与归属登记同事务

- `session_ownership_service` 新增 `claimSessionOwnershipInSession(session, ...)`：
  与 `claimSessionOwnership` 同并发语义（`ON CONFLICT DO NOTHING` + 回读既有归属），
  但**不自行 commit** ⇒ 调用方把它与消息写入放进**同一事务**。
- `forkSessionCopy` 的顺序变为：写消息行 → 同事务登记归属 → **一次 commit**。
  任一失败 ⇒ 整体回滚 ⇒ 无孤立副本（X01）。
- `claimSessionOwnership`（独立短会话 + 自行 commit）保留给既有写入口
  （chat / doc_qa / wiki_qa / 公共示例），行为不变。

## 3. 复跑结果

| 用例 | 结果 |
|---|---|
| `test_t02_fork_copies_only_visible_answers` | PASS |
| `test_t02_fork_of_all_hidden_session_returns_empty_result` | PASS |
| `test_x01_fork_registration_failure_leaves_no_orphan` | PASS |
| `test_t03_concurrent_forks_are_isolated_from_source` | PASS |
| 既有 `test_p0_09_t03_public_example.py`（13 条，含 fork 读/写/删/管理员审计） | PASS |

## 4. 未做 / 后置

- **治理角色与普通管理员分开**（T05 待决）：仓库 RBAC 仅 `admin`；本批不新造
  第二套角色（见 `summary.md` 待决 1）。
- 复制**不带** `session_token_usage` / `session_query_state` / 模型遥测（既有口径，
  本批未改）。
