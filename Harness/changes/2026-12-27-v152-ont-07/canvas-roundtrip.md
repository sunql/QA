# C2 · ONT-07 画布 ↔ INT-02 草稿往返契约（交接 C1 / C3 / C4）

- **协议版本**：`v152-int02/1.0`（C1 `Harness/changes/2026-12-27-v152-int-02/draft-contract.json`）
- **入口**：`/ontology` →「多视图画布」页签（`CanvasTab`）
- **抓取时间 / 环境**：2026-12-27 · 真实 PostgreSQL `qa_metadata_test_v152_c2@5434` + 完整 ASGI API 链路
  （`tools/capture_canvas_roundtrip.py`；原始脱敏输出见 `canvas-roundtrip.samples.json`）
- **开关**：`ENABLE_KNOWLEDGE_DRAFT=true`（抓取草稿链路）；产品默认仍 `false`
- **角色**：admin（默认测试桩 `anonymous`）/ 只读 `reader`（`X-User-Roles: user`）
- **基线提交**：`a625768c`（已含 C1 `a7791984` 与 #307 `cee36030`）

## 1. 消费端映射（C2 → C1）

| 画布动作 | 请求（`POST /api/v1/ontology/canvas/drafts`） | C1 草稿项（`knowledge_draft_change`） |
|---|---|---|
| 新增语义关系 | `edits:[{"kind":"CREATE_RELATION","sourceCode":"SUPPLIER","targetCode":"PURCHASE_ORDER","relationType":"SUPPLIES"}]` | `kind=SEMANTIC_RELATION, operation=CREATE, targetId=null, payload={sourceClassName,targetClassName,relationType}` |
| 撤销连线 | `edits:[{"kind":"DELETE_RELATION","sourceCode":"PURCHASE_ORDER","targetCode":"CONTRACT","relationType":"CONTAINS"}]` | `kind=SEMANTIC_RELATION, operation=DELETE, targetId=<ontology_relation.id>, payload={}` |
| 改父类（既有） | `edits:[{"kind":"SET_PARENT","sourceCode":"CHILD","targetCode":"PARENT","baseDigest":"…"}]` | `kind=CLASS, operation=UPDATE, payload={parentClassName}` |
| 改属性引用类（既有） | `edits:[{"kind":"SET_PROPERTY_REF","sourceCode":"CLS","propertyCode":"p","targetCode":"REF"}]` | `kind=PROPERTY, operation=UPDATE, payload={refClassName,isForeignKey}` |

- 写入经 C1 单一写入口 `draftChangeService.openDraft` ⇒ **发布前生效表零改动**。
- 预览 / 校验走 `POST /api/v1/ontology/canvas/validate`（**零写入**）；预检问题码与
  `POST /api/v1/knowledge-drafts/preflight` 同码族。
- 重读草稿走 C1 `GET /api/v1/knowledge-drafts/{draftKey}`。
- 统一对象键：`class:<code>` / `relation:<source>#<relationType>#<target>` / `property:<class>.<prop>`。

- 稳定关系键（交 C3 / C4 的完整键族与真实回读样本）另见 `relation-keys.md` /
  `relation-keys.samples.json`；有效期对照表（交 B1 / B3 / A3）见 `r3-validity.md` /
  `boundary-matrix.csv`。

## 2. 实际请求 / 响应样例（真实抓取）

### 2.1 正常往返（供应商→订单 / 供应商→合同）

1) 写前校验（零写入）

```json
POST /api/v1/ontology/canvas/validate
{"edits":[{"kind":"CREATE_RELATION","sourceCode":"SUPPLIER","targetCode":"PURCHASE_ORDER","relationType":"SUPPLIES"}]}
→ 200
{"ok":true,"issues":[],"affectedClassCodes":["PURCHASE_ORDER","SUPPLIER"],
 "affectedEdgeKeys":["relation:PURCHASE_ORDER#CONTAINS#CONTRACT"]}
```

2) 只读身份直调保存（拒绝样例）

```json
POST /api/v1/ontology/canvas/drafts  (X-User-Roles: user)
→ 403（KnowledgeDraftChange 计数 == 0）
```

