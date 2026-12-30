# A03 · 基线（baseline）

> 任务：QA Harness 下一批收口 V1.0 · A03｜融合问答运行链定向整改（W1）
> 基线 main：`d3d6731a`（#380 已合并）；本包分支 `feat/a03-fusion-runner-fix`（独立 worktree `.worktrees/a03`）。
> 复用原则：不重构已实现的 R15/R16/R17 运行链；只修真实复现的失败、计分偏差与异常路径。
> 历史证据（`Harness/changes/2026-12-27-v152-r17/`、`2026-12-27-v152-int-03/`）保持原貌，未改动。

## 1. 环境与基线

| 项 | 值 |
|---|---|
| 基线 SHA | `d3d6731a`（origin/main） |
| 代码提交 SHA | `223353a1`（本包代码/测试提交） |
| 迁移头 | `0234 (head)` |
| 隔离测试库 | `qa_metadata_test_a03 @ localhost:5434`（专用；已 `alembic upgrade head`） |
| 诊断运行库 | `qa_metadata_test_a03run @ localhost:5434`（独立于 pytest 清理） |
| 真实模型（本轮可用） | 本地 oMLX `Qwen4-35B-A3B-4bit @ http://127.0.0.1:8888/v1`（`disable_thinking=true`；R17 的 `Qwen3.8-27B-4bit` 当前不在 oMLX `/v1/models` 列表） |
| 共享栈 | 5173/8000/`5433` **未触碰**；5180/18000 未触碰 |
| D01 | 5181→18001 / `qa_metadata_test_d01` **未写入**（仅读取 `/tmp/qa_d01/d01.env` 口令与密钥变量用于本地模型加密/解密；测试库另建） |
| 真实业务库 | 未连接、未写入（诊断只用本地模拟夹具 `v14a05_proc.proc_order_line`） |

## 2. 上游已交付（只读检查，未 merge 到本分支）

| 上游 | 分支/PR | 已交付 | 本包使用方式 |
|---|---|---|---|
| A02 | `origin/feat/v10-w0-batch-b03`（#385） | `plan` 子命令 + `v152_formal_plan*.py`（160 唯一键；结构非法 exit 2 / 业务未签认 exit 3）；`Harness/changes/2026-12-29-v152-a02/`（40 题名册、`o-issues-tracking.csv`、handoff） | 只读接口契约；本包实现**执行侧**（消费 plan-rows/plan-keys/plan-summary）；**未改 A02 文件** |
| B02 | `origin/feat/b02-fusion-permission-rules`（#389） | `identity.py::resolveEvalUser`（真实身份映射，fail-closed）、规则合同校验、`real-retrieval.json`、handoff | 本包 `_resolveEvalUser` 在配置 `V15_EVAL_IDENTITY_MAP` 且 B02 模块已合入时调用；未合入/未配置 ⇒ 按 `identity_ref` 构造身份（R17-N2 修复）并保留 O-12 BLOCKED |
| C03 | `origin/feat/v10-w0-batch-b03`（#390） | `citation-version-contract.md`（页级 `DOC#pN`/版本维度）；`document_search.py` 页级 ref + `sourceRef.page` + 版本字段；`contract_fixture` `page_number=1` | 本包新增 `citation_locator.py` 被动消费 `ref`/`sourceRef.page`/版本字段（不猜页）；C03 未合入 ⇒ 生产仍文档级，O-5/O-10 端到端保持 BLOCKED |

## 3. 已实现 vs 尚缺（开工时缺口）

### 3.1 已实现（复用，不重做）

- `backend/scripts/eval/run_fusion_v15.py`：`roster` / `approved-roster` / `mode-results` / `samples` / `generate` / `revoke` / `degrade` / `diff` / `score`；退出码 0/1/2/3/4；`resolveDbUrl` 隔离守卫。
- 运行链模块：`v15_runner_docs.py`（样本/文档/主流程）、`v15_runner_judge.py`、`v15_runner.py`、`generation.py`（真实模型 + 受控名单闸 + 源类型格式契约）、`scoring.py`（`fusion-scorer-v1.4.0`，四模式评分 + 负例拦截）。
- 40 题题库 `fixtures/fusion/cases.jsonl`、160 行 `plans.jsonl`、300 行 `roster.jsonl`；`contract_fixture.py` / `v152_contract_samples.py`（FUSION-013/014 页级锚点可核，015～020 锚点不可核）。
- R17 Harness：`o-issues-ledger.csv`（O-1～O-18/N1/N2）、`artifacts/recheck/*`（候选预跑 8 题×4=32 条，`official=false`）。

### 3.2 尚缺（本包处理 / 转交）

