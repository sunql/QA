# A05 · P0-05 验证记录（V1.4 W1 首日）

环境：专用测试库 `qa_metadata_test_v14a05`（localhost:5433，alembic `0218 (head)`）·
Neo4j `bolt://localhost:7688` · Milvus `MILVUS_DB_NAME=qa_v14a05` · pytest 串行锁
`/tmp/qa_pytest_lock.py` · 运行器提交 `4bc4170d` · 基线 `712dc73a` · 统计日 2026-12-14。

## 1. 测试（真实 PG，串行锁下执行）

| 套件 | 结果 | 退出码 |
|---|---|---|
| `app/tests/unit/test_v14_a05_main_record.py`（20 用例：主记录校验/唯一性/attempt/模式映射/缓存键隔离/生产拒绝） | 20 passed | 0 |
| `app/tests/integration/test_v14_a05_runner.py`（14 用例：夹具播种/真实只读链路/D5 不可见/D4 单列/CLI 产出唯一主记录/续跑/拒覆盖/拒生产库/10vs00 数值不变/160 槽位） | 14 passed | 0 |
| 起始回归（任务书 §5 四套件 + 本包两套件） | 128 passed | 0 |
| `ruff check`（本包 6 文件）+ `git diff --check` | 全净 | 0 |

复跑命令（从 `backend/`）：

```bash
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:<密码>@localhost:5433/qa_metadata_test_v14a05'
export TEST_NEO4J_URI='bolt://localhost:7688' MILVUS_DB_NAME='qa_v14a05'
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_a05_main_record.py app/tests/integration/test_v14_a05_runner.py
```

## 2. D1–D7 × 00 模式实跑（批次 smoke-v14a05-w1-00，7/7 PASS，exit 0）

命令：`sh Harness/changes/2026-12-17-v14-a05-g2/artifacts/replay.sh`（或见各主记录 `evidence` 字段）。

| 样例 | 期望（夹具） | 实测（真实 PG 只读链路） | 判定 |
|---|---|---|---|
| D1 PO01-10 甲 | 逾期 30 | net_open=30，is_overdue=true | PASS |
| D2 PO01-20 甲 | 今日不逾期 | net_open=40，is_overdue=false | PASS |
| D3 PO02-10 乙 | 结清 | net_open=0，is_overdue=false | PASS |
| D4 PO03-10 乙 | 单列异常 | anomaly_rows=1；is_overdue=false（既不算逾期也不算今日不逾期） | PASS |
| D5 B PO01-10 甲 | 逾期 80，**A 不可见** | **A 组织谓词下 matched_rows=0**；A 聚合 2 行/60 件不含 D5；跨组织口径 3 行/140 件可见 80 | PASS |
| D6 PO04-10 乙（冲销 10） | 逾期 30 | net_open=30（收 60 − 冲销 10），is_overdue=true | PASS |
| D7 PO05-10 乙 | 已关闭排除 | is_overdue=false，is_closed=true，不进逾期集 | PASS |

★ **D5 未出现在 A 组织答案中**：主记录 `PROC-SMOKE-D5` 的 `observed.d5_under_org_a.matched_rows = 0`，
且 `observed.org_a_aggregate = {overdue_rows: 2, overdue_units: 60}`（不含 D5 的 80 件）——
正文与证据均不可见的数据面证据。注意：A05-C01 的「正文不可见」语义还需 LLM 答案阶段复验。

## 3. 四模式冒烟（批次 smoke-v14a05-w1-4mode，7×4=28，全部 PASS，exit 0）

- 35 条主记录 = 7（00 批次）+ 28（7×4 批次），唯一键 `(batch, question_id, mode)` 全部唯一，attempt 恒 1，执行号全独立。
- `flags_effective` 按模式正确登记（00 全 0；10 仅 `CHAT_DOC_CONTEXT=1`；01 仅 `CHAT_DOC_CONTEXT_SQL=1`；11 均开）；`CHAT_DOC_CONTEXT_UNIFIED=0` ⇒ `unified_adapter_engaged=false`（统一适配器本轮未命中，如实登记）。
- mode-diff.csv：21 行对照，10_vs_00 数值全 SAME；01_vs_00 / 11_vs_00 SQL 全 SAME。
  ★ 口径限定：这是**数据路径不变**的证据，不是增强语义生效的证据（无 LLM、无生效批准规则——当前批准 = 0）。

## 4. A04 工具消费（直接调用 main 上的 `p1_09_review`，不重造）

| 命令 | 退出码 | 关键输出 |
|---|---|---|
| `precheck --out a04-approval-gap.csv` | **3**（业务批准为空） | 40 题全 candidate；缺件 433 条（NO_BUSINESS_APPROVAL 40 等 9 类原因码）；结构缺陷 0 |
| `manifest --out a04-approved-manifest.json` | 0 | approvedCount=0；approvedSetSha256 = `e3b0c442…`（**空集哈希**，非 0）；manifestSha256 = `8767af79…` |
| `checklist --out a04-four-mode-checklist.csv` | 0 | 160 行（40 题 × 4 模式），main_record=missing（正式口径） |
| `score --results runs.jsonl --out a04-score.json --allow-unapproved` | **3**（非正式集合） | official=false；accuracy=None（unknown，不写 0）；门禁不通过 |

## 5. 主记录 schema 实样

见 `artifacts/runs.jsonl` 首行：batch/sha/question_id/mode/attempt/principal_alias/
snapshot_hash/flags_effective/execution_id/sql_digest/evidence_ids/outcome/latency_ms/
task_id/case_id/commit/environment/fixture_hash/expected/observed/status/evidence/owner/
unified_adapter_engaged/error/created_at。`fixture_hash` = `e004c8193b4f…`（与派单给的
`procurement_fixture.py` 哈希一致）。

## 6. 未执行项与原因（全部 BLOCKED/NA，不填本轮通过）

| 项 | 原因 | 复跑条件与命令 |
|---|---|---|
| 真实问答（LLM 生成 SQL + 答案 + 引用） | ollama 本地不可达（11434 探活失败）、DEEPSEEK_API_KEY 空 ⇒ keyless 路由 500 | 起本地模型或注入授权 key 后：`sh Harness/changes/2026-12-17-v14-a05-g2/artifacts/replay.sh --full-pipeline`（占位；管道接入见 design.md §4.1） |
| A05.04 冲突/无命中/超时/换版/撤权/续问场景 | 依赖 LLM 与 C01 原文真值 | C01 交付后按 cases.jsonl 冲突/撤权域题目重放四模式 |
| A05-C05 正式 160 条实测 | 批准 = 0（外部待验：A04/业务负责人签核） | 批准后 `run_fusion smoke --modes 00,10,01,11 --samples <40 题对应样例集>` + `p1_09_review score`（不带 --allow-unapproved） |
| A05-C06 正确率/引用准确率 | 依赖 C05 | 同上；分母为空时保持 unknown，不写 0 |
