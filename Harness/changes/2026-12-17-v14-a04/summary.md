# 变更：v14-a04 题库缺件与批准快照（A04 · V1.4）

- **日期**：2026-12-18（目录沿用派单指定名 `2026-12-17-v14-a04`）
- **作者**：Claude Code（执行代理）· 分支 `feat/v14-a04` · 基线 origin/main `55a8f2db`
- **Phase**：V1.4 W1–3 · P1-09 增量（A04 包）
- **状态**：done（技术口径）；**正式启用受「业务批准 = 0」阻塞**
- **关联变更**：[2026-12-16-v13-a04-p1-09](../2026-12-16-v13-a04-p1-09/summary.md)（V1.3 #236 成果，本包在其上做增量）
- **迁移版本**：无（本包**无 DDL**，alembic head 仍为 `0218`）
- **代码提交**：`30ca1938`（未 push、未开 PR）
- **消费方**：A05（`backend/scripts/eval/run_fusion.py`，已在 main `792f7759`）

---

## 1. 需求

任务书 `docs/1211/1214/QA_Harness_V1.4_W1-W4/A_问答与评测/A04_题库缺件与批准快照_Harness_V1.4.md`
要求在 #236 成果上做 V1.4 增量：**重算** 12 项口径争议与 40 题缺件（起查值不沿用），
补齐缺件表与批准快照，并把产物交给 A05 消费。

「做完是什么样」：

1. 缺件表 / 批准快照 / 评分校验清单在**当前 HEAD** 重新生成，数字可逐项复核；
2. 题库能逐题关联**模型维度**（V1.3 缺此维度），签核**过期**与**样本变更**能使原签核失效；
3. **动作执行题**有「等价只读替代」机制（保留原 ID 映射 + 差异 + 重新送审，不代签）；
4. **预跑集**与**正式计分集**分开产出，附批次号 / 评分器版本 / 校验和；
5. A05 能直接消费候选清单；**批准集为空时正式门禁仍拒绝**。

## 2. 设计评审

| 候选方案 | 做法 | 取舍 |
|---|---|---|
| **甲（采用）** | 在 #236 模块上**加维度**（模型 / 凭据 / 样本 / 批次 / 执行形态），保持既有缺件码与判定语义不变 | 增量可控；A05 与 #236 归档的旧结论仍可对照（清单哈希变，但批准集合哈希不变） |
| 乙 | 重建题库契约（`fusion-case-v2`，把模型 / 凭据 / 样本设为必填） | 会使 #236 的 40 题与既有测试**全部失效**，且在**批准 = 0** 时收益为零 ⇒ 拒绝 |
| 丙 | 只交缺件表，不做模型 / 凭据 / 样本维度 | 无法满足 A04.01「模型」与 A04.03「过期凭据 / 样本变更」⇒ 拒绝 |

**最终决定**：方案甲。关键取舍点：

- **模型登记册默认空**（`fusion/models.py`）：生产模型在 `llm_model_config` 表 +
  `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`，本包离线不连库 ⇒ **不猜生产模型名**，
  改为显式 `declareModel()` 声明（返回新元组，守不可变约定）。
- **动作标记只收「动词 + 对象」短语**：裸名词会把合同条款**只读**题误判为动作题
  （实测反例 `FUSION-014` 预付款比例 / `FUSION-018` 付款节点）⇒ 已由反向用例钉死。
- **评分器判定逻辑零改动**：本包只加 `SCORER_VERSION` 常量与报告字段，
  V1.3 的评分结论在语义上仍成立（旧批次结论不因本包失效）。

## 3. 数据模型变更

**无**（不新增表 / 列 / 本体节点 / 迁移）。本包是**纯离线**模块（不连 DB、不调模型、不写业务数据）。

唯一的环境动作：新建专用测试库 `qa_metadata_test_v14a04`（`localhost:5434`），
`alembic upgrade head` ⇒ head = `0218`（与 main 一致）。

## 4. 接口契约变更

**无 HTTP 接口变更**。变更的是**离线契约**：

