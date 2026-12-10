# 发版 runbook — 1210-perm01（数据表权限）

> 权威结构范本：`Harness/changes/2026-11-22-prod-deploy/runbook.md`；本文件所有固定值已按
> thdeploy 技能固定值表预填。生产机命令一律 `qa_compose`（v1 包装函数），禁止裸 `docker compose`。

## 本批生成变量（Phase 0/1 实测后回填）

| 变量 | 值 | 来源 |
|---|---|---|
| 发版标识 | `1210-perm01` | — |
| PRE_VER | **Phase 0 在生产读 `alembic current` 确定**（0199 或 0200，见 §0 注） | 生产 |
| backend 镜像 | `qa-system-backend:amd64-1210-perm01` | 本机构建 |
| frontend 镜像 | `qa-system-frontend:amd64-1210-perm01` | 本机构建 |
| Image ID / sha256 / bundle 名 | 见 §1（构建后回填） | 本机 |
| tar 落地 | `/home/qa-system/docker-rpms/qa-backend-1210-perm01.tar.gz`、`qa-frontend-1210-perm01.tar.gz` | 生产 |

## §0 一句话说清这次改了什么

数据表权限（数据源→表级 ACL）：执行层唯一边界（两个 `execute_read_only` 首行守卫）+
L0 数据源可见性服务端强制（含 8 入口守卫扩面）+ 三主体并集授权（USER/ROLE/ORGANIZATION）
+ Agent 工具层身份贯通（编排不可还原⇒暂停 / 调度 0202 补身份不可还原⇒跳过）+ seed 业务表
迁独立库 `qa_business` + 管理 API + 前端「表权限」矩阵 + 召回层纵深 + 确定性功能入口隐藏。

**迁移**：`0201`（新表 `data_permission_grant` + `data_source.table_acl_enabled` 列，纯新增
可逆）→ `0202`（`agent_schedule.user_id` 列 + 回填 SQL——⚠️ 生产回填匹配 0 行，见 §6-I1）。
**默认零行为变化**：ACL 开关是 per-数据源列（默认 false），无 `ENABLE_*` 环境开关。

> ⚠️ **范围注**：本镜像 = `main@d5b63937`。若生产现役版本早于 0200（即 1209-onto01 未发），
> 本批**一并携带 0200 本体知识增强 NL2SQL**（其两个功能开关默认关，见
> `Harness/changes/2026-12-08-ontology-driven-knowledge-nl2sql/`）——Phase 0 读版本后在本行
> 打勾确认已知晓。

**验收标准**：health 200、alembic = 0202、`data_permission_grant` 表存在、
`agent_schedule.user_id` 列存在、`/data-permissions/*` 路由 401/403（=已注册+鉴权生效）、
`/feature-access` 同、前端 bundle 含「表权限」文案、**worker 与 backend Image ID 相同**。

## §1 交付物（本机构建 + 内容自证）

```bash
docker save qa-system-backend:amd64-1210-perm01 | gzip > /tmp/qa-backend-1210-perm01.tar.gz
docker save qa-system-frontend:amd64-1210-perm01 | gzip > /tmp/qa-frontend-1210-perm01.tar.gz
shasum -a 256 /tmp/qa-backend-1210-perm01.tar.gz /tmp/qa-frontend-1210-perm01.tar.gz
```

内容自证（构建机，`--platform linux/amd64`）：

```bash
docker run --rm --platform linux/amd64 --entrypoint sh qa-system-backend:amd64-1210-perm01 -c \
  "grep -l IDENTITY_UNRESTORABLE /app/app/services/agent_orchestration_types.py \
   && ls /app/alembic/versions/ | grep -E '0201|0202' \
   && ls /app/app/services/data_permission_feature_access.py \
   && ls /app/app/services/data_access_guard.py"
docker run --rm --platform linux/amd64 qa-system-frontend:amd64-1210-perm01 \
  sh -c "grep -c featureAccess /usr/share/nginx/html/assets/index-*.js"   # ≥1
```

| 交付物 | Image ID | sha256 | bundle 名 |
|---|---|---|---|
| qa-backend-1210-perm01.tar.gz（486M） | `07f05e4048f0` | `6c99a8ec6a2f…a345d68e` | — |
| qa-frontend-1210-perm01.tar.gz（26M） | `8f2c23eb1cfa` | `87cb1a5fe8bb…c725c62aa7` | `index-BZsC761Y.js` |

完整 sha256（传输后逐字节核对用）：

```
6c99a8ec6a2f4b2441dc6eca7acfdd7796a4d92615c6cb254097a373a345d68e  qa-backend-1210-perm01.tar.gz
87cb1a5fe8bb9f13345459f88ea64df1d6610095511cd013887d7ec725c62aa7  qa-frontend-1210-perm01.tar.gz
```

本机持久副本：`~/qa-release-artifacts/1210-perm01/`。

## Phase 0 生产预检（只读；每项带停下条件）

