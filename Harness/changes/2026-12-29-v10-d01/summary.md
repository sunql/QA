# D01 · 隔离环境与真实验收授权准备 · summary

- **单号**：D01 ·《QA Harness 下一批收口 V1.0》D 线 · W0
- **日期**：2026-12-29（UTC 记录）
- **分支 / 基线**：`feat/d01-env-auth`，基线 `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`
  （worktree `.worktrees/d01`；接手上一位中断者产物，未重写）
- **状态**：**DONE_WITH_CONCERNS** —— 环境/角色/连接/清单/约定/挂接全部完成并有真实实测证据；
  业务审批、真实授权连接（Oracle/MySQL 最小权限与 R19 隔离实例）、模型凭据、样本与最终签认
  **按实际标 BLOCKED / NOT_STARTED**（不编造、不代签）。
- **代码/迁移/CI**：无业务代码、无迁移、无 CI/权限/阈值/i18n 改动；仅新增
  `Harness/changes/2026-12-29-v10-d01/`。
- **远端**：提交并推送 `feat/d01-env-auth`；**未开 PR、未合并、未生产发布**。

## 1. 需求

作为四线公共基础，准备：独立隔离环境与连接/迁移状态清单；真实可授权测试身份与权限/
数据域/撤权/回滚/责任分离；协同审批与样本清单（无批准即 BLOCKED）；公共 evidence-index
约定（实际环境证据与代码历史证据分开、按原 R18 预置台账挂接）。

## 2. 设计评审（≥2 候选）

详见 `design.md` §2。关键取舍：自建隔离环境（5181/18001/5434 独立库/Milvus `qa_d01`）
而非复用共享栈或占用他人环境；MySQL demo 只读源（应用层 visible_roles+表 ACL ∧ 库侧
GRANT SELECT）替代生产连接；角色码按组织分叉；管理员唯一 admin + 流程分离 + 非 admin
复核员（不扩权）；口令仅环境变量；审批清单由既有证据只读汇总生成；证据按 overlay 挂接
R18 而不改原台账。

## 3. 数据模型变更

无。隔离库迁移 head `0234`（186 表，与共享 5433 只读观察一致）；仅创建隔离数据对象：
PG 库 `qa_metadata_test_d01` 内的隔离身份/组织/角色/数据源/授权、Milvus 逻辑库 `qa_d01`。

## 4. 接口契约变更

无 HTTP API/DTO 变更。新增 D01 工具与产物契约：
- `tools/{env_probe,capture_inventory,provision_identities,provision_datasource,verify_identity_matrix,build_approval_checklist,build_evidence_index}.py`
- `deliverables/environment-inventory.json`、`identity-matrix.json`、`datasource-matrix.json`、
  `role-verification.json`、`role-matrix.csv`、`role-permission-matrix.md`、
  `approval-checklist.csv/.md`、`approval-register.json`、`evidence-index-convention.md`、
  `evidence-index.csv`、`r18-ledger-hooks.csv`
- `evidence/`: env-probe.json/.log、environment-inventory.log、role-verification.log。

## 5. 实现要点

- **隔离环境**：前端 `http://localhost:5181` → 后端 `http://127.0.0.1:18001`；
  PG `5434/qa_metadata_test_d01`（alembic `0234`，186 表）；Milvus `qa_d01`（新建，空集合）；
  Neo4j `7688`；MySQL demo `wms_demo` 只读 `qa_readonly`（写探针拒 1142）；MinIO 只读观察 594 对象。
- **配置**：`APP_ENV=development`、`AUTH_MODE=real`、`AUTH_STUB_ENABLED=0`、
  `ENABLE_NAV_CENTERS=true`、`WIKI_VECTOR_SYNC_ENABLED=false`；管理员 70 菜单码；
  `llm_config` 0 行（真实模型凭据缺失）；`embedding_provider` 3 行（1 active bge-m3）。
- **角色/权限**：6 个隔离身份（admin_a/admin_b 流程分离；buyer_proc/legal_proc/user_plain/
  reviewer_b 角色码按组织分叉）；14/14 实测 PASS：菜单互异、普通最小集、复核员无管理面、
  L0 数据源过滤、并集语义撤权、角色+组织真正失权、表级授权撤销/回滚 DENIED↔ALLOWED。
