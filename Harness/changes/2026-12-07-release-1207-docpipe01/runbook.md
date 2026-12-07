# 生产发版 1207-docpipe01：文档管线全量（批 0–5d）+ 生效时间闸 + v1 集合下线通道

- **代码版本**：`main @ 15376bab`（自上次发版 `d89f058d` 起 **321 commits**：文档管线批 0/1/2a/2b-i/ii/iii、版本化向量 3a/3b、图谱试点 4a、多模态 4b、多证据 5a、产物清单 5b、运行看板 5c、页内高亮/REGRAPH 5d、生效时间发布闸、历史引用版本锚定、UI V1.0）
- **部署日期**：2026-12-07（开发机产出镜像与本文档，**宿主机逐条执行**）
- **本次动**：**backend + agent-orchestration-worker + frontend 三个容器重建** + **新增两个容器**：
  `qa-document-worker`（异步处理 Worker，与 backend 同镜像）+ `qa-parse-engine`（PDF/OCR sidecar，新交付镜像）
- **迁移**：**`0174 → 0198`**（24 条：0175–0198；**全部有 downgrade**；其中 0175/0176/0190 等含存量数据回填 ⇒ **pg_dump 必做**）；**回滚边界 PRE_VER = `0174`**（用户 2026-12-07 实测确认）
- **硬约束**：
  1. **显式预迁移**（新 ORM 读新列：parse_run artifact 三列、job 时间列、发布指针等 ⇒ 列不存在时文档模块整体 500）——迁移失败与镜像起不来两个失败面分开；
  2. sidecar 激活需要**两键同时**：`DOCUMENT_ASYNC_ENABLED=true` **且** `PARSE_ENGINE_URL=http://parse-engine:8100`；
  3. **`DOCUMENT_VECTOR_COLLECTION` 本次不设**（保持默认 `v1`）——存量检索逐字节不变红线；v2 切换 = 门控 Phase 5（可另日）；
  4. **worker 同步铁律**：backend 与 agent-orchestration-worker 同镜像，必须一并 recreate。

---

## 0. 一句话说清这次改了什么

| # | 内容 | 影响面 |
|---|---|---|
| 1 | **文档管线批 0/1/2a**：上传异步化（`/upload-async` 202/201 + 幂等 + Worker 租约）、版本表、解析落盘 | 后端 + 前端 + 迁移 0175/0176/0177 |
| 2 | **格式引擎 2b**：PDF（Paddle sidecar 逐页路由）、DOCX/XLSX/PPTX 适配器、作业指导书四契约表 | 后端 + **新容器 parse-engine** + 迁移 0179–0186 |
| 3 | **版本化向量 3a/3b**：`document_embeddings_v2` 底座 + 发布指针 + 检索切换开关（本次**不切**） | 后端 + 迁移 0188–0191 |
| 4 | **图谱 4a + 多模态 4b**：条款候选五态、Fact 入图试点、图片对象/OCR 通用化 | 后端 + 迁移 0192–0194 |
| 5 | **多证据 5a + 产物清单 5b**：跨文档共享 Fact、EVIDENCED_BY 边、artifact_key/hash/coverage | 后端 + 迁移 0195/0196 |
| 6 | **运行看板 5c**：六块指标（队列/耗时/失败率/复核率/证据/召回）+ admin 页 + 任务时间列 | 后端 + 前端 + 迁移 0197/0198 |
| 7 | **页内高亮/REGRAPH 5d**：引用点击 `/preview#blk` 高亮、图谱证据重建端点 | 后端 + 前端 |
| 8 | **生效时间闸 + 历史引用锚定**：未来 effective 不切换、引用锁定版本+位置 | 后端 |

**迁移分组**（24 条，逐条有 downgrade）：0175–0178 管线底座与评估表；0179–0186 格式引擎与作业指导书；0187–0191 字典与索引运行；0192–0194 图谱与图片；0195–0196 factKey 与产物清单；0197–0198 看板时间列与索引。

