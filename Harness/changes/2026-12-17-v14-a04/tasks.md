# A04 · V1.4 执行清单登记（A04.01–A04.04）

> 逐项登记「**已有证据** / **仅补测** / **需修改** / **外部待验**」。
> **外部待验 = 需要业务方（采购 / 法务 / 数据 / 安全 / 会话）签字或给真值**，本包**不代签**。
> 本轮 HEAD = `55a8f2db`，代码提交 = `30ca1938`。

## A04.01 逐题关联（来源 / 日期 / 模型 / 角色 / 真值 / 版本 / 审批凭据）+ 争议标注

| 项 | 结论 | 本轮登记（重算） | 证据 |
|---|---|---|---|
| 逐题关联来源 / 日期 / 角色 / 真值 / 版本 / 审批凭据 | **已有证据**（#236） | 40 行全部产出；字段不变 | `case-association.csv`；`fusion/association.py` |
| 逐题关联**模型** | **需修改（本包新增）** | 新增 `model_ref` / `model_binding` 两列；**40/40 = `unbound`**（模型登记册默认空，不猜生产模型名） | `fusion/models.py`；`fusion/association.py`；`test_a0401_association_has_model_and_execution_dimensions` |
| 模型登记册（显式声明、不可变） | **需修改（本包新增）** | `declareModel` 返回**新**元组；`modelByRef` 未登记 ⇒ `None`（不静默造一个） | `test_a0401_model_registry_is_declared_not_guessed` |
| 12 项口径争议标注 | **已有证据 + 重算** | 仍为 **12** 项（Q1～Q12）；影响 **39/40** 题；`FUSION-006` 无争议；`FUSION-039` 仅被 Q12 文本提及 | `fusion/disputes.py`；`test_a0401_twelve_disputes_still_registered_at_current_head` |
| 争议责任人与影响题号 | **外部待验** | 责任人按审批册 §6.3 / §7 落位（采购业务 / 法务 / 数据口径 / 安全权限 / 会话产品）；**裁定本身待业务** | `case-association.csv` 列 `dispute_owner`；`approval-gap.csv` 列 `dispute_owner` |
| **6 道定位异常**是否仍存在 | **仅补测** | **仍存在**：`FUSION-015`～`FUSION-020`（`ANCHOR_NOT_VERIFIABLE`，`DOC-EVAL-002#clause-N` 锚点不可核） | `test_a0401_six_anchor_and_three_scope_anomalies_still_exist` |
| **3 道范围异常**是否仍存在 | **仅补测** | **仍存在**：`FUSION-003` / `004` / `005`（`CROSS_ORG_SCOPE`，org=A 看不到 D5） | 同上 |
| D5 不进 A 的答案 / 引用 / 统计 | **已有证据** | 未改口径（`scope.py` 按 metric 绑定判定） | `fusion/scope.py` |

## A04.02 动作执行题 → 等价只读替代（+ 争议分配责任人，禁止自动批准）

| 项 | 结论 | 本轮登记 | 证据 |
|---|---|---|---|
| 动作执行题判定 | **需修改（本包新增）** | 三类形态：`read_only` 34 / `state_setup` 6 / **`action_execution` 0** | `fusion/action_scope.py`；`action-replacements.csv` |
| 动作标记口径（防误判） | **需修改（本包新增）** | 只收「动词+对象」短语；裸名词「付款」会把 `FUSION-014` / `FUSION-018`（合同条款**只读**题）误判 ⇒ 已由反向用例钉死 | `test_a0402_contract_lookup_is_not_misjudged_as_action` |
| 等价只读替代题（四要素） | **需修改（本包新增）** | 原 ID 映射（`replaces_case_id`）+ 差异（`diff_summary`）+ **重新送审**（`review_status=candidate`、`reviewer_ref=""`）+ 只读措辞 | `test_a0402_action_case_gets_read_only_equivalent_with_mapping` |
| 场景置备题的只读等价措辞 | **需修改（本包新增）** | 6 题（`FUSION-027`/`028`/`029`/`030`/`031`/`039`）给出「以已置备状态的只读快照为准」措辞 | `test_a0402_state_setup_case_gets_read_only_framing` |
| 争议分配责任人 | **已有证据** | 责任人随题登记在 `dispute_owner`；**争议分配到人，但裁定不由本包做** | `approval-gap.csv` 列 `dispute_owner` |
| **禁止自动批准** | **已有证据 + 仅补测** | 替代题 `review_status` 恒 `candidate`；`isBusinessApproved` 只读判定；预检前后题库深比较证明零写回 | `test_a0403_replacement_case_is_not_approved_until_resigned`；`fusion/approval.py` |

