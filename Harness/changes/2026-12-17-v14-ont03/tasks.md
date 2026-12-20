# ONT-03 · 本体治理与发布影响 — 任务记录（Harness V1.4 · 第五批）

- **日期**：2026-12-19　|　**工作区**：`.worktrees/v14-ont03`（分支 `feat/v14-ont-03`，基线 origin/main `12077da8`）
- **任务书**：`docs/1211/1214/QA_Batch5_Harness_V1.4/ONT-03_本体治理与发布影响_Harness_V1.4.md`
- **实际 HEAD**：`12077da8`（任务书写 `9b375b1f` —— **已过期**；本包以实际 HEAD 为准，`9b375b1f` 只作对照）
- **提交**：`0b85a1d9`（T05 服务端重验）/ `b6e5dfbd`（T02～T04 治理面板）/ `eae53e91`（前端页签）+ 本归档提交

## 一、任务对照表（逐项登记：已有等价实现 / 证据不足需复验 / 覆盖不足仅补测 / 已复现缺口才最小修改）

登记口径四选一：
**【复用】** 已有等价实现且证据有效 ⇒ 直接引用，不重造；
**【复验】** 有实现但证据不足 ⇒ 本轮补跑取证；
**【补测】** 实现存在但覆盖不足 ⇒ 只加测试，不改行为；
**【缺口】** 已复现的功能缺口 ⇒ 才最小修改。

