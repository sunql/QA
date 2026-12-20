# 变更：v14-wiring 上游契约接线消费线 — Verification（可复算证据）

> 环境严格隔离：专用 PG 测试库 `qa_metadata_test_v14wire`（**5434**，禁连 5433）·
> Neo4j `bolt://localhost:7688`（禁连 7687）· Milvus 逻辑库 `qa_v14wire`
> （`MILVUS_URI=http://127.0.0.1:19531` **死端口**，本包不依赖真实 Milvus）。
> 后端测试串行：`python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly ...`

---

## 1. 环境与基线

| 项 | 值 |
|---|---|
| 工作区 / 分支 | `.worktrees/v14-wire` / `fix/v14-batch47-wiring` |
| 基线 | `58b3d15c`（= 最新 main） |
| `TEST_DATABASE_URL` | `postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14wire` |
| `TEST_NEO4J_URI` | `bolt://localhost:7688` |
| `MILVUS_TEST_DB_NAME` / `MILVUS_URI` | `qa_v14wire` / `http://127.0.0.1:19531`（死端口，不需真实 Milvus） |
| 迁移 head（**改号前**实测） | `alembic heads` → `0222 (head)`；`alembic branches` → 空 ⇒ 单 head |
| 迁移落地（**改号前**实测） | `alembic upgrade head` 实跑通过（`0221 -> 0222`） |
| 迁移 head（**改号后**） | ⚠️ **本基线无 `0222`**（P1-08 PR #270 未合入 main）⇒ `alembic heads` / `upgrade head` 报 `KeyError: '0222'`（**编排顺序**问题，非本包缺陷）⇒ 改号后改用**静态校验**（§2.6） |

---

## 2. 测试摘要

### 2.1 受影响既有套件回归（unit）

```
pytest app/tests/unit/test_v14_ont04_query_contract.py \
       app/tests/unit/test_v14_ont05_policy.py \
       app/tests/unit/test_v14_p104_contract.py \
       app/tests/unit/test_v14_p104_runtime.py \
       app/tests/unit/test_orm_schema_ssot.py \
       app/tests/unit/test_schema_drift.py \
       app/tests/unit/test_orm_check_constraints.py -q -p no:randomly
→ 121 passed        退出码 0
```

| 套件 | 用例数 | 结论 |
|---|---|---|
| `test_v14_ont04_query_contract.py`（ONT-04） | 16 | 全绿（**既有断言未改**） |
| `test_v14_ont05_policy.py`（ONT-05） | 17 | 全绿 |
| `test_v14_p104_contract.py` / `test_v14_p104_runtime.py`（P1-04） | — | 全绿 |
| `test_orm_schema_ssot.py` / `test_schema_drift.py` / `test_orm_check_constraints.py`（迁移漂移守卫） | — | 全绿（**改号前的等价迁移** `0222`→`0221` 上实测 ORM ↔ DB 一致；改号后以 §2.6 静态校验复核） |

### 2.2 受影响既有套件回归（integration）+ 本包新增用例

```
pytest app/tests/integration/test_v14_ont04_instances.py \
       app/tests/integration/test_v14_ont04_knowledge_evidence.py \
       app/tests/integration/test_v14_ont05_sandbox.py \
       app/tests/integration/test_v14_ont05_idempotency.py \
       app/tests/integration/test_v14_p104_contract_api.py \
       app/tests/integration/test_v14_wiring_ont04_c4.py \
       app/tests/integration/test_v14_wiring_ont05_context.py -q -p no:randomly
→ 61 passed        退出码 0
```

| 套件 | 用例数 | 结论 |
|---|---|---|
| `test_v14_ont04_instances.py` | 9 | 全绿 |
| `test_v14_ont04_knowledge_evidence.py` | 9 | 全绿 |
| `test_v14_ont05_sandbox.py` | 19 | 全绿（探针：零真实业务增量 / 零外发） |
| `test_v14_ont05_idempotency.py` | 7 | 全绿 |
| `test_v14_p104_contract_api.py` | — | 全绿 |
| **`test_v14_wiring_ont04_c4.py`（本包新增）** | **4** | 全绿 |
| **`test_v14_wiring_ont05_context.py`（本包新增）** | **5** | 全绿 |

