# A5 检索评估基准 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 合成语料 + golden 集 + 可重复评测脚本（五项指标 + 门槛退出码）+ 轻表 + 只读页，让切分/模型/检索的任何改动都有数据可依。

**Architecture:** `backend/scripts/eval/build_corpus.py` 确定性生成 40 篇语料（合同/制度 PDF + Excel 说明 docx）与 60 条 golden 用例（JSON 入仓作 SSOT）；`run_eval.py` 幂等上传语料、调真实检索、算指标、写 `retrieval_eval_run` 表并存档 JSON、按 `thresholds.json` 判定退出码；新只读 API + 前端页展示历史与两次对比。

**Tech Stack:** SQLAlchemy 2 async + Alembic + 真实 PG + FastAPI + reportlab（已有依赖）+ python-docx（已有）+ React/TS + vitest。

**Spec:** `docs/superpowers/specs/2026-11-29-retrieval-eval-a5-design.md`

## Global Constraints

- **迁移 `0178`**：`down_revision = "0177"`；一张 `retrieval_eval_run` 表，零回填；downgrade 对称
- **语料确定性**：固定 `--seed`（默认 42）驱动全部随机；`golden.json` 与语料**提交入仓**（评测时不再生成）
- **golden 按业务编号引用**（`DOC-EVAL-###`），运行时经 `document_catalog.document_id` 解析内部 id ⇒ 换库不变
- **五项指标**（纯函数 `metrics.py`）：`hitAt3 / hitAt5 / mrr / pageHitRate / negativeRejectRate`；`pageHitRate` 分母 = **期望文档已命中且 `expectedPages` 非空**的用例（docx 语料无页号，不入分母）
- **门槛**：`thresholds.json` 五项键同名；任一低于门槛 ⇒ `passed=false` + **退出码 1**；首跑 `--write-baseline` 按实测值 ×0.95 写初版
- **退出码契约**：0 = 通过；1 = 低于门槛；2 = 语料缺失（评测前校验）；3 = 基础设施不可用（嵌入/Milvus/DB）
- **隔离**：评测语料统一 `DOC-EVAL-` 前缀，`--seed-corpus` 幂等；`APP_ENV=production` 且无 `--allow-prod` ⇒ 拒绝运行（退出码 4）
- **检索调用**：`RagService.searchDocuments(query, top_k=10, security_level=..., user=None, session=...)` —— `user=None` 不做密级过滤（全密级）；`--security-level` 可选单级
- **只读 API** 不含块文本（仅指标与文档编号）；新路由**双注册** `app/main.py` + `app/tests/_testapp.py`（prefix/tags/deps 与既有 documents 一致）
- 真实 PostgreSQL（`TEST_DATABASE_URL` → `qa_metadata_test_sdd:5433`，`TEST_NEO4J_URI=bolt://localhost:7688`）；`camelCase` 函数、`UPPER_SNAKE_CASE` 常量；fail-fast；单文件 ≤800 行；禁新增依赖（reportlab/python-docx 均已在依赖中）
- 前端：TS 严格、无 `any`、不用 `.at()`、不可变更新、无 console.log；菜单 seed 加一条 `item.retrievalEval`（`backend/scripts/seed_menu_config.py`）+ i18n 键
- 基线红不算：`test_document_catalog_api.py` 2 个匿名 403；ruff B008 Depends；alembic check 3 红

## 文件结构图

```
backend/scripts/eval/
  build_corpus.py            # 语料 + golden 生成（reportlab PDF / python-docx）
  corpus/                    # 40 篇（提交入仓）
  golden.json                # 60 用例（提交入仓）
  thresholds.json            # 首跑后回填
  metrics.py                 # 五项指标纯函数
  run_eval.py                # seed-corpus / run / compare / write-baseline
  results/                   # 运行存档 JSON
backend/
  app/domain/models.py       # + RetrievalEvalRun（或放 document_pipeline_models.py —— 见 Task 1 说明）
  alembic/versions/0178_retrieval_eval_run.py
  app/api/v1/retrieval_eval.py        # 新只读路由
  app/main.py + app/tests/_testapp.py # 双注册
  backend/scripts/seed_menu_config.py # + item.retrievalEval
  app/tests/unit/test_retrieval_metrics.py
  app/tests/integration/test_retrieval_eval_api.py
frontend/
  src/api/retrievalEval.ts
  src/pages/RetrievalEvalPage.tsx
  src/App.tsx                # + route
  src/tests/RetrievalEval.test.tsx
```

