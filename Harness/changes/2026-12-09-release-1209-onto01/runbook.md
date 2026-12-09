# 生产发版 1209-onto01：本体驱动的知识增强 NL2SQL（文档↔本体自动关联 + 文档依据进 SQL 阶段）

> **发版标识**：`1209-onto01`　贯穿镜像 tag / `pre-` 回滚锚 / `pg_pre_` 备份名 / 本目录名。
> **代码版本**：`main @ 22fb73e3`　**迁移**：`0199 → 0200`（仅 1 条，纯新增表，零回填）　**回滚边界 PRE_VER = `0199`**

---

## 0. 一句话说清这次改了什么

| # | 内容 | 影响面 |
|---|---|---|
| 1 | **G1 文档↔本体自动关联**：文档**真正发布后**由 Worker 抽取「这篇文档讲哪些本体类/指标/属性」；置信度 ≥0.85 直接写生效关联，低置信进待复核表（admin 页面逐条接受/否决） | 后端 + **迁移 0200**（`document_entity_relation_candidate` 新表）+ 前端（新页面 `/admin/document-relations-review`） |
| 2 | **G2 按本体对象定位文档**：问答召回命中本体对象 → 用 `entityKeys` 让文档检索**只命中与这些对象关联的文档**，不再全库语义 topK | 后端（两个开关都关时不生效） |
| 3 | **G3 文档依据进 SQL 生成阶段**：不只是计划阶段，SQL 生成阶段也看到文档口径；首次生成与回灌重试用**同一份**依据 | 后端（`CHAT_DOC_CONTEXT_SQL` 开关控制） |
| 4 | **G4 本体口径进 prompt**：本体类 `description` 渲染进 schema 文本；指标 `filter_expression`/`time_grain`/`time_column` 进 KPI 契约 | 后端（**没有开关** ⇒ 生产本体有数据时 schema/契约块会变化，见 §4 红线） |
| 5 | 附带修复：复核页「对象」列被压成竖排单字符（列宽 + 横向滚动） | 前端 |

**迁移分组**（1 条，逐条可逆）：

| revision | 内容 | 可逆性 | 回填 |
|---|---|---|---|
| `0200_doc_entity_relation_candidate` | 新建 `document_entity_relation_candidate` 表（12 列 + 2 索引：部分唯一索引 `uq_doc_rel_candidate_pending(document_id, entity_type, entity_key) WHERE status='PENDING'` + `ix_doc_rel_candidate_status`） | **可逆**（downgrade = drop 表 + drop 索引） | **零回填** |

**验收标准**：

1. `alembic_version` = **0200**；新表 `\dt` 可见 `document_entity_relation_candidate`；
2. 新路由已注册：匿名访问 `GET /api/v1/document-relations-review` ⇒ **403**（本系统匿名拒绝码是 403 非 401）；**404 = 未注册 ⛔**；
3. 新页面 `/admin/document-relations-review` 打开有列表；侧栏出现「文档关联复核」；
4. **问答行为与发版前一致**（两个注入开关默认关 ⇒ 文档依据路径不注入任何块）；
5. Worker 三容器 Up 非 Restarting，且**镜像与 backend 相同**；
6. 存量 `document_entity_relation` 行数**不因发版而变**（发版本身不触发抽取；抽取只在文档**真正发布**那一刻触发）。

> ⚠️ **G4 无开关**：本次发版后，**只要生产本体有数据**，NL2SQL 的 schema 文本与 KPI 契约块就与发版前**逐字不同**。这是设计内的（本体口径本就该进 prompt），但**不能宣称「prompt 逐字不变」** ⇒ §4 的对拍红线只针对「文档依据路径不变 + 既有 SQL 生成结果不劣化」。

---

## 1. 交付物（开发机已产出，发版前自证）

| 文件（开发机） | 生产落地路径 | 镜像（→ 生产引用名） | Image ID | 大小 | sha256（tar.gz） |
|---|---|---|---|---|---|
| `qa-backend-amd64-1209-onto01.tar.gz` | `/home/qa-system/docker-rpms/` | `qa-system-backend:amd64-1209-onto01` → tag 成 `qa-backend:offline` | `638ee2165050` | 486M | `0c7b18339fca8c207e3572d44467762c30f55c8808012cb6452a9b7ea1fdb935` |
| `qa-frontend-amd64-1209-onto01.tar.gz` | `/home/qa-system/docker-rpms/` | `qa-system-frontend:amd64-1209-onto01` → tag 成 `qa-system_frontend` | `db3a6737f13f` | 26M | `c14df343561a74145fe1b5ef50dbc2b5be2c3fd73578952b3a56b1235705b2f3` |