### 2.3 语义发布 / P1-10 旁路回归

```
pytest app/tests/integration/test_semantic_release_api.py \
       app/tests/integration/test_semantic_release_service.py \
       app/tests/integration/test_semantic_registry_service.py \
       app/tests/integration/test_semantic_release_constraints.py \
       app/tests/integration/test_semantic_release_route_auth.py \
       app/tests/integration/test_v14_p110_open_api_mcp.py -q -p no:randomly
→ 183 passed        退出码 0
```

（发布版本体系与 P1-10 开放 API 零回归 ⇒ W2 复用 ONT-03 发布版本未破坏既有发布闸门。）

### 2.4 前端

```
cd frontend && ./node_modules/.bin/tsc -b          → 退出码 0
cd frontend && ./node_modules/.bin/vitest run \
     src/tests/ont04Knowledge.test.tsx src/tests/ont05Actions.test.tsx
→ 25 passed（16 + 9）        退出码 0
```

### 2.5 静态检查

| 检查 | 结果 |
|---|---|
| `ruff check`（本包改动全部 `.py` 文件，逐个） | **All checks passed** |
| `git diff --check` | **通过**（无空白/行尾问题） |

### 2.6 改号后的迁移静态校验（`alembic upgrade` 不可用的替代校验）

因本基线缺 `0222`（#270 未合入 main），`alembic upgrade head` **必然失败**
（实测 `KeyError: '0222'`）⇒ 改用**静态校验**，逐项结果：

| 校验项 | 方法 | 结果 |
|---|---|---|
| `revision` / `down_revision` 字面量 | `ast.parse` + `ast.literal_eval` | `revision = "0223"`、`down_revision = "0222"` ✅ |
| 迁移文件无语法错误、`upgrade` / `downgrade` 齐备 | `ast.parse` + 顶层函数名扫描 | ✅（`upgrade` / `downgrade` 均在） |
| 与 ORM 模型一致（列名 / 类型 / 可空 / server_default） | 直接读 `Ont05Intent.__table__` / `Ont05Run.__table__` | `step_id VARCHAR(64) nullable=True`；`attempt INTEGER nullable=False server_default='0'` ✅ |
| 迁移涉及的表名与 ORM 表名一致 | AST 取 `_TABLES` 字面量 ∩ ORM `__tablename__` | `['ont05_intent', 'ont05_run']` == ORM ✅ |
| ruff | `ruff check alembic/versions/0223_v14_wiring_execution_context.py` | All checks passed ✅ |

⚠️ **本地测试库已复位**：`ont05_intent` / `ont05_run` 的 `step_id` / `attempt`
两列已删除、`alembic_version` 已回退到 `0221` ⇒ 恢复到「0223 未应用」的干净状态，
#270 合入 + rebase 后 `alembic upgrade head` 会依次应用 `0222` → `0223`。

⚠️ **改号不等于缺陷**：当前本地跑 `pytest` 会在 conftest 的 `alembic upgrade head`
阶段报 `KeyError: '0222'`（实测）—— 这是**编排顺序**问题（缺 P1-08 的 0222），
**不是本包缺陷**；本包已有的实测数据（121 / 61 / 183 / 97 passed）**沿用**，
**未因改号篡改任何断言**。

**复跑条件**：**#270（`0222_ai_applications.py`）合入 main → rebase 本分支 → 跑全套**
（unit 121 / integration 61 + 本包 9 / 语义发布 183），确认 `alembic heads` 为单 head
`0223` 且漂移守卫全绿。

---

## 3. 本包新增用例逐条判据

### 3.1 `test_v14_wiring_ont04_c4.py`（W1）

