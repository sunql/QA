# B02 · 回退（rollback）

## 1. 代码回退（可逆、最小）

1. 回退本分支提交（或逐个文件恢复基线 `d3d6731a`）：
   - `backend/scripts/eval/fusion/identity.py`（删除，新增文件）
   - `backend/scripts/eval/fusion/v15_runner_docs.py`（恢复 `_evalUser` 固定身份旧实现；注意旧实现即 R17-N2 泄风险）
   - `backend/scripts/eval/fusion/v15_runner.py`（恢复 `_evalUser(sample)`）
   - `backend/scripts/eval/run_fusion_v15.py`（移除 `--identity-map`）
   - `backend/scripts/eval/fusion/approved_rules.py`（恢复 R17 六字段校验版本）
   - `backend/app/services/ontology_modeling/modeling_review.py`（移除 5 处 `decided_time` 赋值——**不建议**，会回退 O-15 修复）
   - 删除新增 3 个测试文件与 `Harness/changes/2026-12-29-v10-b02/`
2. 回退后运行：
   - `pytest app/tests/unit/test_v15_int03_roster.py app/tests/unit/test_v15_int03_generation.py`
   - `pytest app/tests/integration/test_v15_int03_fusion.py`

## 2. 运行环境恢复（隔离库 / 进程）

| 动作 | 说明 |
|---|---|
| 停止 B02 后端 | `kill` 监听 `127.0.0.1:18002` 的 uvicorn 进程（**勿 kill 18001/18000/8000**） |
| D01 隔离库 | 回滚代码后无需清检索种子；如需清理：在 `qa_metadata_test_d01` 按 `document_id IN ('DOC-EVAL-001','DOC-EVAL-002','DOC-EVAL-003')` 逆 FK 序号清理（`document_index_run`→`document_block`→`document_parse_run`→`document_version`→`document_catalog`），并解除 `published_version_id/published_index_run_id`；清理 O-15 复制运行 `modeling_run/scope_key`（连带 `modeling_candidate`/`modeling_candidate_event`）与 `discovery_source` 镜像行 |
| Milvus 隔离库 | `qa_d01/document_embeddings_v2` 可删除集合或删除 `document_id IN (...)` 记录（**只动 qa_d01，勿碰 default**）；`qa_b02_test` 为测试库可整库删除 |
| 测试库 | `qa_metadata_test_b02` 为专用测试库，可 `DROP DATABASE`；不影响 D01/共享库 |
| MySQL | 无写入（只执行 SELECT/SHOW GRANTS）；无需回滚 |
| 共享 5433 / MinIO / Milvus default | **未写入**，无需回滚 |
| 身份/角色 | 撤权实测已自动回滚（`d01_buyer_proc` 角色恢复并复核）；如需人工恢复：`PUT /api/v1/users/4/roles {"roleIds":[2]}` |
| embedding provider | 检索工具在 `finally` 恢复 D01 `embedding_provider` 原激活行（`id=3`）；如异常中断，手工 `UPDATE embedding_provider SET is_active = (id=3) WHERE id IN (3)`（D01 隔离库） |

## 3. 风险与兼容

- `approved_rules.py` API 向后兼容（旧函数签名保留，新增可选 `asOf`/`validateApprovedRules`）；
  CLI 未改必填参数 ⇒ 旧调用不受影响。
- `_evalUser` 变为 fail-closed：未配置 `--identity-map` / `V15_EVAL_IDENTITY_MAP` 的旧
  `generate`/`revoke` 调用会逐样本 BLOCKED（刻意——不再允许伪造 purchaser/dbUserId=0）；
  回退代码可恢复旧行为（但会恢复 O-12/N2 风险）。
- `decided_time` 修复只增字段赋值，不改状态机/接口契约。
- 回滚后不需要迁移回退（本包零迁移）。
