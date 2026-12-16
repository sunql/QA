# C01 · P0-03 PDF 表格恢复与混排验证 —— 验证记录（verification）

> 2026-12-16 · 分支 `feat/v13-c01-p0-03`（基点 `origin/main` @ `3271b723`）
> 工作区 `.worktrees/v13-c01` · 专用测试库 `qa_metadata_test_v13c01`（localhost:5433，alembic head `0216`）
> `TEST_NEO4J_URI=bolt://localhost:7688` · `MILVUS_DB_NAME=qa_v13c01`
> 真实引擎：`qa-parse-engine`（镜像 `qa-parse-engine:latest`，digest `sha256:bace6790…`，paddleocr 3.7.0，
> `PARSE_DPI=150` / `PARSE_PAGE_TIMEOUT_S=180` / `PARSE_DOC_TIMEOUT_S=600` / `PARSE_MAX_PAGES=400`）

## 1. 环境与隔离

| 项 | 值 | 核对 |
|---|---|---|
| 测试库 | `qa_metadata_test_v13c01` | `alembic upgrade head` ⇒ head `0216`；**未触碰** `qa_metadata` / `qa_metadata_test` / `qa_metadata_test_v13a01` / `_v13b01` / `_v13d01` |
| Milvus | `MILVUS_DB_NAME=qa_v13c01` | 本包**不写** Milvus；未 drop `default` 库任何集合 |
| Neo4j | `bolt://localhost:7688`（`qa-neo4j-test`） | 未连 7687 生产实例 |
| 业务源 | 本地 THBI Oracle | **只读**；本包**未连**业务库 |
| 生产 | 未部署、未发布、未外发 | 截图只来自**合成语料**（脚本对 `corpus_kind != synthetic` 直接跳过） |

## 2. 实测命令与退出码（逐条）

```bash
# 0) 依赖与库
cd backend && uv sync --frozen --extra dev                 # 退出码 0
cd backend && uv run alembic upgrade head                  # 退出码 0（head 0216）

# 1) 单元测试（13 个 PDF 相关文件；**串行**：等同机另一条线的 pytest 结束后再跑）
cd backend && \
  TEST_NEO4J_URI=bolt://localhost:7688 NEO4J_URI=bolt://localhost:7688 \
  MILVUS_DB_NAME=qa_v13c01 MILVUS_TEST_DB_NAME=qa_v13c01 APP_ENV=test \
  uv run pytest -q -p no:randomly \
  app/tests/unit/test_document_parser_routing.py \
  app/tests/unit/test_document_parser.py \
  app/tests/unit/test_document_region_service.py \
  app/tests/unit/test_table_dual_representation.py \
  app/tests/unit/test_boilerplate.py \
  app/tests/unit/test_chunk_splitter.py \
  app/tests/unit/test_parse_engine_config.py \
  app/tests/unit/test_pdf_region_router.py \
  app/tests/unit/test_pdf_region_crop.py \
  app/tests/unit/test_pdf_region_corpus.py \
  app/tests/unit/test_pdf_table_recovery.py \
  app/tests/unit/test_pdf_page_status.py \
  app/tests/unit/test_pdf_region_retry.py
# ⇒ **154 passed** in 82.71s（退出码 0）

# 2) 集成验收（真实 PG + 真实 API 链路 + stub 引擎）
cd backend && \
  TEST_NEO4J_URI=bolt://localhost:7688 NEO4J_URI=bolt://localhost:7688 \
  MILVUS_DB_NAME=qa_v13c01 MILVUS_TEST_DB_NAME=qa_v13c01 APP_ENV=test \
  uv run pytest -q -p no:randomly app/tests/integration/test_p0_03_acceptance.py
# ⇒ **13 passed** in 8.71s（退出码 0）

# 3) 语料构建（30 份 / 54 页，字节可复现）
cd backend && uv run python -m scripts.eval.pdf_region_corpus --out /tmp/p003v3
# ⇒ 退出码 0

# 4) 真实引擎实跑（**必须在 qa-system_default 网络内** —— 宿主不可达 sidecar 端口）
WT=<worktree>
docker run --rm --network qa-system_default \
  -v "$WT/backend/app:/app/app" -v "$WT/backend/scripts:/app/scripts" \
  -v "/tmp/p003v3/pdf_region_corpus:/tmp/corpus:ro" -v "/tmp/p003run/out:/tmp/out" \
  -e PARSE_ENGINE_URL=http://qa-parse-engine:8100 -e PARSE_ENGINE_NAME=paddle -e PARSE_DPI=150 \
  qa-backend:offline python -m scripts.eval.run_pdf_region_eval \
  --corpus /tmp/corpus --out /tmp/out/parsed.json \
  --baseline-out /tmp/out/parsed-baseline.json --page-diff /tmp/out/page-diff.csv
# ⇒ 退出码 0；输出：「样本 30 份（新策略）」「基线（旧策略）30 份」「页差异 54 行（变化 12 行）」

# 5) 分组质量报告 + 逐格核对
cd backend && uv run python -m scripts.eval.pdf_region_group_metrics \
  --manifest /tmp/p003v3/pdf_region_corpus/manifest.csv \
  --truth /tmp/p003v3/pdf_region_corpus/truth.json \
  --parsed /tmp/p003run/out/parsed.json \
  --out /tmp/p003run/out/quality-report.md --cells /tmp/p003run/out/cells.jsonl
# ⇒ 退出码 0；「逐格核对 132 格」
# 复核（2026-12-16 二次重跑）：`--out /tmp/c01check/...` 后 diff 归档
# quality-report.md / cells.jsonl ⇒ **逐字节一致**（退出码 0）

# 6) 脱敏定位截图
cd backend && uv run python -m scripts.eval.pdf_region_screenshots \
  --corpus /tmp/p003v3/pdf_region_corpus --parsed /tmp/p003run/out/parsed.json \
  --out /tmp/p003run/out/screenshots --limit 6
# ⇒ 退出码 0；「截图 9 条」

# 7) 静态检查（只针对本包改动文件，共 17 个文件）
cd backend && uv run ruff check \
  app/services/document_parser_routing.py app/services/document_region_service.py \
  app/services/pdf_page_status.py app/services/pdf_table_recovery.py app/config.py \
  app/tests/integration/test_p0_03_acceptance.py app/tests/unit/test_pdf_page_status.py \
  app/tests/unit/test_pdf_region_corpus.py app/tests/unit/test_pdf_region_retry.py \
  app/tests/unit/test_pdf_table_recovery.py \
  scripts/eval/pdf_region_corpus.py scripts/eval/pdf_region_group_metrics.py \
  scripts/eval/pdf_region_samples.py scripts/eval/pdf_region_truth.py \
  scripts/eval/run_pdf_region_eval.py scripts/eval/pdf_region_metrics.py \
  scripts/eval/pdf_region_screenshots.py
# ⇒ All checks passed（退出码 0；修复了 acceptance 用例 3 处既有 lint 告警）
```