---

### Task 1: `RetrievalEvalRun` 模型 + 迁移 0178

**Files:**
- Modify: `backend/app/domain/document_pipeline_models.py`（追加模型 —— 与批 0/1/2a 的文档族同文件）
- Create: `backend/alembic/versions/0178_retrieval_eval_run.py`
- Test: `backend/app/tests/unit/test_document_pipeline_models.py`（追加）、`backend/app/tests/integration/test_retrieval_eval_migration.py`（新建）

**Interfaces:**
- Produces: ORM `RetrievalEvalRun`，字段 `id, run_at, golden_version, git_sha, case_count, corpus_doc_count, metrics(JSONB), passed, failures(JSONB), duration_ms`（+ TimestampMixin）。后续 Task 4 写入、Task 5 读取。

- [ ] **Step 1: 写失败测试**（追加到 `test_document_pipeline_models.py`）

```python
def test_retrieval_eval_run_fields_exist() -> None:
    cols = {c.name for c in RetrievalEvalRun.__table__.columns}
    assert cols == {
        "id", "run_at", "golden_version", "git_sha", "case_count",
        "corpus_doc_count", "metrics", "passed", "failures", "duration_ms",
        "created_time", "updated_time",
    }
```

集成 `test_retrieval_eval_migration.py`：照 `test_document_parse_migration.py` 的结构（subprocess downgrade 0177 → upgrade head + 表存在断言 + 零回填）。

- [ ] **Step 2: 跑测试确认失败**

- [ ] **Step 3: 写模型**

```python
class RetrievalEvalRun(Base, TimestampMixin):
    """检索评估运行快照（A5）。

    一行 = 一次 run_eval 的结果；golden 集与语料是仓内 JSON/文件（SSOT），
    本表只存快照与门槛判定，供只读页展示与两次运行对比。
    """

    __tablename__ = "retrieval_eval_run"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    golden_version: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    git_sha: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    case_count: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    corpus_doc_count: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    metrics: Mapped[dict] = mapped_column(JSONB, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    failures: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    duration_ms: Mapped[int] = mapped_column(sa.Integer, nullable=False)
```

（`Boolean`/`DateTime`/`datetime` 的 import 照该文件既有写法补。）

- [ ] **Step 4: 写迁移**（0178；时间列与 server_default 照 0177 逐字复制；docstring 说明 A5 决策；零回填；downgrade drop 表）

- [ ] **Step 5: 跑测试 + 迁移双向（downgrade 0177 → upgrade head，`alembic check` 无新 drift）**

- [ ] **Step 6: Commit**

```bash
git add backend/app/domain/document_pipeline_models.py backend/alembic/versions/0178_retrieval_eval_run.py \
  backend/app/tests/unit/test_document_pipeline_models.py backend/app/tests/integration/test_retrieval_eval_migration.py
git commit -m "feat(eval): RetrievalEvalRun 模型 + 迁移 0178"
```

---

### Task 2: 合成语料生成器 `build_corpus.py`

**Files:**
- Create: `backend/scripts/eval/build_corpus.py`
- Create（生成产物，提交入仓）: `backend/scripts/eval/corpus/*.pdf|*.docx`、`backend/scripts/eval/golden.json`
- Test: `backend/app/tests/unit/test_build_corpus.py`（新建）

**Interfaces:**
- Produces: `buildCorpus(outDir: Path, seed: int = 42) -> CorpusBuild`（frozen dataclass：`files: list[Path]`, `golden: dict`）；命令行 `python -m scripts.eval.build_corpus --out backend/scripts/eval --seed 42`。Task 4 只读产物，不调用本模块。

- [ ] **Step 1: 写失败测试**

```python
def test_build_corpus_is_deterministic(tmp_path: Path) -> None:
    """同 seed 两跑 ⇒ golden.json 一致 + 语料提取文本一致（docx/pdf 字节含时间戳，不比字节）。"""
    a = buildCorpus(tmp_path / "a", seed=42)
    b = buildCorpus(tmp_path / "b", seed=42)
    assert a.golden == b.golden
    assert _extractedTexts(a.files) == _extractedTexts(b.files)


def test_build_corpus_coverage(tmp_path: Path) -> None:
    corpus = buildCorpus(tmp_path, seed=42)
    assert len(corpus.files) == 40
    types = Counter(c["type"] for c in corpus.golden["cases"])
    assert types["contract"] == 22 and types["policy"] == 20
    assert types["excel"] == 14 and types["negative"] == 4
    # 业务编号连续且带前缀
    ids = [c["expectedDocuments"][0] for c in corpus.golden["cases"] if not c["negative"]]
    assert all(i.startswith("DOC-EVAL-") for i in ids)
```

