# 生产发版 1128-numbering：催货单编号体系 + 缓存 Schema 进度弹窗 + 场景槽位防线

- **代码版本**：`main @ d89f058d`（含：催货单编号体系、催货单导出+菜单+跳转、缓存 Schema 进度弹窗、场景槽位范围防线、Milvus flush 配额 CI 修复、thdeploy 技能）
- **部署日期**：2026-11-28（开发机产出镜像与本文档，**宿主机逐条执行**）
- **本次动**：**backend + frontend + agent-orchestration-worker 三个容器**（worker 与 backend 同镜像）
- **迁移**：**`0173 → 0174`**（**生产已在 0173** —— 用户 2026-11-28 确认 1127-chase01 已发版；
  本批只加 `chase_no`/`request_no` 两列 + UNIQUE 索引）；**回滚边界 PRE_VER = `0173`**
  （回滚只 drop 两列与索引，**催货单数据不丢**）
- **硬约束（顺序反了 ⇒ 催货单模块整体 500）**：**迁移必须先于新镜像切上**。
  读路径（列表/详情/导出）的 ORM SELECT 直接依赖 `chase_no`/`request_no` 两列 ⇒
  列不存在时**整个催货单模块 500**，不只是创建 422。
  ⇒ 采用**显式预迁移**（`docker run --rm … alembic upgrade head`），迁移失败与镜像起不来两个失败面分开。

---

## 0. 一句话说清这次改了什么

| # | 内容 | 影响面 |
|---|---|---|
| 1 | **催货单编号体系**：单号 `年月日+4位日内流水`（业务日 UTC+8）、批次号 `P+年月日+时分秒+3位秒内流水`；列表/详情显示供应商 `名称（编码）`；导出抬头/文件名优先业务单号 | 后端 + 前端 + **迁移 0174** |
| 2 | **催货单导出**：单张下载 Excel（信息+明细两 Sheet）/ Word 催货函；防 Excel 公式注入；对外时间口径（北京时间 UTC+8 标注） | 后端 + 前端 |
| 3 | **导航菜单**：采购协同下新增「催货单」入口（`item.procurementChase`，启动链自动播种） | 后端 seed |
| 4 | **缓存 Schema 进度弹窗**：分批内省 + 异步 job + 轮询进度，正常进行中永不判超时 | 后端 + 前端 |
| 5 | **场景槽位范围防线**：`periodIndex` 填正数 ⇒ 422 明确报错（不再让 LLM 重规划后查了所有供应商） | 后端 + 前端 |
| 6 | 登录页页脚/品牌守卫清理、i18n 死键清理 | 前端 |

**验收标准**：
1. `alembic_version` = **0174**；`procurement_chase_draft` 有 `chase_no`/`request_no` 两列 + **UNIQUE** 索引 `ix_chase_draft_no`；
2. 催货单菜单出现在「采购协同」下；列表显示供应商「名称（编码）」；
3. 场景槽位防线：到货跟踪高级参数「周期期序」填 `1` ⇒ **直接 422**（消息含「周期期序」），**不产生编排 run**；
4. 导出：已有催货单 ⇒ xlsx/docx 下载成功、文件名含业务单号（存量单回落 UUID 前 8 位）。

---

## 1. 交付物（开发机产出，发版前自证）

| 文件 | 镜像（→ 生产引用名 §4） | Image ID | 大小 | sha256（tar.gz） |
|---|---|---|---|---|
| `/tmp/qa-backend-amd64-1128-numbering.tar.gz` | `qa-system-backend:amd64-1128-numbering` | `6c37beaa8ead` | 491M | `dd6f82a3d92eb239fd4059b8e8e44c132438a85fbaebb1eb8f18cfa8a2bd0bb7` |
| `/tmp/qa-frontend-amd64-1128-numbering.tar.gz` | `qa-system-frontend:amd64-1128-numbering` | `f349e0dc5f23` | 26M | `53355a7349ec5d0c19b84caf773487d1eba26dbb0575f215ac2e981b48329908` |

前端 bundle：`index-D1a-ESMp.js`；内容自证全部通过（§1）。

镜像内容自证（开发机已跑，生产 `docker run` 复核任选）：

