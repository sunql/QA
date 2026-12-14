# P0-08 历史会话隔离 — V1.2 批次基线

## 提交与环境

| 项 | 值 |
|---|---|
| 任务书 | `docs/1211/1214/QA_Batch1_9_Harness_V1.2/02_P0-08_历史会话隔离_Harness_V1.2.md` |
| 计划审查基线 | `d4dfb459`（计划 V1.0 引用） |
| 开发起点 HEAD | `6edf8468`（origin/main；P0-06/P1-03 已合之后） |
| 工作分支 | `feat/p0-08-history-isolation`（自 origin/main 拉出；未 push） |
| 工作区既有改动 | 仅未跟踪 `docs/1211/1214/` 与 `docs/参考1214.docx`；本包未触碰 |

环境别名（不记录连接串/凭据）：

| 别名 | 值 |
|---|---|
| PG 共享测试库（运行 P0-08 套件） | `localhost:5433 / qa_metadata_test`（head `0212`） |
| PG 回填演练库 1（apply/rollback） | `localhost:5433 / qa_metadata_test_p008b1`（head `0212`） |
| PG 回填预演库 2（仅 dry-run CSV） | `localhost:5433 / qa_metadata_test_p008dry`（head `0212`） |
| Neo4j 测试实例 | `bolt://localhost:7688` |
| Milvus | `qa_test`（本批未写入；搜索面沿用替身验证归属过滤） |

## 已有实现（先跑特征测试，复用不重写）

本包已在 2026-12-12 phase-a 落地完整实现（起点 `b946d8a0`，后续 P0-09 T03 增强）：

| 能力 | 位置 |
|---|---|
| 归属事实源（登记表 ∪ 消息行） | `backend/app/services/session_ownership_service.py` |
| 统一归属守卫（无主/冲突拒绝、原子 claim、公共只读、管理员审计） | `backend/app/api/v1/session_guard.py` |
| 回填/回退（分类、dry-run、apply、rollback） | `backend/app/services/session_ownership_backfill_service.py` + `backend/scripts/session_ownership_backfill.py` |
| 公共示例脱敏副本 | `backend/app/services/public_example_service.py` |
| C05 二次授权/消息级隔离 | `backend/app/services/session_access_revalidation.py` |
| 既有验收 | `test_session_guard_api.py`（25）、`test_p0_08_c05.py`（7）、`test_p0_08_acceptance.py`（17）、`test_p0_09_t03_public_example.py`（19） |

历史归档：`Harness/changes/2026-12-12-p008-phase-a/`、`Harness/changes/2026-12-13-p009-t03-public-copy/`。

## 本批实测基线（改动前）

```
pytest -q -p no:randomly test_session_guard_api.py test_p0_08_c05.py
→ 32 passed in 59.44s (exit 0)

pytest -q -p no:randomly test_p0_08_acceptance.py test_p0_09_t03_public_example.py
→ 36 passed in 46.35s (exit 0)
```

## 本批发现与 RED

按 V1.2 §3 T03 「检查搜索和分页总数」与 §4 C03/X01 复测，发现两处真实缺口：

1. **混合归属会话的列表预览泄露他人消息**（T03/C03）
   - 新增用例 `test_t03_mixed_owner_previews_never_show_other_owner_content`：
     同一 sessionId 下甲先写、乙后写，甲读 `GET /sessions/chat-history` /
     `GET /sessions`；`lastQuestion` / `lastAnswerPreview` 由 `MAX(id)` 取到乙的行。
   - RED（改动前）：`assert "BOB-SECRET" not in history.text` 失败，响应含
     `"lastQuestion":"BOB-SECRET-QUESTION","lastAnswerPreview":"BOB-SECRET-ANSWER"`。
2. **回填/迁移/无主/混合/新写约束等其余 V1.2 项已可通过现有实现**：
   X01（已登记空会话 vs 遗留无主不自动认领）、T03 分页、T06 副作用计数用例
   在现有实现上直接 PASS（本批补证，不改实现）。

## 未改动 / 既有复用

- 未新增迁移（0205–0208 已合入 main）。
- 未改 `session_guard.py` / `session_ownership_service.py` / `public_example_service.py`。
- T05「治理授权与普通管理员分开」：仓库 RBAC 只有 `admin` 角色（`ADMIN_ROLE_CODE`），
  无独立治理角色/创建公共示例的 HTTP 入口（`createPublicExample` 仅服务层 + 测试）；
  本批记录为待决/后置（见 `tasks.md` / `summary.md`），不在本包自造第二套角色。
