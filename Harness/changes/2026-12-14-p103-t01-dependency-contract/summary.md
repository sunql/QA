# P1-03.T01 最小依赖契约 — 汇总

任务书（P1-03 T01）：

> 冻结最小契约：执行期依赖、证据及权限策略指纹。**dependency-v1.json 给出完整、
> 未知、权限收窄三种样例**，双方用相同夹具。P1-03 负责记录当时的依赖，
> P0-09 负责当前授权，避免重复建表。

## 结论先行

- **契约冻结**：`dependency-v1.json` 三样例（complete / unknown / narrowed）；
  落库形态 = `session_message` 三个可空列（迁移 **0209**，不新增表）。
- **写入半边已闭环**：执行守卫 asset 判定通过处经 ContextVar 传递快照，
  对话唯一落库点随 assistant 行持久化（指纹 + 单调版本 + 资产键列表）。
- **未知语义**：三列 NULL = 存量行 / 无身份路径 / 无数据执行 ⇒ 消费侧按
  「无法判定 J03」处理。**本批不改未知行的放行行为**（决策项，见「未做」）。
- **J03 消费半边（比对 + 隔离）不在本批**——先冻结契约，消费侧随 P0-09.T01
  的 J03 项接入（评审顺序建议第 2 位）。

## 变更清单

| 文件 | 内容 |
|---|---|
| `backend/alembic/versions/0209_session_message_dependency_snapshot.py` | `session_message` + 3 可空列（fingerprint / version / assets），纯加列可逆 |
| `backend/app/domain/models.py` | `SessionMessage` 三列 ORM（默认 NULL） |
| `backend/app/services/policy_decision_recorder.py`（新） | ContextVar 快照载体：record / peek / clear |
| `backend/app/services/data_access_guard.py` | asset 判定**通过**处 record（拒绝路径不留快照） |
| `backend/app/services/chat_context.py` | `_storeSessionMessages` 落库三列（同事务读单调版本） |
| `Harness/changes/2026-12-14-p103-t01-dependency-contract/dependency-v1.json` | 契约夹具（三样例） |
| `backend/app/tests/unit/test_policy_decision_recorder.py` | 6 条：三原语 + 契约形状 + 列默认 |
| `backend/app/tests/integration/test_p103_dependency_contract.py` | 4 条：守卫记录段（通过/拒绝）+ 落库写入段（有/无快照） |

## 快照口径（与任务书 §3.1 对齐）

| 逻辑要素 | 本批落点 | 说明 |
|---|---|---|
| session_id / message_id | 消息行本身 | 无需新列 |
| datasource_id | 快照 datasourceId | 诊断；落库列暂不含（指纹已含） |
| assets（asset_keys） | `policy_assets` JSONB | 判定通过的规范资产键 |
| row/column/mask 策略 | 并入 `policy_fingerprint` | `computePolicyVersion` 的输入即含三类策略 |
| row_policy_fingerprint | `policy_fingerprint`（SHA-256[:16]） | **分开保存的版本**见下 |
| policy_version | `policy_version`（P0-07 单调计数） | 指纹 ≠ 版本：版本变化 ⇒ 重算指纹再比对，旧指纹不作放行凭证 |
| execution_id | `null`（预留） | P1-03.T03 落执行号前恒 null |
| document_versions / semantic_release_id | 本批不含 | doc_qa/wiki_qa 维度（T05），契约 JSON 已留字段 |

## 未做（决策项 / 后续批次）

- **unknown 行的放行行为未改**：本批只落契约。把「存量行指纹未知 ⇒ 隔离」
  一次推开会让**全部存量历史**被隔离——需要业务确认追溯强度后再切。
  在此之前 J03 保持「阻塞（缺真实指纹）」的登记口径。
- **J03 消费半边**（当前指纹重算 + 比对 + 隔离）随 P0-09.T01 下一步接入。
- **doc_qa / wiki_qa 维度**（document_versions / semantic_release_id 落库）随 T05。
- **legacy 模式**不记录（无结构化判定可记）——与「legacy 逐字不变」边界一致。
- **多步消息**取最后一次执行的判定（v1 简化，模块 docstring 已注明）。

## 工作包信息

```
工作包  P1-03.T01 最小依赖契约
基线     main be7a2247（T07 三轮后）；分支 feat/p009-b3-t03
验证     6 单测 + 4 集成 + 0209 往返（exit 0）；chat/状态/历史回归全绿
迁移     0209 纯加列可逆；downgrade exit 0
```
