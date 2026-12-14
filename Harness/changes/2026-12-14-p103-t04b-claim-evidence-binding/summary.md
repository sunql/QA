# P1-03.T04 第二批：结论 ↔ 证据 多对多绑定 — 汇总

任务书（P1-03 T04）：

> 在实际执行时写依赖快照；数字关联执行记录和指标版本，制度判断关联条款与生效期。
> 本体和工具记录发布号或调用版本，不记录明文密钥或原始敏感结果。
>
> **完成判据**　一个结论可多证据，一条证据可供多个结论，伪造或未知引用不可绑定。

上游：P1-03.T04 第一批（PR #195，执行号写入链）已把「数字 ↔ 执行记录」接通；
本批接上**结论 ↔ 证据**这一维。

---

## 结论先行

- **多对多必须落在独立表**：`Evidence.claim_id` 是**单**外键 ⇒ 一个证据只能挂
  一个结论 ⇒「一条证据供多个结论」结构上做不到 ⇒ 新建 `claim_evidence` 关联表
  （迁移 **0211**）。
- **「伪造或未知引用不可绑定」是可执行的校验**，落在
  `app/services/claim_evidence_service.py`：未知引用（结论/证据不存在）、
  伪造引用（角色与来源类型不相容 / 跨页出处 / 出处无内容哈希）**一律拒绝**，
  并给稳定的**原因码**便于上游分流。
- **兼容双读**：`Evidence.claim_id` **保留不动**（旧读者照旧可用）⇒ 关联表是
  **权威**的多对多关系，`claim_id` 退化为「主结论」提示。**不回填**：补出来的
  绑定**没有依据**（那正是「伪造引用」）。

## 变更清单

| 文件 | 内容 |
|---|---|
| `backend/alembic/versions/0211_claim_evidence_binding.py`（新） | 新建 `claim_evidence`（claim_id / evidence_id / role / created_time）+ UNIQUE(claim_id, evidence_id) + 两个外键 `ON DELETE CASCADE` + 两个索引；**无数据写入** |
| `backend/app/domain/wiki_models.py` | `ClaimEvidence` ORM（关联表） |
| `backend/app/services/claim_evidence_service.py`（新） | 绑定服务：`bindClaimEvidence`（幂等 + 校验）、`listEvidencesForClaim`、`listClaimsForEvidence`；角色常量与来源相容表 |
| `backend/app/tests/integration/test_p103_t04_claim_evidence_binding.py`（新） | 10 条：多对多（3）+ 未知引用（3）+ 伪造引用（4） |

## 角色与相容规则

| 角色 | 含义 | 允许的证据来源类型 |
|---|---|---|
| `SUPPORTS` | 该证据**支持**该结论 | 任意 |
| `QUANTIFIES` | 该证据为该结论给出**数值 / 口径** | `SQL_QUERY` / `METRIC_RESULT` |
| `DERIVED_FROM` | 该证据是该结论的**原文出处** | `WIKI_PAGE` |

## 拒绝规则（原因码 = 稳定契约）

| 原因码 | 含义 | 判据 |
|---|---|---|
| `UNKNOWN_ROLE` | 角色未定义 | — |
| `CLAIM_NOT_FOUND` | **未知引用**：结论不存在 | FK 前置检查 |
| `EVIDENCE_NOT_FOUND` | **未知引用**：证据不存在 | FK 前置检查 |
| `ROLE_SOURCE_INCOMPATIBLE` | **伪造**：角色与来源类型不相容 | 角色 → 来源白名单 |
| `CROSS_PAGE_REFERENCE` | **伪造**：跨页出处 | `DERIVED_FROM` 时证据的 `source_id` 必须 == 结论的 `page_id` |
| `UNVERIFIABLE_ORIGIN` | **伪造**：出处无法校验 | `DERIVED_FROM` 时证据必须有 `content_hash` |
| `ROLE_CONFLICT` | 同一对已绑但角色不同 | 静默返回旧角色会让调用方误以为改了关系 ⇒ 显式冲突 |

## 幂等口径

- 同一对 (claim, evidence) + **同角色** ⇒ 不报错、不重复写（返回既有行，`created=False`）。
- 同一对 + **不同角色** ⇒ `ROLE_CONFLICT`（不静默改写）。

## 未做（T04 剩余）

| 缺口 | 现状 | 归属 |
|---|---|---|
| **指标版本** | `METRIC_RESULT` payload 有 `metric_code` / `period`，**无版本**（第一批补了执行号） | 本批之后（随 T04 收尾） |
| **制度判断 ↔ 条款与生效期** | chat 渠道**根本没有**制度解释来源（T02 已证：citations 从不写） | **T05 定位原文** |
| **本体/工具的发布号或调用版本** | `nl2sql_wiki_trace` 只覆盖计划阶段、无版本列 | 本批之后 |
| **绑定 API 暴露** | 本批只提供 **service 层**（不暴露 HTTP 路由） | 随 T06 适配交付 |

## 边界

- **不改 `Evidence.claim_id`**：保留给旧读者；关联表是权威。
- **不回填**：存量证据与结论**不**自动产生绑定（那会是无依据的关系）。
- **不改放行行为**：绑定关系**不**参与可见性判定（可见性仍由 P0-09 的求值器负责）。
- **不记录明文密钥或原始敏感结果**：本表只存 id 与角色，不复制证据内容。