| 契约 | 变更 |
|---|---|
| 题库（`fusion-case-v1`） | **未改**（`cases.jsonl` sha256 `0e4dcf1c…a649`，与 #236 一致）。新增**可选**字段语义：`model_ref` / `reviewer_signed_at` / `review_valid_until` / `signed_fixture_sha256` / `execution_kind` / `replaces_case_id` |
| 缺件码（`approval.GAP_CODES`） | 新增 7 项：`MODEL_REF_UNBOUND` / `REVIEW_VALIDITY_MISSING` / `REVIEW_CREDENTIAL_EXPIRED` / `SAMPLE_FINGERPRINT_MISSING` / `SAMPLE_CHANGED_INVALIDATES_SIGNATURE` / `SAMPLE_FINGERPRINT_UNKNOWN`（+ 名册码 `MISSING_MODEL_REF`） |
| 快照（`approved-manifest.json`） | 新增 `scorerVersion` / `batch` / `approvalApplicability` / `prerunSet` / `officialSet`；`approvedCases[]` 增 `model_ref` |
| 评分报告（`score.json`） | 新增 `scorerVersion` 字段 |
| CLI（`p1_09_review`） | 新增子命令 `actions` / `sets`；全局 `--today` / `--sample-fingerprint`；`manifest` 增 `--batch` / `--model-ref` / `--model-version`；`associate` / `precheck` 输出新增维度 |

## 5. 实现要点

| 文件 | 职责 |
|---|---|
| `backend/scripts/eval/fusion/hashing.py` | 哈希原语（`canonicalJson` / `fileSha256` / `sha256Text`）。**抽出原因**：`manifest` 要用 `sets` 的结果、`sets` 要用 `manifest` 的 `canonicalJson` ⇒ 直接互相 import 会循环导入 |
| `backend/scripts/eval/fusion/models.py` | `EvalModel` / `MODEL_REGISTRY`（默认空）/ `declareModel`（**返回新元组**）/ `modelByRef` / `modelBindingStatus` |
| `backend/scripts/eval/fusion/signing.py` | `credentialStatus`（`not_signed` / `missing_validity` / `expired` / `valid`）、`sampleBindingStatus`（`not_signed` / `missing_fingerprint` / `unknown_current` / `changed` / `matched`）、`sampleFingerprint`（与 A05 `fixture_hash` 同源同值 `e004c819…a410`） |
| `backend/scripts/eval/fusion/action_scope.py` | `classifyCase`（三形态）/ `readOnlyReplacement` / `replacementRecord`（`replaces_case_id` + `diff_summary` + 恒 `candidate`）/ `actionReplacementRows` |
| `backend/scripts/eval/fusion/sets.py` | `buildPrerunSet`（`official=false`，重复题号不进）/ `buildOfficialSet`（8 个排除原因码）/ `setSha256` |
| `backend/scripts/eval/fusion/approval.py` | `_modelGaps` / `_signingGaps` 接入 `evaluateCaseGaps(case, today=…, sampleFingerprint=…)` |
| `backend/scripts/eval/fusion/association.py` | 关联行新增 `model_ref` / `model_binding` / `execution_kind` / `reviewer_signed_at` / `review_valid_until` / `signed_fixture_sha256` / `credential_status` / `sample_binding_status` |
| `backend/scripts/eval/fusion/manifest.py` | `buildBatchIdentity` / `approvalApplicability`；快照新增 `batch` / 两集合哈希 |
| `backend/scripts/eval/fusion/scoring.py` | `SCORER_VERSION = "fusion-scorer-v1.4.0"` + 报告字段（**判定逻辑未改**） |
| `backend/scripts/eval/p1_09_review.py` | `actions` / `sets` 子命令；全局 `--today` / `--sample-fingerprint` |

## 6. 测试

新增：`backend/app/tests/unit/test_v14_a04_recompute.py`（**21 例**）。

| 场景组 | 用例 |
|---|---|
| A04.01 | 关联含模型 / 执行形态维度；12 项争议仍登记；**6 定位 + 3 范围异常仍存在**；模型登记册不猜生产模型名 |
| A04.02 | 动作执行题 = 0；**合同条款只读题不被误判**；等价只读替代含映射 / 差异 / 重新送审；场景置备题只读措辞；逐题留痕 |
| A04.03 | 过期凭据；样本变更；缺凭据不进正式集；预跑 / 正式集分离；重复题号不扩分母；**替换题未重签 ⇒ 审批无效** |
| A04.04 | 清单含批次 / 评分器版本 / 校验和；**模型变化 ⇒ 旧批准不适用**；样本变化同理；40 唯一题号 + 160 条仍为 `planned`；CLI 退出码与产物 |
| 验收矩阵 | A04-C01～C04 逐条绑定（见 `verification.md` §7） |

