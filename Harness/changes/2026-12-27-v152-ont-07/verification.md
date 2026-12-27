# V1.5.2 C2 · ONT-07 验收证据

- **包**：C2 · ONT-07（V1.5.2 · C 知识与本体 · 第 2 批 · P0）
- **日期**：2026-12-27
- **worktree / 分支**：`.worktrees/v152-c2` / `feat/v152-c2`
- **基线 HEAD**：`a625768c`（已含 C1 `a7791984` / #307 `cee36030` / #286 写面收口）
- **迁移**：零（head 仍 `0233`）
- **环境**：PG `qa_metadata_test_v152_c2`@5434（隔离库）/ Neo4j `bolt://localhost:7688`；前端 Vite/Vitest；真实浏览器 Playwright Chromium（headless）
- **开关**：`ENABLE_KNOWLEDGE_DRAFT` 默认 `false`（草稿用例显式 `true` 并 `getSettings.cache_clear()` 重建 app）；`ENABLE_SEMANTIC_RELEASE` 未开启（本包不发布）
- **角色**：admin（默认测试桩 `anonymous`）/ 只读 `user`（`X-User-Roles: user`）
- **证据提交**：本地 `feat(ont07)` + `docs(ont07)`（未 push / 未开 PR / 未合并）

## 1. 命令与结果（退出码 / 重试记录）

### 1.1 后端（真实 PostgreSQL + 完整 API 链路）

```bash
cd backend
APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c2' \
MILVUS_TEST_DB_NAME=qa_v152_c2 WIKI_VECTOR_SYNC_ENABLED=0 \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_ont_07_canvas.py \
  app/tests/integration/test_v152_ont_07_canvas.py
```

- **结果**：`12 passed, 1 warning in 14.69s` · **退出码 0**（6 既有 + 6 新增；无 skip / xfail）
- **重试记录**：首轮在 pytest 锁队列等待（同机多线并行，未并发跑）；取消过一次排队以拆分测试文件，拆分后重跑即上表。
- **发现 / 修复**：
  - 首版阻断用例（`ONT07_EDIT_NOT_DRAFTABLE`）按 C1 合入契约改写为「语义关系草稿往返 + 未批准 409 + 只读 403 零写入」；
  - 自环 / 非法关系类型断言经 ONT-09 校验器返回（与 C1 同码）；
  - 新增文件超 800 行 ⇒ 拆出 `test_v152_ont_07_canvas.py`（489 行）+ 共享夹具 `_v152_ont07_support.py`（非 `test_` 文件）。

#### 1.1.1 新增用例（`test_v152_ont_07_canvas.py`，真实 PG + 完整 API 链路）

| 用例 | 覆盖 | 关键断言 |
|---|---|---|
| `test_canvas_relation_draft_is_admin_only_reopens_and_stays_ineffective` | 退出条件 / C03 / C06 / C09 | 只读 POST ⇒ 403 + `KnowledgeDraftChange` 计数 0；admin 两条 `CREATE_RELATION` ⇒ 201 `SEMANTIC_RELATION/CREATE`；重开结构一致；生效 `ontology_relation` 计数 0、画布无新 RELATION 边；未批准发布 ⇒ 409 `DRAFT_NOT_APPROVED` 且仍 0 |
| `test_canvas_delete_relation_draft_only_touches_target_and_rejects_stale` | C04 / C09 | `baseDigest` 过期 ⇒ `STALE_REVISION`；不存在的连线删除 ⇒ `TARGET_NOT_FOUND`；admin DELETE ⇒ 201 `SEMANTIC_RELATION/DELETE` 且 `targetId` 精确指向既有关系行；重开一致；生效两条关系均仍在（生效版不变、不误删其他对象） |
| `test_canvas_two_paths_semantic_relations_can_be_built_saved_and_reopened` | C03 | 供应商→订单（SUPPLIES）/ 供应商→合同（CONTAINS）校验通过、可存、可重开、结构一致；发布前画布读模型无这两条边、生效表计数 0 |
| `test_canvas_partial_expansion_focus_and_depth` | C06 | `depth=0` 只返回焦点；`depth=1` 只含焦点 + 直接邻居与其间边；`depth=2` 含远端；`totalNodeCount > nodeCount`；类编码与对象键等价；未知聚焦 ⇒ 409 |
| `test_canvas_groups_pending_maintenance_and_same_name_distinct_codes` | C01 / C09 | 空类型 / 未知部门 / 未知责任人 ⇒ `pendingMaintenance=true` 且 `missingFields` 逐项；三维度分组均含待维护节点；同名（`同名对象`）不同编码 `SAME_NAME_A` / `SAME_NAME_B` 两键并存、详情按编码各自返回 |
| `test_canvas_reads_and_validate_remain_when_draft_flag_closed` | C07 / C08 | 开关默认关：画布 / 列表 / 卡片 / 树 / 详情 / `POST /validate` 均 200；`POST /drafts` ⇒ 409 `ONT07_DRAFT_DISABLED` + 零草稿行 / 生效关系数不变 |