```bash
# 包装函数（新会话先定义）
qa_compose() {
  docker-compose -p qa-system \
    --env-file /opt/qa-system/docker/.env \
    -f /opt/qa-system/docker/docker-compose.centos7.yml "$@"
}

qa_compose config --quiet && echo COMPOSE_OK                     # 停：报错
qa_compose config | grep 'image:'                                # 记录现役引用名（应为 qa-backend:offline / qa-system_frontend）
qa_compose ps                                                    # 基线；mysql-demo Exit 1 忽略
docker inspect qa-backend --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}'
docker images --format '{{.Repository}}:{{.Tag}} {{.ID}}' | grep -E 'offline|frontend'   # 现役镜像 ID（回滚锚用）
docker exec qa-backend sh -c 'alembic current 2>/dev/null | tail -1'                     # ⇒ PRE_VER；**读不到 = 停**
curl -s http://localhost:8000/api/v1/health && curl -sI http://localhost:5173/ | head -1 # 双 200；非 200 = 停
df -h /opt /home | tail -2                                       # 磁盘 <90% 否则停
```

**PRE_VER 判定**：`0199` ⇒ 本批连发 0200+0201+0202（§0 范围注打勾）；`0200` ⇒ 只发 0201+0202。
其它值（如出现 0198 或分支版本）= **停，人工核对**。

## Phase 1 回滚锚点（三者齐备才准进 Phase 2）

```bash
# ① 镜像锚（引用名自带 tag，锚 tag 写法：<repo>:pre-<标识>，不能再拼一层）
docker tag qa-backend:offline qa-backend:pre-1210-perm01
docker tag qa-system_frontend qa-system_frontend:pre-1210-perm01

# ② pg_dump（0202 是数据写入 ⇒ 必须备份；0 字节 ⇒ 重跑）
docker exec qa-postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  > /opt/qa-system/backups/pg_pre_1210-perm01_$(date +%Y%m%d_%H%M).sql
ls -la /opt/qa-system/backups/ | grep 1210-perm01

# ③ PRE_VER 记录（写进本文档 §本批生成变量表）
```

## Phase 2 传输

```bash
# 开发机
scp /tmp/qa-backend-1210-perm01.tar.gz /tmp/qa-frontend-1210-perm01.tar.gz \
  <生产用户>@<生产主机>:/home/qa-system/docker-rpms/

# 生产机：先比 sha256（与本机 §1 输出一致才继续）
sha256sum /home/qa-system/docker-rpms/qa-*-1210-perm01.tar.gz
docker load -i /home/qa-system/docker-rpms/qa-backend-1210-perm01.tar.gz
docker load -i /home/qa-system/docker-rpms/qa-frontend-1210-perm01.tar.gz

# ⚠️ **load 后必须立即 tag 成 compose 引用名**（2026-12-10 实战两次踩坑：backend 与
#    frontend 都漏了这一步 ⇒ recreate 仍跑旧镜像 ⇒ alembic 0200 (head) /
#    bundle grep featureAccess = 0）。load 只落镜像，**不会**改 compose 引用名的指向；
#    引用名（qa-backend:offline / qa-system_frontend）还指着旧镜像。
docker tag qa-system-backend:amd64-1210-perm01 qa-backend:offline
docker tag qa-system-frontend:amd64-1210-perm01 qa-system_frontend

# 内容自证（⚠️ 生产判据：**不要**用 Image ID 比对——buildx manifest-list 形态的镜像经
#    load 物化到老 Docker（19.03）后 config ID 会变（实测本机 07f05e4048f0 → 生产
#    c301f5194931），内容不变。sha256 比对 + 下面的内容自证才是有效判据）：
docker run --rm --entrypoint sh qa-system-backend:amd64-1210-perm01 \
  -c 'ls /app/alembic/versions/ | grep -E "020[12]" && grep -l IDENTITY_UNRESTORABLE /app/app/services/agent_orchestration_types.py'
docker run --rm --entrypoint sh qa-system-frontend:amd64-1210-perm01 \
  -c "grep -c featureAccess /usr/share/nginx/html/assets/index-*.js"   # ≥1
```

## Phase 3 切换（先后端再前端；worker 随 backend 一并 recreate）

