# V1.5 ONT-07 · 验收证据

- **包**：ONT-07（V1.5.1 · C 线）
- **日期**：2026-12-23
- **分支 / 工作区**：`feat/v15-ont07` / `.worktrees/v152-c`
- **基线 HEAD**：`8d4cd0bd`
- **提交**：`127b9e29` · `d2836d30` · `49aa1345` · `df760d74` · `b6d2aac4`
- **环境**：PG `qa_metadata_test_v152c`@5434 / Neo4j 7688 / Milvus `qa_v152c`@19531
- **迁移**：**零迁移**

## 0. 基线（改动前）

`127b9e29` + `d2836d30` 交接时，**5 个 ONT-07 用例全红**（真实缺陷清单）：

| # | 现象 | 归因 |
|---|---|---|
| 1 | admin 图里没有 `object:RESTRICTED_OBJECT` | **实现缺陷**：业务对象节点用「类 id → **父类**编码」的映射回查**头类** ⇒ 头类无父类 ⇒ 节点与绑定边**整体消失** |
| 2 | 分组断言 `{None,'Transaction'} == {'Transaction'}` 失败 | **断言缺陷**：本体类**读开放** ⇒ 必然还有别的活类（组键 `None` = 「待维护对象类型」）⇒ 集合相等**永不成立** |
| 3 | `POST /validate` 500 | **实现缺陷**：`affectedEdgeKeys` **未实现** ⇒ `AttributeError` |
| 4 | `POST /drafts` 返回 409 `ONT07_DRAFT_DISABLED` | **环境/开关**：草稿层默认关（**产品行为正确**）⇒ 测试须显式打开 |
| 5 | 关联保存 409 响应体 `detail` 为 `None` | **契约缺陷**：错误码只在文案前缀里 ⇒ 前端无法结构化分流 |

## 1. 本包测试

### 1.1 集成（真实 PG + 完整 API 链路）

文件：`backend/app/tests/integration/test_v15_ont_07_canvas.py`（**6 用例**）

| 用例 | 覆盖 |
|---|---|
| `test_canvas_uses_stable_keys_and_filters_disconnected_edges` | C01 / C02：四视图同一把键、搜索过滤后不留悬边、三维度分组、节点详情（属性键 + `baseDigest` 64 位） |
| `test_canvas_hides_restricted_business_objects_and_their_edges` | C02 / C06：admin 可见 `object:RESTRICTED_OBJECT` + `BINDING` 边；**reader 完全不可见**（连边一起消失） |
| `test_canvas_rejects_cycle_missing_parent_duplicate_and_stale_revision` | C05：四类拦截 + **合法业务环不被拦** + 受影响边集合（同一把边键） |
| `test_canvas_draft_save_is_admin_only_and_does_not_change_effective_model` | C03 / C06 / C07：只读身份 403 且零写入；admin 落 INT-02 草稿；**重开**草稿结构一致；**生效父类未变** |
| `test_canvas_relation_save_reports_int02_contract_blocker_without_writes` | C03 / C07：语义关系连线 ⇒ 409 `ONT07_EDIT_NOT_DRAFTABLE` 且**零写入** |
| `test_canvas_two_business_paths_can_be_built_saved_and_reopened` | **C03**：供应商→订单→明细→收货 / 供应商→合同→条款 **两条路径可建、可存、可重开**，结构一致且**发布前不影响运行** |

### 1.2 前端（vitest）

| 文件 | 用例 | 覆盖 |
|---|---|---|
| `frontend/src/tests/ontologyObjectKey.test.ts` | 4 | 统一对象键形状 / 取种类与编码 / 同名可区分 |
| `frontend/src/tests/ontologyCanvasApi.test.ts` | 4 | 7 个端点的**路径与参数**（错一个就是静默取错数据源）+ 错误码前缀解析 |
| `frontend/src/tests/ontologyCanvasTab.test.tsx` | 5 | 四视图切换、跨视图选中、影响预览（零写入）、**非 admin 无草稿入口**、admin 走草稿端点 |

## 2. 验收矩阵逐条举证