**镜像内容自证（已执行，全过）**：

```
0200-in-image
OK   app/services/document_relation_extraction_service.py
OK   app/services/document_relation_extraction_prompt.py
OK   app/services/knowledge_entity_keys.py
OK   app/api/v1/document_relations_review.py
route-in-main          ← main.py 已注册路由
route-in-testapp       ← _testapp.py 已注册路由
import-ok              ← python -c "import app.main"
0200 (head)            ← alembic heads = 0200（无多头）
```

前端 bundle 自证：`document-relations-review` ×2、`文档关联复核` ×1、`运行看板` ×1（既有功能不回归）、bundle = **`index-D9qgiQmX.js`**（与本地验证时一致）。

> **`document-worker` 与 `agent-orchestration-worker` 均不单独出镜像**：compose 引用 `qa-backend:offline`（与生产 backend 引用名一致），Phase 2 把 backend 镜像 `docker tag` 成该名即**同时覆盖三个引用者**。load 脚本会用 `docker-compose config` 复核 worker 实际引用名，不同则自动补 tag。
> **`parse-engine` 本批零变更** ⇒ 复用现役镜像 `bace67904733`，不重建、不重传（2.4G tar，避免无谓传输）。

### ⚠️ 构建期发现并修掉的体积问题（`node_modules` 烤进后端镜像）

**首轮构建产出的后端镜像 2144M，比 1208 的 1727M 还大 417M**，而本批只加了 47 个文件（+3842 行）。根因：`.dockerignore` 只排了 `frontend/node_modules/`，**漏了 `backend/node_modules/`**（`backend/package.json` 有一个 `@deepseek-ai/dsh` 依赖 ⇒ 8 月遗留的 343M 未跟踪目录）。

**为什么之前没暴露**：历史发版都在**干净 worktree** 里构建（那里没有这个未跟踪目录）；本次在**主仓工作区**构建就中招了。

**已修**：`.dockerignore` 增加 `backend/node_modules/` 与 `node_modules/` ⇒ 重建后 **488M**（`/app` 480M，`node_modules` 已排除）。**本 runbook 的镜像都是修完后重建的。**

**判别方法（下次发版沿用）**：构建后对比 `docker image inspect <img> --format '{{.Size}}'`，若比上一版大出与代码量不相称的量级 ⇒ 查 `docker run --rm --entrypoint sh <img> -c 'du -sh /app; ls /app'`。

---

## 2. Phase 0 生产预检（只读，⛔ 有停下条件）

```bash
# 包装函数（每个新会话先定义）
qa_compose() {
  docker-compose -p qa-system \
    --env-file /opt/qa-system/docker/.env \
    -f /opt/qa-system/docker/docker-compose.centos7.yml "$@"
}

# ① compose 入口核对（权威来源 = 现役容器的 label，不要靠 ls 猜）
docker inspect qa-backend --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}'
# 停下条件：输出的文件列表里没有 docker-compose.centos7.yml ⇒ 停下（方案前提不成立）

# ② 配置 + env 插值
qa_compose config --quiet && echo COMPOSE_OK
# 停下条件：非 0 ⇒ 停下

# ③ 镜像引用名（v1 没有 config --images）
qa_compose config | grep 'image:'
# 停下条件：没有 qa-backend:offline ⇒ 停下（Phase 2 的 tag 目标名变了）

# ④ 现役容器与镜像（记录回滚锚点要用）
docker ps --format '{{.Names}}\t{{.Status}}'
docker inspect qa-backend qa-agent-orchestration-worker qa-document-worker --format '{{.Name}} {{.Image}}'
# 停下条件：三个 worker/backend 不在 ⇒ 记录实际在跑哪些（1208 起有 document-worker）

# ⑤ 现役前端 bundle（记录备用）
docker exec qa-frontend sh -c 'ls /usr/share/nginx/html/assets/ | grep index-.*\.js'
# 停下条件：取不到 ⇒ 停下

# ⑥ 迁移版本（★ 本批关键：不是 0199 就要停下来重新评估迁移窗口）
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select version_num from alembic_version"'
# 停下条件：≠ 0199 ⇒ 停下。迁移窗口按实测值重算，PRE_VER 同步改

# ⑦ 健康检查 ×2 + 磁盘
curl -s -o /dev/null -w 'health %{http_code}\n' http://localhost:8000/health
df -h /opt/qa-system
# 停下条件：health 非 200；磁盘可用 < 3G（backend tar 486M + 解包余量）

# ⑧ 生产文档存量（评估抽取副作用面；不发版也会变）
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
select count(*) as total,
       count(*) filter (where ai_context_enabled) as ai_on,
       count(*) filter (where published_version_id is not null) as published
from document_catalog"'
# 停下条件：无（记录基线，用于 Phase 4 对照）

# ⑨ 现有生效关联基线（发版不应改变它）
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
select count(*) from document_entity_relation"'
```

