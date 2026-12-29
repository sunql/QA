# D01 · 隔离环境与真实验收授权准备 · verification

- **候选 SHA**：`d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`（分支 `feat/d01-env-auth`，与 `origin/main` 同 SHA）
- **环境**：隔离前端 `http://localhost:5181` → 后端 `http://127.0.0.1:18001`；
  PG `5434/qa_metadata_test_d01`（alembic `0234`，186 表）；Milvus `qa_d01`；Neo4j `7688`；
  MySQL demo `wms_demo`（`qa_readonly` 库侧只读）；共享 `5173/8000/5433` 仅只读观察、未写入。
- **时间**：2026-12-29（UTC 记录）

## 1. 逐项验收（任务书 §3 / §4）

| 验收项 | 实测值/结果 | 证据路径 | 状态 |
|---|---|---|---|
| 环境连接健康 | 8/8 检查 PASS，exit 0（api_health / pg_isolated / pg_shared_readonly / milvus / minio / neo4j / mysql_readonly_probe / business_datasource_connectivity） | `evidence/env-probe.json`、`evidence/env-probe.log` | **PASS** |
| 隔离元库/迁移状态 | `5434/qa_metadata_test_d01` head `0234`，public 表 186；`5433/qa_metadata` 只读 head `0234`（version 行数 1，未写入） | `evidence/env-probe.json`、`deliverables/environment-inventory.json` | **PASS** |
| 隔离 Milvus / MinIO / Neo4j | Milvus 逻辑库 `qa_d01`（本包新建，0 集合）；MinIO bucket `qa-knowledge-sources` 存在、594 对象（只读）；Neo4j `7688` 连接正常 | `evidence/env-probe.json` | **PASS** |
| 浏览器入口 | `http://localhost:5181/` HTTP 200；`/api/v1/health` 代理 HTTP 200 → 18001 | `deliverables/environment-inventory.json` | **PASS** |
| MySQL demo 只读账号 | `qa_readonly` 仅 `GRANT SELECT ON wms_demo.*`；SELECT 通；INSERT/UPDATE/DELETE/CREATE 均拒绝（1142）；3 表 | `evidence/env-probe.json`、`deliverables/datasource-matrix.json` | **PASS** |
| 数据源 L0 + 表级授权 | `d01_mysql_demo_ro`：采购可见/全量；法务/普通/复核不可见（DENIED）；法务授权子集 1 表 | `deliverables/datasource-matrix.json`、`deliverables/role-verification.json` | **PASS** |
| 测试角色分别可验证 | 6 身份真实登录；菜单集合 5 种互不相同；普通角色最小集（item.* 仅 chat/home/profile）；复核员无 adminUsers/adminRoles/adminMenus | `deliverables/identity-matrix.json`、`deliverables/role-verification.json`（14/14 PASS） | **PASS** |
| 撤权 / 回滚 | 只撤角色：菜单不变（并集语义）；角色+组织撤权：菜单 17→2、数据源不可见、读取 DENIED；回滚恢复 17/ALLOWED；表级授权撤销 DENIED / 恢复 ALLOWED | `deliverables/role-verification.json` `revokeSequence`/`grantRevokeSequence`、`evidence/role-verification.log` | **PASS** |
| 不保存秘密 | 证据/工具/清单均不含口令/token/密文；口令仅环境变量注入；`d01.env` 仓外 0600；产物秘密扫描 0 命中（见 §3） | `tools/*.py`、`evidence/*`、`deliverables/*` | **PASS** |
| 权限与隔离经确认 | 仅写隔离库 `qa_metadata_test_d01` 与隔离 Milvus 库 `qa_d01`；5433/生产/共享栈未写；未触碰他人隔离环境 | `evidence/env-probe.json`、`deliverables/environment-inventory.json` | **PASS** |
| 样本/规则/业务审批清单 | A-00～A-15 共 16 项，每项责任人/状态/待办/阻断下游；真实批准 0（40/12/11/8/0/30/300/500/6/2/1/1/1/4/1），唯一 PASS 为 A-00 隔离准备 | `deliverables/approval-checklist.csv`、`approval-register.json`、`approval-checklist.md` | **PASS（清单）/ BLOCKED（正式实测）** |
| 授权 Oracle/MySQL 只读连接 | demo MySQL 只读实测 PASS；平台既有凭据对 THBI Oracle(19.29.0.0.0)/SRM-TH-01 MySQL(8.0.34) 连接性 PASS；**R19 获准隔离实例 + 最小权限只读账号未授权** | `evidence/env-probe.json`、`deliverables/approval-checklist.csv` A-06/A-10 | **PASS（连接性）/ BLOCKED（正式授权）** |
| 性能资源 | 主机 18C/64GiB/余 250GiB 记录；单套隔离实例可用；4 组独立实例未分配 | `deliverables/environment-inventory.json` `resources`、A-14 | **PASS（快照）/ BLOCKED（4 组）** |
| 公共 evidence-index 约定 | 约定文档 + 索引（env_actual 与 code_history 分列，含 sha256/candidateSha/命令/时间/runId/chainId/result）；实际见 `evidence-index.csv` | `deliverables/evidence-index-convention.md`、`deliverables/evidence-index.csv` | **PASS** |
| R18 预置台账挂接 | 54 行逐行覆盖（L1 23/L2 17/L3 14）；`ENV_READY` 8 / `PREREQ_BLOCKED` 46；原 R18 CSV 未修改、result 保持「待验」 | `deliverables/r18-ledger-hooks.csv` | **PASS** |
| 不伪造授权 / 不用管理员替代普通用户 | 无批准证据项全部 BLOCKED/NOT_STARTED；普通角色最小权限反例实测；复核员非 admin 反例实测 | `deliverables/role-permission-matrix.md`、`deliverables/approval-checklist.csv` | **PASS** |
| 正式环境实测（授权后） | 40 题/12 争议/11 占位、规则、模型、R19 两库/300、G5 500、两应用 6 回执、4 组性能、恢复演练均缺授权/样本/凭据 | `blockers.md`、`deliverables/approval-checklist.csv` | **BLOCKED** |

