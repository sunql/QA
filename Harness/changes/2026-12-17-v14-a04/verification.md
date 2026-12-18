# A04 · V1.4 验证证据（逐命令 · 逐退出码）

```
工作包    A04 · V1.4（W1–3 · P1-09 增量）
分支      feat/v14-a04
基线      origin/main 55a8f2db
代码提交  30ca1938（feat(a04): A04 · V1.4 …）—— 未 push、未开 PR
执行日期  2026-12-18
测试库    qa_metadata_test_v14a04 @ localhost:5434（专用）
```

## 0. 环境别名与口径

| 别名 | 含义 |
|---|---|
| `WT` | `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v14-a04` |
| `TEST_DB` | `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14a04` |
| `ART` | `WT/Harness/changes/2026-12-17-v14-a04`（本目录） |
| `LOCK` | `python3 /tmp/qa_pytest_lock.py`（同机单 pytest 互斥） |
| 判定基准日 | `2026-12-18`（`--today`；缺省 = UTC 当天） |

```bash
cd $WT/backend
export DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14a04'
export TEST_DATABASE_URL="$DATABASE_URL"     # ⚠️ 必须单独一条 export（见 baseline.md §5）
export NEO4J_URI='bolt://localhost:7688'
export TEST_NEO4J_URI='bolt://localhost:7688'
```

## 1. 依赖与迁移

| # | 命令 | 退出码 | 实测 |
|---|---|---:|---|
| 1.1 | `cd $WT/backend && uv sync --frozen --extra dev` | 0 | 依赖装齐（含 `tiktoken 0.13.0` 等） |
| 1.2 | `uv run python -m alembic upgrade head` | 0 | 迁移到 **0218**（`evidence` 信封 + 计量挂执行号）⇒ **本包无 DDL、无新迁移** |
| 1.3 | `psql -h localhost -p 5434 -U qa_user -d postgres -c "CREATE DATABASE qa_metadata_test_v14a04"` | 0 | 专用库建成（此前不存在） |

## 2. 起始回归（任务书 §5 起始套件 + 回归）

| # | 命令 | 退出码 | 实测 |
|---|---|---:|---|
| 2.1 | `LOCK .venv/bin/python -m pytest -q -p no:randomly app/tests/unit/test_p1_09_cases.py app/tests/unit/test_p1_09_review_gate.py` | 0 | **71 passed**（#236 原样，未改其断言） |
| 2.2 | `LOCK … pytest -q -p no:randomly app/tests/unit/test_p1_09_cases.py app/tests/unit/test_p1_09_review_gate.py app/tests/unit/test_v14_a04_recompute.py` | 0 | **92 passed**（71 + 新增 21） |
| 2.3 | `LOCK … pytest -q -p no:randomly app/tests/unit/test_p1_09_cases.py app/tests/unit/test_p1_09_review_gate.py app/tests/unit/test_v14_a04_recompute.py app/tests/unit/test_v14_a05_main_record.py app/tests/integration/test_v14_a05_runner.py app/tests/integration/test_p103_v13_a03_samples.py app/tests/unit/test_test_db_url_guard.py` | 0 | **149 passed**（含 A05 两套、A03 样本集成、DB 守卫 R1–R4） |
| 2.4 | `.venv/bin/python -m scripts.eval.validate_cases --input scripts/eval/fixtures/fusion/cases.jsonl --expected-count 40 --plans …/plans.jsonl --roster …/roster.jsonl` | 0 | 题库契约 `fusion-case-v1`；40/40 结构有效；按域 12/8/6/6/4/4 |
| 2.5 | `git diff --check` | 0 | 无行尾空白 |

> **未跑全量 unit 套件**：仓内既有结论（全量 unit 不可作门禁，见
> `qa-system-unit-suite-not-a-gate`），本包只跑**受影响路径**。

## 3. 重算（A04.01–A04.04 产物）

