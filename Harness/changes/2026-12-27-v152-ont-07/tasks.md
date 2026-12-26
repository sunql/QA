# V1.5.2 C2 · ONT-07 任务清单（T01 → Δ → T02～T08）

图例：✅ 完成（附证据）· ⚠️ 部分 / 保留待验 · ❌ 未做（登记）

## T01 · 建立差异表

- [x] 记录实际 HEAD（`a625768c`）、开关（`ENABLE_KNOWLEDGE_DRAFT` 默认 `false`）、隔离环境
  （`qa_metadata_test_v152_c2`@5434 / Neo4j 7688）、迁移头（`0233`）、依赖（C1 / #307 / #286）与角色
  ⇒ `baseline.md §1-2`。
- [x] 对照 §4 逐行标记已满足 / 缺能力 / 缺证据 / 被阻塞并附来源与责任人 ⇒ `baseline.md §3`。

## ONT-07.Δ · 画布关系编辑

- [x] **接关系草稿**：`CREATE_RELATION → SEMANTIC_RELATION / CREATE`，
  `DELETE_RELATION → SEMANTIC_RELATION / DELETE`（C1 `draft-contract.json`，协议 `v152-int02/1.0`）
  ⇒ `design.md §1`、`canvas-roundtrip.md`。
- [x] **局部展开**：`GET /ontology/canvas?focus=<key|code>&depth=0..3`（邻域 BFS，全量规模保留在
  `totalNodeCount/totalEdgeCount`；未知 / 不可见聚焦 409）⇒ `ontology_canvas_service.py::_applyFocus`。
- [x] **布局持久化**：本机按用户隔离的布局偏好（`localStorage` 键 `ont07.canvas.layout.v1:<userId>`），
  与本体定义 / 草稿完全分离 ⇒ `frontend/src/utils/canvasLayout.ts`、`CanvasTab.tsx`。
- [x] **撤销重做**：待保存编辑队列撤销 / 重做（内存栈）；既有连线「撤销连线」落 DELETE 草稿
  ⇒ `CanvasEditPanel.tsx`、`CanvasTab.tsx`。
- [x] 核查类型 / 责任部门 / 责任人分组与「未知标待维护」：复用既有卡片服务（`missingFieldsOf`），
  补未知部门 / 未知责任人 / 空类型 + 同名异码回归 ⇒ `test_v152_ont_07_canvas.py`。
- [x] 补只读用户写按钮限制：非 admin 不渲染提交草稿 / 添加关系 / 撤销连线 / 撤销重做；
  后端 `requireAdmin` 兜底 ⇒ `ontologyCanvasTab.test.tsx`、`ont07_canvas.spec.ts`、集成测试 403。
- [x] 实际请求与失败响应样例：`canvas-roundtrip.samples.json`（真实 PG + 完整 API 链路抓取）
  + `ont07_canvas.spec.ts` 网络请求断言；未用模拟成功替代外部证据。

## T02 · 定位断点并先交样例

- [x] 复核 #307 节点知识详情 500（`DocumentCatalog.document_name`）：既有回归用例保留并通过。
- [x] 复核 #286 写保护：画布写面仍 `requireAdmin`；无新增写路由 / 开关。
- [x] 按类型 / 责任部门 / 责任人分组与待维护、同名异码定位：回归 + 新增断言覆盖。
- [x] 交接给 C1 / C3 / C4 的协议版本（`v152-int02/1.0`）与拒绝样例（自环 / 非法类型 / 重复 /
  过期修订 / 目标不存在 / 无权 403 / 未批准发布 409）⇒ `canvas-roundtrip.md`。

## T03 · 增量接入

- [x] 以稳定键（`objectKey` / 三元组）提交 C1 草稿计划；修订冲突：`baseDigest` 过期 ⇒ `STALE_REVISION`
  / 提交被拒；`DELETE` 亦做关系摘要比对 ⇒ `_staleIssues`。
- [x] 局部展开 / 布局偏好 / 撤销重做按最小实现补齐；布局移动不提交业务变更（前端不发送坐标，
  后端不接收坐标）。
- [x] 先写暴露差异的断言（原 `ONT07_EDIT_NOT_DRAFTABLE` 阻断用例改为往返成功 + 拒绝样例），
  再实现最小修复；未改 C1 契约（按 `draft-contract.json` 消费）。

## T04 · 异常与恢复

- [x] 跨视图切换 / 返回 / 搜索 / 重开：统一键、受控筛选与选中状态回归；重读草稿走
  `GET /knowledge-drafts/{draftKey}`。
- [x] 只读账号：界面无写按钮 + 直调 `POST /canvas/drafts` ⇒ 403 且零草稿行。
- [x] 大图分档（200 / 1000 / 3000）首屏耗时与内存：
  - 真实 PG + 完整 ASGI 链路 ⇒ `layout-perf.csv`（`scope=backend_api`）；
  - 真实 Chromium + Vite dev（浏览器层 mock 数据）⇒ `layout-perf.csv`（`scope=frontend_browser`）。
- [x] 关闭编辑（`ENABLE_KNOWLEDGE_DRAFT=false`）仍可阅读列表 / 画布 / 详情，校验零写入可用；
  执行前（读面 200）→ 拒绝时（写面 409、零草稿行）→ 恢复后（开关打开写面 201）三段可核查记录。

## T05 · 完整走查

