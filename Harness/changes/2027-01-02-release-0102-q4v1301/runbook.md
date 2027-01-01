# 发版 runbook — 0102-q4v1301（第四批 V1.3）

> 权威结构范本：`Harness/changes/2026-11-22-prod-deploy/runbook.md`；本文件所有固定值已按
> thdeploy 技能固定值表预填。生产机命令一律 `qa_compose`（v1 包装函数），禁止裸 `docker compose`。

## 本批生成变量

| 变量 | 值 | 来源 |
|---|---|---|
| 发版标识 | `0102-q4v1301` | — |
| 源 commit | `78d770e7`（main） | 本地 |
| PRE_VER | ⏳ **Phase 0 步骤 ⑦ 在生产实测**（预期 `0202`＝上次生产发版 `1210-perm01`） | 生产 |
| 迁移区间 | `PRE_VER` → **`0235`**（若 PRE_VER=0202 ⇒ **33 条** 0203–0235） | 本地 `alembic history` |
| backend 镜像 | `qa-system-backend:amd64-0102-q4v1301`（`f2f9af1999cb`，573MB） | 本机 amd64 构建 |
| frontend 镜像 | `qa-system-frontend:amd64-0102-q4v1301`（`1297e6c6b16d`，99.9MB / tar.gz 27.8MB） | 本机 amd64 构建 |
| tar 落地 | `/home/qa-system/docker-rpms/qa-backend-0102-q4v1301.tar.gz`、`qa-frontend-0102-q4v1301.tar.gz` | 生产 |
| 本机持久副本 | `~/qa-release-artifacts/0102-q4v1301/` | 本机 |

## §0 一句话说清这次改了什么

**第四批 V1.3 全部交付入 main**：UI 三轮推广（C04 数据中心与应用中心 / C05 智能问答与企业知识 / C06 配置运维、安全与系统管理，样式批次 v34–v36）+ D04 七中心全站回归结论（185 组合）+ 评测签核与口径裁定（28 题逐题签核、Q1–Q12 裁定、真值确认、正式分母 40→28）+ 9 项实测缺陷修复 + A04 500 题名册与 D-10 扩容（补 200 题 / 融合 60→100）。

**本批是「代码上生产」，不是「功能开闸」**：

- 新增功能面（决策表 RULE-01、本体建模候选 ONT-08、质量联查 GOV-01、反馈闭环 OPS-01、语义草稿 INT-02、服务健康 OPS-02、AI 应用 P1-08 等）**各自的开关默认关** ⇒ **部署后默认行为等价今天**；
- 评测侧签核/裁定/扩容**不影响生产业务面**（是 `scripts/eval/**` 下的离线资产 + 一次 5433 的 `business_rule_set` 写入）。

**迁移**：`0203`→`0235` 共 **33 条**，全部有 `downgrade`，**链连续单 head**（`alembic heads` = `0235`）。
逐条核对：**0203–0235 中 33 条全部纯 DDL、零数据回填**（唯一例外：生产若已在 `0207` 之后，
该条自身含一行幂等 INSERT `ON CONFLICT DO NOTHING`，不影响 downgrade 边界）。

> ⚠️ **范围注**：本镜像 = `main@78d770e7`。若生产现役早于 `0202`（1210-perm01 未发），
> 本批会**一并携带 0200–0202**（本体知识增强 NL2SQL / 数据表权限），其两个功能开关默认关，
> 但 `0202` 的 `agent_schedule.user_id` 回填在生产**可能匹配 0 行** ⇒ 见 §Phase 4-I1。

**验收标准**：health 200、`alembic current` = `0235`、新表/新列存在、9 项缺陷修复探针符合预期、
前端 bundle = `index-BqiTDc6B.js`（与现役不同）、**worker 与 backend Image ID 相同**、5433 关键表行数不塌。

## §1 交付物（本机构建 + 内容自证）

### 构建命令（构建机，amd64 交叉）

