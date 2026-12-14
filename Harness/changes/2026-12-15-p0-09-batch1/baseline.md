# P0-09 联合验收与剩余整改 — V1.2 批次基线

## 提交与环境

| 项 | 值 |
|---|---|
| 任务书 | `docs/1211/1214/QA_Batch1_9_Harness_V1.2/06_P0-09_联合验收与剩余整改_Harness_V1.2.md` |
| 计划审查基线 | `d4dfb459` |
| 开发起点 HEAD | `e6deaec8`（`feat/p1-03-evidence-batch1` = main `8a8ab85e` + P1-03 V1.2） |
| 工作分支 | `feat/p0-09-joint-recheck`（自 P1-03 V1.2 分支拉出；未 push） |
| 工作区既有改动 | 仅未跟踪 `docs/1211/1214/`、`docs/参考1214.docx`；本包未触碰 |

环境别名：PG `localhost:5433/qa_metadata_test`（head `0212`）+ Neo4j `bolt://localhost:7688`
+ Milvus `qa_test`；pytest 串行执行。

## 已有实现（复用，不重建）

| 能力 | 位置 |
|---|---|
| 四入口可见性统一求值器 | `app/services/history_visibility.py`（`HistoryVisibility` / `MessageVisibilityInput` / `isolateUnverifiableHistory`） |
| 导出 payload 的可见集合与占位 | `app/services/session_history_service.py`（`_hiddenAssistantIds` / `_turnFromRows(hidden=True)`） |
| 敏感交付复核 / 两段式交付台账 | `app/services/sensitive_access_gate.py`（`assertSensitiveAccessCurrent` / `SensitiveArtifactRegistry`） |
| 复制（fork）服务与归属登记 | `app/services/session_fork_service.py`、`app/services/session_ownership_service.py` |
| 公共示例脱敏副本与管理员审计 | `app/services/public_example_service.py`、`app/api/v1/session_guard.py` |
| 既有验收 | `test_p0_09_t01_asset_key_gate.py`（13）、`test_p0_09_t02_visible_history.py`（14）、`test_p0_09_t03_public_example.py`（19） |

## 本批实测基线（改动前）

```bash
cd backend
export TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test
export TEST_NEO4J_URI=bolt://localhost:7688 NEO4J_USER=neo4j NEO4J_PASSWORD=... MILVUS_TEST_DB_NAME=qa_test

uv run pytest -q -p no:randomly test_p0_09_t01_asset_key_gate.py test_p0_09_t02_visible_history.py \
  test_p0_09_t03_public_example.py test_session_guard_api.py
→ 66 passed（改动前，P0-09 四个既有套件）
```

## 本批发现与 RED（三处真实缺口）

1. **复制未按可见性过滤（T02）**：`forkSessionCopy` 整行复制源会话全部消息 ⇒
   失权回答被复制进个人副本；副本无 `session_query_state` ⇒ 读时也归因不到数据源
   ⇒ 副本成为绕过过滤的通道。
   RED：`test_t02_fork_copies_only_visible_answers`（副本含 `HIDDEN_ANSWER`）、
   `test_t02_fork_of_all_hidden_session_returns_empty_result`（仍建空副本）。
2. **副本写入与归属登记分属两个事务（T03/X01）**：先 commit 消息行、再用独立短
   会话登记归属 ⇒ 登记失败留下孤立副本。
   RED：`test_x01_fork_registration_failure_leaves_no_orphan`（`fork-%` 消息行残留）。
3. **PDF 导出只在生成前复核（J05/X02）**：build 与交付之间的撤权不拦住 ⇒ 仍交付
   按旧授权算出的字节。
   RED：`test_x02_export_revoked_between_build_and_delivery_delivers_no_bytes`
   （响应 200 且含 `%PDF-` 字节）。

（修复前复跑：**4 failed, 1 passed**；修复后 **5 passed**。）