- **审批清单**：A-00～A-15；唯一 PASS 为 A-00（隔离准备）；A-01 40 题批准 0/40、A-02 12 争议
  0/12、A-03 11 占位 0/11、A-04 PDF 锚点 8（2 待真值/6 不可核）、A-05 Excel 锚点 0 授权、
  A-06 R19 两库 30 场景 0、A-07 300 语义 0、A-08 G5 500 0、A-09 六回执 0、A-10 最小权限只读
  0/2、A-11 模型 0、A-12 规则空表、A-13 恢复授权 0、A-14 四组资源 0、A-15 最终签认 NOT_STARTED。
- **证据约定**：`evidenceClass` 区分 `env_actual`（真实隔离实测）与 `code_history`
  （R13/R17/R18/R19/R20 历史引用，只读不改）；字段含 sha256/candidateSha/environment/
  role/command/executedAtUtc/runId/chainId/result/relatedLedger/note；
  `r18-ledger-hooks.csv` 覆盖 L1 23 + L2 17 + L3 14 = 54 行（ENV_READY 8 / PREREQ_BLOCKED 46），
  原 R18 台账 result 保持「待验」。
- **修复的真实问题**：接手探针 2 项 ERROR（Milvus `qa_d01` 不存在 → 新建隔离库；`asyncio`
  未 import → 修复）；业务源连通性需共享元库 `SECRET_KEY`（环境变量注入，不落盘）；
  本机系统代理致 Python `localhost` 502 → 显式禁用代理。修复后 env 探针 8/8 PASS、exit 0。
- **秘密**：仅环境变量注入；`/tmp/qa_d01/d01.env`（0600，仓外）；证据/产物秘密扫描 0 命中。

## 6. 测试 / 验证

- 环境探针 8/8 PASS（`evidence/env-probe.json`，exit 0）；环境清单采集 `errors=[]`。
- 角色/权限/撤权/回滚 14/14 PASS（`deliverables/role-verification.json`，exit 0）。
- 审批清单 16 项生成（`approval-checklist.csv`）；evidence-index 与 54 行 hooks 生成（exit 0）。
- 未运行 pytest（本包无代码/测试改动）；若后续运行须用 `~/.qa-tools/qa_pytest_lock.py` 单实例锁。
- 未做生产/5433 写入；5433 只读 head `0234`（version 行数 1）。

## 7. 安全审查

- 未写入明文口令/token；工具进行错误消息脱敏（`env_probe._redact`）与字段白名单；
  证据仅含主机/端口/库名/表数/角色别名/菜单码，不含量级敏感值。
- 最小权限：MySQL 库侧仅 `GRANT SELECT`；隔离表级 ACL fail-closed（无授权 DENIED）；
  普通角色最小菜单集反例、复核员非 admin 反例均实测通过。
- 未扩权、未隐式发布、未自动合并、未代签；未改动共享栈/生产/他人隔离环境。
- `llm_config` 与 `data_source.password_encrypted` 等敏感列未在产物中输出。

## 8. 部署验证

无部署（本包不发布）。隔离环境运行验证：后端 `/api/v1/health` HTTP 200（18001）；
前端首页与 `/api` 代理 HTTP 200（localhost:5181）；PG/Milvus/MinIO/Neo4j/MySQL 探针通过。
回退与环境清理见 `rollback.md`（撤销临时凭证/销毁隔离副本需管理员授权）。

## 9. 关联

- 任务书：`docs/1227/QA_Harness_下一批收口_V1.0/D线/D01_隔离环境与真实验收授权准备.md`
- 总控/交接/总表：`00_总控与派单顺序.md`、`02_依赖与接口交接.md`、`03_验收与证据总表.md`
- 历史只读：`Harness/changes/2026-12-27-v152-r17/`、`...-r13/approved-rules.json`、
  `...-r18/`、`...-r19/`、`...-r20/`
- 运行手册：`runbook.md`；阻塞项：`blockers.md`；六件套：`baseline/design/tasks/verification/rollback/summary.md`
- 下游交接：各线可直接引用 `D01-E-001/004/006/007/008/009/011/012/013/014` 与 evidence-index/hooks；
  正式验证据 `approval-checklist.csv` 补齐授权后执行。
