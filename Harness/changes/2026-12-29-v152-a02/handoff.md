# A02 · 下游交接（A03 / B02 / C03）

> 交接口径：**只交技术侧名册、计划键与追踪项**；业务批准 / 争议裁定 / 真值占位由业务负责人给出，
> A02 不代签、不裁定、不换题。
> 逐项编号见 `o-issues-tracking.csv`（`issue_id` → `task_id` → `test_case` → `a02_evidence` → `dispatch_to`）。

## 1. 给 A03（融合问答运行链定向整改）

### 1.1 执行接线：正式 40×4 = 160 唯一键（A02-N1）

- **风险**：`run_fusion_v15 generate --sample-set` 仅 `v15/contract/all` ⇒ 结构上只产 **8 题 × 4 = 32**；正式门要求 **40 题 × 4 = 160**。
- **A02 已交付**：
  - `plan` 子命令：`backend/scripts/eval/run_fusion_v15.py` + `backend/scripts/eval/fusion/v152_formal_plan*.py`；
  - 计划键：`artifacts/dry-run/formal40/plan-keys.jsonl`，每行 `{"key": "<case_id>#<mode>"}`，共 **160 唯一键**（40 题 × `00/10/01/11`）；
  - 计划行：`artifacts/dry-run/formal40/plan-rows.jsonl`，含 `case_id/mode/question/identity_ref/snapshot/as_of/expected_decision/review_status/status`。
- **A03 待做**：在正式执行器中消费这 160 键逐条执行；同一 `(case_id, mode)` 唯一、重试挂原记录；保留失败/超时/缺失；不得把 8×4 预跑外推正式成绩。
- **接受条件**：正式目录下出现 160 条唯一主记录（`execution_id`/`session_id` 唯一），且与 `plan-keys.jsonl` 键集合一致。

### 1.2 不复用 int-03 `replay.sh`（A02-N2）

- 该脚本 4 项缺陷（缺 `--approved-rules`、`|| echo` 吞退出码、`rm -rf` 默认目录、默认旧测试库）。
- A02 **未改动**该脚本；正式驱动必须走 `plan` 闸门（approved-rules / 身份 / 快照 / 版本 / 运行目录五项校验），逐步骤记录退出码、指定新目录与当次独立测试库（5434 自建，禁止 5433）。
- **接受条件**：正式运行日志逐步骤含退出码；无 `|| echo` 吞码；输出目录全新。

### 1.3 身份构造（R17-N2 / O-12）

- 名册 `identity_ref` 分布：`role=purchaser;org=A` ×31、`role=legal;org=A` ×8、`role=purchaser;org=A;user=甲` ×1（见 `roster-map.csv`）。
- `v15_runner_docs._evalUser` 现固定 `roles=("purchaser",)`、`dbUserId=0`，未按 `identity_ref` 构造真实授权面。
- **A03 待做**：按 `identity_ref` 构造身份（或与 D01 真实授权面衔接）；A02 只校验字段完整，不改运行器。
- **接受条件**：8 道 `role=legal` 题以 legal 身份执行；撤权/越权断言可复现。

### 1.4 回答引用粒度（O-5）

- 生产引用为**文档级**；题库期望为**页级/条款级**（`citation_locator` 列，如 `DOC-EVAL-001#p1`、`DOC-EVAL-002#clause-3`）。
- 预跑引用准确率 24/32=75%（2 条 `CITATION_ANCHOR_MISMATCH`）。
- **A03 待做**：输出页级/版本级引用后按同题复跑；**接受条件**：10/11 模式引用定位到页级/条款级并可双向定位。

### 1.5 冲突断言（O-16）

- 冲突场景 1 PASS / 7 FAIL（「并列说明不一致」从未成立）。名册 `domain=数据冲突` 6 行（021～026）供复跑。
- **A03 待做**：不得直接降门槛；由业务（数据/口径负责人）裁定是否必须显式并列后复跑。

## 2. 给 B02（融合底层真实检索权限与规则校验）

### 2.1 获准规则登记为空（O-11）

- `Harness/changes/2026-12-27-v152-r13/approved-rules.json` 为 R13 形状但 `rules: []` ⇒ 正式口径 `plan` 闸门记 `APPROVED_RULES_EMPTY`（block，退出码 3）；规则相关差异恒记 `UNTRACEABLE`。
- **B02 待做**：独立授权人四眼审批并发布正式规则后回填 `rules[]`（规则号/正式版/生效起止 UTC/批准人/来源）；`plan` 读取同一文件即可放行。
- **接受条件**：`rules[]` 非空且字段完整；正式 `plan` 不再报 `APPROVED_RULES_EMPTY`；重跑 T05 diff。

### 2.2 规则候选审阅入口 / payload（O-3、O-4）

- O-3：规则候选进不了审阅入口（409 已过期）——R13 已交修复，待合入（B02 侧）。
- O-4：真实 RULE 候选未交付 payload——待交付方补 payload 后复跑 `POST /from-candidate/{id}`。

### 2.3 真实向量召回与三库（O-13、O-17）

- O-13：正式证据需真实 Milvus 召回（当前为确定性替身）⇒ B02/C03 提供真实召回后按同名册复跑。
- O-17：Oracle/MySQL 各 15 项待验 ⇒ B04 在三库齐备环境复跑。

### 2.4 跨组织权限与身份（O-12、Q6）

- Q6（跨组织可见性与全局汇总权限）待业务/安全裁定；裁定后 B02 提供真实授权面与检索权限契约。
- **接受条件**：授权快照可复现；跨组织期望值与生产 ACL 一致。

## 3. 给 C03（文档引用锚点与建模来源实测）

### 3.1 015～020 锚点不可核（R17-N1 / Q9）

- `DOC-EVAL-002#clause-3/5/7/9/11` 不在 `golden.json`；原件 `contract_002.pdf` 仅 1 页七条，015/017/019/020 事实不存在、016/018 错条款；`DOC-EVAL-002` 密级 L2 未授权且未播种目录或目录缺记录。
- **C03 待做**：提供含条款锚点与 ≥L2 身份的原件版本/目录记录；**不补造页码、不换题**。
- **接受条件**：`anchors.csv` 对应行可双向定位（`verified`）且授权放行；按同题号复测。

### 3.2 文档引用锚点（O-5）与版本/换版定位（O-10）

- 名册 `citation_locator` / `question_version` / `snapshot` / `as_of` 已逐题登记（`roster-map.csv`）。
- C03 提供页级锚点与 v2 版本检索能力；**接受条件**：旧版本失效、换版定位可复核。

### 3.3 建模来源与驳回证据（O-14、O-15）

- O-14：建模漏报分母是真值集而非授权快照；O-15：驳回零真实证据（decided=0）。
- C03 提供建模来源实测与真实候选人工处置证据（decided/adopted 回填）。

## 4. 共性约束（所有下游）

- 业务批准 / 争议裁定 / 真值占位未闭环前，**不得**把任何计划或预跑当正式成绩；
- 正式 40×4 只在业务签认齐备后由 A04 在新目录按 `plan` 闸门执行，**不覆盖既有证据**；
- 名册与状态表只读引用本包：`roster-map.csv` / `disputes-status.csv` / `placeholders-status.csv` / `o-issues-tracking.csv`；
- 发现共同缺陷回原责任线（A02 管执行计划与评分输入、A03 管运行链、B02 管身份/基础检索、C03 管引用定位）。
