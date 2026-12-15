# P1-02 统一知识服务 —— 验证记录（verification）

> 分支 `feat/p1-02-knowledge-service`（基点 `6bbbcb82`）· 专用库 `qa_metadata_test_p102`（5433，alembic head `0213`）
> `TEST_NEO4J_URI=bolt://localhost:7688`（测试实例；**7687 = 生产端口，未触碰**）

## 1. 实测命令与结果（主控复跑）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `backend/.venv/bin/python -m pytest -q -p no:randomly app/tests/unit/test_knowledge_unified_service.py` | **19 passed** in 10.40s | 0 |
| `backend/.venv/bin/python -m pytest -q -p no:randomly app/tests/unit/ -k "knowledge or goldset or fusion or budget"` | **394 passed**, 10100 deselected in 214.82s | 0 |

## 2. TDD 证据（RED → GREEN）

### 2.1 fail-closed 收窄（**越权防线**，T03）

代理被限流中断时该修正**未落盘**，由主控接手完成。RED 形态（修正前）：

```
FAILED app/tests/unit/test_knowledge_unified_service.py::test_invisibleEntityKeysYieldEmptyResult
FAILED app/tests/unit/test_knowledge_unified_service.py::test_expansionDoesNotWidenPermission
FAILED app/tests/unit/test_knowledge_unified_service.py::test_deniedAndEmptyShareSameMessage
```

根因：收窄把「请求点名的不可见对象」变成**空 `entityKeys`** ⇒ 路由侧把「空过滤」理解为
「不按对象过滤」⇒ **全都返回**（= 把不可见对象名下的知识放出去 = 越权）。

修正：调用方在收窄后短路 —— **请求点名了对象、而交集为空 ⇒ 直接返回 EMPTY**，
且对外话术与「无命中」相同（不泄露「存在但无权」）。

### 2.2 来源路标注（T05）

```
FAILED app/tests/unit/test_knowledge_unified_service.py::test_sameKnowledgeFromTwoRoutesMerged
E  assert {'DOCUMENT'} == {'document', 'ontology'}
```

根因：融合候选未传 `route` ⇒ `sourceRoute` 回退到 `item.channel`（`DOCUMENT`）
⇒ 同一知识被两路召回时通道集合错。修正：`FusionCandidate(..., route=route)`。

### 2.3 附带修正

`UnifiedRequest.domain` 在收窄重建时**丢失**（构造器未透传）⇒ 已补。

## 3. 覆盖

| 文件 | 覆盖 |
|---|---|
| `app/services/knowledge/unified_retrieval.py` | 新增（编排 + 收窄 + fail-closed 短路） |
| `app/services/knowledge/fusion.py` | 改动（候选 route 通道并集） |
| `app/tests/unit/test_knowledge_unified_service.py` | 新增 19 条 |

## 4. 未在本轮取得的证据（如实登记）

- **全量后端回归**：未在本地跑（同机有包并行、且本地全量数字不作验收依据）⇒ 由 CI 裁决。
- **端到端金标复跑**：需真实语料 + 真实 Milvus ⇒ 留给 CI/生产窗口。
- **回退演练**：未做（本包**未新增迁移**、不改数据模型 ⇒ 回退 = `git revert`）⇒ 见 `rollback.md`。
