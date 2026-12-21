# 生产发版方案 · `1221-v14b47`

> **发版标识**：`1221-v14b47`（贯穿四处：镜像 tag / `pre-` 回滚锚 tag / `pg_pre_` 备份文件名 / 本目录名）
> **日期**：2026-12-21　｜　**源 commit**：`28277190`（main，第 8 次 CI 基线重算后）
> **范围**：backend + frontend 双端
> **方案状态**：⏳ **本地部署验证中** → 本地通过后才进生产 Phase 0
> **结构**：对齐 `Harness/changes/2026-11-22-prod-deploy/runbook.md`（Phase 0–8），固定值已预填

---

## §0 这次改了什么

### 0.1 一句话

V1.4 第四至第七批（10 个任务包 + 4 条补做线）全部交付入 main：语义编译 C4 契约、开放 API/MCP 与委托授权、AI 应用管理、对象实例与指标知识融合、规则函数与动作绑定沙箱、采购只读演示、Agent Runtime 契约冻结、采购口径修复、单位口径隔离、术语候选底座、关联有效期窗口。**全部功能开关默认关闭 ⇒ 部署后默认行为等价今天**。

### 0.2 PR 清单（#261–#275，全部已合入 main）

| PR | 内容 | 迁移 |
|---|---|---|
| #261 | A03 结论↔证据绑定生产链路接通 + 导出引用块 + 回查原因码 + 锚点定位符 | 0220 |
| #262 | D03 本体卡片与生效绑定（墓碑父类收紧 + 并发改父行锁 + 生效计数自洽） | — |
| #263 | ONT-04 对象实例与指标知识融合（4 个只读端点 + 渐进面板） | — |
| #264 | ONT-05 规则函数与动作绑定隔离沙箱（C6 试算/授权/执行） | 0221 |
| #265 | ONT-06 采购只读演示与运营验证（真值/只读负例/缺口登记） | — |
| #266 | P1-04 运行态语义编译（C4 受控查询契约 + 语义版本标识） | — |
| #267 | P1-10 开放 API 与 MCP（映射表/统一错误/只读 REST/外部只读守卫） | — |
| #268 | P1-06 Agent Runtime（工具/租约/执行上下文契约 + 只读运行时边界） | — |
| #269 | 采购口径修复（组织/关闭/无日期/净收货 + 缓存新鲜度 + 撤权历史重验） | — |
| #270 | P1-08 AI 应用管理（清单/状态流转/统一解析/采购迁移/第二应用） | 0222 |
| #271 | 接线消费线（ONT-04↔C4、ONT-05↔语义版本/执行上下文） | 0223 |
| #272 | UNIT_GROUPING 单位口径隔离 + 术语候选/待审技术底座 | 0224 |
| #273 | P1-10 委托授权接线（接 P1-08 应用清单与授权） | — |
| #274 | 关联有效期窗口列 + 有效期判定口径 SSOT | 0225 |
| #275 | 关联有效期窗口写入口（可选参数 + 写前校验 + 审计留痕） | — |

### 0.3 迁移表（`0217` → `0225`，**共 9 条**）

| revision | 内容 | 类型 | 可逆性 |
|---|---|---|---|
| 0217 | `session_token_usage` 增执行号列 | DDL 3 | ✅ 可逆（纯加列，零数据回填） |
| 0218 | 证据信封 + 绑定（asset/version/chunk/pointer/locator） | DDL 19 | ✅ 可逆 |
| 0219 | `semantic_release` 增 `base_release_id` | DDL 3 | ✅ 可逆 |
| 0220 | `claim_evidence.claim_id` 放宽可空 + 增 `session_id` | DDL 3 | ✅ 可逆（downgrade 对 `claim_id IS NULL` 行**抛错不静默删**） |
| 0221 | ONT-05 隔离沙箱 10 张 `ont05_*` 表 | DDL 30 | ✅ 可逆 |
| 0222 | P1-08 AI 应用管理 9 张 `ai_application*` 表 | DDL 28 | ✅ 可逆 |
| 0223 | `ont05_intent`/`ont05_run` 增 `step_id`/`attempt` | DDL 4 | ✅ 可逆 |
| 0224 | 术语评审状态机 + version + 生效窗口 + `evaluation_ref` | DDL 22 | ✅ 可逆 |
| 0225 | `document_entity_relation` 增 `valid_from`/`valid_to` + CHECK | DDL 4 | ✅ 可逆（downgrade 删列 ⇒ **会丢已写入的窗口值**） |

