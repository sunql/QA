# D03 · ONT-02 —— 验证记录

2026-12-16 ｜ 包号 **D03 · ONT-02** ｜ 基线 SHA `12699c55` ｜ 分支 `feat/v13-d03-ont-02`

> 记录**实际跑过的命令**与**退出码**。**未执行的项一律标注「未执行 + 原因 + 复跑命令」**，
> 不生成冒充实测的空报表（任务书第 5 节）。

## 0. 环境别名（复跑时照抄）

```bash
# 后端（隔离 PG + 隔离 Milvus 逻辑库 + 隔离 Neo4j）
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:<pw>@localhost:5433/qa_metadata_test_v13d03"
export MILVUS_TEST_DB_NAME=qa_v13d03          # 不 drop default 库
export TEST_NEO4J_URI=bolt://localhost:7688    # 不碰 7687 生产实例
# 前端
cd frontend && npm ci
```

⚠️ 本机同一时间只允许一条线跑 pytest；本包所有 pytest 批次**串行**执行。

---

## 0.1 当前提交状态复跑确认（2026-12-16 22:2x，HEAD `d0bd4704`）

上一位执行者在 `d0bd4704` 提交代码后归档，本次接管后**在当前工作区状态原样复跑**，全部退出码为 0：

| # | 命令 | 结果 | 退出码 |
|---|---|---|---|
| R-F1 | `cd frontend && npm run test -- src/tests/V13D03OntologyClassDetail.test.tsx src/tests/ClassTabAuthorizedView.test.tsx src/tests/OntologyClassCard.test.tsx src/tests/OntologyPage.test.tsx src/tests/OntologyPageExpired.test.tsx --reporter=basic` | **68 passed（5 files）**（= 既有 59 + 本包 9） | **0** |
| R-F2 | `cd frontend && npx tsc -b` | 无输出 | **0** |
| R-F3 | `cd frontend && npm run build` | `✓ built in 4.47s`（仅既有 chunk 体积警告） | **0** |
| R-F4 | `cd frontend && npx playwright test e2e/v13-d03-ontology-class-card.spec.ts --reporter=line` | **1 passed (4.1s)**；重写 `evidence/01..05*.png` | **0** |
| R-B1 | `cd backend && DBURL=$(grep -E '^DATABASE_URL=' .env \| cut -d= -f2-) && TEST_DATABASE_URL="$DBURL" MILVUS_TEST_DB_NAME=qa_v13d03 TEST_NEO4J_URI=bolt://localhost:7688 uv run pytest -q -p no:randomly app/tests/integration/test_ont_02_acceptance.py app/tests/integration/test_ontology_class_grouping.py app/tests/integration/test_ontology_class_grouping_acceptance.py app/tests/integration/test_v13_d03_ont02_read_policy.py app/tests/integration/test_ontology_class_property_write_gate.py` | **51 passed, 17 warnings in 49.67s** | **0** |
| R-G1 | `git diff --check` | 无输出 | **0** |

隔离核对：`backend/.env` 的 `DATABASE_URL` 指向 `qa_metadata_test_v13d03`（5433）；根 conftest 将 `MILVUS_TEST_DB_NAME` 映射到 `MILVUS_DB_NAME`（并有 `milvus_isolation` 守卫），本次用 `qa_v13d03`；`MILVUS_TEST_DB_NAME` 与 `MILVUS_DB_NAME` 均未指向 `default`；Neo4j 走 7688；未连 Oracle；未部署生产。本批 pytest **单次串行**执行（同机另一条线 v13-b01 在用其自有测试库与 Milvus 测试库）。

---

## 1. 任务书起始套件（D03.02 / D03.03 的基线）

任务书第 5 节给的三个套件（**原样复跑，未改动**）：

```bash
uv run pytest -vv -p no:randomly \
  app/tests/integration/test_ont_02_acceptance.py \
  app/tests/integration/test_ontology_class_grouping.py \
  app/tests/integration/test_ontology_class_grouping_acceptance.py
```

⇒ 本包把它与**写闸门**、**本包新增读策略**两个文件合跑（一次批次，退出码可归一）：

