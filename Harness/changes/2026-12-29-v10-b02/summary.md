# B02 · 总结（summary）

## 1. 结论一览

| 项 | 结论 | 状态 |
|---|---|---|
| O-12 真实身份映射（采购/法务/普通/撤权） | 5 身份真实 DB+JWT 对照 PASS；2 未映射负例 PASS；真实 API 撤权→`IDENTITY_ROLE_REVOKED`+403→回滚恢复 PASS | **PASS** |
| R17-N2 固定 `_evalUser` | 已替换为 `resolveEvalUser`；`role=legal` 解析到真实法务用户；源码守卫+真 PG 测试 | **PASS** |
| O-13 真实检索 + PG/MinIO 版本关联 | 隔离真实 Milvus `qa_d01/document_embeddings_v2` + 真实 oMLX 向量 + 3 份真实文档（L1/L2/L3，MinIO SHA/大小全一致）；topK/密级过滤/锚点/旧版本/撤权/缺指针负例全过；记录共享 default 缺文档集合 | **PASS（技术证据）** |
| O-11 规则合同 | R13 真实文件 `EMPTY_RULES`（`passed=False`，不把空表当通过）；12 例合同（失效/未生效/冲突/撤销/非法撤销/六字段/UTC）全过 | **代码 PASS / 规则数据 BLOCKED（业务+D03）** |
| O-14 授权快照分母 | 真值 11 条 vs 快照 868 项（20 表/848 列）；真值 missed 10 vs 快照未覆盖 839 列 ⇒ **未对齐**；注入点已存在 | **BLOCKED（业务/C4）** |
| O-15 真实人拒绝 | 修复 `decided_time` 未写；真实 HTTP（18002）非 admin 403 + admin_b 驳回 200；DB/事件/baseline `decided=1 adopted=0 rate=0.0` | **PASS** |
| O-17 跨库运行链安全 | SQL 守卫 15/15、真实 MySQL 只读账号最小权限（USAGE+SELECT）、超时 fail-closed；Oracle/样本分数归 B04 | **运行链安全 PASS / 跨库分数 BLOCKED（B04）** |
| O-18 双 registry 热更新 | 真双进程 + PG LISTEN/NOTIFY 6 步（create/update/冲突回滚/disable/reenable/delete）双实例收敛；audit_outbox 5 条留存 | **PASS** |

## 2. 生产代码变更

- `backend/scripts/eval/fusion/identity.py`（新增）：真实身份映射解析（fail-closed）
- `backend/scripts/eval/fusion/v15_runner_docs.py` / `v15_runner.py` / `run_fusion_v15.py`：`_evalUser`/`--identity-map` 接入
- `backend/scripts/eval/fusion/approved_rules.py`：规则合同（失效/冲突/撤销/空表报告）
- `backend/app/services/ontology_modeling/modeling_review.py`：5 处人工处置回填 `decided_time`
- 新增测试：1 unit（24 例）+ 2 integration（真实 PG，7 例）；最终回归 **148 passed, 1 skipped**（exit 0）

## 3. 证据索引（本目录）

| 路径 | 内容 |
|---|---|
| `baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md` | 六件套 |
| `o-issues-tracking.csv` | O-11/O-12/O-13/O-14/O-15/O-17/O-18/R17-N2 状态追踪 |
| `handoff.md` | 给 A03/D03/A04/B04/D 线交接与契约 |
| `identity-map.json` | 真实身份映射（无口令/密钥） |
| `deliverables/identity-matrix-live.{json,csv}` | 5 身份矩阵 + 未映射负例 + 撤权/恢复 |
| `artifacts/r13-real-validation.json` | R13 真实 `rules=[]` 校验报告 |
| `artifacts/rules-contract-summary.{json,csv}` + `artifacts/rules-cases/` | 12 例规则合同 |
| `artifacts/real-retrieval.json` | 真实召回/版本对账/负例/Milvus 库存（不含正文） |
| `artifacts/o14-snapshot-denominator.json` | 真值 vs 授权快照分母对账 |
| `artifacts/o15-real-rejection.json` | 真实候选驳回 + DB/事件/baseline |
| `artifacts/o17-crossdb-security.json` | SQL 守卫/MySQL 只读/超时/D01 引用 |
| `artifacts/o18-dual-registry.{json,csv}` | 双进程热更新 + 审计留存 |
| `tools/*.py` | 全部可复跑证据工具 |

## 4. 阻塞与待办（不宣称通过）

| 项 | 阻塞 | 责任人 |
|---|---|---|
| O-11 规则数据 | `approved-rules.json rules=[]`；需独立授权人四眼审批发布 | 业务 + D03 |
| O-12 正式 1 题 | `role=purchaser;org=A;user=甲` 无真实用户映射（另 `org=A+B` 无跨组织身份） | D03/A03 |
| O-14 授权快照分母 | 版本化真值名册（快照全列+外键+规则/指标）需业务+C4 批准 | 业务建模 + C4 |
| O-17 跨库样本 | Oracle/MySQL 各 15 项样本分数（本包只验运行链安全，未重连生产业务库） | B04 |
| O-13 正式复跑 | 正式 40×4 待 A04/D03；共享 default Milvus 缺 document 集合 | A04 / D03 / D |

## 5. 提交

- 分支：`feat/b02-fusion-permission-rules`（基线 `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`）
- 工作树：`.worktrees/b02`；未合并、未开 PR、未生产发布。
