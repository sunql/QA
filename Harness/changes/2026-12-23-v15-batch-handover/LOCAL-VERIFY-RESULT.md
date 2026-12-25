# 本地发版验证结果（V1.5 / V1.5.1 全部 18 包）

- **日期**：2026-12-25　**main**：`85d85138`（18/18 包）+ `958d3513`（第 11 次基线重算）
- **决策**：**生产暂缓发版**，先本地验证（本环境为 arm64 Mac ⇒ 产出 **arm64 本地镜像**；生产用 amd64 镜像不受影响）

## 执行摘要

| 项 | 结果 | 判据 |
|---|---|---|
| **S0 备份** | ✅ `~/qa-local-backups/qa_metadata_20261225_1040.sql`（148,886,759 bytes） | 可回退 |
| **S1 重建镜像** | ✅ `qa-system-backend:latest`（2.03GB）、`qa-system-frontend:latest`（98.8MB）；`docker tag` ⇒ `qa-backend:offline` | document-worker 引用该 tag |
| **S2 三消费者同步切换** | ✅ `qa-backend` / `qa-agent-orchestration-worker` / `qa-document-worker` + **补切 `qa-frontend`**（⚠ 首轮遗漏 frontend ⇒ 已补） | 四个容器全部新镜像 |
| **S3 迁移** | ✅ `alembic current` = **0232 (head)**，`alembic heads` **单 head** | 无断链/无双头 |
| **S4 健康** | ✅ `GET /api/v1/health` = **200** | — |
| **S5 启动日志** | ✅ `Application startup complete`、**无** `Can't locate revision`；⚠ 唯一 ERROR = **采购本体绑定 seed 失败**（THBI 源表 `DWD_PURCHASE_ORDER_DTL` 缺 `LINE_STATUS` 等状态列 ⇒ **既有缺口**，非本次迁移引入；行为 **fail-closed**：待到货查询拒绝、不猜组织/关闭状态；`STATUS_PROPERTY_CANDIDATES` 为 ONT-06 设计既有逻辑） | 已判定非回归 |
| **S6 开关默认关** | ✅ **路由级开关**（`knowledge-drafts` / `ontology-modeling` / `ops-metrics`）⇒ **404** ⇒ 路由未注册 ⇒ 默认关生效；⚠ **服务级开关**（`governance/quality`、`chat-analysis`、`answer-samples`）返回 **403** ⇒ **鉴权先于端点闸门**（本机 `AUTH_MODE=real` 无凭据），**未能**据此区分「开关关⇒404」—— 需带 Bearer 才能验（本地 admin 口令已变更，**未硬猜口令**） | 部分验证，缺口已登记 |
| **S7 worker / 编排** | ✅ 两个 worker Up；`agent_orchestration_run` = **109 SUCCEEDED / 18 PAUSED**，**无 QUEUED 堆积** | 队列健康（worker 未落后） |
| **S8 前端** | ✅ `/`、`/ontology`、`/chat`、`/object-workbench`、`/quality` 全部 **200**（`/quality` 为本批 GOV-01 新增页） | — |
| **S9 数据未损** | ✅ `users` = **15**、`menu_config` = **83**（与升级前**完全一致** ⇒ 7 个建表类迁移未改存量行）；`ontology_class` = 249 | — |

## 结论

- **本地发版成功**：新镜像（backend/frontend）+ 三消费者同步切换 + 迁移 0225→**0232** 单 head + 启动无迁移错误 + 健康 200 + worker 队列健康 + 前端 5 页可达 + 存量数据未损。
- **既有缺口（非回归）**：采购本体绑定 seed 因 THBI 源表缺状态列失败 ⇒ 待到货/到货跟踪/基地过滤按 **fail-closed** 不可用（需补本体绑定，属运维/业务动作）。
- **未覆盖**：S6 中 3 个**服务级开关**的「关⇒404」需带凭据复核（本机 `AUTH_MODE=real`；admin 口令已变更，未尝试猜测）⇒ 已登记为后续项。

## 回退

```bash
# 镜像回退：换回旧 tag 后 recreate 四个容器
# 库回退：psql 恢复 ~/qa-local-backups/qa_metadata_20261225_1040.sql
# 或 alembic downgrade 0225（逐级；0226/0224 遇数据会响亮失败 ⇒ 先导出）
```
