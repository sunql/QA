# 生产发版 2026-11-29-document-pipeline-batch0：文档上传异步化（批 0）

- **代码版本**：`feat/document-pipeline @ cff63251`（本 runbook 与其后续修复提交除外）。
- **部署日期**：2026-11-29（开发机产出镜像与本文档，**宿主机逐条执行**）。
- **本次动**：**backend + frontend + agent-orchestration-worker** recreate + **首次拉起第四个容器 `document-worker`**（与 backend 同镜像，仅换 CMD）。
- **迁移**：**`0174 → 0175`**（生产已确认在 0174；本批纯新建两张表 `document_upload_intent` / `document_processing_job`，零回填）；**回滚边界 PRE_VER = `0174`**。
- **硬约束（顺序反了 ⇒ 切换后 500 / worker crash-loop）**：
  1. **迁移必须先于新镜像切上**；
  2. **迁移也必须先于 `document-worker` 首次启动** —— worker 轮询时直查 `document_processing_job`（0175 新表），表不存在即 crash-loop。
  3. `document-worker` 带 `profiles: [document]` 门控，默认 `up` 不起 ⇒ 必须显式 `--profile document` 并按名列出。

---

## 0. 一句话说清这次改了什么

| # | 内容 | 影响面 |
|---|---|---|
| 1 | **上传异步化**：`POST /documents/upload-async` 先落库再排队，立即返回回执；解析/索引交后台 Worker | 后端 + **迁移 0175** |
| 2 | **处理进度 / 重试 / 重建索引**：`GET /documents/{id}/processing`、`POST /documents/{id}/jobs`（admin-only） | 后端 |
| 3 | **独立 `document-worker` 容器**：持久化队列 + 租约 + 退避重试 | 容器（新） |
| 4 | **前端上传切异步 + 回落旧接口**：开关关闭时自动回落旧同步上传（灰发安全） | 前端 |
| 5 | **保底降级开关 `DOCUMENT_ASYNC_ENABLED`**：本批**部署时保持未设/false** | 配置 |

**关键灰发承诺**：`DOCUMENT_ASYNC_ENABLED` 默认 false ⇒ **本批部署后线上行为与旧版一致**。
前端在开关关闭时把 `upload-async` 的「暂未启用」409 视为回落信号，自动改走旧同步接口
`POST /documents/upload`（同一套上传体验，只是没有后台排队/进度）。开关只在 ops
**后续显式翻开**时才启用异步入口。

**验收标准**：
1. `alembic_version` = **0175**；`document_upload_intent` 与 `document_processing_job` 两表存在，含部分唯一索引 `uq_document_job_active_catalog` 与外键 `fk_document_job_catalog`；
2. 旧同步上传 `POST /documents/upload` 仍可用（不受开关影响，同步解析并建索引）；
3. 开关关闭时 `POST /documents/upload-async` 返回 **409**（消息含「暂未启用」），浏览器上传 UI 仍能成功（自动回落旧接口）；
4. `qa-document-worker` 启动日志出现 `document worker 启动 … poll=…s` 的轮询循环。

---

## 1. 交付物（开发机产出，发版前自证）

| 文件 | 镜像（→ 生产引用名 §4） | Image ID | 大小 | sha256（tar.gz） |
|---|---|---|---|---|
| `/tmp/qa-backend-amd64-1129-document-batch0.tar.gz` | `qa-system-backend:amd64-1129-document-batch0` | `〈开发机产出后回填〉` | 〈回填〉 | `〈开发机产出后回填〉` |
| `/tmp/qa-frontend-amd64-1129-document-batch0.tar.gz` | `qa-system-frontend:amd64-1129-document-batch0` | `〈开发机产出后回填〉` | 〈回填〉 | `〈开发机产出后回填〉` |

镜像内容自证（开发机已跑，生产可 `docker run` 复核）：

```bash
docker run --rm --platform linux/amd64 --entrypoint sh qa-system-backend:amd64-1129-document-batch0 -c '
  ls /app/alembic/versions | grep -E "^017" | tail -2          # 0174 + 0175 两个都在
  ls /app/app/domain/document_pipeline_models.py               # 意图/任务两表模型在
  ls /app/app/workers/document_worker.py                       # worker 入口在
  python -c "import app.main" && echo import-ok'
```

> 前端 bundle 文件名与内容自证（如 `grep "上传文档（支持批量，归档后后台处理）"`）由开发机产出后补录此节。

---

## 2. Phase 0 生产预检（只读，⛔ 有停下条件）

```bash
qa_compose() {
  docker-compose -p qa-system \
    --env-file /opt/qa-system/docker/.env \
    -f /opt/qa-system/docker/docker-compose.centos7.yml "$@"
}
qa_compose config --quiet && echo COMPOSE_OK

docker ps --format '{{.Names}}\t{{.Image}}\t{{.Status}}' | grep -E 'backend|frontend|worker'
curl -s -o /dev/null -w "backend=%{http_code}\n" http://localhost:8000/api/v1/health
curl -s -o /dev/null -w "frontend=%{http_code}\n" http://localhost:5173/
df -h /var/lib/docker

# 迁移基线（确认生产在 0174）
docker exec -i qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "select version_num from alembic_version"'

# 现役文档数（旧上传路径的回归样本来源）
docker exec -i qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "select count(*) from document_catalog"'
```

