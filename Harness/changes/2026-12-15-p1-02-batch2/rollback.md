# P1-02 回退与恢复（rollback）

> 分支 `feat/p1-02-knowledge-service`（基点 `6bbbcb82`）

## 1. 本包改了什么

| 项 | 性质 | 回退方式 |
|---|---|---|
| **迁移** | **无**（本包未改数据模型 ⇒ 无新增 alembic revision ⇒ 与批次内其它包无迁移号冲突） | 不适用 |
| 新增模块 | `services/knowledge/unified_retrieval.py`、`services/knowledge/goldset.py`、`services/knowledge/budget.py` | `git revert` 对应提交 |
| 改动 | `services/knowledge/fusion.py`（候选 route 通道并集） | `git revert` |
| 既有入口接线 | **未接**（本包只交付编排层与契约；接线见 `entry-map.csv`，分阶段灰度） | 关闭开关即回到现状 |

## 2. 恢复目标

**回退目标 = 基线 `6bbbcb82`**（统一编排层未接线 ⇒ 线上行为本就与基线一致）。

## 3. 回退步骤

```bash
# ① 备份
docker exec qa-postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > pg_pre_p1-02_$(date +%Y%m%d_%H%M).sql

# ② 代码回退（本包无迁移 ⇒ 不需要 downgrade）
git revert --no-commit <本包提交列表>
git commit -m "revert(p102): 统一知识服务回退"

# ③ 换镜像 + 强制重建（worker 与 backend 同镜像）
qa_compose up -d --no-build --no-deps --force-recreate backend agent-orchestration-worker

# ④ 复核
curl -fsS http://localhost:8000/api/v1/health
```

## 4. 回退的已知副作用

1. 本包**未接线** ⇒ 回退对线上**零行为影响**（无开关需要关）。
2. 若后续按 `entry-map.csv` 接线并灰度，则回退必须**同时关闭对应开关**
   （`CHAT_DOC_CONTEXT` / `CHAT_DOC_CONTEXT_SQL`，默认关）⇒ 关闭即回到现状。
3. 本包新增的**金标文件**（若落在仓库 `scripts/eval/fixtures/`）随代码回退一并撤销；
   若已落库的金标记录需单独清理（登记为运维项）。