## A04.03 校验缺件 / 重复 ID / 过期凭据 / 样本变更 ⇒ 预跑集与正式计分集

| 项 | 结论 | 本轮登记 | 证据 |
|---|---|---|---|
| 校验缺件 | **已有证据 + 需修改** | 缺件表 **433 → 473** 行（+40 = 模型维度未绑定）；原因码 12 种 | `approval-gap.csv` |
| 重复 ID | **已有证据 + 仅补测** | `DUPLICATE_CASE_ID` 仍为**结构缺陷**；预跑集**不扩分母**（重复题只进 1 行） | `test_a0403_duplicate_case_id_does_not_expand_prerun_set` |
| **过期凭据** | **需修改（本包新增）** | `review_valid_until` < 基准日 ⇒ `REVIEW_CREDENTIAL_EXPIRED`；缺字段 ⇒ `REVIEW_VALIDITY_MISSING` | `fusion/signing.py`；`test_a0403_expired_credential_invalidates_signature` |
| **样本变更使原签核失效** | **需修改（本包新增）** | `signed_fixture_sha256` ≠ 当前样本指纹 ⇒ `SAMPLE_CHANGED_INVALIDATES_SIGNATURE`；指纹取不到 ⇒ `SAMPLE_FINGERPRINT_UNKNOWN`（**unknown**，不放行也不判失效） | `fusion/signing.py`；`test_a0403_sample_change_invalidates_signature` |
| **预跑集** | **需修改（本包新增）** | `prerun-set.csv` **40 行**，`official=false`；集合哈希 `287e74c3…5ff51` | `fusion/sets.py`；`prerun-set.csv` |
| **正式计分集** | **需修改（本包新增）** | `official-set.json` **0 题**（空集哈希 = `sha256(空串)`）；40 题排除原因全部 `not_approved` | `official-set.json`；`test_a0403_prerun_and_official_sets_are_separated` |
| 业务批准数 | **外部待验** | **0**（40/40 `candidate`，`reviewer_ref` 全空） | `approved-manifest.json` 的 `approvedCount` |

## A04.04 交 A05 不可变清单 / 校验和 / 批次号 / 评分器版本

| 项 | 结论 | 本轮登记 | 证据 |
|---|---|---|---|
| 不可变清单 + 校验和 | **已有证据 + 需修改** | 快照含 `sourceFiles[*].sha256`（3 个题库文件）+ `approvedSetSha256` + `manifestSha256` + 两集合哈希 | `approved-manifest.json` |
| **批次号** | **需修改（本包新增）** | `batch.batch_id = v14-a04-2026-12-18`（发版侧分配；CLI 可 `--batch` 覆盖） | `fusion/manifest.py` 的 `buildBatchIdentity` |
| **评分器版本** | **需修改（本包新增）** | `SCORER_VERSION = fusion-scorer-v1.4.0`；进快照、进评分报告、进批次身份 | `fusion/scoring.py` |
| **模型版本**进批次 | **需修改（本包新增）** | `batch.model_refs` / `batch.model_versions`；本轮**空**（无模型绑定 ⇒ 未声明） | `fusion/models.py` |
| 批准适用性核验（C04） | **需修改（本包新增）** | 模型版本 / 数据版本 / 样本指纹任一变化 ⇒ 旧批准**不自动适用** | `approvalApplicability`；`test_a0404_model_change_makes_old_approval_not_applicable` |
| **无批准只交缺件报告和真实候选状态** | **已有证据 + 仅补测** | 批准集为空 ⇒ 快照空集；A05 拿到的是 473 行缺件表 + 40 题预跑集 + 0 题正式集 | `approved-manifest.json`；`official-set.json` |
| 不提前扩建 500 题 | **已有证据** | 名册仍 300（sha256 与 #236 一致）；本包**未**新增题目 | `roster.jsonl` sha256 `287282b8…` |

