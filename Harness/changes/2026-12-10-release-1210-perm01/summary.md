# 发版 summary — 1210-perm01（数据表权限）

- **镜像**：`main@d5b63937` 构建，`qa-system-backend:amd64-1210-perm01` +
  `qa-system-frontend:amd64-1210-perm01`（linux/amd64）
- **迁移**：0201（授权表 + per-源 ACL 开关，纯新增可逆）→ 0202（调度执行身份列 + 回填）
- **特性内容**：见 `Harness/changes/2026-12-09-data-table-permission/summary.md`（SSOT）
- **runbook**：`runbook.md`（同目录）；本文件只记发版级差异与执行记录

## 与历史批次的关系

- 若生产现役 = 0199（1208-docpipe01）：本批连发 0200（本体知识增强 NL2SQL，开关默认关）
  + 0201 + 0202。0200 的验证手册见
  `Harness/changes/2026-12-08-ontology-driven-knowledge-nl2sql/verification.md`。
- 若生产现役 = 0200（1209-onto01 已发）：只发 0201 + 0202。
- Phase 0 读 `alembic current` 后在此回填实测值：**PRE_VER = ___**

## 本批发版专属注意事项

1. **⚠️ 部署后必做（I1）**：存量 `agent_schedule.user_id` 补执行身份——迁移内回填在生产
   匹配 0 行（owner=组织 code）⇒ 定时任务停跑直到人工补齐。步骤在 runbook §Phase 4-I1。
2. **worker 同步铁律**：backend 换镜像必须 `--force-recreate agent-orchestration-worker`，
   且两个容器 Image ID 必须相同（否则 restart 循环 ⇒ 编排 run 永 QUEUED ⇒ 前端假超时）。
3. **上线零行为变化**：ACL 开关是 per-数据源列（默认 false），无 `ENABLE_*` 环境开关，
   `.env` 不动。灰度四步见 `Harness/changes/2026-12-09-data-table-permission/deploy-prod.md`。
4. **前端可见变化**：数据源页行下拉多「表权限」项；采购三页在 ACL 开启且未授权时隐藏入口
   （开关未开的数据源一切如常）。
5. **回滚**：第一线 = 关开关（`PATCH table-acl {enabled:false}`，立即生效无需发版）；
   整体回滚 = 用新镜像 `alembic downgrade <PRE_VER>` 再换回 `pre-1210-perm01` 锚点镜像
   （⚠️ PRE_VER=0199 会连带回退 0200）。

## 执行记录（2026-12-10 发版完成）

| Phase | 结果 |
|---|---|
| 0 预检 | PRE_VER 实测 = **0200**（1209-onto01 已在生产）⇒ 本批只发 0201+0202 |
| 1 锚点 | `qa-backend:pre-1210-perm01`（4d2f113b39eb）/ `qa-system_frontend:pre-1210-perm01`（83abed0649c2）+ pg_dump |
| 2 传输 | ⚠️ 两次踩坑（均已修复并入档）：① `docker load` 后漏 tag 引用名 ⇒ recreate 仍跑旧镜像（backend 先发现：alembic 0200 (head)；frontend 后发现：bundle grep featureAccess=0）；补 tag 后解决 ② 生产 load 后 Image ID 与开发机不一致（07f05e4048f0→c301f5194931）＝ buildx manifest-list 物化行为，内容自证通过 ⇒ 判据改 sha256+内容自证（runbook/thdeploy 技能已更正） |
| 3 切换 | backend + 编排 worker + **document-worker** 三消费者全部 recreate（document-worker 也是 `qa-backend:offline` 消费者，本次实测确认并写入 thdeploy 技能）；alembic = **0202 (head)** |
| 4 探针 | health 200；新路由已注册+鉴权生效；前端 bundle 含 featureAccess；tag 修复后 bundle grep ≥1 |
| 4-I1 调度补救 | ✅ **2026-12-10 用户实测：0 行**（`agent_schedule` 无 `user_id IS NULL AND is_active` 的启用行）⇒ 无需补救。将来新建调度默认落创建者，此步骤对新调度不适用 |

发版后 main 位置：`d5b63937`（镜像构建点）+ 文档提交至 `a5fbce03`。

## 追加修复包 — 1210-perm01b（前端单发）

- 内容：历史会话侧栏**首访默认展开**（`51e80930`，三态读取区分「未设置」与「显式收起」；
  用户上次手动收起的保持收起）。`d5b63937..51e80930` 仅此一提交，纯前端修复。
- 镜像：`qa-system-frontend:amd64-1210-perm01b` → tar `qa-frontend-1210-perm01b.tar.gz`（26M）
  （本机 `~/qa-release-artifacts/1210-perm01/`）；bundle = **`index-DqDoSNGU.js`**；
  sha256 = `fd212c75d3d5dc8167da923f5758cd83324a79ef198308061fef12104c765cb9`。
  生产验收：bundle 文件名变为 `index-DqDoSNGU.js`（≠ 上一版 `index-BZsC761Y.js`）即新包生效。
  ✅ **已于 2026-12-10 部署完成**（用户确认）。生产前端现役 = `51e80930`。
- 生产三步（都是本次踩过的）：sha256 比对 → `docker load` → **`docker tag … qa-system_frontend`（勿漏）**
  → `qa_compose up -d --no-build --no-deps --force-recreate frontend` → bundle 文件名复验。
