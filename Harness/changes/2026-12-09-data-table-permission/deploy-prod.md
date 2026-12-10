# 生产发版 runbook — 数据表权限（1209-perm01）

> ⚠️ **执行者**：生产命令全部由用户在宿主机执行（开发机无法直连生产）。
> 本稿是方案 + 验收清单，**不代表已执行**。
> 结构对齐权威范本 `Harness/changes/2026-11-22-prod-deploy/runbook.md`（thdeploy Phase 0–8）。

## 0. 一句话

发 **backend + worker + frontend**，带 **2 个加法迁移**
（`0201` 授权表 + `table_acl_enabled`，`0202` `agent_schedule.user_id` + 回填）；
默认 `table_acl_enabled=false` ⇒ **上线零行为变化**，随后按源灰度。
`0202` 含数据回填 ⇒ **发版前必须 pg_dump**。

- 发版标识：**`1209-perm01`**
- 迁移：`<PRE_VER> → 0201 → 0202`（`PRE_VER` = Phase 0 `alembic current` 实测）
- 回滚边界：`PRE_VER`
- 关联：设计 spec / [summary.md](./summary.md) / [wiki](../../wiki/data-permission.md)

## 1. 交付物（构建后回填）

| 项 | 值 |
|---|---|
| 后端镜像 tag | `qa-system-backend:amd64-1209-perm01` |
| 前端镜像 tag | `qa-system-frontend:amd64-1209-perm01` |
| compose 引用名（后端） | `qa-backend:offline` |
| compose 引用名（前端） | `qa-system_frontend` |
| worker | **与 backend 同镜像**（`qa-backend:offline` 或 compose 派生名，见 §3） |
| 平台 | `linux/amd64` |
| sha256 / 大小 / Image ID | **构建后由用户回填**（本机不下发二进制） |

构建源必须是**已合入 main 的提交**（生产只跑 main）。构建完成后在开发机自证：

```bash
docker run --rm --platform linux/amd64 qa-system-backend:amd64-1209-perm01 \
  sh -c 'test -f alembic/versions/0201_data_permission_grant.py && \
         test -f alembic/versions/0202_agent_schedule_user_id.py && echo MIGRATIONS_OK'
```

## 2. Phase 0 生产预检（只读）

```bash
# ⓪ compose 入口 —— 从现役容器 label 读出（唯一权威），不要靠 ls 猜
docker inspect qa-backend --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}'
#   预期：/opt/qa-system/docker/docker-compose.centos7.yml

qa_compose() {
  docker-compose -p qa-system \
    --env-file /opt/qa-system/docker/.env \
    -f /opt/qa-system/docker/docker-compose.centos7.yml "$@"
}

qa_compose config --quiet && echo COMPOSE_OK
qa_compose config | grep 'image:'          # v1 无 --images，用这条
qa_compose ps                              # mysql-demo Exit 1 可忽略

# ① 现役容器 / 镜像（回滚锚点以实际输出为准）
docker ps --format '{{.Names}}\t{{.Image}}\t{{.Status}}' | grep -E 'backend|frontend|worker'

# ② alembic 版本 —— 不是预期值就停
docker exec qa-backend sh -c 'alembic current'
#   本方案预期 0199 或 0200；实测值 = PRE_VER

# ③ 健康 ×2
curl -fsS http://127.0.0.1:8000/api/v1/health && echo
curl -fsS http://127.0.0.1:5173/ >/dev/null && echo FRONTEND_OK

# ④ 磁盘（镜像 tar + 备份）
df -h /home/qa-system /opt/qa-system
```

**停下条件**：`config --quiet` 失败 / alembic 版本与预期不符 / health 非 200 / 磁盘不足。

## 3. Phase 1 回滚锚点（⚠️ 三者齐备才准进 Phase 2）

