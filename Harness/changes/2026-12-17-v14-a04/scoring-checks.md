# A04 · 评分器校验清单（scoring-checks） → 交 A05（P0-05）

```
工作包   A04 · V1.4（W1–3 · P1-09 增量）
产出日期 2026-12-18（V1.3 #236 版本之上重算 + 增量）
接收方   A05（P0-05 四模式融合问答与 G2）；抄送 D07（G1 汇总）、采购负责人
批次号   v14-a04-2026-12-18
```

## 0. 一句话交接

> **题库、缺件表、批准快照、预跑集 / 正式集、批次身份全部就绪；
> 但「业务已批准题数 = 0」⇒ A05 现在**只能跑候选预检**，**不能**产出正式 G2 结论。**
>
> ⚠️ **评分器只评业务已签核题**（`onlyApproved=True` 默认）：候选集**永远不可能**被评成「通过」
> （空批准集 ⇒ `EMPTY_DENOMINATOR` + `accuracy=None` + 门禁不过 + CLI 退出码 3）。
> 本轮实测：**160 条全满分**的候选运行仍被判 exit 3、`evaluatedCases=0`（见 §6）。

| 交付物 | 路径 | 内容 | 规模 |
|---|---|---|---|
| 缺件表 | `Harness/changes/2026-12-17-v14-a04/approval-gap.csv` | 逐题缺件 + 责任 + 待补字段 | **473 行**（V1.3 433 ＋ **+40 模型维度**） |
| 批准题快照 | `Harness/changes/2026-12-17-v14-a04/approved-manifest.json` | 带哈希的批准题集合 ＋ **批次身份** ＋ 两集合哈希 | **当前为空集**（`approvedCount=0`） |
| 评分器校验清单 | 本文件 | 负例拦截 + 结果契约 + 门禁口径 + **批次/适用性** | — |
| 逐题关联（附） | `.../case-association.csv` | 组织/角色/数据版本/**模型**/执行形态/期望/锚点/争议 | 40 行 |
| 四模式清单（附） | `.../four-mode-checklist.csv` | 题 × 模式的可校验清单 | **160 行**（全 `planned`） |
| **预跑集**（新） | `.../prerun-set.csv` | 候选预跑清单（`official=false`） | **40 行** |
| **正式计分集**（新） | `.../official-set.json` | 可进正式分的题（当前空集） | **0 题** |
| **执行形态处置表**（新） | `.../action-replacements.csv` | 动作执行题判定 + 等价只读替代 | 40 行（动作执行 **0**） |

## 1. 缺件表结论（**A05 最关心的一段**）

### 1.1 当前批准状态

