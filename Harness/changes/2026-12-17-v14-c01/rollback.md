# C01 · PDF 真实语料与超时恢复 —— 回退（rollback）

> 2026-12-18 · 分支 `feat/v14-c01` · 基点 `origin/main` @ `712dc73a`

## 1. 改动清单与回退单元

| 提交 | 改动 | 回退方式 |
|---|---|---|
| `a2b25250` | `document_region_service.retryFailedRegions`（页级超时 + 逐区域降级）；`scripts/eval/a05_page_region_truth.py`（新，交付脚本）；2 个测试文件 | revert 该提交；脚本为纯增量（无调用方），回退无副作用 |
| `84502886` | `pdf_table_recovery.py`（`MIN_TABLE_COLUMNS` 1→2 + 合并相邻页约束 + `pageTablesHaveHeader`）；`document_parser_routing.py`（页级表头守卫）；1 个测试文件 | revert 该提交，恢复 V1.3 行为 |

**开关回退**：`PARSE_TABLE_RECOVERY_ENABLED=false` 可在**不改代码**的情况下
关闭表格恢复（回到纯文字层），表头守卫/列数防线随开关一起失效 ⇒
候选版在真实版式上的行为退回 V1.3 之前的文字层基线（本包 real2 实跑已验证
该基线在两份真实副本上内容零丢失）。

## 2. 版本指针回退（B01 职责，本包不越界）

两版文件（候选 = 新策略产物、基线 = 关闭表格恢复产物）随 `parsed.json` /
`parsed-baseline.json` / `page-diff.csv` 交 B01 隔离发布。回退 =
B01 恢复版本指针到基线构建；**失败页标识与原始材料保留**（页状态四态
落在逐页证据里，不随指针回退丢失）。

## 3. 回退验证清单

1. `git revert 84502886 a2b25250` 后跑 C01 家族回归：
   ```bash
   cd backend && TEST_NEO4J_URI=bolt://localhost:7688 NEO4J_URI=bolt://localhost:7688 \
     MILVUS_DB_NAME=qa_v14c01 MILVUS_TEST_DB_NAME=qa_v14c01 APP_ENV=test \
     python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
     app/tests/unit/test_pdf_table_recovery.py app/tests/unit/test_document_parser_routing.py \
     app/tests/unit/test_document_region_service.py app/tests/unit/test_pdf_region_retry.py
   ```
   （revert 后 `test_v14_c01_table_guards.py` 会红 —— 它锁的是新行为，
   随 revert 一并删除即可。）
2. 真实副本复跑（回退确认 = 宣传册 p1/p3/p4 重新出现 1 列大表、p2 顺序反转）：
   ```bash
   docker run --rm --network qa-system_default \
     -v "$PWD/backend/app:/app/app" -v "$PWD/backend/scripts:/app/scripts" \
     -v /tmp/v14c01/realcorpus:/tmp/realcorpus:ro -v /tmp/v14c01/run/rollback:/tmp/out \
     -e PARSE_ENGINE_URL=http://qa-parse-engine:8100 -e PARSE_ENGINE_NAME=paddle \
     -e PARSE_DPI=150 -e PARSE_PAGE_TIMEOUT_S=180 -e PARSE_DOC_TIMEOUT_S=600 \
     -e PARSE_MAX_PAGES=400 \
     qa-backend:offline python -m scripts.eval.run_pdf_region_eval \
     --corpus /tmp/realcorpus --out /tmp/out/parsed.json
   ```
3. 重试路径回退确认 = `test_pdf_region_retry.py`（V1.3 批量语义）转绿。

## 4. 风险与保留

- 两处修复都是**保守方向**（少产表、少合并）⇒ 回退风险集中在
  「真实业务表被守卫误伤」：`pageTablesHaveHeader` 会把「真表但表头行
  检测失败（首行有合并格空格）」的页退回文字层 —— 内容不丢，结构降级。
  若业务件出现该形态，用 `--baseline-out` 对照确认后按页登记，不动守卫。
- 页级超时把重试预算从 600s 收窄到 2×pageTimeoutS：若 sidecar 冷启动
  超过页级预算，重试会失败（显式 error，页状态 partial 可见）⇒
  可用 `PARSE_PAGE_TIMEOUT_S` 调大，无需改代码。
