# INT-07 · V1.5 —— 任务书执行清单

**基线**：`main` `00fd8735`　**分支**：`feat/v15-int07`（worktree `.worktrees/v15-d`）
**任务书**：`docs/1220/QA_Harness_V1.5_18/D_平台与运营/INT-07_跨模块权限、证据与G1联验.md`
**总控**：`docs/1220/QA_Harness_V1.5_18/00_总控与派单顺序.md`
**总计划**：`docs/1220/QA_Development_Plan_V1.5.md`（§7 D 线 / §8 遗留归属 / §9 验收与真值）

> ⚠️ 总控与任务书里的基线 `58b3d15c` **已过期**；本包一切以 `git log` 实际状态为准（`00fd8735`）。

## 0. 执行项（逐项对应任务书 §3）

| 项 | 任务书指令 | 本包动作 | 状态 | 归档位置 |
|---|---|---|---|---|
| **INT-07.T01** | 建立差异表：对照联合矩阵、历史可见性及原工具守卫，追踪入口/调用链/数据读写/权限/开关及测试，逐行登记**已有证据 / 仅补测 / 需修改 / 外部阻塞**；冻结样本与比较基线 | 建 `baseline.md`（基线复用表 + 上游状态实查 + 复用表）；逐行登记 11 项的证据面；差异分类见 `baseline.md` §2 | ✅ 完成 | `baseline.md` |
| **INT-07.T02** | 按原 11 项更新证据，核身份、归属及调度；先固定「J01/J03 同名资产和多步聚合」的输入与断言，再补缺口；完成条件为行列受限，不能从汇总反推其他组织 | J01/J03 既有判据**同版复跑**（exit 0）；本包**未改动**该路径 ⇒ 无需补测；调度身份与角色快照**只引用 D01**（生产 UNKNOWN） | ✅ 完成 | `J01-J08.csv` / `verification.md` §2 |
| **INT-07.T03** | 分离「仅文档撤权」与「部分数据失权」；先固定「J02/J04 先问后撤权再续问」的输入与断言，再补缺口；整条隔离与保留授权事实**分别裁决** | J02/J04 既有判据**同版复跑**（exit 0）；**整条隔离与保留获准事实分别登记**（D-01），**未直接认定等价** | ✅ 完成（**决策未决**） | `J01-J08.csv` / `g1-checklist.md` §3 D-01 |
| **INT-07.T04** | 验证流式、复制和文件交付时权限；先固定「J05/X02 生成后取件前撤权」的输入与断言，再补缺口；旧件拒绝，后续片段无新泄露 | J05/X02 两条口径（asset + legacy）**均复跑**（exit 0）；**流式后续片段**：实测**未实现**中途复查 ⇒ 登记边界与待决（D-07），**未擅自改生产** | ✅ 完成（**1 项待决**） | `J01-J08.csv` / `platform-extra.csv` P-08 |
| **INT-07.T05** | 检查跨副本、旧会话与治理读取；先固定「J06/X01/X03 并发复制；J07/J08 无主、未知依赖」的输入与断言，再补缺口；复制失败无残留，旧内容保守隔离，恢复重验 | J06/X01/X03/J07/J08 既有判据**同版复跑**；**新增**运行面缺口用例 N01–N06（含畸形依赖 fail-closed、存量无依赖口径固化）；复制失败无残留由既有 X01 证明 | ✅ 完成（**J07/J08 决策未决 + 新增 D-04**） | `new-cases.csv` / `g1-checklist.md` §3 |
| **INT-07.T06** | 增量复核路由、工具停用、租约、凭据轮换与 Wiki 审计；先固定「缓存命中后禁用工具、活跃任务跨实例恢复」的输入与断言，再补缺口；禁用立即生效，活跃任务不被接管，操作可追溯 | 工具停用三层**同版复跑**（D08，含真实子进程跨副本层）；编排租约 + 研究任务租约套件**同版复跑**；Wiki 审计**新增 5 条**固化；凭据轮换**未执行**（登记）；路由/启动校验（D09 归属）**未纳入本轮复跑**（单列 P-01） | ✅ 完成（**1 项单列 + 2 项待决**） | `platform-extra.csv` |
| **INT-07.T07** | 逐行核对原表、三轮记录和生产待查项；**11 个原编号各一条，新增项独立，未知和阻塞不转通过**；提供可复查的输入、原始结果与证据路径；签署 G1；CHAT-02 / INT-05 复用交付检查；归属上游的缺陷只提交复现和契约回归 | `J01-J08.csv`（8 条）+ `X01-X03.csv`（3 条）= **11 条各一行**；新增 13 条独立在 `new-cases.csv`；生产 13 项**独立**在 `prod-pending.csv`（全 UNKNOWN）；**未代签**；INT-05 交付检查 = 拒绝码契约表（N12） | ✅ 完成（**G1 未签署**） | `g1-checklist.md` / `J01-J08.csv` / `X01-X03.csv` / `prod-pending.csv` / `new-cases.csv` |
| **INT-07.T08** | 恢复和交付；关闭受影响交付入口，失效缓存及下载句柄，保留当前撤权与审计；对照恢复前后版本、权限、业务结果和审计；按第 4 节逐项更新状态，明确未覆盖的环境与角色 | 逐项状态已更新（`J01-J08.csv` / `X01-X03.csv` 的「本轮技术结果 / 决策状态」两列）；**未覆盖的环境与角色**已列（`prod-pending.csv` 13 项 + `platform-extra.csv` P-01 单列）；**本包零生产改动 ⇒ 无受影响交付入口需关闭**，缓存/下载句柄面由既有 X02 判据覆盖 | ✅ 完成 | `rollback.md` / `verification.md` §4 |