**验收标准**：
1. `alembic_version` = **0198**；新表 `\dt` 可见 `document_version` / `document_parse_run` / `document_upload_intent` / `document_index_run` / `contract_clause_candidate` / `document_image_object` 等；
2. 上传 docx 走异步链路：202 → 六态流转 → 复核 ACCEPT → 发布 → 问答引用点击打开 `/preview#blk-…` **高亮**；
3. `GET /api/v1/ops-dashboard/summary` admin 200、无 token 401；前端 `/ops-dashboard` 页打开有数据；
4. Worker：`qa-document-worker` Up 非 Restarting；agent-orchestration-worker 镜像与 backend 相同；编排 run QUEUED 正常消费；
5. **检索不回归**：v1 未动（开关保持默认），发版前后同问题答案对照一致。

---

## 1. 交付物（开发机产出，发版前自证；构建后回填本表）

| 文件 | 镜像（→ 生产引用名 §4） | Image ID | 大小 | sha256（tar.gz） |
|---|---|---|---|---|
| `/tmp/qa-backend-amd64-1207-docpipe01.tar.gz` | `qa-system-backend:amd64-1207-docpipe01` | `45acd7411a88` | 545M | `b421f039f39d36fcb60fabb2dcf1604c4aae70fcd68400f33b2ac34b32eef46a` |
| `/tmp/qa-frontend-amd64-1207-docpipe01.tar.gz` | `qa-system-frontend:amd64-1207-docpipe01` | `9a619539461a` | 26M | `2df48d6d98dced08d360ff52c47647460577eb5c0f31f1c6bb722cedab484f4d` |
| `/tmp/qa-parse-engine-amd64-1207-docpipe01.tar.gz` | `qa-parse-engine:amd64-1207-docpipe01` | `bace67904733` | 2.4G | `179eb53dcd8be433b81ccc0f28ccb9a2af69c47bca62656569aee38fcab5e47e` |

**2026-12-07 构建与自检记录**：三镜像 buildx amd64 构建完成；backend 业务层自检（迁移 0190–0198 共 9 条 / contract_regraph_service / backfill CLI / ops_dashboard_service / `import app.main`）全过；前端 bundle = **`index-ueN40Ei8.js`**（关键文案自检过）；parse-engine 复用现役镜像（bace67904733，paddle 3.3.1 + /models 权重在）。
⚠️ parse-engine tar **2.4G**（内含 OCR 模型权重）——scp 与生产磁盘（Phase 0 停下条件）按此量级预估；Phase 4 前端探针的 bundle 文件名按 `index-ueN40Ei8.js` 断言。

> `document-worker` 与 **`agent-orchestration-worker`** 均**不单独出镜像**：compose 引用 `qa-backend:offline`（与生产 backend 引用名一致），Phase 2 把 backend 镜像 `docker tag` 成该名即**同时覆盖三个引用者**；load 脚本会用 `docker-compose config` 复核 worker 实际引用名，不同则自动补 tag。
> `parse-engine` **复用现役镜像**：`docker/parse_engine` 自 2026-12-05（a2f04318）后零变化，现役 `qa-parse-engine:latest`（bace67904733，amd64，含 /models 权重）即为本版内容 —— `docker tag` 打上发版 tag，不重建。
> 若 buildx 元数据黑洞复现（3a 期间实证），走本地 registry 构建路径。

镜像内容自证（开发机构建后执行）：

