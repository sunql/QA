# 交接 · Q4-D03（L2 真实建模与规则联验准备）

来源：Q4-D01｜日期 2026-12-31｜候选 `d9d1ffcd`｜共享库只读 SELECT（`qa_metadata@localhost:5433`，head 0235）

D03 的任务书要求「核对审批人和发布人、规则状态及有效期」。以下全部是本轮**实测现状**；凡未取得的批准一律记 `BLOCKED`，**本包不代签**。

---

## 1　规则现状：已批准 vs 仅存在

| 载体 | 行数 | 有无批准人字段 | 判定 |
|---|---:|---|---|
| `approved-rules.json`（R13 候选转规则，评测侧消费口径） | `rules: []` | 文件内 `pending` 明写「businessApproval=absent / independentApprover=not available」 | **未批准**（空表） |
| `business_rule_set`（平台业务规则登记表） | **0 行** | 表结构本身有 `status` / `approved_by` / `published_by` / `approved_at` / `approved_digest` / `effective_from` / `effective_to` | **无记录**（⇒ 也无「已批准」） |
| `semantic_release`（对象语义发布） | 9 行：3 ACTIVE / 2 DRAFT / 1 VALIDATED / 3 ARCHIVED | **无** `approved_by` / `published_by` / `approved_at` 字段（只有 `created_by` + `status` + `activated_time`） | **仅存在**：ACTIVE ≠ 已获业务批准（与本仓「记录存在 ≠ 已批准」的既有教训同型） |
| `feature_rule` | 4 行（SUPPLIER 域 4 条特征规则，enabled） | 无批准字段 | 仅存在（规则配置，非获准业务规则） |
| `data_layer_rule` | 7 行（ODS_DICT/ADS/DWS/DWD/DIM/ODS_BUSINESS/FEATURE 图层映射） | 无批准字段 | 仅存在（路由配置） |
| `approval_task` | 24 行，`subject_type` 全为 `workflow_instance`，`matrix_code=po_medium_admin` | 有 `approver_user` / `decided_at` | **与业务规则无关**（是工作流实例审批，2026-11 由 `wf_submitter`/`admin` 产生）⇒ 不可当作规则批准证据 |
| `data_quality_rule` / `wiki_rule_executable` | 存在但无批准字段 | — | 仅存在 |

**结论（A-12 现状）**：**没有一条可执行的「获准已发布业务规则」**。空表、无批准人字段的发布记录、工作流审批，三者都不能顶替规则批准。

---

## 2　审批人与发布人：口径缺口

- **四眼要求**（审批人 ≠ 创建人、审批人 ≠ 发布人）在**平台侧没有落点**：
  - `roles` 只有 `admin` / `user` 两行，**没有「独立授权人」角色码**；
  - `business_rule_set` 无行 ⇒ 无「审批人」「发布人」实例；
  - ⇒ 「独立授权人」在系统里**无法被指名**，只能停留在纸面。四眼约束目前不可技术校验。
- **平台管理员（admin）不得顶替业务签核**：D01 纪律明确「不得默认用管理员替代普通用户」「不代签」。
- **发布负责人已确认的人**：**孙启琳**（2026-12-30 确认，且在缺口 #17《发布语义决定书》中兼任「发布负责人」「业务负责人」两栏，2/2 齐全）。但该签署的**范围被明确限定**为 `business_object.publishStatus` 多作用域派生口径，**不覆盖** A-12 业务规则、发布流程其它约束、生产发布。
  ⇒ 也就是说：目前**唯一有据可查的业务签署**只覆盖发布语义，**不能外推**到规则批准或最终上线。

**给 D03 的口径建议（待签）**：规则批准需分别指名 **审批人账号** 与 **发布人账号**，并给出可校验约束（两人 ≠ 创建人、两人 ≠ 对方），写入 `business_rule_set`（表已具备 `approved_by` / `published_by` / `approved_at` / `effective_from` / `effective_to` 字段）。对应审批项 `B6/D03-SEP`。

---

## 3　规则六字段与有效期（待回填的字段口径）

`approved-rules.json` 的 `pending` 已给出六字段口径，D01 原样沿用、不另创口径：

| 字段 | 口径 | 备注 |
|---|---|---|
| `ruleCode` | 规则号 | 必填 |
| `formalVersion` | 正式版 | 草稿/未发布版本不得入 `rules[]` |
| `effectiveFromUtc` / `effectiveToUtc` | 生效起止，**UTC 日期，左闭右开** | 必填；无有效期不得算「当前有效」 |
| `approvedBy` | 批准人 | 必填；四眼 ⇒ ≠ 创建人 |
| `source` | 来源（候选 id / 协议版本） | 必填 |

空表期间，**R17 规则相关变化恒记 UNTRACEABLE（不判通过）**——这是既有口径，不因空表而放宽。

---

## 4　L2 建模所需的其他前置（现状）

| 前置 | 现状 | 判定 |
|---|---|---|
| 已批准发现源 | 共享库仅 1 条 `modeling_run`（#1，`created_by=admin`，2026-12-26，`ont08-modeling-v2` / `deepseek-chat`），scope 20 表来自 `source_id=1` 的快照 #7（`schema_hash=08d8c881…`，captured 2026-12-25） | **待确认**（`B6/D03-SOURCE`）：源是否「已批准」无登记 |
| 建模身份 | 真实可用：`admin`（全表）、`user`（scope 20 表中 14 张）；非 admin 403 路径在 `document_clearance` 与建模接口层可实现 | 身份可选，但**普通身份与 admin 看到的候选不同**（3/10 候选表仅 admin 可见）⇒ 正式评估身份须先书面指定 |
| 模型端点 | `llm_config` 7 行 / 4 active（deepseek-chat、Qwen3.8-27B-4bit、MiniMax-M3、Qwen4-35B-A3B-4bit）；**只登记模型名与启停，未读取任何凭据字段** | **仅存在，未获准登记**（`B6/D03-MODEL`，A-11） |
| 真值分母 | `proc-truth-v1` 11 条（采购三表），与授权快照（20 表 / 848 列 DW 域）**表级零重叠** | **硬阻断**（`B3/B03-O14`）：需版本化真值名册 |

---

## 5　D03 现在就能做的（不依赖批准）

- 按 R18 L2 共 17 行逐行登记角色、来源、前置对象、批准范围、预期状态码、读回方式与证据位置（结构核销，不写业务 PASS）。
- 准备「空规则集不得放行」的负例与规则六字段校验用例。
- 准备回滚/恢复执行顺序与检查点（只准备，不执行）。

## 6　D03 不能做的

- 触发任何规则发布、投影或激活（不属本批授权；D05 才产出真实已发布规则）。
- 把 `semantic_release` 的 ACTIVE 状态当「已获业务批准」。
- 用 admin 身份替代法务/采购业务签核。