```bash
docker run --rm --platform linux/amd64 --entrypoint sh qa-system-backend:amd64-1128-numbering -c '
  ls /app/alembic/versions | grep -E "^017" | tail -2          # 0173 + 0174 两个都在
  ls /app/app/services/procurement_chase_numbering.py           # 取号模块在
  ls /app/app/services/procurement_chase_export_service.py      # 导出服务在
  python -c "import app.main" && echo import-ok'
docker run --rm --platform linux/amd64 qa-system-frontend:amd64-1128-numbering sh -c '
  grep -c "正在统计表数量" /usr/share/nginx/html/assets/index-*.js   # ≥1
  grep -c "催货单" /usr/share/nginx/html/assets/index-*.js'          # ≥1
```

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

# 迁移基线（用户确认生产已在 0173；实测复核）
docker exec -i qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "select version_num from alembic_version"'

# 现役催货单数（导出验收的样本来源）
docker exec -i qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "select count(*) from procurement_chase_draft"'
```

**停下条件**：health 任一非 200；alembic 版本**不是 0173**（若为 0172 ⇒ 1127-chase01 未发版，停下对账；
若为 0174 ⇒ 本批已发过，勿重复执行）。

---

## 3. Phase 1 回滚锚点（三件齐备才动手）

```bash
# ① 镜像锚（引用名以现役容器实际 Image 为准 —— qa_compose config | grep 'image:'）
docker tag qa-backend:offline       qa-backend:pre-1128-numbering
docker tag qa-system_frontend       qa-system_frontend:pre-1128-numbering
docker images | grep pre-1128-numbering

# ② 数据锚（本批迁移只加列，回滚 drop 不丢催货单数据；照惯例仍全量备份）
docker exec qa-postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  > /opt/qa-system/backups/pg_pre_1128_numbering_$(date +%Y%m%d_%H%M).sql
ls -lh /opt/qa-system/backups/ | tail -2      # 0 字节 ⇒ 重跑

# ③ 迁移边界：PRE_VER = 0173（用户确认生产已在 0173）
echo "PRE_VER=0173"
```

## 4. Phase 2 传输 + 加载 + tag

```bash
sha256sum qa-backend-amd64-1128-numbering.tar.gz qa-frontend-amd64-1128-numbering.tar.gz
# 与 §1 开发机产出比对，不一致停下

docker load -i qa-backend-amd64-1128-numbering.tar.gz
docker load -i qa-frontend-amd64-1128-numbering.tar.gz
docker tag qa-system-backend:amd64-1128-numbering   qa-backend:offline
docker tag qa-system-frontend:amd64-1128-numbering  qa-system_frontend
docker images --format '{{.Repository}}:{{.Tag}} {{.ID}}' | grep -E 'qa-backend:offline|qa-system_frontend'
```

## 5. Phase 3 切换（⚠️ 显式预迁移先行，迁移失败与镜像失败分开）

```bash
# ① 显式预迁移（不依赖容器 CMD 的隐式迁移 ⇒ 失败原因清晰可见）
docker run --rm --network qa-system_default \
  -v /opt/qa-system/docker/.env:/app/.env:ro \
  qa-system-backend:amd64-1128-numbering \
  alembic upgrade head
# 预期输出：Running upgrade 0173 -> 0174
# 失败 ⇒ 停。**不要**切镜像 —— 旧镜像在旧 schema 上继续正常服务。

# ② 迁移版本复核
docker exec -i qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "select version_num from alembic_version"'        # 期望 0174

# ③ 切镜像（backend + worker 同镜像一并 recreate —— 铁律见 thdeploy）
# document-worker 带 profiles: [document] 门控（默认 up 不起）⇒ 必须显式 --profile document
# 并按名列出，否则它不在本次 recreate 名单里、仍跑旧镜像。
qa_compose --profile document up -d --no-build --no-deps --force-recreate \
  backend agent-orchestration-worker document-worker
docker logs -f qa-backend 2>&1 | grep -E "Application startup complete|ERROR" | head -5
# worker 不在 Restarting ⇒ warmUp 通过（BUILTIN 白名单含 0172 后新增的工具）

# ④ 前端
qa_compose up -d --no-build --no-deps --force-recreate frontend

# ⑤ 复核：backend 与各 worker 的 Image ID 必须相同
docker inspect qa-backend qa-agent-orchestration-worker qa-document-worker \
  --format '{{.Name}} {{.Image}}'

