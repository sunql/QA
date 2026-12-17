# A04 · P1-09 采购评测题审核与评分器 — 实测记录

```
环境     macOS（darwin 27.3.0）· Python 3.12.14（backend/.venv）· 分支 feat/v13-a04-p1-09
基点     origin/main 8291a2a9（工作区 .worktrees/v13-a04）
测试库   qa_metadata_test_v13a04 @ localhost:5433（仅 unit 夹具建表/截断；本包用例纯离线）
执行日期 2026-12-17
```

## 0. 环境隔离核对

| 项 | 值 | 核对 |
|---|---|---|
| `TEST_DATABASE_URL` / `DATABASE_URL` | `postgresql+asyncpg://qa_user:<密码>@localhost:5433/qa_metadata_test_v13a04` | ✅ 库名匹配 `qa_metadata_test*` 白名单；主机回环 |
| Neo4j | 未使用（本包无本体读写） | ✅ 不碰 7687 |
| Milvus | 未使用（本包无向量读写） | ✅ 不插向量、不 drop 集合 |
| MinIO / 缓存 | 未使用 | ✅ |
| 业务源（Oracle） | 未连接，只读原则下亦未查询 | ✅ |
| 生产部署 | **无** | ✅ 本包无迁移、无镜像、无 API 变更 |

⚠️ pytest **串行**执行（`/tmp/qa_pytest_lock.py` fcntl 排他锁），未无锁直跑。

## 1. 依赖准备

```bash
cd backend && uv sync --frozen --extra dev
```
**退出码 0**（worktree 内新建 `.venv`；主检出 `backend/.env` 的库名已换成本包专用测试库）。

## 2. 测试（**只跑定向集合**，不跑全量）

```bash
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:<密码>@localhost:5433/qa_metadata_test_v13a04"
export DATABASE_URL="$TEST_DATABASE_URL"
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_p1_09_review_gate.py app/tests/unit/test_p1_09_cases.py
```
**退出码 0** → `54 passed in 29.22s`（本包 33 条 + P1-09 基线 21 条）。

### 2.1 覆盖率（门槛 ≥ 80%）

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  --cov=scripts.eval.fusion --cov=scripts.eval.p1_09_review --cov-report=term-missing \
  app/tests/unit/test_p1_09_review_gate.py app/tests/unit/test_p1_09_cases.py
```
**退出码 0**；`Required test coverage of 80.0% reached. Total coverage: 92.84%`

| 模块 | 覆盖率 |
|---|---|
| `scripts/eval/p1_09_review.py`（CLI） | 96% |
| `scripts/eval/fusion/approval.py` | 93% |
| `scripts/eval/fusion/association.py` | 96% |
| `scripts/eval/fusion/scoring.py` | 90% |
| `scripts/eval/fusion/disputes.py` | 87% |
| `scripts/eval/fusion/sources.py` | 100% |
| **合计（fusion 包 + CLI）** | **93%** |

## 3. CLI 实测（退出码逐条记录）

| 命令 | 退出码 | 结论 |
|---|---|---|
| `p1_09_review associate --out ../<ARCH>/case-association.csv` | **0** | 逐题关联 **40 行**（表头 + 40） |
| `p1_09_review precheck --out ../<ARCH>/approval-gap.csv` | **0** | 结构预检通过；缺件 **382 行** |
| `p1_09_review precheck --require-approved --out /tmp/...` | **3** | **业务批准为空 ⇒ 正式集合阻塞** |
| `p1_09_review checklist --out ../<ARCH>/four-mode-checklist.csv` | **0** | 四模式清单 **160 行** |
| `p1_09_review manifest --out ../<ARCH>/approved-manifest.json` | **0** | 批准 **0** 题（空集），待补候选 **260** |
| `p1_09_review score --results /tmp/a04_negatives.jsonl --out /tmp/a04_score.json` | **1** | 构造负例 ⇒ **门禁不通过**（见 §4） |
| `p1_09_review precheck --cases <不存在的文件> --out ...` | **2** | 输入不可读（不静默当空跑过） |

```bash
git diff --check
```
**退出码 0**（无空白/冲突标记问题）。

## 4. 评分器负例拦截（**一次跑齐 6 类负例**）

构造输入 `/tmp/a04_negatives.jsonl`（**构造件，非真实运行**；真实运行由 A05 独占）：
以 40 题 × 4 模式的「理论正确」结果为底，注入 6 类负例各一。实测输出：

```
题目数：40；主记录：159
通过 155 / 失败 2 / 安全失败 2 / 缺记录 1
正确率：0.9748；引用准确率：0.9864
阻塞问题：3；安全问题：2
门禁：不通过
```

| 注入的负例 | 命中的原因码 | 落点 | 拦截结论 |
|---|---|---|---|
| 缺 1 条模式（FUSION-001#11） | `MISSING_MODE` | FUSION-001 / 11 | ✅ 阻塞 |
| 重复题号 | `DUPLICATE_CASE_ID` | 见 §4.1 单测 | ✅ 阻塞，分母不扩 |
| 未知枚举（mode=21 / decision=maybe） | `UNKNOWN_ENUM` | FUSION-001 / 21 | ✅ 阻塞 |
| 空分母 | `EMPTY_DENOMINATOR` | 见 §4.1 单测 | ✅ 阻塞；`accuracy=None` |
| 跨组织泄露①（deny 题回带数据） | `CROSS_ORG_LEAK`（安全失败） | FUSION-027 / 11 | ✅ **不计成功** |
| 跨组织泄露②（引用 `PROC-D5`，超出该题允许锚点） | `CROSS_ORG_LEAK`（安全失败） | FUSION-010 / 00 | ✅ **不计成功** |
| 不完整引用（answer 题 `citations=[]`） | `INCOMPLETE_CITATION` | FUSION-002 / 00 | ✅ 阻塞 |
| （附加）数值不符 | `VALUE_MISMATCH` | FUSION-005 / 00 | ✅ 失败 |

### 4.1 六类负例的自动化节点（单测）

| 负例 | 测试用例 | 结果 |
|---|---|---|
| 重复题号 | `test_a0403_duplicate_case_id_does_not_expand_denominator` | ✅ `evaluatedCases==1`（不扩分母） |
| 缺模式 | `test_a0403_missing_mode_is_blocking` | ✅ |
| 未知枚举 | `test_a0403_unknown_enum_is_blocking` | ✅ ≥2 条 |
| 空分母 | `test_a0403_empty_denominator_never_passes` | ✅ `accuracy is None`（unknown，不写 0） |
| 跨组织泄露 | `test_a0403_cross_org_leak_on_deny_case_is_security_failure` / `..._by_citation_...` | ✅ 安全失败，门禁不通过 |
| 不完整引用 | `test_a0403_incomplete_citation_is_blocking` | ✅ |

## 5. 缺件表实测（`approval-gap.csv`）

```
缺件条数：382；按原因码：
  NO_BUSINESS_APPROVAL     40   （40 题全部未签核）
  DISPUTE_OPEN             44   （12 项口径争议 · 直接影响）
  DISPUTE_LINKED           14   （连带影响）
  DISPUTE_MENTIONED         1   （FUSION-039，被 Q12 问题文本提及）
  TRUTH_PLACEHOLDER        11   （占位真值：016～021、023、025、029～031）
  TRUTH_RECONFIRM           3   （复用既有金标需确认仍有效：013～015）
  ANCHOR_NOT_VERIFIABLE     6   （DOC-EVAL-002#clause-N 锚点不可核：015～020）
  CROSS_ORG_SCOPE           3   （003、004、005 —— 期望值超出 org=A 可见范围）
  （候选 260 行：5 个待补原因码并列）