| 项 | 登记 | 结论与证据位置 |
|---|---|---|
| **T01** R1 还原写链 | 【复用】+【缺口·登记】 | 写链已由既有服务分层承担：治理表直写 `object_workbench_service.updateField`（`backend/app/services/object_workbench_service.py:382-449`，行锁 + revision + 共享类禁写）→ 草稿/校验/激活/归档/回滚 `semantic_release_service`（`backend/app/services/semantic_release_service.py`）。**直写污染已复现并正面登记**：治理表**无草稿/生效版分离** ⇒ 工作台字段写入是**直写**，它改的是治理表、**不是**已发布快照；正式查询读 `semantic_release` 的 ACTIVE 快照（`semantic_registry_service.py:140-167`）⇒ 「待审 V2 不改变 V1 的正式查询」由**快照不可变性**承担，不由治理表承担。⇒ 本包**不新增写面**（治理面板只读）。详见 `state-map.md` |
| **T02** R1 接入待办 | 【缺口·最小修改】 | 原**不存在**对象级待办聚合。新增 `ontology_governance_service.py`（四类来源：发现候选 / 关联复审 / 提案审核 / 待校验发布；按 `kind:id` 稳定键去重；每条带跳回原审批页的 `href`）。**不复制审批表**（只给引用）；**非管理员拿不到责任人身份**（服务端不下发）；备注 / 提交人 / 内部检查结论**任何角色都拿不到**（DTO 里没有这些字段）。测试：`test_v14_ont03_governance.py::test_治理开关打开时面板可用且非管理员拿不到责任人` |
| **T03** R2 版本差异 | 【复用】+【补测】 | 差异引擎已存在且为纯函数：`semantic_diff_service.diffManifests`（`backend/app/services/semantic_diff_service.py:279-298`），按**稳定字段键**比较、确定性排序、覆盖度披露（`coveredSections` / `uncoveredSections` / `partial`）。既有端点 `GET /ontology-discovery/diff`（基线 ACTIVE vs 当前治理表）。**缺口**：无「生效快照 vs **待审候选**」的按对象收窄视图 ⇒ 本包在治理面板内补上（`_buildDiff`，按对象作用域收窄）。**补测**：字段换序不产生假差异（`test_v14_ont03_impact.py::test_字段换序不产生差异`）。**已披露的覆盖缺口**：指标 / KPI「口径」分区**不在**差异引擎覆盖内（`semantic_diff_service.py:82-84`）⇒ 如实以 `partial=true` + `uncoveredSections` 披露，**不假装已覆盖** |
| **T04** R2 展示 C3 | 【缺口·最小修改】+【部分阻塞】 | **C3 影响数据（P1-05「本体数据知识融合」）尚未交付** ⇒ 「催交清单 / 采购助手 / 文档」三个下游维度**无法计算**。本包新增 `ontology_impact_service.py`：本地可算三个维度（业务对象 / 业务指标 / 语义关系）**按权威事实**计算；另三个维度列为 **`pendingDimensions`（尚未核验）** ⇒ **如实披露**，不写成「已核验无影响」。**隐藏内容服务端裁剪**：`redactForActor` 按可见对象集合裁剪并**报告裁剪条数**（区分「无影响」与「有但不可见」）。**影响未知/不完整/截断 ⇒ 服务端禁用激活**（`blocksActivation`，见 T05） |
| **T05** R2 服务端重验 | 【缺口·最小修改】 | **已复现的功能缺口**：审批基线**未随发布行落库** ⇒ 两个候选引用同一旧基线时，后者会切掉前者刚发布的版本（「旧批准覆盖新基线」）。最小修改：迁移 `0219` 加 `semantic_release.base_release_id`；`publishProposal` 钉住提案的 `base_release_id`；`activate` 在**已锁定的当前 ACTIVE** 上做基线判定（漂移 ⇒ 409）+ 影响面 fail-closed 闸门（未知/不完整/截断 ⇒ 409）。两道重验都落成校验项（`BASELINE_MATCH` / `IMPACT_ASSESSMENT`）⇒ 证据可查。测试：C08 / C06 / C04 / C02 四条 |
| **T06** R2 切换与副本回滚 | 【复用】+【补测】 | 切换与**副本式回滚**已实现（`semantic_release_service.rollback:538-636`、`_buildRollbackCopy` / `_activateCopy`）：回滚 = **新建副本**（新 id + 新版本号），历史行**保持 ARCHIVED**，业务语义回到 V1（正文与哈希逐字相同）。**补测**：`test_v14_ont03_governance.py::test_回滚产生新的发布标识且历史行保持归档`（断言新 id / 新版本号 / 哈希相同 / v1 仍 ARCHIVED / v2 转 ARCHIVED） |
| **T07** R3 影响回归 | 【阻塞·未执行】 | 任务书要求与 **ONT-04** 联合跑 E02（版本切换）/ E09（入口回退）/ E10（术语缺口修订）⇒ **ONT-04 未交付**，本轮**无法执行**。向 P1-09 提交受影响题号同理需 G3 联合回放（300 道已确认样本）⇒ **不在本包范围**。本包**未执行**并写明复跑条件（见 `verification.md` §未执行）。本包范围内可自查的等价证据：C03「待审候选不改正式查询」由 `test_待审候选不改正式查询_正式快照仍是V1` 覆盖 |
| **T08** R4 交接 | 【完成】 | 交付物：`state-map.md`（权威状态与事务边界）、`deliverables/impact.csv`（C3 依赖快照与覆盖度）、`deliverables/release-audit.csv`（发布审计对账）、前端路由参数与页签注册点（`frontend/src/pages/object-workbench/objectWorkbenchSections.tsx`）。**关新入口后原发布管理可用**已实测（`test_治理开关关闭时无路由且原发布管理可用`：治理路由 404 + `/api/v1/semantic/releases` 仍 200）；服务端授权（治理组登录即可 + 语义发布组 requireAdmin）与已加固的校验（发布闸门 + 基线 + 影响面）**仍生效** |

## 二、验收矩阵（任务书 §4）

