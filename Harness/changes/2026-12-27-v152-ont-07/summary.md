# V1.5.2 C2 · ONT-07 画布关系保存与多视图可用性 —— 结论

- **包**：C2 · ONT-07（V1.5.2 · C 知识与本体 · 第 2 批 · P0）
- **日期**：2026-12-27
- **worktree / 分支**：`.worktrees/v152-c2` / `feat/v152-c2`
- **基线 HEAD**：`a625768c`（已含第 1 批：C1 迁移 0233 / 统一草稿服务、#307、#286；未 rebase / 未 merge / 未 checkout main）
- **状态**：已实现 + 本地提交；**未 push / 未开 PR / 未合并 / 未部署**；未放行生产；未代签 G1～G5
- **迁移**：**零迁移**（未新增 / 未改已执行迁移；head 仍 `0233`）
- **归档**：`Harness/changes/2026-12-27-v152-ont-07/`（baseline / design / tasks / verification / rollback / summary + `canvas-roundtrip.md` + `layout-perf.csv` + 样例 / 工具）

## 1. 做了什么（一句话）

在 V1.5.1 画布（统一对象键 + 四视图 + 写前校验）之上增量收口：借 C1 合入的 `SEMANTIC_RELATION` 草稿契约，
**画布语义连线（新增 / 撤销）现在可落草稿并重开**（未批准不生效、只读入口不可写）；补**局部展开**
（`focus` + `depth`）、**按用户隔离的本机布局偏好**（与本体定义 / 草稿完全分离）、**待保存编辑撤销 / 重做**、
**只读用户写按钮限制**与键盘可操作；实测 200/1000/3000 档后端与真实 Chromium 性能并交付
`canvas-roundtrip.md`、`layout-perf.csv`。

## 2. 关键口径

1. **唯一写入口**：画布编辑 → `POST /api/v1/ontology/canvas/drafts`（admin）→ C1
   `draftChangeService.openDraft` → `knowledge_draft_change`；**不写生效表**。
2. **契约消费而非新造**：`CREATE_RELATION → SEMANTIC_RELATION/CREATE`（按三元组身份）；
   `DELETE_RELATION → SEMANTIC_RELATION/DELETE`（`targetId` = 既有关系行 id）；协议 `v152-int02/1.0`。
3. **稳定键**：`class:<code>` / `relation:<source>#<type>#<target>` / `property:<class>.<prop>`；
   同名不同编码不串选。
4. **布局偏好 ≠ 业务变更**：坐标只存浏览器 `localStorage`（`ont07.canvas.layout.v1:<userId>`），
   后端不接收坐标；关掉草稿开关仍可读写偏好、列表与只读画布仍可读。
5. **拒绝口径不降级**：过期修订、自环、非法类型、重复边、目标不存在、只读 403、未批准 409 均显式拒绝，
   未知不当作成功（零草稿行 / 生效计数不变断言）。

## 3. 交付物清单

| 类别 | 路径 |
|---|---|
| 后端服务 | `backend/app/services/ontology_canvas_edit_service.py`（关系草稿 / DELETE_RELATION / 过期与目标校验）<br>`backend/app/services/ontology_canvas_service.py`（`focus` / `depth` 局部展开） |
| 后端 API / Schema | `backend/app/api/v1/ontology_canvas.py`（`focus` / `depth` 参数 + 409 未知聚焦）<br>`backend/app/schemas/ontology_canvas.py`（`DELETE_RELATION`） |
| 前端工具 / 组件 | `frontend/src/utils/canvasLayout.ts`（布局偏好纯函数）<br>`frontend/src/components/ontology/CanvasTab.tsx`（状态 / 网络 / 局部展开 / 拖拽）<br>`frontend/src/components/ontology/CanvasEditPanel.tsx`（详情 / 关系 / 待保存队列 / 冲突展示）<br>`frontend/src/components/ontology/CanvasGraphView.tsx`（SVG + 键盘可达）<br>`frontend/src/api/ontologyCanvas.ts`（`getCanvasDraft` / `focus` / `depth`）<br>`frontend/src/types/ontologyCanvas.ts`、`frontend/src/i18n/{zh-CN,en-US}.ts` |
| 测试 | `backend/app/tests/integration/test_v152_ont_07_canvas.py`（**新增 6 例**）<br>`backend/app/tests/integration/_v152_ont07_support.py`（helper，非 `test_`）<br>`backend/app/tests/integration/test_v15_ont_07_canvas.py`（既有 6 例回归 + 自环 / 非法类型断言）<br>`frontend/src/tests/canvasLayout.test.ts`（新增 5 例）<br>`frontend/src/tests/ontologyCanvasApi.test.ts` / `ontologyCanvasTab.test.tsx` / `canvasTabInteractions.test.tsx`（增强）<br>`frontend/e2e/ont07_canvas.spec.ts`（真实 Chromium 走查 4 例） |
| 交接 / 基线 | `canvas-roundtrip.md`、`canvas-roundtrip.samples.json`、`layout-perf.csv`（及 backend / browser 原始 CSV）<br>`r3-validity.md`、`boundary-matrix.csv`（R3 有效期对照表 → B1/B3/A3）<br>`relation-keys.md`、`relation-keys.samples.json`（稳定关系键 + 回读样本 → C3/C4）<br>`tools/capture_canvas_roundtrip.py`、`tools/measure_layout_perf.py`、`tools/measure_layout_perf_browser.mjs`、`tools/capture_relation_keys.py` |
| 归档六件套 | `baseline.md`、`design.md`、`tasks.md`、`verification.md`、`rollback.md`、`summary.md` |

