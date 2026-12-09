# 变更：2026-12-09-release-1209-onto01

- **发版标识**：`1209-onto01`
- **日期**：2026-12-09
- **代码版本**：`main @ 22fb73e3`
- **迁移**：`0199 → 0200`（1 条，纯新增表，零回填，downgrade = drop 表）
- **回滚边界 PRE_VER**：`0199`
- **范围**：backend + agent-orchestration-worker + document-worker + frontend
- **方案 SSOT**：[runbook.md](./runbook.md)
- **被发版的特性变更**：[2026-12-08-ontology-driven-knowledge-nl2sql](../2026-12-08-ontology-driven-knowledge-nl2sql/summary.md)
- **被发版的验证手册**：[2026-12-08-ontology-driven-knowledge-nl2sql/verification.md](../2026-12-08-ontology-driven-knowledge-nl2sql/verification.md)

---

## 1. 一句话

把「文档中心里的制度/合同知识」接进 NL2SQL 链路：文档发布后自动识别它讲哪些本体对象 → 问答召回本体对象时按对象定位文档 → 文档口径进入 SQL 生成阶段 → 结果结合文档给出分析。

**本批两个注入开关默认关** ⇒ 发版后问答行为不变；功能按开关灰度逐步打开。

---

## 2. 交付物

| 文件 | 生产落地路径 | 镜像 | Image ID | 大小 | sha256 |
|---|---|---|---|---|---|
| `qa-backend-amd64-1209-onto01.tar.gz` | **`/home/qa-system/docker-rpms/`** | `qa-system-backend:amd64-1209-onto01` | `638ee2165050` | 486M | `0c7b18339fca8c207e3572d44467762c30f55c8808012cb6452a9b7ea1fdb935` |
| `qa-frontend-amd64-1209-onto01.tar.gz` | **`/home/qa-system/docker-rpms/`** | `qa-system-frontend:amd64-1209-onto01` | `db3a6737f13f` | 26M | `c14df343561a74145fe1b5ef50dbc2b5be2c3fd73578952b3a56b1235705b2f3` |

> **生产传输落地目录**：`/home/qa-system/docker-rpms/`（2026-12-09 用户指定，已写入 thdeploy 技能的固定值表）。
> 与其它路径区分：compose / `.env` / certs 在 `/opt/qa-system/docker/`；PG 备份在 `/opt/qa-system/backups/`。

前端 bundle：`index-D9qgiQmX.js`（`document-relations-review` ×2 / `文档关联复核` ×1 / `运行看板` ×1）。

---

## 3. 改了什么（5 项）

| # | 内容 | 影响面 |
|---|---|---|
| 1 | G1 文档↔本体自动关联 + 待复核队列 + admin 复核页 | 后端 + 迁移 0200 + 前端新页面 |
| 2 | G2 按本体对象定位文档（entityKeys 过滤） | 后端（开关关时不生效） |
| 3 | G3 文档依据进 SQL 生成阶段（三条问答路径透传） | 后端（`CHAT_DOC_CONTEXT_SQL`） |
| 4 | G4 本体口径进 prompt（类 description + 指标三字段） | 后端（**无开关**） |
| 5 | 复核页「对象」列被压成竖排单字符（列宽 + 横向滚动） | 前端 |

---

## 4. 三个开关（发版时状态）

| 开关 | 来源 | 发版时状态 | 灰度建议 |
|---|---|---|---|
| `CHAT_DOC_CONTEXT` | 环境变量 | **关**（默认） | 灰度第 1 步：只开答案阶段 |
| `CHAT_DOC_CONTEXT_SQL` | 环境变量 | **关**（默认） | 灰度第 2 步：再开 SQL 阶段 |
| `DOCUMENT_RELATION_EXTRACT_ENABLED` | `system_config` 表 | **开**（行缺失 ⇒ fail-open） | 抽取要花 LLM token；发版后新发布文档会自动抽取 |

⚠️ 第三个开关只有**字面量 `"false"`** 才关（`"0"`/`"off"` 被当作开启）；改 DB 即生效，**无需重启**。前两个读 `os.environ` ⇒ 改完**必须 recreate 容器**。

---

## 5. 发版期发现并修掉的问题

### 5.1 `.dockerignore` 漏排 `backend/node_modules` ⇒ 镜像凭空多 343M

- **现象**：首轮 amd64 后端镜像 **2144M**，比 1208 的 1727M 还大 417M，而本批只加了 47 个文件（+3842 行）。
- **根因**：`.dockerignore` 只排了 `frontend/node_modules/`，**漏了 `backend/node_modules/`**（`backend/package.json` 有 `@deepseek-ai/dsh` 依赖 ⇒ 8 月遗留的 343M 未跟踪目录）。`Dockerfile.backend` 的 `COPY backend/ ./` 把它烤进镜像。
- **为什么之前没暴露**：历史发版都在**干净 worktree** 构建（那里没有未跟踪目录）；本次在**主仓工作区**构建就中招。
- **修复**：`.dockerignore` 增 `backend/node_modules/` + `node_modules/` ⇒ 重建后 **488M**（`/app` 480M）。
- **判别法（下次沿用）**：构建后比 `docker image inspect <img> --format '{{.Size}}'`，体积增量与代码量不相称 ⇒ 查镜像内 `/app` 顶层目录。

### 5.2 buildx 拉基础镜像元数据卡死（Docker Hub 黑洞复发）

`./scripts/build_backend_images.sh --platform linux/amd64 --skip-base` 卡在 `load metadata for docker.io/library/qa-system-backend-base:2026-11-amd64`。走 runbook §本地 registry 手法绕过（`registry:2` + `sed '1d'` 去 syntax 行 + `--build-arg RUNTIME_BASE=localhost:5001/...`）。

---

## 6. 生产注意事项

- **不改 `.env`** ⇒ 两个注入开关保持默认关 ⇒ 问答行为与发版前一致；
- **G4 无开关** ⇒ 生产本体有数据时 schema/契约块会变，**不能宣称「prompt 逐字不变」**；
- **存量文档不会被自动抽取**（抽取只在文档**真正发布**那一刻触发）⇒ 发版本身不产生 LLM 成本；
- 建议**手动跑 1 篇**验证抽取链路（实测单篇 17865 prompt tokens，cost_source=measured），存量批量抽取另作门控；
- **worker 同步铁律**：backend + `agent-orchestration-worker` + `document-worker` 三个同镜像，必须一并 recreate，否则编排类功能报「假超时」。

---

## 7. 回滚

`alembic downgrade 0199`（drop `document_entity_relation_candidate` 表）+ 换回 `pre-1209-onto01` 锚 tag。
代价 = 丢失待复核候选行（可重跑抽取再生）；生效关联表、文档、本体、检索全不动。

详见 [runbook.md §7](./runbook.md)。

---

## 8. 关联

- 特性变更：[2026-12-08-ontology-driven-knowledge-nl2sql](../2026-12-08-ontology-driven-knowledge-nl2sql/summary.md)
- 验证手册（含本地实测记录）：[verification.md](../2026-12-08-ontology-driven-knowledge-nl2sql/verification.md)
- 上一版：[2026-12-08-release-1208-docpipe01](../2026-12-08-release-1208-docpipe01/runbook.md)
- 运维手册：`Harness/wiki/operations-runbook.md`「文档知识增强 NL2SQL」节