| 用例 | 判定 | 证据 |
|---|---|---|
| C01 修改承诺交期 ⇒ 逾期行数 / 催交清单 / 采购助手全部可定位 | **部分 PASS + 部分阻塞** | 逾期行数（业务指标）**可定位**：`test_v14_ont03_impact.py` 与治理面板的「影响面 → 指标」条目（`business_object_kpi` → `kpi_catalog`）；**催交清单 / 采购助手 = C3 维度，未交付（P1-05）** ⇒ 列为 `pendingDimensions` 并如实披露，**不写成已通过** |
| C02 影响接口超时或部分返回 ⇒ 显示未知，服务端拒绝激活 | **PASS** | `test_v14_ont03_governance.py::test_影响面未知时服务端拒绝激活`：注入 UNKNOWN ⇒ activate 409（「影响面」文案）+ 状态仍 VALIDATED + `IMPACT_ASSESSMENT` 校验行 `result=FAIL` 保留可查 |
| C03 V1 生效，撤回或驳回 V2 ⇒ 查询仍用 V1 | **PASS** | `test_待审候选不改正式查询_正式快照仍是V1`：ACTIVE 仍是 v1；面板侧「REJECTED 提案仍出现在待办里」（`_INFLIGHT_PROPOSAL_STATUSES` 含 REJECTED）⇒ 撤回/驳回后仍可核查原变更 |
| C04 带 blocker 的草稿直接激活 ⇒ 不切换，保留校验结果 | **PASS** | `test_带阻断项的草稿可保存但不能激活且结论保留`：草稿落库成功（含校验行）→ activate 409 → 状态仍 DRAFT |
| C05 开关关闭或非管理员调用 ⇒ 关闭时无路由，越权无敏感内容 | **PASS** | 关闭：`test_治理开关关闭时无路由且原发布管理可用`（治理组 404）；越权：`test_治理开关打开时面板可用且非管理员拿不到责任人`（非管理员 `owner=null`，且影响条目服务端裁剪） |
| C06 审核后关联或知识版本变化 ⇒ 原批准失效，重审前不能激活 | **PASS** | `test_基线漂移时激活被拒且校验结论落库`：基线从 v1 漂到 v9 ⇒ 409；`BASELINE_MATCH` 校验行 `result=FAIL` 落库；生效版本未被动 |
| C07 V2 生效后恢复 V1 内容 ⇒ 新标识生效，旧版本历史不变 | **PASS** | `test_回滚产生新的发布标识且历史行保持归档` |
| C08 同基线并发激活或回退目标失权 ⇒ 无双成功，无越权回退 | **PASS** | `test_两个引用同一旧基线的候选只有一个切换有效`：第二个候选发布被拒（基线漂移）⇒ 生效版本唯一；回退越权由语义发布组 `requireAdmin` 拦截（既有边界，未改） |
| C09 共享类编辑及过期 revision ⇒ 保持禁写或冲突保护，用户输入保留 | **复用】** | ONT-02 既有能力：`object_workbench_service.updateField:406-434`（共享类 ⇒ `SHARED_FIELD_BLOCKED`；revision 不匹配 ⇒ `REVISION_CONFLICT` + 回传服务端当前值）。**本包未改动该路径** |
| C10 切换对象后上一份差异迟到 ⇒ 不得覆盖当前对象 | **PASS** | 前端 `useObjectGovernance.ts`（请求序号）；测试 `frontend/src/tests/ont03Governance.test.tsx::迟到响应不得覆写当前对象（C10）` |
| C11 手工、提案、回滚入口分别绕过界面提交 ⇒ 全部复核角色、阻断和依赖 | **部分 PASS** | 角色：语义发布整组 `requireAdmin`（既有）；治理组只读且**非管理员拿不到敏感内容**（本包）。阻断与依赖：**提案入口**与**手工入口**都走同一条 `activate` ⇒ 复核发布闸门 + 基线 + 影响面（本包）；**回滚入口**复核发布闸门 + 源有效性（schema / 域切片）+ 副本式 ⇒ 但**回滚不施加切换影响面闸门**（回滚恢复到**曾经发布过**的状态，其影响已在上线时核验过）—— 此口径已写入 `state-map.md` §回滚 |
| C12 关闭工作台新入口后复验旧页 ⇒ 旧页面可用，已批准语义与审计不丢 | **PASS** | `test_治理开关关闭时无路由且原发布管理可用`（治理 404 + 发布管理 200）；治理开关**独立于** `ENABLE_SEMANTIC_RELEASE` ⇒ 关新入口不连带关旧页；已发布语义与 `audit_log` 行**只读不受影响** |