```bash
docker run --rm --platform linux/amd64 --entrypoint sh qa-system-backend:amd64-1207-docpipe01 -c '
  ls /app/alembic/versions | grep -E "^019" | wc -l      # ≥ 9（0190–0198）
  ls /app/app/services/contract_regraph_service.py        # 5d REGRAPH 在
  ls /app/scripts/backfill_document_embeddings_v2.py      # 3a 回填 CLI 在
  python -c "import app.main" && echo import-ok'
docker run --rm --platform linux/amd64 --entrypoint sh qa-parse-engine:amd64-1207-docpipe01 -c '
  ls /models | grep -E "docling|paddlex" | head -3        # OCR/版面权重在
  python -c "import paddleocr, paddle; print(\"paddle-ok\", paddle.__version__)"   # paddle 3.3.1'
docker run --rm --platform linux/amd64 qa-system-frontend:amd64-1207-docpipe01 sh -c '
  grep -c "运行看板" /usr/share/nginx/html/assets/index-*.js   # ≥1
  grep -c "催货单" /usr/share/nginx/html/assets/index-*.js'    # ≥1（1128 功能不回归）
```

---

## 2. Phase 0 生产预检（只读，⛔ 有停下条件；逐条手工执行）

```bash
# 包装函数（每个新会话先定义）
qa_compose() {
  docker-compose -p qa-system \
    --env-file /opt/qa-system/docker/.env \
    -f /opt/qa-system/docker/docker-compose.centos7.yml "$@"
}

qa_compose config --quiet && echo COMPOSE_OK            # 配置+env 插值
qa_compose config | grep 'image:'                       # v1 无 --images，看镜像引用名（确认 backend/编排worker 引用名）
qa_compose ps                                           # 基线；mysql-demo Exit 1 忽略

# ① compose 入口核对（与包装函数路径冲突 ⇒ 以实测为准并回写本技能）
docker inspect qa-backend --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}'

# ② 迁移基线（用户 2026-12-07 确认生产已在 0174；实测复核）
docker exec qa-postgres sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select version_num from alembic_version"'
echo "PRE_VER=0174"

# ③ health + 磁盘
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8000/api/v1/health
df -h /opt | tail -1                                    # 可用 < 20G = 停（parse-engine tar 2.4G）

# ④ compose 文件中确认【尚无】两个新服务段（已含 = setup 脚本跑过，勿重复）：
grep -n 'document-worker\|parse-engine' /opt/qa-system/docker/docker-compose.centos7.yml || echo 'OK: 两段尚不存在'
# ⑤ .env MINIO 键存在性（document-worker 硬依赖）：
grep -E '^MINIO_ROOT_(USER|PASSWORD)=' /opt/qa-system/docker/.env || echo '⛔ 缺 MINIO 键'
```

**停下条件**：health 非 200；alembic **不是 0174**（若为 0172 ⇒ 1127 未发版，停下对账；若 ≥0175 ⇒ 本批部分已发，停下对账）；磁盘 < 20G；`config --quiet` 报错。

---

## 3. Phase 1 回滚锚点（三者齐备才准进 Phase 2）

```bash
# ① 镜像锚 tag（引用名自带 tag，不能再拼一层）
docker tag qa-backend:offline    qa-backend:pre-1207-docpipe01
docker tag qa-system_frontend    qa-system_frontend:pre-1207-docpipe01
# parse-engine 为新增容器，无 pre 锚（回滚 = stop + 删服务段）

# ② pg_dump（本区间含存量数据回填迁移 0175/0176/0190 ⇒ 必做）
mkdir -p /opt/qa-system/backups
docker exec qa-postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  > /opt/qa-system/backups/pg_pre_1207-docpipe01_$(date +%Y%m%d_%H%M).sql
ls -la /opt/qa-system/backups/ | grep pg_pre_1207    # 0 字节 ⇒ 重跑

# ③ 记录 PRE_VER（Phase 0 ② 已实测 = 0174）
echo "PRE_VER=0174"
```

---

## 4. Phase 2 传输与加载（手工逐步）

开发机传输（**三个 tar + scripts 目录**）：

```bash
scp /tmp/qa-backend-amd64-1207-docpipe01.tar.gz \
    /tmp/qa-frontend-amd64-1207-docpipe01.tar.gz \
    /tmp/qa-parse-engine-amd64-1207-docpipe01.tar.gz \
    <user>@<生产机>:/tmp/
scp -r Harness/changes/2026-12-07-release-1207-docpipe01/scripts \
    <user>@<生产机>:/tmp/release-1207-scripts
```

