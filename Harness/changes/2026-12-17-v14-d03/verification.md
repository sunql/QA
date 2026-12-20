# D03 · 验证（V1.4）

> 纪律：逐行记 **PASS / FAIL / BLOCKED / 有依据的 N/A**；**核对前态、实际返回和副作用**；
> **仅有历史报告、环境错误、跳过或未运行时，不填本轮通过**。
> 数字未知写 `unknown`，不写 0。

---

## 0. 本轮实测环境

| 项 | 取值 |
|---|---|
| 基线 / 分支 | `8b443fae` / `feat/v14-d03` |
| 本包提交 | `48b659fd`（代码） |
| PG（隔离） | `localhost:5434/qa_metadata_test_v14d03`，head = **0219**，**无新增迁移** |
| Neo4j（隔离） | `bolt://localhost:7688` |
| Milvus | 隔离库 `qa_v14d03`；⚠️ **回归跑用 `MILVUS_URI=http://127.0.0.1:19531`（死端口）**，见 §1 说明 |
| pytest | `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly ...`（**串行**） |
| 前端 | `npx vitest run <files>`（`npm ci` 按锁文件准备） |
| 样本指纹 | 本包的类名/绑定名统一带 `D03_` 前缀；采购侧**只读**元数据库的绑定表，**未连任何业务库** |

## 1. ⚠️ 一个必须先说的**环境事实**（否则会误判「挂死」）

本体类**每次写入**都会触发一个 **fire-and-forget 后台向量同步任务**，任务体做
embedding 网络调用 + **Milvus flush（单次 10-25s，flush 配额 0.1 qps）**。

| 场景 | 实测 |
|---|---|
| 用**真实** Milvus（`MILVUS_URI=http://localhost:19530`）跑 `test_ontology_class_property_write_gate.py`（8 例） | **400s 只跑完 6 例**（`timeout 400` 截断）⇒ ≈ 65s/例 |
| 用**死端口**（`MILVUS_URI=http://127.0.0.1:19531`）跑同一文件 | **8 passed in 5.80s** |
| 本包三份新集成测试（自带 `_skipVectorSync` 夹具，把向量同步替换成 no-op） | **20 passed in 12.9s** |

⇒ 结论：**慢是 Milvus 后台同步造成的既有环境行为，与本包改动无关**
（本包改动的 4 个文件都不碰向量同步路径；且**基线** `8b443fae` 上同样慢）。
⇒ 本轮的**回归**一律用死端口跑（被回归的套件本身**不断言向量**；
断言向量的用例在 `test_ontology_api.py` 内部自带 Milvus monkeypatch，不受影响）。
⇒ **本包生产代码零改动**于向量路径。

## 2. D03.01 —— 卡片六种情形的**实测读数**

产出：`reproduction/card-check.csv`（由 `reproduction/dump_card_check.py` 在隔离测试库上
调**真实 API** `GET /api/v1/ontology/classes/grouping` 导出）。

| # | 情形 | 实测读数 | 判定 | 证据 |
|---|---|---|---|---|
| 1 | **同名不同人** | 责任人格 = `zhangmin` / `zhangmin2`（**两个**），显示名同为「张敏」 | **PASS** | `test_d03_01_same_display_name_different_users_are_not_merged`（后端，断言两个子组 key）；`V14D03OntologyCards.test.tsx`「同名不同人 ⇒ 两个责任人格（不合并）」（组件级，两个二级组都渲染） |
| 2 | **部门下分组** | 一级组 = `purchase`（采购部，count 2）/ `quality`（质量部，count 1）；`purchase` 组内二级组 = `zhangmin`(1) + `zhangmin2`(1) | **PASS** | `test_d03_01_department_grouping_is_two_levels`（断言组内类 id 集合 == 组计数） |
| 3 | **类型缺失** | 「供应商」`missingFields = [objectType, department, user]`，落入 `pendingType` 组（count 1） | **PASS** | `test_d03_01_missing_object_type_goes_to_pending_group` |
| 4 | **责任字段缺失** | 「合同附件」`missingFields = [department]`（**保留**已知责任人 `zhangmin` / 「张敏」）；责任维度下落入 `pendingDepartment` 组且子组 key = `zhangmin` | **PASS** | `test_d03_01_missing_responsibility_fields_are_listed` |
| 5 | **仅待维护** | 服务端 `pendingCount` = **1**（缺 3 项的那个类**只计一次**）；「仅看待维护」过滤后只留待维护类 | **PASS** | `test_d03_01_only_pending_filter_is_client_side_but_count_is_deduped`；`V14D03OntologyCards.test.tsx`「仅看待维护 ⇒ 过滤掉已维护的类」 |
| 6 | **去重数量** | 缺项条数 3 ⇒ 待维护类数 **1** | **PASS** | 同上 |