实测退出码：

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `pytest … test_p1_09_cases.py test_p1_09_review_gate.py` | 0 | **71 passed**（#236 原样，未改其断言） |
| `pytest … + test_v14_a04_recompute.py` | 0 | **92 passed** |
| `pytest … 7 个受影响文件`（含 A05 两套 + A03 样本集成 + DB 守卫） | 0 | **149 passed** |
| `p1_09_review precheck` | **3** | 缺件 473 行；批准 = 0 ⇒ 正式集合阻塞 |
| `p1_09_review manifest` | 0 | 清单哈希 `6be3e5a4…8a139`；批次 `v14-a04-2026-12-18` |
| `p1_09_review actions` | 0 | 34 只读 / 6 场景置备 / **0 动作执行** |
| `p1_09_review sets` | 0 | 预跑 40 / 正式 0 |
| `run_fusion plan` | 0 | 160 槽位 |
| `run_fusion smoke`（D1–D7，00 模式，真实 PG） | 0 | **PASS 7 / FAIL 0 / BLOCKED 0** |
| `p1_09_review score`（160 条全**满分**候选运行） | **3** | `evaluatedCases=0` / `accuracy=None` / 门禁不过 |
| `p1_09_review score --allow-unapproved` | **3** | `official=false` / `gate=false` |
| `ruff check`（改动文件） | 1（**2 处为 #236 既有**，非本包引入） | — |
| `git diff --check` | 0 | — |

覆盖率：新增模块的**行为分支**由 21 例逐条覆盖（判定枚举全列举 + 反例）；
未做整仓覆盖率统计（本包模块不在主干 pytest 覆盖率门槛内，与 #236 同）。

## 7. 安全审查

- **触发 security-reviewer？** 否。本包**不涉及**认证 / 授权 / SQL Guard / 用户输入 / 外部 API /
  文件系统写入 / 加解密 / 支付。
- 事实核对：
  - **不代签**：`review_status` / `reviewer_ref` / `signed_fixture_sha256` **只读**；
    `isBusinessApproved` 不写回；替代题恒 `candidate`。
  - **不写业务数据**：全程只读（读 `cases.jsonl` / `roster.jsonl` / 夹具文件）。
  - **不连生产**：本包**不连 DB**；测试库为专用 `qa_metadata_test_v14a04`；
    测试代码未读 `settings.databaseUrl`（守卫 R3），未内联 DSN（守卫 R1 / R2 / R4）。
  - **不外发 / 不部署 / 不写 ERP**：无网络写、无生产动作。
  - **归档不含明文凭据**：文档中 DSN 一律打码为 `***`。

## 8. 部署验证

**本包无需部署**（离线工具，无镜像 / 无迁移 / 无运行时依赖）。

等价的「真实数据验证」= 在**专用测试库 + 真实 PG 只读链路**上跑 A05 冒烟：

```
run_fusion smoke --db-url postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14a04 \
  --modes 00 --samples D1,D2,D3,D4,D5,D6,D7 --batch v14a04-a05-check
→ 批次：v14a04-a05-check；PASS 7 / FAIL 0 / BLOCKED 0（exit 0）
```

逐样例实测（D1～D7）：

| 样例 | 期望 vs 实测 |
|---|---|
| D1 | 逾期 30 件 ✅ |
| D2 | 今日到期**不**逾期 ✅ |
| D3 | 结清 1 行 ✅ |
| D4 | 缺交期 ⇒ 单列异常，非逾期 ✅ |
| D5 | A 组织**不可见**（matched_rows = 0）；A 聚合 2 行 / 60 件 ✅ |
| D6 | 冲销后逾期 30 件 ✅ |
| D7 | 已关闭行排除 ✅ |

## 9. 关联