生产机（先比 sha256，与 §1 表逐字节一致，不一致 ⇒ 停下重传）：

```bash
sha256sum /tmp/qa-backend-amd64-1207-docpipe01.tar.gz \
          /tmp/qa-frontend-amd64-1207-docpipe01.tar.gz \
          /tmp/qa-parse-engine-amd64-1207-docpipe01.tar.gz

docker load -i /tmp/qa-backend-amd64-1207-docpipe01.tar.gz
docker load -i /tmp/qa-frontend-amd64-1207-docpipe01.tar.gz
docker load -i /tmp/qa-parse-engine-amd64-1207-docpipe01.tar.gz

# tag 成 compose 引用名（backend 一份 tag 同时覆盖 backend / 编排worker / document-worker 三个引用者）
docker tag qa-system-backend:amd64-1207-docpipe01  qa-backend:offline
docker tag qa-system-frontend:amd64-1207-docpipe01 qa-system_frontend
docker tag qa-parse-engine:amd64-1207-docpipe01    qa-parse-engine:latest
# ⚠️ 若 Phase 0 `config | grep image:` 显示编排 worker 引用名不是 qa-backend:offline，
#    按实测引用名补一条 docker tag（以 config 输出为准）

docker images --format '{{.Repository}}:{{.Tag}} {{.ID}}' | grep -E 'qa-backend:offline|qa-system_frontend:|qa-parse-engine:latest'
# 三个 Image ID 应为 45acd7411a88 / 9a619539461a / bace67904733
```

---

## 5. Phase 3 切换（顺序硬约束：compose 文件 → .env → 预迁移 → sidecar → backend+worker → document-worker → frontend）

### 3.1 compose 合入两服务段（脚本，幂等、失败自动还原备份）

```bash
bash /tmp/release-1207-scripts/merge_compose_1207_docpipe01.sh
```

脚本内容：
- 生成两个服务段并 **awk 插入到 compose 第一个顶层键（volumes:/networks:）之前**（仍在 services: 内），随后 `config --quiet` 校验，失败还原备份；
- `document-worker` 段按**生产三件套**生成：`image: qa-backend:offline` + `seccomp=unconfined` + `env_file: [.env]` + **certs 挂载** `/opt/qa-system/docker/certs:/etc/qa-certs:ro`（`.env` 的 `SSL_CERT_FILE` 指向此处）+ fonts 挂载 + MINIO 三键显式注入（漏了 ⇒ 任务在 readSourceBytes 必失败至 FAILED）；**不设 depends_on**（纯轮询进程，healthy 条件反增失败面）；
- `parse-engine` 段：`image: qa-parse-engine:latest` + seccomp 放开 + 超时预算 env + healthcheck；**有意不挂 env_file**（无鉴权服务不接秘密，与仓库口径一致）。

### 3.2 .env 追加（脚本，幂等；先改 .env 后 recreate，顺序反了=改了没生效）

```bash
bash /tmp/release-1207-scripts/append_env_1207_docpipe01.sh
```

脚本内容：备份 `.env` → 追加 `DOCUMENT_ASYNC_ENABLED=true` + `PARSE_ENGINE_URL=http://parse-engine:8100`（已存在则跳过并回显现值）；**守卫**：发现 `DOCUMENT_VECTOR_COLLECTION` 已存在则报警（本批口径 = 不设/保持 v1）。

### 3.3 显式预迁移（用【新镜像】跑，0174 → 0198）

