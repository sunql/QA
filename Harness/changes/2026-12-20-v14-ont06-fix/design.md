# ONT-06 缺口修复线 · 设计（design）

> 原则：复用既有权限/查询/缓存实现；**绑定无法区分组织/状态时不猜**（fail-closed）；
> 不改 ONT-06 预期迁就实现；缺口关闭后同步收紧测试断言。

## 1. C07 撤权后历史重验（安全）

### 1.1 问题与既有口径

- ONT-06 复现：`getCopilotConversation` 直接返回 `run.final_answer`，`GET /agent-runs/{id}`
  直接返回 `runToRead(run)`；撤权（B 行谓词收窄）后旧回答仍可见。
- 既有 D05/D06 口径（复用而不是新建第二套）：
  - 会话级：`sensitive_access_gate.assertSensitiveAccessCurrent`（权威库重算；
    完全失权 ⇒ `TableAccessDenied` 403 / 权威不可用 ⇒ `TableAclUnavailable` 503）；
  - 逐条回答：`history_visibility.HistoryVisibility`（SQL 仍可解析 → 资产级仍授权 →
    执行时 `policy_fingerprint` 与当前重算指纹一致；否则隔离为
    `ISOLATED_HISTORY_CONTENT`）；身份缺失 / admin 不逐条过滤（同 `HistoryVisibility.build`）。

### 1.2 实现

| 层 | 改动 | 说明 |
|---|---|---|
| `data_access_guard` → `policy_decision_recorder` | `PolicyDecisionSnapshot` 增 `sql` 字段；asset 模式判定通过时连同实际 SQL 记录 | 复用既有执行时快照通道（J03 同源）；legacy 模式无结构化判定 ⇒ 不记录（与既有口径一致） |
| `agent_orchestration_runner._executeTool` | 工具调用后把本次新产生的判定整理为 `{"datasourceId","fingerprint","sql","assets"}` 写入 TOOL 步骤 `output_json.policyDependency` | 只进结构化 output_json，不进 Planner 观测文本；`stepToRead` 对外剥离该内部键 |
| `services/agent_run_visibility.py`（新增） | `visibleRunIds` / `isRunVisible`：批量读 TOOL 步骤依赖 → 会话级 `assertSensitiveAccessCurrent` → 每数据源构造 `HistoryVisibility` 逐条 `isVisible(MessageVisibilityInput(role="assistant", sql=..., policy_fingerprint=...))` | 依赖形状缺失/非法 ⇒ 无法核验 ⇒ 隔离（fail-closed）；无依赖记录的旧 run 维持既有可见（不可证 ≠ 不展示），不破坏正常读取 |
| `agent_orchestration_run_service` | `getRun` / `listRuns` / `listSteps` / `resumeRun` / `cancelRun` 返回前重验并隔离 | 隔离只生成新对象（`model_copy`），不改 DB；`final_answer` / 步骤 `answer` / `output_json` 替换为中性占位 |
| `api/v1/procurement_copilot.getCopilotConversation` | `TableAccessDenied` / `TableAclUnavailable` 上抛（不静默 `continue`） | 完全失权返回 403，与 `/sessions/{id}/messages` 同口径；其余 `DomainError`（如 run 不存在）仍跳过 |

### 1.3 语义矩阵

| 场景 | 结果 |
|---|---|
| 无依赖记录 / 未撤权 / admin / 未校验身份 | 原样返回（正常读取不受影响） |
| 依赖数据源完整授权，但行谓词/列策略收窄（指纹变化） | 200 + 回答/步骤观测隔离为中性占位 |
| 依赖资产失去授权（同数据源仍有其他授权） | 200 + 隔离（同 HistoryVisibility） |
| 依赖数据源完全失权 | 403（`TableAccessDenied`，不交旧正文） |
| 权威库不可用 | 503（`TableAclUnavailable`） |

## 2. C03/C04 查询口径

### 2.1 绑定能力（单一实现，fail-closed）

- `procurement_query_utils.resolveQueryBindingCapabilities(order, receipt)` 成为共享判定：
  组织键必需（订单/收货同口径，`ORG_PROPERTY_CANDIDATES`）；行状态键必需
  （`STATUS_PROPERTY_CANDIDATES`，含 `ORDER_STATUS`/`LINE_STATUS`）；
  来源键可选但**两侧必须一致**（`SOURCE_PROPERTY_CANDIDATES`；一侧有另一侧无或名称不同 ⇒
  `BINDING_MISSING_SOURCE_KEY`）；两侧都无 ⇒ 按组织键汇总（单来源等价，不猜多来源）。
- `object_instance_query.resolveInstanceBindingCapabilities` 改为委托上述共享函数
  （保留 `InstanceQueryUnavailable` 对外 API/原因码不变），避免两套候选表漂移。
