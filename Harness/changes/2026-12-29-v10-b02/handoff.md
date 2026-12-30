# B02 · 交接（handoff）

## 1. 给 A03（运行链整改）

- **身份契约**：`backend/scripts/eval/fusion/identity.py::resolveEvalUser(session, identityRef, mapPath=...)`
  - CLI：`run_fusion_v15 generate|revoke --identity-map <file>` 或环境变量 `V15_EVAL_IDENTITY_MAP`；
  - 映射形状见 `identity-map.json`（`schemaVersion=v10-b02/1.0`、`entries[role,org,user,username,roleCode,orgCode]`）；解析时核对 DB 真实授予后**只带出声明的 roleCode/orgCode**（最小权限投影，避免多角色用户隐式提权）；
  - **fail-closed**：未映射/用户停用/角色被撤/组织不匹配 ⇒ `EvalIdentityError`（错误码 `IDENTITY_MAP_MISSING|INVALID|UNMAPPED|USER_MISSING|USER_DISABLED|ROLE_REVOKED|ORG_MISMATCH`），
    在 `_runOne` 中记 **BLOCKED**（不得回退到伪造身份，不得把权限错误当空数据正确率）；
  - 正式名册 1 题 `role=purchaser;org=A;user=甲` 暂无真实用户映射 ⇒ 当前会 BLOCKED，需 D03 提供真实身份条目（不要忽略 `user=` 后缀）；
  - 5 身份映射示例已实测（采购/法务/普通/受限复核/管理），`role=legal` 解析到真实 `d01_legal_proc`。
- **真实检索接缝**：`DOCUMENT_VECTOR_COLLECTION=v2` 下 `RagService.searchDocuments` 返回
  `version_id / parse_run_id / block_ids / page_number / chunk_sequence / section_name`；
  `searchProcurementDocuments` 返回的 `KnowledgeEvidenceRead` 目前**不含**这些版本/锚点字段
  （O-5/引用页级仍待 A03/C03 接线）。
- **运行器仍默认安装检索替身**：`runGenerate` 仍 `installSearchStub(stubForSample(...))`；
  真实召回可按 `artifacts/real-retrieval.json` 的隔离环境做法（`qa_d01/document_embeddings_v2` + 真实 provider）
  在正式驱动器接线；本包未改 A03 的替身/驱动策略。

## 2. 给 D03（审批/发布）

- **approved-rules.json 合同**（`backend/scripts/eval/fusion/approved_rules.py`）：
  - 必须 `schemaVersion == "v152-r13/1.0"`（缺/其它形状 ⇒ `INVALID_SHAPE`，整份 fail-closed）；
  - 每条 `rules[]` 六字段缺一不可：`ruleCode`、`formalVersion`、`effectiveFromUtc`、`effectiveToUtc`（UTC；`YYYY-MM-DD` 或带 UTC 的 ISO-8601；左闭右开 `from < to`）、`approvedBy`、`source`；
  - `asOf`（默认当前 UTC）判定：`asOf >= effectiveToUtc` ⇒ `EXPIRED`；`asOf < effectiveFromUtc` ⇒ `NOT_YET_EFFECTIVE`（均不计入有效规则）；
  - **冲突**：同 `ruleCode` 有效期重叠或同 `formalVersion` 重复 ⇒ `CONFLICT`，整组 fail-closed 丢弃；
  - **撤销**：顶层 `revocations[]`（`ruleCode/formalVersion/revokedAtUtc/revokedBy` 必填，revokedAtUtc 为 UTC；可带 `reason`）
    或条目内 `revokedAtUtc`+`revokedBy`；`revokedAtUtc <= asOf` ⇒ `REVOKED` 剔除；非法撤销（缺字段/非 UTC）⇒ `INVALID_REVOCATION` 且 fail-closed；
  - `rules=[]` ⇒ `EMPTY_RULES` 且 `passed=False`（**空表不是通过**）；
  - 校验报告：`validateApprovedRules(path, asOf=...)`（问题码/有效 trace/passed）；旧 `loadApprovedRules`/`approvedRuleTrace` 兼容；
  - 当前 R13 真实文件仍 `rules=[]`，需独立授权人四眼审批/发布后回填（本包不代签）。

## 3. 给 A04（正式四组）

- 正式 40×4 仍受业务批准 0/40、12 争议未裁定、规则 `rules=[]`、`user=甲` 映射缺失
  阻塞（见基线/`o-issues-tracking.csv`）；本包不宣称 G2 可签。
- 技术侧可用：真实身份解析、真实 v2 召回证据（隔离 `qa_d01`）、规则合同校验；
  共享 default Milvus **无** `document_embeddings` / `document_embeddings_v2`（缺索引事实），
  正式环境复跑前需确认索引集合/语料快照。

## 4. 给 B04（跨库样本验收）

- O-17 运行链安全已验：SQL 白名单 15/15、库侧事务只读、超时 TimeoutError、MySQL 只读账号
  `GRANT USAGE ON *.*` + `GRANT SELECT ON wms_demo.*`（无写权限）；
- Oracle/MySQL 各 15 项**样本分数**未由本包执行（禁止重连生产业务库/外部写动作），
  归 B04 在三库齐备环境复跑；D01 env-probe 只读连通性：Oracle 19.29、SRM-TH-01 MySQL 8.0.34。

## 5. 给 D 线（部署面）

- O-18 已用本机**真双进程** + 真 PG LISTEN/NOTIFY 覆盖发布/更新/失效/回滚/冲突/审计；
  多副本容器部署后可复跑 `tools/dual_registry_hot_update.py`（改 `--db-url`）。