```bash
# ⚠️ 临时容器同样必须对齐三件套（2026-11-23 实证雷）：CentOS7 内核 3.10 无 clone3，
#    Docker 19.03 默认 seccomp 对未知 syscall 返回 EPERM ⇒ 第一个线程就
#    can't start new thread。必须 --security-opt seccomp=unconfined；
#    certs 挂载给 asyncpg SSL 用（.env 的 SSL_CERT_FILE 指向 /etc/qa-certs）。
docker run --rm --network qa-system_default \
  --env-file /opt/qa-system/docker/.env \
  --security-opt seccomp=unconfined \
  -v /opt/qa-system/docker/certs:/etc/qa-certs:ro \
  qa-system-backend:amd64-1207-docpipe01 alembic upgrade head 2>&1 | tee /tmp/alembic_1207.log
grep -c 'Running upgrade' /tmp/alembic_1207.log       # 预期 24
docker exec qa-postgres sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select version_num from alembic_version"'
# 期望 0198；任何一条 Running upgrade 报错 ⇒ 停：按 deploy-verify 撞名流程处理，禁止 IF NOT EXISTS
```

### 3.4 历史任务时间戳回填（5c 看板历史窗口；幂等）

> ⚠️ 此刻现役 backend 容器还是旧镜像（recreate 在 3.6）——`qa_compose exec backend` 会报
> `No module named scripts.backfill_job_timestamps`。**用新镜像 docker run 执行**（与 3.3 同款参数）；
> 或等 3.6 recreate 后改用 `qa_compose exec backend python -m scripts.backfill_job_timestamps`。

```bash
docker run --rm --network qa-system_default \
  --env-file /opt/qa-system/docker/.env \
  --security-opt seccomp=unconfined \
  -v /opt/qa-system/docker/certs:/etc/qa-certs:ro \
  qa-system-backend:amd64-1207-docpipe01 python -m scripts.backfill_job_timestamps
# 预期：回填历史终态行 finished_at = updated_time；重复执行幂等（0 行也正常）
```

### 3.5 起新容器 + 重建旧容器

```bash
# ① sidecar（PDF/OCR；先于 backend 起，避免首批任务解析报 sidecar 不可达）
qa_compose --profile parse-engine up -d --no-build --no-deps parse-engine

# ② backend + agent-orchestration-worker 一并 recreate（worker 同步铁律）
qa_compose up -d --no-build --no-deps --force-recreate backend agent-orchestration-worker

# ③ 异步处理 Worker（新增）
qa_compose --profile document up -d --no-build --no-deps document-worker

# ④ frontend
qa_compose up -d --no-build --no-deps --force-recreate frontend
# v1 禁止 --remove-orphans；全程禁止现场 build
```

### 3.6 启动观察

```bash
docker logs -f qa-backend 2>&1 | grep -E "Running upgrade|Application startup complete|ERROR|blocking"
# 三个 worker 容器状态核对（重启循环 = 立即停，走 §worker 同步铁律 30 秒定位）
docker ps --format '{{.Names}}\t{{.Status}}' | grep -E 'backend|worker'
docker inspect qa-backend qa-agent-orchestration-worker --format '{{.Name}} {{.Image}}'  # Image ID 应相同
docker logs qa-agent-orchestration-worker --tail 20 2>&1 | grep -iE 'ValueError|白名单' || echo worker-warmup-ok
docker logs qa-document-worker --tail 20 2>&1 | tail -5
```

---

## 6. Phase 4 验收探针（按本批特性定制）

### 后端探针