| 项 | 开工时事实 | 处置 |
|---|---|---|
| A02-N1 | `generate` 仅 `--sample-set v15/contract/all` ⇒ 结构上只产 8×4=32；正式 40×4=160 无执行侧接线 | 本包新增 `v152_formal_run.py` + `run_fusion_formal.py` 消费 A02 计划键；正式 40×4 因批准 0/40 仍 BLOCKED（exit 3） |
| O-5 引用粒度 | 生产 `buildDocumentEvidence.ref=catalog.document_id`（文档级）；题库锚点页级（`DOC-EVAL-001#p1`）⇒ 2 条 `CITATION_ANCHOR_MISMATCH` | 本包 `citation_locator.py` 页级优先消费 C03 的 `sourceRef.page`；C03 未合入 ⇒ 端到端 BLOCKED（C03） |
| O-6 013/014 量纲 | 题库 013 `0.3`(=0.3%) vs 014 `0.3`(=30%) 互斥；实测 014 得 30 判 FAIL | 业务/题库问题 ⇒ **BLOCKED**（A04 题库 owner） |
| O-7 breakdown | 013 期望 `breakdown.per_day=0.003` 与 `value=0.3` 差 100 倍且生成契约无 breakdown | 题库/契约问题 ⇒ **BLOCKED**（A04）；评分器已能检出 |
| O-8 单位 | 题库 `unit=比例` vs 原文/模型 `%` | 词表问题 ⇒ **BLOCKED**（A04 统一） |
| O-9 拒绝正确却计错 | 题库无逐模式期望；合同题在 00/01（答案增强关）正确拒答被判 `ANSWER_REFUSED` ×6（其中 014 10/11 实为错答被运行器误记 deny） | 本包评分器支持逐模式期望（`deny_modes` / `expected_decision_by_mode` / `modeExpectations`）+ 修正 `decisionOf`；样本导出 `deny_modes`；正式题库逐模式真值仍待 A04 契约（BLOCKED） |
| O-10 过期版本 | 换版定位依赖 C 线 v2 检索（版本维度） | 本包 `citation_locator.py` 消费 `versionId/parseRunId/blockIds`（缺省记 `unknown`，不回落最新版）；端到端 **BLOCKED**（C03 v2 检索） |
| O-16 冲突断言 | int-03 conflict 记录 1 PASS/7 FAIL；其中 `FUSION-013` PASS 是**假绿**（运行器写死 `abs(diff) > 0.5`，0.5 vs 0.3 差 0.2 被放过） | 本包 `valueProblems` 改为按期望行 `tolerance`（默认 0）；冲突措辞断言保持严格；业务裁定是否必须显式并列 ⇒ **BLOCKED**（数据/口径负责人） |
| R17-N2 / O-12 | `_evalUser` 固定 `roles=("purchaser",)`、`dbUserId=0`；8 道 `role=legal` 题身份错 | 本包 `_evalUser` 按 `identity_ref` 构造 role/org/user；真实授权面（可撤权 DB 身份）**BLOCKED**（D01/B02 映射） |
| N1 015～020 | 锚点 `#clause-N` 不在 golden、原件缺事实/错条款、`DOC-EVAL-002` 为 L2 未授权；6 题不可签 | **BLOCKED**（C03 原件版本/锚点 + 法务 Q9）；本包驱动尊重 A02 `plan-summary` 的 block 阻断 |

## 4. 基线复现（原 8 题诊断；真实模型归档，非正式成绩）

来源：`Harness/changes/2026-12-27-v152-int-03/artifacts/run`（真实模型 `Qwen3.8-27B-4bit`，sha `e3729816`；归档保持原貌）。
汇总：`artifacts/baseline-reproduction.json`。

| 指标 | 实测 | 分母/口径 |
|---|---:|---|
| 主记录（8 题 × 4 模式） | **32** | 32 唯一 `(sample,mode)`；32 唯一 `execution_id` / 32 唯一 `session_id`；attempt 全 1 |
| **运行成功**（runner PASS） | **30/32 = 93.75%** | 分母 32；FAIL 2（FUSION-014 10/11：期望 0.3 实得 30，O-6） |
| **答案成功**（评分器 pass） | **24/32 = 75.00%** | 分母 32（未更换分母）；FAIL 8：`ANSWER_REFUSED` ×6 + `CITATION_ANCHOR_MISMATCH` ×2 |
| 融合正确率 | 24/32 = 75.00% | 同评分器 accuracy |
| 引用准确率 | 24/32 = 75.00% | 原始分母口径（合同题 4 模式均按 answer 计） |
| 核心指标（10/11 模式） | **14/16 = 87.50%** | 失败 2 = FUSION-014 10/11（0.3 vs 30） |
| 事实证据覆盖 | **32/32 = 100%** | `evidence_ids` 非空 |
| 退化注入阻断 | **72/72** | `baselineUnchanged=true` |
| 模式结果表 | 184 行 / 46 题；PASS 30 / FAIL 2 / NOT_RUN 152 | 唯一执行号/会话号 32/32 |

> 「运行成功」与「答案成功」分开统计：运行器 PASS 不等于答案正确；评分器 pass 24/32 是答案成功。
> 以上全部为**候选预跑**（业务批准 0/40，`official=false`），**不是正式成绩，不能代替 A04**。

## 5. 未关闭/外部阻塞（基线时点）

- 业务批准 0/40；12 项争议 0 裁定（2 BLOCKED / 10 待业务确认）；11 占位 0 签；R13 批准规则 `rules=[]`；正式 40×4 记录 0/160。
- 上游 W0 分支未合入 main（A02/B02/C03）；本包不合并、不改其文件。