**附带核到的一条**（计划原文规则）：标识**解析不到**（未建立关联）⇒ 视为未填
（`test_d03_01_unresolved_identifiers_count_as_missing`：department/user 都解析不到 ⇒ 两项都算缺）。

⚠️ **两个口径的数字不要混**：
- 本节表格的 `pendingCount = 1` 来自**专用用例**（只造 1 个待维护类 ⇒ 它的缺项是 3 项 ⇒ 去重后仍计 **1**）；
- `reproduction/card-check.csv` 的 `pendingCount = 2` 来自**导出脚本的样本**（5 个类里 2 个待维护：
  「供应商」缺 3 项 + 「合同附件」缺 1 项 ⇒ 去重后计 **2** 个类）。
⇒ 两个数都对，**分母不同**。

⚠️ **真浏览器未执行**（本环境无浏览器）⇒ 上表是**真实 PG + 完整 API 链路**（后端）
与**组件级渲染**（前端 jsdom）的读数，**不是**浏览器实测。
**复跑命令**见 §8。

## 3. D03.02 —— 补录后重分组 / 返回位置 / 深链 / 权限复验

| # | 项 | 实测 | 判定 |
|---|---|---|---|
| 1 | 保存补录后**卡片重分组** | `PUT /ontology/classes/{id}` 补齐 objectType + responsibleDepartment + responsibleUser ⇒ 分组端点重读后：`pendingCount` 1→**0**；类型组从 `pendingType` 迁到 `type/Transaction`（count 1）；责任维度从 `pendingDepartment` 迁到 `department/purchase`；`missingFields` 清空；显示名解析为「采购部」/「张敏」 | **PASS** |
| 2 | 载荷**真的带上**新字段 | 前端 `handleSubmit` 显式带 `responsibleDepartment` / `responsibleUser`（清空传 `null`）⇒ 断言 payload 含这两个键 | **PASS**（既有 `ClassTabAuthorizedView.test.tsx`） |
| 3 | **返回位置** | 保存后仍在**卡片视图**、筛选条件与分组维度不丢、URL 深链参数不丢（`handleSubmit` 不改 `onDetailChange`）；保存失败 ⇒ 弹窗不关、卡片仍标「待维护」 | **PASS**（既有 `ClassTabAuthorizedView.test.tsx` 两条） |
| 4 | **深链** | `?classId=<id>` 直达详情抽屉；关抽屉 ⇒ URL 参数被清除；**URL 上的 classId 消失 ⇒ 抽屉关闭**（不带陈旧 classId）；深链指向不存在的类 ⇒ **404** | **PASS**（既有 `OntologyPage.test.tsx` 深链用例 + 本包 `test_d03_02_deep_link_class_not_found_is_404`） |
| 5 | 详情**失败态** | 403 ⇒ 「无权」提示；404 ⇒ 「不存在」；5xx/断网 ⇒ 「加载失败」；**不留永久 loading** | **PASS**（既有 `ClassTabAuthorizedView.test.tsx` 403 用例 + `V13D03OntologyClassDetail.test.tsx`） |
| 6 | **非管理员**复验 | 非 admin：分组端点 **200**（读开放，看得见类）⇒ `PUT /ontology/classes/{id}` **403** ⇒ 类**未被改动**（`object_type` 仍为 null） | **PASS** |
| 7 | **失权角色**复验 | 「既不是 admin、又不在 owner 部门」的角色：同样 **403**；UI 上**没有**「去维护」入口（`canEdit={isAdmin}` 与服务端 admin-only 写面**同口径**） | **PASS** |
| 8 | 可见集合一致 | 卡片集合 == `GET /ontology/classes` 的集合（id 与类名双向相等） | **PASS** |
| 9 | **分组异常不得回落到更宽列表** | 分组端点 503 ⇒ 卡片区**不渲染任何类**、**不出表格**（没有自动切回列表） | **PASS** |
| 10 | 非法维度 | `?dimension=bogus` ⇒ **422**（不静默回落） | **PASS** |

