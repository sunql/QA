# P1-03.T02 验证记录

测试库：`postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test`
（alembic 版本 `0209`，与 main 一致），`TEST_NEO4J_URI=bolt://localhost:7688`。
每条命令独立进程、串行（**同一测试库不可并发跑** —— 并发会 TRUNCATE 互锁，
表现为 `DeadlockDetectedError` 与假红）。

## 1. 新增用例

| 套件 | 结果 | 覆盖 |
|---|---|---|
| `app/tests/unit/test_dependency_status.py` | 12 passed | 状态词与 T01 契约夹具**同源**校验；三样例经派生函数同结论；派生表（recorded/current 任一缺失 ⇒ unknown）；**DTO 边界钉住词汇表**（拼错构造时报错） |
| `app/tests/unit/test_policy_fingerprint_write_guard.py` | 12 passed | **来源感知**的写入点守卫（见下）；含**守卫自测** |
| `app/tests/unit/test_p103_t02_reference_loss_baseline.py` | 11 passed | L1–L4 + 四条生成链路各自的「制度解释」丢失点 |
| `app/tests/integration/test_p103_t02_legacy_baseline.py` | 8 passed | 判据 A：导出 / 单条导出 / 会话列表 / fork 副本 / /messages 五路同判；判据 B：`policy_status` 三态 |

### 写入点守卫：为什么是「来源感知」而不是「位置白名单」

初版守卫按**位置**白名单（只允许 `chat_context._policySnapshotColumns` 一个
写入点）。安全评审指出：fork 继承快照是**合法**的第二个写入点，若继续用位置
白名单，自然的「修法」就是把 fork 也加进白名单 —— 那恰好毁掉守卫要区分的
两件事（**继承既有执行** vs **按当前策略重算**）。

⇒ 改为按**来源（provenance）**判定：

| 来源 | 判据 | 允许 |
|---|---|---|
| `execution-snapshot` | 所在函数读了 `peekPolicyDecision()` | ✅ 执行时那一刻的判定快照 |
| `inherit-from-row` | 值是既有行的同一列（`row.policy_fingerprint`，中间无函数调用） | ✅ 复制（fork 副本没重新执行过） |
| 其余 | — | ❌ 来源不明 ⇒ 拦下 |

并额外硬性禁止：写入点所在函数调用 `computeCurrentFingerprint` /
`computePolicyVersion`（= 按**当前**策略重算 ⇒ 正是「伪造当时指纹」）。

扫描范围：`backend/app` + `backend/scripts` + **`backend/alembic`** +
`backend/*.py`（回填脚本最可能落的位置）；**排除** `app/tests/`（测试有权
手工种指纹）。

检出的写入形态：ORM 行构造、`update()/insert().values(...)`、`setattr`、
下标赋值、原始 SQL（`SET policy_fingerprint` / `INSERT (... policy_fingerprint`）。

**守卫自测**（防空集假绿）：7 种伪造写法必须被抓到 ——

```
orm-row-constructor / core-update-values / core-insert-values /
setattr / subscript-assign / raw-sql / recomputed-under-current-policy
```

外加一条反例：`ChatMessageRead(policy_fingerprint=...)`（**DTO 读**）**不得**
被当成写入点。

⇒ 这条自测在开发中**当场抓到了守卫自己的漏洞**：`setattr` 的检测被嵌在
「写库调用」判断里 ⇒ `setattr(row, "policy_fingerprint", fp)` 检不出来。
已修（`setattr` 判定移出 ORM 写判断）。

