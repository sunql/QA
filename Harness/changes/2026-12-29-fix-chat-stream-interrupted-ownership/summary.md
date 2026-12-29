# 2026-12-29 · 流式断连兜底落库补齐归属标（session_message.user_id）

## 问题

本地 `/chat` 出现：发送问题返回 **403**（`MSG_SESSION_ADMIN_WRITE_FORBIDDEN` / 会话归属守卫拒绝），
或历史里出现「（本轮回答被中断，未产出回答文本）」后该会话无法续问。

- 现场证据（本地 5433）：`session_message` 中 `chat-4741e73a-…`（2 行）与
  `s-my2map06-zjh2n6` 的最近 2 行 `user_id IS NULL`；`session_ownership` 无对应登记。
- 根因：流式断连兜底 `StreamPersistMixin.persistInterruptedStream`
  （`chat_stream_persist.py`）在 `StreamingResponse(background=...)` 收尾任务里执行，
  而 `processMessageStream` 的 `finally` 已把 `current_chat_user_id` ContextVar 复位
  ⇒ 其 `_storeSessionMessages` 读到 `None` ⇒ 兜底写出的 user/assistant 两行
  `user_id=NULL` ⇒ 该会话被归属守卫判为「历史无主」⇒ 下一次续问被拒 403
  （管理员亦不得写无主会话，D06）。
- 对照：正常完成路径（ContextVar 仍有效）写入 `user_id` 正常；F1 已给同兜底里的
  `_saveQueryState` 显式传 `userId`，但消息落库这条漏了。

## 修复（后端，单点）

- `backend/app/services/chat_stream_persist.py`：`persistInterruptedStream` 在写兜底
  会话前按调用者身份重新注入 `setChatUserId(user.userId)`（`user` 为 API 层透传的
  `CurrentUser`），写后 `resetChatUserId`；与 F1 的 `_saveQueryState(userId=…)` 同口径。

## 测试

- `backend/app/tests/integration/test_chat_stream_disconnect.py`
  - `test_disconnect_mid_answer_persists_partial_answer`：新增断言 user/assistant 两行
    `user_id == "anonymous"`（RED 实证：修前 `user_id is None`）；
  - `test_disconnect_before_answer_persists_placeholder`：占位落库同样带归属标。
- 本地实跑（5434 `qa_metadata_test_chatstream` + Neo4j 7688）：
  `test_chat_stream_disconnect.py` 4 passed；
  `test_chat_stream_api.py + test_chat_stream_disconnect.py` 9 passed。

## 说明

- 无迁移、无前端/CI 面改动；
- 已被中断写入的无主历史会话（本地既有数据）不会被本修复回填——请新建对话；新会话正常。