**停下条件**：health 任一非 200；alembic 版本**不是 0174**（若为 0173 ⇒ 1128-numbering 未发版，先发那一批；
若已为 0175 ⇒ 本批已发过，勿重复执行）。

---

## 3. Phase 1 回滚锚点（三件齐备才动手）

```bash
# ① 镜像锚（引用名以现役容器实际 Image 为准 —— qa_compose config | grep 'image:'）
docker tag qa-backend:offline       qa-backend:pre-1129-document-batch0
docker tag qa-system_frontend       qa-system_frontend:pre-1129-document-batch0
docker images | grep pre-1129-document-batch0

# ② 数据锚（本批只新建表，回滚 drop 两张空表；照惯例仍全量备份）
docker exec qa-postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  > /opt/qa-system/backups/pg_pre_1129_document_batch0_$(date +%Y%m%d_%H%M).sql
ls -lh /opt/qa-system/backups/ | tail -2      # 0 字节 ⇒ 重跑

# ③ 迁移边界：PRE_VER = 0174（生产已确认在 0174）
echo "PRE_VER=0174"
```

---

## 4. Phase 2 传输 + 加载 + tag

```bash
sha256sum qa-backend-amd64-1129-document-batch0.tar.gz qa-frontend-amd64-1129-document-batch0.tar.gz
# 与 §1 开发机产出比对，不一致停下

docker load -i qa-backend-amd64-1129-document-batch0.tar.gz
docker load -i qa-frontend-amd64-1129-document-batch0.tar.gz
docker tag qa-system-backend:amd64-1129-document-batch0   qa-backend:offline
docker tag qa-system-frontend:amd64-1129-document-batch0  qa-system_frontend
docker images --format '{{.Repository}}:{{.Tag}} {{.ID}}' | grep -E 'qa-backend:offline|qa-system_frontend'
```

> `document-worker` 在 compose 里写死 `image: qa-backend:offline` ⇒ 上面这次 retag 决定了它首次启动用哪张镜像。

---

## 5. Phase 3 切换（⚠️ 显式预迁移先行，迁移失败与镜像失败分开）

```bash
# ① 显式预迁移（不依赖容器 CMD 的隐式迁移 ⇒ 失败原因清晰可见）
docker run --rm --network qa-system_default \
  -v /opt/qa-system/docker/.env:/app/.env:ro \
  qa-system-backend:amd64-1129-document-batch0 \
  alembic upgrade head
# 预期输出：Running upgrade 0174 -> 0175
# 失败 ⇒ 停。**不要**切镜像、**不要**起 document-worker —— 旧栈在旧 schema 上继续正常服务。

# ② 迁移版本复核（表已就绪，worker 才能启动）
docker exec -i qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "select version_num from alembic_version"'        # 期望 0175

# ③ 切镜像：backend + agent-orchestration-worker 一并 recreate（同镜像，铁律见 thdeploy）
qa_compose up -d --no-build --no-deps --force-recreate backend agent-orchestration-worker
docker logs -f qa-backend 2>&1 | grep -E "Application startup complete|ERROR" | head -5
# agent-orchestration-worker 不在 Restarting ⇒ warmUp 通过

# ④ 首次拉起 document-worker（必须 --profile document + 显式点名；默认 up 不起它）
qa_compose --profile document up -d --no-build --no-deps document-worker
docker logs qa-document-worker --tail 20 | grep "document worker 启动"   # 出现即轮询循环起

# ⑤ 前端
qa_compose up -d --no-build --no-deps --force-recreate frontend

# ⑥ 复核：backend 与各 worker 的 Image ID 必须相同
docker inspect qa-backend qa-agent-orchestration-worker qa-document-worker \
  --format '{{.Name}} {{.Image}}'
```

> **开关维持关闭**：本批**不**在 `.env` 追加 `DOCUMENT_ASYNC_ENABLED`（缺省 false）。
> 前端会把 `upload-async` 的「暂未启用」409 自动回落旧同步接口 ⇒ 部署即安全、行为与旧版一致。
> 后续若 ops 要开异步入口：向 `.env` 追加 `DOCUMENT_ASYNC_ENABLED=true`，**并 force-recreate
> backend 与 worker**（env 变更须重建消费该 env_file 的容器，仓内规则）后才会生效。
> 想切回旧行为：把值改回 false / 删除该键，再 force-recreate backend 与 worker。

---

## 6. Phase 4 验收探针（本批不碰 Oracle ⇒ 无需按业务库可达性分叉）

### 6.1 基本健康

```bash
docker logs qa-backend --tail 20 2>&1 | grep -E "Application startup complete|ERROR" | head -3
curl -s -o /dev/null -w "backend=%{http_code} " http://localhost:8000/api/v1/health
curl -s -o /dev/null -w "frontend=%{http_code}\n" http://localhost:5173/
```

### 6.2 迁移版本 = 0175