| # | 命令 | 结果 | 退出码 |
|---|---|---|---|
| V1 | `uv run pytest -q -p no:randomly app/tests/integration/test_v13_d03_ont02_read_policy.py` | **7 passed**（24.90s） | **0** |
| V2 | `uv run pytest -vv -p no:randomly app/tests/integration/test_ont_02_acceptance.py app/tests/integration/test_ontology_class_grouping.py app/tests/integration/test_ontology_class_grouping_acceptance.py app/tests/integration/test_v13_d03_ont02_read_policy.py app/tests/integration/test_ontology_class_property_write_gate.py` | **51 passed**（67.70s） | **0** |

覆盖对照（任务书第 4 节验收矩阵）：

| 编号 | 要求 | 本轮结果 | 自动化节点 |
|---|---|---|---|
| ONT-02.C01 | 订单头切明细再切供应商，只显示目标类字段 | 复验通过 | `test_ont_02_acceptance.py::TestObjectScope`（V2 内） |
| ONT-02.C02 | 前一对象请求最后才完成，不能覆盖新对象 | 复验通过 | 同上 |
| ONT-02.C03 | 旧页和抽屉查看同一字段：标识、单位、值域一致 | 复验通过 | `::TestFieldIdentity`（V2 内） |
| ONT-02.C04 | 共享字段与直写生效场景；缺少隔离时受控禁写 | 复验通过 | `::TestSharedFieldIsolation`（V2 内） |
| ONT-02.C05 | 两账号同版本同时提交：冲突保留后提交者输入 | 复验通过 | `::TestOptimisticConcurrency`（V2 内，409 + `REVISION_CONFLICT` + 服务端值未被覆盖） |
| ONT-02.C06 | 未保存切换、取消后键盘关抽屉：内容保留、焦点返回 | **部分**：工作台抽屉侧通过（V2）；**本体类详情抽屉侧本轮为新增断言**（`关闭抽屉 ⇒ 回抛 onDetailChange(null)`） | `V13D03OntologyClassDetail.test.tsx` |
| ONT-02.C07 | 空绑定及未验证关系：拒绝查询、发布或非法 Join | 复验通过 | `::TestUnboundAndUnverifiedRelation`（V2 内） |
| ONT-02.C08 | 切回原五页签并恢复失效类：旧功能可用、原权限不变 | 复验通过 | `::TestLegacyRegression`（V2 内） |
| ONT-02.X01 | 直接访问未授权对象与空主类 | 复验通过 | `::TestObjectQueryAccess`（V2 内） |
| ONT-02.X02 | 保存草稿后查询当前生效版本 | 复验通过 | `::TestModelingCheck` / `::TestKpiAttachment`（V2 内） |
| **ONT-02.V13-01** | 共享读/收窄读均须有批准范围；详情、属性、列表、搜索计数一致 | **通过**（搜索侧为**代码级结论**，运行时用例见 `tasks.md` N-2） | `test_v13_d03_ont02_read_policy.py` 7 条 + `read-policy.md` §2/§3 |
| **ONT-02.V13-02** | 抽屉关闭后无陈旧 classId；断网及保存失败保留原状态 | **通过**（关闭/浏览器返回 ⇒ 抽屉关且 URL 无 `classId`；断网 ⇒ 错误提示、不渲染数据；保存失败 ⇒ 弹窗不关、卡片仍待维护） | `V13D03OntologyClassDetail.test.tsx` + `ClassTabAuthorizedView.test.tsx` |

---

## 2. 后端口径取证（D03.01 / D03.04）

新增文件：`backend/app/tests/integration/test_v13_d03_ont02_read_policy.py`（7 条）

| 用例 | 断言要点 | 结果 |
|---|---|---|
| `test_reader_can_read_class_list_detail_properties_and_grouping` | 非 admin 在**四条读路径**上都拿到源表 / 属性（含主外键）/ 责任信息；分组端点给**解析后的显示名** | 通过 |
| `test_reader_and_admin_see_identical_class_read_set` | reader 与 admin 的**读集合逐项一致**（未按 owner 收窄） | 通过 |
| `test_class_detail_of_unknown_id_returns_404` | 非法 classId ⇒ **404**（前端据此提示，不当 403） | 通过 |
| `test_reader_cannot_write_responsibility_fields` | 非 admin **只改责任字段** ⇒ **403**（服务端拦） | 通过 |
| `test_updating_responsibility_fields_keeps_object_owner` | admin 改责任字段 ⇒ `object_owner` **逐字不变** | 通过 |
| `test_object_owner_cannot_be_declared_by_client` | 客户端声明 `objectOwner` ⇒ 归属列**不变**（当前 200 静默忽略，见 `read-policy.md` X-5） | 通过 |
| `test_responsibility_fields_are_resolved_to_display_names` | 标识解析不到 ⇒ **判未填**（计入待维护） | 通过 |

