# R18 · 三条业务路径联合验收与冻结建议 —— 结论（summary）

- **包**：R18（V1.5.2 第三批增补 · D 线 · P0 · 2026-12-27）
- **worktree / 分支**：`.worktrees/v152-r18` / `feat/v152-r18`（未 rebase / 未 merge / 未 checkout main）
- **基线**：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（= `origin/main`；第 15 次 CI 基线重算）
- **迁移**：无新增/无修改（`alembic heads` = `0233` 单头）
- **状态**：**DONE_WITH_CONCERNS**（首波台账/环境样本准备/预演证据已完成并本地提交；正式 L1/L2/L3 走查、业务签认与恢复演练**待验**；**不建议冻结、不自动发布**；未 push / 未开 PR / 未合并 / 未触发远端 CI / 未触碰生产）
- **本地提交**：`88406b39`（台账/校验脚本/守卫测试）、`本归档提交（`docs(r18)`）`（六件套/附件/证据）
- **任务书**：`docs/1220/QA_Harness_V1.5.2_R12-R18/D线/R18_三条业务路径联合验收与冻结建议.md`

## 1. 做了什么（首波：只备环境与样本 + 建台账）

1. **固定基线（T01）**：记录 HEAD/分支/origin/main、开放 PR #333–#336、20 包合并前归档、4 份交接件、R14/R16 在跑、R17 缺失、隔离测试库与迁移 `0233`；列出第一处不符与环境缺口（`baseline.md`）。
2. **统一台账（T02/T06）**：建立 5 个 CSV：`L1.csv`（23 行）、`L2.csv`（17 行）、`L3.csv`（14 行）、`chain-index.csv`（8 条业务链 + 2 条样本链）、`evidence-index.csv`（31 条）；统一 `chainId` 关联不同运行号；状态严格四值（通过/失败/待验/经批准不适用）+ 阶段列（code_merged/isolated/real_joint/business_signed/prod_enabled）；首波全部 L1/L2/L3 行为 `待验`，待验行禁止预填 runId/sessionId/executionId/caseId/issueId。
3. **可执行校验（最小实现 + 测试）**：`tools/validate_ledger.py` 校验表头、枚举、18 步覆盖、chainId 引用闭合、待验行禁伪造标识、通过/失败须证据、归档文档齐备；`backend/app/tests/unit/test_v152_r18_ledger_guard.py` 7 例（新增 unit 文件，交 B5）。
4. **环境/样本准备**：固化采购 D1–D7（固定日 2026-12-14，件）与生产 110/150=73.33% 样本链与真值；核对隔离测试库 `qa_metadata_test_v152_r18`（5434）与 Neo4j 7688；登记真实部署/身份/模型/MCP/浏览器/恢复窗口均未授权（不伪造、不造生产数）；`恢复对账.md` 留待验模板。
5. **起始回归与预演（§5）**：后端 4 文件 **53 passed / 1 skipped / 0 failed（exit 0）**；前端 3 文件 **50 passed（exit 0）** + `npm run build` **exit 0**；台账校验器通过、守卫测试 **7 passed（exit 0）**（详见 `verification.md §1.4`）。
6. **判定与交接（T07/T08）**：逐项核 G1–G5（均未通过/阻断/待验，无代签）；单列 300/500 题、外部凭据、恢复窗口、权限、业务签认；收 R12 交接件（PR #336，C07 待验、候选必需 check failure）；四问分开判定：技术合入=未满足（阻断）、路径通过=否（待验）、可冻结=**否（不建议冻结）**、可上线=**否（不自动发布）**；回退与恢复对账为待验模板。

## 2. 关键发现

