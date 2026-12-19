# 变更：ONT-03 本体治理与发布影响（V1.4 第五批）

- **日期**：2026-12-19
- **作者**：Claude（ONT-03 执行）
- **Phase**：V1.4 第五批 · ONT-03（本体治理与发布影响）
- **状态**：in-review（可执行部分已完成；T07 阻塞，验收未全过）
- **关联变更**：[ONT-02 对象工作台](../2026-12-15-ont-02-batch2/summary.md)、[C02 文档清理四维对账](../2026-12-17-v14-c02/summary.md)、[D02 业务对象维护侧权限](../2026-12-16-v13-d02-ont-01/summary.md)
- **迁移版本**：`0219_semantic_release_base_release`（26 字符 ≤ 32）
- **MEMORY**：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-ont03-governance-release-impact.md`

---

## 1. 需求

**背景**　本体治理表是**原地 UPDATE** 的，没有草稿 / 生效版分离；而语义发布已经有
一套完整的发布路径（草稿 → 校验 → 激活 → 归档 / 副本式回滚）。两者之间**缺一段**：

- 审批人批准的是「**相对 V1** 的变更」，但激活路径**不比较当前生效基线**
  ⇒ 两个候选引用同一旧基线时，后一个会把前一个刚发布的版本切掉
  （「旧批准覆盖新基线」）；
- 「切了会伤谁」**无人回答** ⇒ 「影响未知」的候选照样能激活；
- 对象工作台**看不到**在途件、看不到生效 vs 待审的差异、看不到影响面。

**验收标准（用户视角）**

| # | 做完是什么样 |
|---|---|
| 1 | 审批过的候选，只有在**它被批准时的那一版仍然生效**时才切得进去；否则被拒并提示重审 |
| 2 | 影响**未知 / 不完整 / 被截断**时，服务端**拒绝激活**（不是把按钮置灰） |
| 3 | 在对象工作台里能看到：这个对象有哪些待审 / 待校验的在途件（点进去是**原审批页**）、生效快照与待审候选差在哪、这次切换会碰到哪些下游 |
| 4 | **看不到不该看的**：非管理员拿不到责任人身份、拿不到备注 / 提交人 / 内部检查结论；不可见的影响条目被**服务端裁剪**并如实报出裁剪条数 |
| 5 | **关掉新入口** ⇒ 工作台回到原样，原发布管理照常可用 |
| 6 | 回滚产生**新的发布标识**，业务语义回到 V1，**历史行保持归档** |

## 2. 设计评审

### 候选方案 A：在 `activate` 里比较基线，但**不落库**

- 做法：激活时读提案的 `base_release_id` 与当前 ACTIVE 比。
- ❌ 取舍：发布行**不知道**自己是基于哪一版审出来的 ⇒ 审计里无法复算「这份发布批准依据是什么」；
  且手工草稿路径无法区分「未绑定」与「忘了绑定」。

### 候选方案 B：**发布行加一列** `base_release_id`（**采纳**）

- 做法：迁移加一列（可空、不回填），`publishProposal` 把提案的基线钉上去，
  激活时在**已锁定的当前 ACTIVE** 上比较。
- ✅ 取舍：把既有事实**投影**到发布行，**不新建第二份权威表**（避免同步漂移）；
  列可空 ⇒ 手工草稿路径零行为变更，既有报告的校验项集合不漂移；
  `ON DELETE RESTRICT` ⇒ 基线行不能被删掉再让候选失去参照。
- ❌ 代价：存量行恒 NULL = **未知**（不是「基线就是当前 ACTIVE」）⇒ 消费侧必须把 NULL 读作 unknown。

### 候选方案 C：把影响面做成**必核**维度（**未采纳**）

- 做法：把「清单 / 应用 / 文档」也放进必需维度 ⇒ 影响不完整就阻断。
- ❌ 取舍：**P1-05 的 C3 影响数据尚未交付** ⇒ 采纳会让「P1-05 未交付 ⇒ 任何发布都发不出去」，
  既有发布检查（发布闸门）形同虚设 ⇒ 违反「保留原有发布检查」。
- ✅ 采纳的做法：**必需维度做成显式常量**，P1-05 接入后加一行即生效；
  未接入的维度**如实列为「尚未核验」**（`pendingDimensions`），**不假装已核验无影响**。

### 候选方案 D：影响面**按调用方权限**算（**未采纳**）

- ❌ 取舍：权限解析失败会被当成「**无依赖**」（A01 `DENIED ≡ EMPTY` 的同款陷阱）。
- ✅ 采纳：影响面**按权威事实算**（不看权限）；裁剪只发生在**展示层**，并**报告裁剪条数**
  ⇒ 「无影响」与「有但不可见」永远可区分。

### 候选方案 E：闸门只加在**新入口**（**未采纳**）

- ❌ 取舍：C11 要求「手工 / 提案 / 回滚入口分别绕过界面提交 ⇒ 全部复核」。
- ✅ 采纳：两道闸门加在**既有的 `activate` 路径**里（三条入口共享）⇒ 直调绕不过去；
  回滚**不施加**切换影响面闸门（恢复的是**曾发布过**的状态，其影响已在上线时核验过），
  但仍复核发布闸门 + 源有效性 + 角色（`requireAdmin`）—— 该口径已写进 `state-map.md`。

## 3. 数据模型变更

| 对象 | 变更 | 说明 |
|---|---|---|
| `semantic_release` | **新增列** `base_release_id`（BIGINT，**可空**） | 批准时的基线发布 id；外键 → `semantic_release.id`（`ON DELETE RESTRICT`，名 `fk_semantic_release_base_release`） |
| `semantic_release` | **新增索引** `ix_semantic_release_base_release` | 按基线反查候选（评审「这个基线上有几个候选」） |
| — | **无回填** | 存量行恒 NULL = **未知**（不是「基线就是当前 ACTIVE」） |
| — | **无 CHECK 变化** | 「同域最多一条 ACTIVE」（`uq_semantic_release_one_active`）与状态字面量约束**原样保留** |

迁移文件：`backend/alembic/versions/0219_semantic_release_base_release.py`（26 字符）。
**单 head 校验**：`test_check_schema_drift.py::TestShippedChainHasSingleHead` 通过（0219 是唯一 head）。
**不回退建议**：见 `rollback.md` §三（`base_release_id` 是事实记录，删列 = 删事实）。

## 4. 接口契约变更

### 新增 API（**只读**）

| 方法 | 路径 | 门禁 | 说明 |
|---|---|---|---|
| GET | `/api/v1/ontology-governance/workbench/{code}` | 登录即可（`getCurrentUser`）+ 路由级 `mustChangePasswordGuard` / `rateLimitDep` / `getDataAccessScope` | 对象治理面板（待办 + 差异 + 影响面）；**独立开关** `ENABLE_ONTOLOGY_GOVERNANCE`（默认关 ⇒ 整组 404） |

**响应 DTO**（`backend/app/schemas/ontology_governance.py`）：
`code` / `canMaintain` / `enabled` / `todos[]` / `diff` / `impact` / `coverageNote`。

**契约硬约束**：DTO **不含**备注 / 提交人 / 内部检查结论任何字段；责任人身份
`owner` **只对管理员**下发（非管理员为 `null`，只有 `ownerState`）；
`impact.pendingDimensions` 必须如实列出尚未核验的维度；`impact.redactedCount` 必须报出裁剪条数。

### 状态机变化

**发布状态机未变**（DRAFT → VALIDATED → ACTIVE → ARCHIVED，ARCHIVED 终态）。
新增的是**激活前的两道服务端闸门**（都落成校验项 ⇒ 证据可查）：

| 校验项 code | 触发条件 | FAIL 后果 |
|---|---|---|
| `BASELINE_MATCH` | 候选**绑定了**审批基线（未绑定 ⇒ **不落行**，既有报告不漂移） | 409（基线漂移 ⇒ 提示重审） |
| `IMPACT_ASSESSMENT` | **始终**落行 | 409（`UNKNOWN` / `INCOMPLETE` / `TRUNCATED`） |

### 影响面状态

`VERIFIED_NO_IMPACT` / `IMPACTED`（不阻断）· `UNKNOWN` / `INCOMPLETE` / `TRUNCATED`（**阻断**）。

## 5. 实现要点

| 文件 | 职责 |
|---|---|
| `backend/app/services/semantic_release_baseline.py`（新） | 基线判定的**纯函数**（`decideBaseline` / `baselineCheck`）：未绑定 / 一致 / 漂移三条口径 |
| `backend/app/services/ontology_impact_service.py`（新） | 影响面评估：按**稳定字段键**取变更类 → 业务对象 / 业务指标 / 语义关系；`redactForActor` 服务端裁剪；异常 ⇒ `UNKNOWN`（fail-closed） |
| `backend/app/services/ontology_governance_service.py`（新） | 面板装配：待办聚合（4 类来源 + `kind:id` 去重）/ 差异（按对象作用域收窄）/ 影响（裁剪） |
| `backend/app/api/v1/ontology_governance.py`（新） | **只读**路由 |
| `backend/app/services/semantic_release_service.py` | `activate` 改为：**先锁当前 ACTIVE** → 基线判定 + 影响面评估 → 校验结论落库 → 归档 → 激活；`publishProposal` 钉住基线 |
| `backend/app/services/semantic_release_support.py` | `_evaluateReleaseChecks` 增加 `extraChecks` 参数（追加在末尾 ⇒ 既有条目顺序与 code 不变） |
| `backend/app/config.py` / `main.py` / `backend/app/tests/_testapp.py` | 独立开关 + 独立 router 挂载（**不改**语义发布挂载段 ⇒ D09 守卫不受影响） |
| `frontend/src/pages/object-workbench/objectWorkbenchSections.tsx`（新） | **工作台公共页签注册**（ONT-04 只需追加一项，不改工作台页面本体） |
| `frontend/src/pages/object-workbench/ObjectGovernancePanel.tsx`（新） | 面板（待办 / 差异 / 影响三段） |
| `frontend/src/pages/object-workbench/useObjectGovernance.ts`（新） | 请求序号（迟到响应不覆写当前对象，C10）+ 404 ⇒ `notEnabled`（不是错误） |

**依赖注入点**：`getDb`（真实 PG 会话）、`getCurrentUser`（身份 / 角色）、
`getOntologyGovernanceService`（可替换的服务提供者）。
**事务边界**：见 `state-map.md` §二（失败路径**先落证据再抛错**的口径沿用既有纪律）。

## 6. 测试

| 文件 | 节点 | 覆盖 |
|---|---|---|
| `backend/app/tests/unit/test_v14_ont03_baseline.py`（新） | 6 | 基线三条口径 + 校验项落表 |
| `backend/app/tests/unit/test_v14_ont03_impact.py`（新） | 13 | 阻断判据 / 服务端裁剪（4 条）/ 稳定字段键与换序无假差异 |
| `backend/app/tests/integration/test_v14_ont03_governance.py`（新） | 9 | C02 / C03 / C04 / C05 / C06 / C07 / C08 / C12 + T02 / T05 正向（**真实 PG** + 完整 API 链路） |
| `frontend/src/tests/ont03Governance.test.tsx`（新） | 7 | API 契约 / 404 语义 / C10 / 面板渲染 / 页签注册探测 |

**起始回归**（任务书 §5 逐字执行）：`110 passed`（退出码 0）。
**受影响旧套件**：发布写路径 + 约束 + 路由授权 + 对象工作台 + 维护侧权限 `192 passed`；
D09 路由去重 + 发现域 + 提案发布 + 差异引擎 + 测试库 URL 守卫 `130 passed`；
ORM SSOT + CHECK + 迁移单 head `78 passed`。前端：i18n / menuI18n / workbenchApi /
ListPage `82 passed`；`tsc -b` 退出码 0；`vite build` 成功。
**覆盖率**：新增模块均为**纯函数 / 只读装配**，无未覆盖分支；整体门槛沿用仓库既有门槛（未下调）。

## 7. 安全审查

**触发**（认证 / 用户输入 / 外部数据 / 授权面）⇒ 已按 security-reviewer 口径自查：

| 级别 | 项 | 结论 |
|---|---|---|
| — | **CRITICAL / HIGH** | **无** |
| MEDIUM | 治理面板对**登录用户**开放（非 admin） | **已缓解**：只读；DTO 不含备注 / 提交人 / 内部检查结论；责任人身份只对管理员；影响条目服务端裁剪并报条数 |
| MEDIUM | 影响面闸门让 `activate` 多查几张表 | 已评估：3 张治理元数据表 + 1 次 diff（纯函数）；失败路径降级为 `UNKNOWN` ⇒ **fail-closed** 而非静默放行 |
| LOW | `base_release_id` 自引用外键 | `ON DELETE RESTRICT`；可空；无 CHECK 依赖 |
| — | SQL 注入 | 本包**无手写 SQL**（全部走 SQLAlchemy 参数化查询）；业务查询只读治理元数据表，不触碰业务库 SQL Guard 面 |

**未做**：未把面板数据外发、未写任何业务库、未引入凭据。

## 8. 部署验证

**镜像 / compose**：本包**未部署生产**（任务书禁止生产变更）。
**端点冒烟**（隔离测试库 + 真实 PG 链路）：

```bash
# 治理组（开关开）：面板 200；开关关：整组 404；原发布管理仍 200
# → 见 backend/app/tests/integration/test_v14_ont03_governance.py
#   ::test_治理开关关闭时无路由且原发布管理可用
#   ::test_治理开关打开时面板可用且非管理员拿不到责任人
```

**迁移**：`alembic upgrade head` 退出码 0（末行 `0219 (head)`）；`alembic current` = `0219 (head)`。
`alembic check` 报出的漂移**全部是既存的**（`procurement_chase_*` / `entity_mapping` FK /
`procurement_object_reconciliation_journal`）⇒ **与本包无关**；漂移清单里**没有**
`semantic_release` / `base_release_id` ⇒ 本包迁移与 ORM 一致。

**真实数据验证脚本**：`backend/scripts/ont03_realdata.py`（幂等、可复跑）
⇒ 输出「基线绑定 / 影响面 / 裁剪」三段实测结论。

## 9. 关联

- 设计稿：`docs/1211/1214/QA_Batch5_Harness_V1.4/ONT-03_本体治理与发布影响_Harness_V1.4.md`
- Wiki：[`Harness/wiki/business-object-workbench.md`](../wiki/business-object-workbench.md)（§9 发布治理面板 + U5/U6 缺口）
- Rules：[`Harness/rules/测试规范.md`](../rules/测试规范.md)（目录分片稳定性 ④：新增 integration 文件 ⇒ 需重算 CI 基线）、
  [`Harness/rules/变更记录强制规范.md`](../rules/变更记录强制规范.md)
- 变更 SSOT：[`tasks.md`](./tasks.md)（任务对照表）、[`state-map.md`](./state-map.md)（权威状态与事务边界）、
  [`verification.md`](./verification.md)（命令与退出码）、[`rollback.md`](./rollback.md)（恢复前后对账）、
  [`deliverables/impact.csv`](./deliverables/impact.csv)、[`deliverables/release-audit.csv`](./deliverables/release-audit.csv)
- Memory：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-ont03-governance-release-impact.md`

