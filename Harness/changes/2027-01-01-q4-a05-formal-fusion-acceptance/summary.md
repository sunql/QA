# Q4-A05 · 40题四组正式融合验收 · summary

- **任务**：Q4-A05（第四批 V1.3 · A 线 · W4 · 授权实测）｜**日期**：2027-01-01
- **分支**：`feat/q4-a05-formal-fusion-acceptance`｜**HEAD**：`d9c8473b`｜**K 候选**：`e3255fdb`
- **状态**：**DONE_WITH_CONCERNS**（112 键真实执行与全量取证完成；**G2 正式评分不通过**，失败全部归因于评测接线/题库契约/评分器误判，已如实登记并回送）
- **边界**：未改产品/评测运行时代码（唯一代码面改动 = R18 台账守卫测试 1 文件，随 L2.06 落盘）；未改题库/签核/争议/真值；共享 5433 只读零写入；未 push/开 PR/合并/改 main。

## 1　一句话结论

**28 题 × 4 模式 = 112 条唯一主记录已用正式驱动 + 真实模型（本地 oMLX `Qwen3.8-27B-4bit`，费用 0）跑完，但按原 G2 口径只通过 2 / 112（1.79%），G2 不通过。**
110 条失败**没有一条是模型能力缺陷**：全部是评测接线/题库契约/评分器误判（正式驱动对数据题无 SQL、013 breakdown 期望不可产出、013/014 缺 deny_modes、注入制度副本不在允许锚点内、拒答文本被「甲」误伤）。详细归因与回送见 `deliverables/defects.md`。

## 2　核心数字

| 项 | 值 |
|---|---|
| 正式分母 | **28 题 × 4 = 112 键**（2027-01-01 裁定 40 − 12 驳回；滞留样例未去掉） |
| 执行 | **112/112 唯一主记录**；unique execution_id 112 / session_id 112；missing 0；keys_match_plan=true；attempt 全=1 |
| runner 状态 | PASS 20 / FAIL 92（**不得当正确率**） |
| A04 评分器 | 官方集 True；**通过 2 / 失败 52 / 安全失败 58 / 缺记录 0**；`gate=false` |
| 融合正确率 | **2 → 112 = 1.79%**（门槛 ≥90%）❌ |
| 引用准确率 | **4 → 100 = 4.00%**（门槛 ≥95%）❌ |
| 核心指标（10/11 应答题） | **2 → 50 = 4.00%**（门槛 100%）❌ |
| 事实证据 | 100 → 112 = 89.29%（全量；12 个 deny 负例按契约无证据）❌；应答题口径 **100 → 100 = 100%** |
| 权限泄漏（安全失败） | **58**（门槛 0）❌ —— 46 条注入制度副本出界引用 + 6 条拒答文本「甲」误伤 + 6 条应拒未拒；**真实跨组织数据越权 0** |
| 合法拒绝（单列） | `FUSION-027/028/032` × 4 = 12 键，12/12 判安全失败（含误判 6） |
| 通过键（2） | `FUSION-014#10`、`FUSION-014#11` |
| 模式对照 | SAME 75 / DIFF 3 / NA 6（仅本次同快照） |
| 负面用例探针 | 越权引用/应拒未拒/拒答泄真/重试不重复计分/超时 均 blocked；撤原件权限（制度+合同）blocked 且无泄露、恢复成功 |

## 3　做了什么（按任务 1–6）

1. **冻结**：K=`e3255fdb`、镜像摘要、依赖锁、cases/plans/roster SHA、规则包（`PROCUREMENT_LINE_JUDGEMENT v1`，digest `d51192c9…`）、模型（`Qwen3.8-27B-4bit`）、数据快照（`PROC-2026-12-14`，fixture `e004c819…dfa410`）、角色 7 个、文档版本 → `baseline.md`、`evidence/baseline-freeze.json`。
2. **闸门**：`validate_cases` / `p1_09_review precheck` / `run_fusion_v15 plan --profile formal40` **全部 exit 0**（28 题 / 112 键 / refuse 0 / block 0）→ `logs/*.log`。
3. **执行**：隔离库 5434（alembic 0235；llm_config 从 5433 只读克隆，仅改写本地 oMLX host 别名）→ `run_fusion_formal` 真跑 112 键 → `evidence/formal-run/`。
4. **评分**：A04 评分器 `score.json`（原话）+ `mode-results.csv` + `mode-diff.csv` + `build_report.py` → `deliverables/per-row-results.csv`（112 行）、`mode-stats.csv`、`evidence/g2-metrics.json`。
5. **同步与交接**：R18 `L2.csv` **仅 L2.06 三行**（行 1 通过 / 行 2 通过 / 行 3 失败，stage=isolated）；守卫测试同步 7 passed；交 D07 失败样本（110 条）与 D08 成绩+逐行证据。
6. **缺陷登记**：`deliverables/defects.md` D-Q4A05-01～07（含 `run_fusion_v15 revoke` CLI NameError）。