**收尾修正（并入提交 `35731574`）**
- `document_parser_routing`：表格恢复**先于**区域 OCR（避免表格替换区间吞掉追加在块流末尾的区域块）；
  无文字层页跳过表格恢复（避免丢引擎块）；
- `pdf_region_metrics`：兼容读取 truth v2（`flatText` 作分母）；
- `pdf_region_samples`：扫描页真值正文置空，内容只记区域 ⇒ 不重复计分母；
- `pdf_region_screenshots.py`：新增脱敏截图脚本（只允许 `corpus_kind=synthetic`）；
- 新增 2 个回归用例 ⇒ 单测数由 153 → **154**。

> ⚠️ 本包**未**跑全量回归（仓内 unit 全量会挂 IO，见既有记忆「全量 unit 不可门禁」）；
> 回归由 CI 承担。本包改动集中在 PDF 专用模块 + 一个配置开关。

## 3. 质量结论（**逐组，如实**）

### 3.1 文字线（1 − Σ编辑距离 / Σ真值字符数；门槛 95%）

| 组 | 真值来源 | 页数 | 真值字符 | 加权准确率 | 状态覆盖 | 静默丢页 | 空真值页 | 对 95% 门槛 |
|---|---|---:|---:|---:|---:|---:|---:|---|
| text 纯文字 | synthetic | 12 | 768 | **1.0000** | 100.0% | 0 | 0 | ✅ |
| scan 纯扫描 | synthetic | 12 | 678 | **1.0000** | 100.0% | 0 | 0 | ✅ |
| mixed 图文混排 | synthetic | 12 | 948 | **0.9989** | 100.0% | 0 | 0 | ✅ |
| table 跨页表格 | synthetic | 12 | 612 | **1.0000** | 100.0% | 0 | 0 | ✅ |
| drawing 图纸批注 | synthetic | 6 | 330 | **1.0000** | 100.0% | 0 | 0 | ✅ |
| **合计** | synthetic | **54** | 3336 | **0.9997** | **100.0%** | **0** | 0 | — |

