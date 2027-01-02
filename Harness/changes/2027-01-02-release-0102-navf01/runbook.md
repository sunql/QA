# 发版 runbook — 0102-navf01（NAV-F 收尾批次）

> 权威结构范本：`Harness/changes/2026-11-22-prod-deploy/runbook.md`；固定值已按 thdeploy 技能固定值表预填。
> 生产机命令一律 `qa_compose`（v1 包装函数），禁止裸 `docker compose`。
> 上一版：`Harness/changes/2027-01-02-release-0102-q4v1301/runbook.md`（生产现役）。

## 本批生成变量

| 变量 | 值 | 来源 |
|---|---|---|
| 发版标识 | `0102-navf01` | — |
| 源 commit | `17854a48`（main，含 #413/#408/#410/#411 合入） | 本地 |
| PRE_VER | ⏳ **Phase 0 步骤 ⑥ 在生产实测**（预期 `0235` ＝上次 `0102-q4v1301`） | 生产 |
| 迁移区间 | **`0235` → `0235`：0 条新迁移**（本批不含任何 alembic 变更） | 本地 `alembic heads` = `0235` |
| backend 镜像 | `qa-system-backend:amd64-0102-navf01`（`925d869fad9d`，tar.gz 570,808,275 B） | 本机 amd64 构建 |
| frontend 镜像 | `qa-system-frontend:amd64-0102-navf01`（`c78c2f8aae24`，tar.gz 27,734,197 B） | 本机 amd64 构建 |
| tar 落地 | `/home/qa-system/docker-rpms/qa-backend-0102-navf01.tar.gz`、`qa-frontend-0102-navf01.tar.gz` | 生产 |
| 本机持久副本 | `~/qa-release-artifacts/0102-navf01/` | 本机 |

## §0 一句话说清这次改了什么

**NAV-F 收尾批次入 main**（相对生产现役 `0102-q4v1301` = `main@78d770e7`，共 8 个合并/提交）：

| PR / 合并 | 内容 | 面 |
|---|---|---|
| `#404`（`6af8e6e9`） | merge-gate：main 直推不套 PR 新鲜度（`--judged-kind main_push`）+ 安全评审补强（`ci_head.py`/`ci_gh.py`/`ci_failure_set.py`/`ci_surface.py` + 单测 + workflow/CODEOWNERS） | CI 工具（随镜像入 backend，不影响运行面） |
| `#405`（`09cdb0cd`） | 类召回：向量检索作用域**排除 ODS 业务表**（显式点名 ODS 时保留）+ 锚定未命中留痕（`chat_recall.py`） | backend 问答召回 |
| `#406`（`96dbb8e6`） | 系统参数页支持**新增参数**：`POST /api/v1/admin/system-config`（admin-only，201，409，审计 CREATE）+ 前端「新增参数」按钮/模态 | backend + frontend |
| `#411`（`3d3cbb25`，他线合入） | 应用中心固定落应用目录 + 侧栏固定入口（应用目录 / 采购协同） | frontend 导航 |
| `#413`（`b7b83d9b`，原 #407/#409/#412 合并批） | **F05 标题边距与模板整改**（31 路由：唯一 h1 20px/600 PageHeader、effectiveInset=24、6 原横滚页改仅表内 `scroll.x`；含 3 个新 i18n key）+ 全部 NAV-F 证据（F01/F03/F04 审计/F05/F06） | frontend 页面 + 文档/证据 |
| `#408`（`a8140403`） | NAV-F04 48 页历史布局复核证据 | 文档 |
| `#410`（`17854a48`） | **V07 催货管理 390px 横向溢出修复**（三表局部 `scroll.x`；五档回归） | frontend 页面 |

- **迁移**：无（`alembic` 仍 `0235`）；**依赖**：无变化（`backend/uv.lock` sha256 与生产现役一致 `800dac33d90c5428…`；`frontend/package-lock.json` 未改）。
- **开关**：不改 `.env`（生产已按 `0102-q4v1301` §11 置 `ENABLE_NAV_CENTERS=true`；本批保持）。
- **本批有可见行为变化**（与上批「零行为变化」不同，见 §0 表）：页面标题/边距/局部滚动（F05）、催货移动端（F02）、应用中心入口（#411）、系统参数新增 API（#406）、召回质量（#405）。
- **已知未修保持原状**：采购只读面 fail-closed（`BINDING_MISSING_STATUS`/`BINDING_MISSING_ORG_KEY`，见 §10）；启动日志「采购本体绑定 seed 失败」ERROR 仍会出现（既有缺口）。

