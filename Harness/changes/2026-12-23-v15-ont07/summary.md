# V1.5 ONT-07 · 本体可视化建模与多视图 —— 结论

- **包**：ONT-07（V1.5.1 · C 线 · 知识与本体）
- **日期**：2026-12-23
- **分支 / 工作区**：`feat/v15-ont07` / `.worktrees/v152-c`
- **基线 HEAD**：`8d4cd0bd`（= 派单时的 `origin/main`）
- **状态**：**已实现 + 已本地提交**；**未 push / 未开 PR / 未合并 / 未部署**；
  **未放行生产**；**未代签 G1～G5**；**零迁移**（**未占 0229**）。

## 1. 做了什么（一句话）

**给本体加了一块「画布」**：列表 / 卡片 / 层级树 / 画布四个视图指向**同一个对象**
（**同一把 `objectKey`**）⇒ 跨视图选中、定位、撤销连线都按这把键走（不再靠
显示名匹配）；画布上的编辑**只落 INT-02 草稿**（生效版发布前**一个字都不变**），
写前校验与 ONT-09 模板预检**同一套问题码**；只读画布对**所有登录用户**开放，
业务对象按 P0-01 目录范围收窄（受限对象**连节点带边一起消失**）。

## 2. 关键设计（三条不可让步的口径）

1. **同一把对象键** ⇒ 跨视图定位不靠显示名；键用**稳定编码**（不是数据库 id）
   ⇒ 同一对象在两个环境里对得上；前后端**各一份实现、逐条对齐**。
2. **写只落草稿** ⇒ 生效版在发布前**结构性**不变（隔离是结构性的，不是约定）。
3. **可见集合口径不复制** ⇒ 画布与既有视图**同一份**数据源（本体类读开放 /
   业务对象按目录范围 / 分组键与待维护标记复用卡片视图同一函数）。

## 3. 交付物清单

| 类别 | 路径 |
|---|---|
| 统一对象标识 | `backend/app/services/ontology_object_key.py`（136 行）<br>`frontend/src/utils/ontologyObjectKey.ts`（104 行） |
| 画布读模型 | `backend/app/services/ontology_canvas_service.py`（642 行）<br>`backend/app/services/ontology_canvas_detail_service.py`（230 行，节点详情） |
| 写前校验 + 草稿计划 | `backend/app/services/ontology_canvas_edit_service.py`（508 行） |
| API | `backend/app/api/v1/ontology_canvas.py`（371 行，7 个端点）<br>`backend/app/schemas/ontology_canvas.py`（242 行） |
| 接线 | `backend/app/main.py` + `backend/app/tests/_testapp.py`（挂 `ontology_canvas.router`，依赖 `mustChangePasswordGuard` + `rateLimitDep` + `getDataAccessScope`） |
| 共享服务修复 | `backend/app/services/ontology_class_grouping_service.py`（frozen dataclass 原地赋值 ⇒ 500） |
| 前端 | `frontend/src/types/ontologyCanvas.ts`（207）<br>`frontend/src/api/ontologyCanvas.ts`（99）<br>`frontend/src/components/ontology/CanvasTab.tsx`（587）<br>`frontend/src/pages/OntologyPage.tsx`（挂页签）<br>`frontend/src/i18n/{zh-CN,en-US}.ts`（双语键） |
| 测试 | `backend/app/tests/integration/test_v15_ont_07_canvas.py`（6 用例）<br>`backend/app/tests/integration/test_governance_write_route_auth.py`（登记 6 条画布路由）<br>`frontend/src/tests/ontologyObjectKey.test.ts`（4）<br>`frontend/src/tests/ontologyCanvasApi.test.ts`（4）<br>`frontend/src/tests/ontologyCanvasTab.test.tsx`（5） |
| 归档 | `Harness/changes/2026-12-23-v15-ont07/`（六件套 + `HANDOVER.md`） |