- **页面状态覆盖 100%**、**静默丢页 0**、空真值页 0 ⇒ V13-01 的两条硬指标达标；
- 唯一非满分页：`P003-mixed-02` 第 1 页，区域 OCR 把 `TON` 读成 `TN`（**1 个字符**）
  ⇒ 该页 0.9873；这是**真实 OCR 误差**，不是构造噪声；
- ⚠️ **口径声明**：全部为**合成件**（真值由构造产生）⇒ 这是**回归基线**，
  **不代表业务准确率**。真实业务准确率需**授权脱敏业务集 + 人工标注真值**
  （本轮缺 ⇒ 见 `tasks.md` L1）。**不得据此对业务宣称 99.98%。**

### 3.2 结构线（表格逐表核对 —— 不以文字分数替代）

| 项 | 结果 |
|---|---|
| 逻辑表 | **12** 张（6 份样本 × 跨页表 T1 + 相邻异表 T2） |
| 逐页 `table` 块 | **18** 个（跨页表在每个来源页各出一个 ⇒ 行留在物理所在页） |
| 表头一致 | **12/12 ✅** |
| 跨页合并 | 6/6 ✅（`sourcePages=[1,2]`，行数 3+2=**5，无漏行**） |
| 相邻异表 | 6/6 ✅ 未误拼（2 列的 T2 独立成表） |
| 跨列合并（`colSpan=2`） | 全部识别（`cells.jsonl` 中 `合计` 行的第 2 列为空且 `colSpan=2`） |
| 逐格准确率 | **132/132 = 1.0000**（逐格记录见 `cells.jsonl`） |
| 每来源页框 | 全部保留（`frames`：页号 + 归一化 bbox） |

### 3.3 新旧差异（`page-diff.csv`，54 行）

- **变化 12 行** —— 全部是**表格组**的页：`old_tables=0 → new_tables=1`（第 1 页）/
  `0 → 2`（第 2 页：续表 + 异表）；块数 `1 → 2` / `1 → 3`；
- **其余 42 行完全不变**（`diff=same`）⇒ 新策略**不扰动**非表格页；
- **关键结论（诚实）**：旧策略在本轮**同一份语料**上的**文字线分数与新策略完全相同**
  （逐组 1.0000 / 1.0000 / 0.9989 / 1.0000 / 1.0000）⇒
  **本轮的收益是「结构」不是「文字」**：旧策略输出 0 个 `table` 块、0 张逻辑表，
  新策略输出 18 个块 / 12 张逻辑表（含跨页合并与跨格信息）。
  ⇒ 「表格 37.5%」从来不是文字识别问题，而是**表格根本没被当成表**。

### 3.4 批 2 分数 ↔ 本轮分数（不是同一把尺子）

| 组 | 批 2（合成 v1） | 本轮（合成 v2） | 说明 |
|---|---:|---:|---|
| text | 1.0000 | 1.0000 | 可比 |
| scan | 0.9727 | 1.0000 | 批 2 的批注/扫描图不可读 + 真值重复计（见 `baseline.md` §3） |
| mixed | 0.8695 | 0.9989 | 批注图从 1.5px 笔画改为可缩放字体 |
| table | 0.3750 | 1.0000 | **不是同一份语料**（批 2 没有网格表） |
| drawing | 0.4333 | 1.0000 | **不是同一份语料**（批 2 没有光栅批注） |

⇒ **批 2 与本轮的分数不可直接比较**（语料与真值都变了）；本轮的数字只能作为
**新语料口径下的回归基线**。

## 4. 逐项验收对照（任务书第 4 节）

| 编号 | 期望 | 实测 | 结论 |
|---|---|---|---|
| V13-01 | 清晰扫描 ≥95%、页状态覆盖 100%、静默丢页 0 | scan 1.0000；覆盖 54/54；静默丢页 0 | ✅（合成口径） |
| V13-02 | 混排/表格/图纸逐组 ≥95%，合成与真实分别列 | 本轮合成 0.9989 / 1.0000 / 1.0000；**批 2 旧合成件混排 86.95% 未达标（历史基线，不符合同基准，见 §3.4）**；**真实业务列空**（无授权语料） | ⚠️ 仅本轮合成件达标；批 2 86.95% **未达标**；**真实未取证** |
| V13-03 | 相邻异表不误拼、跨页同表不漏行、逐格可回查 | 12/12 表头一致；6/6 跨页合并（5 行无漏）；132 格逐格记录 | ✅ |
| C01–C07 / X01–X03 | 见 `tasks.md` §2 | 见 `tasks.md` §2 | 逐项登记（含未执行项与原因） |

