# 发版摘要 · `0102-q4v1301`（第四批 V1.3）

- **日期**：2027-01-02　｜　**标识**：`0102-q4v1301`　｜　**源 commit**：`78d770e7`（main）
- **范围**：backend + frontend 双端　｜　**迁移**：`PRE_VER`（Phase 0 实测，预期 `0202`）→ **`0235`**，**33 条**（0203–0235），全部有 downgrade、链连续单 head、**纯 DDL 零回填**
- **方案**：[`runbook.md`](./runbook.md)（Phase 0–8 + Phase 4-I1/I2）
- **状态**：✅ **amd64 镜像已构建 + 内容自证通过**；⏳ 待生产 Phase 0 只读预检 → 锚点 → 传输 → 切换 → 验收

## 1　本批内容（一句话）

**第四批 V1.3 全部交付入 main**（相对上次生产发版 `1210-perm01` = `main@d5b63937` 共 388 个非合并提交）：

| 线 | 内容 |
|---|---|
| **C 线 UI 三轮** | C04 数据中心与应用中心（v34）→ C05 智能问答与企业知识（v35）→ C06 配置运维、安全与系统管理（v36）；D04 七中心全站回归（185 组合：通过 146 / 失败 1 / 待验 38） |
| **A 线评测** | 逐题签核 28 题（`sunql 孙启琳`）+ Q1–Q12 口径裁定 + 真值确认 + 正式分母 40→28（112 键）；A05 正式 112 键真跑（G2 不通过 1.79%，缺陷已修**未重跑**）；A04 500 题名册 + D-10 扩容（补 200 题 / 融合 60→100） |
| **D 线实测** | D05 L2 建模/规则/发布（13/14 通过）；D06 L1 双应用三端（20/23 通过，6 份独立回执）；D07 L3 反馈双向追踪（11/14 通过） |
| **缺陷修复** | 9 项实测缺陷（A05 六项 + D06 两项 + D05 一项）红→绿闭环 |

## 2　风险画像

| 维度 | 评估 |
|---|---|
| **行为变化** | ✅ **零** —— 新增功能面（决策表 RULE-01 / 本体建模候选 ONT-08 / 质量联查 GOV-01 / 反馈闭环 OPS-01 / 语义草稿 INT-02 / 服务健康 OPS-02 / AI 应用 P1-08 等）**各自开关默认关** ⇒ 部署后默认行为等价今天 |
| **数据迁移** | ✅ 低风险 —— 0203–0235 **33 条纯 DDL、零数据回填**、全部可逆（逐文件核对 DML=0；唯一含写的是 0207 的一行幂等 INSERT `ON CONFLICT DO NOTHING`，不在本批区间内） |
| **不可逆点** | ⚠️ 落在**新表/新列**上（downgrade 会删表删列）⇒ 回滚代价 = 数据丢失，故 Phase 1 的 pg_dump 是硬前置 |
| **消费者同步** | ⚠️ **三个**（backend / 编排 worker / document-worker）必须同批 recreate，否则旧代码 + 新库 ⇒ restart 循环 ⇒ 编排 run 永 QUEUED ⇒ 前端「超时」 |
| **回滚成本** | 低-中 —— 镜像锚 + pg_dump + PRE_VER 三件齐备；**更推荐**「关开关 + recreate」不动库（本批零行为变化 ⇒ 没必要回退 33 条迁移） |
| **环境要求** | 生产 CentOS7 amd64；本地 arm64 ⇒ **amd64 交叉构建**（`--build-arg RUNTIME_BASE=qa-system-backend-base:2026-11-amd64`，避开 1221 那次 buildx 变体报错） |

## 3　交付物（本机 amd64 构建 + 内容自证）