**验收标准**：health 200、`alembic current` = `0235`、5433 关键表行数与 Phase 0 逐项相等、`POST /api/v1/admin/system-config` 未登录得 **401/403**（不得 405/404 ⇒ 证明新代码在位）、前端 bundle = `index-CXXgX-YX.js`（≠ 现役 `index-BqiTDc6B.js`）、**三后端容器 Image ID 相同**、worker 不 Restarting、浏览器七中心/应用中心/催货 390/F05 样页正常。

## §1 交付物（本机构建 + 内容自证）

### 构建命令（构建机，amd64 交叉）

```bash
# ⚠️ backend 必须显式指定 amd64 基础镜像（本机 arm64 同时存在两版 base）。
# ⚠️ 构建上下文 = 17854a48 的干净树（detached worktree `.worktrees/img-78d770e7` 已 pin 到 17854a48）。
docker buildx build --platform linux/amd64 \
  --build-arg RUNTIME_BASE=qa-system-backend-base:2026-11-amd64 \
  -f docker/Dockerfile.backend -t qa-system-backend:amd64-0102-navf01 --load .
docker buildx build --platform linux/amd64 \
  --build-arg NPM_REGISTRY=https://registry.npmmirror.com \
  --build-arg VITE_API_BASE_URL= \
  -f docker/Dockerfile.frontend -t qa-system-frontend:amd64-0102-navf01 --load .
# 生产前端 VITE_API_BASE_URL= 空 ⇒ 同源相对路径 /api/v1（nginx 反代）。
```

### 打包与指纹

```bash
mkdir -p ~/qa-release-artifacts/0102-navf01
docker save qa-system-backend:amd64-0102-navf01  | gzip > ~/qa-release-artifacts/0102-navf01/qa-backend-0102-navf01.tar.gz
docker save qa-system-frontend:amd64-0102-navf01 | gzip > ~/qa-release-artifacts/0102-navf01/qa-frontend-0102-navf01.tar.gz
shasum -a 256 ~/qa-release-artifacts/0102-navf01/*.tar.gz
```

| 交付物 | Image ID | 大小 | sha256 |
|---|---|---|---|
| `qa-backend-0102-navf01.tar.gz` | `925d869fad9d` | 570,808,275 B（544M） | `8f6fc3290c5c293019dc8143bd5cfe78bbf581c7031275abd56af95b54e4f0bd` |
| `qa-frontend-0102-navf01.tar.gz` | `c78c2f8aae24` | 27,734,197 B（26M） | `16fa3e0ce98adc426ca28defbc83af054c8688608f268c60729c8915112f1706` |

完整 sha256（传输后逐字节核对用）：

```
8f6fc3290c5c293019dc8143bd5cfe78bbf581c7031275abd56af95b54e4f0bd  qa-backend-0102-navf01.tar.gz
16fa3e0ce98adc426ca28defbc83af054c8688608f268c60729c8915112f1706  qa-frontend-0102-navf01.tar.gz
```

### 内容自证（已在构建机实测通过）

```bash
docker run --rm --platform linux/amd64 --entrypoint sh qa-system-backend:amd64-0102-navf01 -c '
  uname -m; ls /app/alembic/versions/ | grep -E "^0235_";
  sha256sum /app/uv.lock;
  grep -c "_isExplicitOdsRequest\|anchor_rescue_nomatch" /app/app/services/chat_recall.py;
  grep -c "async def createSystemConfig" /app/app/api/v1/system_config.py;
  grep -c "resolveMainPushFreshness\|_mainPushPremiseError" /app/app/utils/ci_head.py'
docker run --rm --platform linux/amd64 --entrypoint sh qa-system-frontend:amd64-0102-navf01 -c '
  ls /usr/share/nginx/html/assets/ | grep -E "^index-.*\.(js|css)$";
  JS=$(ls /usr/share/nginx/html/assets/index-*.js);
  grep -c "localhost:5173" "$JS";
  for k in "业务域管理" "新增参数" "应用目录" "报告对比"; do printf "%s=" "$k"; grep -o "$k" "$JS" | wc -l; done'
```

| 检查 | 结果 |
|---|---|
| 架构 | `x86_64` ✓ |
| 镜像内 alembic 最高迁移 | `0235_business_object_release_publication.py` ✓（与生产一致，无新迁移） |
| `uv.lock` sha256 | `800dac33d90c5428…` ✓（= 依赖锁指纹，与生产现役一致 ⇒ 依赖未变） |
| #405 召回标记 `_isExplicitOdsRequest`/`anchor_rescue_nomatch` | 8 处 ✓ |
| #406 `createSystemConfig` | 1 处 ✓ |
| #404 `ci_head.resolveMainPushFreshness/_mainPushPremiseError` | 5 处 ✓ |
| 前端 bundle | `index-CXXgX-YX.js` / `index-DTTlEeDi.css` ✓（≠ 生产现役 `index-BqiTDc6B.js`） |
| 前端 API 基址 | 空（同源；`localhost:5173` 命中 0）✓ |
| 前端新文案 | `业务域管理`×2 / `新增参数`×2 / `应用目录`×5 / `报告对比`×1 ✓ |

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

