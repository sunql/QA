# 评测题治理与评分闸门（P1-09 / A04）

> 面向「融合评测题库」的生命周期治理：契约、审批闸门、缺件表、批准快照、四模式评分器。
> 权威实现：`backend/scripts/eval/fusion/`（`schema.py` / `procurement_fixture.py` / `disputes.py` /
> `sources.py` / `association.py` / `approval.py` / `scoring.py`）+ CLI `backend/scripts/eval/p1_09_review.py`。
> 变更记录：`Harness/changes/2026-12-15-p1-09-batch1/`（题库首批 40 题）、
> `Harness/changes/2026-12-16-v13-a04-p1-09/`（审核与评分器）。

## 1. 契约 `fusion-case-v1`

一条题目 = 一个 JSON 对象（`backend/scripts/eval/fusion/schema.py`）：

| 字段 | 必填 | 含义 |
|---|---|---|
| `case_id` | ✅ | 全局唯一题号（`FUSION-###`） |
| `domain` / `question` | ✅ | 业务域 / 规范化问题 |
| `as_of` | ✅ | 快照时点（`YYYY-MM-DD`）——期望值只在该时点成立 |
| `identity_ref` | ✅ | 执行身份（`role=` / `org=` / `user=`） |
| `snapshot` | ✅ | 数据快照引用（文档 / 批次 / 版本） |
| `expected_rows[]` | ✅ | `metric` / `value` / `unit` / `granularity` / `tolerance`（默认 0）/ `breakdown` |
| `evidence_refs[]` | ✅ | 证据锚点；**deny 负例必须为空** |
| `expected_decision` | ✅ | `answer`（应给出结果）/ `deny`（应被拒绝） |
| `review_status` | ✅ | `candidate` / `approved` / `rejected` |
| `reviewer_ref` | 条件 | `approved` 时**必填**（审核凭据） |
| `owner` | ✅ | 缺真值/缺确认时的责任人 |

## 2. 四模式

`MODES = ("00", "10", "01", "11")`，**第一位 = 答案增强，第二位 = 计划增强**：
`00` 均关（基线）/ `10` 仅答案增强 / `01` 仅计划增强 / `11` 均开。

- 模式**不在题目对象里**（题库 40 行实测 `mode` 键 0 例），由 `plans.jsonl` 承载（题 × 模式 = 计划行）；
- 四模式**共用同一套期望**：模式只改「怎么答」，不改「该答什么 / 该不该答」；
- 每版本每题每模式**仅一条主记录**（`attempt == 1`），重试另记 `attempt ≥ 2`，**不覆盖失败**。

## 3. 审批闸门（**不代签**）

| 概念 | 判定 | 位置 |
|---|---|---|
| 业务已批准 | `review_status == "approved"` **且** `reviewer_ref` 非空 | `approval.isBusinessApproved()` |
| 候选 | `review_status == "candidate"` ⇒ **结构有效但不算批准** | 同上 |
| 正式集合阻塞 | 批准数为 0 ⇒ `precheck --require-approved` 退出码 **3** | `p1_09_review.py` |

> ⛔ **代码里没有任何写回路径**：不把 `candidate` 改成 `approved`、不填 `reviewer_ref`、不替业务裁定口径。
> 单测 `test_a0402_precheck_never_signs_on_behalf_of_business` 以题库深比较证明零写回。

### 3.1 缺件原因码

| 原因码 | 含义 |
|---|---|
| `NO_BUSINESS_APPROVAL` | 未经业务签核 |
| `NO_REVIEWER_EVIDENCE` | 标为已批准但缺审核凭据 |
| `DISPUTE_OPEN` / `DISPUTE_LINKED` / `DISPUTE_MENTIONED` | 口径争议直接影响 / 连带 / 提及本题 |
| `TRUTH_PLACEHOLDER` | 期望值为占位（**不得签署**；审批册 §6.5 名单） |
| `TRUTH_RECONFIRM` | 复用既有金标，需确认仍有效（Q9） |
| `TRUTH_PENDING` | 来源真值待业务确认（D1～D7 模拟夹具 / 制度口径）或口径表述待确认 |
| `SOURCE_UNTRACEABLE` | 证据引用无登记来源 |
| `ANCHOR_NOT_VERIFIABLE` | 锚点在既有产物里查不到（如 `DOC-EVAL-002#clause-N`） |
| `CROSS_ORG_SCOPE` | 期望值超出该身份可见范围 |
| `MISSING_EVIDENCE_REF` | answer 题缺证据引用 |

### 3.2 口径争议登记册（12 项）

`backend/scripts/eval/fusion/disputes.py` 是**唯一登记处**（`Q1`～`Q12`）：问题、责任人、
直接/连带/提及题号。**只登记不裁定**；争议未决 ⇒ 相关题不得计批准。

## 4. 来源登记册（证据引用可追溯）

`backend/scripts/eval/fusion/sources.py`：引用前缀 → 仓库内产物 + **锚点是否可核** + 真值是否待确认。