## 4. 八条验收的结论

见 `verification.md §2` 的逐条举证表。摘要：

| 验收 | 结论 | 证据 |
|---|---|---|
| **C01** 多视图同对象可定位 + 三维度分组 + 待维护 | ✅ | 四视图同一把 `objectKey`；分组键与待维护口径**复用卡片视图同一函数** |
| **C02** 筛选保留位置 + 无权节点与边不可见 | ✅ | reader 画布**无**受限对象节点**也无** `BINDING` 边 |
| **C03** 两条业务路径建 / 存 / 重开，发布前不影响运行 | ⚠️ **部分** | ✅ **供应商→订单→明细→收货 / 供应商→合同→条款 两条路径可建可存可重开**，结构逐条一致且**生效版不变**；❌ **语义关系连线不可落草稿**（INT-02 契约未覆盖关系 ⇒ 409 `ONT07_EDIT_NOT_DRAFTABLE`） |
| **C04** 移动 / 撤销 / 刷新布局 | ⚠️ **部分** | ✅ 画布**只读** ⇒ 移动不改本体定义；确定性网格布局；❌ **局部展开 / 撤销重做 / 布局偏好存储未实现** |
| **C05** 四类拦截 + 合法业务环保留 | ✅ | 继承环 / 缺失引用 / 重复边 / 过期修订**全拦**；合法业务环 `ok=True` |
| **C06** 只读身份拒写 + 规模 / 首屏 / 内存 | ⚠️ **部分** | ✅ 403 + 零写入；✅ 后端实测 305 节点 / 299 边 ⇒ 首屏 136.6 ms、热 17.7 ms；❌ **前端首屏 / 内存 = `unknown`**（本环境无浏览器） |
| **C07** 权限不足 / 依赖不可用 | ✅ | 403（权限）/ 409（草稿层关）；**未知状态不当作成功**（断言草稿表计数 == 0） |
| **C08** 关闭画布编辑、保留列表 | ⚠️ **部分** | ✅ 关草稿层 ⇒ 写面 409，**只读画布 / 列表 / 树 / 详情 / 校验仍在**；❌ 无布局偏好存储 ⇒ 无可保留项 |

## 5. 未覆盖 / 越线项（**如实登记**）

| 项 | 归属 | 说明 |
|---|---|---|
| **语义关系连线落草稿** | **主控裁决**（INT-02 契约变更） | INT-02 草稿类型只覆盖「类 / 属性」⇒ 本包**不新造类型**（那会改 INT-02 契约）⇒ 409 明确报出。**复跑条件**：INT-02 扩展关系类草稿类型后，放开 `planDraft` 的 blocked 分支 + 重跑 `test_canvas_relation_save_...` |
| **局部展开 / 撤销重做 / 布局偏好独立存储** | 本包后续 | 本包画布是**只读呈现 + 表单式编辑**（选节点 → 选新父类 → 预览 → 提交草稿），**不做拖放**；布局用**确定性网格**（可复现），**不存偏好** |
| **前端首屏耗时 / 内存基线 / 多视图录屏** | 发布负责人（发版窗口） | 本环境**无浏览器** ⇒ `unknown`（**不把 jsdom 数字当实测**） |
| **大图（1k / 5k / 10k 节点）分档实测** | 发布负责人 | 只实测了 305 节点档 |
| **分组服务的回归用例未加** | 本包后续 | 本包**修**了 `groupByOwner` 的 frozen 崩溃（真实 500）但**未补**专门的回归用例 ⇒ 建议回补 |
| **画布专属开关** | — | **未新增** `ENABLE_*` 开关 ⇒ `test_feature_flags_two_state` 无需登记；写面开关**沿用** `ENABLE_KNOWLEDGE_DRAFT`（INT-02） |

## 6. 交出去的**接口需求**（需主控裁决 / 下游接线）

