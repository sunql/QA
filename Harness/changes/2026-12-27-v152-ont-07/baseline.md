# V1.5.2 C2 · ONT-07 画布关系保存与多视图可用性 —— baseline

- **包**：C2 · ONT-07（V1.5.2 · C 知识与本体 · 第 2 批 · P0）
- **日期**：2026-12-27
- **worktree / 分支**：`.worktrees/v152-c2` / `feat/v152-c2`
- **实际基线 HEAD**：`a625768c4a7218edf1218608d3e6e5e6c5c1f316`（= 派单时 `origin/main`；**未 rebase / 未 merge / 未 checkout main**）
- **迁移头**：`0233`（C1 INT-02 已合入；**本包零迁移**、未改已执行迁移）
- **任务书**：`docs/1220/QA_Harness_V1.5.2_18/C_知识与本体/C2_ONT-07_画布关系保存与多视图可用性.md`
- **同主题旧归档**：`Harness/changes/2026-12-23-v15-ont07/`（V1.5.1 首版；本文为 V1.5.2 增量归档）
- **状态**：实现 + 本地提交；**未 push / 未开 PR / 未合并 / 未部署**；未放行生产；未代签 G1～G5

## 1. 环境（严格隔离）

| 项 | 值 |
|---|---|
| PG 测试库 | `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c2`（专用空库；**绝不碰 5433 的 `qa_metadata` 生产库**） |
| Neo4j | `bolt://localhost:7688`（测试实例） |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v152_c2`（本包用例不使用真实 Milvus） |
| pytest 互斥 | 同机同一时刻只跑一个 pytest；经 `/tmp/qa_pytest_lock.py` 串行 |
| 前端 | `frontend/node_modules` 符号链接；`tsc -b` / `vite build` / `vitest` / `vitest --coverage` |
| 真实浏览器 | Playwright Chromium（headless）驱动 Vite dev（`--port 5273 --strictPort`，避开容器占用的 5173）；画布 API 在**浏览器层 mock**，不连后端 / DB |
| 业务源 / 生产 | **未连接**；未部署、未放行 |

## 2. 基线依赖与复用（不重写已有功能）

| 上游 / 既有 | 事实 | 本包处置 |
|---|---|---|
| C1 INT-02（已合入 `a7791984`，迁移 0233） | `Harness/changes/2026-12-27-v152-int-02/draft-contract.json`（协议 `v152-int02/1.0`）：`SEMANTIC_RELATION` 草稿类型 `CREATE/UPDATE/DELETE`、`POST /api/v1/knowledge-drafts/preflight`、`GET /{draftKey}`、`POST /{draftKey}/revoke` 等；`DRAFT_NOT_APPROVED` 等拒绝码 | **复用**：画布 `CREATE_RELATION` / `DELETE_RELATION` 转成 `SEMANTIC_RELATION` 草稿项，经 `draftChangeService.openDraft` 单一写入口落库；**不新造类型 / 不直写生效表** |
| #307（已合入 `cee36030`） | 画布节点详情关联知识改读 `DocumentCatalog.document_name` | **复核通过**：既有用例 `test_canvas_node_detail_with_knowledge_rows_does_not_500` 继续覆盖（200 + `title` 契约） |
| #286 / 既有本体写面收口 | ontology joins/relations 写面 admin-only | **沿用**：画布写面 `POST /ontology/canvas/drafts` 仍 `requireAdmin`；读面 / 校验（零写入）保持登录可用 |
| 01-07 首版（`#298` / `fc207ac3`） | 统一对象键 `ontology_object_key`、四视图读模型、写前校验与 ONT-09 共用校验器、分组复用卡片服务 | **复用**，增量补缺 |
| 前端 e2e 设施 | `mockApi` 浏览器层 mock + Playwright Chromium 已安装 | **复用**（新增 `e2e/ont07_canvas.spec.ts`，自带画布 / 草稿 / 鉴权路由） |

## 3. T01 差异表（对照任务书 §4，逐行标注）

