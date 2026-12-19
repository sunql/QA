# C02 · 回退验证（Harness V1.4）

## 1. 代码回退

本分支相对基线 `85d10606` 共 4 个功能提交，逐个可逆：

| 提交 | 内容 | 回退方式 | 回退风险 |
|---|---|---|---|
| `78c29ad0` | C02.01 补测（纯新增测试文件） | `git revert 78c29ad0`（删文件，无生产代码） | 无 |
| `2b5ee34c` | C02.02 修复 + 用例 | revert 后 `wiki_import_service.py` 收尾段回到双重调用（缺陷回归：开关打开时双倍向量写）；无 schema/契约变化 | 低：回退仅恢复既有行为，不影响数据 |
| `fab50abe` | C02.03 补测 | 同 78c29ad0 | 无 |
| C02.04 提交 | 归档 + CSV + 决策单 | revert 即删归档 | 无 |

```bash
# 单项回退（示例：C02.02 修复）
git revert 2b5ee34c
cd backend && uv run pytest -q app/tests/integration/test_wiki_import_api.py app/tests/integration/test_wiki_dedup_api.py
# 预期：wiki 套件全绿（双重调用是既有行为，无既有用例钉死调用次数）
```

## 2. 数据回退（专用副本可销毁）

- 全部测试数据落在 `qa_metadata_test_v14c02`（5434）——**专用可销毁库**，无需回退，可直接 `drop database` 后 `alembic upgrade head` 重建：
  ```bash
  psql -h localhost -p 5434 -U qa_user -d postgres -c 'DROP DATABASE IF EXISTS qa_metadata_test_v14c02'
  psql -h localhost -p 5434 -U qa_user -d postgres -c 'CREATE DATABASE qa_metadata_test_v14c02 OWNER qa_user'
  cd backend && DATABASE_URL=…qa_metadata_test_v14c02 alembic upgrade head   # ⇒ 0218
  ```
- **迁移**：本包零 Alembic 迁移（无 0219+），无 schema 回退面。
- MinIO：测试产物全部按 `documents/{900M+ 随机 catalogId}/` 前缀落盘，夹具 `cleanupArtifacts` 已按前缀回收；残留可 `deleteObjectsByPrefix(f"documents/{catalogId}/")`（带尾斜杠）。源原件前缀 `sources/` 未触碰。
- Milvus：`qa_v14c02` 库本轮只读不写（记录型打桩），无集合无数据，可整库 drop 重建。
- Neo4j：条款用例写入的 Fact/Contract 节点由 `_clearFactGraph`（MATCH (f:Fact) DETACH DELETE f）+ 测试库重建兜底。

## 3. 清理作业停止 / 恢复

- 本包未引入任何清理作业、调度或后台任务 ⇒ 无需停作业。
- 既有补偿通道保持原样：审计失败标记（`_vectorsDeleteFailed/_graphDeleteFailed/_artifactsDeleteFailed`）+ 手工 CLI（`parse_artifact_admin.py` prune/verify/rebuild）+ 异常队列留痕（审计 before_json）——回退前后语义一致。

## 4. 生产影响

无。本包未部署、未外发、未触碰生产/共享实例；样本只读；未代签任何验收。
