# INT-03 · V1.5.2 A5 设计（融合评测与退化裁决 · 第 3 批）

> 分支 `feat/v152-a5` ← `e3729816`｜2026-12-27｜本文件只写**本轮增量**的方案与取舍。

## 1. 本轮要解决的真问题

前序归档（`2026-12-22-v15-int03`）留下三处**没做完**的事：

| # | 遗留 | 本轮处理 |
|---|---|---|
| ① | 「批准数 = 0」只是**一句话**，没有逐题口径、缺件码、责任人与复跑条件 | 出 `approved-roster.csv`（**实际名册**，40 行 × 24 列） |
| ② | 8 道采购条款题被**整体**记成「不可答」 | **分档**：锚点可核（013/014）vs 锚点不可核（015～020），并**实测** |
| ③ | 真实运行只留了 24 条预跑，**没有**提示版本 / 召回结果 / 行键 / 规则命中原因 | 主记录增补 6 个可追溯字段 + `mode-results.csv` |

另外 L2 专项分工给 A5 加了三条硬要求：**真实模型 + 授权发现源 + 同一快照**、
**人工核实 25 个候选**、**名册按五要素去重**、**不得用替身或仅比较最终文本代签**。

## 2. 关键决策

### 决策 1：批准数 **不代签**，但**逐题重算**

`approval.isBusinessApproved` 的口径只有两个来源：`review_status == "approved"`
**且** `reviewer_ref` 非空。仓库里 40 题**全部** `candidate`、`reviewer_ref` 为空，
审批册第 7 节签核区**空着** ⇒ **批准 = 0 是现状，不是过期数字**。

⇒ 本包**不**改 `review_status`、**不**填 `reviewer_ref`；
改为把「0」拆成**逐题可执行**的缺件清单（缺什么 / 找谁 / 什么条件能关闭）。

### 决策 2：名册去重键 = 业务真值 · 审批人 · 时间 · 题目版本 · 原件定位

题号**不进键**：换题号（同内容）⇒ 同键 ⇒ 可识别为重复；
改题面 ⇒ 不同键 ⇒ 不误合并。缺项一律**空串**（不因缺项而合并）。

### 决策 3：合同事实题**需要单独的输出契约**（`sourceKind`）

发现：生产答案契约是**数据导向**的（`PROMPT_ANSWER_SYSTEM`「根据查询结果回答」，
文档依据段「只用于解释口径与规则」）。文档事实题**没有数据面查询** ⇒
模型会**正确地**在正文里说明「依据合同……为 30%」却**不**把数值写进
「【数据结果】」段 ⇒ 数值抽取恒为空 ⇒ 评分器恒判「缺指标」
⇒ **测的不是模型能力，而是契约不匹配**。

⇒ 最小修复（**只改评测层，不动生产**）：

- `AnswerRequest.sourceKind`：`data`（默认）/ `document`；
- `EVAL_OUTPUT_FORMAT_DOC`：只放开「数值可来自文档依据」这一条，
  标签、引用、不得臆测**同口径**；「数据优先」由生产 prompt 保证；
- `OUTPUT_FORMAT_BY_SOURCE_KIND` 选段 ⇒ **数据题的 prompt 逐字不变**。

### 决策 4：「没有引用」**不算**引用编号

模型在引用段写「（无）」「（无可用引用）」时，旧解析把它当引用编号 ⇒
评分器判 `not_allowed` ⇒ **误报越权引用**（CROSS_ORG_LEAK）⇒ 假红。

⇒ 两条过滤：**占位写法** + **含中文的 token**（真实引用编号是 ASCII 标识符）。
⚠️ **ASCII 的非法引用仍被解析出来** ⇒ 安全检查**不被削弱**（有专门单测钉死）。

### 决策 5：文档事实题**没有依据时，正确行为是拒答**

- 答案增强开关**关**（模式 00 / 01）⇒ 系统按设计不注入依据 ⇒ 无依据；
- 检索**零命中**（`--doc-scenario no-hit`）⇒ 同样无依据。

⇒ 这两种情况下**期望拒答**（不得凭空作答、不得给引用、不得泄露期望值），
判据三条：无数值 / 无引用 / 正文不含期望值。

### 决策 6：题库的量纲口径**不自洽** ⇒ 不调评测去迁就题库

| 题 | 原文 | 题库 `value` | 题库口径 | 自洽口径下的值 |
|---|---|---|---|---|
| `FUSION-013` | `按合同总金额的 0.3%` | `0.3` | **百分数数值** | 0.3 |
| `FUSION-014` | `支付合同总金额的 30% 作为预付款` | `0.3` | **小数比** | 30 |

⇒ **任何单一口径都无法同时满足两题**（0.3 与 30）。
⇒ 评测按**原文口径**（013⇒0.3、014⇒30）⇒ 013 命中、014 报口径冲突
⇒ **缺陷交 A04**，本包**不改题库**（题库是 A04 的签核对象，改它会使批次身份失效）。

### 决策 7：不改生产、不改题库、不改评分器

跨包缺陷只交**复现**与**消费端契约测试**（任务书 T03 明文）。
本包改的全是**评测层**：`fusion/` 下的夹具、样本、登记册与运行器。

## 3. 架构与改动面