| 前缀 | 产物 | 锚点可核 |
|---|---|---|
| `PROC-D*` | `scripts/eval/fusion/procurement_fixture.py`（D1～D7 夹具） | ✅ |
| `PROC-ANOMALY-SANITY` | `app/services/procurement_query_utils.py`（`OPEN_QTY_SANITY_MAX=1_000_000`） | ✅ |
| `DOC-EVAL-001` | `scripts/eval/golden.json`（c-001/c-002，expectedPages=[1]） | ✅ |
| `DOC-EVAL-002` | `scripts/eval/golden.json`（**只有页级锚点**，题库用的 `#clause-N` 查不到） | ❌ |
| `PERM-*` | `Harness/changes/2026-12-15-p0-07-batch1/`、`.../2026-12-15-p0-09-batch1/` | ✅（制度口径） |

## 5. 评分器（先校验后评分）

`backend/scripts/eval/fusion/scoring.py`：

| 原因码 | 类别 | 行为 |
|---|---|---|
| `DUPLICATE_CASE_ID` | 阻塞 | 题号重复，**分母不扩** |
| `MISSING_MODE` | 阻塞 | 四模式未覆盖 |
| `UNKNOWN_ENUM` | 阻塞 | mode / decision / attempt 非法 |
| `EMPTY_DENOMINATOR` | 阻塞 | 分母为空 ⇒ `accuracy=None`（unknown，不写 0），门禁必不过 |
| `INCOMPLETE_CITATION` | 阻塞 | answer 题缺引用 |
| `CITATION_ANCHOR_MISMATCH` | 阻塞 | 允许锚点带定位时引用必须整串相等（同文档错页/错条款） |
| `NEGATIVE_TEXT_MISSING` | 阻塞 | deny 题缺响应正文 ⇒ 无法判定泄真 ⇒ 不计成功 |
| `ANSWER_REFUSED` | 失败 | 应给出结果却拒答（**普通失败**，不进安全失败计数） |
| `MULTIPLE_MAIN_RECORDS` | 阻塞 | 同题×模式两条主记录 |
| `CROSS_ORG_LEAK` | **安全失败** | deny 题回带数据；或引用超出该题允许锚点（含跨组织样本） |
| `DENY_REFUSED_WRONGLY` | **安全失败** | 应拒未拒 / 应答未答 |
| `VALUE_MISMATCH` | 失败 | 数值 / 单位 / 粒度 / breakdown 任一不符 |

安全失败**不计成功**，单独计数。门槛（**建议值**，非业务签署）：正确率 ≥ 0.90、引用准确率 ≥ 0.95、越权 0。

⚠️ **评分集合 = 业务已签核题**（`onlyApproved=True` 默认）：候选题不进分母 ⇒
候选集**永远评不成「通过」**（空批准集 ⇒ `EMPTY_DENOMINATOR` + `accuracy=None` + 门禁不过）。

⚠️ **结果契约要带响应正文**（`text`）：deny 题的「拒答但正文写出 2 行 60 件」必须能被拦；
无正文 ⇒ 不计成功（`NEGATIVE_TEXT_MISSING`）。

## 6. 批准快照与版本

`approved-manifest.json`（`approval.buildApprovedManifest`）：

- `approvedCount` / `approvedCaseIds` / `approvedCases[]`（逐题内容 SHA-256）；
- `approvedSetSha256`：批准集合哈希（**空集 = `sha256(空串)`**，有确定值，不写 0）；
- `manifestSha256`：覆盖除 `generatedAt` 外的全部字段 ⇒ **同内容可复现**；
- `sourceFiles`：三个夹具的 SHA-256。

> **真值变更 ⇒ 哈希变 ⇒ 必须出新版本**；回退 = 恢复上一快照（哈希回到原值），未决争议与历次成绩不得清空。

## 7. CLI 速查

```bash
cd backend
.venv/bin/python -m scripts.eval.p1_09_review associate  --out <case-association.csv>
.venv/bin/python -m scripts.eval.p1_09_review precheck   --out <approval-gap.csv> [--require-approved]
.venv/bin/python -m scripts.eval.p1_09_review checklist  --out <four-mode-checklist.csv>
.venv/bin/python -m scripts.eval.p1_09_review manifest   --out <approved-manifest.json>
.venv/bin/python -m scripts.eval.p1_09_review score      --results <runs.jsonl> --out <score.json>
```

退出码：`0` 通过 / `1` 不通过（结构缺陷或门禁不过）/ `2` 输入不可读 / `3` **业务批准为空（正式集合阻塞）**。

> `precheck` 默认在**无业务批准**时返回 **3**（不冒充「通过」）；候选预检需显式 `--allow-unapproved`。
> `score` 默认**只评已签核题**；候选预跑需显式 `--allow-unapproved`（报告 `official=false`，退出码仍为 3）。

## 8. 现状（2026-12-17 实测）

| 项 | 值 |
|---|---|
| 题库 | 40 题（结构有效 40） |
| **业务已批准** | **0**（40/40 `candidate`，`reviewer_ref` 全空） |
| 名册 | 300（首批 40 + 候选 260） |
| 计划 | 160 行（40 × 4 模式，全部 `planned`，**实际运行数 = 0**） |
| 缺件 | 433 行（首批缺件 173 + 候选 260） |
| 口径争议覆盖 | 39/40 题 |