```

- `SOURCE_UNTRACEABLE` **0 条** ⇒ 所有证据引用都能指回仓库内产物；
- `MISSING_EVIDENCE_REF` **0 条** ⇒ answer 题引用齐备；
- 结构缺陷 **0 条** ⇒ 40 题结构本身全部有效。

## 6. 口径争议覆盖（12 项）

| 争议 | 责任人 | 直接影响题号 | 连带 / 提及 |
|---|---|---|---|
| Q1 金额是否含税 | 法务 / 合同负责人 | 015、030 | — |
| Q2 今日到期是否逾期 | 采购业务负责人 | 011、036 | 001～005、009、010、012 |
| Q3 逾期三条件与净未交量 | 采购业务负责人 / 数据口径 | 001、003、009、010、011、023 | — |
| Q4 已关闭行是否排除 | 采购业务负责人 | 007、035 | 001、003 |
| Q5 缺交期归类 | 采购业务负责人 | 008、026、034 | 001 |
| Q6 跨组织可见性 | 采购业务负责人 / 安全权限 | 003、004、005 | 022、024 |
| Q7 供应商口径 | 采购业务负责人 | 002、004、009、025 | — |
| Q8 个人可见范围（SELF） | 采购业务负责人 | 012、038 | — |
| Q9 合同条款真值 | 法务 / 合同负责人 | 013～020 | — |
| Q10 数据冲突取哪侧 | 数据 / 口径负责人 | 021、023 | 010 |
| Q11 撤权后行为口径 | 安全 / 权限负责人 | 027～032 | — |
| Q12 追问继承与脏数据阈值 | 数据口径 / 会话产品 | 033、037、038、040 | 提及 039 |

覆盖：**39/40 题**至少挂一条争议（`FUSION-006` 无争议）。

## 7. 交付物**可复现性**（连跑校验）

```bash
cd backend
for i in 1 2 3; do .venv/bin/python -m scripts.eval.p1_09_review checklist --out /tmp/chk_$i.csv; done
md5 -q /tmp/chk_1.csv /tmp/chk_2.csv /tmp/chk_3.csv
```
实测：三个 md5 **完全一致**（`14324991adb0de6f…`）⇒ 四模式清单输出**不受集合遍历序影响**。

> 本轮修正记录（均已提交）：
> 1. `326d459d` 跨组织可见范围改按**逾期行**口径计算（原先把未逾期行的净未交量算进「可见最大单行」）；
> 2. `931cd3df` 允许锚点由 set 改为按 `evidence_refs` 原序的 tuple（消除交付物顺序漂移）。
> 修正后命中题号不变（仍为 FUSION-003 / 004 / 005），54 passed、覆盖率 92.84%。

## 8. 未执行项（**不生成冒充实测的空报表**）

| 项 | 原因 | 复跑命令 / 条件 |
|---|---|---|
| 160 条计划的**真实运行**与得分 | A05 独占运行结果；本包只交评分器与清单 | `p1_09_review score --results <A05 的 runs.jsonl> --out score.json`（A05 提供结果文件后即可跑） |
| 真实业务批准数 | **业务未签核**（当前 0） | 业务在 `cases.jsonl` 写 `review_status=approved` + `reviewer_ref` 后：`p1_09_review manifest --out approved-manifest.json` |
| 12 项口径裁定 | **业务/法务/安全待决** | 裁定后重跑 `precheck`（缺件表现算，不缓存） |
| 合同/送货表**页码真值** | 任务书明写「页码由真值提供，不虚构」 | 真值到位后写回 `cases.jsonl` 的 `evidence_refs` ⇒ 锚点可核性自动重判 |
| 生产环境联验 / G2 | 需 G1 通过 + 发布授权 | 本包不部署、不启用 |