#### 1.1.2 既有用例回归（`test_v15_ont_07_canvas.py`，6 用例）

- 统一键 / 搜索过滤悬边 / 三维度分组 / 节点详情（含 `baseDigest` 64 位）；
- #307 节点详情带关联知识不 500（`DocumentCatalog.document_name`）；
- 受限业务对象连边消失；四类拦截 + 合法业务环 + **新增**自环 / 非法关系类型；
- 草稿保存 admin-only + 生效父类不变；两条层级路径可建可存可重开。

#### 1.1.3 相邻回归（同机，串行锁）

```bash
cd backend
APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c2' \
MILVUS_TEST_DB_NAME=qa_v152_c2 WIKI_VECTOR_SYNC_ENABLED=0 \
V152_C2_EVIDENCE_DIR='…/Harness/changes/2026-12-27-v152-ont-07' \
  .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_ont_07_canvas.py \
  app/tests/integration/test_v152_ont_07_canvas.py \
  app/tests/integration/test_v152_ont_07_validity.py \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/unit/test_feature_flags_two_state.py \
  app/tests/integration/test_ontology_class_grouping.py \
  app/tests/integration/test_v15_ont_09_template_preview.py \
  app/tests/unit/test_v15_ont_09_templates.py \
  app/tests/integration/test_v15_int02_draft.py \
  app/tests/integration/test_v152_int02_semantic_draft.py \
  app/tests/integration/test_ontology_relation_api.py \
  app/tests/unit/test_v14_ont04_relation_validity.py \
  app/tests/integration/test_v14_ont04_knowledge_evidence.py
```

- **结果**：`265 passed, 1 warning in 293.06s (0:04:53)` · **退出码 0**（13 个文件；无 skip / xfail）
- **重试记录**：上一轮（R3 改动前、10 文件）`230 passed` · 168.95s · 退出码 0；R3 增量后重跑本表 13 文件全绿。
- 说明：路由守卫 / 双态开关无新增登记项（无新路由 / 新开关；`validity_time.VALIDITY_TIME_ENTRIES`
  仅追加可选入口 `"canvas"`，默认开关仍为空）；C1 语义关系草稿契约测试 + B1 有效期单测 / 知识证据
  集成测试作为消费方回归。

### 1.2 前端（Vitest / tsc / Vite build）

```bash
cd frontend
npx tsc -b                         # 退出码 0
npm run build                      # 退出码 0（vite build 成功，9.60s）
npx vitest run src/tests/ontologyCanvasApi.test.ts \
  src/tests/ontologyCanvasTab.test.tsx src/tests/ontologyObjectKey.test.ts \
  src/tests/canvasTabInteractions.test.tsx src/tests/canvasLayout.test.ts
# Test Files 5 passed (5) / Tests 39 passed (39) · 退出码 0
```