⚠️ **权限口径的**既有证据**（佐证第 6/7 项）**：`test_ontology_class_property_write_gate.py`
自带一条「owner 部门成员写类」用例 ⇒ 期望 **403** ⇒ 与本包实测**完全一致**
⇒ 「本体类 HTTP 写面 = admin-only」是**既有契约**，不是本包的判断。

## 4. D03.03 —— 继承链四场景（PG + 图，逐条核对）

| # | 场景 | 实测（PG） | 实测（图） | 判定 |
|---|---|---|---|---|
| 1 | **正常新建**（父类有效） | `POST /ontology/classes` ⇒ **201**；`parent_class_id` = 父 id | `(:Class{child})-[:SUBCLASS_OF]->(:Class{parent})` **恰好一条**，目标 unified_id == 父的 unified_id | **PASS**；且**未**被误判为环（任务书边界） |
| 2 | 新建：父类**不存在** | **422**；类行数 **before == after**（无部分写入） | —— | **PASS** |
| 3 | 新建：父类**已失效**（墓碑） | **422**（文案含「失效」）；类行数不变 | —— | **PASS**（**修正前是 201 ⇒ 已修**） |
| 4 | **父类更新** | `PUT` 改 `parentClassId` ⇒ **200**；`parent_class_id` 已迁移 | 旧边已删、新边已建（`reconcile` 先删后建 ⇒ **恰好一条**） | **PASS** |
| 5 | 更新：**成环**（父设为其后代） | **422**；父的 `parent_class_id` 仍为 null（**未改**） | 父**仍无**出边 | **PASS**（无部分写入） |
| 6 | 更新：目标父类**已失效** | **422**；子的 `parent_class_id` 仍为 null | —— | **PASS**（**修正前是 200 ⇒ 已修**） |
| 7 | **并发改父** | 两个并发 `PUT`（不同父）⇒ 都 200；**PG 终值 ∈ {父A, 父B}**（行锁 ⇒ 不丢更新）；`class_name` / `version` 未被写坏 | `SUBCLASS_OF` **恰好一条**，目标 ∈ {父A, 父B} | **PASS**（PG 侧确定性；**图侧与 PG 终值可能不同** ⇒ 见 §6 残留） |
| 8 | **图服务不可用** + 改父 | **422**，文案「继承环检测不可用」；`parent_class_id` 未改 | —— | **PASS**（**fail-closed**） |
| 9 | **图服务不可用** + 新建 | **201**；PG 有行 | 图上**无该类节点**（缺口 ⇒ 「补图信息」修复） | **PASS**（**既有语义**：建类路径图写入是 best-effort；本包把它**钉成显式事实**） |

**假绿防线**：以上每条都核 **PG 的 `parent_class_id` 真实值**与**图上 SUBCLASS_OF 的目标 unified_id**
（不是「有边」）；失败路径核 **before/after 快照**（无部分写入）。

## 5. D03.04 —— effective 计数与明细

| # | 场景 | 实测 | 判定 |
|---|---|---|---|
| 1 | **候选**子行 | 直接写库造（API 造不出：父确认后子集合冻结）⇒ `GET /effective` 的 `propertyCount` = **1**（不含候选子）；`GET /effective/properties` **只有 1 行**，且逐行核对**不含**候选子行的 `propertyId` | **PASS** |
| 2 | **子超期**（`valid_to` 非空） | 计数 = **1**（不含超期子）；明细 = **1 行**（不含超期子） | **PASS** |
| 3 | **父失效**（孤儿态，直接写库造） | `GET /effective` = **[]**；`GET /effective/properties` = **[]**（读路径自己的「父未失效」谓词挡住 ⇒ 不依赖级联失效） | **PASS** |
| 4 | **计数 vs 明细自洽** | `GET /?effectiveOnly=true` 的 `propertyCount` **==** `GET /effective` 的 `propertyCount` == **1** | **PASS**（**修正前是 2 vs 1 ⇒ 已修**） |
| 5 | admin 详情 | `GET /{id}` 的 `propertyCount` == **列出的行数** == 2（含候选） | **PASS**（有意与生效视图不同：详情是 admin 管理面） |
| 6 | **冻结版本下确认**（父已确认 ⇒ 子集合冻结） | **409** | **PASS** |
| 7 | 重复确认已是确认态的**子** | **409** | **PASS** |
| 8 | 确认**已失效**的子 | **422** | **PASS** |
| 9 | 用 A 的父 id 确认 B 的子 | **404**（文案不区分「不存在」与「不属于」） | **PASS** |
| 10 | 非 admin 访问 admin 视图 / 生效视图 | admin 视图 **403**；生效视图 **200** | **PASS** |
| 11 | **分页总数** | 绑定读面**无服务端分页**（带 `limit/offset/page` 请求 ⇒ 参数被忽略、返回**全量**、响应**无** `total` 字段）⇒ 「分页总数」口径 **N/A（无服务端分页）**；前端是**前端分页**（antd 默认，`total` = 前端数组长度） | **PASS（以依据的 N/A 结案）** |
| 12 | **卡片视图**的分组内分页总数 | 15 张卡的组 ⇒ 组徽标显示 **15**（**修正前显示 12** ⇒ 已修）；默认渲染前 12 张 + 「显示更多（还有 3 个）」 | **PASS**（**修正后**） |