---

## 3. Phase 1 回滚锚点（⚠️ 三者齐备才准进 Phase 2）

```bash
# ① 回滚锚 tag（引用名自带 tag ⇒ 不能再拼一层，两个冒号非法）
docker tag qa-backend:offline  qa-backend:pre-1209-onto01
docker tag qa-system_frontend qa-system_frontend:pre-1209-onto01
docker images --format '{{.Repository}}:{{.Tag}}' | grep pre-1209-onto01
# 停下条件：两个 tag 都没出现 ⇒ 停下

# ② PG 备份
mkdir -p /opt/qa-system/backups
BK=/opt/qa-system/backups/pg_pre_1209-onto01_$(date +%Y%m%d_%H%M).sql
docker exec qa-postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$BK"
ls -lh "$BK"
# 停下条件：0 字节 ⇒ 重跑（备份无效不能进 Phase 2）

# ③ 记录 PRE_VER（= 回滚 downgrade 边界）
echo "PRE_VER=0199" | tee /tmp/qa-1209-onto01-prever.txt
# 停下条件：与 Phase 0 ⑥ 实测的 alembic_version 不一致 ⇒ 停下
```

**三者齐备（pre- tag ×2 + 非空 pg_dump + PRE_VER）才准进 Phase 2。**

---

## 4. Phase 2 传输

```bash
# ① 传输到生产镜像落地目录（开发机执行 scp 更快）
DEST=/home/qa-system/docker-rpms
ssh root@<生产IP> "mkdir -p $DEST"
scp /tmp/qa-backend-amd64-1209-onto01.tar.gz  root@<生产IP>:$DEST/
scp /tmp/qa-frontend-amd64-1209-onto01.tar.gz root@<生产IP>:$DEST/
# 附交付脚本（抽取冒烟，Phase 4 用）
scp Harness/changes/2026-12-09-release-1209-onto01/scripts/probe_relation_extraction_1209_onto01.sh \
  root@<生产IP>:$DEST/

# ② 先比 sha256（不一致 ⇒ 停下重传，不要 load）
cd $DEST
sha256sum qa-backend-amd64-1209-onto01.tar.gz
# 期望 0c7b18339fca8c207e3572d44467762c30f55c8808012cb6452a9b7ea1fdb935
sha256sum qa-frontend-amd64-1209-onto01.tar.gz
# 期望 c14df343561a74145fe1b5ef50dbc2b5be2c3fd73578952b3a56b1235705b2f3

# ③ load
docker load -i $DEST/qa-backend-amd64-1209-onto01.tar.gz
docker load -i $DEST/qa-frontend-amd64-1209-onto01.tar.gz

# ④ tag 成 compose 引用名（一份 backend 镜像同时覆盖 backend + 两个 worker）
docker tag qa-system-backend:amd64-1209-onto01 qa-backend:offline
docker tag qa-system-frontend:amd64-1209-onto01 qa-system_frontend

# ⑤ 复核 worker 实际引用名（不同则补 tag）
qa_compose config | grep -A3 'agent-orchestration-worker\|document-worker' | grep 'image:'
# 若 worker 引用名不是 qa-backend:offline ⇒ 按实际名补 docker tag

# ⑥ Image ID 核对（应与 §1 一致）
docker images --format '{{.Repository}}:{{.Tag}} {{.ID}}' | grep -E 'qa-backend:offline|qa-system_frontend|amd64-1209-onto01'
# 停下条件：Image ID 与 §1 不一致 ⇒ 停下
```