- **全量覆盖率**（`npx vitest run --coverage > log 2>&1; echo $?`）：
  **退出码 0** · `Test Files 351 passed (351)` · `Tests 3471 passed (3471)` · Duration 94.20s ·
  `All files` functions **81.99%**（≥ 80）· 摘要无 `Errors` 行；`canvasLayout.ts` functions 100%、
  `CanvasTab.tsx` functions 100%。
  - 重试记录：高负载（load avg 44~82）下两次全量出现**非本包文件的 15s 超时**（首轮 3 文件 5 例：
    `AdminWikiPagesPage` / `DataQualityRuleParamsPage` / `OntologyPage`；次轮 1 例 `OntologyPage`），
    均系并发负载导致；这 3 个文件单独重跑 **92 passed**；负载回落（load avg ~9）后按原命令重跑
    **全绿（本次结果）**。未修改任何测试/超时门槛。
- **flaky 已知项**：`ProcurementPendingDeliveryPage.test.tsx` 未改动；如全量中出现单独重跑确认（见结果备注）。
- **新增测试文件**：`src/tests/canvasLayout.test.ts`（5 用例，纯函数）。
- **代码评审修复（评审结论：0 CRITICAL / 0 HIGH / 3 MEDIUM / 4 LOW）**：
  - 切换筛选 / 维度 / 仅看待维护 / 离开画布视图时清空 `focusKey`（避免与筛选组合 409）；
  - 父类编辑与待保存关系队列**合并提交**（不再静默丢弃）；提交成功后表单复位（不重复提交）；
  - 撤销 / 重做改为纯事件处理（不在 state updater 内触发副作用；兼容 StrictMode 双调用）；
  - 提交被拒时把 `details.issues` 回显到影响预览；重复撤销同一连线前端禁用 + 后端校验
    `DUPLICATE_CODE`；`DELETE_RELATION` 过期摘要在 UI 未带 `baseDigest`，由 C1 发布期
    `base_digest` 复核兜底（设计已注明）。

### 1.3 真实浏览器走查（Playwright Chromium）

- **环境**：worktree `npx vite --port 5273 --strictPort`（避开容器占用的 5173）+ Playwright Chromium headless；
  接口在**浏览器层 mock**（`mockApi` + 画布 / 草稿 / 鉴权 / 菜单路由），不连后端 / DB。
- **命令**：`npx playwright test --config <临时 5273 配置> e2e/ont07_canvas.spec.ts`
- **结果**：`4 passed (17.3s)` · 退出码 0（最终一轮；前序修复菜单二级导航定位、视图开关作用域、评审后续重跑通过）

| 用例 | 覆盖 |
|---|---|
| 从菜单进入、四视图、直接链接与刷新、窄屏、键盘 | 一级导航 → 二级导航进入 `/ontology`；直接链接 + `reload`；列表 / 卡片 / 层级树 / 画布切换；聚焦 SVG 节点按 `Enter` 打开详情；480px 窄屏详情与画布仍可见 |
| 新增语义关系 → 撤销 / 重做 → 提交草稿 → 重开草稿 | 下拉选择关系类型 / 目标类；待保存编辑（1→0→1）；提交草稿请求体断言 `CREATE_RELATION` 映射；`GET /knowledge-drafts/{key}` 重开显示 `SEMANTIC_RELATION/CREATE` |
| 只读用户看不到写入口 | 角色 `readonly`：提交草稿 / 添加关系草稿 / 撤销 / 撤销连线按钮数均为 0 |
| 拖动节点只写本机布局偏好 | 拖动后节点 `transform` 改变、`localStorage["ont07.canvas.layout.v1:1"]` 写入、刷新后保持、无草稿 POST；重置布局清空偏好并回到原坐标 |

### 1.4 静态检查

- `git diff --check`：退出码 0。
- `ruff check`（本包改动 / 新增后端文件）：新增与改动逻辑 0 error；仅 `api/` 目录既有 `B008`（FastAPI `Depends(...)` 默认值，全仓既有债）。
- `npx tsc -b`：退出码 0。

## 2. 验收矩阵逐条（C01–C09）