| 编号 | 断言 | 期望 / 实际 | 证据 |
|---|---|---|---|
| **C01** | 按类型 / 责任部门 / 责任人切换；同对象可定位；缺属性或责任信息显示待维护 | ✅ 一致 | 后端：三维度分组键来自卡片视图同一函数；断言用**子集**（读开放 ⇒ 不可能集合相等）；前端：四视图同一把 `objectKey`（`ontologyCanvasTab.test.tsx`） |
| **C02** | 带筛选打开对象后返回保留位置；无权节点和相关边均不可见 | ✅ 一致 | 筛选状态为受控状态、选中对象经 `selectedObjectKey` 回传；reader 画布**无**受限对象节点**也无** `BINDING` 边（`test_canvas_hides_restricted_...`） |
| **C03** | 建立供应商到订单、合同两条路径并重开；结构一致，发布前不影响运行 | ⚠️ **部分** | ✅ **两条业务路径（供应商→订单→明细→收货 / 供应商→合同→条款）可建、可存、可重开**，4 条层级边的目标与新父类**逐条一致**，**生效父类一个都没变**（`test_canvas_two_business_paths_...`）；❌ **语义关系连线不可落草稿** ⇒ 409 `ONT07_EDIT_NOT_DRAFTABLE`（INT-02 契约未覆盖关系 ⇒ **需主控裁决**，本包不新造类型） |
| **C04** | 移动节点、撤销关系、刷新布局；移动不修改本体定义，撤销不误删其他对象 | ⚠️ **部分** | ✅ 画布**只读** ⇒ 移动不可能改本体定义；确定性网格布局（位置可复现）；❌ **局部展开 / 撤销重做 / 布局偏好存储未实现**（登记为缺口） |
| **C05** | 过期父类、继承环、重复边、合法业务环；前三项拒绝，合法关系按规则保留 | ✅ 一致 | 四类负例全拦（`CYCLIC_INHERITANCE` / `MISSING_REFERENCE` / `DUPLICATE_CODE` / `STALE_REVISION`）+ **合法业务环 `ok=True`**（关系环不是继承环 ⇒ 只查继承环） |
| **C06** | 只读身份直调保存并测大图局部展开；服务端拒写，记录节点边数、首屏耗时与内存基线 | ⚠️ **部分** | ✅ 只读身份 `POST /drafts` ⇒ **403** + 零写入；✅ 服务端拒写（生效表零改动）；✅ 后端规模 / 首屏实测（§4）；❌ **前端首屏 / 内存 = unknown**（本环境无浏览器）；❌ **大图局部展开未实现** |
| **C07** | 权限不足或依赖不可用时重复首个相关场景；拒绝或报待验，不扩权，不把未知当成功 | ✅ 一致 | 权限不足 ⇒ 403；依赖不可用（草稿层关）⇒ 409 `ONT07_DRAFT_DISABLED`；**未知状态不当作成功**（草稿未落库时断言 `KnowledgeDraftChange` 计数 == 0） |
| **C08** | 关闭画布编辑，保留列表及独立的布局偏好；恢复后重跑关键正反例 | ⚠️ **部分** | ✅ 关草稿层 ⇒ 写面 409、**只读画布 / 列表 / 树 / 详情 / 校验仍在**；✅ 回退清单见 `rollback.md §3`；❌ **布局偏好独立存储未实现**（⇒ 无「保留布局偏好」可验） |

## 3. 回归（真实 PostgreSQL + 完整 API 链路）

```bash
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152c"
export TEST_NEO4J_URI=bolt://localhost:7688 MILVUS_TEST_DB_NAME=qa_v152c MILVUS_URI=http://127.0.0.1:19531
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_ont_07_canvas.py \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/unit/test_feature_flags_two_state.py \
  app/tests/integration/test_ontology_class_grouping.py \
  app/tests/integration/test_ontology_class_grouping_acceptance.py \
  app/tests/integration/test_v15_ont_09_template_preview.py \
  app/tests/unit/test_v15_ont_09_templates.py \
  app/tests/integration/test_ontology_api.py \
  app/tests/integration/test_v15_int02_draft.py \
  app/tests/integration/test_ontology_join_api.py \
  app/tests/integration/test_ontology_relation_api.py \
  app/tests/integration/test_class_restore.py
```

**结果：247 passed（12 个文件）· 退出码 0 · 284.09s**（真实 PG + 完整 API 链路）

| 分组 | 文件 | 结果 |
|---|---|---|
| 本包 | `test_v15_ont_07_canvas.py` | 6 passed |
| 守卫登记 | `test_governance_write_route_auth.py` + `test_feature_flags_two_state.py` | 101 passed（含**新增** 6 条画布路由断言：1 写 + 5 读） |
| 相邻本体 | `test_ontology_class_grouping{,_acceptance}.py` | 与既有卡片视图同口径（**共享服务改动已回归**） |
| ONT-09 校验器 | `test_v15_ont_09_template_preview.py` + `test_v15_ont_09_templates.py` | 与画布**共用校验器** ⇒ 互为回归 |
| 本体 CRUD / 草稿 | `test_ontology_api.py` + `test_v15_int02_draft.py` + `test_ontology_join_api.py` + `test_ontology_relation_api.py` + `test_class_restore.py` | 97 passed（INT-02 草稿 + #286 收 admin 的写面**未回归**） |

⚠️ **首跑 2 红**（`test_ontology_api.py::testSyncMissingEmbeddings` /
`…WithClassAndPropertySameId`）⇒ 根因是本机 Milvus **缺 `qa_v152c` 库**
（`database not found`）⇒ 建库后复跑**全绿** ⇒ **环境问题，非本包回归**。

## 4. 规模与首屏实测

⚠️ **后端**实测（真实 PG + 完整 API 链路；临时基准脚本，跑完即删）：

| 规模 | 首屏（首次调用，含连接与查询预热） | 二次调用（热） | 节点详情 | 响应体 |
|---|---|---|---|---|
| **305 节点 / 299 边**（300 类 + 300 属性 + 299 关系 + 5 种子类） | **136.6 ms** | **17.7 ms** | **11.2 ms** | **159 489 B（≈156 KB）** |