| # | 命令 | 退出码 | 实测输出（要点） |
|---|---|---:|---|
| 3.1 | `p1_09_review --today 2026-12-18 precheck --out $ART/approval-gap.csv` | **3** | 题目总数 40；结构有效 40；按状态 `{candidate: 40}`；**业务已批准 0**；口径争议 **12 项**；缺件 **473** 行；结构缺陷 0；结论「**业务批准为空 ⇒ 正式集合阻塞**」 |
| 3.2 | `p1_09_review --today 2026-12-18 associate --out $ART/case-association.csv` | 0 | 逐题关联 **40 行**；模型维度：已绑定 **0** / 未绑定 **40** |
| 3.3 | `p1_09_review checklist --out $ART/four-mode-checklist.csv` | 0 | 四模式清单 **160 行**（40 题 × 4） |
| 3.4 | `p1_09_review actions --out $ART/action-replacements.csv --replacements-out $ART/action-replacements-pending.jsonl` | 0 | 执行形态分布 `{read_only: 34, state_setup: 6}`；**动作执行题 0** ⇒ 待送审替代题 **0 条**（空文件） |
| 3.5 | `p1_09_review --today 2026-12-18 sets --prerun-out $ART/prerun-set.csv --official-out $ART/official-set.json` | 0 | 预跑集 **40 题**（`official=false`）；正式计分集 **0 题**；排除 40 题，原因分布 `{not_approved: 40}` |
| 3.6 | `p1_09_review --today 2026-12-18 manifest --out $ART/approved-manifest.json --batch v14-a04-2026-12-18` | 0 | 业务已批准 **0**；已批准集合哈希 `e3b0c442…b855`；清单哈希 `6be3e5a4…8a139`；待补候选 **260**；批次号 `v14-a04-2026-12-18`；评分器版本 `fusion-scorer-v1.4.0`；预跑集 40 / 正式集 0 |

## 4. 重算后的缺件表摘要

| 项 | 值 |
|---|---|
| 总行数 | **473**（#236 基线 433 ＋ **+40** 模型维度未绑定） |
| 正式题缺件行 | 213（覆盖 **40/40** 题，每题每缺件一行） |
| 名册候选行 | 260（`CAND-0001`～`CAND-0260`，每题 1 行 6 个并列原因码） |

### 4.1 缺件码分布（正式题）

| 原因码 | 条数 | 覆盖题数 | 含义 | 责任 |
|---|---:|---:|---|---|
| `TRUTH_PENDING` | 51 | 37 | 来源真值待业务确认（D1～D7 模拟夹具 / `PERM-*` 制度口径 / `DOC-EVAL-001` 金标）＋ `FUSION-023` 口径待确认 | 采购 / 数据口径 / 法务 / 安全权限 |
| `DISPUTE_OPEN` | 44 | 36 | 口径争议**直接影响**本题 | 见 §4.3 |
| `NO_BUSINESS_APPROVAL` | 40 | 40 | **未经业务签核** | 采购业务负责人（分域） |
| `MODEL_REF_UNBOUND` | 40 | 40 | **未绑定模型版本**（V1.4 新增） | 发版 / 运行侧声明 |
| `DISPUTE_LINKED` | 14 | 10 | 争议**连带**影响 | 见 §4.3 |
| `TRUTH_PLACEHOLDER` | 11 | 11 | 期望值为**占位**，不得签署（审批册 §6.5 名单） | 采购 / 法务 |
| `ANCHOR_NOT_VERIFIABLE` | 6 | 6 | 锚点不可核（`DOC-EVAL-002#clause-N`） | 法务 / 合同负责人 |
| `CROSS_ORG_SCOPE` | 3 | 3 | 期望值**超出身份可见范围**（org=A 看不到 D5） | 采购业务 + 安全权限 |
| `TRUTH_RECONFIRM` | 3 | 3 | 复用既有金标，**需确认仍有效**（Q9） | 法务 / 合同负责人 |
| `DISPUTE_MENTIONED` | 1 | 1 | 争议文本提及本题（Q12 → `FUSION-039`） | 数据 / 口径负责人 |
| `SOURCE_UNTRACEABLE` | **0** | 0 | 引用无登记来源 | — |
| `MISSING_EVIDENCE_REF` | **0** | 0 | answer 题缺引用 | — |
| `REVIEW_CREDENTIAL_EXPIRED` / `REVIEW_VALIDITY_MISSING` / `SAMPLE_CHANGED_INVALIDATES_SIGNATURE` / `SAMPLE_FINGERPRINT_MISSING` | **0** | 0 | **已签核题**才有（当前 0 题已签核）⇒ 由合成夹具用例覆盖 | 业务签核人 |

### 4.2 责任人分布

| 责任人 | 条数 | 说明 |
|---|---:|---|
| `procurement-domain-owner` | 213（全部正式题缺件行） | 题库治理责任人（`cases.jsonl` 的 `owner` 字段） |
| 分域争议责任人（`dispute_owner` 列） | 逐条给出 | 法务 / 合同负责人、采购业务负责人、数据 / 口径负责人、安全 / 权限负责人、会话 / 追问产品负责人 |

