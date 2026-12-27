# V1.5.2 B2 · RULE-01 决策表与应用、AI建议联调 —— 任务与实施记录

- **包**：B2 · RULE-01（V1.5.2 · B 数据与语义 · 第 2 批 · P1）
- **基线**：`origin/main` = `a625768c4a7218edf1218608d3e6e5e6c5c1f316`（worktree `.worktrees/v152-b2`，分支 `feat/v152-b2`）
- **迁移**：不新增 / 不修改（当前 head `0233`）

## 1. 分步实施清单（任务书 §3）

| 步骤 | 任务 | 状态 | 落点 / 证据 |
|---|---|---|---|
| **T01** | 建立差异表（HEAD / 开关 / 隔离环境 / 迁移头 / 依赖 / 角色 + C01–C09 逐行标记） | ✅ | `baseline.md` §环境 / §T01 差异表；§起点缺口 |
| **Δ** | ① 先发审阅协议与规则样例（`rule-review.json` / `replica-check.csv`）交 A4/A5/C4；② 再消费 C4 规则候选：人工审阅 + 候选→规则版本追踪；未获准保持旧行为；先保存实际失败响应 | ✅ | ① 首提交 `5ef97a4c`（协议先发）；② `rule_review.py` + `business_rules.py` 新端点；RED 失败响应见 `verification.md §2`；交付物在 `deliverables/` |
| **T02** | 定位断点并先交样例：合法规则版本 + 冲突样本 + 协议版本 + 拒绝样例；核规则维护入口与审核协议、业务角色 | ✅ | `deliverables/rule-review.json`（`samples.validRuleDefinition` / `conflictSample` / `candidatePayloadSample` / `rejections`）；维护入口=既有 REST（无独立前端维护页，登记待确认，见 `design.md §1`）；业务角色：admin 写 / 四眼审批 / 普通用户 403 |
| **T03** | 增量接入：候选 ID / 来源 / 输入版本 / 审批结果关联规则版本；只接获准规则；保持候选不自动执行；先写失败断言再最小修复 | ✅ | `POST /business-rules/from-candidate/{candidateId}`（同一事务落 DRAFT + 候选 ACCEPTED + 事件 + `note` 溯源 JSON）；`GET /{code}/review`、`GET /approved`；RED 见 `verification.md §2`，GREEN 见 §3 |
| **T04** | 异常与恢复：两实例一热一冷切换阈值、触发同优先级冲突、重放旧题并恢复；命中原因与原版本一致；外部写为零；分别保存执行前/拒绝时/恢复后可核查记录 | ✅ | 集成 C05/C06/C09 新增用例 + `replica-check.csv`；执行前/拒绝/恢复记录见 `verification.md §4` |
| **T05** | 完整走查：隔离环境用 business_rules 接口发布后，在设计器选取；两容器一热一冷… 核实独立维护入口，缺失且业务需自助时再补最小审阅入口；页面/无界面交付 | ✅（接口走查）/ ⚠️ 浏览器走查待验 | 无独立规则前端页 ⇒ 本包按「无界面任务交命令、原始摘要和退出码」执行（`verification.md §5` 真实 HTTP 走查）；设计器选取 / 浏览器走查属 A4 本包不代签；业务自助 UI 需求**登记待业务确认**（未擅自新增前端） |
| **T06** | 执行场景回归：覆盖九行 + 重点「AI 候选可追到人工审阅，未获准不影响执行，获准版本在两实例命中一致」 | ✅ | `verification.md §6` C01–C09 逐行；新增集成 `test_v152_rule_01_ai_review.py`（6 例）+ 既有套件回归 |
| **T07** | 跨包联验：向 A4/A5/C4 交付 `rule-review.json`、`replica-check.csv`；增补版另交 C4 脱敏样例与 A4 稳定版号；关联同一业务样本和版本；接收方回执 | ✅（独立验证 + 交付物就绪）/ ⚠️ 接收回执待联 | `deliverables/rule-review.json`、`replica-check.csv`、`c4-rule-review-sample.json`（候选来源/规则版本/条件/动作/冲突/拒绝原因）、`a4-stable-version.json`（`PROCUREMENT_LINE_JUDGEMENT@1`）；`design.md §3–§4`、`summary.md §6`；C4 真实候选（runId=1 id 22/23）待回收 payload 后复跑双向链路 |
| **T08** | 回退与移交：同版同结果、冲突拒绝、旧运行可追溯；禁用新版本同步失效、不执行候选脚本；撤新规则激活恢复前版并跨实例失效缓存 | ✅ | `rollback.md`；集成 C06/C08；`verification.md §4`；不代签 G1–G5 |

## 2. 验收矩阵逐条对应（任务书 §4）

