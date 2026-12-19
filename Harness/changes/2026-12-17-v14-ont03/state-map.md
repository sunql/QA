# ONT-03 · 权威状态与事务边界（state-map）

> 任务书 T01 完成判据：「`state-map.md` 标明权威状态与事务边界。发现直写污染时
> 先限制对应新增入口，不能仅用 revision 代表草稿隔离。」

## 一、状态权威表（谁说了算）

| 事实 | **权威来源** | 不是权威的（易误认） |
|---|---|---|
| **正式查询用的语义** | `semantic_release` 中 `status='ACTIVE'` 的行（`semantic_registry_service.SemanticRegistry.getActive`） | 治理表 `ontology_class` / `ontology_property`（**原地 UPDATE**，无生效版） |
| **发布状态机** | `SemanticReleaseStatus`（DRAFT → VALIDATED → ACTIVE → ARCHIVED，ARCHIVED 终态）+ `semantic_release_service` 的迁移矩阵 | `discovery_proposal.status`（那是**提案**状态，不是发布状态） |
| **当前生效快照的进程内缓存** | `semanticRegistry._activeCache`（写时失效 + 60s TTL 兜底） | —— |
| **审批状态（提案）** | `discovery_proposal.status` + `discovery_review`（四眼） | `semantic_release.status` |
| **审批状态（合同条款）** | `contract_clause_candidate.status` | 同上 |
| **发布校验结论** | `semantic_release_check`（**覆盖写**：每个 release 的「当前结论」只有一份） | —— |
| **发布动作留痕** | `audit_log`（`entity_type='semantic_release'`）；被拦下的尝试也留痕（`_recordBlockedAudit`） | —— |
| **本体治理数据** | `ontology_class` / `ontology_property` / `ontology_join` / `ontology_relation`（**直写**，无草稿） | `semantic_release.manifest_json`（那是**发布快照**，不是治理表现状） |

## 二、事务边界（每个写操作在哪一段事务里）

| 操作 | 事务边界 | 失败语义 |
|---|---|---|
| `createDraft` / `createDraftFromManifest` | 校验项 → 行 → `semantic_release_check` → `audit_log` → **一次 commit** | 撞唯一索引 ⇒ 409（按约束归因，不误报成版本冲突） |
| `markValidated` | 校验结论**先落库并提交**，再抛原异常（**证据先行**） | 闸门阻断 ⇒ 409；契约错 ⇒ 原异常类型不变 |
| `activate`（本包改动） | ① 锁目标行（`FOR UPDATE`）→ ② **锁当前 ACTIVE**（权威基线）→ ③ 基线判定 + 影响面评估 → ④ 校验结论落库 → ⑤ 归档旧 ACTIVE → ⑥ flush → ⑦ 目标转 ACTIVE → ⑧ **一次 commit** → ⑨ commit **之后**才 `semanticRegistry.invalidate()` | 基线漂移 ⇒ 409（`BASELINE_MATCH`=FAIL 落库）；影响未知/不完整/截断 ⇒ 409（`IMPACT_ASSESSMENT`=FAIL 落库）；**两种失败都不碰旧 ACTIVE**（归档只发生在校验通过之后） |
| `rollback`（副本式） | 复制正文与哈希 → 建副本行（CREATE 审计）→ 校验 → **副本 DRAFT→VALIDATED→ACTIVE 与旧 ACTIVE 归档在同一事务** → commit → 失效缓存 | 闸门不通过 ⇒ 副本落库 + 审计 + 提交（证据先行），版本号换成合成版本号 `请求版本#b<副本id>` 让用户可重试 |
| `updateField`（治理表直写） | `SELECT ... FOR UPDATE` 行锁 + `expected_revision` 比对 → `OntologyService.updateProperty`（审计 + 图/向量同步） | revision 不匹配 ⇒ 409 + 回传服务端当前值；共享类 ⇒ 409 `SHARED_FIELD_BLOCKED` |
| 治理面板（**只读**） | 单次只读查询，**不写任何表** | —— |

⚠️ **失败路径提交 session 的约束**：`markValidated` / `activate` / `rollback` 的失败路径会
**提交**本 session ⇒ 调用方**不得**把这些方法包进更大的事务（否则「抛异常 ⇒ 外层回滚」
会把刚落下的证据一起回滚）。本包的基线 / 影响面校验沿用同一纪律（证据先落库再抛错）。

## 三、直写污染（已复现，**正面登记**，未假装解决）

**现象**　本体治理表（`ontology_class` / `ontology_property` / …）**没有草稿 / 生效版分离**，
是**原地 UPDATE**。对象工作台的字段写入（`PUT /api/v1/object-workbench/{code}/fields/{propertyId}`）
**直接改治理表**。

**为什么它是「污染」而不是「缺陷」**　治理表是**编辑期**的真源，发布快照才是**运行期**的真源
（发布快照自包含，裁决一）。两者分离 ⇒ 治理表的直写**不会**立刻改变正式查询。