> ✅ **全部 9 条迁移均为纯 DDL，零数据回填**（逐文件核对 DML=0）⇒ 无「回填匹配 0 行」类风险。
> ⚠️ 但 **0225 的 downgrade 会删列** ⇒ 已写入的关联有效期窗口**不可逆** ⇒ pg_dump 锚点必须做。

### 0.4 新增功能开关（**全部默认 False ⇒ 部署后行为等价今天**）

| 开关 | 作用 | 默认 |
|---|---|---|
| `ENABLE_OBJECT_KNOWLEDGE` | ONT-04 对象实例/指标/知识面板（4 个只读端点） | **false** |
| `ENABLE_ONTOLOGY_ACTIONS` | ONT-05 规则函数与动作绑定沙箱 | **false** |
| `ENABLE_SEMANTIC_QUERY` | P1-04 C4 受控查询契约 | **false** |
| `ENABLE_AI_APPLICATIONS` | P1-08 AI 应用管理 | **false** |
| `ENABLE_TERM_DICTIONARY_REVIEW` | 术语评审（确认/拒绝/回滚入口） | **false** |

⇒ **本批发版不需要改 `.env`** ⇒ 部署后新功能面全部不出现（404），既有功能零变化。
⇒ 后续「开闸」是**独立的第二次动作**，需按 §Phase 3 的「先改 .env 后 recreate」铁律单独走，且**须先过业务/发布裁决**（见 `Harness/changes/2026-12-21-v14-batch47-handover/blockers.md`）。

### 0.5 验收标准

- health 200；`alembic current` = **0225**；9 张 `ont05_*` / 9 张 `ai_application*` / `ai_knowledge_snapshot` 等新表存在；`document_entity_relation` 有 `valid_from`/`valid_to` 两列；
- **worker 与 backend Image ID 相同**（`qa-backend` / `qa-agent-orchestration-worker` / `qa-document-worker` 三个消费者全部同步）；
- 新开关默认关 ⇒ 对应路由 **404**（= 未注册）；既有路由 **401/403**（= 已注册且鉴权生效）；
- 前端 bundle 含新增文案且**不含**未合 main 的改动；
- 编排 run 的 `QUEUED` 堆积不增长（worker 正常消费）。

---

## §本地部署（先本地、验证通过再生产）

### L1 备份（已完成）

```bash
# 本地 dev 库（0216 状态）→ /tmp/v14b47/
docker exec qa-postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  > /tmp/v14b47/local_pg_pre_1221-v14b47.sql
# 结果：139,597,355 字节、exit 0
```

### L2 构建 amd64 镜像（与生产同一份产物）

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system
TAG=amd64-1221-v14b47
# ⚠️ **backend 必须显式指定 amd64 基础镜像**（2026-12-21 实测踩坑）：
#    本机（arm64）同时存在 `qa-system-backend-base:2026-11`（arm64）与
#    `qa-system-backend-base:2026-11-amd64`（amd64）；Dockerfile 默认取前者
#    ⇒ buildx 为 amd64 平台去 registry 找它的 amd64 变体 ⇒ 报
#    `failed to copy: httpReadSeeker: read past expected size` ⇒ 构建失败。
# ⚠️ **必须显式指定 amd64 基础镜像**（本机 arm64 同时存在两版 base；
#    默认取到 arm64 版 ⇒ buildx 为 amd64 平台去 registry 找变体 ⇒
#    `failed to copy: httpReadSeeker: read past expected size` ⇒ 构建失败）。
docker buildx build --platform linux/amd64 \
  --build-arg RUNTIME_BASE=qa-system-backend-base:2026-11-amd64 \
  -f docker/Dockerfile.backend -t qa-system-backend:amd64-1221-v14b47b --load .
docker buildx build --platform linux/amd64 \
  -f docker/Dockerfile.frontend -t qa-system-frontend:amd64-1221-v14b47b --load .