## 验收矩阵绑定（A04-C01～C04）

| 编号 | 条件与动作 | 判定依据 | 本轮绑定 | 结论 |
|---|---|---|---|---|
| **A04-C01** | 未批准或缺来源 ⇒ 不计正式成绩 | 评分器只评已签核题 | `test_a0403_prerun_and_official_sets_are_separated` + CLI 实测（满分候选运行仍 exit 3） | ✅ PASS |
| **A04-C02** | 替换题未重签 ⇒ 审批无效 | 替题 `review_status=candidate` | `test_a0403_replacement_case_is_not_approved_until_resigned` | ✅ PASS |
| **A04-C03** | 40 个不同有效题号可冻结，160 条计划**仍不算执行** | 题号唯一 + `plan_status=planned` | `test_a0404_forty_distinct_ids_and_planned_only` | ✅ PASS |
| **A04-C04** | 模型或数据版本变化 ⇒ 生成新批次并核验批准适用性 | `approvalApplicability` | `test_a0404_model_change_makes_old_approval_not_applicable` + `..._sample_change_...` | ✅ PASS |

## 任务书原「原包回归边界」逐条

| 边界 | 本轮结论 |
|---|---|
| 未签核题进入正式集必须失败 | ✅ 失败：`score` 对**满分**候选运行仍 `evaluatedCases=0` / `accuracy=None` / 门禁不过 / exit 3 |
| 候选可单独预跑 | ✅ 可：`--allow-unapproved` ⇒ `official=false` / `gate=false` / exit 3（**不构成正式结论**） |
| 少 1 条不能出合格结论 | ✅ `MISSING_MODE` 阻塞（#236 已落地，本轮未改） |
| 重复 1 条不能出合格结论 | ✅ `DUPLICATE_CASE_ID` 阻塞 + 预跑集不扩分母 |
| 同题跨版本混入不能出合格结论 | ✅ 快照 `manifestSha256` 随内容变 + `approvalApplicability` 判 `data_version_not_in_batch` |
| 已有等价证据可以引用 | ✅ #236 的 71 例原样通过（本轮未删未改其断言） |
| 新增改动影响到的路径再跑 | ✅ 149 例（p1_09 两套 + 新套 21 + A05 两套 + A03 样本集成 + 守卫）全绿 |

## 未执行项（**写明原因与复跑命令**）

| 项 | 原因 | 复跑命令 |
|---|---|---|
| 正式 40 题 × 4 模式 = 160 条**实跑** | 业务批准 = 0（既定事实），且需 LLM 管道 | 业务签核后：`p1_09_review manifest` → A05 `run_fusion smoke` → `p1_09_review score` |
| 业务签核动作本身 | **不代签**（任务书硬约束） | 业务负责人在审批册第 3 节逐题表填「审批」列 + 签核区 |
| 真实模型跑批（A05 正式口径） | 需授权 LLM 环境 | 见 A05 的 `Harness/changes/2026-12-17-v14-a05-g2/summary.md` 阻塞表 |
| 迁移 0219+ | 本包**无 DDL**（纯离线模块） | 无需迁移 |