```bash
# ⚠️ backend 必须显式指定 amd64 基础镜像（本机 arm64 同时存在两版 base；
#    默认取到 arm64 版 ⇒ buildx 为 amd64 平台去 registry 找变体 ⇒
#    `failed to copy: httpReadSeeker: read past expected size` ⇒ 构建失败）。
# ⚠️ 构建上下文必须是 **78d770e7 的干净树**（本批用 `git worktree add --detach`）。
docker buildx build --platform linux/amd64 \
  --build-arg RUNTIME_BASE=qa-system-backend-base:2026-11-amd64 \
  -f docker/Dockerfile.backend -t qa-system-backend:amd64-0102-q4v1301 --load .
docker buildx build --platform linux/amd64 \
  --build-arg NPM_REGISTRY=https://registry.npmmirror.com \
  --build-arg VITE_API_BASE_URL= \
  -f docker/Dockerfile.frontend -t qa-system-frontend:amd64-0102-q4v1301 --load .
# ⚠️ 生产前端 `VITE_API_BASE_URL=` **空** ⇒ 同源相对路径 /api/v1（nginx 反代）。
#    本地 arm64 日常镜像用 `http://localhost:5173/api/v1`（走同源 nginx），**两者不同是刻意的**。
```

### 打包与指纹

```bash
mkdir -p ~/qa-release-artifacts/0102-q4v1301
docker save qa-system-backend:amd64-0102-q4v1301  | gzip > ~/qa-release-artifacts/0102-q4v1301/qa-backend-0102-q4v1301.tar.gz
docker save qa-system-frontend:amd64-0102-q4v1301 | gzip > ~/qa-release-artifacts/0102-q4v1301/qa-frontend-0102-q4v1301.tar.gz
shasum -a 256 ~/qa-release-artifacts/0102-q4v1301/*.tar.gz
```

| 交付物 | Image ID | 大小 | sha256 |
|---|---|---|---|
| `qa-backend-0102-q4v1301.tar.gz` | `f2f9af1999cb` | 570,799,682 B（544MB） | `703a393e85e8cce7a0c51da79e2d11fa698353f88c93fec13af98b81f9dcadbd` |
| `qa-frontend-0102-q4v1301.tar.gz` | `1297e6c6b16d` | 27,733,084 B（26MB） | `b79b1891506bad75c1fba56df0a851be05180901512bab018624d31331b8c210` |

完整 sha256（传输后逐字节核对用）：

```
703a393e85e8cce7a0c51da79e2d11fa698353f88c93fec13af98b81f9dcadbd  qa-backend-0102-q4v1301.tar.gz
b79b1891506bad75c1fba56df0a851be05180901512bab018624d31331b8c210  qa-frontend-0102-q4v1301.tar.gz
```

### 内容自证（已在构建机实测通过）

```bash
docker run --rm --platform linux/amd64 --entrypoint sh qa-system-backend:amd64-0102-q4v1301 -c '
  uname -m; ls /app/alembic/versions/ | grep -E "^023[0-9]_";
  sha256sum /app/uv.lock;
  ls /app/scripts/eval/fusion/v152_case_sql.py;
  grep -c "_constructEvalUser" /app/scripts/eval/fusion/v15_runner.py;
  grep -rc "APPLICATION_NOT_AUTHORIZED" /app/app/services/chat_analysis_target.py;
  grep -rc "RUN_SNAPSHOT_OUT_OF_SCOPE" /app/app/services/ai_application_runtime.py;
  grep -rc "ObjectType" /app/app/services/knowledge/draft_manifest.py;
  grep -c "toVersion=to_version" /app/app/api/v1/business_rules.py;
  ls /app/scripts/eval/fixtures/fusion/roster-500.jsonl;
  grep -c "\"review_status\": \"approved\"" /app/scripts/eval/fixtures/fusion/cases.jsonl'
docker run --rm --platform linux/amd64 --entrypoint sh qa-system-frontend:amd64-0102-q4v1301 -c \
  "ls /usr/share/nginx/html/assets/; grep -c '已发布应用\|暂无授权菜单\|我的 AI 应用' /usr/share/nginx/html/assets/index-*.js"
```

| 检查 | 结果 |
|---|---|
| 架构 | `x86_64` ✓ |
| 镜像内 alembic 最高迁移 | `0235_business_object_release_publication.py` ✓ |
| `uv.lock` sha256 | `800dac33d90c5428…` ✓（= 依赖锁指纹，与仓库一致 ⇒ 依赖未变） |
| A05-01 `v152_case_sql.py` | 在位 ✓ |
| A05-06 `_constructEvalUser` 导入 | 2 处 ✓ |
| D06-02 `APPLICATION_NOT_AUTHORIZED` | 2 处 ✓ |
| D06-01 `RUN_SNAPSHOT_OUT_OF_SCOPE` | 2 处 ✓ |
| D05 `ObjectType` 预检 | 3 处 ✓ |
| D07-02 `toVersion=to_version` | 1 处 ✓ |
| A04 `roster-500.jsonl` | 在位 ✓ |
| 签核题数 | `approved` **28** ✓（12 道驳回） |
| 前端 bundle | `index-BqiTDc6B.js` / `index-UX2Rcaq0.css` ✓（≠ 生产现役） |
| 前端 API 基址 | **空（同源）** ✓ |
| 前端新文案 | `已发布应用` / `暂无授权菜单` / `我的 AI 应用` / `采购 Copilot` ✓ |

## Phase 0 生产预检（只读；每项带停下条件）

```bash
# 包装函数（新会话先定义）
qa_compose() {
  docker-compose -p qa-system \
    --env-file /opt/qa-system/docker/.env \
    -f /opt/qa-system/docker/docker-compose.centos7.yml "$@"
}

# ① compose 入口（权威来源 = 现役容器 label，不要靠 ls 猜）
docker inspect qa-backend --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}'
#    停：与 /opt/qa-system/docker/docker-compose.centos7.yml 不一致 ⇒ 停，人工核对
qa_compose config --quiet && echo COMPOSE_OK          # 停：报错
qa_compose config | grep 'image:'                    # 记录现役引用名（应为 qa-backend:offline / qa-system_frontend）
qa_compose ps                                          # 基线；mysql-demo Exit 1 已知问题，忽略
docker images --format '{{.Repository}}:{{.Tag}} {{.ID}}' | grep -E 'offline|frontend'   # 现役镜像 ID（回滚锚用）

# ② 现役前端 bundle（回滚后要能对比）
docker exec qa-frontend sh -c "ls /usr/share/nginx/html/assets/ | head"

# ③ backend 镜像的**全部消费者**（换镜像必须全部 recreate，见 §worker 同步铁律）
qa_compose config | grep -B 12 'image: qa-backend:offline'

# ④ 健康（双 200）
curl -s http://localhost:8000/api/v1/health && curl -sI http://localhost:5173/ | head -1
#    停：非 200 ⇒ 停（先查现役是否有故障，不要带着故障发版）

# ⑤ 磁盘
df -h /opt /home | tail -2                              # 停：>90% ⇒ 停

# ⑥ ★迁移版本（PRE_VER 的唯一权威来源；读不到 = 停）
docker exec qa-backend sh -c 'alembic current 2>/dev/null | tail -1'

# ⑦ 5433 关键表行数基线（发版后逐项比对，防「迁移把数据搞塌了」）
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -tAc "
  SELECT (SELECT count(*) FROM business_object), (SELECT count(*) FROM semantic_release),
         (SELECT count(*) FROM users), (SELECT count(*) FROM roles),
         (SELECT count(*) FROM business_rule_set), (SELECT count(*) FROM system_config);"'
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -tAc "
  SELECT count(*) FROM information_schema.tables WHERE table_schema='"'"'public'"'"';"'
```

**PRE_VER 判定**：

| Phase 0 读到               | 本批迁移区间              | 处置                           |
| ------------------------ | ------------------- | ---------------------------- |
| `0202`                   | `0203`→`0235`（33 条） | **预期路径**，继续                  |
| `0225`                   | `0226`→`0235`（10 条） | 1221 那批若已发；继续（口径同上）          |
| `0235`                   | 无                   | 本批已在生产 ⇒ **停**（本批无迁移增量，重新评估） |
| 其它（如 `0216`/`0199`/分支版本） | —                   | **停，人工核对**（可能是未记录的中间态）       |

## Phase 1 回滚锚点（三者齐备才准进 Phase 2）

```bash
# ① 镜像锚（引用名自带 tag ⇒ 锚 tag 写法：<repo>:pre-<标识>，**不能再拼一层**）
docker tag qa-backend:offline qa-backend:pre-0102-q4v1301
docker tag qa-system_frontend qa-system_frontend:pre-0102-q4v1301

# ② pg_dump（33 条迁移含 DDL ⇒ 必须备份；0 字节 ⇒ 重跑）
docker exec qa-postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  > /opt/qa-system/backups/pg_pre_0102-q4v1301_$(date +%Y%m%d_%H%M).sql
ls -la /opt/qa-system/backups/ | grep 0102-q4v1301

# ③ PRE_VER 记录（写进本文档 §本批生成变量表）
```

## Phase 2 传输

```bash
# 开发机
scp ~/qa-release-artifacts/0102-q4v1301/qa-backend-0102-q4v1301.tar.gz \
    ~/qa-release-artifacts/0102-q4v1301/qa-frontend-0102-q4v1301.tar.gz \
    <生产用户>@<生产主机>:/home/qa-system/docker-rpms/

# 生产机：先比 sha256（与 §1 一致才继续）
sha256sum /home/qa-system/docker-rpms/qa-*-0102-q4v1301.tar.gz
docker load -i /home/qa-system/docker-rpms/qa-backend-0102-q4v1301.tar.gz
docker load -i /home/qa-system/docker-rpms/qa-frontend-0102-q4v1301.tar.gz

# ⚠️ **load 后必须立即 tag 成 compose 引用名**（2026-12-10 实战两次踩坑：backend 与
#    frontend 都漏了这一步 ⇒ recreate 仍跑旧镜像）。load 只落镜像，**不会**改引用名指向。
docker tag qa-system-backend:amd64-0102-q4v1301  qa-backend:offline
docker tag qa-system-frontend:amd64-0102-q4v1301 qa-system_frontend

# 内容自证（⚠️ **不要**用 Image ID 比对——buildx manifest-list 形态的镜像经 load
#    物化到老 Docker（19.03）后 config ID 会变（2026-12-10 实测 07f05e4048f0 →
#    生产 c301f5194931），内容不变。sha256 比对 + 下面的内容自证才是有效判据）：
docker run --rm --entrypoint sh qa-system-backend:amd64-0102-q4v1301 \
  -c 'ls /app/alembic/versions/ | grep -E "023[0-9]" && grep -rc "RUN_SNAPSHOT_OUT_OF_SCOPE" /app/app/services/ai_application_runtime.py'
docker run --rm --entrypoint sh qa-system-frontend:amd64-0102-q4v1301 \
  -c "ls /usr/share/nginx/html/assets/ | head -3"
```

## Phase 3 切换（先后端再前端；worker 随 backend 一并 recreate）

```bash
# ① backend（容器 CMD 自带 `alembic upgrade head` ⇒ 一次跑完 0203→0235）
qa_compose up -d --no-build --no-deps --force-recreate backend
docker logs -f qa-backend 2>&1 | grep -E "Running upgrade|Application startup complete|ERROR|Can't locate revision"
#   预期：Running upgrade 0202 -> ... -> 0235 → startup complete；出错 = 停（见 §7）
#   ⚠️ 本批 33 条迁移 ⇒ 首次启动会比平时久；**不要**因为慢就中途 kill

# ② 迁移版本复核
docker exec qa-backend sh -c 'alembic current 2>/dev/null | tail -1'    # 必须 0235 (head)

# ③ 【引用 qa-backend:offline 的全部服务】同步换镜像（2026-12-10 生产实测：三个——
#    backend / agent-orchestration-worker / **document-worker**）。漏任何一个 = 旧代码跑新库
#    （迁移链不认 0235 ⇒ Can't locate revision 起不来；或旧 warmUp 校验炸 restart 循环
#    ⇒ 编排 run 永 QUEUED ⇒ 前端假超时）。
qa_compose up -d --no-build --no-deps --force-recreate agent-orchestration-worker document-worker
#    编排 worker 另有 compose 派生引用名（v1 规则 <project>_<service>）：
docker tag qa-system-backend:amd64-0102-q4v1301 qa-system_agent-orchestration-worker
qa_compose up -d --no-build --no-deps --force-recreate agent-orchestration-worker

# ④ 终验：三个容器 Image ID 必须**互相相同**（判据是"相同"，不是"等于本机某值"——
#    load 物化后 config ID 与本机不同，见 Phase 2 注）；再加内容自证双保险：
docker inspect qa-backend qa-agent-orchestration-worker qa-document-worker \
  --format '{{.Name}} {{.Image}}'

# ⑤ 前端
qa_compose up -d --no-build --no-deps --force-recreate frontend

# ⑥ .env：本批**无需任何改动**（新增功能面全部默认关 ⇒ 零行为变化）
```

## Phase 4 验收探针（本批定制）

```bash
# A. 迁移与结构
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -tAc "select version_num from alembic_version"'   # 0235
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -c "\dt"' | grep -E 'business_rule_set|modeling_candidate|ai_application_run|answer_feedback'
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -c "\d business_object"' | grep published_release_id

# B. ★5433 关键表行数与 Phase 0 步骤 ⑦ 的基线**逐项相等**（防迁移把数据搞塌）
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -tAc "
  SELECT (SELECT count(*) FROM business_object), (SELECT count(*) FROM semantic_release),
         (SELECT count(*) FROM users), (SELECT count(*) FROM roles),
         (SELECT count(*) FROM business_rule_set), (SELECT count(*) FROM system_config);"'
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -tAc "
  SELECT count(*) FROM information_schema.tables WHERE table_schema='"'"'public'"'"';"'

# C. 新路由（401/403 = 已注册+鉴权生效；404 = 未注册 ⇒ 停）
for p in /api/v1/business-rules/approved /api/v1/chat-analysis/favorites /api/v1/ai-applications \
         /api/v1/business-rules/PROCUREMENT_LINE_JUDGEMENT/diff; do
  printf "%s -> " "$p"; curl -s -o /dev/null -w "%{http_code}\n" "http://localhost:8000$p"; done
#   注：diff 端点原为 500（D-Q4D07-02 修复）⇒ 本批应得 403（已注册），不得是 500

# D. 前端 bundle = 本批新名（≠ 现役）
docker exec qa-frontend sh -c "ls /usr/share/nginx/html/assets/ | head -3"   # 期望 index-BqiTDc6B.js
curl -s http://localhost:5173/ | grep -o 'index-[A-Za-z0-9_-]*\.js' | head -1

# E. worker 健康（不是 Restarting）+ 编排 run 无 QUEUED 堆积
docker ps --format '{{.Names}}\t{{.Status}}' | grep worker
docker logs qa-agent-orchestration-worker --tail 20 2>&1 | grep -iE "ValueError|不在 BUILTIN 白名单"   # 无输出 = 正常
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -tAc "
  SELECT status, count(*) FROM agent_orchestration_run GROUP BY status;"'

# F. 双 200
curl -s http://localhost:8000/api/v1/health && curl -sI http://localhost:5173/ | head -1

# G. 浏览器（硬刷新）：七中心导航、我的 AI 应用、采购 Copilot、工作台、知识面板
```

### Phase 4-I1：存量调度补执行身份（**必做**的人工步骤）

若 Phase 0 读到 PRE_VER ≤ `0201`（`0202` 在本批区间内），`0202` 的回填 SQL 在生产**可能匹配 0 行**
（`agent_definition.owner` 是组织 code 非 username）⇒ 存量 `agent_schedule.user_id` 全 NULL
⇒ **部署后定时任务被跳过**（fail-closed，写 error 运行日志）。核查 + 补救：

```bash
# 核查（列出被跳过的存量调度）
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -tAc \
  "SELECT id, agent_id FROM agent_schedule WHERE user_id IS NULL AND is_active"'
# 每个要继续跑的调度：SELECT id, username FROM users WHERE username='<责任人>'; 拿 users.id
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -c \
  "UPDATE agent_schedule SET user_id = <users.id> WHERE id = <调度id>;"'
```

> 上次发版（1210-perm01）已实测：生产 `agent_schedule` **无启用中的存量行** ⇒ 预计本批同样无需补。
> 不补救 = 该调度保持停跑（无安全风险，纯可用性损失）。

### Phase 4-I2：本批**不做**的事（明确写进验收记录）

- ❌ **不开**任何新功能开关（`ENABLE_*` 全保持默认关 ⇒ 部署后行为等价今天）
- ❌ **不做**灰度（表权限灰度按 `Harness/changes/2026-12-09-data-table-permission/deploy-prod.md` 四步另行操作）
- ❌ **不触发** `business_object` 的发布写入（5433 的 10 个对象 `publishStatus` 仍「未知」= null 不回落 ⇒ 需发布动作授权）
- ❌ **不改**评测签核数据（题库 `cases.jsonl` 28 approved / 12 rejected 是仓库资产，非生产业务面）

## §7 回滚（写死，不现想）

```bash
# 整体回滚：先降库（必须用【新镜像】跑 downgrade——旧镜像起不来 0235 库）
qa_compose stop backend
docker run --rm --network qa-system_default \
  -v /opt/qa-system/docker/.env:/app/.env:ro \
  qa-system-backend:amd64-0102-q4v1301 alembic downgrade <PRE_VER>
#   ⚠️ PRE_VER=0202 ⇒ 连带回退 0203–0235（33 条）⇒ 新建的表/列会丢
#      ⇒ 只能回退到「这些新表里没有生产业务数据」的前提成立时；否则改走数据回滚。
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -c "select version_num from alembic_version"'
docker tag qa-backend:pre-0102-q4v1301 qa-backend:offline
docker tag qa-system_frontend:pre-0102-q4v1301 qa-system_frontend
docker tag qa-backend:pre-0102-q4v1301 qa-system_agent-orchestration-worker   # 派生名回指，防悬空
qa_compose up -d --no-build --no-deps --force-recreate backend agent-orchestration-worker document-worker frontend
# 数据回滚（如需）：psql -f /opt/qa-system/backups/pg_pre_0102-q4v1301_*.sql
```

**替代路径（推荐先评估）**：本批**零行为变化**（新增功能面全关）⇒ 若只是某个新面出问题，
优先「关该功能的开关 + recreate」，**不动库**（回滚 33 条迁移的代价远大于回滚一个开关）。
真要整体回退，再按上面的 downgrade 流程。

## §8 本批明确没做的事

- ❌ 不动数据容器（postgres / neo4j / milvus / minio / mysql-demo / etcd）
- ❌ 不改 `.env`（新增功能面全默认关；`SECRET_KEY` / 口令类一律不碰）
- ❌ 不现场 build（`--no-build` 全程）
- ❌ 不开任何 `ENABLE_*` 开关（⇒ 部署后行为等价今天）
- ❌ 不做灰度、不动表权限开关
- ❌ 不带任何未合 main 的改动（镜像 = `main@78d770e7`）
- ❌ v1 禁 `--remove-orphans`
- ❌ 不代签 Z15 四方签认（D06/D08 汇总时另办）

## §9 与「放行」的区分

**发版 ≠ 放行**：

- 本方案只交付「代码上生产」（新功能面全部关闭 ⇒ 行为等价今天）；
- 功能开闸是**独立的第二次动作**，须先过第四批的裁决清单
  （`Harness/changes/2026-12-21-v14-batch47-handover/blockers.md` 的 12 条 + A05/A06/D07/D08 的成绩）；
- 其中 **C1/C2**（生产本体补 `UNIT` / 组织 / 状态属性）不补则采购只读面在生产 422（fail-closed，符合口径但功能不可用）。

## §10 本批已知的技术债（登记，不在本批修）

| # | 内容 | 责任 |
|---|---|---|
| 1 | 生产本体缺 `UNIT`/组织/状态属性 ⇒ 采购只读面 422 | C1/C2 裁决 + 生产数据治理 |
| 2 | 生产 `business_object` 的 10 个对象 `publishStatus` 全「未知」（null 不回落） | 需发布动作授权（B03-6 数据治理） |
| 3 | A05 正式 G2 未通过（112 键真跑：融合 1.79%）⇒ 缺陷已修但**未重跑** | 重锁候选后重跑 A05（需 D05/D08 窗口） |
| 4 | 生产镜像与本机 Image ID 不同（load 物化）⇒ 判据只能用 sha256 + 内容自证 | 已知行为 |

## §11 发版后追加操作（2027-01-02）：生产开启七中心导航（NAV-07 迁移）

> 发版本身按 §8 未开任何 `ENABLE_*`；部署后 F12 出现 `GET /api/v1/menu-config/navigation 404`
> （前端 `AppLayout` 对 404 回退旧壳），经用户确认后在生产补做 NAV-07 存量迁移并开启开关。

### 11.1 生产初始状态（只读核对）

- **`.env`**：`ENABLE_NAV_CENTERS` / `ENABLE_AI_APPLICATIONS` / `ENABLE_OPS_METRICS` 均未设置（= 关）；
  `ENABLE_AGENT_ORCHESTRATION=true`（与 11-23 清单一致）。⇒ 上述 404 均为「开关默认关」的预期信号，不是回归。
- **`menu_config`**：86 行、`center.*` = 0（从未做过 NAV-07 迁移）。
- 三容器 Image ID 一致（`sha256:a5e5bb5b…`）。

### 11.2 首次 dry-run 冲突与根因（生产数据偏离仓库基线）

`dry-run`：`ok:false`、`menuRows:86`，17 条冲突，根因 = 生产有 **3 个仓库配置里不存在的自定义根**：

| 自定义根（id，无 `parent_id`） | 挂在其下的叶（应挂的旧父级，均为生产已存在的可见旧根） |
|---|---|
| `document` (1768) | `item.documents` / `item.wikiPages` / `item.wikiImport` / `item.contractClauses` / `item.opsDashboard` / `item.retrievalEval` → `section.enterpriseWiki`；`item.documentRelationReview` → `section.foundation` |
| `progress` (1633) | `item.workflowInstances` / `item.workflowApprovals` / `item.workflowDefinitions` → `sectionprocess` |
| `intoSystem` (1905) | `item.semanticRelease` / `item.discoveryReview` → `ontologycon`；`item.lineage` → `serviceconfig`；`item.localImport` → `section.foundation` |

- 冲突：3 条 `UNKNOWN_CUSTOM` + 14 条 `LEAF_PARENT_CONFLICT`；同一根因。
- 同时确认：`permission_grant` / `user_menu_favorite` 对 3 个自定义根 **0 引用**（可安全删除空根）；
  14 个叶的 code 不变 ⇒ 授权/收藏不受影响。
- 其它已核：`item.reports` / `item.supplier360` / `item.supplierRisk` 属 `RETIRED_CODES`（正常）；
  配置多 1 个叶 `item.aiApplications`（生产未 seed，`ENABLE_AI_APPLICATIONS` 关，不阻塞）。
- 注：曾先跑 `UPDATE ... item.aiapplication → item.aiApplications`，结果为 `UPDATE 0`（生产无此码名漂移，与 5433 不同）。

### 11.3 处置（单事务，已执行）

1. 重挂 14 个叶到 `legacyParents` 对应旧父级（`UPDATE 14`）+ 删除 3 个空自定义根（`DELETE 3`）：`menu_config` 86 → **83 行**。
2. `dry-run` 复核：**`ok:true`、`conflicts:[]`**、`createCenters:7`、`createGroups:34`、`moves:70`、
   `visibleDowngrades:3`、`hiddenAncestorLeaves:[item.researchSession, item.agentOrchestration, item.agentTasks]`、
   `preMenu:92bc5836…`。
3. `apply`：`batchId=20270101T181546-72e676`，`ok:true`，`created:41`，`menuRows 83 → 124`，
   `netChanges:73`，`postMenu:6daf4c5a69ba093b2f7e1341efe5396a0ae9925529c1421b242ba6a5522dff09`。
4. `verify`：`ok:true`、`state:applied`，`rowDiffs/pathDiffs/effectiveDiffs/favoriteDiffs/grantDiffs` **全空**，
   `currentMenu == postMenu`（`6daf4c5a…`）。
5. 开关：`/opt/qa-system/docker/.env` 置 `ENABLE_NAV_CENTERS=true`（备份
   `.env.bak_<ts>_navcenters`）→ 先改后 recreate **三消费者**
   （`backend` + `agent-orchestration-worker` + `document-worker`，`--no-build --no-deps --force-recreate`）。
6. 验收：容器内 `ENABLE_NAV_CENTERS=true`；三容器 Image ID 相同；`GET /api/v1/menu-config/navigation`
   **404 → 403**（已注册、未登录被鉴权拦截）；浏览器硬刷新后返回 200、侧边栏切七中心。

### 11.4 备份与回滚

- 备份：`/opt/qa-system/backups/pg_pre_nav_centers_20270102_0205.sql`（137,409,242 B，迁移前基线；
  内含 11.3 重挂前的 86 行状态）。
- 回滚顺序：
  1. 关开关：`.env` 置 `ENABLE_NAV_CENTERS=false` → recreate 三消费者 ⇒ 前端秒回旧壳（数据保留）；
  2. 还原迁移：`docker exec qa-backend python -m scripts.migrate_menu_centers_v1 --allow-prod-write rollback --batch-id 20270101T181546-72e676`；
  3. 还原 11.3 第 1 步（重挂/删根）用上述 pg 备份。

### 11.5 未做 / 遗留

- 未开 `ENABLE_AI_APPLICATIONS`、`ENABLE_OPS_METRICS`：`/me/ai-applications`、`/ops-metrics/summary`
  的 404 仍属各自开关门控的预期行为（是否放行另行决策）。
- 未 seed `item.aiApplications`（生产无该行；AI 应用功能未启用）。
- 迁移后旧壳投影仍可用（回滚路径 1 已保证）；旧壳下 3 个自定义根消失、14 叶归并到正式旧分区。

## §12 发版后生产问题（2027-01-02）：受控数据对话 403「所选模型 deepseek-chat 未获授权」

> 本条推翻 §0「部署后默认行为等价今天」的一个例外：**P1-07 受控数据模型授权闸是代码级
> 无条件生效（不看 `ENABLE_*`），只依赖数据源已有状态**，而生产 THBI Oracle 早已 `table_acl_enabled=true`。

### 12.1 现象与根因

- 现象：对话报 `403 当前数据源为受控数据，所选模型 deepseek-chat 未获授权处理受控数据；请改用已授权模型或联系管理员授权`。
- 根因：`backend/app/services/model_gateway/sensitivity.py`（P1-07 D04.02/T03，提交
  `7e83bb94`）**上一版生产 `d5b63937` 中不存在**，随 0102 首次上生产：
  - 受控数据判据 = `data_source.table_acl_enabled`；生产 `data_source` #1 THBI Oracle = **t**
    （#3 SRM-TH = f）；旧镜像没有该模块 ⇒ 发版前对话不拦（数据实际已发往公网 deepseek）。
  - 外部模型（`deepseek-chat`，`openai_compatible_proxy` → `https://api.deepseek.com/v1`）只有列入
    `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS` 才被允许；生产该 key **0 行** ⇒ 全部拒绝。
  - 生产 `llm_config` 唯一活跃对话模型 = `deepseek-chat`（#1 `bge-m3-mlx-8bit` 是 ollama embedding
    且 `is_active=f` ⇒ 无内部对话模型可换；#3 `Deepseek-v4-flash` 外部、`is_active=f`）。
- 生产只读核对：`system_config` key 0 行；`data_source`: #1 THBI Oracle `table_acl_enabled=t`；
  `llm_config`: 仅 #2 `deepseek-chat` 活跃。

### 12.2 处置（用户已确认并执行 A）

- 合规拍板后写入授权名单（`system_config` 运行时 KV，每请求读取，**无需重启/recreate**）：

```sql
INSERT INTO system_config(key, value, description)
VALUES ('LLM_CONTROLLED_DATA_ALLOWED_MODELS', 'deepseek-chat',
        '受控数据可用外部模型授权名单（逗号分隔 model_name）')
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_time = NOW();
```

- 未采用的替代：B 换内部模型（无可用内部对话模型）；C 关 THBI Oracle 的 `table_acl_enabled`
  （会连带关掉表级权限过滤，影响面过大）。
- 回滚：删除该 key 行或置空 ⇒ 回到「外部模型全部拒绝」的 fail-closed 状态（下个请求生效）。
- 后续：若启用 #3 `Deepseek-v4-flash` 处理受控数据，把 value 追加 `,Deepseek-v4-flash`
  （大小写与 `llm_config.model_name` 完全一致）；管理 UI「系统参数」页只可改已存在 key 的 value，
  不存在时需 SQL 插入。

### 12.3 已知影响登记

- 本批 `README`/`§0` 的「零行为变化」对「已开 table_acl_enabled 的数据源 + 仅外部模型」不成立；
  后续发版预检应加一条：核对生产 `data_source.table_acl_enabled=true` 的源与
  `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS` 是否配套。