```bash
# ① 镜像锚点（注意：引用名自带 tag，不能再拼一层 tag）
docker tag qa-backend:offline      qa-backend:pre-1209-perm01
docker tag qa-system_frontend      qa-system_frontend:pre-1209-perm01

# ② worker 与 backend 同镜像：先确认 worker 的实际引用名
qa_compose config | grep -A3 'agent-orchestration-worker'
docker inspect qa-agent-orchestration-worker --format '{{.Image}}'
#   若 worker 是 compose 派生名，同样打 pre- 锚：
#   docker tag <worker-image-ref> <worker-image-ref>:pre-1209-perm01

# ③ PG 备份（plain SQL；0 字节 ⇒ 重跑）
docker exec qa-postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  > /opt/qa-system/backups/pg_pre_1209-perm01_$(date +%Y%m%d_%H%M).sql
ls -lh /opt/qa-system/backups/pg_pre_1209-perm01_*.sql

# ④ 记录 PRE_VER
docker exec qa-backend sh -c 'alembic current'   # 抄进本方案，回滚用
```

## 4. Phase 2 传输（生产落地目录 `/home/qa-system/docker-rpms/`）

```bash
# 开发机：导出（示例文件名）
docker save qa-system-backend:amd64-1209-perm01  | gzip > qa-backend-1209-perm01.tar.gz
docker save qa-system-frontend:amd64-1209-perm01 | gzip > qa-frontend-1209-perm01.tar.gz
sha256sum qa-*-1209-perm01.tar.gz

# 生产机：scp 到 /home/qa-system/docker-rpms/（不要落 /tmp）
#   scp qa-*-1209-perm01.tar.gz user@prod:/home/qa-system/docker-rpms/
cd /home/qa-system/docker-rpms
sha256sum qa-*-1209-perm01.tar.gz         # 必须与开发机逐字节一致
docker load -i qa-backend-1209-perm01.tar.gz
docker load -i qa-frontend-1209-perm01.tar.gz

# 对齐 compose 引用名
docker tag qa-system-backend:amd64-1209-perm01  qa-backend:offline
docker tag qa-system-frontend:amd64-1209-perm01 qa-system_frontend
# worker：与 backend 同镜像
docker tag qa-backend:offline <worker-image-ref>   # <worker-image-ref> 从 §3 qa_compose config 读出

docker images --format '{{.Repository}}:{{.Tag}} {{.ID}}' | grep 1209-perm01
#   核对 Image ID 与 §1 一致
```

## 5. Phase 3 切换（先后端 + worker，再前端；不碰数据容器）

```bash
# ① 后端 + worker 一起 recreate（worker 落后会 restart 循环 ⇒ 编排 run 永 QUEUED）
qa_compose up -d --no-build --no-deps --force-recreate backend agent-orchestration-worker

# ② 跟踪迁移与启动
docker logs -f qa-backend 2>&1 | grep -E "Running upgrade|Application startup complete|ERROR|blocking"
#   预期看到：Running upgrade <PRE_VER> -> 0201 ...、0201 -> 0202 ...
#   Ctrl-C 退出跟踪（不影响容器）

# ③ 迁移版本复核（必须 0202 head）
docker exec qa-backend sh -c 'alembic current'

# ④ worker 健康（不能 Restarting）
docker ps --format '{{.Names}}\t{{.Status}}' | grep agent-orchestration-worker
docker inspect qa-backend qa-agent-orchestration-worker --format '{{.Name}} {{.Image}}'
#   两个 Image ID 必须相同

# ⑤ 前端
qa_compose up -d --no-build --no-deps --force-recreate frontend
docker ps --format '{{.Names}}\t{{.Status}}' | grep qa-frontend
```

**⚠️ 存量调度必须人工补执行身份（终审 I1 —— 迁移回填在生产不生效）**：

`agent_definition.owner` 存的是**组织/部门 code**（取自 `actor.departments[0]`），
**不是** username ⇒ 0202 迁移内的回填 SQL（`JOIN users u ON u.username = a.owner`）
在生产**匹配不到行** ⇒ **所有存量 `agent_schedule` 行的 `user_id` 为 NULL**。
这些调度**不会被迁移修好**；部署后它们首次执行会被**跳过**（写 error 运行日志，
不是本次发版失败，但定时任务会静默停跑）。

部署后核查 + 补救（缺一不可）：

```bash
# 核查：列出未补身份的存量调度
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "SELECT id, agent_id FROM agent_schedule WHERE user_id IS NULL AND is_active"'
```

对每个**需要继续跑**的调度，指定执行身份（该用户将决定 L0 可见性与 L1 表 ACL）：

```sql
UPDATE agent_schedule SET user_id = <users.id> WHERE id = <调度id>;
```