| 编号 | 处置 | 本包结论 | 证据（既有 / 新增） |
|---|---|---|---|
| RULE-01.C01 | 复 | ✅ 通过（复用 + Δ 回归） | 既有 C01（单测 5 + 集成 C01）；新增拒绝样例 `test_rejection_samples_for_candidate_intake`（含 `FIELD_NOT_AUTHORIZED`）+ 单测 `test_candidate_definition_with_script_is_rejected_by_parse_table` |
| RULE-01.C02 | 复 | ✅ 通过（复用） | 既有 C02（单测 + 集成，60/30/140 对账）与 `rule-review.json.samples.hitReasons`（D1–D7 + 命中原因 / 来源） |
| RULE-01.C03 | 复 | ✅ 通过（复用 + Δ 回归） | 既有 C03；新增 `test_c09_conflict_candidate_blocks_publish_and_retains_both_rows`（候选带入冲突仍 422 + `rowIds`） |
| RULE-01.C04 | 联 | ✅ 通过（独立链路）/ ⚠️ 跨包联调待接收回执 | 新增 `test_c04_unapproved_candidate_keeps_previous_behaviour`（未获准不改执行；获准后 diff + 来源；零业务写入）；交付物已交 A4/A5/C4（回执待联） |
| RULE-01.C05 | 验 | ✅ 通过（隔离两实例）/ ⚠️ 多副本容器级待部署 | 既有 C05 + 新增 `test_c05_candidate_approved_version_converges_across_instances`；`replica-check.csv` RC-01..RC-11 |
| RULE-01.C06 | 联 | ✅ 通过（独立链路）/ ⚠️ 跨包联调待回执 | 既有 C06 + 新增 `test_c06_candidate_version_rollback_restores_hit`；`replica-check.csv` RC-12/RC-13 |
| RULE-01.C07 | 复 | ✅ 通过（复用 + Δ 回归） | 既有 C07；新增非 admin 403（写面 + 审阅读面 + 获准清单）+ 未知候选 404 + 各类拒绝样例；路由门禁守卫已登记 |
| RULE-01.C08 | 复 | ✅ 通过（复用 + Δ 回归） | 既有 C08；新增 C06 用例的审计 transition 集合 + 跨实例失效缓存 + 零业务写入 |
| RULE-01.C09 | 复 | ✅ 通过（复用 + Δ 回归） | 既有 C09/C03；新增 C09 用例：发布 422 `PRIORITY_CONFLICT`（`rowIds` 两侧保留）、状态停在 APPROVED、无 PUBLISHED、数据集行数不变、无外部调用 |

## 3. 改动清单

### 新增

| 文件 | 作用 |
|---|---|
| `backend/app/services/business_rule/rule_review.py` | 审阅协议 v152-rule01/1.0（溯源编解码 / 定义规范化 / 候选转审阅 / 审阅追踪 / 获准清单） |
| `backend/app/tests/integration/test_v152_rule_01_ai_review.py` | 真实 PG + 完整 API 链路（6 例） |
| `Harness/changes/2026-12-27-v152-rule-01/**` | 本归档（六件套 + deliverables + tools 占位） |

### 修改

| 文件 | 改动 |
|---|---|
| `backend/app/services/business_rule/rule_catalog_service.py` | 抽出 `stageDraft`（校验 + 写 DRAFT + outbox，**不提交**）；`createDraft` 行为不变 |
| `backend/app/schemas/business_rules.py` | 新增 `RuleHitReasonRead` / `RuleReviewLinkRead` / `RuleReviewEventRead` / `RuleCandidateReviewRead` / `RuleReviewRead` |
| `backend/app/api/v1/business_rules.py` | 新增 `POST /from-candidate/{candidateId}`、`GET /{code}/review`、`GET /approved`（均 admin） |
| `backend/app/tests/unit/test_v15_rule_01_decision_table.py` | +6 纯函数单测（协议编解码 / 定义规范化 / 拒绝码 / 脚本拒绝） |
| `backend/app/tests/integration/test_governance_write_route_auth.py` | 登记新写/审阅读面的 admin 门禁期望集合 |

### 明确未改动

- 未新增 / 未修改 alembic 迁移（head 仍 `0233`）；
- 未改 ONT-08 `modeling_review.py`（C4 的 `RULE` 候选仍按既有 `409 ONT08_EDIT_NOT_DRAFTABLE` 交 B2 审阅；规则侧入口由 B2 提供）；
- 未改 V1.5.1 既有判定口径 / `procurement_caliber` / `ai_application_query` / `rule_model` / `rule_evaluator` / `rule_registry`；
- 未改 A4 设计器 / A5 评测 / C4 候选契约；未改 `baseline.csv`；未触碰生产。

## 4. 新增测试文件 / 节点（交 B5）

- **新增 integration 测试文件（1 个）**：`backend/app/tests/integration/test_v152_rule_01_ai_review.py`（**6 例**）
  ⇒ integration 分片按排序后下标 mod 4 切 ⇒ 其后文件归属可能轮转一位 ⇒ 交 B5 在本批合并后统一重算。
- **既有文件节点增加**：
  - `backend/app/tests/unit/test_v15_rule_01_decision_table.py`：29 → **35 例**（+6；unit 分片按 sha256，不轮转）
  - `backend/app/tests/integration/test_governance_write_route_auth.py`：参数化 +2 写路由 +1 admin 读路由（实际节点数见 `verification.md §3`）
- 本包**未**修改 `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv`。
