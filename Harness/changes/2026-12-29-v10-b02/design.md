# B02 · 设计（design）

## 1. 原则

- **只做未完成项/回归**：在现有 R17 评测链与生产检索/权限/SQL 守卫/注册表上补齐缺口；
  不新增替代式 RAG、SQL 或规则引擎；
- **不伪造身份**：评测身份从「固定 purchaser/dbUserId=0」改为显式映射 → 真实 DB 用户；
  不允许回退到伪造身份，未映射/撤权/停用全部 fail-closed；
- **真实证据**：真实 Milvus（隔离 qa_d01）、真实 PG 版本/块、真实 MinIO 源对象（只读）、
  真实 embedding provider（共享库激活 oMLX，进程内解密不落盘）、真实 PG LISTEN/NOTIFY、
  真实 HTTP/JWT；
- **不越线**：业务真值/规则批准不由本包代签（O-14/O-11 数据面标 BLOCKED，责任人明确）。

## 2. 变更文件（生产代码）

| 文件 | 变更 | 说明 |
|---|---|---|
| `backend/scripts/eval/fusion/identity.py`（新增） | 真实身份映射解析 | `loadIdentityMap` / `parseIdentityMap` / `matchIdentityBinding` / `resolveEvalUser`；映射只含用户名+角色/组织码；先核对 DB 真实授予，再以**最小权限投影**只带出声明的 roleCode/orgCode（不携带未声明角色/组织，防隐式提权）；`IDENTITY_MAP_MISSING/INVALID/UNMAPPED/USER_MISSING/USER_DISABLED/ROLE_REVOKED/ORG_MISMATCH` 明确错误码 |
| `backend/scripts/eval/fusion/v15_runner_docs.py` | `_evalUser(session, sample, identityMapPath)` 改为 `await resolveEvalUser(...)`；`_runOne`/`runGenerate` 传递 `--identity-map`（缺省 `V15_EVAL_IDENTITY_MAP`）；summary 记录 `identity_map` | 未映射样本在 `_runOne` 内记 BLOCKED（不得当空数据/成功） |
| `backend/scripts/eval/fusion/v15_runner.py` | 撤权探针 `_answerOnce` 同样使用真实身份解析 | 与主运行链一致 |
| `backend/scripts/eval/run_fusion_v15.py` | `generate`/`revoke` 新增 `--identity-map` | 向后兼容（缺省读 env） |
| `backend/scripts/eval/fusion/approved_rules.py` | 规则合同校验增强 + 撤销/冲突/失效/未生效/空表报告 | 保留旧 API `loadApprovedRules` / `approvedRuleTrace(s)`（**仅 `passed=True` 才返回规则**，任何问题整份 fail-closed）；强制 `schemaVersion=v152-r13/1.0`；新增 `validateApprovedRules` / `ApprovedRuleValidation` / `RuleIssue`（问题码 `EMPTY_RULES`、`EXPIRED`、`NOT_YET_EFFECTIVE`、`CONFLICT`、`REVOKED`、`INVALID_REVOCATION`、`INVALID_SHAPE` 等）。撤销支持顶层 `revocations[]`（`ruleCode/formalVersion/revokedAtUtc/revokedBy`）或条目内 `revokedAtUtc/revokedBy`；按 `asOf` 左闭右开判定；冲突（同 ruleCode 有效期重叠/同版本重复）整组 fail-closed 丢弃；空表 `passed=False` |
| `backend/app/services/ontology_modeling/modeling_review.py` | 5 处人工处置写 `candidate.decided_time = datetime.now(UTC)` | 修复 O-15 真实驳回时 `decidedTime=null`；覆盖 accept/modify/merge/reject/void；不改判定语义 |

## 3. 测试

| 文件 | 内容 |
|---|---|
| `backend/app/tests/unit/test_v10_b02_identity_and_rules.py` | 身份映射纯函数（加载/匹配/未映射/非法 schema）+ R17-N2 源码守卫 + 规则合同 12+ 例（空/失效/未生效/冲突/重复/撤销/非法撤销/缺字段/坏窗口/未知撤销目标/正常）+ 超时 fail-closed 包装 |
| `backend/app/tests/integration/test_v10_b02_identity_resolution.py` | 真实 PG：采购/法务真实用户解析、8 道 legal 不再固定 purchaser、撤权 ROLE_REVOKED、停用/缺用户/未映射/组织不匹配 |
| `backend/app/tests/integration/test_v10_b02_modeling_review_decided_time.py` | 真实 PG：`rejectCandidate` 回填 `decided_by` + `decided_time` + REJECTED 事件 |

## 4. 证据工具（Harness/changes/2026-12-29-v10-b02/tools）

| 工具 | 产出 | 用途 |
|---|---|---|
| `verify_identity_matrix.py` | `deliverables/identity-matrix-live.{json,csv}` | 5 真实身份（DB 解析 + JWT `/auth/me` + 管理面/数据源探测）、2 未映射负例、真实 API 撤权→回滚 |
| `verify_rules_contract.py` | `artifacts/r13-real-validation.json`、`artifacts/rules-contract-summary.{json,csv}`、`artifacts/rules-cases/` | R13 真实文件（`EMPTY_RULES` 不通过）+ 11 合成负例/正例 |
| `real_retrieval_evidence.py` | `artifacts/real-retrieval.json` | 共享只读→隔离复制 3 份真实 doc（L1/L2/L3）；MinIO SHA/大小对账；真实 oMLX embedding → 隔离 Milvus qa_d01；真实 v2 召回 + topK/密级/锚点/旧版本/撤权/缺指针负例；Milvus 库存 |
| `o14_snapshot_denominator.py` | `artifacts/o14-snapshot-denominator.json` | 真值集 11 条 vs 固定快照 18 项 / 真实授权快照 868 项 vs 16 候选覆盖；证明未对齐（业务阻塞） |
| `o15_real_rejection.py` | `artifacts/o15-real-rejection.json` | 共享真实 run #325 候选复制到隔离库；真实 HTTP（18002）非 admin 403 + admin_b 驳回 200 + DB 回读 + baseline decided=1/adopted=0 |
| `o17_crossdb_security.py` | `artifacts/o17-crossdb-security.json` | SQL 白名单 15 例、MySQL 只读查询 + `SHOW GRANTS` 最小权限、超时 fail-closed、D01 上游只读连通性证据引用 |
| `dual_registry_hot_update.py` | `artifacts/o18-dual-registry.{json,csv}` | 真双进程 registry + PG LISTEN/NOTIFY：create→update→冲突回滚→disable→reenable→delete；双实例快照收敛 + 5 条 audit_outbox 留存 |
| `identity-map.json` | 映射文件（无口令/密钥） | `purchaser/legal/user/reviewer/admin → D01 真实用户名/角色/组织` |

## 5. 刻意不做（边界/阻塞）

- 不为 O-14 发明业务真值集/语义命名映射（需业务 + C4 批准版本化名册；`buildBaseline(truth=...)` 已留注入点）；
- 不代签/回填 R13 `approved-rules.json`（业务独立授权人 + D03）；
- 不在本机重连 Oracle 生产业务库（禁止外部写动作；B04 负责跨库样本分数）；
- 不改 A02/A03/C03 驱动文件；不新增迁移；不改前端/i18n。