# 本地日常用（arm64 原生，脱离 qemu 模拟）：
docker buildx build -f docker/Dockerfile.backend  -t qa-system-backend:latest  --load .
docker buildx build -f docker/Dockerfile.frontend -t qa-system-frontend:latest --load .
```

### L3 tag 成 compose 引用名（**三个消费者都要**）

```bash
TAG=amd64-1221-v14b47
docker tag qa-system-backend:$TAG  qa-system-backend                      # backend（compose 派生名）
docker tag qa-system-backend:$TAG  qa-system-agent-orchestration-worker   # 编排 worker（派生名）
docker tag qa-system-backend:$TAG  qa-backend:offline                     # document-worker（显式 image）
docker tag qa-system-frontend:$TAG qa-system-frontend                     # frontend（派生名）
```

### L4 切换（本地 compose v2）

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system
docker compose -f docker/docker-compose.yml up -d --no-build --no-deps --force-recreate \
  backend agent-orchestration-worker document-worker frontend
```

> ⚠️ **backend / 编排 worker / document-worker 必须一起 recreate** —— 三者同源镜像；只换 backend 会让 worker 跑旧代码 ⇒ `warmUp` 校验 `handler_ref 不在 BUILTIN 白名单` ⇒ ValueError ⇒ restart 循环 ⇒ 编排 run 永 QUEUED ⇒ 前端报「超时」（2026-11-27 本地实证）。

### L5 迁移（容器启动即自动）

`backend` 容器 CMD 自带 `alembic upgrade head` ⇒ 本地会 **0216 → 0225** 自动升级 9 条。
复核：

```bash
docker exec qa-backend alembic current          # 期望 0225 (head)
docker logs qa-backend 2>&1 | grep -E "Running upgrade|Application startup complete|ERROR"
```

### L6 本地冒烟

见 §Phase 4 的探针清单（本地版：探针 URL 用 `localhost:8000`，worker 容器名相同）。

---

## §1 交付物（构建完成后填入）

| 项 | 值 |
|---|---|
| backend 镜像 | **`qa-system-backend:amd64-1221-v14b47b`** |
| frontend 镜像 | **`qa-system-frontend:amd64-1221-v14b47b`** |
| backend tar | `/tmp/v14b47/qa-backend-1221-v14b47b.tar.gz`（569,688,149 字节） |
| frontend tar | `/tmp/v14b47/qa-frontend-1221-v14b47b.tar.gz`（27,556,746 字节） |
| sha256 | backend `f03d3c8c0e8d25a1465251edd037ebf6af96c363bfb6ce7f72eb25c1ac85a52b`<br>frontend `43095f1f87fbe49fc5cceda6d3fa969b6d23abceecf3588859073b2102be2ace` |
| 大小 | backend 572MB（镜像）/ 570MB（tar.gz）　｜　frontend 27.6MB（镜像）/ 27.6MB（tar.gz） |
| 内容自证 | ✅ backend：`uname -m`=x86_64、**pymilvus 2.4.15 + setuptools 80.10.2**、迁移 0217–0225 **九件**齐全、4 个新模块在位（`relation_validity` / `procurement_unit_capability` / `ai_application_manifest` / `open_api_delegation`）、`alembic heads`=**0225 (head)**<br>✅ frontend：`uname -m`=x86_64、bundle `index-BuDW1Hu3.js` 含「实例与知识」 |
| 源 commit | `77962359`（main，20 个 PR 全部合入后） |

> ⚠️ **旧标识 `amd64-1221-v14b47` 的 tar 已作废**：#279（`77962359`）把依赖从
> `pymilvus>=2.4.0` 收紧为 **`pymilvus>=2.4.0,<2.5`** 并新增 **`setuptools<81`**
> （客户端与服务端大版本配对：3.x 客户端的 `load()` 与 milvus 2.4.6 语义不兼容 ⇒
> 新建集合加载不起来 ⇒ 本体召回 100% 降级）⇒ 旧镜像的依赖已过时，**不得再传生产**。
>
> **本地镜像（日常开发）**：另建 **arm64** 版（`qa-system-backend:latest` / `qa-system-frontend:latest`，
> 基于同一 `77962359`）⇒ 本地四服务已切到 arm64（迁移 0225、pymilvus 2.4.15、health 200、四容器 Up），
> **脱离 qemu 模拟**（amd64 镜像在 arm64 机器上走模拟，慢）。

---

## §Phase 0 生产预检（只读，⏳ 待本地通过后执行）