## 2. 真实运行记录（命令 / 退出码 / 原始日志）

| 运行 | 命令（口令经环境变量） | 退出码 | 输出 |
|---|---|---|---|
| 环境探针 | `set -a; source /tmp/qa_d01/d01.env; set +a; PYTHONPATH=backend backend/.venv/bin/python tools/env_probe.py --out evidence/env-probe.json --with-business-datasources`（业务源连通性需共享元库 SECRET_KEY 经环境变量） | **0** | `evidence/env-probe.json`（8/8 PASS）、`evidence/env-probe.log` |
| 环境清单 | `… capture_inventory.py --out deliverables/environment-inventory.json --env-probe … --role-verification …` | **0** | `deliverables/environment-inventory.json`、`evidence/environment-inventory.log` |
| 角色/撤权/回滚实测 | `… verify_identity_matrix.py --base-url http://127.0.0.1:18001 --datasource-id 1 --grants-file deliverables/datasource-matrix.json …` | **0** | `deliverables/role-verification.json`（14/14 PASS）、`role-matrix.csv`、`evidence/role-verification.log` |
| 审批清单生成 | `python3 tools/build_approval_checklist.py --repo-root . …` | **0** | `deliverables/approval-checklist.csv`、`approval-register.json` |
| 索引/hooks 生成 | `python3 tools/build_evidence_index.py --repo-root . …` | **0** | `deliverables/evidence-index.csv`、`r18-ledger-hooks.csv` |

初始失败与处理（诚实记录，不隐藏）：
1. 接手时 `env-probe.json` 有 2 项 ERROR：Milvus `database not found[qa_d01]`（隔离库未建 → 创建 `qa_d01`）、
   `mysql_readonly_probe` `NameError: asyncio`（工具缺少 import → 修复）。
2. 首轮 `business_datasource_connectivity` 报 `ConfigError: API Key 密文无法解密`：d01 隔离后端 `SECRET_KEY`
   用于本库自身密文，与 5433 元库既有数据源密文所用共享 `SECRET_KEY` 不同；连通性探针改由环境变量注入
   共享元库 `SECRET_KEY`（不落盘）后 PASS。口径：本包未改写 5433 数据或密文。
3. `capture_inventory.py` 首次前端探测 502：Python 读取到 macOS 系统代理致 `localhost` 走代理；已显式
   `ProxyHandler({})` 绕过（`env_probe.py` 同步加固），重跑 HTTP 200。

## 3. 秘密扫描（防泄漏证据）

对 `Harness/changes/2026-12-29-v10-d01/` 下全部文本产物执行模式扫描（口令/密钥/token/JWT/DSN 带口令）：
未发现明文口令、token、私钥或带口令连接串；`identity-matrix.json` 等只含用户名/角色/组织与端点。
（本文件不记录扫描命令中的任何秘密值。）

## 4. 反向验证（反例）

- 普通角色（`d01_user_plain`）：无法见 `d01_mysql_demo_ro`，读取 `introspect` 返回 DENIED；证明未用管理员替身。
- 法务（`d01_legal_proc`）：L0 不可见；表级授权仅子集 1 表；不串采购数据域。
- 复核员（`d01_reviewer_b`）：非 admin，无用户/角色/菜单管理面。
- 只撤角色：菜单不收缩（并集语义），如实记录而非误判为“撤权成功”；必须同时撤组织才真正失权。
- 撤销表级授权：读取 DENIED（fail-closed），恢复后 ALLOWED。
- 空集/未批准样本：语义识别率维持 `unknown`（引自 R19），不当作 0 或 PASS；D01 未构造真值。
