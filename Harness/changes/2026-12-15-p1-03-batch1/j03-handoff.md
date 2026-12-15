# P1-03 V1.2 → P0-09 / 后续联动交接（J03 最小快照）

## 1. 字段字典（dependency-v1 v1.2）

| 字段 | 位置 | 说明 |
|---|---|---|
| `executionId` | `session_message.execution_id` / `steps_snapshot[].dependency.executionId` | 执行号 UUID；单步=本轮查询（重试复用同号）；多步=`multi_step_run.id`；无执行 ⇒ NULL |
| `stepId` | `steps_snapshot[].dependency.stepId` | 稳定步骤标识：`multi_step_step.id`（UUID）；无 DB 行（kill switch 关）时 `<runId>:step:<index>`；单步可视为 `executionId` |
| `datasourceId` | 同上 | 执行数据源 id（无法归因多源 ⇒ null） |
| `assets` | 同上 | 该步引用且判定通过的完整资产键列表（规范串） |
| `fingerprint` | `session_message.policy_fingerprint`（单步）/ `dependency.fingerprint`（多步） | `PermissionDecision.policyVersion`（SHA-256[:16]，含数据源+资产+行/列/脱敏策略） |
| `policyVersion` | 同上 | `permission_policy_version` 单调计数（P0-07）；**只作失效/诊断，不替代指纹** |
| `integrity` | 同上 | `complete`（完整）| `incomplete`（缺失/部分） |
| `documentVersions` | 同上 | 预留（P1-03.T05 / P1-02/PDF/Excel 后置），本批空数组 |
| `semanticReleaseId` | 同上 | 可选语义发布 id（汇总消息顶层另有 `semantic_release_id`） |
| `hasDataDependency` | 契约/消费侧 | `true`=有数据依赖；`false`=纯闲聊/无数据执行（`policy_status=None`，区别于有数据缺依赖的 `unknown`） |

## 2. 消费方读取约定（P0-09 J03）

1. **单步**：读 `session_message.policy_fingerprint`（沿用 0209 三列，完全兼容）。
2. **多步**：读 `steps_snapshot[].dependency.fingerprint` 逐 step 与当前重算指纹比对：
   - 全部 `complete` ⇒ 可见，`policy_status=complete`；
   - 任一步 `narrowed`（与当时不等）⇒ **整条复合回答隔离**（复合事实无法拆分），
     同时 `steps_snapshot` 中其余步骤的 `dependency` 仍保留可识别；
   - 任一步缺失/不可算（旧记录无 dependency、legacy 模式、多源无法归因）⇒
     `policy_status=unknown`（**不可证，不默认有权/complete**）；旧记录可见性沿用
     既有资产级核对（不突然隔离全部存量；P0-09 T02 决定）。
3. **不得**用单调 `policyVersion` 代替 `fingerprint` 比对；不得在读取时按当前授权
   重算/回填旧指纹。
4. 消费方**不重复实现**会话交付过滤：`HistoryVisibility` 已作为唯一求值器覆盖
   `/messages` / 导出 / 续问上下文 / 证据 / 会话列表；P0-09 的导出窗口撤权夹具
   复用 `backend/app/tests/integration/p007_barrier_fixture.py`。

## 3. 后续接入位置（明确开放项）

| 项 | 状态 | 接入点 |
|---|---|---|
| P1-03.T05 定位原文（文档版本/片段/页框/锚点） | 后置 | `dependency.documentVersions`（当前空数组）；等 P1-02 / PDF / Excel 就绪 |
| 完整链路 T04～08（claim ↔ evidence 逐结论绑定、七类样例、`C01–04/C06–07`） | 后置 | 已有 `claim_evidence`（0211）与 `evidence.execution_id`（0210）；按 `executionId` + `stepId` 关联；`C05` 本批已验 |
| 非空金标 100% 关键事实覆盖 | 后续 | P1-02 稳定检索 + P0-05 联调后评估 |

## 4. 兼容 / 回退

- **存储**：无新迁移。单步三列（0209/0210）保持原样；多步新增字段只是
  `steps_snapshot[].dependency` JSON 字段 ⇒ 旧读者忽略、旧数据无该字段按 `unknown`。
- **回退**：停新写入（不写 dependency）并保留兼容读取；不得恢复成「只取末步指纹后
  放行」；旧消费者无法验证多步时按完整依赖隔离相关历史。
- **回读**：`ChatMessageRead.policy_status` 继续三态；无数据依赖返回 `None`。
