# C01 · PDF 真实语料与超时恢复 —— 验证记录（verification）

> 2026-12-18 · 分支 `feat/v14-c01`（基点 `origin/main` @ `712dc73a`）
> 工作区 `.worktrees/v14-c01` · 专用测试库 `qa_metadata_test_v14c01`（localhost:5433，alembic head `0218`）
> `TEST_NEO4J_URI=bolt://localhost:7688` · `MILVUS_DB_NAME=qa_v14c01`（本包不写 Milvus、不 drop 任何集合）
> 真实引擎 `qa-parse-engine`（共享栈 Paddle sidecar，只调用、不重配、不重启）

## 1. 环境与隔离

| 项 | 值 | 核对 |
|---|---|---|
| 测试库 | `qa_metadata_test_v14c01`（5433） | `alembic upgrade head` ⇒ head `0218`；**未触碰** `qa_metadata` / `qa_metadata_test` / 其他 `qa_metadata_test_v14*` |
| Milvus | `MILVUS_DB_NAME=qa_v14c01` | 本包**不写** Milvus（无向量写入）；未 drop `default` 库任何集合 |
| Neo4j | `bolt://localhost:7688`（`qa-neo4j-test`） | 未连 7687 |
| 业务源 | 未连接（无业务库依赖） | — |
| 生产 | 未部署、未发布、未代签 | 真实副本 = 仓库既有提交 `17a67abd` 的两份产品材料（非业务件） |

## 2. 实测命令与退出码（逐条）

### 2.0 依赖与库

```bash
cd backend && uv sync --frozen --extra dev          # 退出码 0
cd backend && uv run alembic upgrade head           # 退出码 0（head 0218，无新迁移）
```

### 2.1 起始回归（任务书 §5 套件，改动前基线）

```bash
cd backend && TEST_DATABASE_URL=... TEST_NEO4J_URI=bolt://localhost:7688 \
  NEO4J_URI=bolt://localhost:7688 MILVUS_DB_NAME=qa_v14c01 MILVUS_TEST_DB_NAME=qa_v14c01 \
  APP_ENV=test python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_document_parser_routing.py app/tests/unit/test_document_parser.py \
  app/tests/integration/test_p0_03_acceptance.py app/tests/integration/test_page_routing.py \
  app/tests/unit/test_pdf_page_status.py app/tests/unit/test_pdf_region_corpus.py \
  app/tests/unit/test_pdf_region_retry.py app/tests/unit/test_pdf_table_recovery.py
# ⇒ **95 passed**（退出码 0）
```

### 2.2 TDD 红绿（V1.4 新增 3 个测试文件，15 例）

```bash
# RED（实现前）：test_v14_c01_a05_truth.py 收集错误（模块缺失）；
#               test_v14_c01_timeout.py 3 failed（批量调用 + 整档预算现状）；
#               test_v14_c01_table_guards.py 3 failed + 1 收集错误
cd backend && uv run pytest -q -p no:randomly \
  app/tests/unit/test_v14_c01_a05_truth.py \
  app/tests/unit/test_v14_c01_timeout.py \
  app/tests/unit/test_v14_c01_table_guards.py
# GREEN（实现后）：⇒ **15 passed**（退出码 0）
```

### 2.3 全量 C01 家族回归（改动后）

```bash
cd backend && TEST_DATABASE_URL=... TEST_NEO4J_URI=bolt://localhost:7688 \
  NEO4J_URI=bolt://localhost:7688 MILVUS_DB_NAME=qa_v14c01 MILVUS_TEST_DB_NAME=qa_v14c01 \
  APP_ENV=test python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_document_parser_routing.py app/tests/unit/test_document_parser.py \
  app/tests/integration/test_p0_03_acceptance.py app/tests/integration/test_page_routing.py \
  app/tests/unit/test_pdf_page_status.py app/tests/unit/test_pdf_region_corpus.py \
  app/tests/unit/test_pdf_region_retry.py app/tests/unit/test_pdf_table_recovery.py \
  app/tests/unit/test_document_region_service.py app/tests/unit/test_pdf_region_router.py \
  app/tests/unit/test_pdf_region_crop.py \
  app/tests/unit/test_v14_c01_a05_truth.py app/tests/unit/test_v14_c01_timeout.py \
  app/tests/unit/test_v14_c01_table_guards.py
# ⇒ **146 passed**（退出码 0；起始 95 + 新增 15 + 路由/区域/裁剪回归 36）
```

### 2.4 真实副本实跑（修复前，定位三类误检）

```bash
docker run --rm --network qa-system_default \
  -v "$WT/backend/app:/app/app" -v "$WT/backend/scripts:/app/scripts" \
  -v /tmp/v14c01/realcorpus:/tmp/realcorpus:ro -v /tmp/v14c01/run/real:/tmp/out \
  -e PARSE_ENGINE_URL=http://qa-parse-engine:8100 -e PARSE_ENGINE_NAME=paddle -e PARSE_DPI=150 \
  -e PARSE_PAGE_TIMEOUT_S=180 -e PARSE_DOC_TIMEOUT_S=600 -e PARSE_MAX_PAGES=400 \
  qa-backend:offline python -m scripts.eval.run_pdf_region_eval \
  --corpus /tmp/realcorpus --out /tmp/out/parsed.json \
  --baseline-out /tmp/out/parsed-baseline.json --page-diff /tmp/out/page-diff.csv
# ⇒ 退出码 0；「样本 2 份」「基线 2 份」「页差异 20 行（变化 16 行）」
# 发现：宣传册 p1/p3/p4 整页进 1 列大表、p2 卡片网格错序；手册跨页合并 4 对
```

### 2.5 修复后复跑（候选版最终证据）