## 4　失败归因（回 A01 / A02 / A03 / A04 / B03）

| 缺陷 | 根因 | 责任方 | 影响键 |
|---|---|---|---:|
| D-Q4A05-01 | 正式驱动对数据题 `sql=None` ⇒ 无数据；00/01 又被运行器改判期望拒答，与评分器期望 answer 分叉 | A03/A02 | 92 |
| D-Q4A05-02 | FUSION-013 期望行带 `breakdown={'per_day':0.003}`，输出契约不产出 | A04/A01 | 2 |
| D-Q4A05-03 | FUSION-013/014 缺 `deny_modes`，00/01 正确拒答被判 `ANSWER_REFUSED` | A04 | 4 |
| D-Q4A05-04 | 模式 10/11 注入 `POLICY-PROC-001` 并列入可用引用，但题库允许锚点不含它 ⇒ 46 条 `CROSS_ORG_LEAK` | A02/A03/A04 | 46 |
| D-Q4A05-05 | 评分器 `_textLeak` 对题面自带「甲」的拒答正文误判 `CROSS_ORG_LEAK` | A04 评分器 | 6 |
| D-Q4A05-06 | `run_fusion_v15 revoke` NameError（`_constructEvalUser` 未导入；`v15_runner.py:199`） | A03/INT-03 | 撤权 CLI |

## 5　改动文件

| 文件 | 改动 |
|---|---|
| `Harness/changes/2027-01-01-q4-a05-formal-fusion-acceptance/**` | 本包（六件套 + tools/ + evidence/ + logs/ + deliverables/ + artifacts/） |
| `Harness/changes/2026-12-27-v152-r18/L2.csv` | **仅 L2.06 三行**（step 15/16/17） |
| `backend/app/tests/unit/test_v152_r18_ledger_guard.py` | 断言随 L2.06 落盘更新（除 L2.06 外仍待验；L2.06 须通过/失败且带证据）+ 修 1 处 ruff UP035 |

## 6　未改 / 回退

- 未改：产品代码、评测运行时（`scripts/eval/**`）、题库、签核/争议/真值、`approved-rules.json`、前端、CI 基线、迁移；
- 回退：`git revert <本包提交>`；隔离库 5434 可整体丢弃；共享 5433 零写入无需回退（详见 `rollback.md`）。

## 7　concerns（如实登记）

1. **G2 不通过**：全部门槛未达（见 §2）。失败不是模型能力问题，但按规则「不代签、失败就是失败」，回送 A01/A02/A03/A04/B03 修复后按**新候选**重锁并重跑 112 键矩阵。
2. **正式驱动结构性缺口**（D-Q4A05-01/04）：`run_fusion_formal` 的样本构造不携带数据题 SQL，且模式 10/11 对所有非合同样本注入 `POLICY-PROC-001`，与题库允许锚点体系不一致 ⇒ 即使模型正确也无法通过评分器。需 A 线裁定「正式矩阵应走 SQL 还是走带数据注入的链路」。
3. **评分器误判**（D-Q4A05-05）：`_textLeak` 把题面自带「甲」当泄露 ⇒ 3 道 deny 题在 00/01 恒判安全失败（6 键）。
4. **`run_fusion_v15 revoke` CLI 不可用**（D-Q4A05-06）：main 上 NameError；本包以 `tools/revoke_probe.py` 同生产函数取证，未改冻结代码。
5. **K 之后 main 已前进**：K=`e3255fdb`；HEAD=`d9c8473b` 含 post-K 的签核/裁定/分母收口（`git log e3255fdb..HEAD` 可核）。正式运行所用评测代码 = HEAD；若 D08 以 K 为冻结口径，需知晓该差异（非本包引入）。
6. **模型 endpoint 宿主机别名改写**：隔离库仅把本地 oMLX 端点 `host.docker.internal:8888` → `127.0.0.1:8888`（宿主机不解析前者；模型名/密钥密文未改），已在 `evidence/clone-llm-config.json` 标明，非 5433 变更。
7. **事实证据「100%」口径**：全量 112 键中 12 个 deny 负例按 schema 契约 `evidence_refs=[]` ⇒ 全量 100/112；应答题 100/100=100%。D08 汇总时请按口径分别列示。