| 编号 | 处置 | 结论 | 证据（命令 / 文件） | 说明 |
|---|---|---|---|---|
| **C01** | 联 | **通过（隔离环境）** | `test_canvas_groups_pending_maintenance_and_same_name_distinct_codes`（真实 PG）；`ontologyCanvasTab.test.tsx` / `canvasTabInteractions.test.tsx`；既有分组回归 `test_ontology_class_grouping.py` | 三维度分组键复用卡片服务；空类型 / 未知部门 / 未知责任人标待维护；同名异码按 `objectKey` 各自定位 |
| **C02** | 联 | **通过（复用 + 回归）** | 既有 `test_canvas_hides_restricted_business_objects_and_their_edges`；`test_canvas_uses_stable_keys_and_filters_disconnected_edges`；前端受控筛选 / 选中态（`CanvasTab` / `canvasTabInteractions`） | 搜索 / 分组 / 仅看待维护为受控状态；受限对象连节点带绑定边消失；筛选后不留指向不可见节点的边 |
| **C03** | 改 | **通过（隔离环境）** | `test_canvas_two_paths_semantic_relations_can_be_built_saved_and_reopened`；`test_canvas_relation_draft_is_admin_only_reopens_and_stays_ineffective`；`canvas-roundtrip.md` + `.samples.json` | 供应商→订单 / 供应商→合同语义关系可建、可存、可重开，结构一致；发布前画布 / 生效表不变；未批准发布 409 `DRAFT_NOT_APPROVED` |
| **C04** | 改 | **通过（隔离环境）** | `test_canvas_delete_relation_draft_only_touches_target_and_rejects_stale`；`canvasLayout.test.ts`；`ont07_canvas.spec.ts`（拖动 / 刷新 / 重置） | 移动节点只改本机布局偏好（不提交业务变更、不改本体）；撤销连线落 DELETE 草稿、生效版不变、不误删其他关系；重置布局回网格 |
| **C05** | 复 | **通过（复用 + 回归）** | `test_canvas_rejects_cycle_missing_parent_duplicate_and_stale_revision`（含新增 `SELF_RELATION` / `INVALID_RELATION_TYPE`）；`canvas-roundtrip.samples.json` 拒绝样例；`test_v15_ont_09_template_preview.py` | 过期父类 / 继承环 / 重复边 / 自环 / 非法类型拒绝；合法业务环保留 |
| **C06** | 验 | **通过（隔离环境；生产 / 真实后端浏览器待验）** | 只读 403 + 零写入（`test_v152_ont_07_canvas.py`、e2e）；`test_canvas_partial_expansion_focus_and_depth`；`layout-perf.csv`（后端 200/1000/3000 档 + 真实 Chromium 200/1000/3000 档） | 服务端拒写；记录节点 / 边数、首屏耗时与内存基线（口径见 §3）；真实后端 + 浏览器联测与生产数据保留待验 |
| **C07** | 复 | **通过（复用 + 回归）** | `test_canvas_reads_and_validate_remain_when_draft_flag_closed`；既有 `test_canvas_draft_save_...`（403 + 零写入） | 权限不足 403；依赖关闭 409 `ONT07_DRAFT_DISABLED` 且零草稿行；未知不当作成功 |
| **C08** | 改 | **通过（隔离环境）** | `test_canvas_reads_and_validate_remain_when_draft_flag_closed`；`ont07_canvas.spec.ts` 布局偏好持久化 / 只读；`rollback.md` | 关闭画布编辑后列表 / 画布 / 详情 / 校验仍可读；布局偏好独立（按用户本机、不依赖开关 / 不写本体）；回退与复跑清单齐 |
| **C09** | 联 | **通过（隔离环境）** | `test_canvas_groups_pending_maintenance_and_same_name_distinct_codes`；`test_canvas_delete_relation_draft_only_touches_target_and_rejects_stale`；`test_canvas_relation_draft_...` | 同名不同编码跨视图按 `objectKey` 定位（不串选）；撤销连线只落草稿（`SEMANTIC_RELATION/DELETE`），生效版无变化 |

**本轮增量退出条件**：画布新增语义关系可重开草稿（`GET /knowledge-drafts/{key}` 结构一致）、未批准不生效（生效表计数 0 + 未批准发布 409 `DRAFT_NOT_APPROVED`）、无权入口不可写（只读直调 403 + 零草稿行）⇒ **隔离环境通过**。

## 2.1 R3 · 有效期统一裁决（增补总控划归 C2）