| 交付物 | Image ID | 大小 | sha256 |
|---|---|---|---|
| `qa-backend-0102-q4v1301.tar.gz` | `f2f9af1999cb` | 570,799,682 B | `703a393e85e8cce7a0c51da79e2d11fa698353f88c93fec13af98b81f9dcadbd` |
| `qa-frontend-0102-q4v1301.tar.gz` | `1297e6c6b16d` | 27,733,084 B | `b79b1891506bad75c1fba56df0a851be05180901512bab018624d31331b8c210` |

本机持久副本：`~/qa-release-artifacts/0102-q4v1301/`。

**内容自证**（构建机实测）：`x86_64` ✓ ｜ alembic 最高 `0235` ✓ ｜ `uv.lock` = `800dac33d90c5428…`（与仓库一致 ⇒ 依赖未变）✓ ｜ 9 项缺陷修复标记全在位 ✓ ｜ 题库 `approved` = 28 ✓ ｜ `roster-500.jsonl` 在位 ✓ ｜ 前端 bundle `index-BqiTDc6B.js`（≠ 现役）✓ ｜ API 基址空（同源）✓ ｜ 新文案 4 条在 bundle ✓。

## 4　本地部署验证（同批 amd64 前置：arm64 本地栈已切 `78d770e7` 并全绿）

| 项 | 结果 |
|---|---|
| 本地 arm64 镜像 | backend `634cf8ef343f`（2.03GB）/ frontend `46717c4ceff5`（99.5MB） |
| 切栈 | 4 容器 recreate（backend + 编排 worker + document-worker + frontend）；三容器 Image ID **完全一致** ✓ |
| 回滚锚点 | `qa-backend:pre-78d770e7` = `55ef8d764868`、`qa-system-frontend:pre-78d770e7` = `a8080daa39e4`（K 镜像） |
| 健康 | `/api/v1/health` = 200 `{"status":"ok"}` ✓；前端 `/` = 200 ✓；线上 bundle = `index-B6Hb5yHW.js` ✓ |
| 5433 | alembic 仍 `0235`；表数 **193**（不变）；关键表行数 `1,10,1,9,23,7,40` 与基线**逐项一致** ✓（零写入） |
| 新路由 | `/business-rules/approved`、`/chat-analysis/favorites`、`/ai-applications`、`/business-rules/{code}/diff` 全 **403**（已注册；diff 原为 500 ⇒ D-Q4D07-02 修复生效）✓ |
| worker | 无 restart 循环、无 BUILTIN 白名单 ValueError ✓；编排 run SUCCEEDED 111 / PAUSED 18，**无 QUEUED 堆积** ✓ |

## 5　生产执行顺序（详见 runbook）

1. Phase 0 生产只读预检（读 **PRE_VER** + 5433 行数基线）⇒ **PRE_VER 不在预期集合 ⇒ 停**
2. Phase 1 锚点（`qa-backend:pre-0102-q4v1301` / `qa-system_frontend:pre-0102-q4v1301` + pg_dump）⇒ 三件齐备才准进 Phase 2
3. Phase 2 传输到 **`/home/qa-system/docker-rpms/`** → 比 sha256 → `docker load` → **立即 tag 成引用名**
4. Phase 3 切换：backend（含 33 条迁移）→ 迁移版本复核 `0235` → **两个 worker 一并 recreate** → 三容器 Image ID 相同 → frontend
5. Phase 4 验收探针（含 Phase 4-I1 存量调度补 user_id、Phase 4-I2 明写「不做的事」）

## 6　已知技术债（登记，不在本批修）

1. 生产本体缺 `UNIT`/组织/状态属性 ⇒ 采购只读面 422（C1/C2 裁决 + 生产数据治理）
2. 生产 `business_object` 10 个对象的 `publishStatus` 全「未知」（null 不回落）⇒ 需发布动作授权
3. A05 正式 G2 未通过（1.79%）—— 缺陷已修但**未重跑**（需重锁候选 + D05/D08 窗口）
4. 生产镜像与本机 Image ID 不同（load 物化）⇒ 判据只能用 sha256 + 内容自证