---

## 附：交接结论

| 结论 | 判定 | 理由 |
|---|---|---|
| **能否交接** | **是** | 六件套 + 专项齐备；改动 / 命令 / 退出码 / 证据路径逐项可复算；剩余阻塞写明复跑条件 |
| **能否验收** | **否（部分）** | T01～T06 / T08 有实测证据；**T07 未执行**（ONT-04 未交付）、**C01 三项只命中一项**（另两项属 C3 / P1-05）、**正式联调未做**（G1/G2/P1-04 未签署）⇒ 不宣称整体验收通过 |
| **是否可启用** | **是（默认关闭）** | 新面默认关、只读；写路径两道闸门是既有发布路径的**加严**（默认生效）⇒ ⚠️ 启用前需知悉：**带审批基线的候选在基线漂移后会被拒**（这是修复目标，不是回归） |

**已复用**：发布状态机 / 发布闸门 / 副本式回滚 / 校验落表 / Registry / 差异引擎 /
提案四眼 / 对象工作台写保护。
**仅补测**：字段换序无假差异 / 回滚新标识与历史归档 / 待审候选不改正式查询 / C10 迟到响应。
**实际修改**：① 审批基线未随发布行落库（旧批准可覆盖新基线）；
② 影响面无服务端闸门；③ 对象级治理面缺失；④「影响未知」与「有但不可见」不可区分。
**真实阻塞（登记，未实现）**：路径 A 审计零行（V37 未批准）；MERGED 死状态占分母（D 线）；
治理表字段级草稿（U5）；指标 / KPI 口径差异覆盖（U6）。
