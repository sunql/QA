# 变更：A04 · P1-09 采购评测题审核与评分器（V1.3 批次 3）

- **日期**：2026-12-17（任务书归档目录日期 2026-12-16）
- **作者**：Claude（执行 A04 任务书）
- **Phase**：V1.3 批次 3 · A 线 · W1–4 测试协同 · 专项补齐
- **状态**：in-review（代码已提交到 `feat/v13-a04-p1-09`，**未 push、未开 PR**，合并由负责人做）
- **关联变更**：[P1-09 V1.2 批次 1（题库首批 40 题）](../2026-12-15-p1-09-batch1/summary.md)
- **迁移版本**：**无**（本包无 DB 变更、无迁移脚本）
- **MEMORY**：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-v13-a04-p1-09-review-gate.md`
- **基点**：`origin/main 8291a2a9`｜**分支**：`feat/v13-a04-p1-09`｜**工作区**：`.worktrees/v13-a04`

---

## 1. 需求

**背景**：P1-09 已交付首批 40 道融合金标题、300 题名册、160 条四模式计划、离线校验器与业务审批册，
但**业务签核数为 0**（40/40 `review_status=candidate`），且 12 项业务口径争议（金额含税、今日到期是否逾期、
跨组织可见性、合同条款真值、撤权行为、追问继承……）全部未裁定。V1.3 任务书 A04 要求把「题」与「评分器」
做成**可交接、可复跑**的闸门：**缺批准时跑候选预检并输出缺件表**，而不是替业务签字。

**验收标准（用户视角、可测量）**：

1. 40 题逐题关联出组织 / 角色 / 数据版本 / 期望决策 / 期望条目数 / 聚合 / 文档锚点，并挂上 12 项口径争议的责任人与影响题号；
2. 候选预检只**接收**已有业务签核，**不代签**；缺批准时产出**缺件表**（逐条原因码 + 责任人 + 待补字段）；
3. 四模式**可校验清单**（160 行）就位；评分器对六类负例（重复题号 / 缺模式 / 未知枚举 / 空分母 / 跨组织泄露 / 不完整引用）**全部拦得住**；
4. **带哈希**的批准题快照交付（当前为空集，如实登记为空）；其余 260 题逐题列出待补字段与责任；真值变更 ⇒ 新版本；
5. 交付物可被 A05 直接复跑（CLI + 明确退出码）。

## 2. 设计评审

见 `design.md`（6 组候选方案对比）。要点：

| 决策点 | 选定 | 备选与取舍 |
|---|---|---|
| 批准状态存哪 | 留在 `cases.jsonl`，本包**只读** | 备选「独立 approvals.csv」会造出**双份真值**；「生成器接受 --approved」等于造一台代签机 |
| 缺件表粒度 | 首批逐缺件一行 + 候选每题一行（原因码并列） | 备选「每题一行塞进字段」无法按原因码聚合（A05 要按口径派工） |
| 跨组织可见范围怎么判 | 用 D1～D7 夹具算「可见口径 vs 全局口径」比对期望值 | 备选「题库加 scope 字段」要动 `fusion-case-v1` 契约（越界）；「只写文档」不可机检 |
| 来源可追溯怎么判 | 引用前缀 → 仓库产物的**来源登记册** + 锚点可核性 | 备选「只查引用非空」会把 `DOC-EVAL-002#clause-3` 判成可追溯（假绿） |
| 先校验还是先打分 | **先校验后评分** | 备选「先打分后汇总」会把空分母算成「无失败 ⇒ 通过」（假绿） |
| attempt 语义 | 主记录 = `attempt==1`；重试不覆盖失败 | 与任务书 A05.02/T07 一致 |

## 3. 数据模型变更

**无**。本包不新增 / 修改任何表、列、索引、CheckConstraint，**无 alembic 迁移**（按任务书「不需要迁移就更好」）。

涉及的唯一「数据」是**离线题库夹具**（只读，未改动，SHA-256 与前序交接一致）：
`cases.jsonl`（40 行）、`roster.jsonl`（300 行）、`plans.jsonl`（160 行）。

## 4. 接口契约变更

**无 HTTP API 变更**（本包不触 FastAPI 路由、不加迁移、不改前端）。

新增的是**离线 CLI 契约**（`python -m scripts.eval.p1_09_review`）：

| 子命令 | 作用 | 退出码 |
|---|---|---|
| `associate` | A04.01 逐题关联（含争议标注） | 0 / 2 |
| `precheck` | A04.02 候选预检 + 缺件表 | **3**（业务批准为空 ⇒ 正式集合阻塞）/ 0（`--allow-unapproved` 候选预检）/ 1（结构缺陷）/ 2（不可读） |
| `manifest` | A04.04 带哈希的批准题快照 | 0 / 2 |
| `checklist` | A04.03 四模式可校验清单（160 行） | 0 / 2 |
| `score` | A04.03 评分（**只评业务已签核题**） | 0（门禁过）/ 1（不过或安全失败）/ 2（不可读）/ **3**（无批准题 ⇒ 分母为空；候选集**永远评不成通过**） |