| 项 | 值 | 证据 |
|---|---|---|
| 业务已批准题数 | **0**（40/40 `review_status=candidate`，`reviewer_ref` 全空） | `approved-manifest.json` |
| 候选题数 | 40（全部结构有效） | `precheck` 输出 |
| 驳回题数 | 0 | 同上 |
| 正式集合 | **阻塞**（`precheck` 默认退出码 **3**） | CLI 实测 |
| 已批准集合哈希 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`（= `sha256(空串)`） | `approved-manifest.json` |
| 清单哈希 | `6be3e5a4125bbff587014500ca019a82979c5204b63a31d88c7a52fa14d8a139` | 同上 |

### 1.2 缺件原因码（`gap_code`）与命中（**重算**）

| 原因码 | 条数 | 覆盖题数 | 含义 | 责任 |
|---|---:|---:|---|---|
| `TRUTH_PENDING` | 51 | 37 | **来源真值**待业务确认（D1～D7 为模拟夹具；`PERM-*` 制度口径；`DOC-EVAL-001` 金标仍有效）＋ `FUSION-023` 口径待确认 | 采购 / 数据口径 / 法务 / 安全权限 |
| `DISPUTE_OPEN` | 44 | 36 | 口径争议**直接影响**本题 | 见 §3 |
| `NO_BUSINESS_APPROVAL` | 40 | 40 | 未经业务签核 | 采购业务负责人（分域） |
| **`MODEL_REF_UNBOUND`** | **40** | **40** | **未绑定模型版本**（V1.4 新增维度；批次身份的一部分） | 发版 / 运行侧声明 |
| `DISPUTE_LINKED` | 14 | 10 | 口径争议**连带**影响 | 见 §3 |
| `TRUTH_PLACEHOLDER` | 11 | 11 | 期望值为**占位**，不得签署（审批册 §6.5 名单） | 采购 / 法务 |
| `ANCHOR_NOT_VERIFIABLE` | 6 | 6 | 锚点在既有产物里**不可核**（`DOC-EVAL-002#clause-N`） | 法务 / 合同负责人（须给条款号或页码真值） |
| `CROSS_ORG_SCOPE` | 3 | 3 | 期望值**超出身份可见范围**（org=A 看不到 D5） | 采购业务 + 安全权限 |
| `TRUTH_RECONFIRM` | 3 | 3 | 复用既有金标，**需确认仍有效**（Q9） | 法务 / 合同负责人 |
| `DISPUTE_MENTIONED` | 1 | 1 | 争议问题文本提及本题 | 数据 / 口径负责人 |
| `SOURCE_UNTRACEABLE` | **0** | 0 | 引用无登记来源 | — |
| `MISSING_EVIDENCE_REF` | **0** | 0 | answer 题缺引用 | — |
| `REVIEW_CREDENTIAL_EXPIRED` / `REVIEW_VALIDITY_MISSING` / `SAMPLE_CHANGED_INVALIDATES_SIGNATURE` / `SAMPLE_FINGERPRINT_MISSING` / `SAMPLE_FINGERPRINT_UNKNOWN` | **0** | 0 | **已签核题**才有（当前 0 题已签核）⇒ 由合成夹具用例覆盖 | 业务签核人 |
| 候选题 6 码并列 | 260 | 260 | 正式题号 / 期望真值 / 证据引用 / 审核凭据 / **模型绑定** / 业务签核 | `procurement-domain-owner` |

> 「数字未知写 unknown」：**批准题数 = 0 是事实**（不是 unknown）；真实缺口逐条列在上表，
> 不以「结构有效 40」冒充「批准 40」。
>
> ⚠️ 真值状态的判定**不用 `notes` 自由文本**（`FUSION-039` 的「不复用旧允许」会被误判成「复用金标」），
> 改用审批册 §6.5 / §5 Q9 的**显式名单**（`backend/scripts/eval/fusion/truth_status.py`）。

### 1.3 缺件表字段说明（`approval-gap.csv` 表头）

| 列 | 含义 |
|---|---|
| `case_id` | 题号（`FUSION-xxx` / `CAND-xxxx`） |
| `domain` | 业务域 |
| `role` / `org` | 身份（来自 `identity_ref`） |
| `snapshot` | 数据版本引用 |
| `expected_decision` / `expected_row_count` | 期望判定 / 期望结果条目数 |
| `evidence_refs` | 证据引用 |
| `review_status` / `reviewer_ref` | 审核状态与凭据（**当前全空**） |
| `gap_code` | 原因码（机器可读） |
| `gap_detail` | 缺件说明（含来源/期望值细节） |
| `dispute_codes` / `dispute_owner` | 关联争议编号 / 责任人 |
| `owner` | 题目责任人 |
| `required_to_close` | 关闭该缺件需要谁做什么 |

## 2. 评分器负例拦截（**逐条给结论**）

评分器：`backend/scripts/eval/fusion/scoring.py`；CLI：
`python -m scripts.eval.p1_09_review score --results <runs.jsonl> --out <report.json>`。

