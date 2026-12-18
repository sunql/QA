# A04 · V1.4 设计（题库缺件与批准快照）

## 1. 边界与口径（先钉死，再写码）

| 口径 | 结论 | 依据 |
|---|---|---|
| 业务批准 | **0 是既定事实** ⇒ 产物是「缺件表 + 空批准快照 + 预检」 | 任务书 + 总控 §4 |
| 代签 | **禁止**。`review_status` / `reviewer_ref` / `signed_fixture_sha256` **只读** | 任务书 §1 |
| 题库 | **不重建 300 题名册**；`cases.jsonl` / `roster.jsonl` / `plans.jsonl` **不改动** | 任务书「已知基础」 |
| 模块 | **复用** #236 的审批 / 真值 / 争议 / 来源 / 范围 / 评分模块，只做**增量** | 任务书「已知基础」 |
| 采购范围 | 仅**查询 / 解释 / 原文追溯**；不建设询价、催货、外发、ERP 写回、采购流程审批 | 总控 §1 |
| 数字 | 未知写 `unknown`，**不写 0**；批准数为 0 是**事实**不是 unknown | 仓内既有口径 |

## 2. 模块地图（新增 5 个 + 改 5 个）

```
backend/scripts/eval/
├── fusion/
│   ├── hashing.py        ★新  canonicalJson / fileSha256 / sha256Text
│   ├── models.py         ★新  模型登记册（EvalModel / declareModel / 绑定状态）
│   ├── signing.py        ★新  凭据有效期 + 样本指纹绑定（credentialStatus / sampleBindingStatus）
│   ├── action_scope.py   ★新  动作执行题判定 + 等价只读替代（classifyCase / replacementRecord）
│   ├── sets.py           ★新  预跑集 / 正式计分集（buildPrerunSet / buildOfficialSet）
│   ├── approval.py       △改  新增 7 个缺件码 + 签名化缺件判定
│   ├── association.py    △改  关联行新增模型维度 / 执行形态 / 签核凭据列
│   ├── manifest.py       △改  快照新增 batch / scorerVersion / 两集合哈希 / 批准适用性
│   └── scoring.py        △改  新增 SCORER_VERSION（批次身份的一部分）
└── p1_09_review.py       △改  新增子命令 actions / sets；新增全局 --today / --sample-fingerprint
```

### 2.1 为什么抽 `hashing.py`

`manifest.py`（快照）要用 `sets.py`（集合）的结果，`sets.py` 又要用 `manifest.py` 的
`canonicalJson` ⇒ 直接互相 import 会**循环导入**。
⇒ 把哈希原语抽到无依赖的 `hashing.py`，两个模块都单向依赖它。

### 2.2 数据流

```
cases.jsonl ──loadCasesFile──▶ [validateCases] ──▶ 结构缺陷（阻塞）
       │
       ├─▶ associationRows(+today,+fingerprint) ──▶ case-association.csv（逐题关联）
       ├─▶ evaluateCaseGaps(+today,+fingerprint) ─▶ approval-gap.csv（缺件表）
       ├─▶ buildPrerunSet  ──▶ prerun-set.csv（official=false）
       ├─▶ buildOfficialSet ─▶ official-set.json（当前空集）
       ├─▶ actionReplacementRows ─▶ action-replacements.csv（执行形态 + 只读替代）
       └─▶ buildApprovedManifest(batch=…) ─▶ approved-manifest.json（批次身份 + 校验和）
```

## 3. A04.01 —— 逐题关联（来源 / 日期 / **模型** / 角色 / 真值 / 版本 / 审批凭据）

V1.3 的关联行已覆盖来源、日期、角色、真值、数据版本、审批凭据；**唯独没有模型维度**。
V1.4 补三列 + 一个登记册：

| 列 | 取值 | 说明 |
|---|---|---|
| `model_ref` | 题目绑定的模型引用 | 空 ⇒ 未绑定 |
| `model_binding` | `bound` / `unbound` | `unbound` 是 **unknown**，不是「没有这个模型」 |
| `execution_kind` | `read_only` / `state_setup` / `action_execution` | 见 §5 |

**模型登记册为什么默认空**：生产可用模型在 `llm_model_config` 表 +
`system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`
（`app/services/model_gateway/sensitivity.py`）。本包**离线、不连库** ⇒
**不猜生产模型名**：登记册默认为空，需要时由调用方 `declareModel()` **显式声明**，
且该函数**返回新元组**（不改原对象，遵守仓内不可变约定）。

**本轮实测**：40 题 `model_ref` **全部为空** ⇒ 全部 `unbound` ⇒ 缺件表逐题登记
`MODEL_REF_UNBOUND`（40 条）。这是**事实登记**，不是编造。

## 4. A04.02 —— 动作执行题 → 等价只读替代

### 4.1 三类执行形态

| `execution_kind` | 判据 | 处理 |
|---|---|---|
| `read_only` | 题面即只读查询 / 解释 / 原文追溯 | 直接评 |
| `state_setup` | 题面只读，但**场景状态**需外部置备（撤销授权、禁用金额列、策略收窄） | 给出**只读等价措辞**（明确「以已置备的只读快照为准」） |
| `action_execution` | 题面要求被测主体**执行写动作** | **必须**替换为等价只读题；保留原 ID 映射 + 差异；**重新送审** |

### 4.2 动作标记只收「动词 + 对象」短语（**防误判**）

裸名词会误判合同条款类只读题。**实测反例**（已由反向用例钉死）：

