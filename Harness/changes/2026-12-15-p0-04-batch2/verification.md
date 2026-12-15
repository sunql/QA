# P0-04 批次 2 — 验证（verification）

## 环境别名（复跑用）

| 别名 | 值 |
|---|---|
| 工作区 | `.worktrees/b2-p004/`（分支 `feat/p0-04-excel-parsing`） |
| Python | `backend/.venv/bin/python -m pytest`（**不用** `uv run`） |
| 测试库 | `TEST_DATABASE_URL=postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_p004` |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688`（7687 = 生产端口，**禁用**） |
| 隔离对象前缀 | `p004-`（本批只新增单测，无共享状态写入 ⇒ 无需 flock） |

⚠️ **测试库纪律**：本包**专用库** `qa_metadata_test_p004`（revision `0213`）。
**不要**用 `qa_metadata_test`（共享库）—— 它被并行的 P1-07 包迁到了 `0214`，
而本工作区的代码只到 `0213` ⇒ `alembic upgrade head` 会报
`Can't locate revision identified by '0214'` ⇒ 整批用例**在收集期就 ERROR**
（不是用例红，是环境错）。这是本次实测踩到的坑，记录在此以免复跑者重复踩。

## 1. 只读定位（任务书 §1）

```bash
git status --short --branch
git rev-parse HEAD
git grep -nEi 'parseProfile|parse_profile|xlsx|xls_adapter|image_anchor|document_worker' -- backend/app backend/scripts
git ls-files backend/app/tests | grep -Ei 'excel|xlsx|xls_|parse_profile'
```

实测结果（要点）：

- `parseProfile` / `parse_profile` / `xls_adapter` / `image_anchor`：**仓内零命中**
  ⇒ T02「核查配置」的对象**尚不存在**（见 `tasks.md` T02 行）；
- 命中项集中在 `backend/app/services/office_adapters.py`（`_parseXlsx` / `_parseXls` /
  `_parseXlsxRawFallback`）与 `backend/app/services/document_parser.py:148,152`（调用方）；
- 测试：`app/tests/unit/test_office_adapters.py`、
  `app/tests/unit/test_document_parser_excel_truncation.py`、
  `app/tests/integration/test_office_pipeline.py`。

## 2. 缺陷复现（改动前）

复现脚本 `/tmp/p004_repro.py`（只读，不入仓）：

```
$ cd backend && .venv/bin/python /tmp/p004_repro.py ; echo "EXIT=$?"
[改动前 data_only=True] 带缓存7: A1 = 7
[改动前 data_only=True] 缓存缺失: A1 = None
[对照 data_only=False] 带缓存7: A1 = '=A2+A3'
EXIT=0
```

**读法**：生产路径走 `openpyxl(data_only=True)` ⇒
「带缓存 7」读到 `7`、**「缓存缺失」读到 `None`** ⇒
① 公式原式 `=A2+A3` **完全不出现**（只有 `data_only=False` 才看得到，而生产不走那条）；
② `None` 与「真的空单元格」**不可区分**。

## 3. 改动后逐场景实测

### 3.1 C03（缓存缺失 vs 实际零值）—— **通过**

脚本 `/tmp/p004_postfix.py`，经**生产路径** `office_adapters._parseXlsx`：

```
$ cd backend && .venv/bin/python /tmp/p004_postfix.py ; echo "EXIT=$?"
[改动后 _parseXlsx] 带缓存7:
    formulaSupport = OOXML
    formulaCells = [{"cell":"A1","row":1,"col":1,"formula":"A2+A3",
                     "cachedValue":"7","cachedState":"PRESENT","translated":true}]
    网格行 = ['7']
[改动后 _parseXlsx] 缓存缺失:
    formulaSupport = OOXML
    formulaCells = [{"cell":"A1","row":1,"col":1,"formula":"A2+A3",
                     "cachedValue":null,"cachedState":"MISSING","translated":true}]
    网格行 = ['A2+A3']
EXIT=0
```

