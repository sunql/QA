# R17 · 摘要（summary）

```
工作包   V1.5.2 R17 · 评测真值、证据锚点及争议清理（A5 牵头，业务负责人裁决，C 核原件，B 核口径）
分支     feat/v152-r17（基线 origin/main = fe2fe77e；未 rebase / 未 merge / 未 push）
提交     code: 6f590c7b（feat(r17): --approved-rules 改读 R13 approved-rules.json …）
         docs: 本归档提交（docs(r17): 归档与证据）
状态     DONE_WITH_CONCERNS
         技术侧：C01/C02/C08/C09 通过；C04/C05/C06/C07 待验（外部阻塞）；C03 待验（业务未裁定）
         正式 40×4 与 G2：**待验 / 不可签**（批准 0、争议 12 未裁定、R13 规则空表）
```

## 1. 三判定

| 判定 | 结论 | 依据 |
|---|---|---|
| **能否交接** | **能** | 六件套 + `roster-diff.csv` / `disputes.csv` / `anchors.csv` / `o-issues-ledger.csv` / `pending-signatures.*` / `scorecard.md` / `run-index.csv` / `l3-handoff.*` 齐备；原运行可定位到 executionId |
| **能否验收** | **本包范围内部分可验收** | C01/C02/C08/C09 通过；C03/C04/C05/C06/C07 均因业务签认/裁定/原件授权/最终环境**待验**；未签任何 G 关口 |
| **能否启用** | **不可启用正式评分/切流** | 批准 0 ⇒ 正式分母为空；12 争议未裁定；015～020 锚点阻塞；R13 获准规则为空；正式 40×4 未跑 |

## 2. 本轮真增量

| # | 增量 | 结论 |
|---|---|---|
| 1 | **代码最小实现**：`--approved-rules` 只认 R13 `approved-rules.json`（六字段 + 生效起止 UTC 左闭右开）；空表/草稿/裸字符串/缺字段/非法有效期 ⇒ 无批准来源 ⇒ 规则相关变化 `UNTRACEABLE` | 新增 `fusion/approved_rules.py`，接入 `commandDiff` / `ruleTraceOf`；TDD：8 failed → 10 passed；`ruff` 通过；不改评测算法/阈值 |
| 2 | **名册差异表**（40 行 × 24 列） | 逐题真值/误差/时区/权限/适用规则/引用定位/批准人/依据；A04 对齐差异 0；**新增 0 / 失效 0 / 待签 40** |
| 3 | **争议台账**（Q1～Q12）与 **O 台账**（O-1～O-18 + R17-N1/N2）**分开编号** | `disputes.csv` 12 项全部未裁定（结论/日期/规则版本为空）；`o-issues-ledger.csv` 20 行 |
| 4 | **锚点核验**（013～020） | 013/014 回归 `DOC-EVAL-001#p1` 双向通过（原文 0.3% / 30% 作为预付款）；015～020 锚点不在 golden、原件仅七条且事实缺失/错条款、L2 未授权、目录未播种 ⇒ **全部阻断**；不补造页码 |
| 5 | **冻结与独立运行索引** | `freeze-manifest.json`（题库 4 哈希/数据/模型/提示/身份/开关/R13 文件）；`run-index.csv`（含 `formal-40x4` 与 `l3-remediation-rerun` NOT_RUN）；`run-integrity.json`（32 唯一记录、attempt=1、32 执行号/会话号） |
| 6 | **同基线复算（不重生成证据）** | `recheck/` 输出与 int-03 归档**字节一致**：diff 18 SAME/6 NA；degrade 72/72（digest 不变）；score 24/32（official=false）；mode-results 184 行；approved-roster 40 行（批准 0，exit 3） |
| 7 | **评分卡与 L3 交接** | 融合 24/32=75%（目标 ≥90%，差 15pp）；引用 24/32=75%（目标 ≥95%，差 20pp）；越权 0；事实证据覆盖 100%；核心指标命中 87.5%；L3 原运行逐 executionId 可查，整改后新运行待验 |

## 3. 提交与变更面

| 提交 | 内容 |
|---|---|
| `6f590c7b` `feat(r17)` | 新增 `backend/scripts/eval/fusion/approved_rules.py`；改 `v15_commands.py`、`v15_runner_docs.py`；`app/tests/unit/test_v15_int03_roster.py` +10 用例（`TestApprovedRulesSource`） |