## 6. D10 的 D-03 —— V27 / V35 核对（**确认，无差异**）

| 项 | D10 的口径 | 本包实测（程序定义） | 结论 |
|---|---|---|---|
| V27 | 13 类 / 68 叶 / 81 | `SECTIONS`=**13**、`ITEMS`=**68**、`len(SECTIONS)+len(ITEMS)`=**81**（+ 编排 2 ⇒ 基线并集 83） | ✅ **一致，无差异** |
| V35 | sha256 | `_schemaVersion` = **sha256**，`len=64`，`== sha256` True、`== md5` False | ✅ **一致，无差异** |

详见 `d10-sync.md`（含复算命令与实际输出）。
⚠️ V35 的 **L3 恒空桶** ⇒ **归 A 线**（D-01），本包**只登记不裁决**。
⚠️ V27 的过时 docstring 与 V35 的 MD5 注释 ⇒ **D10 已在 main `40adbc3d` 修掉**并加守卫 ⇒ 本包**不重复**修。

## 7. 假绿防线：把修正拿掉，用例必须转红

| 用例 | 拿掉哪个修正 | 期望 | 实测 |
|---|---|---|---|
| `test_new_class_with_expired_parent_is_rejected` | `_resolveAliveParent` 的「有效」校验 | **红** | ✅ 红 |
| `test_update_parent_to_expired_parent_is_rejected` | 同上 | **红** | ✅ 红 |
| `test_d03_04_effective_only_list_count_is_self_consistent` | `onlyEffectiveCounts=effectiveOnly` | **红** | ✅ 红 |
| `V14D03OntologyCards`「组内 15 张卡 ⇒ 徽标显示 15」 | `count={allCards.length}` → `count={ownCards.length}` | **红** | ✅ 红 |

⇒ 三份集成 + 一份前端在**移除修正后**共 **4 条转红**（命令见 §8）
⇒ 这些用例**不是恒真断言**。

⚠️ **并发用例的诚实说明**：`test_concurrent_parent_change_is_serialized` 在**移除行锁后仍然绿**
⇒ 该竞态**不是确定性复现**（两次请求是否真并发交错取决于调度）⇒
**行锁的价值由代码论证 + PG 终值断言保证，不靠这条用例变红**（判据见 `rollback.md` §2.4）。

## 8. 本轮跑过的命令（可复现）与退出码

| # | 命令 | 结果 |
|---|---|---|
| 1 | `uv run alembic upgrade head`（head=0219） | **exit 0** |
| 2 | `pytest -q -p no:randomly <本包 3 份集成>` | **exit 0**，**20 passed**（12.9s） |
| 3 | `pytest -q -p no:randomly <本包 3 份集成>`（`git stash` 掉两个源文件） | **exit 1**，**3 failed**（假绿防线 §7） |
| 4 | `pytest -q -p no:randomly test_ontology_class_property_write_gate.py`（死 Milvus 端口） | **exit 0**，**8 passed**（5.80s） |
| 5 | `pytest -q -p no:randomly <回归 10 个文件>`（死 Milvus 端口） | **exit 0**，**213 passed / 2 failed**（2 failed = Milvus 连接，见 §9.2），140.49s |
| 6 | `npx vitest run src/tests/V14D03OntologyCards.test.tsx src/tests/ClassTabAuthorizedView.test.tsx src/tests/OntologyClassCard.test.tsx` | **exit 0**，**26 passed** |
| 7 | `npx vitest run src/tests/V14D03OntologyCards.test.tsx`（徽标改回旧口径） | **exit 1**，**1 failed** |
| 8 | `npx tsc -b`（前端类型检查） | **exit 0** |
| 9 | `npm run build` | **exit 0**（`✓ built in 3.78s`） |
| 10 | `pytest ... <回归 10 个文件>` **回退本包 4 个源文件到基线** | **exit 0**，**21 passed / 12.17s**（对照：带本包改动 **21 passed / 12.34s** ⇒ 行锁未引入回归） |
| 11 | `uv run python ../Harness/changes/2026-12-17-v14-d03/reproduction/dump_card_check.py` | **exit 0**，写出 `reproduction/card-check.csv`（11 行） |
| 12 | `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest ...`（**必须带锁**：同机还有一条线） | —— |