运行结果文件契约（A05 → A04）：每行
`{"case_id","mode","attempt","decision","values","citations","text"}`。
⚠️ `text`（响应正文）**必填**：deny 题无正文 ⇒ 无法判定是否泄真 ⇒ 不计成功（`NEGATIVE_TEXT_MISSING`）。

## 5. 实现要点

| 文件 | 要点 |
|---|---|
| `backend/scripts/eval/fusion/disputes.py` | 12 项口径争议**登记册**（SSOT）+ 域→争议映射；只登记不裁定 |
| `backend/scripts/eval/fusion/sources.py` | 证据引用**来源登记册**：前缀 → 产物 + 锚点可核性 + 真值待确认 |
| `backend/scripts/eval/fusion/association.py` | `identity_ref` 解析、聚合串拼装、锚点拆分、争议标注 |
| `backend/scripts/eval/fusion/approval.py` | `isBusinessApproved()`（**只读**判定）、缺件求值（拆 5 个纯函数）、缺件表 |
| `backend/scripts/eval/fusion/manifest.py` | 带哈希的批准题快照（空集哈希 / 清单哈希 / 逐题内容哈希 / 带缺件的批准题点名） |
| `backend/scripts/eval/fusion/scope.py` | 跨组织可见范围判定（**按 metric 绑定**，含全局行数维度） |
| `backend/scripts/eval/fusion/truth_status.py` | 真值状态显式名单（审批册 §6.5 / §5 Q9），不用自由文本 |
| `backend/scripts/eval/fusion/scoring.py` | 四模式清单、先校验后评分、**只评已签核题**、六类负例拦截、安全失败单列 |
| `backend/scripts/eval/p1_09_review.py` | CLI 入口（5 个子命令 + 退出码语义） |
| `backend/app/tests/unit/test_p1_09_review_gate.py` | 50 条单测（A04.01–A04.04 + CLI + 评审整改 17 条） |

关键算法：

- **批准判定**：`review_status == "approved"` **且** `reviewer_ref` 非空 ⇒ 批准；其余一律不算。**代码里没有任何写回路径**。
- **跨组织可见范围**：用 `aggregateOverdue(orgCode=身份组织)` 与 `aggregateOverdue()` 的差值，
  若某题期望值只等于全局口径数字（140 / 110 / 80）且不等于该身份可见口径 ⇒ `CROSS_ORG_SCOPE`。
- **清单哈希**：`manifestSha256` 覆盖除 `generatedAt` 外的全部字段 ⇒ **同内容可复现**；真值变更 ⇒ 哈希变 ⇒ 必须出新版本。
- **空集合有确定哈希**：批准为空时 `approvedSetSha256 = sha256(空串) = e3b0c442…`（**不写 0**）。

依赖注入点：**无**（纯离线脚本，不连 DB、不引依赖注入框架）。

## 6. 测试

- 新增：`backend/app/tests/unit/test_p1_09_review_gate.py`（**50 条**）；复用：`backend/app/tests/unit/test_p1_09_cases.py`（P1-09 基线 21 条）。
- 命令（串行锁）：

```bash
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_p1_09_review_gate.py app/tests/unit/test_p1_09_cases.py
```