## 三、任务书点名的边界（保留，未改写）

1. 现有对象工作台按 code 装配一跳关联、字段 revision 加行锁防并发覆盖、共享类禁写 —— **未动**。
2. **现有治理表字段并未因此获得独立草稿** —— 本包**正面登记**（`state-map.md` §直写污染），**不假装已解决**。
3. `SemanticReleaseService` 已提供草稿 / 校验 / 激活 / 归档及**副本式回滚** —— **复用，未重造**。
4. `main.py` 以 `enableSemanticRelease` 控制语义发布挂载（`config.py:259` 默认 False；`main.py:919` 条件挂载）、整组需管理员 —— **未动**。
5. **保留原有发布检查**（发布闸门 `semantic_release_checks`）—— 未删一条、未改判据。

## 四、上游引用（直接引用，未重造）

| 上游 | 引用点 | 本包的处理 |
|---|---|---|
| **D02**（`ca419a56`）维护侧权限 | 业务对象写端点挂 admin 维护闸门；拒绝文案不带元数据 | 与本包「整组需管理员 / 治理组只读且敏感内容不下发」口径一致 |
| **D09**（`85d10606`）启动校验与路由去重 | `main.py` 装配段收敛 + AST 防回退守卫（`test_v14_d09_route_dedup.py`） | 本包**新增独立 router**（不改语义发布挂载段）⇒ D09 守卫不受影响；实测该守卫仍绿（见 `verification.md`） |
| **C02**（`e6aec41b`）两种审核路径取证 | 路径 A（文档关联）**审计零行**；路径 B（合同条款）审计全留痕；**MERGED 死状态占 `acceptanceRate` 分母** | **正面登记**（见 `summary.md` §真实缺口），**不实现**（V37 决策单未批准 ⇒ 不得替代签署） |
| **B04**（`55a8f2db`）规则缓存 | `registry_not_ready` 降级在 `supplier_risk_service.py:196`（特征规则注册表） | **显式核**：发布检查路径（`semantic_release_checks` / `semantic_release_domain_checks` / `semantic_release_design_checks` / `semantic_release_context_facts`）**不消费**特征规则注册表 ⇒ 与特征规则缓存**无耦合**；发布检查自身的 fail-closed 由「任何 ERROR/FAIL 校验项 ⇒ 闸门阻断」承担，并已补**活库事实读取失败 ⇒ UNKNOWN ⇒ 阻断**（本包影响面闸门） |
| **A01**（`c26978fa`）统一检索 | 检索侧 `DENIED ≡ EMPTY`、不完整时 `INCOMPLETE` | 本包影响面**按权威事实算**（不按调用方权限算）⇒ 「权限不可解析」**不可能**被当成「无依赖」；裁剪只发生在展示层且**报告条数** |

## 五、迁移

- `0219_semantic_release_base_release.py`：`semantic_release` 新增 `base_release_id`（可空，FK → `semantic_release.id` ON DELETE RESTRICT，索引 `ix_semantic_release_base_release`）。
- **不回填**：存量行恒 NULL = **未知**（不是「基线就是当前 ACTIVE」）。
- **零行为变更**：未绑定基线 ⇒ 不落基线校验行 ⇒ 既有报告条目集合不漂移。
- **单 head 校验**：`test_check_schema_drift.py::TestShippedChainHasSingleHead` 通过（0219 是唯一 head）。
- ⚠️ **新增 1 个 integration 测试文件 ⇒ 合并后必须重算 CI 基线**（本批三包建议统一重算一次；三个包不能各自改分片清单）。