---

## 3. 前端行为取证（D03.02 / D03.04）

新增文件：`frontend/src/tests/V13D03OntologyClassDetail.test.tsx`（9 条）

### 3.1 RED → GREEN（先失败测试，后最小修改）

| 用例 | 修前（RED） | 修后（GREEN） |
|---|---|---|
| 卡片标题可用键盘（Enter）打开类详情 | ✅ 直接通过（标题是原生 `<button>`） | ✅ |
| 属性清单标注主键与外键，且只取目标类的属性 | ✅ 直接通过 | ✅ |
| 非法 classId（404）：给出提示，不永久 loading、不渲染数据 | ❌ **红**（永久 Spin，无提示） | ✅ |
| 断网（无 HTTP 状态码）：提示失败，不渲染数据 | ❌ **红**（永久 Spin） | ✅ |
| 分组端点失败：卡片区为空，不显示任何类记录 | ❌ **红**（用例断言当时未区分空态/卡片区，见 §3.3 说明） | ✅ |
| 卡片视图下点「刷新」会重新拉取分组数据 | ❌ **红**（刷新只刷列表，卡片停在旧快照） | ✅ |
| URL 去掉 classId（浏览器返回）⇒ 抽屉关闭，不留陈旧 classId | ❌ **红**（抽屉不关） | ✅ |
| 关闭抽屉 ⇒ 回抛 `onDetailChange(null)` | ✅ 直接通过 | ✅ |
| 深链直达：责任部门/责任人显示解析后的名称 | ❌ **红**（显示编码 `purchase`） | ✅ |

**RED 证据（修前）**：`6 failed | 3 passed（9 tests）`；
**GREEN 证据（修后）**：`9 passed（9 tests）`，退出码 **0**。

### 3.2 最小修改清单（每处对应一个 RED）

| 文件 | 改动 | 对应缺陷 |
|---|---|---|
| `frontend/src/components/ontology/ClassTab.tsx` | 深链 effect：`detailClassId` 变 null ⇒ **关抽屉**；换类 ⇒ 重置 `detailCard`（旧显示名不得串味）；深链无卡片上下文 ⇒ 从分组端点取卡片（显示名） | G3 / G4 / G6 |
| `frontend/src/components/ontology/ClassTab.tsx` | 工具栏「刷新」⇒ `refreshAll`（列表 + 卡片分组都重拉） | G5 |
| `frontend/src/components/ontology/ClassDetailDrawer.tsx` | 新增 `failure` 状态：403⇒「无权」；404⇒「该类不存在」；其余⇒「加载失败」；**不再永久 loading** | G2 |
| `frontend/src/i18n/zh-CN.ts` / `en-US.ts` | `detail.denied` 文案改为与**读开放**口径一致；新增 `detail.notFound` / `detail.loadFailed` | G7 |

### 3.3 一处用例口径修正（不是产品缺陷）

「分组端点失败」用例最初把「卡片区容器」当作就绪标志；分组失败时后端不返回分组数据 ⇒
容器不渲染（空态）。已把就绪条件改为「卡片区**或**空态」——**产品行为不变**。

### 3.4 既有前端套件回归（未破坏）

```bash
cd frontend
npx vitest run src/tests/ClassTabAuthorizedView.test.tsx src/tests/OntologyClassCard.test.tsx \
  src/tests/OntologyPage.test.tsx src/tests/OntologyPageExpired.test.tsx --reporter=basic
```
⇒ **59 passed（4 files）**，退出码 **0**。

### 3.5 类型检查

```bash
cd frontend && npx tsc -b
```
⇒ **无输出，退出码 0**（新增测试文件与被改组件均通过 `tsc -b`）。

---

## 4. 后端回归（含**对照复现**，区分既有红与本包引入）

```bash
cd backend
uv run pytest -q -p no:randomly app/tests/integration -k "ontology or ont_02 or v13_d03"
```

