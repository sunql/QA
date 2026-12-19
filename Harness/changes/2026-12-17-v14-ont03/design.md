# ONT-03 · 设计（契约 / 配置 / 迁移决定）

## 一、新增面与边界

```
前端：工作台「发布治理」页签（公共页签注册）
  └─ ObjectWorkbenchPage ── objectWorkbenchSections.tsx（注册表）
       └─ ObjectGovernancePanel ── useObjectGovernance ── api/ontologyGovernance
后端：GET /api/v1/ontology-governance/workbench/{code}   ← **只读**
  └─ ontology_governance_service
       ├─ 待办聚合（发现候选 / 关联复审 / 提案审核 / 待校验发布）
       ├─ 版本差异（semantic_diff_service，纯函数）
       └─ 影响面（ontology_impact_service）
写路径（既有服务内的两道服务端重验）：
  activate ── 基线判定（semantic_release_baseline）+ 影响面 fail-closed（ontology_impact_service）
```

**只读承诺**：本包新增的 HTTP 面**只有 GET** ⇒ 不新增治理写面 ⇒ 直写面仍是既有那一条
（对象工作台字段写入，已挂 admin 维护闸门，D02）。

## 二、配置决定

| 开关 | 默认 | 理由 |
|---|---|---|
| `ENABLE_ONTOLOGY_GOVERNANCE` | **False** | 新入口默认不出现；关掉时治理组整组 **404** ⇒ 工作台回落到原页面（T02 / C05 / C12） |
| `ENABLE_SEMANTIC_RELEASE` | False（**未改**） | 语义发布组挂载；**与治理开关分开** ⇒ 关新入口**不得**连带关掉原发布管理（C12） |

⚠️ 两个开关**必须分开**：合成一个会让「关新入口」同时干掉既有发布管理页，
直接违反 C12。

## 三、迁移决定

`0219_semantic_release_base_release.py`

| 决定 | 理由 |
|---|---|
| `semantic_release` 加 `base_release_id`（BIGINT，**可空**） | 审批基线要**随发布行落库**，否则激活侧无从比较 |
| FK → `semantic_release.id`，`ON DELETE RESTRICT` | 基线发布行不能被删掉再让候选失去参照 |
| 索引 `ix_semantic_release_base_release` | 按基线反查候选（评审「这个基线上有几个候选」） |
| **不回填** | 存量行恒 NULL = **未知**（不是「基线就是当前 ACTIVE」）⇒ 消费侧必须把 NULL 读作 unknown |
| **零行为变更** | 未绑定基线 ⇒ 激活时**不落**基线校验行 ⇒ 既有报告的校验项集合**不漂移**（既有测试全绿） |

### 为什么用「加列」而不是「建新表」

审批本身已有权威表（`discovery_proposal` / `discovery_review` / `audit_log`）。
另建「审批-发布」映射表会变成**第二份权威** ⇒ 违反「不复制审批表」，
且引入同步漂移。**加一列**是把既有事实**投影**到发布行上，不是复制。

## 四、契约（服务端下发 / 前端消费）

### 4.1 治理面板读模型

```jsonc
{
  "code": "PUR_ORDER_DETAIL",
  "canMaintain": true,          // admin 判定（服务端）
  "enabled": true,
  "todos": [                    // **引用**，不是审批记录的副本
    { "kind": "RELEASE_VALIDATION", "stableKey": "RELEASE_VALIDATION:7",
      "recordId": 7, "title": "语义发布 v2-draft", "status": "DRAFT",
      "source": "release", "href": "/semantic-release?releaseId=7",
      "ownerState": "ASSIGNED", "owner": "ont03" }   // owner 仅管理员
  ],
  "diff": { /* 基线 vs 候选：覆盖度披露 + 变更明细 */ },
  "impact": { "state": "IMPACTED", "blocksActivation": false,
              "coveredDimensions": ["OBJECTS","METRICS","RELATIONS"],
              "pendingDimensions": ["LISTS","APPLICATIONS","DOCUMENTS"],
              "items": [ /* 已服务端裁剪 */ ], "redactedCount": 0 },
  "coverageNote": "…"
}
```

