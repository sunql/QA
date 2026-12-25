# 本地验证清单（生产暂不发版）

> 决策：**生产暂缓发版，先在本地栈验证**。
> 前提：#304（OPS-01）合并 + 第 11 次基线重算完成后，在**最终 main** 上执行。

## 0. 前置
- main = 最终态（含迁移 0227→0232 单 head）；CI 全绿。
- ⚠ 本地栈的 `qa_metadata` 库当前 alembic = **0225** ⇒ 需升级 7 个迁移（0226/0227/0228/0229/0230/0231/0232），
  **全部是建表类**（0226 另放宽唯一索引为普通索引 + 加部分唯一索引）⇒ 存量行零改写 ⇒ 风险低，**但仍先备份**。

## 1. 备份（必做，可回退）
```bash
docker exec qa-postgres sh -c 'pg_dump -U "$POSTGRES_USER" qa_metadata' \
  > ~/qa_local_backup_qa_metadata_$(date +%Y%m%d_%H%M).sql
# 回退：psql 恢复；或 alembic downgrade 0225（逐个）
```

## 2. 重建本地镜像（⚠ 避开 compose 连带构建的 provenance 卡顿）
```bash
cd <repo>
docker build -f docker/Dockerfile.backend  -t qa-system-backend:latest  .
docker build -f docker/Dockerfile.frontend -t qa-system-frontend:latest .
docker tag qa-system-backend:latest qa-backend:offline   # document-worker 引用这个 tag
```
⚠ 本机是 arm64（Darwin 27.4）⇒ 产出 arm64 本地镜像；**生产用的 amd64 镜像不受影响**（另行交叉构建）。

## 3. 切换三个消费者（⚠ 必须一起换，否则 worker 落后 ⇒ 编排 run 永 QUEUED ⇒ 前端报「超时」）
```bash
docker compose -f docker/docker-compose.yml up -d --no-build --force-recreate backend
docker compose -f docker/docker-compose.yml --profile agent-orchestration up -d --no-build --force-recreate agent-orchestration-worker
docker compose -f docker/docker-compose.yml --profile document up -d --no-build --force-recreate document-worker
```
⚠ backend 容器 CMD 自带 `alembic upgrade head` ⇒ 启动即把库升到 **0232**。
⚠ 迁移后必须复核：`alembic current` = 0232 **单 head**（若出现双 head ⇒ 停，先查迁移链）。

## 4. 冒烟验证项
| # | 项 | 判据 |
|---|---|---|
| S1 | 健康 | `GET /api/v1/health` = 200 |
| S2 | 迁移 | `alembic current` = **0232 (head)**，且 `alembic heads` 只有 1 个 |
| S3 | 启动日志 | 无 `Can't locate revision` / 无 `ERROR` / 有 `Application startup complete` |
| S4 | **新开关默认关** | `ENABLE_KNOWLEDGE_DRAFT` / `ENABLE_AI_APPLICATIONS` / `ENABLE_CHAT_ANALYSIS` / `ENABLE_ONTOLOGY_MODELING` / `ENABLE_GOV_QUALITY_SCAN` / `ENABLE_OPS_METRICS` / `ENABLE_ANSWER_SAMPLES` / `ENABLE_AI_APP_DESIGNER` / `ENABLE_OPEN_API_DOMAIN_PORT` / `ENABLE_SEMANTIC_QUERY` 全部为关 ⇒ 对应端点 **404**、既有行为**逐条不变** |
| S5 | 既有读路径 | 本体类列表、工作台、问答、报告、审计查询均 200 且**返回结构未变**（新字段是加性） |
| S6 | 写路径 | admin 可写（如建类）；**非 admin 被拒**（本体 joins/relations/文档删除已收 admin ⇒ #286/#290） |
| S7 | 前端 | `/`（首页）、`/ontology`、`/chat`、`/object-workbench`、`/quality`（DataQuality）、`/ops` 页面可加载、无 500、无白屏 |
| S8 | worker | `agent_orchestration_run` 无 QUEUED 堆积；document-worker 正常消费 |
| S9 | 回归抽样 | 后端定向套件（本体/工作台/问答/报告/运维）全绿 |
| S10 | 数据未损 | `users`/`menu_config` 行数与升级前一致（升级只建表 ⇒ 应完全一致） |

## 5. 回退
```bash
docker compose -f docker/docker-compose.yml down   # 或换回旧镜像 tag
# 库回退：alembic downgrade 0225（逐个降）或 psql 恢复备份
```
⚠ `down_revision` 链：0232→0231→0230→0229→0228→0227→0226→0225 ⇒ 逐个降级即可（0226/0224 遇到有数据时会**响亮失败**，需先导出/清理 ⇒ 已在各包归档写明）。

## 6. 记录
验证结果写入 `Harness/changes/2026-12-23-v15-batch-handover/LOCAL-VERIFY-RESULT.md`（逐项 S1～S10 的命令/退出码/实际值）。

## 7. 前置验证（2026-12-25 已完成）

- **迁移链完整性演练**（在临时库 `qa_metadata_test_mig0232` 上，**未碰本地开发库**）：
  `alembic upgrade head` ⇒ **229 个迁移全部成功执行**、无 `Can't locate revision`、无断链 ⇒ `0231 (head)`。
  ⚠ 0232（OPS-01）待 #304 合并后再验一次。
- **本地验证执行脚本**：`/tmp/local_release_verify.sh`（备份 → 重建镜像 → 三消费者同步切换 → 迁移/健康/开关默认关/既有读路径/worker/前端/数据未损 ⇒ S0–S9）。