**但它有一个真实后果**　「待审 V2」与「治理表现状」是两个东西：
- 治理表现在被改了（直写）；
- 而已发布的 V1 快照**没变**（正式查询仍用 V1）✔；
- 于是「当前工作台看到的字段值」与「正式查询用的值」**可能不一致** —— 这是**既有**语义，
  不是 ONT-03 引入的。

**本包的处理（按任务书口径：先限制对应新增入口，不能仅用 revision 代表草稿隔离）**

1. **限制新增入口**：本包新增的治理面板是**只读**的（`backend/app/api/v1/ontology_governance.py`
   只有 `GET`）⇒ **不新增任何治理写面**，直写面仍是既有的那一条（已挂 admin 维护闸门，D02）。
2. **不用 revision 冒充草稿隔离**：`revision`（字段内容摘要 + `updated_time`）只承担
   **乐观并发**（防并发覆盖），**不**被当作「草稿 vs 生效」的隔离机制 —— 本包在
   `state-map` 与 `tasks.md` 里都明确写了这一点。
3. **不假装已解决**：`base_release_id` 解决的是**发布切换**的基线绑定，
   **不是**治理表字段级的草稿隔离。治理表字段级草稿（真正的「未批准的变化不进入正式查询」
   在**字段**层面）**仍未实现** ⇒ 登记为后续项（见 `summary.md` §后续负责包）。

**「未经批准的变化不进入正式查询」当前由什么保证？**
- **运行期**：正式查询只读 ACTIVE 快照（`semantic_registry_service`）⇒ 治理表直写**不影响**运行期。
- **切换期**：本包新增两道服务端闸门（基线绑定 + 影响面 fail-closed）⇒ 未批准的候选**切不进去**。

## 四、回滚语义（副本式，权威口径）

| 事实 | 口径 |
|---|---|
| 回滚产生什么 | **新的发布标识**（新 `id` + 用户指定的新 `version`）⇒ 审计里「谁在什么时候切回了什么」是新增事实 |
| 业务语义 | 回到 V1 的**内容**（副本正文与哈希**逐字复制**源行 ⇒ 内容完全一致） |
| 历史行 | **保持 `ARCHIVED`**（**不得**把旧行改回 ACTIVE，**不得**要求版本号倒退） |
| 生效唯一性 | 同作用域最多一条 ACTIVE（库侧 `uq_semantic_release_one_active` + 服务层同事务归档） |
| 基线绑定 | 回滚副本 **不绑定审批基线**（`base_release_id = NULL`）—— 回滚是「恢复曾发布过的状态」，不是「按审批切换」 |
| 切换影响面闸门 | **不施加**于回滚（其影响已在上线时核验过）；回滚仍复核**发布闸门**与**源有效性**（schema 版本 / 域切片合法性 / 非 DRAFT） |
| 回滚失败 | 证据（副本行 + 校验行 + 审计）先落库并提交，再抛原异常；副本版本号换合成版本号让用户可重试 |

## 五、键与去重口径

| 键 | 定义 | 用途 |
|---|---|---|
| 发布版本键 | `(domain_code, version)` —— 同作用域唯一（`uq_semantic_release_global_version` / `uq_semantic_release_domain_version`） | 标识「哪一次发布」 |
| 审批基线键 | `semantic_release.base_release_id` → `semantic_release.id` | 标识「这份候选是基于哪一版审出来的」 |
| 待办稳定键 | `kind:id`（`DISCOVERY_CANDIDATE` / `RELATION_REVIEW` / `PROPOSAL_REVIEW` / `RELEASE_VALIDATION`） | 面板去重（同来源同记录只出现一次） |
| 差异目标键 | 类 → `className`；属性 → `Class.propertyName`；绑定 → 复合键 `(className, datasourceName, schemaName, sourceTable, bindingRole)` | 差异定位（与校验侧的 `target_key` **同一渲染器** ⇒ 两边可对账） |
| 源绑定复合键 | 五元组（含 `datasourceName`） | 同一张表在两个数据源各绑一次是合法的两行 |

## 六、授权口径（本包新增面的服务端判据）

| 面 | 登录 | 管理员 | 非管理员 |
|---|---|---|---|
| 语义发布组（既有） | ❌ | ✅ | ❌（`requireAdmin`） |
| 治理面板（新增，**只读**） | ✅ | ✅ | ✅ **但**：责任人身份不下发；影响条目按可见对象**服务端裁剪**；备注 / 提交人 / 内部检查结论**任何角色都拿不到** |
| 对象工作台字段写入（既有） | ❌ | ✅ | ❌（D02 维护闸门） |

⚠️ **裁剪 ≠ 判据**：影响面**判定**按权威事实算（不看权限）⇒ 「权限不可解析」不会被当成
「无依赖」（A01 `DENIED ≡ EMPTY` 的同款陷阱在影响面这一侧被显式避开）；
裁剪只影响**展示**，且**报告裁剪条数** ⇒ 调用方能区分「无影响」与「有但不可见」。
