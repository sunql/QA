# C03 · 回退（rollback）

## 1. 回退面（仅本包文件，无迁移/无数据回写/无权限变更）

| 文件 | 改动 | 回退动作 |
|---|---|---|
| `backend/app/domain/knowledge_schemas.py` | `KnowledgeEvidenceSourceRef` 加性可选字段 `version_id/parse_run_id/block_ids` | `git revert <commit>`（加性字段，旧 JSON 兼容） |
| `backend/app/services/knowledge/document_search.py` | 页级 `ref` + `sourceRef.page/chunkId/versionId/parseRunId/blockIds` + 空文本命中剔除 | 同上；回退后 `ref` 恢复文档级、空文本不剔除 |
| `backend/scripts/eval/fusion/contract_fixture.py` | `_hit` 补 `page_number=1` | 同上；回退后合同题证据引用恢复文档级 |
| `backend/app/services/ontology_modeling/modeling_scope.py` | 版本确定性选择 + 解析失败/空文本排除 | 同上；回退后恢复原 `_loadDocuments` 行为 |
| 测试 4 文件 | 新增/更新断言（见 `verification.md`） | 同上 |
| `Harness/changes/2026-12-29-v10-c03-citation-anchors/` | 证据与交付物 | 历史证据保留原貌，不删不改；如需隐匿随分支处理 |

## 2. 回退步骤

```bash
git checkout <base-sha>   # 或 git revert <c03-commit>
cd backend && python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest -q \
  app/tests/unit/test_knowledge_document_search.py \
  app/tests/integration/test_citation_version_anchor.py
```

回退判据：既有引用/版本/检索回归保持通过（回退只恢复旧缺陷：文档级引用、
建模范围不排除解析失败/空文本），无 schema/数据残留。

## 3. 测试环境清理（可选）

本包仅在 `localhost:5434` 新建隔离库 `qa_metadata_test_c03`（未触碰 `5433`/生产）；
如不再复用：

```bash
psql "postgresql://qa_user:***@localhost:5434/postgres" -c "DROP DATABASE IF EXISTS qa_metadata_test_c03;"
```

## 4. 回退后影响

- A03/A04 若已按页级引用复跑：回退会退回 O-5（文档级 vs 页级
  `CITATION_ANCHOR_MISMATCH`），需同步评估评分结论；
- D03 的建模来源若依赖解析失败/空文本排除：回退后不合格文档会重新进入建模范围。