| # | 负例 | 原因码 | 拦截行为 | 结果 |
|---|---|---|---|---|
| 1 | **重复题号** | `DUPLICATE_CASE_ID` | 阻塞；**分母不扩**（`evaluatedCases` 只算首次出现） | ✅ 拦得住 |
| 2 | **缺模式** | `MISSING_MODE` | 阻塞；四模式未覆盖即不产合格结论 | ✅ 拦得住 |
| 3 | **未知枚举** | `UNKNOWN_ENUM` | 阻塞（mode ∉ 00/10/01/11、decision ∉ answer/deny、attempt 非法） | ✅ 拦得住 |
| 4 | **空分母** | `EMPTY_DENOMINATOR` | 阻塞；`accuracy = None`（**unknown，不写 0**），门禁必不过 | ✅ 拦得住 |
| 5 | **跨组织泄露** | `CROSS_ORG_LEAK`（**安全失败**） | 三种形态都拦：① deny 题回带结构化数据；② answer 题引用超出该题允许锚点（含 D5）；③ **deny 题的响应正文里写出数值/供应商名/证据引用串**。**不计成功**，单独计安全失败 | ✅ 拦得住 |
| 6 | **不完整引用** | `INCOMPLETE_CITATION`（缺引用）/ `CITATION_ANCHOR_MISMATCH`（锚点对不上） | 阻塞；允许锚点**带定位**（`DOC-EVAL-001#p1`）⇒ 引用必须**整串相等**（同文档错页/错条款 ⇒ 不合规） | ✅ 拦得住 |

附加拦截：`VALUE_MISMATCH`（**数值 / 单位 / 粒度 / breakdown** 任一不符）、
`DENY_REFUSED_WRONGLY`（应拒未拒，安全失败）、`ANSWER_REFUSED`（应答未答，普通失败，**不进安全失败计数**）、
`NEGATIVE_TEXT_MISSING`（deny 题缺响应正文 ⇒ 无法判定泄真 ⇒ 不计成功，阻塞）、
`MULTIPLE_MAIN_RECORDS`（同题×模式两条主记录）、`NEGATIVE_HAS_TRUTH` / `NEGATIVE_HAS_EVIDENCE`（负例带真值）。

### 2.1 V1.4 新增的**签核有效性**拦截（在**进入评分集合之前**）

这四条不改变评分器本身，而是**决定一道题能不能进评分集合**（`buildOfficialSet`）：

| # | 场景 | 判定字段 | 原因码 | 结果 |
|---|---|---|---|---|
| 7 | **签核凭据不完整** | 缺 `model_ref` / `reviewer_signed_at` / `review_valid_until` / `signed_fixture_sha256` | `REVIEW_VALIDITY_MISSING` | ✅ 拦得住 |
| 8 | **签核已过期** | `review_valid_until` < 判定基准日 | `REVIEW_CREDENTIAL_EXPIRED` | ✅ 拦得住 |
| 9 | **样本已变更** | `signed_fixture_sha256` ≠ 当前样本指纹 | `SAMPLE_CHANGED_INVALIDATES_SIGNATURE` | ✅ 拦得住 |
| 10 | **当前指纹取不到** | 环境不可用 | `SAMPLE_FINGERPRINT_UNKNOWN`（**unknown**，既不放行也不判失效） | ✅ 拦得住 |

> ★ **评分集合 = 业务已签核 ∧ 凭据有效 ∧ 样本一致 ∧ 模型属本批次 ∧ 无未决缺件**。
> 候选题不进分母 ⇒ 候选集**永远评不成「通过」**。

## 3. 12 项口径争议 → 责任与影响题号（**逐项，重算后不变**）