- `pending_delivery_query._requireCapabilities` 把能力错误转为 `BindingResolutionError`
  （`ValidationError` ⇒ API 422），**不降级猜**；`seed_procurement_bindings` 同步校验
  必需能力属性组（缺 ⇒ 种子 fail-fast，避免「补录成功但工具一调 422」）。
- `procurement_chase_lookup` 复用 `_receiptJoin`（自动走同一能力校验，不另写 SQL 路径）。

### 2.2 SQL 口径（`pending_delivery_sql.py`，由 `pending_delivery_query` re-export）

- **净收货分组**：`receiptAggregate(..., groupColumns=(SOURCE_SYSTEM, ORG_CODE))`
  按 `来源 → 组织 → PO_NO → PO_LINE_NO` 聚合；JOIN ON 同时带 `PO_NO/PO_LINE_NO/ORG_CODE`
  与（有来源键时）`SOURCE_SYSTEM` ⇒ D1(A)/D5(B) 同号不再碰撞。
- **冲销与下限**：`SUM(RCV_QTY_STU)` 自然扣负数量冲销；未交量
  `CASE WHEN (PO_QTY - COALESCE(RECEIVED_QTY,0)) < 0 THEN 0 ELSE ... END`（下限 0）。
- **关闭行排除**：`COALESCE(UPPER(O.<status>), '') NOT IN ('CLOSED','CLOSE','CANCELLED','CANCELED','已关闭')`
  进入 summary / bySupplier / lines / count / missingDate / freshness 同口径。
- **无日期异常单列**：
  - `summary.missingDateLines` / `summary.missingDateQty`（不计逾期）；
  - `buildPendingDeliveryMissingDateSql` 新增无日期异常行查询，结果
    `data.missingDateRows`（工具结果与 `/summary`、`/lines` 均返回）；
  - 行模型 `camelPendingRow` 增 `orgCode`（加性字段）。

### 2.3 未关闭项

- **单位分组（`UNIT_GROUPING`）**：绑定仍无单位属性/未按单位隔离（本夹具全「件」不触发）。
  保留在 `BINDING_GAPS` 登记，未在本线扩张范围。

## 3. C10 缓存新鲜度

- `pending_delivery_query` 新增 `buildPendingDeliveryFreshnessSql`：一个轻量只读查询返回
  订单一侧 `COUNT / SUM(PO_QTY) / MAX(ORDER_DATE)` + 收货一侧
  `COUNT / SUM(RCV_QTY_STU) / MAX(RCV_DATE，若绑定了 RCV_DATE)`；
  `_readDataFreshnessStamp` 把结果摘要为 16 位 sha256 戳。
- `_pendingCacheKey` 增 `data` 维度（数据新鲜度戳）。命中缓存时仍执行一次新鲜度探针
  （轻量聚合），主查询 + MDM 补名继续命中缓存；同日补收/冲销/新增订单 ⇒ 戳变化 ⇒
  cache miss ⇒ 结果更新。跨身份（identity）、权限版本（policyVersion）、绑定签名、
  当日（day）隔离保持不变。
- `session is None`（无会话单测路径）仍不读不写缓存（既有 fail-closed 语义不变）。

## 4. 接口 / 数据模型 / 迁移

- **无迁移、无 DDL**；`alembic head` 仍 `0221`。
- **API 加性字段**：`summary.missingDateLines`、`summary.missingDateQty`、
  `missingDateRows`（工具结果 / `/pending-delivery/summary` / `/pending-delivery/lines`）、
  行内 `orgCode`。既有字段语义不变（除按真值修正的 closed 排除与分组）。
- **内部观测**：`AgentOrchestrationStep.output_json` 持久化新增 `policyDependency`
  （API 读模型剥除，不回显 SQL/指纹）。
- **CI 基线**：本线**未新增 integration 测试文件**（修改既有 ONT-06 文件 + 新增 1 个
  unit 文件 `test_agent_run_visibility.py`，unit 走路径哈希分片）⇒ 无需重算 CI 基线；
  ONT-06 原 3 个新增 integration 文件的重算义务仍归 ONT-06 批次统一处理。
  未触碰 `config.py` / `main.py` / `_testapp.py` / 迁移。

## 5. 边界与未知

- `LocalThbiAdapter` 只替换业务源连接/方言；查询/权限引擎仍真实执行；生产 Oracle
  行为与真实绑定是否已含 `ORG_CODE`/状态/来源列 **unknown**（不得写 0）。
- 生产数据源若为 legacy 口径：`data_access_guard` 不产生结构化指纹依赖
  （同 D05/D06 legacy 边界），C07 历史重验只覆盖 asset 口径；该边界写入 verification。
- 未调用 `procurement_chase` 写入口；未部署生产/未 push/未开 PR。
