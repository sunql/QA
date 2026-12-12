# P0-08 历史会话隔离 — 基线与环境

## 提交

| 项 | 值 |
|---|---|
| 评估基线（任务书引用） | `05042c6d800ff046c85a8766e2c7e9b4fdf5bbfb` |
| 开发起点 HEAD | `b946d8a0396e647821e0f664d5e0392317c0add5`（main） |
| 工作分支 | `feat/p008-phase-a`（与 main 同起点，未 push） |
| 工作区既有改动 | 仅 `docs/1211/` 未跟踪设计文档 + `backend/scripts/eval/results/*.json`；本包未触碰 |

## 环境别名（不记录连接串/凭据）

| 别名 | 值 |
|---|---|
| PG（本包专用、可销毁） | `localhost:5433 / qa_metadata_test_p008`（用户/口令见 `backend/.env`，不入档） |
| Neo4j 测试实例 | `bolt://localhost:7688` |
| Milvus | 本包用例未写入；搜索面用例以 monkeypatch 替身验证归属过滤 |
| Alembic | 迁移 head：`0204` → 本包新增 `0205`（已应用到专用测试库） |

运行前置（每次 pytest）：

```bash
cd backend
TEST_DATABASE_URL=postgresql+asyncpg://qa_user:<see .env>@localhost:5433/qa_metadata_test_p008 \
TEST_NEO4J_URI=bolt://localhost:7688 \
.venv/bin/python -m pytest ...
```

## 实际文件（只读定位结论）

| 任务书路径 | 实际文件 | 备注 |
|---|---|---|
| `backend/app/tests/integration/test_session_guard_api.py` | 同左 | 25 条基线用例 |
| `backend/app/api/v1/chat.py` | 同左（261 行） | `assertSessionOwnership` 调用者：hypotheses / chat / stream / resume / suggest |
| `backend/app/services/chat_service.py` | 同左（2619 行） | 未直接改；归属事实由 `session_message.user_id` + `chat_context._storeSessionMessages` 写入 |
| 守卫共享层 | `backend/app/api/v1/session_guard.py` | 旧版 fail-open；本包重写 |
| 事实源查询 | `backend/app/services/evidence_query_service.py` | `getSessionOwnerUserIds`（保留供 evidences 列表子查询语义） |
| 会话端点 | `backend/app/api/v1/session.py` | messages / delete / export / usage / usage/list / chat-history / list |
| doc/wiki 入口 | `backend/app/api/v1/documents.py:1370` / `wiki.py:1370` | 旧内联守卫（422，`.limit(1)`）已统一到共享守卫 |
| 首页近期提问 | `backend/app/services/home_dashboard_sql.py:199` | 旧口径 `user_id = :userId OR user_id IS NULL` |
| 相似问法 | `backend/app/services/embedding_service.py:108` + `chat.py:/suggest` | Milvus 集合无 user_id ⇒ 服务端按命中 sessionId 回查归属 |

## 旧行为（P0-08 要取消的兼容）

1. `assertSessionOwnership`：`owners` 为空（存量 `user_id IS NULL` / 全新会话）→ **fail-open**。
2. doc_qa / wiki_qa 内联守卫：取 `channel` 内 `.limit(1)` 的 `user_id`；`NULL` → 放行。
3. `chat-history` / `GET /sessions` / 首页 `recentQuestions`：NULL 归属行作为「公共区」可见。
4. `/chat/suggest`：Milvus 相似问法命中未按归属过滤。
5. 无显式归属登记表 ⇒ 并发首次访问同一 sessionId 可能产生多个归属。

## 可复用范围（先验证后复用）

- 原有 25 条 `test_session_guard_api.py` 用例框架（双方断言、三渠道、管理员旁路）。
- `test_table_acl_end_to_end.py` 的撤权测试替身（`_mkSelfDatasource` / `_mkUser` / `_grant` / `_userScope`）
  复用于 C05 权威读取验证。
- `test_chat_api._seed` / `_chat_payload` 与 `test_chat_stream_api._installStreamFakes`
  复用于 C01/C02/C04/T06，避免复制造数与 LLM 替身。

## 旧套件基线（改动前，HEAD 代码）

```
pytest -q -p no:randomly app/tests/integration/test_session_guard_api.py
25 passed in 38.58s   (exit 0)
```

## RED（T02：旧套件改为拒绝后、实现落地前）

临时还原 HEAD 版 `session_guard.py`（fail-open），运行更新后的旧套件：

```
9 failed, 16 passed in 33.83s
```

失败点分两类：
- **目标失败**：4 条 `untagged_legacy_*` 由「期望 200/204」变为实际 200/204 ⇒ 断言失败（正是 P0-08 要取消的兼容）；
- **实现缺失**：5 条 `POST /chat*` 因旧守卫不接受 `claim=True` ⇒ `TypeError`。
（证据：本文件与 `verification.md`；临时还原已恢复，未进入任何提交。）