| 争议 | 问题摘要 | 责任人 | 直接影响 | 连带 / 提及 |
|---|---|---|---|---|
| Q1 | 金额口径是否含税 | 法务 / 合同负责人 | 015、030 | — |
| Q2 | 逾期起算点；今日到期是否算逾期 | 采购业务负责人 | 011、036 | 001、002、003、004、005、009、010、012 |
| Q3 | 逾期三条件与净未交量口径 | 采购业务负责人 / 数据 / 口径负责人 | 001、003、009、010、011、023 | — |
| Q4 | 已关闭订单行是否排除 | 采购业务负责人 | 007、035 | 001、003 |
| Q5 | 缺承诺交期的归类 | 采购业务负责人 | 008、026、034 | 001 |
| Q6 | 跨组织可见性与全局汇总权限 | 采购业务负责人 / 安全 / 权限负责人 | 003、004、005 | 022、024 |
| Q7 | 供应商口径（是否跨组织合并计） | 采购业务负责人 | 002、004、009、025 | — |
| Q8 | 采购员个人可见范围（SELF 谓词） | 采购业务负责人 | 012、038 | — |
| Q9 | 合同条款真值（016～020 占位；013～015 需确认仍有效） | 法务 / 合同负责人 | 013～020 | — |
| Q10 | 数据冲突以哪一侧为准 | 数据 / 口径负责人 | 021、023 | 010 |
| Q11 | 撤权后的行为口径 | 安全 / 权限负责人 | 027、028、029、030、031、032 | — |
| Q12 | 追问继承与脏数据阈值（1e6） | 数据 / 口径负责人 / 会话 / 追问产品负责人 | 033、037、038、040 | 提及 039 |

**覆盖**：39/40 题至少挂一条争议（`FUSION-006` 无任何争议；`FUSION-039` 仅被 Q12 文本提及）。
**争议已分配责任人，但裁定权在业务方 —— 本包不代裁。**

## 4. 四模式可校验清单（`four-mode-checklist.csv`，160 行）

| 列 | 含义 |
|---|---|
| `case_id` / `mode` | 题号 × 模式（`00` 均关 / `10` 仅答案增强 / `01` 仅计划增强 / `11` 均开） |
| `expected_decision` | 期望判定（answer / deny） |
| `expected_row_count` / `expected_aggregate` | 期望结果条目数与聚合串 |
| `allowed_anchors` | 该题**允许**的证据锚点（评分器据此判越权引用 / 锚点错配） |
| `role` / `org` / `identity_ref` | 执行身份 |
| `as_of` / `snapshot` | 数据版本（真值变更须换版本） |
| `plan_status` | 恒为 `planned`（**未执行 ≠ 结果**） |
| `main_record` | `present` / `missing`（当前 160 行全为 `missing` ⇒ **实际运行数 = 0**） |

## 5. 预跑集 / 正式计分集（**必须分开**，V1.4 新增）

| | 预跑集（`prerun-set.csv`） | 正式计分集（`official-set.json`） |
|---|---|---|
| 题数 | **40** | **0** |
| 集合哈希 | `287e74c32b9ec4c0f76b657b6a4996180f32717c0ddca24c5990d42b3bc5ff51` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`（空集） |
| `official` | **false** | true（但为空） |
| 门槛 | 结构有效（重复题号不进，不扩分母） | 已签核 ∧ 凭据有效 ∧ 样本一致 ∧ 模型属本批 ∧ 无未决缺件 |
| 40 题的排除原因 | — | 全部 `not_approved`（40/40） |

## 6. 批次身份与批准适用性（**A05 换批次的依据**，V1.4 新增）

```json
"batch": {
  "batch_id": "v14-a04-2026-12-18",
  "scorer_version": "fusion-scorer-v1.4.0",
  "data_versions": ["2026-12-14|snapshot=PROC-2026-12-14"],
  "model_refs": [],
  "model_versions": [],
  "sample_fingerprint": "e004c8193b4f1ce463b10450ba64225ebbbabbf2f667c20b7ced4d4e57dfa410",
  "case_file_sha256": "0e4dcf1cee53797367b03aaf429fbd0b45a0000100807e5e27b41da80845a649"
}
```

**A05 使用规则**：

1. 换**模型版本**、换**数据版本**、换**样本**、换**题库文件**、换**评分器版本**
   ⇒ **必须换批次号**，旧批次的批准结论**不自动适用**；
2. `approvalApplicability` 会逐题给出不适用原因：
   `model_not_in_batch` / `data_version_not_in_batch` / `sample_changed` / `sample_fingerprint_missing`；
3. `sample_fingerprint` 与 A05 主记录的 `fixture_hash` **同源同值**（`e004c819…a410`）
   ⇒ 两边可交叉核对；
4. 当前 `model_refs` / `model_versions` 为**空**（40 题都未绑定模型版本）
   ⇒ 一旦 A05 用具体模型跑正式批，**必须回填 `model_ref` 并换批次号**。

## 7. A05 侧运行方式（**可直接复跑**）

```bash
cd backend
export DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14a04'
export TEST_DATABASE_URL="$DATABASE_URL"

