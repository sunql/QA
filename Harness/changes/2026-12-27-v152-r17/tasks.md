# R17 · 任务清单（T01～T08）

> 结论限定为：**通过 / 失败 / 待验（含部分）/ 经批准不适用**。关键项未验不关闭。
> 本轮**无代签**；业务批准、争议裁定、G1～G5 均未签。

| 任务 | 要求 | 本轮动作 | 状态 | 证据 |
|---|---|---|---|---|
| **T01 固定基线** | 保存版本、身份、输入、现状、前置回执和第一处与预期不符的位置；依赖不足继续独立项并标明解锁人 | 记录 HEAD `fe2fe77e` / 分支 / 迁移头 `0233` / 隔离测试库 / 题库 4 份哈希 / 代码同版本核对（`feat/v152-a5` = 基线 `fe2fe77e`；R17 仅 3 文件接入）；前置回执（批准 0、争议 12 未裁定、R13 规则空表）；第一处差异 = `--approved-rules` 未按 R13 校验（已修）；第二/三处 = 015～020 锚点/授权、业务签认缺失；R17.Δ 差异分类 | ✅ 通过 | `baseline.md`、`artifacts/freeze-manifest.json` |
| **T02 盘点名册** | 核 O-1～O-18 与争议清单**分开编号**；对齐 A04 与 A5 的题号、版本、口径、预期可答性；逐题保留真值、允许误差、时区、权限、适用规则、引用定位、批准人和依据；列新增/失效/待签数 | `roster-diff.csv` 40 行（真值/误差=0/时区 as_of 工厂当地日/权限 identity_ref/适用规则/引用定位/批准人空/依据 notes）；A04 对齐：题号 40、差异 0、cases sha 与 A04 manifest 一致；**新增 0 / 失效 0 / 待签 40**；可答性分档 26/1/1/6/6；缺陷标记：占位 11、锚点不可核 6、量纲冲突 2、口径待确认 1；`o-issues-ledger.csv`（O-1～O-18 + R17-N1/N2）与 `disputes.csv`（Q1～Q12）分开 | ✅ 通过（盘点）；待签计入待办 | `roster-diff.csv`、`o-issues-ledger.csv`、`disputes.csv` |
| **T03 裁定争议** | 12 项各列原题、冲突、可选解释、影响题号、业务责任人、结论与日期；登记获准规则版本和有效期；仅接收真实业务批准，未决不静默移出分母、不自动选口径；无签字交待办，不代签 | `disputes.csv` 12 行：原题/冲突/可选解释/影响题号与数量/责任人/`未裁定`；结论、日期、规则号/正式版/生效起止/批准人/来源**全部留空**；未静默移出分母（批准分母仍空）；`pending-signatures.md` 交办 | ⚠️ 待验（**外部阻塞**：业务负责人未裁定；台账已交） | `disputes.csv`、`pending-signatures.md` |
| **T04 恢复锚点** | 013/014 回归 `DOC-EVAL-001#p1`；015～020 逐题从原件版本查 PDF 页区或 Excel 单元格，核授权、打开及答案事实；双向定位；错版/丢失/无权阻断；缺源交 C，不补造页码；修复后复测受影响题 | 013/014：`verifyCorpusAnchor` 通过（hit p1；0.3% / 30%作为预付款 命中）；授权 L1 允许；目录已播种 → `verified_anchor_truth_pending`；015～020：`#clause-N` 不在 golden（仅页级锚点）；原件 `contract_002.pdf` 1 页七条；L2 未授权 + 未入目录；事实 absent/错条款；6 题 `blocked_anchor_unverifiable`；**不补造页码**；交 C 线 + 法务（Q9）；修复后复测**待验** | ⚠️ 部分（013/014 通过；015～020 阻断待 C/业务） | `anchors.csv`、`artifacts/anchors-verify.json` |
| **T05 冻结运行** | 只读审阅 replay.sh、参数和原模式含义；冻结题库哈希、数据、模型、提示、版本、身份、开关；批准后在新目录用真实 PG、模型及独立会话跑 00/10/01/11；`--approved-rules` 必须取 R13 交付的 `approved-rules.json`；无批准来源规则相关变化一律 `UNTRACEABLE`；不得用候选/草稿充当已批准；40×4 唯一主记录、题版+模式唯一、重试挂原记录、保留失败/超时/缺失、8×4 不外推 | ① `replay.sh` 只读审阅（4 条发现，未改）；② 冻结清单 `freeze-manifest.json`（题库 4 哈希、as_of/snapshot、模型、prompt 两版、身份、四模式开关、R13 文件 sha、scorer v1.4.0）；③ 8×4 记录完整性校验：32 条、32 唯一 `(sample,mode)`、attempt=1、32 唯一执行号/会话号、开关回读与模式一一对应；④ **代码最小实现**：`approved_rules.py` 读 R13 六字段 → `commandDiff` / `ruleTraceOf` 接入；无来源/草稿/缺字段/非法有效期 ⇒ `UNTRACEABLE`（10 单测 + 实跑 R13 文件 diff 退出码 0）；⑤ 正式 40×4 **NOT_RUN**（0/160；批准 0 + 无获准规则 + 最终环境未定） | ⚠️ 部分（冻结/接入/8×4 校验完成；正式 40×4 **待验**） | `artifacts/freeze-manifest.json`、`artifacts/run-integrity.json`、`artifacts/recheck/mode-diff.csv`、`run-index.csv`、提交 `6f590c7b` |
| **T06 裁决与回归** | 重跑错误证据、错口径、过期、撤权、超时及事实数字改变反例；分开列各模式、融合、引用的分子分母、NA 与退化差异；越权零，核心指标和事实证据覆盖各 100%；融合 ≥90%、引用 ≥95% 列差距；正式阈值以签认版为准 | ① 退化复算 72/72（stale_citation 24、wrong_caliber 24、over_privilege 24），原报告 digest 不变；② 评分/模式对照/结果表复算与归档逐字一致：PASS 30/FAIL 2；`ANSWER_REFUSED` 6、`CITATION_ANCHOR_MISMATCH` 2；③ 越权 0（securityFailures=0；over_privilege 24/24 阻断；撤权探针零泄露）；④ 分子/分母：融合 24/32=75% vs ≥90%（差 15pp）；引用 24/32=75% vs ≥95%（差 20pp）；核心指标（10/11）14/16=87.5%；事实证据覆盖 32/32=100%；⑤ NA 6 / SAME 18 / DIFF 0 / UNTRACEABLE 0；⑥ 正式阈值：无签认版（DEFAULT 0.90/0.95 为建议） | ⚠️ 待验（候选预跑复核完成；正式 40×4 未跑；核心指标 87.5% < 100%） | `scorecard.md`、`artifacts/recheck/{score.json,mode-results.csv,mode-diff.csv,degradation.summary.json}`、int-03 j04/conflict/nohit |
| **T07 交接复测** | 为 L3 提供相同题版的错答、原运行与整改后新运行，记录唯一变化因素与不受影响题；可追溯到裁定及来源，模型变更单列；正式样本不足只发技术报告，G2 待验 | `l3-handoff.md` + `l3-handoff.csv`：8 条同题版错答（FUSION-013/014，逐 executionId/sessionId/batch）+ conflict 7 条；原运行路径；**整改后新运行 NOT_RUN**（不伪造 id）；唯一变化因素（题版修订+裁定编号）；不受影响题（其余 38 题 + 6 数据样本）；模型变更单列（本包无）；可追溯 Q9/O-5/O-6/O-9/O-16/score.json | ⚠️ 待验（技术报告已交；新运行待前置） | `l3-handoff.md`、`l3-handoff.csv` |
| **T08 回退与移交** | 恢复上一获准名册引用，隔离无效评分且保留历史，不回写业务答案；交 R18 和业务 | 上一获准名册引用保持 = int-03 `approved-roster.csv`（sha `944b9bb9…`；R17 未改任何题库/名册/业务答案）；无效评分隔离：`score.json` `official=false`（候选预跑），正式目录未生成；历史保留：int-03 归档未改；回退面仅 4 个代码/测试文件（`rollback.md`）；移交 R18 与业务（`summary.md` §6） | ✅ 通过 | `rollback.md`、`summary.md`、文件哈希 |

## 回执口径说明

- **通过**：本包可执行范围内完成并附证据。
- **待验**：依赖业务签认 / 裁定 / 外部环境 / 原件方，不代签、不伪造。
- **经批准不适用**：本包无用例。
- 逐项「预期 / 实际 / 证据 / 命令与退出码 / 跳过原因 / 后续责任人」见 `verification.md`。