（users.id 按 `SELECT id, username FROM users WHERE username = '<责任人>'` 查。）
不补救 ⇒ 该调度保持停跑（fail-closed 方向，无安全风险，纯可用性损失）。

**.env 纪律**：本批**不需要改任何环境开关**。本批的开关是**每个数据源一列**
（`data_source.table_acl_enabled`，0201 加列，默认 `false` ⇒ 上线零行为变化），
通过 `PATCH /api/v1/datasources/{id}/table-acl`（admin）灰度；**不存在**
`ENABLE_*` 环境开关。若确需改 `.env` 其他项：先备份 `.env.bak_时间戳` → 改 →
`--force-recreate`（restart 不生效）。

## 6. Phase 4 验收探针（按本批特性定制）

```bash
# ① 表结构
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\d data_permission_grant"'
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\d data_source"' | grep table_acl_enabled
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\d agent_schedule"' | grep user_id

# ② 路由已注册（不带凭据 ⇒ 401/403；404 = 未注册）
curl -s -o /dev/null -w '%{http_code}\n' 'http://127.0.0.1:8000/api/v1/data-permissions/effective?datasourceId=1'
#   预期 401/403（不是 404）

# ③ health
curl -fsS http://127.0.0.1:8000/api/v1/health

# ④ 前端 bundle 含表权限 Tab 文案（按构建产物文件名调整）
docker exec qa-frontend sh -c 'grep -rl "表权限" /usr/share/nginx/html/assets | head -1'
```

**灰度前状态**：全部 `data_source.table_acl_enabled = false` ⇒ 行为与上线前一致。

## 7. 灰度（发版后，由用户执行）

1. **内部账号验证**：选**单个**数据源（推荐非关键源）：
   `PATCH /api/v1/datasources/{id}/table-acl {"enabled": true}`（admin）；
2. 为该源配置三主体授权（`PUT /data-permissions/{users|roles|organizations}/{id}`，set-replace）；
3. 用受限内部账号验证：授权表可查、未授权表 403（错误含表名）、`GET /effective` 返回并集；
4. **观察 1 个工作日**：拒绝日志 `event=TABLE_ACCESS_DENIED`、召回披露、无异常 500；
5. 逐个数据源推开。**L0 先核对存量 `visible_roles`**（NULL/空 = 全员可见；非空则按角色收紧）。

**灰度回滚（第一线，立即生效，无需发版）**：
`PATCH …/table-acl {"enabled": false}` ⇒ 该源立刻回到上线前行为（仍做 L0）。

## 8. 回滚（整体，需要发版）

```bash
# ① 停后端（worker 会随之无消费）
qa_compose stop backend

# ② 用**新镜像**降库到 PRE_VER（旧镜像起不来 0202 库 ⇒ 必须先降库）
docker run --rm --network qa-system_default \
  -v /opt/qa-system/docker/.env:/app/.env:ro \
  qa-system-backend:amd64-1209-perm01 \
  alembic downgrade <PRE_VER>
#   注意：若 PRE_VER=0199，会连带回退 0200（前一批已合 main 的迁移）——先与那一批确认。

# ③ 复核版本
docker run --rm --network qa-system_default \
  -v /opt/qa-system/docker/.env:/app/.env:ro \
  qa-system-backend:amd64-1209-perm01 alembic current

# ④ 换回锚点镜像并 recreate（后端 + worker；前端可单独回滚）
docker tag qa-backend:pre-1209-perm01  qa-backend:offline
docker tag qa-system_frontend:pre-1209-perm01  qa-system_frontend
qa_compose up -d --no-build --no-deps --force-recreate backend agent-orchestration-worker frontend

# ⑤ 冒烟：health / 登录 / 一条普通 NL2SQL
```

**替代方案**：保库只回前端（前端不含迁移）；或仅用灰度开关回退（无需发版）。

## 9. 本批明确没做的事

- ❌ 不动 postgres / neo4j / milvus / qa-objects / mysql-demo 容器；
- ❌ 不改 `SECRET_KEY` / 口令 / 数据库连接；
- ❌ 不带任何未合入 main 的改动；
- ❌ 不执行生产灰度动作（由用户执行）；
- ❌ 不修复 `alembic check` 的既有 drift（与本批无关）。