3) admin 建草稿（两条语义关系）

```json
POST /api/v1/ontology/canvas/drafts
{"draftKey":"ont07-roundtrip","edits":[
  {"kind":"CREATE_RELATION","sourceCode":"SUPPLIER","targetCode":"PURCHASE_ORDER","relationType":"SUPPLIES"},
  {"kind":"CREATE_RELATION","sourceCode":"SUPPLIER","targetCode":"CONTRACT","relationType":"CONTAINS"}]}
→ 201
{"draftKey":"ont07-roundtrip","status":"DRAFT","baseReleaseId":null,"createdBy":"anonymous",
 "items":[
   {"id":1,"itemOrder":1,"kind":"SEMANTIC_RELATION","operation":"CREATE","targetId":null,
    "payload":{"relationType":"SUPPLIES","sourceClassName":"SUPPLIER","targetClassName":"PURCHASE_ORDER"},
    "baseDigest":"44136fa3…","status":"DRAFT", …},
   {"id":2,"itemOrder":2,"kind":"SEMANTIC_RELATION","operation":"CREATE","targetId":null,
    "payload":{"relationType":"CONTAINS","sourceClassName":"SUPPLIER","targetClassName":"CONTRACT"},
    "baseDigest":"44136fa3…","status":"DRAFT", …}]}
```

4) 重新打开草稿（结构一致）

```json
GET /api/v1/knowledge-drafts/ont07-roundtrip → 200
{"draftKey":"ont07-roundtrip","status":"DRAFT","items":[ /* 与上条逐条一致（kind/operation/payload/targetId） */ ]}
```

5) 未批准不生效 + 未批准发布被拒

```text
生效表：ontology_relation 计数 == 0；画布读模型无这两条 RELATION 边（发布前不影响运行）
POST /api/v1/knowledge-drafts/ont07-roundtrip/publish {"version":"v-next"}
→ 409
{"details":{"code":"DRAFT_NOT_APPROVED","draftKey":"ont07-roundtrip","statuses":["DRAFT"]},
 "error":"草稿 ont07-roundtrip 当前状态 DRAFT，不允许 发布"}
```

6) 撤销连线（只落草稿）

```json
POST /api/v1/ontology/canvas/drafts
{"draftKey":"ont07-roundtrip-delete","edits":[
  {"kind":"DELETE_RELATION","sourceCode":"PURCHASE_ORDER","targetCode":"CONTRACT","relationType":"CONTAINS"}]}
→ 201
{"draftKey":"ont07-roundtrip-delete","status":"DRAFT","items":[
  {"id":3,"itemOrder":1,"kind":"SEMANTIC_RELATION","operation":"DELETE","targetId":1,"payload":{},"status":"DRAFT"}]}
```

生效关系 `PURCHASE_ORDER → CONTRACT (CONTAINS)` 在草稿未发布前仍在（**生效版无变化、不误删其他关系**）。

### 2.2 拒绝样例（同一批校验请求的真实问题码）

```json
POST /api/v1/ontology/canvas/validate  {"edits":[
  {"kind":"CREATE_RELATION","sourceCode":"SUPPLIER","targetCode":"SUPPLIER","relationType":"SUPPLIES"},
  {"kind":"CREATE_RELATION","sourceCode":"SUPPLIER","targetCode":"CONTRACT","relationType":"BOGUS"},
  {"kind":"CREATE_RELATION","sourceCode":"PURCHASE_ORDER","targetCode":"CONTRACT","relationType":"CONTAINS"},
  {"kind":"SET_PARENT","sourceCode":"SUPPLIER","targetCode":"CONTRACT","baseDigest":"0000…"},
  {"kind":"DELETE_RELATION","sourceCode":"SUPPLIER","targetCode":"CONTRACT","relationType":"SUPPLIES"}]}
→ 200 {"ok":false,"issues":[
  {"code":"SELF_RELATION","field":"targetClassCode", …},
  {"code":"INVALID_RELATION_TYPE","field":"relationType", …},
  {"code":"DUPLICATE_CODE","field":"relationType", …},
  {"code":"STALE_REVISION","field":"baseDigest", …},
  {"code":"TARGET_NOT_FOUND","field":"relationType", …}]}
```