（`_extractedTexts` 用 `app.services.document_parser.parse_document` 读回产物文本 —— 它接受 bytes + mime。）

- [ ] **Step 2: 跑测试确认失败**

- [ ] **Step 3: 实现**

```python
"""A5 合成语料与 golden 集生成器（确定性，seed 驱动）。

产出：
- corpus/：40 篇（合同 14 PDF / 制度 14 PDF / Excel 说明 12 DOCX），
  业务编号 DOC-EVAL-001..040 连续分配（编号写入文档首段，供入库后识别）。
- golden.json：60 用例（contract 22 / policy 20 / excel 14 / negative 4）。

确定性约束：全部随机取自 random.Random(seed)；docx/pdf 字节含时间戳，
因此"确定性"以 golden.json 与提取文本为准（测试如此断言）。
"""

CONTRACT_COUNT = 14
POLICY_COUNT = 14
EXCEL_COUNT = 12
NEGATIVE_COUNT = 4

@dataclass(frozen=True)
class CorpusBuild:
    files: list[Path]
    golden: dict

def buildCorpus(outDir: Path, seed: int = 42) -> CorpusBuild:
    rng = random.Random(seed)
    # 公司/供应商名池（固定字面量，rng 决定分布）
    suppliers = ["华信实业", "恒通物资", "中远供应链", "瑞达工业", "博远机械"]
    ...
    # 每篇：编号 → 模板 → 页/段选择 → 用例（问题 + expectedDocuments + expectedPages）
    # 合同难点：至少 3 篇含跨页条款（条款文本跨 2 页，expectedPages 填两页）；
    #           2 篇为近似干扰（同供应商、措辞 80% 相似、关键数字不同）；
    #           密级 L1/L2/L3 各分布。
    # 制度难点：多级标题；同一概念不同制度措辞不同（用例期望只命中其一）。
    # Excel 说明：docx 表格（表头+行），用例期望 paragraph_no（无页号）。
    # 负例：语料中不存在答案的问题（如餐饮/差旅），expectedDocuments 空。
```

（PDF 用 `reportlab.platypus` 的 `SimpleDocTemplate/Paragraph/PageBreak`；DOCX 用 `python-docx`。生成脚本一次跑出产物并**提交入仓**，评测时不重新生成。）

- [ ] **Step 4: 生成产物并跑测试**

```bash
cd backend && uv run python -m scripts.eval.build_corpus --out scripts/eval --seed 42
# （或从 repo 根：cd backend && uv run python -c "from scripts.eval..."; 实现时以 import 路径可行者为准）
cd backend && uv run pytest app/tests/unit/test_build_corpus.py -q
```

- [ ] **Step 5: 人工抽查**：打开 `backend/scripts/eval/golden.json` 与 2-3 篇语料，确认难点用例合理（跨页条款的 expectedPages 真跨两页）

- [ ] **Step 6: Commit**

```bash
git add backend/scripts/eval/build_corpus.py backend/scripts/eval/corpus backend/scripts/eval/golden.json \
  backend/app/tests/unit/test_build_corpus.py
git commit -m "feat(eval): 合成语料 + golden 集生成器（40 篇 / 60 用例，确定性）"
```

---

### Task 3: 指标纯函数 `metrics.py`

**Files:**
- Create: `backend/scripts/eval/metrics.py`
- Test: `backend/app/tests/unit/test_retrieval_metrics.py`（新建）

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class EvalMetrics: hitAt3: float; hitAt5: float; mrr: float; pageHitRate: float | None; negativeRejectRate: float | None; sampleCount: int`
  - `computeMetrics(cases: list[dict], results: dict[str, list[dict]], rejectScore: float = 0.5) -> EvalMetrics`
    - `cases`：golden 的 cases；`results`：`caseId → hits`（hits 形如 `searchDocuments` 返回：`{document_id, score, page_number?}`）
  - `compareMetrics(a: dict, b: dict) -> list[dict]`（逐指标 `{metric, a, b, delta}`）

- [ ] **Step 1: 写失败测试**（固定命中列表 → 断言数值；覆盖分母为 0 ⇒ None）

```python
def _hit(docId: str, score: float, page: int | None = None) -> dict:
    return {"document_id": docId, "score": score, "page_number": page}