- **命令**（隔离库；`V152_C2_EVIDENCE_DIR` 指向本归档 ⇒ 由测试写出矩阵）：
  ```bash
  cd backend
  APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
  TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c2' \
  V152_C2_EVIDENCE_DIR='…/Harness/changes/2026-12-27-v152-ont-07' \
    .venv/bin/python -m pytest -q -p no:randomly \
    app/tests/integration/test_v152_ont_07_validity.py
  ```
- **结果**：`1 passed, 1 warning in 4.60s` · 退出码 0
  （测试节点 `test_v152_ont_07_validity.py::test_r3_validity_boundary_matrix_and_surface_consistency`）
- **重试记录**：首轮失败于测试注入的假检索签名（`RagService.searchDocuments` 作为实例方法需要 `self`
  参数）⇒ 修正测试缝后 1 passed；实现无改动。
- **产出**：`boundary-matrix.csv`（16 行；`all_surfaces_consistent=true` 全部行）。
  覆盖：起点前 / 起点 / 终点前 / 终点 / 终点后（关联左闭右开）；无截止（两列皆空 / 仅起点）；
  naive Asia/Shanghai 19:00 → 11:00Z 生效、21:00 → 13:00Z 过期；显式 +08:00 等价；文档生效日前 /
  当日 / 文档状态 EXPIRED；写 API 重叠 409 `RELATION_VALIDITY_OVERLAP` + 草稿预检同码、接续 201；
  `DOCUMENT_RELATION` 草稿改窗口未发布不生效。
- **五面实测一致值**（摘录）：

  | 样本 | validityAt (UTC) | 画布 | 查询 entityKeys | 推荐（对象知识）basisStatus | 问答 | 引用 relatedEntities | 一致 |
  |---|---|---|---|---|---|---|---|
  | `BOUND_BEFORE_START` | 10:59:59Z | 否 | 否 | `NOT_YET_EFFECTIVE`（effective=false） | 否 | 否 | ✅ |
  | `BOUND_START` | 11:00:00Z | 是 | 是 | `VERIFIED` | 是 | 是 | ✅ |
  | `BOUND_BEFORE_END` | 12:59:59Z | 是 | 是 | `VERIFIED` | 是 | 是 | ✅ |
  | `BOUND_END` | 13:00:00Z | 否 | 否 | `EXPIRED`（effective=false） | 否 | 否 | ✅ |
  | `BOUND_AFTER_END` | 13:00:01Z | 否 | 否 | `EXPIRED` | 否 | 否 | ✅ |
  | `UNBOUNDED_NO_WINDOW` | 任意 | 是 | 是 | `VERIFIED` | 是 | 是 | ✅ |
  | `DRAFT_PENDING_NOT_EFFECTIVE` | 11:00:00Z（草稿改 validTo=起点未发布） | 是 | 是 | `VERIFIED` | 是 | 是 | ✅ |

- **旧路径对照**：`legacy_*` 列记录不传 `validityAt` 的旧行为（关系被忽略有效期全部可见；文档状态 /
  生效日按既有查询闸）。**未改** `VALIDITY_END_IS_INCLUSIVE` / 历史数据 / 公共判定；
  旧 C02/C09 原两项保持**待验**（签认前不改，见 `r3-validity.md`）。
- **交接交付**：`r3-validity.md` + `boundary-matrix.csv`（B1/B3/A3）；`relation-keys.md` +
  `relation-keys.samples.json`（C3/C4；`capture_relation_keys.py` 实跑：画布边
  `relation:SUPPLIER#SUPPLIES#PURCHASE_ORDER`、C1 投影键 `semantic_relation:…`、文档关联四元组 / 投影键、
  草稿 201 + 重读 200）。

## 3. 性能与内存基线（`layout-perf.csv`）

- **后端**（`scope=backend_api`；真实 PG `qa_metadata_test_v152_c2` + 进程内完整 ASGI 链路；
  `ENABLE_KNOWLEDGE_DRAFT=false`；`layout-perf-backend.csv` 原始）：

