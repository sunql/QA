# 发版摘要 · `0102-navf01`（NAV-F 收尾批次）

- **日期**：2027-01-02　｜　**标识**：`0102-navf01`　｜　**源 commit**：`17854a48`（main）
- **范围**：backend + frontend 双端　｜　**迁移**：**0 条**（`0235` → `0235`；`alembic heads` = `0235`）　｜　**依赖**：无变化（`uv.lock` sha256 = `800dac33d90c5428…`；`package-lock.json` 未改）
- **方案**：[`runbook.md`](./runbook.md)（Phase 0–8）
- **状态**：✅ amd64 镜像已构建 + 内容自证通过 + tar.gz sha256 已落盘；⏳ 待生产 Phase 0 预检 → 锚点 → 传输 → 切换 → 验收

## 1　本批内容（相对生产现役 `0102-q4v1301` = `main@78d770e7`）

| PR / 合并 | 内容 |
|---|---|
| `#404` | merge-gate：main 直推不套 PR 新鲜度 + 安全评审补强（CI 工具/单测/workflow） |
| `#405` | 类召回：向量作用域排除 ODS 业务表（显式点名保留）+ 锚定未命中留痕 |
| `#406` | 系统参数页支持新增参数（`POST /api/v1/admin/system-config` admin-only 201/409 + 前端「新增参数」） |
| `#411`（他线） | 应用中心固定落应用目录 + 侧栏固定入口（应用目录 / 采购协同） |
| `#413`（原 #407/#409/#412 合并批） | **F05 标题边距与模板整改**（31 路由：唯一 h1 20px/600、effectiveInset=24、6 原横滚页改仅表内 `scroll.x`、+3 i18n key）+ 全部 NAV-F 证据（F01/F03/F04 审计/F05/F06） |
| `#408` | NAV-F04 48 页历史布局复核证据 |
| `#410` | **V07 催货管理 390px 横向溢出修复** + 五档回归 |

**行为变化**：页面模板/标题/边距/局部滚动（F05）、催货移动端（F02）、应用中心入口（#411）、系统参数新增 API（#406）、问答召回（#405）。**不改 `.env`**（生产 `ENABLE_NAV_CENTERS=true` 保持）、**不改权限/菜单数据**。

## 2　交付物（本机 amd64 构建 + 内容自证）

| 交付物 | Image ID | 大小 | sha256 |
|---|---|---|---|
| `qa-backend-0102-navf01.tar.gz` | `925d869fad9d` | 570,808,275 B（544M） | `8f6fc3290c5c293019dc8143bd5cfe78bbf581c7031275abd56af95b54e4f0bd` |
| `qa-frontend-0102-navf01.tar.gz` | `c78c2f8aae24` | 27,734,197 B（26M） | `16fa3e0ce98adc426ca28defbc83af054c8688608f268c60729c8915112f1706` |

本机持久副本：`~/qa-release-artifacts/0102-navf01/`。

**内容自证**（构建机实测）：`x86_64` ✓ ｜ alembic 最高 `0235` ✓ ｜ `uv.lock` sha256 = 仓库一致 ✓ ｜ `chat_recall` ODS 作用域/锚定留痕标记 8 处 ✓ ｜ `createSystemConfig` 1 处 ✓ ｜ `ci_head` main_push 判定 5 处 ✓ ｜ 前端 bundle `index-CXXgX-YX.js` / `index-DTTlEeDi.css`（≠ 现役 `index-BqiTDc6B.js`）✓ ｜ API 基址空（同源，`localhost:5173` 命中 0）✓ ｜ 新文案 `业务域管理`×2 / `新增参数`×2 / `应用目录`×5 / `报告对比`×1 ✓。

## 3　本地部署验证（arm64，同源 `17854a48`）

| 项 | 结果 |
|---|---|
| 本地镜像 | backend `qa-system-backend:17854a48`（`045fd8d36c94`）/ frontend `qa-system-frontend:17854a48`（`bcd9cbed546a`，bundle `index-BZo-dRDY.js`） |
| 切换 | 4 容器 recreate（backend + 编排 worker + document-worker + frontend）；三后端容器 Image ID 一致 ✓ |
| 健康 | `/api/v1/health` 200 `{"status":"ok"}`；前端 `/` 200；线上 bundle `index-BZo-dRDY.js` ✓ |
| 5433 | alembic 仍 `0235`（无迁移）✓ |
| 日志 | 仅既有启动 ERROR（采购本体绑定 seed / RAG v2 维度）；worker 无 restart 循环 ✓ |

## 4　关键前置与风险

- **PRE_VER 必须是 `0235`**（Phase 0 只读核对）；不是 `0235` ⇒ 停。
- **本批 0 迁移** ⇒ 回滚只换镜像即可（见 runbook §7），无需 `alembic downgrade`。
- **三后端消费者**（`qa-backend` / `qa-agent-orchestration-worker` / `qa-document-worker`）必须同步 recreate；load 后必须 tag 引用名（`qa-backend:offline` / `qa-system_frontend`）。
- **已知未修**：生产待到货 422（`BINDING_MISSING_STATUS`/`BINDING_MISSING_ORG_KEY`，fail-closed）；启动日志「采购本体绑定 seed 失败」仍会有；`business_object` publishStatus 未知；A05 G2 未重跑；F06 DEF-01..04/OBS-05 待业务裁定；SQL echo 观察项。

## 5　与放行的关系

**发版 ≠ 放行**：本批只交付代码上生产；NAV 放行须走完 **F07 候选冻结 → B 同 SHA 复核 F01 → F08 开测裁决**并由授权决策人确认 GO（F06 R1–R4 业务裁定仍待签）。