## 4. 验收结论（C01–C09）

| 编号 | 结论 | 摘要 |
|---|---|---|
| C01 | ✅ 通过（隔离环境） | 三维度分组复用卡片服务；空类型 / 未知部门 / 未知责任人标待维护；同名异码各自定位 |
| C02 | ✅ 通过（复用 + 回归） | 受控筛选保留；受限业务对象连边消失；筛选后无悬边 |
| C03 | ✅ 通过（隔离环境） | 供应商→订单 / 供应商→合同语义关系草稿可建 / 存 / 重开；发布前生效版不变；未批准 409 |
| C04 | ✅ 通过（隔离环境） | 布局移动只改本机偏好；撤销连线落 DELETE 草稿、生效版不变、不误删；重置布局回网格 |
| C05 | ✅ 通过（复用 + 回归） | 继承环 / 缺失父类 / 重复边 / 自环 / 非法类型 / 过期修订拒绝；合法业务环保留 |
| C06 | ✅ 通过（隔离环境；生产 / 真实后端浏览器待验） | 只读 403 + 零写入；局部展开可用；后端与 Chromium 200/1000/3000 档基线见 `layout-perf.csv` |
| C07 | ✅ 通过（复用 + 回归） | 403 / 409 `ONT07_DRAFT_DISABLED`；零草稿行；未知不当作成功 |
| C08 | ✅ 通过（隔离环境） | 关编辑后只读可用；布局偏好独立（按用户、不依赖开关）；回退与复跑清单齐 |
| C09 | ✅ 通过（隔离环境） | 同名异码跨视图按 `objectKey` 定位；撤销仅作用于草稿，生效版无变化 |

**退出条件**：画布新增语义关系可重开草稿、未批准不生效、无权入口不可写 ⇒ **隔离环境满足**。

### R3 · 有效期统一裁决（增补总控划归 C2）

- **结论**：**未签认 ⇒ 沿用现行左闭右开 `[valid_from, valid_to)`，不改历史**；仅交
  `boundary-matrix.csv`（16 行真实 PG 实测，五面 `all_surfaces_consistent=true`），旧 C02/C09 原两项
  **保持待验**。详见 `r3-validity.md`。
- **五面口径**：画布（`/ontology/canvas/classes/{code}?validityAt=`，本包补齐可选时点 +
  同一 `resolveEffectiveRelations` / 文档闸）、查询（`/procurement/knowledge/documents/search`）、
  推荐/对象知识依据（`/object-knowledge/workbench/{code}/knowledge` `basisStatus`）、问答
  （`chat_document_context`）、引用（同源证据 `relatedEntities`）。覆盖起点前后 5 位点、无截止、
  重叠 409 / 接续 201、naive Asia/Shanghai 换算、文档生效日 / 过期状态、草稿窗口变更未发布不生效。
- **交接**：B1 / B3 / A3 → `r3-validity.md`、`boundary-matrix.csv`；C3 / C4 →
  `relation-keys.md`、`relation-keys.samples.json`（稳定关系键 + 真实 API 回读）。接收回执 **待联**。