- [x] `/ontology` → 多视图画布：筛选（搜索 / 维度 / 仅看待维护）、四视图切换、返回详情、同名对象定位。
- [x] 新增关系 → 撤销 → 重做 → 提交草稿 → 重新打开草稿：组件测试 + 真实浏览器（Playwright）走查。
- [x] 模拟陈旧版本：过期 `baseDigest` ⇒ `STALE_REVISION`（校验 / 提交拒绝）。
- [x] 页面走查：从菜单进入（二级导航）、直接链接、刷新、窄屏（480px）、键盘（Enter 选中 SVG 节点）
  ⇒ `frontend/e2e/ont07_canvas.spec.ts`（4 passed）。
- [x] 保存后离开重进、网络响应核对：Playwright 记录草稿 POST 请求体并断言；后端真实链路用例断言
  重读结构与生效表零改动。

## T06 · 执行场景回归

- [x] 九行逐条（C01–C09）见 `tasks.md §C01-C09` 与 `verification.md §2`。
- [x] 重点验证退出条件：**画布新增语义关系可重开草稿，未批准不生效**（`OntologyRelation` 计数 0，
  未批准发布 409 `DRAFT_NOT_APPROVED`），**无权入口不可写**（403 + 零草稿行）。
- [x] 缺实例 / 身份 / 批准记录分别登记（见 `summary.md §4`）。

## T07 · 跨包联验

- [x] 交付 `canvas-roundtrip.md`、`layout-perf.csv`（含协议版本、映射、拒绝样例、实测基线）。
- [x] 独立验证完成（真实 PG + 真实 Chromium 走查）；向 C1 / C3 / C4 的接收回执：协作方本轮未回复 ⇒
  保留「待联」，不代签；复跑条件见 `canvas-roundtrip.md §5`。

## T08 · 回退与移交

- [x] 同一键不串选（按 `objectKey`，同名不同码区分）；返回保留筛选（受控状态）；布局修改不写业务关系；
  过期修订拒绝。
- [x] 真实浏览器首屏 / 内存 / 大图交互：见 `layout-perf.csv`（`frontend_browser` 行）与 e2e；
  只读回退（关闭草稿开关 → 只读可用、写面 409）。
- [x] 关闭画布编辑：保留列表及独立布局偏好（本机存储独立于草稿开关）；越权 / 泄露 / 业务写入立即停止路径
  ⇒ 403 / 409 + 零写入断言。
- [x] 不可用依赖保留待验，不修改测试门槛（见 `summary.md §4`）。

## R3 · 有效期统一裁决（APP-02 增补总控划归 C2 唯一主责）

- [x] 对照 `boundary-decision.md` 与 `relation_validity.py`：现行 `VALIDITY_END_IS_INCLUSIVE=False`
  （左闭右开）；固定时区 `Asia/Shanghai`（UTC+8）与秒级精度，记录文档 / 关联在起点前、起点、
  终点前、终点、终点后的实际值 ⇒ `boundary-matrix.csv`（16 行，五面 `all_surfaces_consistent=true`）。
- [x] 签认前**沿用现行左闭右开、不改历史**；未改 `VALIDITY_END_IS_INCLUSIVE` / 公共判定 / 查询 /
  缓存；旧 C02/C09 原两项保持**待验**。
- [x] 同一版本下**画布 / 查询 / 推荐（对象知识正式依据）/ 问答 / 引用**一致：画布节点详情补
  `validityAt` 可选参数并复用同一有效期 / 文档闸；覆盖无截止、重叠（写 API 409 `RELATION_VALIDITY_OVERLAP`、
  草稿预检同码、接续 201）、时区换算（naive 19:00→11:00Z 生效 / 21:00→13:00Z 过期）与草稿不生效
  （`DOCUMENT_RELATION` 窗口变更草稿未发布 ⇒ 失效面仍按旧窗口）⇒ `test_v152_ont_07_validity.py`。
- [x] 交 B1 / B3 / A3：`r3-validity.md` + `boundary-matrix.csv`。
- [x] 交 C3 / C4：稳定关系键与回读样本 ⇒ `relation-keys.md` + `relation-keys.samples.json`。

## C01–C09 对应（逐项）

| 编号 | 对应实现 / 测试 | 结论（详见 `verification.md`） |
|---|---|---|
| C01 | 分组复用卡片服务；`test_canvas_groups_pending_maintenance_and_same_name_distinct_codes`；`ontologyCanvasTab.test.tsx` | 通过（隔离环境） |
| C02 | 筛选受控；受限对象连边消失；既有 `test_canvas_hides_restricted_...` 回归 | 通过（复用 + 回归） |
| C03 | 语义关系两条路径草稿往返 `test_canvas_two_paths_semantic_relations_...`；未批准 409；生效表计数 0 | 通过（隔离环境） |
| C04 | 布局偏好 `canvasLayout.test.ts` + e2e；`DELETE_RELATION` 草稿 `test_canvas_delete_relation_draft_...` | 通过（隔离环境） |
| C05 | 既有四类拦截 + 自环 / 非法类型断言 | 通过（复用 + 回归） |
| C06 | 只读 403 + 零写入；局部展开 `test_canvas_partial_expansion_...`；`layout-perf.csv` | 通过（隔离环境；生产 / 真实后端浏览器待验） |
| C07 | 关开关读面可用 / 写面 409 零写入 `test_canvas_reads_and_validate_remain_when_draft_flag_closed` | 通过（复用 + 回归） |
| C08 | 关编辑保留只读 + 布局偏好独立；回退清单 `rollback.md` | 通过（隔离环境） |
| C09 | 同名异码跨视图定位 + DELETE 仅草稿（生效版不变、不误删） | 通过（隔离环境） |