```bash
# 新路由注册（403=已注册且 auth 闸生效【本系统匿名拒绝码为 403 非 401】；404=未注册 ⛔）
curl -s -o /dev/null -w 'upload-async %{http_code}\n'  -X POST http://localhost:8000/api/v1/documents/upload-async
curl -s -o /dev/null -w 'ops-dashboard %{http_code}\n' http://localhost:8000/api/v1/ops-dashboard/summary
curl -s -o /dev/null -w 'graph-rebuild %{http_code}\n' -X POST http://localhost:8000/api/v1/documents/999999/graph/rebuild
curl -s -o /dev/null -w 'preview-anchor %{http_code}\n' "http://localhost:8000/api/v1/documents/999999/preview/anchor?blockIds=blk-1"
# 预期四条均 403（匿名被 auth 闸拒；admin 闸在登录后才判 403 与 401 区分无意义，404 才是未注册）

# 新表
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\dt" ' | \
  grep -E 'document_version|document_parse_run|document_upload_intent|document_index_run|contract_clause_candidate|document_image_object'

# 存量红线：v1 集合仍在、未被动过（Milvus 主机名以 backend 容器 env 为准，勿写死）
docker exec qa-backend sh -c 'env | grep -i milvus'          # 取 MILVUS_URI 里的主机名（预期 milvus-standalone）
qa_compose exec backend python -c "
from pymilvus import connections, utility
connections.connect(host='milvus-standalone', port='19530')
print([c for c in utility.list_collections() if 'document' in c])"
# 预期含 document_embeddings（v1，未动）与 document_embeddings_v2（空底座或新建）
```

### 前端探针

```bash
curl -s -o /dev/null -w 'ops-dashboard-page %{http_code}\n' http://localhost:5173/ops-dashboard  # 200
docker exec qa-frontend sh -c 'grep -c "运行看板" /usr/share/nginx/html/assets/index-*.js'        # ≥1
```

### 浏览器端到端（硬刷新）

1. 上传一份 **docx 合同**（选中「上传并建立知识索引」）→ 列表出现处理状态并六态流转 → 复核页条款 ACCEPT → 发布；
2. 问答页提问命中该合同 → 引用卡片点「查看原文」→ 打开 `/preview?versionId=…#blk-…` **滚动高亮**；
3. 上传一份 **PDF** → 引用点击打开原件 + 页号提示（设计内降级）；
4. `/ops-dashboard` 看板打开，六块卡片有数据（刚跑的任务出现在耗时分布）；
5. REGRAPH 冒烟：Neo4j 删掉该文档证据边 → admin 调 `POST /api/v1/documents/{id}/graph/rebuild` → 返回 rebuiltFacts≥1，边恢复；
6. **检索不回归对拍**：同一问题发版前后的答案与引用对照一致（v1 未动的实证）。

**停下条件**：任一 404；docx 全链路卡在 processing/FAILED；看板 500；对拍答案明显漂移。

---

## 7. Phase 5 存量回填与 v2 切换（门控，建议发版稳定后另日执行）

> v2 检索 fail-closed：目录无 `published_index_run_id` ⇒ 检索不返回。**存量旧文档是 v1 时代解析的，没有 `document_parse_run`/新格式 blocks ⇒ v2 回填候选 = 0**，必须走补解析（重新上传或后台补解析进新链）后才可回填。

```bash
# ① 存量覆盖缺口盘点
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c \
  "select count(*) from document_catalog where published_index_run_id is null"'

# ② v2 回填（先预演；注意 Milvus flush 配额 0.1 qps —— 闲时小批跑）
qa_compose exec backend python -m scripts.backfill_document_embeddings_v2 --dry-run
qa_compose exec backend python -m scripts.backfill_document_embeddings_v2

# ③ 覆盖缺口清零（或明确豁免清单）后才切 v2：
#    .env 追加 DOCUMENT_VECTOR_COLLECTION=v2 → 先改后 recreate：
qa_compose up -d --no-build --no-deps --force-recreate backend document-worker
# 一键回退 = .env 移除该键（回 v1）→ recreate。
```

## 8. Phase 6 v1 Milvus 集合下线（强门控；用户裁决在本发版窗口决策时机）

**五个门槛全部满足才准 drop**：
1. Phase 5 已切 `v2` 且稳定运行 ≥24h；
2. 运行看板（新页面）无 error 级严重项；
3. **明确决策不再回退**（v1 drop 后旧镜像检索必空，无直接恢复手段）；
4. v2 实体计数与回填输出 READY 计数对齐；
5. 存量覆盖缺口清零（Phase 5 ①）。