| 用例 | 判据 | 结果 |
|---|---|---|
| **V1 开关关 = 旧行为** | `c4.available=false`；`c4.reason="C4_NOT_DELIVERED"`；`c4.contractVersion=null`；`c4.semanticReleaseId=null`；`semanticVersion=null`；`source="LEGACY_PENDING_DELIVERY_QUERY"`；`state="READY"`；`summary` 非空；`warnings` **逐字**等于接线前文案 | ✅ |
| **V2 开关开 + C4 可用 = 消费** | `c4.available=true`；`reason=null`；`contractVersion="p1-04/c4/v1"`；`c4.semanticReleaseId == release.id`；`c4.semanticManifestHash == release.manifest_hash`；`c4.semanticReleaseStatus="ACTIVE"`；`semanticVersion=="2026.12.20-w1"`；`c4.unit=="件"`；`metric.unit=="件"`；`c4.grain=={"timeUnit":"NONE","timeProperty":None}`；`c4.filters==[{"property":"supplier_code","operator":"IN","value":None,"values":["JIA"]}]`；`c4.timeWindow.property=="expected_date"`；`c4.timeWindow.boundary=="LEFT_CLOSED_RIGHT_OPEN"`；`c4.effectiveOrgCodes==["A"]`；`c4.source.datasourceName==<真实数据源名>`；`c4.source.bindingRole=="BASE"`；`c4.queryHash` 非空；`c4.instanceKeyContract.orgProperty=="org_code"`；`c4.unmappedLegacyFilters==[]`；legacy 汇总仍在（`source` 不变、`summary.openLines>=1`） | ✅ |
| **V3 开关开 + 无发布 = 诚实降级** | `c4.available=false`；`c4.reason=="c4_release_unavailable"`；`semanticVersion=null`；`c4.semanticReleaseId=null`；`state="READY"`；warnings 含 `c4_release_unavailable` | ✅ |
| **V4 越权组织 = 拒绝** | 请求 `orgCodes=B`（主体只有 A）⇒ `c4.available=false`；`c4.reason=="c4_org_forbidden"`；`semanticVersion=null`；汇总无越权组织数据（`openLines==0`） | ✅ |

**实测样例（V2 真实响应节选，隔离库实跑）**：

```json
"c4": {
  "available": true, "reason": null, "contractVersion": "p1-04/c4/v1",
  "semanticReleaseId": 1, "semanticReleaseStatus": "ACTIVE",
  "semanticManifestHash": "0cba36bc66d97bca9835ba1f6c6b16d7a9f41d0ed6e509454f5bb54b2eb90c26",
  "source": {"sourceKey": "ont04-thbi-pg-9cf5919b:thbi.dwd_purchase_order_dtl",
             "datasourceName": "ont04-thbi-pg-9cf5919b", "bindingRole": "BASE"},
  "grain": {"timeUnit": "NONE", "timeProperty": null}, "unit": "件",
  "metrics": [{"metricName": "overdue_open_qty", "unit": "件", "kpiCodes": ["OVERDUE_LINES"]}],
  "filters": [{"property": "supplier_code", "operator": "IN", "values": ["JIA"]}],
  "timeWindow": {"property": "expected_date", "dateFrom": "2025-12-14",
                 "dateTo": "2026-12-14", "boundary": "LEFT_CLOSED_RIGHT_OPEN"}
}
```

（`dateFrom/dateTo` 由固定时钟 `2026-12-14` 推导 ⇒ 时间窗确由 C4 计算，非本地拼装。）

### 3.2 `test_v14_wiring_ont05_context.py`（W2 / W3）

| 用例 | 判据 | 结果 |
|---|---|---|
| **V5 无发布 = 显式占位** | `versions.semanticVersion=="ONT05-SANDBOX-V1"`；`versions.semanticVersionSource=="SANDBOX_PLACEHOLDER"`；`versions.semanticVersionReason=="c4_release_unavailable"`；`semanticReleaseId is None`；`semanticManifestHash is None`；摘要语义版本与快照一致 | ✅ |
| **V6 有发布 = 真实版本** | `versions.semanticVersion=="2026.12.20-ont05"`；`semanticVersionSource=="SEMANTIC_RELEASE"`；`semanticVersionReason is None`；`semanticReleaseId==release.id`；`semanticManifestHash==release.manifest_hash`；摘要语义版本一致；**落库意图** `intent.versions` 同值；**落库授权凭据** `grant.semantic_version=="2026.12.20-ont05"` | ✅ |
| **V7 执行上下文同源** | 在 A02 `executionScope(executionId=uuid4(), stepId="42", attempt=3)` 内调用 ⇒ 响应 `executionId==str(uuid)`、`stepId=="42"`、`attempt==3`、`organization=="ORG_A"`；**落库意图** `execution_id` / `step_id` / `attempt` / `organization_code` 与之一致 | ✅ |
| **V7b 无执行上下文** | `executionId` 非空（服务端生成）；`stepId is None`；`attempt==0`；`organization=="ORG_A"` | ✅ |
| **V8 沙箱门禁 + 零副作用** | 探针 `assertZeroRealDelta`（真实业务表零增量）；`networkAttempts` / `outboundAttempts` 均为空；模拟处理器调用 1 次（隔离账本）；响应 `draftId is None`；`businessTaskId is None`；`organization=="ORG_A"` | ✅ |