---

## 5. Phase 3 切换（顺序硬约束：预迁移 → backend+两个 worker → frontend）

### 5.1 显式预迁移（用【新镜像】跑，0199 → 0200）

> ⚠️ 临时容器必须对齐生产三件套（2025-11-23 实证雷）：CentOS7 内核 3.10 无 clone3，Docker 19.03 默认 seccomp 对未知 syscall 返回 EPERM ⇒ 第一个线程就 `can't start new thread`。必须 `--security-opt seccomp=unconfined`；certs 挂载给 asyncpg SSL 用。

```bash
docker run --rm --network qa-system_default \
  --env-file /opt/qa-system/docker/.env \
  --security-opt seccomp=unconfined \
  -v /opt/qa-system/docker/certs:/etc/qa-certs:ro \
  qa-system-backend:amd64-1209-onto01 alembic upgrade head 2>&1 | tee /tmp/alembic_1209.log
grep -c 'Running upgrade' /tmp/alembic_1209.log   # 预期 1（仅 0200；若输出 0 且版本已 0200 = 已发过，无害）
docker exec qa-postgres sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select version_num from alembic_version"'
# 期望 0200
# ⛔ 任何一条 Running upgrade 报错 ⇒ 停：走 deploy-verify 撞名流程处理，禁止 IF NOT EXISTS
```

> 0200 是**纯新增表**，零数据回填 ⇒ 迁移本身没有数据风险；**但仍必须先迁移再换镜像**（新 ORM 读新表 ⇒ 表不存在时新页面 500）。

### 5.2 菜单 seed（新增页面入口；幂等，只 INSERT 不存在）

```bash
# 现役 backend 容器还是旧镜像 ⇒ 用【新镜像】docker run 执行（参数同 5.1）
docker run --rm --network qa-system_default \
  --env-file /opt/qa-system/docker/.env \
  --security-opt seccomp=unconfined \
  -v /opt/qa-system/docker/certs:/etc/qa-certs:ro \
  qa-system-backend:amd64-1209-onto01 python -m scripts.seed_menu_config
# 或等 5.3 recreate 后用：qa_compose exec backend python -m scripts.seed_menu_config

docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
select code, path from menu_config where code = '"'"'item.documentRelationReview'"'"'"'
# 期望一行：item.documentRelationReview | /admin/document-relations-review
```

### 5.3 起新容器（backend + 两个 worker 一并 recreate）

```bash
# ★ worker 同步铁律：backend 与两个 worker 同镜像，必须一并 recreate。
#   只换 backend ⇒ worker 跑旧代码 ⇒ warmUp 校验 handler_ref 失败 ⇒ ValueError
#   ⇒ restart 循环 ⇒ 编排 run 永远 QUEUED ⇒ 前端报「超时」（而 DB/网络/SQL 全正常）。
qa_compose up -d --no-build --no-deps --force-recreate backend agent-orchestration-worker
qa_compose --profile document up -d --no-build --no-deps --force-recreate document-worker

# frontend（最后）
qa_compose up -d --no-build --no-deps --force-recreate frontend
# v1 禁止 --remove-orphans；全程禁止现场 build
```

### 5.4 .env —— **本批不改**

两个注入开关 `CHAT_DOC_CONTEXT` / `CHAT_DOC_CONTEXT_SQL` **默认关**（代码内 `os.environ` 读不到即关）⇒ **本批不需要追加任何 .env 行**。

> ⚠️ 若后续要灰度开启：**先改 .env 后 recreate**（顺序反了 = 改了没生效，restart 无效）。且**一次只开一个**：
> 1. 先只开答案阶段 `CHAT_DOC_CONTEXT=1`；
> 2. 观察引用是否合理、是否出现「文档称 X / 数据为 Y」的冲突提示；
> 3. 再开 SQL 阶段 `CHAT_DOC_CONTEXT_SQL=1`（此时才会构造 entityKeys 并只检索关联文档）。
>
> 抽取总开关 `DOCUMENT_RELATION_EXTRACT_ENABLED` 读 **`system_config` 表**（不是环境变量），行缺失 ⇒ 默认开 ⇒ **发版后新发布的文档会自动抽取**。要临时停：
> ```sql
> INSERT INTO system_config (key, value, description, updated_time)
> VALUES ('DOCUMENT_RELATION_EXTRACT_ENABLED', 'false', '本体关联自动抽取总开关', now())
> ON CONFLICT (key) DO UPDATE SET value = 'false', updated_time = now();
> ```
> ⚠️ 只有**字面量 `"false"`** 才关；`"0"` / `"off"` 会被当作**开启**。