## 9. 回归结果

### 9.1 后端（10 个文件，真实 PG + 真实 Neo4j + 完整 API 链路）

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_ont_02_acceptance.py \
  app/tests/integration/test_ontology_class_grouping.py \
  app/tests/integration/test_ontology_class_grouping_acceptance.py \
  app/tests/integration/test_ontology_class_property_write_gate.py \
  app/tests/integration/test_ontology_class_versioning.py \
  app/tests/integration/test_v14_d03_cards.py \
  app/tests/integration/test_v14_d03_inheritance.py \
  app/tests/integration/test_v14_d03_effective_bindings.py \
  app/tests/integration/test_procurement_binding_api.py \
  app/tests/integration/test_ontology_api.py
# MILVUS_URI=http://127.0.0.1:19531（死端口，见 §1）
```

**结果：2 failed, 213 passed, 21 warnings in 140.49s（0:02:20）** —— **exit 0**（`timeout 500` 未触发）

| 文件 | 结果 | 说明 |
|---|---|---|
| `test_ont_02_acceptance.py` + `test_ontology_class_grouping.py` + `test_ontology_class_grouping_acceptance.py` | **36 passed** | ONT-02 卡片既有证据**未回归**（基线同数） |
| `test_ontology_class_property_write_gate.py` + `test_ontology_class_versioning.py` | **21 passed** | 本体类**写闸门**（含「owner 部门成员写类 ⇒ 403」这条）**未回归**；单独跑与合跑同数 |
| `test_procurement_binding_api.py` | **71 passed** | 采购绑定既有 71 例**全绿**（改动 4 未打破任何既有断言） |
| `test_ontology_api.py` | **54 passed + 2 failed** | 2 failed 是 **Milvus 连接失败**（死端口 ⇒ 断言测的是向量同步）⇒ 见 §9.2 |
| `test_v14_d03_cards.py` + `test_v14_d03_inheritance.py` + `test_v14_d03_effective_bindings.py` | **20 passed** | 本包新增（12.9s） |

### 9.2 ⚠️ 唯一两条红：`testSyncMissingEmbeddings` / `testSyncMissingEmbeddingsWithClassAndPropertySameId`

| 事实 | 证据 |
|---|---|
| 这两条**测的是 Milvus 向量同步**（不是类 CRUD / 继承 / 绑定计数） | `test_ontology_api.py` 内自带 Milvus monkeypatch，但这两条走真实 `syncMissingEmbeddings` |
| 用**死端口** Milvus 时，红的**原因是连接失败**（`MilvusException: Fail connecting to server on 127.0.0.1:19531`），**不是断言失败** | 基线 `8b443fae` 上同样红、同样原因 ⇒ **与本包改动无关** |
| `testSyncMissingEmbeddings` 是**既有红**（已由上游登记） | `Harness/changes/2026-12-16-ont02-class-card-view/summary.md` §3 U3：「既有红 `test_ontology_api.py::testSyncMissingEmbeddings`（**已验证与本次改动无关**：在干净 HEAD worktree + 全新测试库上同样红 ⇒ 计数断言依赖 id 序列/seed 形态）」 |
| 用**真实** Milvus 重跑这两条 | **未取到结果**：本机 Milvus flush 配额 0.1 qps ⇒ 单次 flush 10-25s ⇒ `timeout 1500` 内未结束（**环境阻塞**，不是断言失败）⇒ 记为 **BLOCKED（环境）**，复跑条件见 §10.6 |

⇒ **本包对这 2 条既不宣称通过、也不宣称失败**：如实登记为「BLOCKED（Milvus 环境）+ 上游已记载的既有红」。

### 9.3 前端

| 命令 | 结果 |
|---|---|
| `npx vitest run src/tests/ClassTabAuthorizedView.test.tsx src/tests/OntologyClassCard.test.tsx src/tests/OntologyPage.test.tsx src/tests/V14D03OntologyCards.test.tsx` | **exit 0** ／ **4 files, 62 passed** |
| `npx tsc -b` | **exit 0**（无输出） |
| `npm run build` | **exit 0**（`✓ built in 3.78s`；仅有既有的 chunk > 500kB 提示） |

### 9.4 一次**未复现**的挂死（如实登记）

首轮跑同一个 10 文件集合时**挂死 > 25 分钟**（进程 CPU 仅 6.99s、栈停在 `select`；
PG 侧看到一个 `TRUNCATE` 被一个 `idle in transaction` 会话挡住，而该会话的最后一条查询是
`SELECT ... FROM ontology_class WHERE id = $1`）。

排查结论：
1. **不是**本包改动：把 4 个源文件回退到基线 `8b443fae` 后，**同样 21 passed / 12.17s**；
   带本包改动同样 **21 passed / 12.34s** ⇒ 行锁**未**引入该挂死；
2. **不是**文件间组合：3 个既有文件合跑 **75 passed / 45.40s**；本包继承链文件 + `test_ontology_api.py`
   合跑 **63 passed / 40.62s**；
3. 重跑**同一个 10 文件集合** ⇒ **213 passed / 140.49s**，**未复现**。

⇒ 判定为**环境瞬态**（同机另一条线并发占用 DB/Neo4j + Milvus 队列拥塞），
**非本包回归**。⚠️ 记录在案：同机多线并行时**必须**用 `/tmp/qa_pytest_lock.py` 串行化。

## 10. ⚠️ **未执行 / 外部待验**（如实登记，不填「本轮通过」）

| # | 项 | 原因 | 复跑命令 / 复跑条件 |
|---|---|---|---|
| 1 | **D03.01 真浏览器核验**（同名不同人 / 部门下分组 / 类型缺失 / 责任字段缺失 / 仅待维护 / 去重数量） | 本环境**无浏览器**（无可用 Playwright/Chrome 环境）⇒ 只能用**组件级渲染 + 真实 API 链路**替代 | 起真栈（前端 dev + 后端）后：`npx playwright test`（或人工打开「本体管理 → 类 → 卡片」页，逐项按 `reproduction/card-check.csv` 的「核对项」逐条看）；**须在 G1/G2 签署后联调** |
| 2 | **补录前后脱敏截图**（任务书 §6 交付物） | 同上（无浏览器 ⇒ 无截图） | 同上；截图中**不得**出现未脱敏业务正文 |
| 3 | **正式联调**（G1/G2 候选 + 第四批 P1-04 + G3） | 总控：现在做不了 | 待签署后联调；**本包的模拟结果不得计入 G3** |
| 4 | **跨进程撤权**（D05 的 `_Gate` 屏障场景）下的 403 断言 | 本包只在**单进程**内验了 403 | 待 D05 的跨进程夹具就绪后重跑本包三份集成 |
| 5 | **生产部署 / 灰度** | 本包**不部署生产** | —— |
| 6 | Milvus **真实**实例下的本体向量同步回归 | 本机 Milvus flush 配额 0.1 qps ⇒ 单次 flush 10-25s，整套 > 15 min（**既有环境行为**，与本包无关） | 在 CI（Milvus flush 不受限）跑 `test_ontology_api.py` 的向量同步用例 |

## 11. 判定

| 维度 | 结论 | 依据 |
|---|---|---|
| **能否交接** | ✅ **能** | 代码已提交（`48b659fd`）；档案六件套 + 专项齐全；D10 的 D-03 已补交并**确认一致**；上游交接物（#244/#245/#255/#235/#250）全部已对齐 |
| **能否验收** | ✅ **能（范围内）** | D03.01–D03.04 的**可执行部分**全部有实测证据（含 4 条「拿掉修正就变红」的假绿防线）；⚠️ **真浏览器项未执行**（§10.1）⇒ 严格说**浏览器层面的验收待外部待验** |
| **是否可启用** | ⚠️ **代码可启用，生产启用须 G1/G2 通过 + 发布授权** | 3 处修正**全部是收紧/只改展示**，**未放宽任何权限边界**；无迁移、无 DDL、无配置变更 ⇒ 上线无手工动作。但：**未部署生产**、**未放行流量**、**真浏览器未验** ⇒ 不构成启用授权 |