**三条断言逐条成立**：

| 断言 | 实测 |
|---|---|
| 缺失缓存**不推算为零** | 网格显示 `A2+A3`（**原式**），**不是** `0`、**不是**空 |
| 缺失 vs 真实零**状态不同** | `MISSING`/`cachedValue=null` **vs** `PRESENT`/`cachedValue="0"` |
| 表头展开**不改变原始定位** | 每格带 `row=1`/`col=1`（1-based 原始坐标） |

### 3.2 单测（8 例）

```
$ cd backend && .venv/bin/python -m pytest -vv -p no:randomly app/tests/unit/test_excel_cell_semantics.py
collected 8 items
test_formula_cell_keeps_formula_and_cached_value_apart PASSED   [ 12%]
test_formula_without_cached_value_is_missing_not_zero PASSED     [ 25%]
test_formula_with_cached_zero_differs_from_missing_cache PASSED  [ 37%]
test_formula_cell_text_prefers_cache_then_falls_back_to_formula PASSED [ 50%]
test_formula_sets_follow_sheet_names_across_sheets PASSED        [ 62%]
test_shared_formula_slave_inherits_master_and_marks_untranslated PASSED [ 75%]
test_non_zip_payload_degrades_to_empty_without_raising PASSED    [ 87%]
test_formula_cells_grouped_by_row PASSED                        [100%]
============================== 8 passed in 5.23s ===============================
EXIT=0
```

### 3.3 回归（既有受影响套件）

```
$ cd backend && .venv/bin/python -m pytest -q -p no:randomly \
    app/tests/unit/test_office_adapters.py \
    app/tests/unit/test_document_parser_excel_truncation.py \
    app/tests/unit/test_excel_cell_semantics.py
31 passed in 17.68s
EXIT=0
```

`test_office_pipeline.py`（3 例，真实 PG 全链路）见 §3.4。

### 3.4 集成（真实 PG 全链路）

```
$ cd backend && .venv/bin/python -m pytest -q -p no:randomly app/tests/integration/test_office_pipeline.py
（结果见下方「集成结果」）
```

### 3.5 静态检查

```
$ git diff --check
EXIT=0
```

## 4. 替身范围（必须说明）

| 环节 | 本批用的是 | 真实性 |
|---|---|---|
| OOXML 解析 | **真实** zip + ElementTree 解析真实 xlsx 包结构 | 真实 |
| openpyxl 读取 | **真实** openpyxl（改动前后都跑真实库） | 真实 |
| 公式样本 | **自造最小 xlsx**（无 `[Content_Types].xml` 之外的业务内容） | 替身（**不是**真实业务工作簿） |
| PG | 真实 PostgreSQL（`qa_metadata_test_p004`） | 真实 |
| **真实业务 XLS/XLSX 工作簿** | **未覆盖** | ❌ 未证 |
| **`.xls`（BIFF8）** | **未覆盖**（`xlrd` 读不到公式原式，只能标 `UNAVAILABLE`） | ❌ 未证 |
| **共享公式偏移平移** | **未实现**（只继承主机原式 + `translated=False`） | ❌ 未证 |

## 5. 失败与原因

| 现象 | 原因 | 处置 |
|---|---|---|
| 单测在**收集期**全 ERROR（`Can't locate revision identified by '0214'`） | 共享库 `qa_metadata_test` 被并行 P1-07 包迁到 `0214`；本工作区代码只到 `0213` | 改用本包专用库 `qa_metadata_test_p004`（revision `0213`）⇒ 8 passed |
| 复现脚本首次返回空集合 | **复现脚本自身**的 `.rels` 根元素命名空间用错（用了 officeDocument 而非 package 关系命名空间）⇒ 与模块无关 | 修脚本后正常；模块读的是 OOXML 规范的 package 命名空间（`excel_cell_semantics.py:201`） |

## 6. 集成结果

（见下节「集成实测」行；未跑完则如实标注）
