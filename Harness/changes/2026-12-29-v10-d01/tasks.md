# D01 · 隔离环境与真实验收授权准备 · tasks

任务书 §2 四步拆解；状态只列实测结果（PASS/FAIL/BLOCKED/NOT_RUN）。

| ID | 任务 | 状态 | 结果/证据 |
|---|---|---|---|
| T01 | 建立独立隔离环境（端口避开 5173/5180/8000/18000、他人库） | PASS | 前端 5181 → 后端 18001（worktree 源码）；PG `5434/qa_metadata_test_d01`；Milvus `qa_d01`；Neo4j 7688；MySQL demo `wms_demo` 只读 |
| T02 | 采集候选 SHA / 镜像 / 连接 / 迁移状态 / 模型配置 / 菜单开关 / 浏览器入口 | PASS | `deliverables/environment-inventory.json`（`tools/capture_inventory.py`，`evidence/environment-inventory.log`）；head `0234`、共享镜像 digest、`ENABLE_NAV_CENTERS=true`、`llm_config` 0 行 |
| T03 | 连接健康探针（只读；含 5433 只读 head、Milvus/MinIO/Neo4j/MySQL 只读写拒绝/业务库连接性） | PASS | `evidence/env-probe.json` **8/8 PASS**（exit 0）；修复并重跑：`asyncio` import、Milvus 库 `qa_d01` 创建、本机代理绕过 |
| T04 | 隔离只读业务源登记 + 表级数据域授权 | PASS | `deliverables/datasource-matrix.json`：`d01_mysql_demo_ro`（id=1），`visible_roles=["d01_buyer_proc"]`，`table_acl_enabled=true`，采购全量/法务子集/普通·复核无 |
| T05 | 真实可授权测试身份准备（采购/法务/普通/管理员甲·乙/受限复核员） | PASS | `deliverables/identity-matrix.json` 6/6 PASS；角色码按组织分叉；管理员双岗流程分离 + 非 admin 复核员；口令仅环境变量 |
| T06 | 角色权限/数据域/撤权/回滚实测（真实 API + 真实 PG，非 mock） | PASS | `deliverables/role-verification.json` **14/14 PASS**（含并集语义、角色+组织撤权、表级授权撤权/回滚、普通角色最小集反例）；`evidence/role-verification.log` exit 0；人读版 `deliverables/role-permission-matrix.md` |
| T07 | 协同审批/授权清单（40 题批准、12 争议、11 占位、PDF/Excel 锚点、R19 15×3+300、G5 500、两应用三渠道、模型/规则/恢复/资源/签认） | PASS（清单）/ **正式实测 BLOCKED** | `deliverables/approval-checklist.csv`（A-00～A-15）+ `approval-register.json` + `approval-checklist.md`；真实批准=0，全部标 BLOCKED/NOT_STARTED，含责任人与待办 |
| T08 | 公共 evidence-index 约定 + 实际环境证据与代码历史证据分离 | PASS | `deliverables/evidence-index-convention.md`；`deliverables/evidence-index.csv`（env_actual / code_history / tool / report / deliverable 分列，含 sha256/命令/时间/runId/chainId） |
| T09 | 按原 R18 预置台账挂接（54 行、10 chainId） | PASS | `deliverables/r18-ledger-hooks.csv`（L1 23 / L2 17 / L3 14 逐行覆盖；`ENV_READY` 8 / `PREREQ_BLOCKED` 46）；原 R18 CSV 未改、result 保持待验 |
| T10 | 六件套 + 运行手册 + 缺项与责任人 | PASS | `baseline.md` `design.md` `tasks.md` `verification.md` `rollback.md` `summary.md` `runbook.md` `blockers.md` |
| T11 | 提交并推送分支（同一 worktree/分支；不开 PR、不合并） | PASS（见 summary/报告） | `feat/d01-env-auth`，基线 `d3d6731a`；仅新增本任务子目录 |
| T12 | 授权 Oracle/MySQL 只读连接（正式最小权限账号/R19 获准实例） | **BLOCKED**（A-06/A-10） | 仅完成：demo MySQL `qa_readonly` 只读实测 + 平台既有凭据对 THBI Oracle/SRM-TH-01 连接性；最小权限账号与 R19 隔离实例待 DBA |
| T13 | 性能资源（R20 四组 12 份记录） | **BLOCKED**（A-14） | 已记录主机 18C/64GiB/余 250GiB 与单套隔离实例；4 组独立端口/库/开关待环境方分配 |
| T14 | 业务审批真实取得（40/12/11/锚点/300/500/6 回执/规则/模型/签认） | **BLOCKED**（A-01～A-15） | 无批准证据，不编造真值、不代签；责任人/待办/阻断下游见 `approval-checklist.csv` |

## 反例/纪律检查

- 不用 mock 冒充真实验收：所有 PASS 均来自真实 HTTP / 真实 PG / 真实库表 / 真实连接。
- 未把 token/密码写入仓库或证据：工具只从环境变量注入，产物脱敏；`d01.env` 位于仓外 `/tmp/qa_d01/`。
- 不默认用管理员替代普通用户：普通角色菜单最小集且读业务源 DENIED；受限复核员无管理面。
- 未写 5433/生产：5433 仅只读 head=0234；所有写入仅在隔离库 `qa_metadata_test_d01` 与隔离 Milvus 库 `qa_d01`。