> 全部只读；**每项都有停下条件**。

```bash
# 生产机（root@192.168.205.82）
qa_compose() {
  docker-compose -p qa-system \
    --env-file /opt/qa-system/docker/.env \
    -f /opt/qa-system/docker/docker-compose.centos7.yml "$@"
}

# ① compose 入口核对（以 label 为准，不靠 ls 猜）
docker inspect qa-backend --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}'
#    停下条件：路径不是 .../docker-compose.centos7.yml ⇒ 停，用实测路径替换 qa_compose

# ② 配置 + env 插值
qa_compose config --quiet && echo COMPOSE_OK
#    停下条件：非 0 ⇒ 停

# ③ 镜像引用名（v1 无 --images）
qa_compose config | grep 'image:'
#    停下条件：backend 引用名不是 qa-backend:offline ⇒ 停，按实测改本方案

# ④ 三个消费者查全
qa_compose config | grep -B 12 'image: qa-backend:offline'
#    停下条件：发现本方案未列的消费者 ⇒ 停，补进切换命令

# ⑤ 现役容器与镜像
qa_compose ps
docker images --format '{{.Repository}}:{{.Tag}} {{.CreatedAt}}' | grep amd64
#    停下条件：tag amd64-1221-v14b47 已被占用 ⇒ 停，换标识

# ⑥ 现役前端 bundle（记录备用，便于回滚后比对）
docker exec qa-frontend sh -c 'ls /usr/share/nginx/html/assets/*.js | head'
#    停下条件：为空 ⇒ 停（前端路径可能变了）

# ⑦ alembic 版本（★ 关键）
docker exec qa-backend alembic current
#    停下条件：不是预期值 ⇒ 停。预期 = Phase 0 读到 PRE_VER（见下方）

# ⑧ health ×2 + 磁盘
curl -sf http://127.0.0.1:8000/api/v1/health && echo HEALTH_OK
df -h / /home
```

### 本批生成变量

| 变量 | 值 | 说明 |
|---|---|---|
| `TAG` | `amd64-1221-v14b47` | 镜像 tag |
| `PRE_VER` | ⏳ **Phase 0 步骤 ⑦ 读到的生产现役版本** | 回滚 downgrade 边界 |
| `BACKEND_SHA256` | ⏳ §1 填 | 传输前后比对 |
| `FRONTEND_SHA256` | ⏳ §1 填 | 传输前后比对 |

---

## §Phase 1 回滚锚点（**三者齐备才准进 Phase 2**）

```bash
# ① 镜像锚（引用名自带 tag，锚 tag 写法：<repo>:pre-<标识>，不能再拼一层）
docker tag qa-backend:offline      qa-backend:pre-1221-v14b47
docker tag qa-system_frontend      qa-system_frontend:pre-1221-v14b47
docker tag qa-backend:offline      qa-system_agent-orchestration-worker:pre-1221-v14b47
docker tag qa-backend:offline      qa-backend:pre-1221-v14b47   # document-worker 消费者同源

# ② PG 备份（凭据走容器 env，不写明文）
docker exec qa-postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  > /opt/qa-system/backups/pg_pre_1221-v14b47_$(date +%Y%m%d_%H%M).sql
ls -la /opt/qa-system/backups/pg_pre_1221-v14b47_*.sql
#    停下条件：文件 0 字节 ⇒ 停，重跑

# ③ 记录 PRE_VER（= 回滚 downgrade 边界）
docker exec qa-backend alembic current
```

---

## §Phase 2 传输

```bash
# 开发机
scp /tmp/v14b47/qa-backend-1221-v14b47.tar.gz /tmp/v14b47/qa-frontend-1221-v14b47.tar.gz \
  root@192.168.205.82:/home/qa-system/docker-rpms/

# 生产机：先比 sha256（与本机 §1 一致才继续）
sha256sum /home/qa-system/docker-rpms/qa-*-1221-v14b47.tar.gz
docker load -i /home/qa-system/docker-rpms/qa-backend-1221-v14b47.tar.gz
docker load -i /home/qa-system/docker-rpms/qa-frontend-1221-v14b47.tar.gz

# ⚠️ **load 后必须立即 tag 成 compose 引用名**（2026-12-10 实战两次踩坑）
docker tag qa-system-backend:amd64-1221-v14b47  qa-backend:offline
docker tag qa-system-backend:amd64-1221-v14b47  qa-system_agent-orchestration-worker
docker tag qa-system-frontend:amd64-1221-v14b47 qa-system_frontend
```