```
                    ┌──────────── 本包新增 ────────────┐
  40 题题库 ──────▶│ v152_roster.py     实际名册 + 去重键 │
  (A04 签核对象)   │ v152_mode_results  四模式结果 + 归因 │
        │          │ contract_fixture   合同原件夹具      │
        │          │ v152_contract_samples 合同事实题样本 │
        ▼          └───────────────┬────────────────────┘
  fusion/approval.py（未改）        │ 复用
        │                          ▼
        └────────────▶ v15_runner.py（增量：样本集 / 拒答期望 / 可追溯字段）
                                   │
             ┌─────────────────────┴─────────────────────┐
             ▼                                           ▼
   生产接缝（未改）                            确定性检索替身
   chat_document_context.buildDocumentContextResult   （只替换向量召回）
   llm/factory.createClient                            ⇒ 目录闸/密级闸/证据
   model_gateway/sensitivity（受控名单闸 fail-closed）     装配仍是生产码
```

### 模块改动表

| 文件 | 类型 | 说明 |
|---|---|---|
| `fusion/contract_fixture.py` | **新增** | 合同原件目录行（可撤销）+ 确定性召回替身 + 语料锚点回读（与 `build_corpus._pdfPagesWith` 同口径） |
| `fusion/v152_contract_samples.py` | **新增** | `FUSION-013` / `FUSION-014` 运行样本（**无数据面查询**；增强关闭 ⇒ 期望拒答） |
| `fusion/v152_roster.py` | **新增** | 实际名册（24 列）+ 可答性分档 + 五要素去重键 |
| `fusion/v152_mode_results.py` | **新增** | 四模式结果表（30 列）+ 失败**归因**（不改判定） |
| `fusion/v15_samples.py` | 改 | +8 个条款域指标标签；`sql` 可空；`denyModes` / `domain` / `snapshotRef` / `sourceKind` |
| `fusion/v15_runner.py` | 改 | 样本集（`--sample-set`）、按样本装替身、拒答期望、无命中⇒拒答、可追溯字段；**三模块拆分**（行数治理）：样本/文档/生成主流程见 `v15_runner_docs.py`，判定辅助见 `v15_runner_judge.py`，`v15_runner.py` 保留 CLI 入口/撤权与原公开名 re-export |
| `fusion/generation.py` | 改 | `sourceKind` + `EVAL_OUTPUT_FORMAT_DOC`（**数据题格式逐字不变**）；引用解析（占位/中文过滤）；`promptVersionOf` |
| `fusion/revocation.py` | 改 | 泄露标识可按原件给出（合同用金标定位串） |
| `fusion/v15_record.py` | 改 | +6 个可追溯字段 |
| `fusion/v15_commands.py` | 改 | `roster` 同时出 `approved-roster.csv`；新增 `approved-roster` / `mode-results` 命令 |
| `scripts/eval/run_fusion_v15.py` | 改 | 新增两个子命令 + `--sample-set` / `--approved-rules` |
| `app/tests/unit/test_v15_int03_generation.py` | 改 | +18 例（**不新增文件**） |
| `app/tests/unit/test_v15_int03_roster.py` | 改 | +17 例（**不新增文件**） |
| `app/tests/integration/test_v15_int03_fusion.py` | 改 | +4 例（真实 PG，**不新增文件** ⇒ CI 分片不变**） |

## 4. 契约变更（对外）

| 契约 | 变化 | 兼容 |
|---|---|---|
| `run_fusion_v15 generate` | 新增 `--sample-set`（默认 `v15` = **旧行为不变**）、`--approved-rules` | ✅ 向后兼容 |
| `run_fusion_v15` | 新增子命令 `approved-roster` / `mode-results` | ✅ 纯新增 |
| `FusionSample` | 新增 `sql` 可空 / `denyModes` / `domain` / `snapshotRef` / `sourceKind` | ✅ 全部有默认值 |
| `AnswerRequest` | 新增 `sourceKind`（默认 `data`） | ✅ 默认值 ⇒ 数据题 prompt 逐字不变 |
| `V15MainRecord` | 新增 6 个可追溯字段（全部有默认值） | ✅ 旧序列化仍可解析 |
| `parseCitations` | 占位与含中文 token 不算引用 | ⚠️ **行为变化**（修正假红）；非法 ASCII 引用仍被解析 |
| `METRIC_LABELS` | +8 个条款域指标 | ✅ 纯增 |

## 5. 安全纪律

- 只连回环 `qa_metadata_test*` 库；`APP_ENV=production` 直接拒绝（`resolveDbUrl`）；
- 业务查询**只读 SELECT**（`business_db_pool` 守卫 + 库侧只读）；
- 受控数据名单闸 **fail-closed**（模型不在名单内 ⇒ 抛错，不调用）；
- 替身**只替换向量召回**；目录闸 / 密级闸 / 生效期 / 证据装配 **全是生产码**；
- 合同原件密级固定 **L1**（最低档）⇒ 替身绕过 Milvus 侧密级过滤也不产生越权面；
- 撤权用**生产落点** `document_catalog.ai_context_enabled = false`；
- 增强开关**只写进程环境**并在 `finally` 复原；
- **不提交**密钥 / 连接串 / 受限正文（归档只留引用号与定位串）。

## 6. 明确不做的事

| 不做 | 理由 |
|---|---|
| 不代签任何一题 | 业务批准是外部事实 |
| 不裁定 12 项口径争议 | 只登记责任人与关闭条件 |
| 不改 A04 题库 | 题库是签核对象，改它 ⇒ 批次身份失效 |
| 不改生产 prompt / 引用契约 | 跨包缺陷只交复现与契约测试 |
| 不补造题目凑 160 条 | 审批不足不补造（任务书 T08） |
| 不把预跑当正式得分 | `official=false`；分母为空 ⇒ 写 `unknown`，不写 0 |