### 5.5 启动观察

```bash
docker logs -f qa-backend 2>&1 | grep -E "Running upgrade|Application startup complete|ERROR|blocking"

# 三个 worker 状态核对（重启循环 = 立即停，走 §worker 同步铁律 30 秒定位）
docker ps --format '{{.Names}}\t{{.Status}}' | grep -E 'backend|worker'
docker inspect qa-backend qa-agent-orchestration-worker qa-document-worker --format '{{.Name}} {{.Image}}'
# 停下条件：三个 Image ID 不一致 ⇒ 停下（说明有 worker 没换镜像）

docker logs qa-agent-orchestration-worker --tail 20 2>&1 | grep -iE 'ValueError|白名单' || echo worker-warmup-ok
docker logs qa-document-worker --tail 20 2>&1 | tail -5
```

---

## 6. Phase 4 验收探针（按本批特性定制）

### 后端探针

```bash
# 新路由注册（403=已注册且 auth 闸生效；404=未注册 ⛔）
curl -s -o /dev/null -w 'review-list %{http_code}\n' 'http://localhost:8000/api/v1/document-relations-review?status=PENDING'
curl -s -o /dev/null -w 'review-extract %{http_code}\n' -X POST 'http://localhost:8000/api/v1/document-relations-review/extract?catalogId=1'
# 预期两条均 403（匿名被 auth 闸拒）

# 新表
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\dt"' | \
  grep -E 'document_entity_relation_candidate'

# 既有功能不回归（抽几个 1208 已注册的路由）
curl -s -o /dev/null -w 'home-overview %{http_code}\n'  http://localhost:8000/api/v1/home/overview
curl -s -o /dev/null -w 'ops-dashboard %{http_code}\n' http://localhost:8000/api/v1/ops-dashboard/summary
curl -s -o /dev/null -w 'upload-async %{http_code}\n'   -X POST http://localhost:8000/api/v1/documents/upload-async

# ★ 红线：存量生效关联行数与 Phase 0 ⑨ 基线一致（发版本身不触发抽取）
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
select count(*) from document_entity_relation"'
```

### 前端探针

```bash
curl -s -o /dev/null -w 'review-page %{http_code}\n' http://localhost:5173/admin/document-relations-review   # 200
docker exec qa-frontend sh -c 'grep -c "文档关联复核" /usr/share/nginx/html/assets/index-*.js'    # ≥1
docker exec qa-frontend sh -c 'grep -c "运行看板" /usr/share/nginx/html/assets/index-*.js'          # ≥1（不回归）
docker exec qa-frontend sh -c 'ls /usr/share/nginx/html/assets/ | grep index-.*\.js'                  # index-D9qgiQmX.js
```

### 浏览器端到端（硬刷新）

1. 登录 → 侧栏「业务基础信息」下出现「**文档关联复核**」⇒ 点进去有列表（生产暂无候选 ⇒ 空列表正常）；
2. `/admin/document-relations-review` 页面表格列不挤压（「对象」列横排可读）；
3. **问答行为不变**：问一个 KPI 问题（如「供应商逾期率」），答案与发版前对照 —— 应当一致（G4 会让 schema/契约块变，**但生成的 SQL 与答案结论不应劣化**；若答案明显漂移，先查是否 G4 的口径渲染引入了歧义）；
4. `/home`、`/ops-dashboard`、`/chat` 三页正常打开；
5. 采购 Copilot「到货跟踪」等编排类功能**不报超时**（worker 落后的典型症状）。

**停下条件**：任一 404；worker Restarting；问答答案明显漂移；编排功能超时。

### 抽取冒烟（**可选，建议在灰度窗口做，不阻塞发版**）

生产有 51 篇 AI 可用文档、36 篇已发布 ⇒ 可选一篇做端到端验证：