| 档 | 节点 / 边 | 全量 warm | 全量 `peak_python_alloc` | 局部展开 warm（返回 12 节点 / 20 边） | 局部展开 `peak` |
|---|---|---|---|---|---|
| 200 | 200 / 209 | 54.54 ms | 7.322 MB | 52.94 ms | 1.657 MB |
| 1000 | 1000 / 1009 | 262.18 ms | 7.248 MB | 199.25 ms | 6.924 MB |
| 3000 | 3000 / 3009 | 714.55 ms | 21.763 MB | 523.76 ms | 21.199 MB |

  - 首次调用（cold）含预热抖动：200 档 844.74 ms / 1000 档 203.33 ms / 3000 档 596.11 ms；
    响应体 3000 档全量 1 506 784 B（≈1.44 MB）vs 局部展开 7 700 B（≈7.5 KB）；
    Python 堆峰值 3000 档 21.763 MB（见 CSV `response_bytes` / `peak_memory_mb`）。
  - 说明：局部展开在加载可见集合后做邻域过滤 ⇒ 响应体与前端渲染显著缩小，但后端查询仍接近全量
    （3000 档 warm 0.52s vs 0.71s）；按邻域下推查询列为后续优化（`design.md §2.2`）。

- **真实浏览器**（`scope=frontend_browser`；Chromium headless + Vite dev + 浏览器层 mock 数据；
  `layout-perf-browser.csv` 原始；JS 堆 = `performance.memory.usedJSHeapSize`）：

| 档 | 列表首屏（10 行） | 画布全量渲染 | 局部展开（focus depth=1，返回 1 节点） | JS 堆 |
|---|---|---|---|---|
| 200 | 2 ms | 44 ms | 48 ms | 64.8 MB |
| 1000 | 4 ms | 78 ms | 84 ms | 68.9 MB |
| 3000 | 3 ms | 155 ms | 186 ms | 77.6 MB |

  - JS 堆为视图切换后进程 usedJSHeapSize（图数据在页签挂载时已取回 ⇒ 切换视图增量小于 0.1 MB 舍入）；
  - 浏览器数据基于 mock API，**不是**真实后端端到端耗时；真实后端联调测保留待验（§4）。

## 4. 未跑 / 跳过 / 待验（单列）

| 项 | 状态 | 原因 / 复跑条件 |
|---|---|---|
| 全量 unit / integration 门禁 | 未跑 | `Harness/rules/测试规范.md` 禁止本地全量当门禁；CI 分片执行 |
| 生产环境 / 生产迁移 / 权限演练 | 未跑 | 本批不放行生产；未连生产库 |
| 真实后端 + 真实浏览器端到端 | 待验 | 本包浏览器走查用浏览器层 mock 数据；发版窗口由发布负责人在隔离后端 + 真实浏览器按 e2e 路径复跑 |
| `test_ontology_api.py` 等 Milvus 依赖用例 | 未跑 | 本机 Milvus 未建 `qa_v152_c2` 库；本包改动不涉 Milvus，如需跑先建库后复跑 |
| C1 / C3 / C4 跨包实机联调回执 | 待联 | 协作方未就绪 / 未回复；按 `canvas-roundtrip.md §5` 同一业务样本复跑 |
| 大图按邻域下推 SQL 优化 | 登记后续 | 当前局部展开后端仍全量扫描；见 §3 实测 |

## 5. 纪律自查

| 项 | 状态 |
|---|---|
| 未碰 5433 生产库 / 独立测试库带包标识 | ✅ `qa_metadata_test_v152_c2`@5434 |
| 零迁移 / 未改已执行迁移 | ✅ head `0233` |
| 未新增 / 未改路由守卫登记与开关表 | ✅ 无新路由 / 新开关 |
| 未改 `baseline.csv` | ✅ 新增 integration 文件 1 个已登记交 B5 |
| 未 push / 未开 PR / 未合并 / 未部署 | ✅ 仅本地提交 |
| 未代签 G1～G5 / 未知写 unknown | ✅ 生产数字与真实后端浏览器联测标待验 |
| 无删除历史 / 无 skip / 无 xfail | ✅ `12 passed` 无 skip |
| 不改其他线契约（C1/A/B/D） | ✅ 按 C1 契约消费，未改 C1 服务 |
| 采购只读边界 / 不连业务源 | ✅ |