- **说明**：仓内当前无独立「关联推荐」服务消费 `document_entity_relation` 有效期窗口；矩阵以对象
  知识面板正式依据（唯一按有效期给 `basisStatus` 的依据/推荐面）作为「推荐」面并注明。

## 5. 已复用 / 实际修改 / 剩余阻塞 / 判定

**已复用**：C1 统一草稿服务与 `SEMANTIC_RELATION` 类型 / 拒绝码 / 读取端点；#307 节点详情修复；#286 admin 写门禁；
ONT-09 模板校验器（问题码同族）；卡片分组 / 待维护 / 对象目录范围服务；统一对象键；既有一级 / 二级导航与 mockApi。

**实际修改**：见 §3 清单（后端 4 文件改 + 测试拆新增文件；前端 4 文件改 + 3 文件新增 + 3 测试改 / 1 新增 + 1 e2e 新增）。
**代码评审**：`code-reviewer` 复核结果 0 CRITICAL / 0 HIGH / 3 MEDIUM / 4 LOW；3 个 MEDIUM
（筛选变化聚焦残留致 409、父类编辑与关系队列互斥导致静默丢弃 / 提交后重复、撤销重做 updater 副作用）
与可操作 LOW（拒绝详情回显、重复撤销防抖 / 校验）已修复并补测；DELETE 过期摘要 UI 未带
`baseDigest` 由 C1 发布期 `base_digest` 复核兜底（已注明）。

**剩余阻塞 / 待验（含复跑条件）**：

| 项 | 归属 / 复跑条件 |
|---|---|
| C1 / C3 / C4 跨包实机联调回执 | 协作方就绪后按 `canvas-roundtrip.md §5` 同一业务样本（`SUPPLIER→PURCHASE_ORDER SUPPLIES` / `SUPPLIER→CONTRACT CONTAINS`）与同一版本复跑 |
| 真实后端 + 真实浏览器端到端 / 生产数据 | 发版窗口由发布负责人在隔离后端 + 真实 Chromium 复跑 `e2e/ont07_canvas.spec.ts` 同类路径；生产数字 `unknown` |
| 真实浏览器数据基于浏览器层 mock | 首屏 / 内存已用真实 Chromium 测得；端到端真实后端耗时待验 |
| 局部展开后端仍全量扫描后过滤 | 3000 档 warm 0.52s vs 全量 0.71s（响应体 7.5KB vs 1.44MB）；按邻域下推 SQL 列为后续优化 |
| `tests` 中 Milvus 依赖用例（如 `test_ontology_api.py`） | 未建 `qa_v152_c2` Milvus 库；本包不涉 Milvus，需要时建库后复跑 |
| C02 文档侧有效期边界签认 | 属 C1 `boundary-decision.md`，本包不重复 / 不代签 |

**判定**：
- **可合并**：是（隔离环境全绿；零迁移；无新路由 / 新开关；新增 integration 文件 1 个需 B5 重算 CI 基线）
- **可联调**：是（契约 / 样例 / 拒绝样例已交付；C1 契约已消费；等待 C3 / C4 实机回执）
- **可验收**：本包隔离环境范围内通过；真实后端 + 浏览器联测、生产数字与跨包回执待验 ⇒ **不签正式通过 / 不代签 G1～G5**
- **可启用**：否（`ENABLE_KNOWLEDGE_DRAFT` 默认关；生产未放行、未部署）

## 6. 跨包移交