# ⑥ 槽位防线生效所需的 seed（**新镜像起来之后**跑 —— 新代码才消费 min/max）
qa_compose exec backend python -m scripts.seed_copilot_scenarios
# 预期 stdout 出现：
#   patched delivery_tracking: merged slot fields for ['anchorDay', 'monthsBack', 'periodIndex']
#   patched pending_delivery: merged slot fields for ['minOverdueDays', 'monthsBack']
# 重复执行幂等（第二次无 patched 输出）
```

> 菜单项 `item.procurementChase` 与抬头键 `chase.letter.company_name` 由启动链**自动播种**
> （`main.py` lifespan），无需手工跑 seed。

## 6. Phase 4 验收探针（⚠️ 生产业务 Oracle 不可达 ⇒ 按可达性分叉）

**生产 DMZ 到业务 Oracle `192.168.205.70:1521` 本就隔离**（长期既有）⇒
「真查业务库」的能力（创建催货单 / 缓存 Schema 内省）在生产**跑不通**，验收分两层：

### 6.1 不依赖业务库（必过）

```bash
docker logs qa-backend --tail 20 2>&1 | grep -E "Application startup complete|ERROR" | head -3
curl -s -o /dev/null -w "backend=%{http_code} " http://localhost:8000/api/v1/health
curl -s -o /dev/null -w "frontend=%{http_code}\n" http://localhost:5173/

# ⓪ DB 结构：两列 + UNIQUE 索引
docker exec -i qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "select indexdef from pg_indexes where indexname = '"'"'ix_chase_draft_no'"'"'"' | grep -o UNIQUE

# ① 场景槽位防线（不需要业务库）：periodIndex=1 ⇒ 422 且不产生编排 run
#    （登录 admin 后；响应 error 应含「周期期序 必须在 -12..0 之间」）

# ② 新字段已透出：GET /chase/drafts 的每项含 chaseNo / requestNo / supplierName
#    （存量单 chaseNo=null ⇒ 前端回落 UUID 前 8 位）

# ③ 槽位 seed 已补：copilot_scenario 的 delivery_tracking.periodIndex 有 minimum=-12/maximum=0
```

### 6.2 依赖业务库（**按连通性分叉**）

```bash
# 容器内 → THBI 连通性（0=可达 / 非 0=隔离）
docker exec qa-backend python -c "
import socket, time; t0=time.monotonic(); s=socket.socket(); s.settimeout(8)
try: s.connect(('192.168.205.70',1521)); print(f'THBI 可达 {time.monotonic()-t0:.2f}s')
except Exception as e: print(f'THBI 不可达: {e}')"
```

- **若日后网络打通**（或临时开只读策略）⇒ 补做：创建催货单 ⇒ 单号 `YYYYMMDD0001` 格式、
  列表供应商「名称（编码）」、导出文件名含业务单号、缓存 Schema 弹窗进度推进。
- **若仍隔离**（当前态）⇒ 6.1 全过即视为本批验收通过；
  「编号体系对真实数据生效」待网络打通后按 `Harness/changes/2026-11-27-chase-export/summary.md`
  §生产可用性一节补验（导出本身读已落库数据，不受影响）。

## 7. 回滚（写死在方案里）

```bash
# ① 用【新镜像】降库到 PRE_VER=0173（回滚边界在迁移之前 ⇒ 需先降库再换镜像）
docker run --rm --network qa-system_default \
  -v /opt/qa-system/docker/.env:/app/.env:ro \
  qa-system-backend:amd64-1128-numbering \
  alembic downgrade $PRE_VER
docker exec -i qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "select version_num from alembic_version"'                # = 0173

# ② 换回旧镜像（backend + worker 一并；document-worker 需 --profile document 才在名单内）
docker tag qa-backend:pre-1128-numbering qa-backend:offline
qa_compose --profile document up -d --no-build --no-deps --force-recreate \
  backend agent-orchestration-worker document-worker frontend
```

> downgrade 只 drop 本批加的两列与索引 ⇒ 催货单数据不丢。
> 前端可单独回滚（不动库）。

## 8. 本批明确没做的事

- ❌ 不动 postgres / neo4j / milvus / ollama / mysql-demo 容器与数据（mysql-demo Exit 1 为已知问题）；
- ❌ 不改生产 `.env` 的 `SECRET_KEY` / 口令类配置（仅允许追加 `ENABLE_*`，改后必须 force-recreate）；
- ❌ 不在生产跑 `seed_copilot_scenarios` **之外的** seed（菜单项与抬头键由启动链自动播种）；
- ❌ 不做「本体悬空引用清理」的 DB 订正（那是独立批次的纯数据操作，与本迁移无冲突，可并行执行）；
- ❌ 不在生产验收「缓存 Schema 内省」与「创建催货单」的真实数据路径（业务 Oracle 隔离，见 §6.2）。