```bash
# 同命令 ⇒ /tmp/v14c01/run/real2
# ⇒ 退出码 0；「页差异 20 行（变化 12 行）」
# 宣传册 4 页：tables=0、chars 与旧版基线逐页相等（497/847/721/294）
# 手册：真跨页续表保持合并（p8/p9、p13/p14、p14/p15）；20/20 页 status=complete
```

### 2.6 超时注入演练（真实引擎，C01-C04）

```bash
docker run --rm --network qa-system_default \
  -v "$WT/backend/app:/app/app" -v /tmp/v14c01/drill:/tmp/drill:ro \
  -v /tmp/v14c01/corpus/pdf_region_corpus:/tmp/corpus:ro \
  -e PARSE_ENGINE_URL=http://qa-parse-engine:8100 \
  qa-backend:offline python /tmp/drill/timeout_drill.py
# ⇒ 见 §3.3 实际行为结论
```

### 2.7 合成集同批新旧对照 + 分组质量 + 逐格核对

```bash
docker run --rm --network qa-system_default ... \
  python -m scripts.eval.run_pdf_region_eval --corpus /tmp/corpus \
  --out /tmp/out/parsed.json --baseline-out /tmp/out/parsed-baseline.json \
  --page-diff /tmp/out/page-diff.csv
# ⇒ 见 quality-report.md

cd backend && uv run python -m scripts.eval.pdf_region_group_metrics \
  --manifest /tmp/v14c01/corpus/pdf_region_corpus/manifest.csv \
  --truth /tmp/v14c01/corpus/pdf_region_corpus/truth.json \
  --parsed /tmp/v14c01/run/syn/parsed.json \
  --out Harness/changes/2026-12-17-v14-c01/quality-report.md \
  --cells Harness/changes/2026-12-17-v14-c01/cells.jsonl
# ⇒ 退出码 0
```

### 2.8 A05 原文真值交付物

```bash
cd backend && uv run python -m scripts.eval.a05_page_region_truth \
  --synthetic-corpus /tmp/v14c01/corpus/pdf_region_corpus \
  --real ../宣传册-QA-System商业介绍.pdf ../系统简介.pdf \
  --out Harness/changes/2026-12-17-v14-c01/a05-truth/a05_page_region_truth.json
# ⇒ 退出码 0；「真值样本 32 份（synthetic 30 + real_copy 2）」
```

### 2.9 静态检查

```bash
cd backend && uv run ruff check app/services/document_region_service.py \
  app/services/pdf_table_recovery.py app/services/document_parser_routing.py \
  scripts/eval/a05_page_region_truth.py \
  app/tests/unit/test_v14_c01_a05_truth.py app/tests/unit/test_v14_c01_timeout.py \
  app/tests/unit/test_v14_c01_table_guards.py
# ⇒ All checks passed（退出码 0）
git diff --check   # 干净（退出码 0）
```

## 3. 实际行为结论

### 3.1 超时恢复（C01.03 / C01-C04）——见 summary.md §3（实测回填）

### 3.2 页状态与静默丢页（C01-C02）

- 真实副本 20/20 页 `status=complete`（页状态覆盖 100%，缺证据页 0）；
- 合成集 54/54 页状态覆盖 100%（同 V1.3 口径，本轮复跑确认）。

### 3.3 超时演练实测（真实引擎，client 注入 `pageTimeoutS=1`）

样本 `P003-mixed-01`，2 个区域目标（page=1/2，同一标注框）。完整输出：
`parsed-artifacts/timeout-drill.log`。

| 步骤 | 动作 | 实测 |
|---|---|---|
| A | 正常区域 OCR（pageTimeoutS=180） | 2/2 区域成功，各 1 块；elapsed 42.1s（sidecar 刚跑完基线批，处于高负载） |
| B | 超时注入重试：previous=全部失败，`pageTimeoutS=1` | **每个失败区域各一次独立引擎调用**（共 2 次调用）；单页读超时 = 2×pageTimeoutS ⇒ 两次调用都在 ~2s 处 ReadTimeout ⇒ 每个区域**显式 `error`**（`region retry skipped: … ReadTimeout`）、blocks=0；elapsed 4.0s（2 次 × ~2s）—— **单区域超时不拖垮其余区域**（第 2 次调用照常发出） |
| C | 成功区域不重写：previous 保留区域 1 成功 | **只重发失败区域**：outcomes=1（= targets−1），区域 1 的成功块原样保留（未重发、未重写）；区域 2 显式 error；elapsed 2.0s |

**结论（对照任务书 C01.03 / 验收 C01-C04）**：
- **已成功页/区域不重写** ✓（步骤 C：成功区域零重发）；
- **失败页可见** ✓（步骤 B/C：超时区域显式 `error`，页状态链照常标 `partial`，不静默）；
- **原始坐标不丢** ✓（单测 `test_retry_blocks_keep_original_page_coordinates` 锁定 bbox 落回原页目标框；步骤 A 的正常区域块带原页归一化 bbox）；
- **单页超时不拖垮整档** ✓（页级预算 2×pageTimeoutS 封顶每次重试；步骤 B 的 4.0s 总耗时证明预算按区域数线性有界）。

**同批新旧对照（合成集，修复后候选 vs 关闭表格恢复基线）**：54 行中变化 12 行，
全部在 `table` 组（表格恢复替换文字块所致），`text`/`scan`/`mixed`/`drawing` 全部
`same` ⇒ V1.3 守卫对非表格路径**零行为变化**；分组质量 = text/scan/table/drawing
1.0000、mixed 0.9989（≥95% 门槛），逐格核对 132 格（`quality-report-synthetic.md` /
`cells.jsonl`），与 V1.3 基线逐组持平（无回归）。

## 4. 未执行 / 外部待验

见 tasks.md §3。