| 接收方 | 交付 | 说明 |
|---|---|---|
| **C1 INT-02** | `canvas-roundtrip.md`、`canvas-roundtrip.samples.json`、`test_v152_ont_07_canvas.py`、R3 `boundary-matrix.csv`（参考） | 按 `draft-contract.json` 消费 `SEMANTIC_RELATION CREATE/DELETE`、`GET /{draftKey}`；R3 沿用 C1 `relation_validity` 口径未改判定 |
| **B1 / B3 / A3** | `r3-validity.md`、`boundary-matrix.csv` | 有效期对照表（五面一致、边界 / 无截止 / 重叠 / 时区 / 草稿不生效）；未签认仅交矩阵，原两项待验 |
| **C3 ONT-09** | 同码族问题码 + 拒绝样例 + `relation-keys.md` / `relation-keys.samples.json` | 画布校验复用模板校验器；稳定关系键（画布边 / C1 投影 / 文档关联四元组）与回读样本；有效期消费 R3 |
| **A3 CHAT-02** | `r3-validity.md`、`boundary-matrix.csv` | 同一时点检索 / 明细 / 回答 / 引用对照边界 |
| **C4 ONT-08** | `CREATE_RELATION → SEMANTIC_RELATION/CREATE` 映射 + `relation-keys.md` / `relation-keys.samples.json` | 候选采纳可复用同一编辑形状与稳定键；同批新类关系等 C3 的 R4 |
| **B5 INT-08** | CI 基线变更清单（§7） | 新增 integration 文件 1 个 + helper（非 `test_`） |
| **D1 / 发布负责人** | 开关口径（`ENABLE_KNOWLEDGE_DRAFT` 默认关）、回退步骤（`rollback.md`）、浏览器基线 | 只读回退可用；写面需显式开启 |

**接收回执**：本轮协作方未回复 ⇒ C1/C3/C4 记「待联」；独立验证已完成。

## 7. CI 基线（交 B5）

- **未修改** `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv`。
- **本包新增 integration 测试文件（2 个，合并后需统一重算基线）**：
  - `backend/app/tests/integration/test_v152_ont_07_canvas.py`（6 用例）
  - `backend/app/tests/integration/test_v152_ont_07_validity.py`（R3 有效期矩阵，1 大用例 / 16 行矩阵）
  - `backend/app/tests/integration/_v152_ont07_support.py`（helper，非 `test_*.py`，不进收集 / 分片）
  - 既有 `test_v15_ont_07_canvas.py` 用例数不变（6 例；关系阻断用例被改写并移入新文件）
- **unit/** 未新增文件（前端新增 2 个测试文件 `canvasLayout.test.ts` / `e2e/ont07_canvas.spec.ts`，前端不分片；e2e 走 Playwright 独立配置）。
- **迁移编号**：**未占用**（head `0233`）。

## 8. 验证摘要（详见 `verification.md`）

| 项 | 命令 | 结果 |
|---|---|---|
| 画布集成（真实 PG + 完整 API 链路） | `pytest test_v15_ont_07_canvas.py test_v152_ont_07_canvas.py` | **12 passed** · 退出码 0 · 14.69s |
| 相邻回归（13 文件，真实 PG） | `pytest …`（见 `verification.md §1.1.3`） | **265 passed** · 退出码 0 · 293.06s（R3 前 10 文件 230 passed） |
| 前端定向 | `vitest run` 画布 5 文件 | **39 passed** · 退出码 0 |
| 前端全量覆盖率 | `vitest run --coverage` | **351 files / 3471 tests passed** · 退出码 0 · functions 81.99%（无 Errors 行；高负载两次非本包超时已单跑确认 92 passed，回落原命令全绿） |
| 前端类型 / 构建 | `npx tsc -b` / `npm run build` | 退出码 0 / 退出码 0 |
| 真实 Chromium 走查 | `playwright test e2e/ont07_canvas.spec.ts`（Vite dev 5273 + mock API） | **4 passed** · 退出码 0 |
| R3 有效期矩阵（真实 PG） | `pytest test_v152_ont_07_validity.py` | **1 passed** · 退出码 0 · 4.60s（`boundary-matrix.csv` 16 行全一致） |
| 性能 / 内存基线 | `layout-perf.csv`（后端真实 PG 档 + Chromium 档） | 已交付 |
| 往返样例 | `canvas-roundtrip.samples.json` + `canvas-roundtrip.md` | 已交付 |
| ruff / diff check | 改动文件 | 仅既有 `B008`；`git diff --check` 退出码 0 |

## 9. 纪律自查

| 项 | 状态 |
|---|---|
| 未碰 5433 生产库 / 独立库带包标识 | ✅ |
| 零迁移（未占用 / 未改已执行迁移） | ✅ |
| 未改 `baseline.csv` | ✅（已登记新增文件清单） |
| 未 push / 未开 PR / 未合并 / 未部署 | ✅ |
| 未代签 G1～G5 / 未知写 unknown | ✅ |
| 无删除历史 / 无 skip / 无 xfail | ✅ |
| 未修改其他线契约（C1/A/B/D） | ✅ |
| 采购只读边界 / 不连业务源 | ✅ |