- 结果：**71 passed，退出码 0**（41.37s；本包 50 条 + P1-09 基线 21 条）。
- 覆盖率（`--cov=scripts.eval.fusion --cov=scripts.eval.p1_09_review`）：**93.50%**（门槛 80% 达成；CLI 94% / approval 93% / scoring 92% / association 96% / disputes 87% / manifest 100% / scope 94% / sources 100% / truth_status 100%）。
- 关键场景：重复题号不扩分母、缺模式、未知枚举、空分母（`accuracy=None`）、deny 回带数据/越权引用/**正文泄真**（安全失败）、
  缺引用、同文档错锚点、单位/粒度/breakdown 不符、应答未答（普通失败）、deny 缺正文（不计成功）、
  **候选集不得评成通过**、重试不覆盖失败、双主记录冲突、预检**零写回**（题库深比较）、
  真值变更 ⇒ 哈希变、空集哈希确定、坏 JSON 行不得静默丢行。
- `git diff --check` ⇒ 退出码 0。

## 7. 安全审查

- 触发 security-reviewer：**否**（无认证、无密钥、无 SQL、无外部 API、无文件写入业务数据；全部为离线只读脚本 + 只写 `Harness/changes/` 下的交付物）。
- 自查结果：**CRITICAL 0 / HIGH 0 / MEDIUM 0 / LOW 0**（另经 code-reviewer 独立审查，1 CRITICAL / 3 HIGH / 8 MEDIUM / 7 LOW 已全部整改，见 `verification.md` §7.1）。要点：
  - **不代签**：唯一可能造成「越权批准」的写回路径**不存在**（单测以题库深比较证明）；
  - **不外发**：脚本不触网络、不发邮件、不落业务库；
  - **不越隔离边界**：只用 `qa_metadata_test_v13a04`；未触 Neo4j 7687 / Milvus `default` 库 / 生产镜像；
  - **不泄露真值**：负例（deny）不带期望值与引用（沿用 `NEGATIVE_HAS_TRUTH` / `NEGATIVE_HAS_EVIDENCE`）；
  - 交付物为**脱敏**口径与期望值（题库既有资产），不含凭据。

## 8. 部署验证

- **无部署**：本包无迁移、无镜像、无 API 变更 ⇒ **不做 compose 冒烟、不部署生产、不切流量**（任务书：不得部署生产）。
- 真实数据验证脚本：**不适用**（无 SQL / DB 改动）。替代的「真实夹具验证」＝ D1～D7 采购夹具聚合对照
  （A 2 行 60 件 / 供应商甲 1 行 30 件 / A+B 3 行 140 件），由 P1-09 基线用例 `test_x06_*` 覆盖，本包**未改动**夹具。
- 实测命令与退出码见 `verification.md` §1–§4（pytest 0 / CLI 0、0、3、0、0、1、2 / `git diff --check` 0）。

## 9. 关联

- 设计稿 / 任务书：`docs/1211/1214/QA_Harness_Special_Batch3_V1.3/A_统一问答与融合评测/A04_P1-09_采购评测题审核与评分器_Harness_V1.3.md`、
  `docs/1211/1214/QA_Harness_Special_Batch3_V1.3/00_总控与派单顺序.md`
- Wiki：[eval-case-governance](../../wiki/eval-case-governance.md)（题库治理与评分闸门）、[architecture](../../wiki/architecture.md)
- Rules：[测试规范](../../rules/测试规范.md)、[变更记录强制规范](../../rules/变更记录强制规范.md)、[权限与安全规范](../../rules/权限与安全规范.md)
- Memory：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-v13-a04-p1-09-review-gate.md`
- 关联变更（predecessor）：[P1-09 V1.2 批次 1](../2026-12-15-p1-09-batch1/summary.md)
- 接收方：A05（`approval-gap.csv` / `approved-manifest.json` / `scoring-checks.md`）、D07（缺件与争议汇总）

---

## 交付物清单

| 文件 | 内容 | 规模 |
|---|---|---|
| `baseline.md` | 复用资产、基线事实、源文件指纹核对 | — |
| `design.md` | 6 组候选方案对比与取舍 | — |
| `tasks.md` | A04.01–A04.04 逐项登记 + 验收矩阵绑定 | — |
| `verification.md` | 实测命令 / 退出码 / 覆盖 / 负例结果 / 未执行项 | — |
| `rollback.md` | 回退演练（V0→V1→V2 实测） | — |
| `summary.md` | 本文件 | — |
| **`approval-gap.csv`** | **缺件表（→ A05）** | 433 行（首批缺件 173 + 候选 260） |
| **`approved-manifest.json`** | **带哈希的批准题快照（→ A05）** | 空集（`approvedCount=0`） |
| **`scoring-checks.md`** | **评分器校验清单（→ A05）** | — |
| `case-association.csv` | 逐题关联 + 争议标注 | 40 行 |
| `four-mode-checklist.csv` | 四模式可校验清单 | 160 行 |

## 最终判定

| 判定项 | 结论 | 依据 |
|---|---|---|
| **能否交接** | ✅ **能** | 三个专项交付物 + 附两份已生成，含字段说明与 A05 复跑命令；代码在 `feat/v13-a04-p1-09`（未 push） |
| **能否验收** | ✅ **能（限于 A04.01–A04.04 的工具与闸门部分）** | 71 passed / exit 0、覆盖率 93.5%、六类负例全拦、候选集不得评成通过、验收矩阵逐项绑定自动化节点 |
| **是否可启用** | ❌ **不能**（题库**不可启用**，闸门工具可被 A05 引用） | **业务已批准题数 = 0**；12 项口径争议未裁定；6 题锚点不可核；3 题期望值超出身份可见范围 ⇒ **不得产出正式 G2 结论，不得切任何流量** |

## 剩余阻塞（**均需外部动作**）

1. **业务签核**：40 题逐题签核（`review_status=approved` + `reviewer_ref`）—— 采购业务 / 法务 / 数据口径 / 安全权限 / 会话产品；
2. **12 项口径裁定**：见 `scoring-checks.md` §3（Q1～Q12）；
3. **条款题真值**：016～020 占位值须给真值或驳回；015～020 的 `DOC-EVAL-002#clause-N` 锚点须给条款号/页码真值（**不虚构**）；
4. **260 候选题**：补真值后分配正式 `FUSION-xxx` 题号（**不提前扩到 500 题**）；
4b. **来源真值确认**：D1～D7 夹具、`PERM-*` 制度口径、`DOC-EVAL-001` 金标仍有效（`TRUTH_PENDING` 51 条 / 37 题）；
5. **A05 联测**：160 条计划的真实运行与 G2 结论由 A05 独占产出。