# ② 现役前端 bundle（回滚后要能对比；预期 index-BqiTDc6B.js）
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

# ⑦ 5433 关键表行数基线（发版后逐项比对；本批无迁移，仍应逐项相等）
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -tAc "
  SELECT (SELECT count(*) FROM business_object), (SELECT count(*) FROM semantic_release),
         (SELECT count(*) FROM users), (SELECT count(*) FROM roles),
         (SELECT count(*) FROM business_rule_set), (SELECT count(*) FROM system_config),
         (SELECT count(*) FROM menu_config), (SELECT count(*) FROM menu_config WHERE visible=false);"'
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -tAc "
  SELECT count(*) FROM information_schema.tables WHERE table_schema='"'"'public'"'"';"'

# ⑧ 已开的开关记录（本批不改；预期 ENABLE_NAV_CENTERS=true）
docker exec qa-backend sh -c 'env | grep -E "^ENABLE_(NAV_CENTERS|AI_APPLICATIONS|OPS_METRICS|AGENT_ORCHESTRATION)="'
```

**PRE_VER 判定**：

| Phase 0 读到 | 本批迁移区间 | 处置 |
|---|---|---|
| `0235` | 无（0 条） | **预期路径**，继续 |
| 其它（`0202` / `0225` / 分支版本） | — | **停，人工核对**（本批镜像只到 0235 且无新迁移；若生产不是 0235，说明现役与记录不符） |

## Phase 1 回滚锚点（三者齐备才准进 Phase 2）

```bash
# ① 镜像锚（<repo>:pre-<标识>，不能再拼一层 tag）
docker tag qa-backend:offline qa-backend:pre-0102-navf01
docker tag qa-system_frontend qa-system_frontend:pre-0102-navf01

# ② pg_dump（本批 0 迁移，仍做安全备份；0 字节 ⇒ 重跑）
docker exec qa-postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  > /opt/qa-system/backups/pg_pre_0102-navf01_$(date +%Y%m%d_%H%M).sql
ls -la /opt/qa-system/backups/ | grep 0102-navf01

# ③ PRE_VER 记录（写进本文档 §本批生成变量表）
```

## Phase 2 传输

```bash
# 开发机
scp ~/qa-release-artifacts/0102-navf01/qa-backend-0102-navf01.tar.gz \
    ~/qa-release-artifacts/0102-navf01/qa-frontend-0102-navf01.tar.gz \
    <生产用户>@<生产主机>:/home/qa-system/docker-rpms/

# 生产机：先比 sha256（与 §1 一致才继续）
sha256sum /home/qa-system/docker-rpms/qa-*-0102-navf01.tar.gz
docker load -i /home/qa-system/docker-rpms/qa-backend-0102-navf01.tar.gz
docker load -i /home/qa-system/docker-rpms/qa-frontend-0102-navf01.tar.gz

# ⚠️ load 后必须立即 tag 成 compose 引用名（load 不会改引用名指向）
docker tag qa-system-backend:amd64-0102-navf01  qa-backend:offline
docker tag qa-system-frontend:amd64-0102-navf01 qa-system_frontend

# 内容自证（不信 Image ID 相等；load 物化 ID 会变，用内容判据）：
docker run --rm --entrypoint sh qa-system-backend:amd64-0102-navf01 \
  -c 'uname -m; grep -c "async def createSystemConfig" /app/app/api/v1/system_config.py; grep -c "_isExplicitOdsRequest" /app/app/services/chat_recall.py'
docker run --rm --entrypoint sh qa-system-frontend:amd64-0102-navf01 \
  -c "ls /usr/share/nginx/html/assets/ | grep -E '^index-'"     # 期望 index-CXXgX-YX.js
```

## Phase 3 切换（先后端再前端；worker 随 backend 一并 recreate）

```bash
# ① backend（容器 CMD 自带 alembic upgrade head；本批无新迁移 ⇒ 应为 no-op ⇒ 很快 startup complete）
qa_compose up -d --no-build --no-deps --force-recreate backend
docker logs -f qa-backend 2>&1 | grep -E "Running upgrade|Application startup complete|ERROR|Can't locate revision"
#   预期：无 Running upgrade（已在 0235）→ Application startup complete；出错 = 停（见 §7）
#   注：既有启动 ERROR「采购本体绑定 seed 失败」与 RAG v2 维度告警仍会出现（既有缺口，非本批新回归）