- 任务书：`docs/1211/1214/QA_Harness_V1.4_W1-W4/A_问答与评测/A04_题库缺件与批准快照_Harness_V1.4.md`
- 总控：`docs/1211/1214/QA_Harness_V1.4_W1-W4/00_总控与派单顺序.md`
- 前序变更：[2026-12-16-v13-a04-p1-09](../2026-12-16-v13-a04-p1-09/summary.md)（#236 成果）
- 消费方变更：[2026-12-17-v14-a05-g2](../2026-12-17-v14-a05-g2/summary.md)（A05 四模式运行器）
- 规则：[变更记录强制规范](../../rules/变更记录强制规范.md) · [测试规范](../../rules/测试规范.md) ·
  [数据库环境使用规范](../../rules/数据库环境使用规范.md)
- 审批册（SSOT）：`Harness/changes/2026-12-15-p1-09-batch1/approval-dossier.md`
- 同包六件套：[baseline](baseline.md) · [design](design.md) · [tasks](tasks.md) ·
  [verification](verification.md) · [rollback](rollback.md) · 专项 [scoring-checks](scoring-checks.md)

## 10. 三判定

| 判定 | 结论 | 依据 |
|---|---|---|
| **能否交接** | **能** | 代码 + 测试 + 六件套 + 专项齐备；A05 消费已验证；边界（批准 = 0 / 动作执行题 = 0 / 模型未绑定）如实登记 |
| **能否验收** | **本轮口径能** | A04-C01～C04 全 PASS；重算数字与 #236 起查值逐项对齐（仅 +40 模型维度）；外部待验项列明责任方与复跑命令 |
| **能否启用** | **候选预跑可作基线；正式评分 / 切流不可启用** | 业务批准 = 0（既定事实）⇒ 正式集为空集、正式门禁拒绝；按总控 §5「未满足时只演示已验证范围」执行 |

## 11. 剩余阻塞

| 阻塞 | 责任方 | 解除后动作 |
|---|---|---|
| 业务批准 = 0 | 业务负责人（采购 / 法务 / 数据 / 安全 / 会话） | 逐题签核 + 补模型 / 凭据 / 样本字段 ⇒ 重跑 `manifest` ⇒ `sets` 出非空正式集 ⇒ A05 跑 160 条 ⇒ `score` 出口径 |
| 12 项口径争议未裁定 | 各争议责任人 | 裁定回写审批册 ⇒ `DISPUTE_*` 缺件消解 |
| 40 题未绑定模型版本 | 发版 / 运行侧 | 声明模型 ⇒ 回填 `model_ref` ⇒ 换批次号 ⇒ `approvalApplicability` 才可能放行 |
| 6 道定位异常（锚点不可核） | 法务 / 合同负责人 | 给条款号 / 页码真值 |
| 授权 LLM 环境 | 执行环境 / 负责人 | 起本地模型或注入授权 key ⇒ A05 跑真实答案阶段 |
| 迁移 0219+ | — | 本包**无 DDL** ⇒ **无阻塞** |

---

## SSOT 校验清单（合并前必查）

- [x] frontmatter 元数据齐全（日期 / 作者 / Phase / 状态 / 关联变更 / 迁移版本）
- [x] 9 段都非空，无 TBD / TODO / 待补 占位
- [x] 第 2 段 ≥ 2 个候选方案对比（甲 / 乙 / 丙）
- [x] 第 3 段迁移文件名 ≤ 32 字符（**本包无迁移**）
- [x] 第 7 段安全审查已填（本包**不触发** security-reviewer，事实核对已列）
- [x] 第 8 段真实数据验证已贴出（专用库 + 真实 PG 只读链路，D1～D7 逐条）
- [x] 第 9 段 ≥ 3 个跨文件链接（任务书 / 总控 / 前序变更 / 消费方变更 / 规则 / 审批册）
- [ ] 相关 wiki 文档已更新 —— **待负责人**：本包未改 wiki（纯离线评测工具，不涉及架构 / 数据模型 / 接口变更）
- [ ] 至少 1 条 MEMORY 索引已加入 `MEMORY.md` —— **待负责人**：执行代理不写用户记忆目录
- [x] 涉及真实 SQL / DB 改动时 `scripts/<feature>_realdata.py` 已跑通 —— 本包**无 DB 改动**