---

## 4. 边界与不放宽的证据

| 检查项 | 证据 |
|---|---|
| 开关默认关 ⇒ 旧行为 | V1（逐字段 + warnings 逐字断言）；`ENABLE_SEMANTIC_QUERY` / `ENABLE_OBJECT_KNOWLEDGE` / `ENABLE_ONTOLOGY_ACTIONS` 三开关默认关（`app/config.py` 未改） |
| 前端角色 / 组织 / 数据源不作授权依据 | V4（越权组织 ⇒ `c4_org_forbidden`）；C4 侧身份/组织/来源由 `CurrentUser` 推导（`runtime_semantic_compiler.actorScopeFromUser`）；C6 DTO `extra="forbid"` 未改 |
| 无第二套语义版本体系 | W2 全部经 `resolveSemanticVersionRef` → ONT-03 `semantic_release`；`alembic heads` 单 head；迁移只**加列**不建表 |
| 沙箱硬门禁未放宽 | `ont05_policy.assertSandboxEnabled` 三条件未改；`READ_ONLY_HANDLER_REFS` 未改；ONT-05 既有 26 例探针套件全绿 |
| 零业务写入 / 零外发 | V8 探针 + ONT-05 既有探针套件 |
| 未写 0 / 未编造版本 | V3 / V5：`semanticVersion=null`、占位带来源标注 |

---

## 5. 未执行 / 待上游的项（如实登记）

| 项 | 状态 | 原因 / 复跑条件 |
|---|---|---|
| **W4 P1-10 委托授权对接 P1-08** | **未执行（真实阻塞）** | P1-08 未合入 main（`git merge-base --is-ancestor 6ded7822 HEAD` = 1；P1-08 只在 `feat/v14-p1-08`）⇒ 无权威应用清单可接 ⇒ 保持 fail-closed，**不凭空造清单**。P1-08 合入 main 后重跑 P1-10 的 C02/C03/C04/C09 与 T07 |
| ONT-04 汇总数值改由 C4 执行层回填 | 未做 | P1-04 交付的是**编译端点**（`rows=[]`）；「授权查询服务执行同一编译结果」未交付 ⇒ 汇总仍走 legacy 构形（`source` 如实标注） |
| 生产部署 / 生产联验 | 未做 | 本包只提交，未 push / 未开 PR / 未合并；任务书禁止生产变更 |
| G1 / G2 / G3 签署 | 未做 | 需签署人；ONT-05 模拟结果**未**计入 G3 |
| CI 基线重算 | **未做（本包声明需重算）** | 归 B03：新增 2 个 integration 文件 ⇒ 集成分片轮转；`baseline.csv` 的 `core-suite` 节点分布需重算 |
| **本包 CI 在 #270 合入前跑** | **会失败（预期）** | `alembic upgrade head` 找不到 `0222` ⇒ `KeyError: '0222'`（实测）。**编排顺序**问题，不是本包缺陷；#270 合入 + rebase 后即恢复 |
| **改号后重跑全套** | **待 #270 合入后执行** | 本包已有的 121 / 61 / 183 / 97 passed 为**改号前等价迁移**上的实测数据，沿用不改 |
| 三轮 CI 对照 / A5-Chat 对照 | 未做 | 需远程 CI；本包不代跑 |