# ② 迁移版本复核
docker exec qa-backend sh -c 'alembic current 2>/dev/null | tail -1'    # 必须 0235 (head)

# ③ 引用 qa-backend:offline 的全部服务同步换镜像（backend / agent-orchestration-worker / document-worker）
qa_compose up -d --no-build --no-deps --force-recreate agent-orchestration-worker document-worker
#    编排 worker 另有 compose 派生引用名（v1 规则 <project>_<service>）：
docker tag qa-system-backend:amd64-0102-navf01 qa-system_agent-orchestration-worker
qa_compose up -d --no-build --no-deps --force-recreate agent-orchestration-worker

# ④ 终验：三个容器 Image ID 必须互相相同；再加内容自证
docker inspect qa-backend qa-agent-orchestration-worker qa-document-worker \
  --format '{{.Name}} {{.Image}}'

# ⑤ 前端
qa_compose up -d --no-build --no-deps --force-recreate frontend

# ⑥ .env：本批**无需任何改动**（ENABLE_NAV_CENTERS=true 保持；先改后 recreate 铁律不触发）
```

## Phase 4 验收探针（本批定制）

```bash
# A. 迁移与结构（不变）
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -tAc "select version_num from alembic_version"'   # 0235
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -tAc "select count(*) from information_schema.tables where table_schema='"'"'public'"'"'"'   # = Phase 0

# B. ★5433 关键表行数与 Phase 0 步骤 ⑦ 基线逐项相等（含 menu_config / visible=false）
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -tAc "
  SELECT (SELECT count(*) FROM business_object), (SELECT count(*) FROM semantic_release),
         (SELECT count(*) FROM users), (SELECT count(*) FROM roles),
         (SELECT count(*) FROM business_rule_set), (SELECT count(*) FROM system_config),
         (SELECT count(*) FROM menu_config), (SELECT count(*) FROM menu_config WHERE visible=false);"'

# C. 路由探针（未登录 ⇒ 401/403 = 已注册；404/405 = 旧代码/未注册 ⇒ 停）
curl -s -o /dev/null -w "POST system-config -> %{http_code}\n" -X POST http://localhost:8000/api/v1/admin/system-config
#   ★ 新路由：本批应得 401/403；若 405（Method Not Allowed）或 404 ⇒ backend 还是旧镜像
for p in /api/v1/menu-config/navigation /api/v1/business-rules/approved /api/v1/chat-analysis/favorites; do
  printf "%s -> " "$p"; curl -s -o /dev/null -w "%{http_code}\n" "http://localhost:8000$p"; done

# D. 前端 bundle = 本批新名（≠ 现役 index-BqiTDc6B.js）
docker exec qa-frontend sh -c "ls /usr/share/nginx/html/assets/ | grep -E '^index-'"
curl -s http://localhost:5173/ | grep -o 'index-[A-Za-z0-9_-]*\.js' | head -1     # 期望 index-CXXgX-YX.js

# E. worker 健康（不是 Restarting）+ 编排 run 无 QUEUED 堆积
docker ps --format '{{.Names}}\t{{.Status}}' | grep worker
docker logs qa-agent-orchestration-worker --tail 20 2>&1 | grep -iE "ValueError|不在 BUILTIN 白名单"   # 无输出 = 正常
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -tAc "
  SELECT status, count(*) FROM agent_orchestration_run GROUP BY status;"'