⚠️ **前端首屏耗时 / 内存基线 = `unknown`**：本环境**无浏览器**（jsdom 只跑组件级）
⇒ 首屏 / 内存 / 录屏三项**未执行**，按纪律写 `unknown`，**不把 jsdom 数字当实测**。
⇒ 待发版窗口由发布负责人在真实浏览器执行并回填。

⚠️ **大图局部展开**未实现 ⇒ 「大图首屏」的分档实测（1k / 5k / 10k 节点）**未做**。

## 5. 前端验证

```bash
cd frontend
npx tsc -b                 # 退出码 0
npm run build              # 退出码 0
npx vitest run             # 退出码 0 —— 330 files / 3239 tests 全绿
```

- `npx tsc -b`：**exit 0**（`strict` + 无 `any` + 不用 `.at()`）。
- `npm run build`：**exit 0**（vite 构建成功）。
- `npx vitest run`：**330 个测试文件 / 3238 条用例全绿**（新增 3 个文件 / 13 条用例）。
- ⚠️ `npm run lint` **不可用**（仓内**无** `eslint.config.*` ⇒ ESLint 10 报错）
  ⇒ 静态检查以 `tsc -b` 为准。
- ⚠️ 首轮全量跑有 **1 条偶发红**（`上海纳特汽车标准件有限公司` 相关用例，
  jsdom + 并行负载下的超时）⇒ 复跑全绿 ⇒ **负载抖动**，非本包引入
  （本包未触碰该页）。

## 6. 静态检查（ruff，只查改动文件）

```bash
cd backend && .venv/bin/python -m ruff check --output-format=concise \
  app/services/ontology_canvas_service.py \
  app/services/ontology_canvas_detail_service.py \
  app/services/ontology_canvas_edit_service.py \
  app/services/ontology_object_key.py \
  app/api/v1/ontology_canvas.py \
  app/schemas/ontology_canvas.py \
  app/tests/integration/test_v15_ont_07_canvas.py
```

- 本包**新增**文件：**0 error**（除 `api/` 目录**全仓既有**的 `B008`
  —— FastAPI `Depends(...)` 默认值的标准写法，`app/api/v1/ontology.py` 等
  既有文件同样命中 ⇒ **既有债**，非本包引入）。
- `ontology_class_grouping_service.py`：本包**只改**两处不可变写法 ⇒
  该文件其余 ruff 提示（`I001` / `UP035` / `F401`）为**既有债**，本包**未顺手改**
  （避免触碰无关行）。

## 7. 真实缺陷修复（**共享服务**，非 ONT-07 引入）

`ontology_class_grouping_service.groupByOwner` 里 ``_Group`` 是
**frozen dataclass**，却被原地赋值 ``label`` ⇒ **同一部门的第 2 张卡片**
必抛 `FrozenInstanceError`（⇒ 卡片视图 / 画布按部门或按责任人分组时 500）。
触发条件：组标签为 `None`（组织 / 用户未建立）⇒ **必然发生**。
修法：**不可变替换**（新建 `_Group` 换回桶）⇒ 与仓库铁律一致。

⚠️ 该缺陷**先于本包**存在，但**由本包的画布分组路径暴露**（画布复用同一函数）。
本包定点修复并登记；建议回补一条针对分组服务的回归用例（**未加** ⇒ 登记为
本包的后续项）。

## 8. 纪律自查

| 项 | 状态 |
|---|---|
| 未改 `baseline.csv` | ✅（新增 1 个 integration 文件 ⇒ **需重算基线**，见 `summary.md §7`） |
| 零迁移 | ✅（**未占 0229**） |
| 未触碰生产 | ✅（无部署、无发版、无生产连接；只跑 `qa_metadata_test_v152c`） |
| 未代签 G1～G5 | ✅ |
| 数字未知写 `unknown` | ✅（前端首屏 / 内存 / 录屏 / 生产演练 = `unknown`） |
| 未用删除历史 / 关闭测试规避问题 | ✅（无 `skip` / `xfail`；未删任何用例） |
| 未修改其他线的契约 | ✅（共享服务只改不可变写法，行为等价） |
| 未 push / 未开 PR / 未合并 | ✅（仅本地 commit） |

## 9. 提交清单

| 提交 | 内容 |
|---|---|
| `127b9e29` | 画布服务层 + API 层 + 集成测试（5 用例）+ 接线（`main.py` / `_testapp.py`） |
| `d2836d30` | 修 `await` 误用（`execute().scalars()`）；断言对齐「本体类读开放」；补 `HANDOVER.md` |
| `49aa1345` | 修业务对象节点缺失（头类回查用**自身**编码）；补 `affectedEdgeKeys`；草稿开关与 409 结构化码；分组服务 frozen 崩溃修复；守卫登记 |
| `df760d74` | 前端多视图画布（类型 / API 客户端 / 组件 / 页签 / i18n / 3 个测试文件） |
| `b6d2aac4` | 拆分画布节点详情（服务文件 811 行 ⇒ 642 + 230，均 < 800） |