```bash
# 脚本版（自动挑文档 + 登录 + 打印两张表；口令只从环境变量来）
ADMIN_USER=admin ADMIN_PASSWORD='<口令>' \
  bash /home/qa-system/docker-rpms/probe_relation_extraction_1209_onto01.sh

# 等价的手工版
curl -s -X POST "http://localhost:8000/api/v1/document-relations-review/extract?catalogId=<已发布且 ai_context_enabled 的 catalogId>" \
  -H "Authorization: Bearer <ADMIN_TOKEN>"
# 返回 {"auto":N,"pending":M,"skipped":K}
# auto>0 ⇒ 写入了 document_entity_relation；pending>0 ⇒ 进了待复核表

# 复核页应能看到候选；接受一条 ⇒ 生效关联 +1
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
select id, entity_type, entity_key, round(confidence::numeric,2) as conf, status
from document_entity_relation_candidate order by id desc limit 10"'
```

> ⚠️ **抽取要花 LLM token**（实测一次 17865 prompt tokens，cost_source=measured）⇒ 生产文档多时逐篇补跑不经济。建议**先手动跑 1 篇验证链路**，存量批量抽取另作门控任务。

---

## 7. 回滚（写死在方案里）

### 标准回滚（0200 纯新增表，回滚代价极小）

```bash
# ① 停 backend（保留 frontend 服务旧请求）
qa_compose stop backend

# ② 用【新镜像】降库到 PRE_VER=0199（drop 新表）
docker run --rm --network qa-system_default \
  --env-file /opt/qa-system/docker/.env \
  --security-opt seccomp=unconfined \
  -v /opt/qa-system/docker/certs:/etc/qa-certs:ro \
  qa-system-backend:amd64-1209-onto01 alembic downgrade 0199
docker exec qa-postgres sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select version_num from alembic_version"'   # = 0199

# ③ 换回旧镜像
docker tag qa-backend:pre-1209-onto01 qa-backend:offline
docker tag qa-system_frontend:pre-1209-onto01 qa-system_frontend
qa_compose up -d --no-build --no-deps --force-recreate backend agent-orchestration-worker frontend
qa_compose --profile document up -d --no-build --no-deps --force-recreate document-worker

# ④ .env 无需还原（本批未改 .env）
# ⑤ 菜单：回滚后新页面 404，侧栏菜单项仍在（无害）⇒ 可选删除：
#    docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
#    delete from menu_config where code = '"'"'item.documentRelationReview'"'"'"'
```

**回滚代价**：downgrade 只 drop `document_entity_relation_candidate` 表 ⇒ 丢失 = **待复核候选行**（低置信关联，可重跑抽取再生）；**`document_entity_relation` 生效关联不动**（0199 之前就有这张表）；文档/本体/检索全不动。

### 只回前端（不动库）

```bash
docker tag qa-system_frontend:pre-1209-onto01 qa-system_frontend
qa_compose up -d --no-build --no-deps --force-recreate frontend
```

### 停抽取（不换镜像，最快的止血）

```sql
INSERT INTO system_config (key, value, description, updated_time)
VALUES ('DOCUMENT_RELATION_EXTRACT_ENABLED', 'false', '本体关联自动抽取总开关', now())
ON CONFLICT (key) DO UPDATE SET value = 'false', updated_time = now();
```
（改 DB 即生效，无需重启；下次抽取即读新值。）

---

## 8. 本批明确没做的事

- ❌ **不改 `.env`**：两个注入开关保持默认关 ⇒ 文档依据路径不注入任何块；
- ❌ **不改 `SECRET_KEY` / 任何口令类**；
- ❌ **不动 `parse-engine`**：本批零变更，复用现役镜像 `bace67904733`；
- ❌ **不动 Milvus**：没有向量底座变更，不切 `DOCUMENT_VECTOR_COLLECTION`；
- ❌ **不动 Neo4j**：本批的关系表是 PG 侧的弱关联，不建图边；
- ❌ **不做存量文档批量抽取**：53 篇文档逐篇跑 LLM 成本高（实测单篇 17865 prompt tokens），另作门控任务；
- ❌ **不改 SQL Guard 与只读约束**；
- ❌ **不带未合 main 的改动**：构建源 = `main @ 22fb73e3`，`git status` 净树已核；
- ❌ **不改 `related_entities` 的匹配口径**（本批只修了「C-1 大小写归一」，两侧都大写 ⇒ 集合交集判定）；
- ❌ **不改生产 `document_entity_relation` 存量行**（含 2 条历史行，其中 1 条 `entity_key=到货及时率` 不是规范名 ⇒ 不参与对象过滤，属既有状态，本批不动）。