def test_compute_metrics_basic() -> None:
    cases = [
        {"id": "c1", "expectedDocuments": ["DOC-A"], "expectedPages": [2], "negative": False},
        {"id": "c2", "expectedDocuments": ["DOC-B"], "expectedPages": [1], "negative": False},
        {"id": "n1", "expectedDocuments": [], "expectedPages": [], "negative": True},
    ]
    results = {
        "c1": [_hit("DOC-X", 0.9), _hit("DOC-A", 0.8, 2)],          # 排名 2
        "c2": [_hit("DOC-C", 0.7), _hit("DOC-D", 0.65)],            # 未命中
        "n1": [_hit("DOC-X", 0.3)],                                  # 负例正确拒绝
    }
    m = computeMetrics(cases, results)
    assert m.hitAt3 == 0.5 and m.hitAt5 == 0.5
    assert m.mrr == pytest.approx((0.5 + 0.0) / 2)
    assert m.pageHitRate == pytest.approx(1.0)      # 仅 c1 入分母（命中且 has pages）
    assert m.negativeRejectRate == pytest.approx(1.0)


def test_compute_metrics_zero_denominator_returns_none() -> None:
    m = computeMetrics([{"id": "n", "expectedDocuments": [], "expectedPages": [], "negative": True}],
                       {"n": [_hit("DOC-X", 0.9)]})
    assert m.pageHitRate is None and m.negativeRejectRate == 0.0 and m.hitAt5 == 0.0
```

（最后一个断言：负例顶分 0.9 ≥ 阈值 ⇒ 未拒绝 ⇒ 0.0。）

- [ ] **Step 2: 跑测试确认失败** → **Step 3: 实现**（<80 行；同文档多块只计最佳排名；pageHitRate 分母"命中且 expectedPages 非空"） → **Step 4: GREEN**

- [ ] **Step 5: Commit**

```bash
git add backend/scripts/eval/metrics.py backend/app/tests/unit/test_retrieval_metrics.py
git commit -m "feat(eval): 五项检索指标纯函数 + 单测"
```

---

### Task 4: `run_eval.py` 主脚本（seed-corpus / run / compare / write-baseline）

**Files:**
- Create: `backend/scripts/eval/run_eval.py`
- Create: `backend/scripts/eval/thresholds.json`（首跑后回填；先提交 `{}` + 代码内默认值）
- Test: `backend/app/tests/integration/test_run_eval.py`（新建，searchFn 注入 —— 无 Milvus）

**Interfaces:**
- Consumes: Task 1 `RetrievalEvalRun`；Task 2 golden/语料；Task 3 `computeMetrics/compareMetrics`
- Produces:
  - `resolveCorpus(session, golden: dict) -> dict[str, int]`（业务编号 → 内部 catalog id；缺文档抛 `MissingCorpusError(missing: list[str])`）
  - `async def runEval(*, searchFn=None, sessionFactory=None, goldenPath=..., thresholdsPath=..., topK=10, rejectScore=0.5, securityLevel=None) -> EvalRunResult`（frozen：`metrics, passed, failures, caseCount, corpusDocCount, durationMs`；`searchFn` 缺省用 `RagService().searchDocuments`）
  - CLI：`--seed-corpus` / `--run` / `--compare A B` / `--write-baseline` / `--security-level` / `--allow-prod`；退出码 0/1/2/3/4

- [ ] **Step 1: 写失败测试**（真实 PG + `searchFn` 注入桩；语料用 3 条最小 fixture：直接插 catalog 行 + 伪造 hits）

```python
async def test_run_eval_pipeline_with_injected_search(dbSession) -> None:
    # Arrange：插 2 个 DOC-EVAL-T1/T2 catalog 行；golden 2 用例（1 正 1 负）；thresholds 全 0
    async def fakeSearch(query, **kw):
        return {"q1": [{"document_id": "DOC-EVAL-T1", "score": 0.9, "page_number": 1}],
                "n1": [{"document_id": "DOC-EVAL-T2", "score": 0.2, "page_number": None}]}[query]
    # Act
    result = await runEval(searchFn=fakeSearch, goldenPath=tmpGolden, thresholdsPath=tmpTh, ...)
    # Assert：metrics.hitAt3==1.0、表里恰一行 passed=True、failures 空
    ...

