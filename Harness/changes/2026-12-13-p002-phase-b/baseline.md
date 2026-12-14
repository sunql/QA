# P0-02 基线

## 代码与分支

| 项 | 值 |
|---|---|
| 评估点 | `009a6c1d`（main）+ PR #190 候选 `5940180d` / `5e826648` / `a2b13766` |
| 本包分支 | `feat/p002-phase-b`，自 `feat/p009-b3-t03`（`a2b13766`）拉出 |
| 启动时工作区 | 仅未跟踪的 `docs/1211/*` 设计文档与 `backend/scripts/eval/results/*.json`（与本包无关） |
| 前置 | P0-06 基线（absolute 门禁 + 三轮中首轮已具备）；P0-09 T01/T02/T03/T05 已在 PR #190 分支完成但**未合入 main** |

> ⚠️ 本包基于 PR #190 候选分支开发。任务书要求「未合入的补丁不得当作已上线」——
> 本包的通过结论同样只在候选分支成立，合入 main 后需在 main 上复跑。

## 只读定位结果（任务书 §1）

- `git log -1 -- document_index_publish_service.py` → `87bd4236 fix(doc-publish): 终审修复（回退排除延后批次/非 PENDING 不延后/到期补条款抽取）`
- 符号命中：
  - `verifyAndPublishIndexRun`：`document_index_publish_service.py:98`（re-export 兼容 `document_index_service.py:660`）
  - `_promoteAndSwitchPointer`：`:296`；`rollbackToVerifiedRun`：`:424`；`sweepStaleIndexRuns`：`:576`
  - `milvus_timeouts`：`milvus_client.py` / `milvus_document_search.py` / `milvus_dual_write.py` / `milvus_registry_v2.py`（flush 超时已落地）
- 相关测试：`test_index_publish_chain.py`、`test_document_index_run.py`、`test_publish_pointer_migration.py`、`test_document_processing_publish_state.py`、`test_document_artifact_lifecycle.py`、`test_reconcile_milvus_id_mapping.py`

## 基线测试（本 SHA，本地真实 PG + Milvus 隔离库）

| 套件 | 结果 |
|---|---|
| `test_index_publish_chain.py` | 9 passed |
| `test_document_index_run.py` | 5 passed |
| `test_publish_pointer_migration.py` | 4 passed |
| `test_document_processing_publish_state.py` | 5 passed |

命令模板：

```bash
cd backend
TEST_DATABASE_URL=postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test_p009 \
TEST_NEO4J_URI=bolt://localhost:7688 \
.venv/bin/python -m pytest app/tests/integration/<suite>.py -q
```

## 现状结论

- 发布链（对账 → VERIFIED → 指针 CAS → 保留 2 清理）、回退、悬挂清扫、flush 超时均已存在；
- 状态机盘点见 `state-map.md`，18 条不变式/缺口；
- **P0-02 的重点不是重建，而是补 CAS/竞态与故障恢复**（见 tasks.md 的优先级）。

> 🔒 凭据脱敏（2026-12-14 评审要求）：本文档曾含明文测试库连接串；已替换为占位符。
> 实际口令见本地 `backend/.env`（不入库）。轮换决策见下一批交付清单。
