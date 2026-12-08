# 发版方案 1208-docpipe01 —— 文档管线全量 + 批 6 首页 + ZJTH 修复

- **日期**：2026-12-08
- **作者**：Claude
- **Phase**：文档管线切流（批 0–5d + 批 6 + #188/#189）
- **状态**：in-review（方案与镜像就绪；⚠️ 生产基线实测 0198 ⇒ 1207 已部分执行，Phase 0 对账段决定各节动作）
- **关联变更**：[2026-12-07-release-1207-docpipe01](../2026-12-07-release-1207-docpipe01/summary.md)（predecessor，**未执行**，被本版取代）
- **迁移版本**：**0199 一条（纯增量）**；⚠️ 基线修正：生产实测已 0198 ⇒ **1207 迁移段已执行** ⇒ 本次 = 补发 0199 + 换新镜像（含 #172/#188/#189/批6 UX）；回滚边界 PRE_VER=0198
- **MEMORY**：[qa-system-document-pipeline-batch0](../../../.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-document-pipeline-batch0.md) 等 `qa-system-document-*` / `qa-system-batch*` / `qa-system-zjth-account-lock-external`

## 与 1207 的差异（为什么重出方案）

1207 runbook 编写于 2026-12-07（代码基线 `15376bab`），**生产预检做过（PRE_VER=0174）但未执行发版**。
此后 main 推进了 48 个 commit，其中三项影响发版物：

| 变更 | 对方案的影响 |
|---|---|
| **批 6 默认首页**（+迁移 **0199**：`user_menu_favorite` 表 + `data_source.visible_roles` 可空列，纯增量无回填） | 迁移窗口 0174→0198 扩为 **0174→0199（25 条）**；预迁移 `Running upgrade` 计数 24→25；回滚代价声明加两行；验收探针加首页 |
| **#188 ZJTH 事故修复**（`backend/app/tests/` 在镜像内 ⇒ 字节必变） | backend/frontend 镜像**必须重建**（1207 的三个 tag 内容已过期）；新增「发版窗口内禁跑 seed 脚本」警告 |
| **#189 前端既有红** | frontend 镜像重建；bundle 断言更新（首页/收藏文案） |

按 thdeploy「升级而非另起炉灶」：结构与 1207 逐节对齐，脚本仅换标识（已做逐字节等价性核对）。

## 交付物

- `qa-system-backend:amd64-1208-docpipe01`（构建源 = 干净 worktree @ `d29935bc`，`--skip-base` 复用基础层）
- `qa-system-frontend:amd64-1208-docpipe01`（npmmirror + `VITE_API_BASE_URL=` 空）
- `qa-parse-engine:amd64-1208-docpipe01`（复用现役 `bace67904733`，`docker/parse_engine` 零变更，仅 `docker tag` + save）

构建与自检记录见 runbook §1（Image ID / sha256 / bundle 名构建完成后回填）。

## 验收标准（同 runbook §0）

1. `alembic_version` = **0199**，新表六张以上可见；
2. docx 异步全链路 + `/preview#blk` 高亮；
3. ops-dashboard 看板有数据；**首页 `/home` 默认落地 + 7 块 + 收藏**；
4. 三 worker 容器健康、镜像一致；
5. v1 检索逐字节不回归。

## 明确没做

- 不切 v2、不下线 v1（Phase 5/6 门控另日）；存量批量补解析另日；发版窗口内禁跑 seed 脚本（ZJTH 警告入 runbook §0）。