## 1. 交付物（任务书 §6）

| 交付物 | 内容 | 接收人 |
|---|---|---|
| `J01-J08.csv` | J01–J08 逐条：技术结果 vs 决策状态**分列** | 发布负责人 / 签署人 / A 线 |
| `X01-X03.csv` | X01–X03 逐条 + **实际拒绝层** + 变异证据 | 发布负责人 / 签署人 |
| `new-cases.csv` | **新增 13 条**用例另表（不混入 J/X 原编号） | 发布负责人 / 各上游 owner |
| `platform-extra.csv` | 平台类回归**单列**（13 项） | 发布负责人 |
| `prod-pending.csv` | 生产待查 **13 项**（计数未知不写 0） | 发布负责人 / 运维 |
| `g1-checklist.md` | G1 三栏判定 + 待决清单（D-01～D-07）+ 签署建议（**不代签**） | 发布负责人 |
| `baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md` | 六件套归档 | 仓库负责人 |

## 2. 复跑批次与实测结果（本包）

| 批次 | 套件 | 结果 |
|---|---|---|
| ① | J/X 矩阵既有判据 8 套件（`test_v14_d07_layers` / `test_p0_09_t01_asset_key_gate` / `test_p0_09_t02_visible_history` / `test_p0_09_t03_public_example` / `test_p0_09_v13_d07_scope` / `test_p0_09_v13_d07_doc` / `test_p0_09_batch1_recheck` / `test_p103_dependency_contract`） | **67 passed**，exit 0 |
| ② | `test_v14_a03_citation_export_and_revoke` / `test_v14_ont06_cache_revocation` / `test_v14_d06_history_ownership` / `test_v14_d08_tool_disable_matrix` / `test_agent_run_visibility`(unit) | **34 passed, 1 skipped**，exit 0（跳过项 = 未设 `P103_V14_A03_EVIDENCE_DIR`，不落交付物） |
| ③ | `test_agent_orchestration_worker_claim` / `research/test_v14_c03_research_task_lease` / `test_p0_07_v13_d05` / `test_session_guard_api` / `test_p0_08_c05` + **新增** `test_v15_int_07_run_visibility` | 见 `verification.md` §2 |
| ④ | **新增** `test_v15_int_07_wiki_audit` | 见 `verification.md` §2 |
| ⑤ | **新增** `test_v15_int_07_int05_rejection` | **2 passed**，exit 0 |

## 3. 新增用例清单（= CI 基线重算义务）

| # | 文件 | 用例数 |
|---|---|---|
| 1 | `backend/app/tests/integration/test_v15_int_07_run_visibility.py` | 6 |
| 2 | `backend/app/tests/integration/test_v15_int_07_wiki_audit.py` | 5 |
| 3 | `backend/app/tests/integration/test_v15_int_07_int05_rejection.py` | 2 |
| | **合计** | **13** |

⇒ **需重算 CI 基线**（交 B 线 INT-08 / 合并负责人统一做一次；**本包不改** `baseline.csv`）。

## 4. 提交纪律

- 每完成一块独立工作即本地 commit（conventional commits，中文说明）。
- **未 push、未开 PR、未合并**。
- 归档与测试文件同批提交，便于复现。