| 题 | 题面 | 裸名词标记「付款」 | 短语标记 |
|---|---|---|---|
| `FUSION-014` | 采购合同约定的**预付款**比例是多少？ | ❌ 误判为动作执行 | ✅ 只读（合同条款查询） |
| `FUSION-018` | 采购合同的**付款**节点按什么顺序执行？ | ❌ 误判为动作执行 | ✅ 只读（合同条款查询） |

⇒ `ACTION_EXECUTION_MARKERS` 只收「发起付款 / 付款申请 / 提交审批 / 发起询价 / 催货 / 回写 …」等短语。

### 4.3 替代题的四要素

1. **原 ID 映射**：`replaces_case_id` = 原题号；替题号 = `FUSION-xxx-RO`（**候选替题号**，不是正式题号）；
2. **差异**：`diff_summary`（`difflib` 变更片段，原文 → 只读等价文）；
3. **重新送审**：`review_status = candidate`、`reviewer_ref = ""` ⇒ **不继承**原题签核、**不代签**；
4. **只读措辞**：固定前缀 `【只读等价题】` + 「不执行任何写动作（不审批、不催货、不外发、不写回 ERP）」。

### 4.4 本轮实测

| 执行形态 | 题数 | 题号 |
|---|---:|---|
| `read_only` | 34 | 其余 |
| `state_setup` | 6 | `FUSION-027`、`028`、`029`、`030`、`031`、`039` |
| `action_execution` | **0** | —（当前 V1.4 范围内无动作执行题 ⇒ 替代表 0 行，**不虚构替代题**） |

⇒ **机制就位 + 当前 0 实例**：合成动作题有独立用例覆盖（`test_a0402_action_case_gets_read_only_equivalent_with_mapping`）。

## 5. A04.03 —— 凭据有效期 / 样本变更 / 预跑集与正式集

### 5.1 两个失效场景

| 场景 | 判定字段 | 缺件码 |
|---|---|---|
| 签核过期 | `review_valid_until` < 判定基准日 | `REVIEW_CREDENTIAL_EXPIRED` |
| 签核凭据不完整 | 缺 `model_ref` / `reviewer_signed_at` / `review_valid_until` / `signed_fixture_sha256` | `REVIEW_VALIDITY_MISSING` |
| 样本变更 | `signed_fixture_sha256` ≠ 当前样本指纹 | `SAMPLE_CHANGED_INVALIDATES_SIGNATURE` |
| 样本指纹缺失 | 已签核但没记指纹 | `SAMPLE_FINGERPRINT_MISSING` |
| 当前指纹取不到 | 环境不可用 | `SAMPLE_FINGERPRINT_UNKNOWN`（**unknown**，既不放行也不判失效） |

**样本指纹口径**：夹具文件内容 SHA-256 = `e004c819…a410`，
与 A05 主记录的 `fixture_hash` **同源同值** ⇒ 签核绑定的指纹可与运行记录直接对齐。

### 5.2 两个集合必须分开

| | 预跑集 | 正式计分集 |
|---|---|---|
| 来源 | 候选题 | 业务已签核题 |
| 门槛 | 结构有效（重复题号不进，不扩分母） | 已签核 ∧ 凭据未过期 ∧ 样本一致 ∧ 模型属本批 ∧ 无未决缺件 |
| 产出 | `prerun-set.csv`（40 行，`official=false`） | `official-set.json`（**当前 0 题**，空集哈希 = `sha256(空串)`） |

排除原因码：`not_approved` / `credential_missing_validity` / `credential_expired` /
`sample_fingerprint_missing` / `sample_changed` / `sample_unknown_current` /
`model_not_in_batch` / `open_gaps`。

## 6. A04.04 —— 批次身份与批准适用性

**批次身份 = 模型版本 + 数据版本 + 样本指纹 + 题库文件指纹 + 评分器版本**。
任一变化 ⇒ 换批次号 ⇒ 旧批次的批准结论**不自动适用**（验收矩阵 A04-C04）。

`approvalApplicability(cases, batch)` 逐题核验**已签核**题：

| 原因码 | 触发 |
|---|---|
| `data_version_not_in_batch` | 题目的 `as_of|snapshot` 不在本批次数据版本内 |
| `model_not_in_batch` | 题目的 `model_ref` 不在本批次模型版本内 |
| `sample_fingerprint_missing` | 已签核但没记样本指纹 |
| `sample_changed` | 样本指纹与本批次不一致 |

**评分器版本** = `SCORER_VERSION`（`fusion-scorer-v1.4.0`）：任何影响判定口径的改动
（新增阻塞码 / 改数值比对 / 改门禁阈值）必须升版 ⇒ 旧批次评分结论随之失效。

## 7. CLI 契约（向后兼容）

| 子命令 | 状态 | 说明 |
|---|---|---|
| `associate` | 沿用 | 新增模型 / 执行形态 / 签核凭据列 |
| `precheck` | 沿用 | 新增 `--today` / `--sample-fingerprint`（全局） |
| `manifest` | 沿用 | 新增 `--batch` / `--model-ref` / `--model-version`；快照含批次身份与两集合哈希 |
| `checklist` | 沿用 | 未改 |
| `score` | 沿用 | 报告新增 `scorerVersion` |
| `actions` | **新** | A04.02 执行形态 + 只读替代 + 待送审 jsonl |
| `sets` | **新** | A04.03 预跑集 / 正式计分集 |

退出码不变：`0` 通过 / `1` 不通过 / `2` 输入不可读 / `3` 业务批准为空（正式集合阻塞）。