**契约硬约束**
1. **不出现**备注 / 提交人 / 内部检查结论三类字段（任何角色都拿不到 ⇒ 前端无从展示）。
2. 责任人身份**只对管理员**下发；非管理员只拿 `ownerState`（ASSIGNED / PENDING_MAINTAINANCE）。
3. `pendingDimensions` **必须**如实列出尚未核验的维度（不得当成「已核验无影响」）。
4. `redactedCount` **必须**报出被裁剪条数（区分「无影响」与「有但不可见」）。

### 4.2 影响面状态机

| 状态 | 含义 | 阻断激活 |
|---|---|---|
| `VERIFIED_NO_IMPACT` | 已核验，无下游影响 | 否 |
| `IMPACTED` | 已核验，有下游影响（条目在 `items`） | 否 |
| `UNKNOWN` | **无法核验**（读取失败 / 评估器异常） | **是** |
| `INCOMPLETE` | **核验不完整**（必需维度未接入） | **是** |
| `TRUNCATED` | 结果**被截断**（超上限） | **是** |

`BLOCKING_STATES = {UNKNOWN, INCOMPLETE, TRUNCATED}` ⇒ **fail-closed**：
评估读不出来时「不知道有没有影响」必须阻断切换，而不是当成「没有影响」。

### 4.3 基线判定

| 绑定 | 当前生效 | 判定 | 阻断 |
|---|---|---|---|
| 无（NULL） | 任意 | `UNBOUND`（**如实标注**，不阻断） | 否 |
| 有 | 相同 | `MATCHED` | 否 |
| 有 | 不同 | `DRIFTED` | **是**（409，提示重审） |
| 有 | **无**（当前没有生效发布） | `DRIFTED` | **是** |

## 五、为什么影响面闸门只作用于「切换」而不作用于「回滚」

回滚恢复到**曾经发布过**的状态 —— 它的影响在上线时已核验过。
若回滚也被影响面闸门拦住，则「影响评估临时不可用 ⇒ 连回滚都做不了」，
在事故恢复场景下**有害**。
⇒ 回滚仍复核**发布闸门**与**源有效性**（schema 版本 / 域切片合法性 / 非 DRAFT）
—— 也就是 C11 要求的「角色 / 阻断 / 依赖」三件事里的后两件；
「角色」由语义发布整组 `requireAdmin` 保证（既有边界，未改）。
⚠️ 该口径已写入 `state-map.md` §回滚，**不隐瞒**。

## 六、隔离与配置纪律

- 测试库：`qa_metadata_test_v14ont03`（localhost:5434，守卫 R4 口径）；**绝不**连 / 清其它
  `qa_metadata_test_v14*`。
- 测试代码**不读** `settings.databaseUrl`（守卫 R3）⇒ 一律走 `resolveTestDatabaseUrl()`。
- Neo4j 测试实例 `bolt://localhost:7688`；Milvus 独立库 `qa_v14ont03`（本包**未**触碰 Milvus）。
- pytest **串行**：`python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest …`。
- ⚠️ **新增 1 个 integration 测试文件 ⇒ 合并后必须重算 CI 基线**（本批三包建议统一重算一次；
  三个包不能各自改分片清单）。

## 七、前端设计

| 决定 | 理由 |
|---|---|
| 新增**公共页签注册**模块 `objectWorkbenchSections.tsx` | 任务书要求「ONT-03 统一提交工作台公共页签注册，ONT-04 提供独立面板」⇒ ONT-04 只需追加一项，不改工作台页面本体 |
| 页签**可用性由服务端探测**决定（探测失败 ⇒ 不出现） | 开关关闭 ⇒ 工作台**回落到原页面**（不是显示一个空页签） |
| 面板用 `useObjectGovernance`（**请求序号**） | 迟到响应不得覆写当前对象（C10） |
| 404 ⇒ `notEnabled`（**不是错误**） | 404 = 新入口未启用；其它错误才显示错误提示 |
| 「影响未知 ⇒ 不得激活」由 `impact.blocksActivation` 驱动 | 服务端判据；前端只**如实显示并解释禁用**，不靠按钮置灰保证安全 |