```bash
# ① backend（容器 CMD 自带 alembic upgrade head ⇒ 0200→0201→0202 一次跑完）
qa_compose up -d --no-build --no-deps --force-recreate backend
docker logs -f qa-backend 2>&1 | grep -E "Running upgrade|Application startup complete|ERROR|Can't locate revision"
#   预期序列：Running upgrade 0199/0200 -> 0201 -> 0202 → startup complete；出错 = 停（见 §7）

# ② 迁移版本复核
docker exec qa-backend sh -c 'alembic current 2>/dev/null | tail -1'   # 必须 0202 (head)

# ③ 【引用 qa-backend:offline 的全部服务】同步换镜像（2026-12-10 生产实测：三个——
#    backend / agent-orchestration-worker / **document-worker**）。漏任何一个 = 旧代码跑新库
#    （迁移链不认 0202 ⇒ Can't locate revision 起不来；或旧 warmUp 校验炸 restart 循环
#    ⇒ 编排 run 永 QUEUED ⇒ 前端假超时）。offline 引用名只有一个：docker tag 一次
#    ⇒ 都指向新镜像，但容器不会自动换，必须逐个 --force-recreate：
qa_compose up -d --no-build --no-deps --force-recreate agent-orchestration-worker document-worker
#    编排 worker 另有 compose 派生引用名（v1 规则 <project>_<service>）：
docker tag qa-system-backend:amd64-1210-perm01 qa-system_agent-orchestration-worker
qa_compose up -d --no-build --no-deps --force-recreate agent-orchestration-worker

# ④ 终验：三个容器 Image ID 必须**互相相同**（判据是"相同"，不是"等于本机某值"——
#    load 物化后 config ID 与本机不同，见 Phase 2 注）；再加内容自证双保险：
#    docker exec qa-backend sh -c 'grep -l IDENTITY_UNRESTORABLE /app/app/services/agent_orchestration_types.py'
docker inspect qa-backend qa-agent-orchestration-worker qa-document-worker \
  --format '{{.Name}} {{.Image}}'

# ⑤ 前端
qa_compose up -d --no-build --no-deps --force-recreate frontend

# ⑤ .env：本批无需任何改动（ACL 是 per-源列，无 ENABLE_* 开关）
```

## Phase 4 验收探针（本批定制）

```bash
# A. 迁移与表结构
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\d data_permission_grant"' | head -8
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\d agent_schedule"' | grep user_id
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\d data_source"' | grep table_acl_enabled

# B. 新路由（401/403=已注册+鉴权生效；404=未注册=停）
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8000/api/v1/data-permissions?datasourceId=1
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8000/api/v1/data-permissions/effective?datasourceId=1
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8000/api/v1/data-permissions/feature-access?datasourceId=1

# C. 前端 bundle 含「表权限」与 featureAccess
docker exec qa-frontend sh -c "grep -c featureAccess /usr/share/nginx/html/assets/index-*.js"   # ≥1

# D. worker 健康（不是 Restarting）
docker ps --format '{{.Names}}\t{{.Status}}' | grep agent-orchestration-worker

# E. 浏览器（硬刷新）：数据源页行下拉出现「表权限」；管理页能开/关开关
```

### ⚠️ Phase 4-I1：存量调度补执行身份（本批**必做**的人工步骤）

0202 迁移内的回填 SQL 在生产**匹配 0 行**（`agent_definition.owner` 是组织 code 非
username）⇒ 存量 `agent_schedule.user_id` 全为 NULL ⇒ **部署后定时任务被跳过**
（fail-closed，写 error 运行日志）。核查 + 补救：

```bash
# 核查（列出被跳过的存量调度）
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "SELECT id, agent_id FROM agent_schedule WHERE user_id IS NULL AND is_active"'
# 每个要继续跑的调度：SELECT id, username FROM users WHERE username='<责任人>'; 拿 users.id
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c \
  "UPDATE agent_schedule SET user_id = <users.id> WHERE id = <调度id>;"'
```

不补救 = 该调度保持停跑（无安全风险，纯可用性损失）。新建调度默认落创建者，无此问题。

## §7 回滚（写死，不现想）

```bash
# 第一线（无 DDL 风险）：关开关，立即生效
#   PATCH /api/v1/datasources/{id}/table-acl {"enabled": false}

# 整体回滚：先降库（必须用【新镜像】跑 downgrade——旧镜像起不来 0202 库）
qa_compose stop backend
docker run --rm --network qa-system_default \
  -v /opt/qa-system/docker/.env:/app/.env:ro \
  qa-system-backend:amd64-1210-perm01 alembic downgrade <PRE_VER>
#   ⚠️ 若 PRE_VER=0199：会连带回退 0200（本体知识增强的表被删）——0200 本就未上线业务，可接受；
#      若 0200 已在业务使用 ⇒ 停，改 downgrade 到 0200 只撤本批。
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select version_num from alembic_version"'
docker tag qa-backend:pre-1210-perm01 qa-backend:offline
docker tag qa-system_frontend:pre-1210-perm01 qa-system_frontend
docker tag qa-backend:pre-1210-perm01 qa-system_agent-orchestration-worker   # 派生名回指，防悬空
qa_compose up -d --no-build --no-deps --force-recreate backend agent-orchestration-worker document-worker frontend
# 数据回滚（如需）：psql -f /opt/qa-system/backups/pg_pre_1210-perm01_*.sql
```

## §8 本批明确没做的事

- ❌ 不动数据容器（postgres/neo4j/milvus/minio/mysql-demo/etcd）
- ❌ 不改 `.env`（无环境开关；`SECRET_KEY` 等一律不碰）
- ❌ 不现场 build（`--no-build` 全程）
- ❌ 不开任何数据源的 `table_acl_enabled`（灰度由用户按 §17 顺序另行操作：先核对存量
  `visible_roles` → 单源开 → 内部账号验证 → 逐源推开）
- ❌ 不带任何未合 main 的改动（镜像 = `main@d5b63937`）
- ❌ v1 禁 `--remove-orphans`