# F. 双 200
curl -s http://localhost:8000/api/v1/health && curl -sI http://localhost:5173/ | head -1
```

### Phase 4-G 浏览器（硬刷新）

1. 七中心导航仍正常（`ENABLE_NAV_CENTERS=true` 保持）；点「应用中心」→ 固定落应用目录 `/applications`（#411），侧栏有固定入口「应用目录 / 采购协同」。
2. F05 样页抽查：`/data-domains`（标题「业务域管理」单一 h1 20px/600、单层 24 边距，无双留白）；`/agents`（页面无横向滚动，表格内可滚至末列）；`/kpi-catalog`（1440 页面无横滚）；`/home`（问候 h1 + 指标卡保留、无双留白）；`/data-quality`（同一文件承载 V43/V45/V46，三层 72→24）。
3. `/procurement/chase`（V07）：390×844 无页面横溢（`scrollWidth ≤ 390`），仅表内横滚至末列；桌面五档无回归。
4. 「系统参数」页（admin）：页头有「新增参数」按钮，新建模态 key 校验与 201 创建（可只验证到弹窗/校验，不实际写生产 key；或用一个临时 key 后删除——**不做**，除非授权）。
5. 控制台无新增 pageerror；既有 StrictMode 提示/404 探测噪声不变。

### Phase 4-I：本批**不做**的事（写进验收记录）

- ❌ **不改** `.env` / 不增开关（`ENABLE_NAV_CENTERS=true` 保持现状）
- ❌ **不动**数据库结构（0 迁移）与菜单/授权数据（F06 R1–R4 待业务裁定，未改 `menu_config.visible`）
- ❌ **不修**采购只读面 fail-closed 缺口（`BINDING_MISSING_*` 仍 422，见 §10）
- ❌ **不触发** `business_object` 发布写入
- ❌ 不做灰度、不发布、不代签 F08 GO

## §7 回滚（本批 0 迁移 ⇒ 回滚简单）

```bash
# ① 换回锚点镜像（无需 alembic downgrade：库结构仍是 0235）
docker tag qa-backend:pre-0102-navf01 qa-backend:offline
docker tag qa-system_frontend:pre-0102-navf01 qa-system_frontend
docker tag qa-backend:pre-0102-navf01 qa-system_agent-orchestration-worker   # 派生名回指，防悬空
# ② 重建三后端消费者 + 前端（顺序：backend → workers → frontend）
qa_compose up -d --no-build --no-deps --force-recreate backend
qa_compose up -d --no-build --no-deps --force-recreate agent-orchestration-worker document-worker
qa_compose up -d --no-build --no-deps --force-recreate frontend
# ③ 复核：三容器 Image ID 相同、health 200、前端 bundle 回到 index-BqiTDc6B.js
docker inspect qa-backend qa-agent-orchestration-worker qa-document-worker --format '{{.Name}} {{.Image}}'
docker exec qa-frontend sh -c "ls /usr/share/nginx/html/assets/ | grep -E '^index-'"
# ④ 数据回滚（仅当本批期间产生异常数据时）：psql -f /opt/qa-system/backups/pg_pre_0102-navf01_*.sql
```

## §8 本批明确没做的事

- ❌ 不动数据容器（postgres / neo4j / milvus / minio / mysql-demo / etcd）
- ❌ 不改 `.env`（`SECRET_KEY` / 口令类一律不碰；`ENABLE_NAV_CENTERS=true` 保持）
- ❌ 不跑任何迁移（0 条）
- ❌ 不现场 build（`--no-build` 全程）
- ❌ 不带任何未合 main 的改动（镜像 = `main@17854a48`）
- ❌ v1 禁 `--remove-orphans`
- ❌ 不修改生产权限 / 菜单可见性 / 授权数据
- ❌ 不代签 F06 业务裁定（R1–R4 待用户/业务确认）

## §9 与「放行」的区分

**发版 ≠ 放行**：

- 本方案只交付代码上生产；NAV 放行须按 F07 候选冻结 → B 同 SHA 复核 F01 → F08 开测裁决走完并由授权决策人确认 GO。
- F06 业务裁定 R1–R4（隐藏口径 / V09 反向可见 / DEF-01..04 修法 / OBS-05 API 边界）仍未签，不在本批内代签。
- 采购只读面在生产仍 fail-closed（422），功能启用需先补生产本体状态键/组织键（§10 #1）。

## §10 本批已知的技术债（登记，不在本批修）

| # | 内容 | 责任 |
|---|---|---|
| 1 | 生产本体缺状态属性（`DWD_PURCHASE_ORDER_DTL` 无 STATUS 候选）且收货绑定缺 `COM_CODE` ⇒ 待到货 422 `BINDING_MISSING_STATUS`/`BINDING_MISSING_ORG_KEY`（fail-closed），启动日志「采购本体绑定 seed 失败」 | 业务裁定 + 生产数据治理 |
| 2 | 生产 `business_object` publishStatus 仍「未知」（null 不回落） | 需发布动作授权 |
| 3 | A05 正式 G2 未通过（1.79%）缺陷已修未重跑 | 重锁候选后重跑 |
| 4 | 生产镜像与构建机 Image ID 不同（load 物化）⇒ 判据用 sha256 + 内容自证 | 已知行为 |
| 5 | F06 权限缺陷 DEF-01..04 / OBS-05 待业务裁定，本批未改权限代码 | D09 / 后续修复包 |
| 6 | 生产 SQL echo 日志刷屏（APP_ENV=production 下仍见 SQL 日志；根因待探针读数确认） | 观察项，本批不改 |