- 无新增测试文件；**+10 unit 节点**（既有文件）⇒ 交 B5 判定是否重算 CI 基线。
- 零迁移（head `0233`）；零前端改动；零生产/数据库业务写入；未动 int-03 归档。
- 测试：unit 113 passed（4 文件）；integration 18 passed / 1 skipped；退出码 0；`ruff` 0；`git diff --check` 0。

## 4. 关键发现（新登记）

| 编号 | 发现 | 归属 |
|---|---|---|
| R17-N1 | 015～020：`DOC-EVAL-002#clause-N` 不在 `golden.json`；原件 `contract_002.pdf` 仅 1 页七条，015/017/019/020 事实不存在、016/018 错条款；DOC-EVAL-002 密级 L2 未授权且未播种目录 | C 线 + 法务/合同负责人（Q9） |
| R17-N2 | `v15_runner_docs._evalUser` 固定 `roles=("purchaser",)`、`dbUserId=0`，未按题库 `identity_ref` 的 `role=legal` 构造 ⇒ 授权核验口径与题库身份不一致 | A5 / D1 |
| — | `replay.sh` 只读审阅 4 条发现（未传 `--approved-rules`；`|| echo` 吞退出码；`rm -rf` 默认目录；默认旧测试库）——未修改归档，正式复跑须修正 | A5（正式运行时） |

## 5. 遗留阻塞与复跑条件

| 阻塞 | 责任人 | 复跑条件 |
|---|---|---|
| 40 题业务签核（批准 0） | 业务负责人 / 采购业务 / 法务 / 安全 / 数据 / 会话负责人 + QA 落账 | 逐题签核并填 `reviewer_ref` → A5 复跑 40×4 |
| 12 项争议未裁定 | 各争议责任人（`disputes.csv`） | 裁定并回写审批册 §5 |
| R13 获准规则为空 | 业务负责人 + D1 + B2 | 审批发布后回填 `approved-rules.json` `rules[]` |
| 015～020 锚点/授权/缺事实 | C 线（原件方）+ 法务/合同负责人 | 提供含条款锚点与 ≥L2 授权身份的原件版本；不补造页码 |
| 正式 40×4 与 G2 | A5（执行）/ D + 业务（前置） | 以上齐备 + R13/R15/R16 有效版本 + 最终环境；新目录运行；保留失败/超时/缺失 |
| L3 整改后新运行 | A5 / D3 / B4 | A04 题库修订升版 + 裁定；见 `l3-handoff.md` §2 |
| 真实 Milvus 召回 / 真实授权面 / 三库 / 双 registry | B/C 线 / D1 / B3 / D 线 | 见 `o-issues-ledger.csv` |

## 6. 交接文件清单

| 文件 | 用途 |
|---|---|
| `baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md` | 六件套 |
| `roster-diff.csv` | 40 题名册差异（对齐 A04/A5） |
| `disputes.csv` | Q1～Q12 争议裁定台账 |
| `anchors.csv` | FUSION-013～020 锚点核验 |
| `o-issues-ledger.csv` | O-1～O-18 + R17-N1/N2 |
| `pending-signatures.csv` / `pending-signatures.md` | 待签单 |
| `scorecard.md` | 分子分母 / 目标差距 / NA / 退化 |
| `run-index.csv` | 独立运行索引（含正式 NOT_RUN） |
| `l3-handoff.md` / `l3-handoff.csv` | L3 交接（错答/原运行/整改后待验） |
| `artifacts/freeze-manifest.json` | 冻结清单 + replay.sh 审阅发现 |
| `artifacts/run-integrity.json` | 8×4 记录唯一性/完整性校验 |
| `artifacts/anchors-verify.json` | 锚点回读结构化结果 |
| `artifacts/recheck/` | 同基线复算输出（与 int-03 字节一致） |

## 7. 纪律核对

| 项 | 状态 |
|---|---|
| 未代签 | ✅ 40 题未签一题；12 争议未裁定；G1～G5 未签 |
| 未改题库/名册/计划/golden | ✅ 哈希未变（`baseline.md` §1.1） |
| 未改评测算法/阈值/评分器 | ✅ 仅 `--approved-rules` 接入 |
| 未新增/修改迁移 | ✅ head `0233` |
| 未碰生产/5433 | ✅ 仅 `qa_metadata_test_v152_r17` 与只读文件 |
| 未重生成已有证据 | ✅ int-03 归档只读；复算写 R17 新目录且字节一致 |
| 不伪造 runId/executionId | ✅ 正式/L3 新运行 `NOT_RUN` 且 id 留空 |
| 未 push / 未开 PR / 未合并 | ✅ 仅本地提交 |