| # | 发现 | 证据 |
|---|---|---|
| 1 | **无授权隔离环境**：只有隔离测试库（5434）与共享容器（8000/5173，非授权）；无 R18 专用部署/真实身份/真实浏览器/模型凭据/MCP/回滚窗口 ⇒ 正式 L1/L2/L3 全部 `待验` | `baseline.md §2/§6`、`blockers.md B-01~B-09` |
| 2 | **业务签认为 0**：R17 未交；A5 `approved-roster.csv` 40 题批准 0/40、12 项争议未裁、占位 11 题；R13 `approved-rules.json` `rules=[]` ⇒ 无正式获批规则，G2/L2.04/L2.06/L1.01 不可签 | `evidence-index.csv E-08/E-31/E-36`、`G1-G5.md` |
| 3 | **当前候选必需检查 failure**：R12 `gate-runs.csv` 记录 `fe2fe77e` 必需 check `161141328639` exit 1（`test_v152_r4_batch_recovery.py::TestR4Concurrency::test_同摘要并发确认幂等不重复` 201/409）；无同 SHA 三轮 CI ⇒ 阻断签收/不建议冻结 | `evidence-index.csv E-30`、`G1-G5.md §1` |
| 4 | **同批交接状态**：R12/R13/R15/R19 为 OPEN PR（#336/#335/#334/#333）；R14/R16 归档在跑且仍含占位符（未收口）；R17 缺失 ⇒ 只读参考、不复制其结论 | `baseline.md §3`、`evidence-index.csv E-30~E-36` |
| 5 | **G3/G1 缺口**：R19 Oracle/MySQL 各 15 条待验 + 确认语义集空（识别率 unknown）；R20 12 份四组性能记录未交；INT-08 记录四组资源不足/无冻结三轮权限 | `evidence-index.csv E-11/E-13/E-33`、`G1-G5.md` |
| 6 | **可复用证据均为合并前 SHA**：20 包已并入 `fe2fe77e`，但隔离证据 SHA 不同；按「同 SHA 同输入才可复用」只作先验，台账 `actual`/`evidence` 已标注，不得拼接为一次正式联验 | `baseline.md §4/§5`、`design.md §5` |
| 7 | **首轮守卫测试修正（测试自身）**：`tmpPath` 夹具名应为 `tmp_path`、样本真值空格差异 ⇒ 1 failed + 4 errors；仅修测试后复跑通过（未改生产/台账） | `verification.md §1.4` |

## 3. 交付物

六件套：`baseline.md`、`design.md`、`tasks.md`、`verification.md`、`rollback.md`、`summary.md`。

附件/台账：`L1.csv`、`L2.csv`、`L3.csv`、`chain-index.csv`、`evidence-index.csv`、`blockers.md`、`G1-G5.md`、`恢复对账.md`。

工具/测试：`tools/validate_ledger.py`；`backend/app/tests/unit/test_v152_r18_ledger_guard.py`（新增，7 例）。

证据：`evidence/baseline-env.txt`、`evidence/backend-start.log`、`evidence/frontend-tests.log`、`evidence/frontend-build.log`、`evidence/validator.txt`、`evidence/ledger-unit-tests.log`。

## 4. C01–C09 逐条结论

| 编号 | 结论 | 摘要 |
|---|---|---|
| R18.C01 | **通过** | 基线/环境/复用证据/差异清单/第一处不符可复核（`baseline.md`） |
| R18.C02 | **待验** | 台账、chainId、状态枚举、样本定义与校验器已建；真实身份登录与样本恢复未执行（环境不全仅预演，未造生产数） |
| R18.C03 | **待验** | L2 六步台账就绪；恢复演练后重确认下游有效版本未执行；缺批准题 ⇒ L2/G2 不签通过 |
| R18.C04 | **待验** | L1 六步台账（两应用六份回执 + 撤权链）就绪；真实 UI/REST/MCP 与撤权后旧链接不可读待实测 |
| R18.C05 | **待验** | L3 六步台账就绪；原运行→反馈→确认→整改→新运行→复检→复发完整链待实测；故障注入不计正式评分 |
| R18.C06 | **通过（首波台账级）** | 18 步各有结论（全待验）；影响/复跑矩阵、SHA 不混用规则、数据变化下游说明、校验器步骤/chainId 闭合通过 |
| R18.C07 | **通过（结论提交）** | G1–G5 均未通过/阻断/待验（无代签）；单列 300/500 题/凭据/恢复窗口/权限/签认；收 R12 交接件；判定 **不建议冻结、不自动发布** |
| R18.C08 | **待验** | 未执行撤销演练授权/恢复配置快照/核对原应用（无授权窗口）；回退方案与恢复对账模板已交；四线未签 |
| R18.C09 | **通过** | 交付物齐全、证据索引可定位原始记录、未实测项单列并指定复跑人 |

## 5. L1 / L2 / L3 行状态汇总