### 生产镜像内容判据（⚠️ 不用 Image ID 比对）

buildx manifest-list 镜像经 `docker load` 物化到老 Docker（19.03）后 config ID 会变（2026-12-10 实测 `07f05e4048f0` → `c301f5194931`，内容不变）。
**有效判据 = tar sha256 比对 + 容器/镜像内内容自证**：

```bash
docker run --rm --platform linux/amd64 --entrypoint sh qa-backend:offline -c \
  "ls /app/alembic/versions/ | grep -E '0217|0218|0219|022[0-5]' && \
   grep -c 'ENABLE_AI_APPLICATIONS' /app/app/config.py && \
   ls /app/app/services/knowledge/relation_validity.py"
docker run --rm --platform linux/amd64 --entrypoint sh qa-system_frontend -c \
  "ls /usr/share/nginx/html/assets/*.js | head -3"
```

---

## §Phase 3 切换

```bash
# 先后端（含两个 worker 消费者），再前端；不碰数据容器
qa_compose up -d --no-build --no-deps --force-recreate \
  backend agent-orchestration-worker document-worker
qa_compose up -d --no-build --no-deps --force-recreate frontend

# 迁移版本复核（backend CMD 自带 alembic upgrade head）
docker exec qa-backend alembic current        # 期望 0225 (head)
docker logs qa-backend 2>&1 | grep -E "Running upgrade|Application startup complete|ERROR|blocking"

# worker 状态（restart 循环 ⇒ Restarting ⇒ 中招）
docker ps --format '{{.Names}}\t{{.Status}}' | grep worker
docker inspect qa-backend qa-agent-orchestration-worker qa-document-worker \
  --format '{{.Name}} {{.Image}}'          # 三个 Image ID 须相同

# 编排 run 的 QUEUED 堆积不得增长
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -c "SELECT status, count(*) FROM agent_orchestration_run GROUP BY status"'

# seed（幂等）：本批新增菜单播种脚本（显式，不并入默认 seed）
qa_compose exec backend python -m scripts.seed_ai_applications_menu
```

> **`.env` 纪律**：本批**不改** `.env`（全部新开关默认关）。若后续要开闸 ⇒ **先改 `.env` 再 recreate**（顺序反了 = 改了没生效，restart 无效），且改前备份 `.env.bak_时间戳`；**禁改 `SECRET_KEY`/口令类**。

---

## §Phase 4 验收探针（按本批特性定制）

### 后端

```bash
# ① health
curl -sf http://127.0.0.1:8000/api/v1/health && echo HEALTH_OK
# ② 迁移版本 = 0225
docker exec qa-backend alembic current
# ③ 新表存在
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\dt ont05_*"'
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\dt ai_application*"'
# ④ 关联有效期两列
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\d document_entity_relation"'
# ⑤ 新路由 = 404（开关默认关 ⇒ 未注册）；既有路由 = 401/403（已注册且鉴权生效）
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/api/v1/object-knowledge/workbench/X/instances   # 期望 404
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/api/v1/semantic/query/plan                    # 期望 404
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/api/v1/ai-applications                       # 期望 404
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/api/v1/ontology-actions/capabilities        # 期望 404
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/api/v1/open/apps/x/query                    # 期望 404/401
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/api/v1/ontology/relations                    # 期望 401/403（既有路由）
# ⑥ 编排 run QUEUED 不堆积
```

### 前端

```bash
docker exec qa-frontend sh -c 'ls /usr/share/nginx/html/assets/*.js | head -3'
docker exec qa-frontend sh -c 'grep -l "实例与知识" /usr/share/nginx/html/assets/*.js'   # 新增文案（仅在开关开时可见文案仍打包）
```

### 浏览器端到端

- 硬刷新前端（避免旧 bundle 缓存）
- 本体管理 → 类：确认卡片组徽标显示该组**总数**（#262）
- 工作台：确认无新增页签（开关默认关 ⇒ 页签不出现）
- 采购 Copilot：既有问答正常、无「超时」（worker 正常消费）

---

## §回滚（写死在方案里）