### 4.3 12 项口径争议（责任与影响，重算后不变）

| 争议 | 责任人 | 直接影响 | 连带 / 提及 |
|---|---|---|---|
| Q1 金额口径是否含税 | 法务 / 合同负责人 | 015、030 | — |
| Q2 逾期起算点；今日到期是否算逾期 | 采购业务负责人 | 011、036 | 001、002、003、004、005、009、010、012 |
| Q3 逾期三条件与净未交量口径 | 采购业务 / 数据 / 口径负责人 | 001、003、009、010、011、023 | — |
| Q4 已关闭订单行是否排除 | 采购业务负责人 | 007、035 | 001、003 |
| Q5 缺承诺交期的归类 | 采购业务负责人 | 008、026、034 | 001 |
| Q6 跨组织可见性与全局汇总权限 | 采购业务 / 安全 / 权限负责人 | 003、004、005 | 022、024 |
| Q7 供应商口径（是否跨组织合并计） | 采购业务负责人 | 004、002、009、025 | — |
| Q8 采购员个人可见范围（SELF 谓词） | 采购业务负责人 | 012、038 | — |
| Q9 合同条款真值（016～020 占位；013～015 需确认） | 法务 / 合同负责人 | 013～020 | — |
| Q10 数据冲突以哪一侧为准 | 数据 / 口径负责人 | 021、023 | 010 |
| Q11 撤权后的行为口径 | 安全 / 权限负责人 | 027、028、029、030、031、032 | — |
| Q12 追问继承与脏数据阈值（1e6） | 数据 / 口径 / 会话 / 追问产品负责人 | 033、037、038、040 | 提及 039 |

**覆盖 39/40 题**（`FUSION-006` 无任何争议；`FUSION-039` 仅被 Q12 文本提及）。

## 5. 批准快照哈希

| 项 | 值 |
|---|---|
| `approvedCount` | **0** |
| `approvedCaseIds` | `[]` |
| `approvedSetSha256` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`（= `sha256(空串)`，**不写 0**） |
| `manifestSha256` | `6be3e5a4125bbff587014500ca019a82979c5204b63a31d88c7a52fa14d8a139` |
| 预跑集哈希 | `287e74c32b9ec4c0f76b657b6a4996180f32717c0ddca24c5990d42b3bc5ff51`（40 题） |
| 正式集哈希 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`（0 题，空集） |
| 批次号 | `v14-a04-2026-12-18` |
| 评分器版本 | `fusion-scorer-v1.4.0` |
| 样本指纹 | `e004c8193b4f1ce463b10450ba64225ebbbabbf2f667c20b7ced4d4e57dfa410`（与 A05 `fixture_hash` 同值） |
| 题库文件指纹 | `0e4dcf1cee53797367b03aaf429fbd0b45a0000100807e5e27b41da80845a649`（cases）/ `287282b8…`（roster）/ `f49d308d…`（plans） |

### 5.1 产物文件指纹（SHA-256 前 16 位）

| 文件 | sha256[:16] |
|---|---|
| `approval-gap.csv` | `6f748ecc813e2588` |
| `approved-manifest.json` | `83d5656191094c3c` |
| `case-association.csv` | `4b01d57a3941fcd2` |
| `four-mode-checklist.csv` | `ae91240b46c2c8e1` |
| `action-replacements.csv` | `330d364f0688e377` |
| `prerun-set.csv` | `107cdfa3c07f6d4e` |
| `official-set.json` | `fb1bcb6fda368b33` |

## 6. 与 A05（`run_fusion`）的对接验证

| # | 命令 | 退出码 | 实测 | 结论 |
|---|---|---:|---|---|
| 6.1 | `run_fusion plan --out slots.csv --batch v14a04-a05-check` | **0** | **160 行**主记录槽位（40 题 × 4 模式），`review_status=candidate`，`status=planned`，`main_record=missing` | ✅ **候选清单可被 A05 直接消费** |
| 6.2 | `run_fusion smoke --db-url $TEST_DATABASE_URL --modes 00 --samples D1,…,D7 --batch v14a04-a05-check` | **0** | **PASS 7 / FAIL 0 / BLOCKED 0**（D1 逾期 30、D2 今日不逾期、D3 结清、D4 单列异常、D5 A 组织不可见、D6 冲销后 30、D7 已关闭排除） | ✅ A04 夹具与 A05 运行器在当前 HEAD 仍逐项一致 |
| 6.3 | `p1_09_review score --results perfect-runs.jsonl --out score.json`（**160 条全满分**候选运行） | **3** | 官方集合 True；**题目数 0**；主记录 0；正确率 **None**；阻塞问题 1；门禁**不通过**；结论「无业务已签核题目（分母为空）⇒ 正式集合阻塞」 | ✅ **批准集为空 ⇒ 正式门禁仍拒绝**（满分也进不了正式分） |
| 6.4 | `p1_09_review score --results perfect-runs.jsonl --out score-prerun.json --allow-unapproved` | **3** | 官方集合 **False**；题目数 40；主记录 160；通过 160；正确率 1.0；门禁**不通过** | ✅ 候选预跑**永远不是正式结论**（exit 3） |
| 6.5 | A05 既有测试 `test_v14_a05_main_record.py` + `test_v14_a05_runner.py` | 0 | **34 passed** | ✅ 本包改动**未破坏** A05 |

