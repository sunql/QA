# 发版摘要 · `1221-v14b47`

- **日期**：2026-12-21　｜　**标识**：`1221-v14b47`　｜　**源 commit**：`28277190`（main）
- **范围**：backend + frontend 双端　｜　**迁移**：`0217` → `0225`（9 条，纯 DDL 零回填，全部可逆）
- **方案**：[`runbook.md`](./runbook.md)（Phase 0–8 + 本地部署段 L1–L6）
- **状态**：⏳ **本地 amd64 构建中** → 本地部署验证 → 本地通过后进生产 Phase 0

## 1. 本批内容（一句话）

V1.4 第四至第七批（10 个任务包 + 4 条补做线，PR #261–#275）全部交付入 main。**全部 5 个新功能开关默认关闭 ⇒ 部署后默认行为等价今天**。

## 2. 风险画像

| 维度 | 评估 |
|---|---|
| **行为变化** | ✅ **零** —— 5 个新开关默认 false ⇒ 新路由 404、既有路由不变 |
| **数据迁移** | ✅ 低风险 —— 9 条迁移**纯 DDL、零数据回填**（逐文件核对 DML=0） |
| **不可逆点** | ⚠️ **仅 0225**：downgrade 删 `valid_from`/`valid_to` ⇒ 已写入的窗口值会丢 ⇒ 必须做 pg_dump 锚点 |
| **消费者同步** | ⚠️ **三个**（backend / 编排 worker / document-worker）必须同批 recreate，否则旧代码 + 新库 ⇒ restart 循环 ⇒ 编排 run 永 QUEUED ⇒ 前端「超时」 |
| **回滚成本** | 低 —— 镜像锚 + pg_dump + PRE_VER 三件齐备即可；前端可单独回滚 |
| **环境要求** | 生产 CentOS7 amd64；本地 arm64 ⇒ **amd64 交叉构建**（qemu 模拟已验证可用，本地跑的就是生产那份产物） |

## 3. 与「放行」的区分

**发版 ≠ 放行**：
- 本方案只交付「代码上生产」（新功能面全部关闭）；
- 功能开闸是**独立的第二次动作**，须先过 `Harness/changes/2026-12-21-v14-batch47-handover/blockers.md` 的 12 条裁决；
- 其中 **C1/C2**（生产本体补 `UNIT` / 组织 / 状态属性）不补则采购只读面在生产 422（fail-closed，符合口径但功能不可用）。

## 4. 执行顺序

1. ⏳ amd64 构建（backend + frontend）→ 内容自证 → 填 §1 交付物
2. ⏳ 本地 tag 四引用名 → recreate 四服务 → 迁移 0216→0225 → 本地冒烟
3. ⏳ 本地通过 ⇒ 生产 Phase 0 只读预检（读 PRE_VER）→ Phase 1 锚点 → Phase 2 传输 → Phase 3 切换 → Phase 4 验收
4. ⏳ 生产验收后更新 §1/Phase 0 实测值并归档

## 5. 已知待补

- `PRE_VER`：Phase 0 步骤 ⑦ 读生产现役版本
- `BACKEND_SHA256` / `FRONTEND_SHA256` / 大小：构建完成后
- 生产 bundle 现有文件名：Phase 0 步骤 ⑥

---

## 6. 本地部署验证结果（2026-12-21 12:42 · ✅ 通过）

| 步骤 | 结果 |
|---|---|
| **构建（amd64，与生产同一份产物）** | backend 526MB ✅ / frontend 27.6MB ✅；⚠️ backend 必须 `--build-arg RUNTIME_BASE=qa-system-backend-base:2026-11-amd64`（默认取到 arm64 base ⇒ buildx 找 amd64 变体报错） |
| **内容自证** | backend：`uname -m`=x86_64 ✅、迁移 0217–0225 九件齐全 ✅、5 个新开关 ✅、4 个新模块 ✅、`alembic heads`=**0225 (head)** ✅<br>frontend：`uname -m`=x86_64 ✅、bundle `index-wJ9HZYSN.js` 含「实例与知识」✅ |
| **备份** | 本地 dev 库 0216 状态 → `/tmp/v14b47/local_pg_pre_1221-v14b47.sql`（139,597,355 字节，exit 0） |
| **tag 四引用名** | `qa-system-backend` / `qa-system-agent-orchestration-worker` / `qa-backend:offline` 三者 Image ID **完全相同**（`sha256:b966580f0690…`）✅；frontend ✅ |
| **切换** | `docker compose up -d --no-build --no-deps --force-recreate backend agent-orchestration-worker document-worker frontend` ⇒ 四容器全 Up ✅（qemu 模拟，有平台不匹配告警但功能正常） |
| **迁移 0216→0225** | **9 条一次全部成功**（日志逐条可见 `Running upgrade 0216->0217 … 0224->0225`）✅；`alembic current`=**0225 (head)** ✅ |
| **新表** | `ont05_*` + `ai_application*` 共 **18 张** ✅ |
| **`document_entity_relation`** | `valid_from` / `valid_to` 两列在位 ✅ |
| **探针** | `/api/v1/health` **200** ✅（⚠️ 真实路径是 `/api/v1/health`，**不是** `/health` —— runbook 已纠正）<br>4 个新路由 **404**（开关默认关 ⇒ 未注册）✅<br>既有路由 `/api/v1/ontology/relations` `/api/v1/documents` **403**（鉴权生效）✅<br>`POST /api/v1/open/apps/x/query` **403**（委托 fail-closed）✅ |
| **worker** | 三消费者 Image ID 相同 ✅；编排 run **无 QUEUED 堆积**（18 PAUSED / 109 SUCCEEDED）✅；worker 日志无 restart 循环 / `ValueError` ✅ |

⇒ **本地通过** ⇒ 可进生产 Phase 0（只读预检）。