```bash
# ① 停 backend（先停，避免迁移链不一致时旧代码连新库）
qa_compose stop backend

# ② 用**新镜像**降库到 PRE_VER（回滚边界）
docker run --rm --network qa-system_default \
  -v /opt/qa-system/docker/.env:/app/.env:ro \
  qa-system-backend:amd64-1221-v14b47b alembic downgrade <PRE_VER>
docker exec qa-backend alembic current   # 若 backend 已停，用新镜像查

# ③ 换回锚镜像 + 三个消费者一起 recreate
docker tag qa-backend:pre-1221-v14b47      qa-backend:offline
docker tag qa-backend:pre-1221-v14b47      qa-system_agent-orchestration-worker
docker tag qa-system_frontend:pre-1221-v14b47 qa-system_frontend
qa_compose up -d --no-build --no-deps --force-recreate \
  backend agent-orchestration-worker document-worker
qa_compose up -d --no-build --no-deps --force-recreate frontend
```

> ⚠️ **0225 的 downgrade 会删 `valid_from`/`valid_to` 列** ⇒ 已写入的关联窗口值**丢失** ⇒ 若期间有写入，用 Phase 1 的 pg_dump 恢复（`/opt/qa-system/backups/pg_pre_1221-v14b47_*.sql`）。
> **前端可单独回滚**（不动库）：只 `docker tag qa-system_frontend:pre-… qa-system_frontend` + recreate frontend。

### ⚠️ 回滚前置条件（**降级前必须先查**，否则 downgrade 会失败）

| 迁移 | 降级行为 | 前置条件 / 处置 |
|---|---|---|
| **0224**（术语评审） | 把唯一键 `uq_term_dictionary_term` 恢复 ⇒ 同一 `term` **只能有一行** | ⛔ **降级前必查**：`SELECT term, count(*) FROM term_dictionary GROUP BY term HAVING count(*) > 1;`<br>· 有多版本 ⇒ downgrade **响亮失败**（唯一键冲突，**不静默删数据**，这是有意设计）⇒ 需**先收敛/删多余版本**再降级，或改用 pg_dump 恢复；<br>· 无多版本 ⇒ 可正常降级 |
| **0225**（关联有效期） | 删 `valid_from`/`valid_to` 两列 | 已写入的窗口值**丢失** ⇒ 用 pg_dump 恢复 |
| **0223**（执行上下文投影） | 删 `step_id`/`attempt` 两列 | 同上，值丢失 ⇒ pg_dump 恢复 |
| **0222**（AI 应用管理） | 删 9 张 `ai_application*` 表 | 纯新建表 ⇒ 降级即清空这些表（无生产数据，因开关默认关） |

```bash
# 降级前检查（0224 前置条件）
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
SELECT term, count(*) FROM term_dictionary GROUP BY term HAVING count(*) > 1;"'
# 输出为空 ⇒ 可降级 0224；非空 ⇒ 先收敛再降级（**不要**直接 downgrade）
```

---

## §本批明确没做的事

- ❌ **不改 `.env`**（全部新开关保持默认关 ⇒ 部署后默认行为等价今天）
- ❌ **不部署**任何数据/中间件容器（postgres / neo4j / milvus / qa-objects / mysql-demo 一律不动）
- ❌ **不轮换** `SECRET_KEY` 或任何口令（禁改项）
- ❌ **不执行**采购写链（催交 / 发送 / ERP 写回）—— 本批采购侧全部只读
- ❌ **不代替** G1/G2/G3 签署；**不把**隔离/模拟结果计入 G3
- ❌ **不带**未合入 main 的改动（本批源 commit = `77962359`）
- ❌ **不开**任何新功能开关（开闸是独立的第二次动作，须先过业务/发布裁决）

---

## §待裁决前置（发版执行的外部依赖）

本批**代码**可发，但**放行**另需 `Harness/changes/2026-12-21-v14-batch47-handover/blockers.md` 的 12 条裁决，其中：

- **B6（文档删除授权缺口，HIGH）** —— 建议先裁决
- **C1/C2（生产本体补 `UNIT` / 组织 / 状态属性）** —— 不补则采购只读面在生产 422（fail-closed，符合口径但功能不可用）

⇒ **发版 ≠ 放行**：本方案只交付「代码上生产」，功能开闸与放行各自独立。