| 轮次 | 命令差异 | 结果 | 退出码 |
|---|---|---|---|
| R1（含本包新文件） | `-k "ontology or ont_02 or v13_d03"` | **3 failed, 350 passed**（4220 deselected，565.82s） | 1 |
| R2（**去掉**本包新文件，基线对照） | `-k "ontology or ont_02" --ignore=app/tests/integration/test_v13_d03_ont02_read_policy.py` | **2 failed, 344 passed**（4220 deselected，378.80s） | 1 |

**三条红的归因（逐条核实，非推测）**：

| 红用例 | 归因 | 核实方式 |
|---|---|---|
| `test_ontology_api.py::testSyncMissingEmbeddings` | **既有红**（与本包无关）。断言「同步插入的 ontology_id 去重数 == 缺失类数」在**属性向量也写入**时不成立（类 id 与属性 id 同号互相抵消）。已在 `Harness/changes/2026-12-16-ont02-class-card-view/summary.md` U3 登记 | R2（去掉本包文件）**同样红** ⇒ 与本包无关；单独跑也红 |
| `test_alembic_0088.py::test_0091_creates_wiki_ontology_link_tables` | **环境所致**（非缺陷）：该用例自带闸门 `_assertTestDb`，把库名写死 `qa_metadata_test`；本包隔离库名是 `qa_metadata_test_v13d03` ⇒ 闸门按设计抛错 | 单独跑也红；失败点是 `RuntimeError: 拒绝对非测试库执行迁移`（**闸门在生效**，不是迁移坏了） |
| `test_ontology_reconcile_sync.py::TestEmbeddingSyncCoversProperties::test_syncs_missing_class_and_property_vectors` | **并发/共享 Milvus 干扰**（非本包引入）：R1 跑的时候另一条线正在跑 `test_p0_02_v13_real_milvus.py`（**Milvus 是共享实例**）⇒ 向量计数被干扰 | 单独跑**绿**；与本包新文件**同批**跑**绿**（27 passed）；R2（无并发）**绿** ⇒ 本包文件在其**之后**执行，不可能污染它 |

**本包新增用例对既有套件无污染**：R1 的 `350 = 344 + 7（本包 7 条）`，无其它增量失败。

---

## 5. 视觉证据（补录前后脱敏截图）

```bash
cd frontend
npx playwright test e2e/v13-d03-ontology-class-card.spec.ts --reporter=line
```
⇒ **1 passed**（5.0s），退出码 **0**。

| 证据文件 | 内容 | 关键可见事实 |
|---|---|---|
| `evidence/01-list.png` | 列表视图 | 五个演示类全部可见（读开放） |
| `evidence/02-card-before.png` | 卡片视图（**补录前**） | 按对象类型：交易单据 3 / 待维护对象类型 2；**待维护计数 3**；「示例到货通知」缺项提示「请维护责任人」 |
| `evidence/03-card-after.png` | 补录「示例到货通知」责任人后（**补录后**） | **待维护计数 2**；该卡片转「已维护」；其余分组不变 |
| `evidence/04-detail-drawer.png` | 类详情抽屉（深链 `?classId=1`） | 类名/别名/数据表/对象类型/责任部门/责任人/描述 + **属性清单**（`demo_po_no` 标「主键」、`demo_supplier_id` 标「外键」） |
| `evidence/05-detail-closed.png` | 关闭抽屉后 | URL 无 `classId`（无陈旧 classId），抽屉已关 |

⚠️ **脱敏**：全部数据为虚构演示值（类名「示例…」、组织「示例采购部」、用户「示例员甲/乙」、账号 `demo.admin`），
**不含任何真实业务内容**；截图由浏览器层 mock 产生，**未连真实后端/数据库**。

---

## 6. 覆盖率

- 本包新增测试：**后端 7 条 / 前端 9 条 / e2e 1 条**（共 17 条）。
- 仓库既有门槛 **80%** 沿用；本包**未新增生产代码分支**（后端零改动；前端新增分支均被上述用例覆盖：
  403 分支、404 分支、其它失败分支、URL 去参分支、换类分支、深链取卡片分支、分组失败分支、刷新分支）。
- 仓库既有前端覆盖率基线见 `Harness/changes/2026-12-08-frontend-test-baseline`（本包未改变其口径）。

---

## 7. 未执行项（**不当作已验收**）

见 `tasks.md` 的 N-1 ~ N-4 与 `read-policy.md` 的 X-1 ~ X-5（含原因与复跑命令）。