**已知边界（明写，不默默放过）**：动态 SQL（``text(f"UPDATE ... SET {col} = ...)``）
与动态列名（`cols["policy_" + "fingerprint"]`）是 AST 守卫够不到的刻意绕过；
兜底是「本仓没有任何原始 SQL 写这一列」+ 代码评审。

### 判据 A 的关键用例（RED-before 已验）

修复前 `session_history_service._hiddenAssistantIds` 构造
`MessageVisibilityInput` 时**不传** `policy_fingerprint`（指纹虽已在 SELECT 里
取到却被丢弃）⇒ 收窄判定整条跳过 ⇒ 导出照出旧聚合值。

RED 实测（`git stash push app/services/session_history_service.py` 后同批跑）：

```
3 failed, 4 passed in 7.81s
FAILED …::test_export_payload_isolates_narrowed_answer
FAILED …::test_single_turn_export_of_narrowed_answer_is_404
FAILED …::test_chat_history_preview_isolates_narrowed_answer
```

失败信息（列表预览那条，原文）：

```
AssertionError: 指纹不一致 ⇒ 列表摘要不得照出旧聚合值
assert '合计 5000 万；按《… 3000 万需总监审批。'
    == '该回答依赖的数据权限已变更，内容已隔离；如需继续，请重新发起查询。'
```

⇒ **恰好**三条交付面用例转红（判据 B 的状态用例不受影响，它们走
`/messages`，本就是对的）。恢复修复后全绿。

修复后三处均携带指纹 ⇒ 与 `/messages` 走同一条判定，日志可见
`event=HISTORY_POLICY_NARROWED recorded=0000000000000000 current=3a089fa85893ea9b`。

### 判据 B 的关键用例

| 用例 | 期望 | 结果 |
|---|---|---|
| `test_legacy_row_is_marked_unknown_and_still_released` | `policyStatus=unknown`，**正文照常**（放行行为不变） | passed |
| `test_matching_fingerprint_is_marked_complete` | `policyStatus=complete` | passed |
| `test_narrowed_row_is_isolated_and_marked_narrowed` | `policyStatus=narrowed` + 正文隔离 | passed |

### 开发期实测到的一处缺陷（已修）

写 fork 用例时**实测**到 `HistoryVisibility._dependencyStatus` 在
「无法归因到唯一数据源」时崩了：

```
AssertionError
app/services/history_visibility.py:366: in _currentFingerprint
    assert datasource is not None
```

原因：`_currentFingerprint` 要求唯一数据源（`datasource is not None`），
而 fork 副本**不复制** `session_query_state` ⇒ 数据源数为 0 ⇒ 判定本身
已经返回「隔离」，但状态标记却先崩了。修法：`_dependencyStatus` 在调
`_currentFingerprint` **之前**判「无法归因 ⇒ unknown（不可证）」。

⇒ 这条是**本批新代码引入的路径**（原先没有状态标记这步），已随本批修掉。
（安全评审独立复现并确认该修复有效。）

### fork 副本的两层语义

`test_forked_copy_inherits_execution_snapshot` 断言两件事：

1. 副本行继承执行时快照（`policy_fingerprint` 与原行一致）；
2. 副本**没有**数据源归因 ⇒ 状态 `unknown`（不可证）、内容按既定口径隔离。

第 2 条是**既有行为**（fork 不复制 `session_query_state` ⇒ 副本里的数据回答
本就整条隔离，`/fork` 路由 docstring 已写明）。但这份降级**不是永久的** ——
fork 主人一旦续问，副本会话就有了 `session_query_state` ⇒ 复制来的消息变得
可归因 ⇒ **修复前**收窄判定被跳过 ⇒ 在更宽范围下算出的旧聚合值会被放给
fork 主人。继承快照 ⇒ 「fork + 续问」链路上收窄判定同样生效（真实闭合）。

## 2. 评审处置（两轮安全评审 + 两轮代码评审）

安全评审在**本分支自己的代码上**跑出了两条 HIGH，**都已修**：

| 发现 | 级别 | 处置 |
|---|---|---|
| 写入点守卫按**位置**白名单 ⇒ fork 继承快照这种合法写入会逼着放宽白名单，恰好毁掉守卫要区分的两件事（继承既有执行 vs 按当前策略重算） | HIGH | 守卫改为**按来源判定**；扫描范围扩到 `backend/alembic/` + `backend/*.py`；新增**守卫自测** |
| 守卫漏检 `update()/insert().values()`、`setattr`、下标赋值、原始 SQL | HIGH | 四类写入形态全部纳入；`setattr` 的漏洞是**守卫自测当场抓出来的**（检测被嵌在「写库调用」判断里） |

代码评审：**APPROVE**（0 CRITICAL / 0 HIGH / 2 MEDIUM / 5 LOW）。处置见
summary「评审处置」表：MEDIUM 2 项（`narrowed` 方向性 —— 明写边界不改正文；
DTO 词汇表强制 —— 已改），LOW 5 项（3 项已改、2 项登记）。

⚠️ 两份评审都提醒的**并发陷阱**：本仓的测试库是**单库**，两个 pytest 进程
并发跑会互相 TRUNCATE ⇒ 表现为 `DeadlockDetectedError` /
`UniqueViolationError` 与**假红**。本批开发期间多次被它误导
（评审agent 的测试跑与我的验证跑撞车）。⇒ **同一测试库不可并发跑**；
发现假红先确认有没有别的 pytest 在跑（`ps aux | grep pytest`），
再清理残留连接（`pg_terminate_backend` 掉 `idle in transaction` 的）。
被杀掉的 pytest 会留下**僵尸连接**持有锁 ⇒ 后续 TRUNCATE 全部排队。

## 3. 回归

| 批次 | 套件 | 结果 |
|---|---|---|
| ① 新增 | 四个新套件 | **43 passed** |
| ② 集成回归 | `test_p103_dependency_contract.py`（T01 契约 + J03）/ `test_p0_09_t02_visible_history.py` / `test_p0_09_t01_asset_key_gate.py` / `test_p0_08_c05.py` / `test_p0_09_t03_public_example.py` | **55 passed** |
| ③ chat/历史/文档问答 | `test_chat_api.py` / `test_chat_service_state.py` / `test_history_replay_api.py` / `test_doc_qa_api.py` / `test_chat_history_api.py` | **89 passed** |
| ④ chat 单测 | `test_chat_service.py` / `test_chat_document_context.py` / `test_policy_decision_recorder.py` / `test_chat_steps_snapshot.py` / `test_chat_response_tier_fields.py` / `test_chat_service_stream.py` | **228 passed** |

**合计 415 passed / 0 failed。**

⚠️ 中途出现过 4 条**假红**（`test_dto_pins_the_vocabulary` ×1、
`test_p0_09_t02_visible_history.py` ×3），根因**不是代码**：
(a) `test_dto_pins_the_vocabulary` 是我在批次跑完后才写的断言解包写错
（`Literal` 嵌在 union 里要再拆一层），已修；
(b) 三条 P0-09 用例失败时，同一测试库上**还有别的 pytest 在跑**（我为修
断言自己起了一个并发跑），我为解锁又 terminate 了其中一条**活着的**连接
⇒ 那三条用例的连接被掐断。**在独占该库的环境里重跑 ⇒ 22 passed**（两个
文件合跑）。⇒ 教训见上节「并发陷阱」。

## 4. 迁移

无新增迁移（0209 已在 main）。

## 5. 边界（本批明确不做）

- **unknown 的放行行为未改**：沿用 P1-03.T01 决策（推开会隔离全部存量历史，
  需业务确认追溯强度）。本批只把 unknown **标记**出来。
- **`policy_status` 的 `narrowed` 不改变既有隔离语义**：收窄仍由 J03 隔离，
  状态字段只是把「范围状态」显式化。
- **多步消息**：行级单指纹覆盖不了全部步骤（ContextVar 覆盖式写入）⇒
  顶层无 SQL 的多步消息状态恒为 `unknown`（**刻意**：宁可标不可证，
  也不把「最后一个数据步的指纹」当作整条回答的范围凭证）。
- **前端不消费** `policyStatus` / `policyFingerprint`（`frontend/src` 无引用），
  两个字段都是纯服务端判据。
- **三个残余交付面**（续问元数据 / 证据哈希 / 公共示例）与「指纹只覆盖实到列」
  的契约改动：见 summary「残余面」，随 T03 收口。

## 6. 静态检查

```
ruff check（dependency_status / history_visibility / session_history_service /
            session_fork_service / schemas / 三个新测试文件）→ All checks passed
```

（`history_visibility.py` / `session_history_service.py` / `schemas.py` 本就
带 30 条历史 lint 告警；本批**新增 0 条** —— 改动前后计数一致。）