- **L1.csv**：23 行，全部 `待验`；步骤覆盖 L1.01–L1.06（1/2/2/4/9/5 行）。
- **L2.csv**：17 行，全部 `待验`；步骤覆盖 L2.01–L2.06（2/5/3/2/2/3 行）。
- **L3.csv**：14 行，全部 `待验`；步骤覆盖 L3.01–L3.06（2/3/2/2/2/3 行）。
- **合计 54 行**：`通过 0 / 失败 0 / 待验 54 / 经批准不适用 0`。

## 6. 测试结论

| 套件 | 用例数 | 退出码 | 说明 |
|---|---:|---:|---|
| 后端起始回归（4 个 integration 文件，锁包装、隔离库） | 53 passed + 1 skipped（共 54 节点） | **0** | 跳过项：`test_v15_int03_fusion.py::TestRealModelFusion::test_realModelProducesCitationWithinAllowedAnchors`（未配置真实模型档）；日志 `evidence/backend-start.log` |
| 前端起始回归（3 个 test 文件） | 50 passed（3 files） | **0** | 日志 `evidence/frontend-tests.log`（jsdom `getComputedStyle` 告警非失败） |
| 前端构建（`npm run build`） | — | **0** | `tsc -b && vite build` 成功 |
| 台账校验器（`validate_ledger.py`） | 5 CSV + 文档齐备 | **0** | `校验通过（5 CSV 表头/枚举/18 步/chainId 闭合/文档齐备）`；日志 `evidence/validator.txt` |
| 台账守卫单测（`test_v152_r18_ledger_guard.py`） | 7 | **0** | 7 passed；日志 `evidence/ledger-unit-tests.log` |
| 新增测试文件/节点 | unit 文件 +1 / 节点 +7 | — | 交 B5 判定基线重算；无 integration 文件变化 |

## 7. 遗留阻塞与复跑条件（详见 `blockers.md`）

| 类别 | 关键项 | 责任人 | 复跑条件 |
|---|---|---|---|
| 环境/身份/浏览器 | 无授权隔离部署、真实身份、真实浏览器、模型凭据、MCP、恢复窗口 | 发布负责人/环境方/D1/业务 | 提供隔离部署与凭据 + 真实账号后按 L1/L2/L3 走查 |
| 业务签认 | 40 题批准 0/40、12 争议、正式规则发布（R13 `rules=[]`） | 业务负责人/法务/采购/安全/独立授权人 | 签核并回填 `approved-rules.json`，与 R17 共用一轮跑 L2.06 |
| CI/冻结 | 候选必需 check failure（`test_同摘要并发确认幂等不重复`）、无三轮 CI | C3/ONT-09 + B5/D | 修复或书面裁决 → 新 SHA → 同 SHA 三轮 CI + 独立门禁 |
| 三库/性能 | R19 Oracle/MySQL 待验 + 语义集空；R20 12 份记录未交 | DBA/A5/业务/B5/环境方 | 提供实例/语义集/四组隔离服务后补跑 |
| 同批补单 | R14/R16 在跑未收口；R17 缺失；4 PR OPEN | 各责任线/主控 | 收口并合并后按新 SHA 重建台账/重跑受影响路径 |
| 权限裁定 | J04/J07/J08 未决 | D1/D2/A5/业务+安全 | 裁定后按当前权限复验，不自动认领/不扩权 |

## 8. 移交与下一步

- **D 总控**：汇总本台账与四线签收；按 `blockers.md` 推进；G1–G5 未签前不冻结/不发布。
- **R12/B5**：本单结论为不建议冻结；候选必需 check failure 阻断；新增 unit 测试文件 1 个（+7 节点）交 B5 判定基线重算。
- **A4/A5/C5/B4/D3**：按 `L1.csv`/`L2.csv`/`L3.csv` 的 chainId、预期与复跑条件组织正式走查；同 SHA 同输入才可复用证据。
- **环境方/发布负责人/DBA/业务负责人**：解除 `blockers.md` B-01～B-18。

## 9. 纪律自证

- 未直接修业务代码；未新增/修改迁移（head 仍 `0233`）；未改 CI 阈值/权限/保护规则/`baseline.csv`；
- 未改既有测试断言；新增 unit 测试文件/节点已报告 B5；
- 未触碰生产/5433、未造生产数、未调用真实写工具/外发；未 push/开 PR/合并/触发远端 CI；
- 未代签 G1–G5；未伪造环境证据/运行号；所有未执行项保持 `待验` 并单列责任人与复跑条件。