1. **给主控**：语义关系连线是否扩展 INT-02 草稿类型（见 §5 第 1 行）。
   本包**只登记不改**。
2. **给 ONT-08**（AI 辅助本体建模）：**共用画布定位** ⇒ 直接用
   `ontology_object_key` 的键 + `GET /api/v1/ontology/canvas`（节点 / 边）
   ⇒ AI 建议落到画布上同一对象。
3. **给 ONT-09**（行业模板 / 批量导入导出）：**共用校验器** ⇒ 画布编辑已把编辑
   **转成模板形状**后交给 `finalizeTemplate` ⇒ 两个入口**同一套问题码**
   （`CYCLIC_INHERITANCE` / `MISSING_REFERENCE` / `DUPLICATE_CODE`）⇒ 前端一套
   提示文案。ONT-09 若新增草稿类型，画布侧只需放开 blocked 分支。
4. **给 B 线（INT-08）**：**本包新增 1 个 integration 测试文件 ⇒ 需重算 CI 基线**
   （见 §7）。
5. **给 D 线**：画布写面已按 #286 的口径收 **admin**（`POST /canvas/drafts`
   `requireAdmin`）；只读面**不收 admin**（本体类读开放）⇒ **无需 D 线改动**。
6. **给发布负责人**：开关 `ENABLE_KNOWLEDGE_DRAFT` **默认关** ⇒ 画布**写面默认
   不可用**（只读画布可用）⇒ 上线前需显式打开才可写。

## 7. CI 基线

- **未修改** `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv`。
- **本包新增 integration 文件清单（1 个）**：
  - `backend/app/tests/integration/test_v15_ont_07_canvas.py`
- ⇒ **需重算基线**（integration 分片按**排序后下标 mod 4** 切 ⇒ 新增文件会
  使其后所有文件归属轮转一位）⇒ 交 **B 线 INT-08** 在本批全部新增文件合并后
  **统一重算一次**（本包**不自行调分片**）。
- 前端新增 3 个测试文件 ⇒ 前端**不分片** ⇒ 不影响基线。
- `unit/` 分片是**路径 sha256 哈希** ⇒ 本包**未新增** unit 文件 ⇒ 不需重算。

## 8. 验证摘要（详见 `verification.md`）

| 项 | 命令 | 结果 |
|---|---|---|
| 本包 + 相邻回归（12 个文件） | `pytest -q -p no:randomly <12 files>` | **247 passed** · 退出码 0 · 284.09s |
| 前端类型检查 | `npx tsc -b` | 退出码 0 |
| 前端构建 | `npm run build` | 退出码 0 |
| 前端全量 | `npx vitest run` | **330 files / 3239 tests 全绿** · 退出码 0 |
| ruff（改动文件） | `ruff check` | 新增文件 0 error（`B008` 为 `api/` 全仓既有债） |
| 规模 / 首屏（后端 305 节点 / 299 边） | 临时基准脚本 | 首屏 **136.6 ms** / 热 **17.7 ms** / 详情 **11.2 ms** / **156 KB** |
| 前端首屏 / 内存 / 录屏 | — | **`unknown`**（本环境无浏览器） |

## 9. 纪律自查

| 项 | 状态 |
|---|---|
| 未改 `baseline.csv` | ✅（登记「需重算」+ 文件清单） |
| 零迁移（未占 0229） | ✅ |
| 未触碰生产 | ✅（无部署、无发版、无生产连接） |
| 未代签 G1～G5 | ✅ |
| 数字未知写 `unknown` | ✅（前端首屏 / 内存 / 录屏 / 生产演练） |
| 未用删除历史 / 关闭测试规避问题 | ✅（无 `skip` / `xfail`；未删任何用例） |
| 未修改其他线的契约 | ✅（共享服务只改**不可变写法**，行为等价） |
| 采购只读边界 | ✅（本包不连任何业务源） |
| 未 push / 未开 PR / 未合并 | ✅（仅本地 commit） |