async def test_run_eval_missing_corpus_exits_2(...)   # golden 引用不存在的编号
async def test_run_eval_threshold_failure_exits_1(...) # thresholds 极高 ⇒ passed=False + failures 含键名
async def test_run_eval_refuses_production(...)        # APP_ENV=production 且无 allowProd ⇒ 拒跑
```

- [ ] **Step 2: RED** → **Step 3: 实现**

```python
EXIT_OK, EXIT_THRESHOLD, EXIT_MISSING_CORPUS, EXIT_INFRA, EXIT_PROD_REFUSED = 0, 1, 2, 3, 4
DEFAULT_THRESHOLDS = {"hitAt3": 0.6, "hitAt5": 0.7, "mrr": 0.4,
                      "pageHitRate": 0.5, "negativeRejectRate": 0.5}

async def runEval(...):
    # 1) 生产拒绝（APP_ENV=production 且 not allowProd ⇒ raise ProdRefused）
    # 2) resolveCorpus：SELECT document_id, id FROM document_catalog WHERE document_id LIKE 'DOC-EVAL-%'
    #    缺失 ⇒ raise MissingCorpusError
    # 3) 逐用例 searchFn(question, top_k=topK, security_level=..., session=...)；异常重试 1 次
    # 4) computeMetrics → 5) 门槛比较（thresholds 缺键用 DEFAULT_THRESHOLDS 并 warn）
    # 6) INSERT RetrievalEvalRun（git_sha = subprocess git rev-parse HEAD，失败则 None）
    # 7) 存档 backend/scripts/eval/results/run-<UTC时间戳>.json
    # 8) 返回 EvalRunResult

def main(argv) -> int:
    # --write-baseline：跑完后按 metrics × 0.95 写 thresholds.json 并返回 0
```

（`--seed-corpus`：读 corpus/ 目录逐文件 POST `/api/v1/documents/upload` 或直接复用 `RagService.ingestDocument`；
按 `DOC-EVAL-` 已存在跳过。实现时优先 `ingestDocument`（脚本内无需 HTTP 与登录），写进报告。）

- [ ] **Step 4: GREEN + 回归**

- [ ] **Step 5: Commit**

```bash
git add backend/scripts/eval/run_eval.py backend/scripts/eval/thresholds.json backend/app/tests/integration/test_run_eval.py
git commit -m "feat(eval): run_eval 主脚本 —— seed-corpus/run/compare/write-baseline + 门槛退出码"
```

---

### Task 5: 只读 API（列表 / 详情 / 对比）+ 双注册

**Files:**
- Create: `backend/app/api/v1/retrieval_eval.py`
- Modify: `backend/app/main.py`、`backend/app/tests/_testapp.py`
- Test: `backend/app/tests/integration/test_retrieval_eval_api.py`（新建）

**Interfaces:**
- Produces:
  - `GET /api/v1/retrieval-evals?limit=50` → `[{id, runAt, goldenVersion, gitSha, caseCount, corpusDocCount, metrics, passed, durationMs}]`（run_at 倒序）
  - `GET /api/v1/retrieval-evals/{id}` → 同上 + `failures`
  - `GET /api/v1/retrieval-evals/compare?a=&b=` → `{a: {...}, b: {...}, deltas: [{metric, a, b, delta}]}`
  - 全部 `Depends(getCurrentUser)`（登录可读，不含文档内容）

- [ ] **Step 1: 写失败测试**（ORM 直插两行 run → 断言列表倒序/详情含 failures/compare 的 deltas 数值/404）
- [ ] **Step 2: RED** → **Step 3: 实现**（照 `document_versions.py` 的模块形状；camelCase 映射；双注册在 main.py 与 _testapp.py 同一位置、同 prefix/tags/deps）
- [ ] **Step 4: GREEN + 回归** → **Step 5: Commit**

```bash
git add backend/app/api/v1/retrieval_eval.py backend/app/main.py backend/app/tests/_testapp.py \
  backend/app/tests/integration/test_retrieval_eval_api.py