```bash
docker exec -i qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "select version_num from alembic_version"'        # = 0175
```

### 6.3 新表结构核对

```bash
docker exec -i qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "select tablename from pg_tables where tablename in ('"'"'document_upload_intent'"'"','"'"'document_processing_job'"'"')"'
# 期望恰好两行

# 部分唯一索引（活动任务每 catalog 一条）与外键
docker exec -i qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "select indexdef from pg_indexes where indexname = '"'"'uq_document_job_active_catalog'"'"'"' | grep -o UNIQUE
docker exec -i qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "select conname from pg_constraint where conname = '"'"'fk_document_job_catalog'"'"'"'
```

### 6.4 旧同步上传仍可用（开关不影响旧入口）

- 登录 admin 后，在浏览器（或 curl 带 Bearer）向 `POST /api/v1/documents/upload` 上传一份 docx
  ⇒ 200/201 回执含 `documentId` / `chunks`，`document_catalog` 多一行。
- 证明兼容期旧路径未被本批改动影响。

### 6.5 开关关闭探针（upload-async ⇒ 409「暂未启用」）

```bash
# 登录 admin 取 token 后（示例占位，按实际登录接口取 token）
# curl -s -X POST http://localhost:8000/api/v1/documents/upload-async \
#   -H "Authorization: Bearer $TOKEN" -H "X-Tenant-Id: default" \
#   -H "Idempotency-Key: probe-1129" -F file=@sample.docx -F documentType=contract
# 期望 HTTP 409，响应 detail/error 含「异步上传暂未启用，请使用 POST /documents/upload」
```

- 同时在浏览器打开上传弹窗上传一份 docx ⇒ **成功**（前端检测到「暂未启用」409 后自动回落旧同步接口）。

### 6.6 Worker 轮询循环

```bash
docker logs qa-document-worker --tail 20 | grep -E "document worker 启动|ERROR"
# 出现 "document worker 启动 workerId=… poll=…s"；持续无 ERROR
```

### 6.7（可选，灰发最后一步）翻开开关验证异步路径

```bash
# ① 追加开关
grep -q DOCUMENT_ASYNC_ENABLED /opt/qa-system/docker/.env || \
  echo 'DOCUMENT_ASYNC_ENABLED=true' >> /opt/qa-system/docker/.env
# ② env 变更须重建 backend 与 worker
qa_compose up -d --no-build --no-deps --force-recreate backend agent-orchestration-worker
qa_compose --profile document up -d --no-build --no-deps --force-recreate document-worker
# ③ 浏览器上传 ⇒ 202 回执 + 行内「已归档，后台处理中」；列表轮询 processing 推进到 SUCCEEDED
# ④ 回退：把该键改回 false / 删除并再次 force-recreate backend + worker
```

---

## 7. 回滚（写死在方案里）

```bash
# ① 先停 document-worker：它直查 0175 新表，降库前必须先停，否则 downgrade 后它查询报错
qa_compose --profile document stop document-worker
#   若要彻底移除：qa_compose --profile document rm -f document-worker

# ② 用【新镜像】降库到 PRE_VER=0174（此时新镜像仍在，能执行 0175 的 downgrade）
docker run --rm --network qa-system_default \
  -v /opt/qa-system/docker/.env:/app/.env:ro \
  qa-system-backend:amd64-1129-document-batch0 \
  alembic downgrade $PRE_VER
docker exec -i qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "select version_num from alembic_version"'                # = 0174

# ③ 换回旧镜像（backend + agent-orchestration-worker + frontend）
docker tag qa-backend:pre-1129-document-batch0 qa-backend:offline
docker tag qa-system_frontend:pre-1129-document-batch0 qa-system_frontend
qa_compose up -d --no-build --no-deps --force-recreate backend agent-orchestration-worker frontend
```

> **`document-worker` 回滚后必须保持停止/移除**：旧镜像里没有 worker 模块，
> 重新拉起会 crash-loop。downgrade 只 drop 本批新建的两张表；开关关闭期它们本无业务数据
> （若已翻开关并有在途任务，先用 `GET /processing` 确认无 QUEUED/LEASED/RUNNING 再降）。
> 前端可单独回滚（不动库）。

---

## 8. 本批明确没做的事

- ❌ **不翻开 `DOCUMENT_ASYNC_ENABLED`**（部署时保持未设/false；翻开是后续独立的灰发动作，见 §6.7）；
- ❌ 不动 postgres / neo4j / milvus / qa-objects 容器与数据；
- ❌ 不改生产 `.env` 的 `SECRET_KEY` / 口令类配置（仅允许追加 `DOCUMENT_ASYNC_ENABLED`，改后必须 force-recreate backend 与 worker）；
- ❌ 不在生产跑任何 seed（本批无 seed）；菜单项与抬头键无需改动；
- ❌ 不验收依赖业务 Oracle 的真实数据路径（本批不碰 Oracle，无需按可达性分叉）；
- ❌ 不做 `document_upload_intent` 的保留期清理（parked 项 M2）；
- ❌ 不处理「仅归档 + 开关关闭」回落旧接口时被同步建索引这一固有限制（parked 项 M7）。