> 6.3 / 6.4 的 `perfect-runs.jsonl` 为**合成满分结果**（按 `scoring.py` 的结果契约构造），
> 用于证明「即使结果完美，没有业务签核也进不了正式集合」。

## 7. 验收矩阵逐行判定

| 编号 | 条件与动作 | 前态 | 实际返回 | 副作用 | 判定 |
|---|---|---|---|---|---|
| A04-C01 | 未批准或缺来源 ⇒ 不计正式成绩 | 40 题全部 candidate | `score` exit 3 / `evaluatedCases=0` / `accuracy=None` / 门禁不过 | 无（只读） | **PASS** |
| A04-C02 | 替换题未重签 ⇒ 审批无效 | 替题 `candidate` | 正式集排除原因 `not_approved` | 无 | **PASS** |
| A04-C03 | 40 个不同有效题号可冻结；160 条计划仍不算执行 | 40 唯一题号；160 行 `planned` | 清单 160 行，`plan_status=planned`、`main_record=missing`（**实跑数 = 0**） | 无 | **PASS** |
| A04-C04 | 模型或数据版本变化 ⇒ 生成新批次并核验批准适用性 | 旧批次结论 | `approvalApplicability` 判 `model_not_in_batch` / `sample_changed` / `data_version_not_in_batch` | 无 | **PASS** |

## 8. 负例（保留，不隐藏）

| # | 负例 | 期望 | 实测 |
|---|---|---|---|
| 8.1 | 重复题号 | 结构缺陷、**分母不扩** | `DUPLICATE_CASE_ID`；预跑集 2 行重复输入 ⇒ 只进 1 行 ✅ |
| 8.2 | 合同条款只读题被误判为动作题 | 不得误判 | `FUSION-014` / `FUSION-018` 判为 `read_only` ✅（裸名词标记已改为短语） |
| 8.3 | 满分候选运行被当成正式结论 | 必须拒绝 | exit 3、`official=false`/`evaluatedCases=0` ✅ |
| 8.4 | 已签核但凭据过期 | 进缺件表 | `REVIEW_CREDENTIAL_EXPIRED` ✅（合成夹具） |
| 8.5 | 已签核但样本变更 | 进缺件表 | `SAMPLE_CHANGED_INVALIDATES_SIGNATURE` ✅（合成夹具） |
| 8.6 | 取不到当前样本指纹 | **unknown**，既不放行也不判失效 | `SAMPLE_FINGERPRINT_UNKNOWN` ✅ |

## 9. 隔离纪律自查

| 项 | 结论 |
|---|---|
| 是否连过 `qa_metadata` / `qa_metadata_test` | **是，一次**（首次测试误用空 `TEST_DATABASE_URL` ⇒ 库名被改写）；`alembic` 在**第一步即失败**（`Can't locate revision identified by '0159'`），**未执行任何 DDL**，该库未被改动。修正后全部命令用 `qa_metadata_test_v14a04` |
| 是否清理/连接其它线的 `qa_metadata_test_v14*` | **否**（`qa_metadata_test_v14d01` 未触碰） |
| 是否替业务签核 | **否**（`review_status` / `reviewer_ref` 只读；替题恒 `candidate`） |
| 是否部署生产 / 外发 / 写 ERP | **否**（纯离线模块，无网络写） |
| 是否 push / 开 PR | **否**（分支 `feat/v14-a04`，提交 `30ca1938` 留在本地） |
| 是否重建 300 题名册 | **否**（`roster.jsonl` sha256 与 #236 一致） |
| 样本是否只读 | **是**（D1～D7 夹具只读；A05 冒烟只跑只读 SELECT） |