git commit -m "feat(eval): 检索评估只读 API（列表/详情/对比）+ 双注册"
```

---

### Task 6: 前端「检索评估」页 + 菜单 seed + i18n

**Files:**
- Create: `frontend/src/api/retrievalEval.ts`、`frontend/src/pages/RetrievalEvalPage.tsx`
- Modify: `frontend/src/App.tsx`（+ `<Route path="retrieval-evals" .../>`）
- Modify: `backend/scripts/seed_menu_config.py`（+ `item.retrievalEval`，path `/retrieval-evals`，parent `section.foundation`，sort_order 460）
- Modify: i18n 语言文件（`menu.item.retrievalEval` + 页面文案键）
- Test: `frontend/src/tests/RetrievalEval.test.tsx`（新建）

**Interfaces:**
- Consumes: Task 5 三个端点
- Produces: `listRetrievalEvals(params?)`、`getRetrievalEval(id)`、`compareRetrievalEvals(a, b)` + 类型 `RetrievalEvalRow`

- [ ] **Step 1: 写失败测试**（5 用例：列表渲染指标列与红绿标签；详情抽屉含 failures 高亮；勾两行点「对比」显示 delta；空态；加载失败提示）
- [ ] **Step 2: RED** → **Step 3: 实现**（antd Table + Drawer + 对比按钮（两次勾选）；`pass` 标签绿/失败指标红；指标百分比格式化；≤400 行）
- [ ] **Step 4: 全量验证**（vitest 5 用例 + 全量 + tsc；后端菜单 seed 幂等测试已有覆盖则跑一次）
- [ ] **Step 5: Commit**

```bash
git add frontend/src/api/retrievalEval.ts frontend/src/pages/RetrievalEvalPage.tsx \
  frontend/src/App.tsx frontend/src/tests/RetrievalEval.test.tsx \
  backend/scripts/seed_menu_config.py frontend/src/i18n/
git commit -m "feat(eval-ui): 检索评估只读页（列表/详情/两次对比）+ 菜单入口"
```

---

## 验证清单

- [ ] 后端：`test_retrieval_metrics.py`、`test_build_corpus.py`、`test_run_eval.py`、`test_retrieval_eval_api.py`、`test_retrieval_eval_migration.py`、`test_document_pipeline_models.py` 全绿（真实 PG）
- [ ] 迁移双向：downgrade 0177 → upgrade head → `alembic check`（既有 3 红除外）
- [ ] 前端：全量 vitest + `tsc --noEmit`
- [ ] **首跑基线（手工，需真实 Milvus + 嵌入）**：
  ```bash
  # 1) 语料入库（幂等）
  cd backend && uv run python -m scripts.eval.run_eval --seed-corpus
  # 2) 首跑写基线门槛
  cd backend && uv run python -m scripts.eval.run_eval --run --write-baseline
  # 3) 复核 thresholds.json 的数值合理（不虚高：留 5% 余量）
  ```
- [ ] **退步演示**：把某个切分参数（如 `chunk_size`）临时改差 → `--run` 应低于门槛、退出码 1 → 复原
- [ ] 前端页冒烟：菜单出现「检索评估」→ 列表见首跑一行 → 详情 → 造两次运行后对比
- [ ] ruff 只查改动文件

## 明确不做（后续）

混合检索（A1）、重排（A2）、Contextual（A3）、假设问题向量（A4）、chunk_profile A/B 对比（B1，本基准是其工具）、答案级评估、golden 的 DB 管理与在线编辑、CI 默认门禁（先手动）、真 Excel（.xlsx）语料（批 2b 解析落地后再补）。

## 关键陷阱（写给实现者）

1. **docx/pdf 字节含时间戳 ⇒ 确定性测试比"提取文本 + golden.json"，不比字节**（批 0 的 zip 时间戳 flake 教训）。
2. **pageHitRate 分母是"命中且 expectedPages 非空"**；docx 语料无页号 ⇒ 不入分母；分母为 0 ⇒ 返回 `None`（不是 0.0），前端显示「—」。
3. **业务编号 ≠ 内部 id**：评测全程用 `DOC-EVAL-###` 引用，`resolveCorpus` 一次解析；不要把 catalog id 写进 golden.json（跨表 id 序列坑）。
4. **searchFn 注入**：`runEval(searchFn=...)` 让集成测试不依赖 Milvus；缺省才用真检索。
5. **生产拒绝**：`APP_ENV=production` 且无 `--allow-prod` ⇒ 退出码 4，不写表。
6. **退出码语义固定**（0/1/2/3/4），CI 接门禁时以此判红绿。
7. **语料入库幂等**：`DOC-EVAL-` 前缀已存在即跳过；不要重复上传（会撞全局 content_hash 唯一索引）。
8. **双注册**：`main.py` + `_testapp.py` 漏一个，集成测试 404。