## 5. 回退演练结果

- `PARSE_TABLE_RECOVERY_ENABLED=false` ⇒ 旧策略产物 = `parsed-baseline.json`
  （**0** 个 `table` 块 / **0** 张逻辑表），逐页差异见 `page-diff.csv`；
- 回退**不丢页**：54 页的逐页证据与 `status` 全部保留；
- 「恢复旧发布指针」属 B01 独占 ⇒ 本包只交付判据（`isPublishable`）+ 状态字段，
  接线登记为外部待验（`tasks.md` L5）。

## 6. 逐项判定（能否交接 / 能否验收 / 是否可启用）

| 判定 | 结论 | 依据 / 限制 |
|---|---|---|
| **能否交接** | **能** | 交接物齐备（`manifest.csv` / `page-diff.csv` / `cells.jsonl` / `quality-report.md` / `parsed.json` / `parsed-baseline.json` / `screenshots/`），producer=C01·P0-03、consumer=B01/A03/A05、SHA 见 `manifest.csv`、运行命令见 §2；**未执行的项已逐条登记原因与复跑命令**（`tasks.md` L1–L5） |
| **能否验收** | **部分能（合成口径能，业务口径不能）** | 合成件五组全部 ≥95%、状态覆盖 100%、静默丢页 0、结构线 132/132；**业务准确率未取证**（无授权脱敏业务集）⇒ 按任务书「未达不得宣称达标」，**不得**对业务宣称达标 |
| **是否可启用** | **不可直接启用（等 B01 接线 + 一次真实件回归）** | ① 发布判据尚未接线到 B01 的版本指针（L5）；② 表格恢复改变了 PDF 表格页的块形状（普通文字 → `table` 块），下游 `expandTableRows` 行为随之变化 ⇒ 需 B01/A03 在**同一候选版本**上复核；③ 回退开关已就位（`PARSE_TABLE_RECOVERY_ENABLED=false`），回退演练已实测 |

## 7. 未执行 / 未取证清单（不生成冒充实测的空报表）

| 项 | 状态 | 原因 | 复跑命令 / 前置 |
|---|---|---|---|
| 真实/脱敏业务集的质量取证 | **未执行** | 无授权来源（D01/A01 未交付） | 拿到授权件后：`python -m scripts.eval.pdf_region_corpus`（业务集 loader 待补）→ `run_pdf_region_eval` → `pdf_region_group_metrics` |
| 双栏排版（C03 的另一半） | **未执行** | 合成语料无双栏样本（造双栏不真实） | 需真实件覆盖 |
| 「超时后补跑」端到端（X03） | **未执行** | 重试机制已单测，但未在真实引擎注入超时 | 需一次真实超时注入演练（B01/B03 环境配合） |
| 重叠文字层（X02 的另一半） | **未执行** | 合成件造不出「同区域既有原生文字又有坐标完全重叠的 OCR 层」 | 需真实扫描件 |
| 撤权后预览拒绝（C07） | **未执行** | 权限面属 D05/D07 | D05/D07 联验 |
| 全量回归 | **未执行** | 全量 unit 会挂 IO（既有约束） | CI 门禁 |

## CI 复跑修复（PR #227 integration shard 1，4 条既有 `test_page_routing.py` 回归）

| 失败 | 根因 | 修法 |
|---|---|---|
| 3 条 `routed.perPage ==` 精确相等 | C01 给逐页证据加了 `status`（四态）字段 ⇒ 旧断言的字面 dict 少了 `status` | 断言补 `"status": "complete"`（有意加字段，非行为回退） |
| `test_routed_text_layer_path_is_block_equivalent_to_legacy[a5-corpus]` | 表格恢复默认开（`PARSE_TABLE_RECOVERY_ENABLED`）⇒ a5 合同语料的路由输出多出表格块（C01 有意行为） | 该用例测的是「路由抽取器 == legacy」，在用例里显式关表格恢复再比；表格恢复另有单测 |
| `test_hybrid_routing_text_layer_plus_engine_ocr` page2 `status='blank'` | `_statusFor` 把 `blankPages` 判断放在内容判断之前 ⇒ 引擎 OCR 已返回 7 个字的页仍判 `blank` | `blankPages` 只在 **chars<=0** 时生效（有 OCR 内容 ⇒ 按 complete/partial） |