| 编号 | 任务书处置 | 基线状态（2026-12-27） | 缺口 / 本包动作 | 来源 / 责任人 |
|---|---|---|---|---|
| C01 | 联 | **已满足**：按类型 / 责任部门 / 责任人分组，缺项「待维护」判定复用 `ontology_class_grouping_service`（含未知部门 / 责任人按缺失） | 缺**未知部门 / 责任人**与同名异码的显式回归证据 ⇒ 补测（`test_v152_ont_07_canvas.py`） | 本包 |
| C02 | 联 | **已满足**：筛选为受控状态；业务对象按 P0-01 目录范围收窄，受限对象连边消失 | 复用既有证据；回归时保留 | 本包（回归） |
| C03 | 改 | **缺能力**：语义关系连线在首版 `planDraft` 返回 409 `ONT07_EDIT_NOT_DRAFTABLE`（等 INT-02 草稿类型） | C1 已合入 ⇒ 放开并接 `SEMANTIC_RELATION / CREATE`；补两条业务路径（供应商→订单 / 供应商→合同）语义关系草稿往返测试 | 本包 + C1 契约 |
| C04 | 改 | **缺能力**：无布局偏好持久化、无撤销/重做、无既有连线草稿撤销 | 增量：本机布局偏好（按用户、`localStorage`）；待保存编辑队列撤销/重做；`DELETE_RELATION → SEMANTIC_RELATION / DELETE` | 本包 |
| C05 | 复 | **已满足**：继承环 / 缺失父类 / 重复边 / 过期修订四类拦截 + 合法业务环保留；自环 / 非法关系类型校验复用 ONT-09 校验器 | 回归并补自环 / 非法类型断言 | 本包（回归） |
| C06 | 验 | **部分**：只读 403 + 零写入、后端 305 节点基线已有；**缺**局部展开与大图分档 / 真实浏览器内存 | 增量：`GET /ontology/canvas?focus=&depth=` 局部展开；分档实测（真实 PG 全链路 + 真实 Chromium）写入 `layout-perf.csv` | 本包 |
| C07 | 复 | **已满足**：权限不足 403、草稿层关 409 `ONT07_DRAFT_DISABLED`，未知不当作成功 | 回归；补「开关关闭时读面 / 校验仍在、写面 409 零写入」 | 本包（回归） |
| C08 | 改 | **部分**：关闭草稿层可保留只读；**缺**独立布局偏好与恢复后重跑 | 布局偏好独立于本体与草稿开关（本机存储）；关编辑后列表 / 画布可读；回退清单与复跑条件 | 本包 |
| C09 | 联 | **部分**：统一键已支持同名异码；**缺**跨视图选择并撤销连线的草稿证据 | 补同名不同编码跨视图定位 + `DELETE_RELATION` 只落草稿（生效版不变、不误删其他关系） | 本包 |

### R3 · 有效期统一裁决（APP-02 第二批增补总控划归 C2）

| 项 | 基线状态 | 本包动作 | 证据 |
|---|---|---|---|
| 现行口径 | `VALIDITY_END_IS_INCLUSIVE=False`（左闭右开）；C1 `boundary-decision.md` 待签认 | **签认前不改判定 / 不改历史**；仅交 `boundary-matrix.csv`，旧 C02/C09 原两项保持待验 | `r3-validity.md`、`boundary-matrix.csv` |
| 五面一致性 | 画布节点详情 `_knowledgeRows` **未**按有效期 / 文档闸收窄（与查询 / 问答 / 引用不一致）；对象知识 / 查询 / 问答 / 引用已由 B1 接入 `validityAt` | 画布节点详情新增可选 `validityAt` 并复用同一套 `resolveEffectiveRelations(validityAt)` + 文档级闸；五面同点对照 | `test_v152_ont_07_validity.py`（真实 PG） |
| 无截止 / 重叠 / 时区 / 草稿 | 判定与重叠拒绝已有实现；缺跨面矩阵与草稿不生效证据 | 补矩阵 16 行（含无截止、重叠 409、接续 201、naive Asia/Shanghai 换算、草稿未发布不生效） | `boundary-matrix.csv` |
| 稳定关系键 / 回读 | 对象键与 C1 投影键已有实现 | 交 C3 / C4 `relation-keys.md` + `relation-keys.samples.json`（真实 API 回读） | 本包 |

## 4. 角色 / 开关 / 依赖

- **角色**：`admin`（画布写面 / 审批发布）；只读 `user`（读画布 / 列表 / 卡片 / 树 / 详情 / 校验零写入，写面 403）。
- **开关**：
  - `ENABLE_KNOWLEDGE_DRAFT`（默认 `false`）：关 ⇒ `POST /ontology/canvas/drafts` 409 `ONT07_DRAFT_DISABLED` 且 `knowledge-drafts` 路由不挂载；读面与 `POST /validate` 仍可用。**产品默认未改**。
  - `ENABLE_SEMANTIC_RELEASE`：本包不发布（发布链路由 C1 测试覆盖），未开启。
  - **未新增** `ENABLE_*` 开关 ⇒ `test_feature_flags_two_state` 无需登记新增项。
- **路由守卫**：未新增路由 ⇒ `test_governance_write_route_auth` 登记集合不变（既有 `POST /api/v1/ontology/canvas/drafts` 写 + 5 条读）。
- **迁移**：零迁移（head 仍 `0233`）。