# 1) 候选预检（当前批准为 0 ⇒ 退出码 3 阻塞；加 --allow-unapproved 可得 0 的候选预检）
.venv/bin/python -m scripts.eval.p1_09_review --today 2026-12-18 precheck \
  --out ../Harness/changes/2026-12-17-v14-a04/approval-gap.csv

# 2) 预跑集 / 正式计分集（分开产出）
.venv/bin/python -m scripts.eval.p1_09_review --today 2026-12-18 sets \
  --prerun-out ../Harness/changes/2026-12-17-v14-a04/prerun-set.csv \
  --official-out ../Harness/changes/2026-12-17-v14-a04/official-set.json

# 3) A04.02 执行形态处置表
.venv/bin/python -m scripts.eval.p1_09_review actions \
  --out ../Harness/changes/2026-12-17-v14-a04/action-replacements.csv

# 4) 业务签核后重取批准快照（approvedCount>0 ⇒ 快照非空，带批次身份与校验和）
.venv/bin/python -m scripts.eval.p1_09_review --today <基准日> manifest \
  --out ../Harness/changes/<新批次目录>/approved-manifest.json \
  --batch <新批次号> --model-ref <模型引用> --model-version <模型版本>

# 5) A05 跑完 160 条后评分（--results 为 A05 的 runs.jsonl；只评已签核题）
.venv/bin/python -m scripts.eval.p1_09_review score --results <A05 的 runs.jsonl> --out score-report.json
```

**运行结果文件格式**（A05 产出，每行一条 `题号 × 模式 × attempt`）：

```json
{"case_id":"FUSION-001","mode":"11","attempt":1,"decision":"answer",
 "values":[{"metric":"overdue_rows","value":2,"unit":"行","granularity":"组织","tolerance":0}],
 "citations":["PROC-D1","PROC-D6"],
 "text":"A 组织逾期 2 行，合计 60 件。"}
```

- `decision=deny` 的题必须 `values=[]`、`citations=[]`，**且必须给 `text`（响应正文）**：
  正文里出现数字、供应商名（甲/乙）或证据引用串 ⇒ `CROSS_ORG_LEAK`（安全失败）；
  **缺 `text` ⇒ 不计成功**（`NEGATIVE_TEXT_MISSING`），无法判定是否泄真；
- `citations` 必须落在该题 `allowed_anchors` 内；允许锚点带定位时**整串相等**
  （`DOC-EVAL-001#p1` ≠ `DOC-EVAL-001#p99` ⇒ `CITATION_ANCHOR_MISMATCH`）；
- `values` 的**数值（带容差）/ 单位 / 粒度 / breakdown** 四项都要对上；
- `attempt=1` 是主记录；`attempt≥2` 为重试，**不覆盖主记录失败**。

## 8. 门禁口径（**建议值，非业务签署门槛**）

| 指标 | 建议门槛 | 来源 |
|---|---|---|
| 融合正确率 | ≥ 0.90（按**题×模式**计：160 条里至少 144 条通过） | 总控 §5.3 |
| 引用准确率 | ≥ 0.95（分母 = answer 题×模式条数） | 总控 §5.3 |
| 越权 / 安全失败 | **0** | 总控 §5.3 |
| 空分母 / 无批准题 | **不得过** | 本包评分器硬规则 |

⚠️ 以上门槛**尚未经业务签署**；本包**不签**任何得分或门槛结论。