```bash
# 记录 v1 行数（回滚兜底 = 全量重建的对照基准）
qa_compose exec backend python -c "
from pymilvus import connections, utility, Collection
connections.connect(host='milvus-standalone', port='19530')
c = Collection('document_embeddings'); c.flush()
print('v1 num_entities =', c.num_entities)"        # 名字以 list_collections 实测为准

# drop（不可逆 ⛔）
qa_compose exec backend python -c "
from pymilvus import connections, utility
connections.connect(host='milvus-standalone', port='19530')
utility.drop_collection('document_embeddings')
print(utility.list_collections())"
# 后续冒烟：问答检索正常（v2 唯一底座）
```

---

## 9. 回滚（写死在方案里）

### 标准回滚（未进 Phase 5/6）

```bash
# ① 停 backend（保留 frontend 服务旧请求）
qa_compose stop backend

# ② 用【新镜像】降库到 PRE_VER=0174（回滚边界在迁移之前 ⇒ 先降库再换镜像）
docker run --rm --network qa-system_default \
  --env-file /opt/qa-system/docker/.env \
  qa-system-backend:amd64-1207-docpipe01 alembic downgrade 0174
docker exec qa-postgres sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select version_num from alembic_version"'   # = 0174

# ③ 换回旧镜像
docker tag qa-backend:pre-1207-docpipe01   qa-backend:offline
docker tag qa-system_frontend:pre-1207-docpipe01 qa-system_frontend
qa_compose up -d --no-build --no-deps --force-recreate backend agent-orchestration-worker frontend
qa_compose --profile document stop document-worker
qa_compose --profile parse-engine stop parse-engine

# ④ .env 还原（移除两新键；不还原也无害——旧代码不读）
```

**⚠️ 回滚代价声明（必须知情）**：downgrade 到 0174 会 **drop 0175–0198 建的新表**（document_version / document_parse_run / document_index_run / contract_clause_candidate 等）⇒ **发版窗口内新上传的文档目录行与解析产物全部丢失**（MinIO 原件仍在，可重传恢复；完整恢复源 = Phase 1 pg_dump）。旧催货单/采购数据不受影响（0174 及之前）。

### 前端单独回滚（不动库）

```bash
docker tag qa-system_frontend:pre-1207-docpipe01 qa-system_frontend
qa_compose up -d --no-build --no-deps --force-recreate frontend
```

### 若已切 v2 后回滚

先 `.env` 移除 `DOCUMENT_VECTOR_COLLECTION`（回 v1）→ recreate backend → 再走标准回滚（v1 数据未删，检索恢复）。

---

## 10. 本批明确没做的事

- ❌ 不动 postgres / neo4j / milvus(etcd+minio+standalone) / qa-objects / mysql-demo 容器与数据卷；
- ❌ 不改 `SECRET_KEY` / 口令类；.env 仅追加 `DOCUMENT_ASYNC_ENABLED` / `PARSE_ENGINE_URL` 两键；
- ❌ **不默认切 v2、不 drop v1**（Phase 5/6 门控另日；本次发版检索底座仍是 v1）；
- ❌ 不删旧同步上传接口 `/upload`（兼容期保留）、不批量补解析存量文档（Phase 5 决策）；
- ❌ 不动 Neo4j 生产图（4a/5a 写路径由应用侧四眼 ACCEPT 闸控制）；
- ❌ 不带未合 main 的改动；
- ⚠️ Milvus 容器若在本窗口外意外重启 ⇒ **backend / document-worker 必须跟着 recreate**（stale connection 假活雷）。

---

## 关联

- 权威范本：`Harness/changes/2026-11-28-release-1128-numbering/runbook.md`、`Harness/changes/2026-11-22-prod-deploy/runbook.md`
- 批次台账：`Harness/changes/2026-12-0x-batch5*/summary.md`（5a/5b/5c/5d）、`docs/superpowers/specs/2026-12-05-*`
- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md`