| 拒绝场景 | 问题码 | 来源 |
|---|---|---|
| 自环语义关系 | `SELF_RELATION` | ONT-09 / C1 同码 |
| 非法关系类型 | `INVALID_RELATION_TYPE` | ONT-09 / C1 同码 |
| 重复边（既有或批内） | `DUPLICATE_CODE` | ONT-09 / C1 同码 |
| 过期修订（`baseDigest` 不符） | `STALE_REVISION` | 画布 / C1 同码 |
| 撤销不存在的连线 | `TARGET_NOT_FOUND` | 画布 / C1 同码 |
| 继承环 / 缺失父类 | `CYCLIC_INHERITANCE` / `MISSING_REFERENCE` | 既有（回归） |
| 只读身份直调保存 | HTTP `403`（零写入） | `requireAdmin` |
| 草稿层关闭（`ENABLE_KNOWLEDGE_DRAFT=false`） | HTTP `409` `details.code=ONT07_DRAFT_DISABLED` | 画布 |
| 未批准发布 | HTTP `409` `details.code=DRAFT_NOT_APPROVED` | C1 |

### 2.3 局部展开（C06）

```text
GET /api/v1/ontology/canvas?focus=class:SUPPLIER&depth=1 → 200
{"nodeCount":1,"edgeCount":0,"totalNodeCount":5,"totalEdgeCount":1}
```

（服务端用 `focus` + `depth` 只返回邻域；`total*` 保留全量规模供核对；未知 / 不可见聚焦 ⇒ `409`。）

## 3. 当前可用范围（`v152-int02/1.0` 下 C2 真实可用）

- **可用**：画布四视图（列表 / 卡片 / 层级树 / 画布，同一把 `objectKey`）、节点详情（含 #307 修复）、
  写前校验（零写入）、`CREATE_RELATION` / `DELETE_RELATION` / `SET_PARENT` / `SET_PROPERTY_REF`
  落草稿并重读、局部展开、本机布局偏好、待保存编辑撤销/重做、只读用户无写按钮 + 直调 403。
- **不在本包范围**：草稿审批 / 发布 / 批次撤销 / 投影重放的 UI（C1 端点已具备，画布只提供保存与重读；
  发布由审批角色在 C1 流程完成）；生产放行与部署。

## 4. 交接对象与接收回执

| 接收方 | 交付内容 | 回执 |
|---|---|---|
| C1（INT-02） | 本文件 + `canvas-roundtrip.samples.json` + 消费端契约测试（`test_v152_ont_07_canvas.py`） | **待联**（本轮未收到协作方回执；C1 契约未改，按合入版本消费） |
| C3（ONT-09） | 同码族问题码、拒绝样例、统一对象键；`POST /ontology/canvas/validate` 可作消费端参照 | **待联** |
| C4（ONT-08） | `CREATE_RELATION → SEMANTIC_RELATION/CREATE` 映射与统一对象键 | **待联**（#308 在主线快照外，C4 自行处理） |

## 5. 复跑条件

```bash
# 1) 隔离库 + 真实链路用例（含草稿往返与拒绝样例）
cd backend
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c2' \
  .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_ont_07_canvas.py \
  app/tests/integration/test_v152_ont_07_canvas.py
# 2) 重抓往返样例（会 TRUNCATE 隔离库）
TEST_DATABASE_URL='…' .venv/bin/python \
  ../Harness/changes/2026-12-27-v152-ont-07/tools/capture_canvas_roundtrip.py \
  ../Harness/changes/2026-12-27-v152-ont-07/canvas-roundtrip.samples.json
```

跨包联调复跑条件：C3 / C4 完成各自入口接线并给出接收回执后，用同一业务样本
（`SUPPLIER → PURCHASE_ORDER (SUPPLIES)` / `SUPPLIER → CONTRACT (CONTAINS)`）与同一版本号重放。
