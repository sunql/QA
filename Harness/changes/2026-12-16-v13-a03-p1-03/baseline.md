# A03 · P1-03 逐结论证据与原文回查 —— 基线（baseline）

> 包号：A03 · P1-03（V1.3 统一问答与融合评测 · W2–3）
> 分支：`feat/v13-a03-p1-03`（工作区 `.worktrees/v13-a03`）
> 基点：`origin/main` @ `b44d1f59`（含 PR #215–#229）
> 代码提交：`be61b3fa`（代码）+ `8391549c`（回退演练）

---

## 1. 环境隔离

| 项 | 值 | 说明 |
|---|---|---|
| 工作区 | `.worktrees/v13-a03` | 主检出目录**未改动** |
| 测试库 | `qa_metadata_test_v13a03`（localhost:5433） | alembic head `0218`；**未触碰** `qa_metadata` / `qa_metadata_test` / 其它 `qa_metadata_test_v13*` |
| Neo4j | `bolt://localhost:7688`（测试实例） | 未碰 7687（生产） |
| Milvus | 逻辑库 `qa_v13a03` | 本包**未插入任何向量** ⇒ 无 flush 配额压力 |
| Oracle 业务源 | 只读 | 本包**未连**（见 §4） |
| pytest | 串行，`python3 /tmp/qa_pytest_lock.py …` | 同机只允许一个 pytest |
| 迁移 | `0217`（D04 线，逐字携带）+ `0218`（本包） | 见 §3 |

环境变量（`/tmp/a03_env.sh`，密码取自主检出 `backend/.env`，库名换成本线专用）：

```bash
export DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_v13a03"
export TEST_DATABASE_URL="$DATABASE_URL"
export TEST_NEO4J_URI="bolt://localhost:7688"
export NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v13a03"
export MILVUS_DB_NAME="qa_v13a03"
```

---

## 2. 起始套件（任务书 §5）

```bash
cd backend
uv sync --frozen --extra dev
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q --collect-only \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -vv -p no:randomly \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py
```

| 阶段 | 结果 | 退出码 |
|---|---|---|
| `--collect-only` | 23 tests collected | 0 |
| 起始套件实跑 | **23 passed in 28.36s** | 0 |

> 注：任务书原文写「19 passed」——那是 V1.2 批次的旧计数；本基点（`b44d1f59`）
> 的同一套件已长到 23 例。**以本轮实跑为准**，不把旧结果当本轮结论。

---

## 3. 迁移链与编号协调

| 编号 | 文件 | 归属 | 说明 |
|---|---|---|---|
| 0216 | `0216_ontology_class_responsibility` | main | 本包基点的 head |
| 0217 | `0217_session_usage_execution_id` | **D04 · P1-07** | 本分支**逐字携带**（见下） |
| 0218 | `0218_evidence_envelope_binding` | **本包 A03** | down_revision = `0217` |

⚠️ **编号协调**：D04 线先占 0217；总控明确「A03 会在 D04 之后进 main ⇒
`down_revision = 0217` 安全」。为让本分支的迁移链**可跑**且 ORM↔迁移一致，
本分支**逐字携带** D04 的 `0217_session_usage_execution_id.py` 与
`SessionTokenUsage.execution_id` ORM 列。

⇒ **合并动作**：D04 合入 main 后，A03 合并时这两个文件已存在（内容逐字
相同 ⇒ git 无冲突）；若 D04 在此期间改动了该文件 ⇒ 需人工对账（**必查**）。

```bash
cd backend && .venv/bin/python -m alembic upgrade head   # 0216 → 0217 → 0218，exit 0
```

---

## 4. 起始状态盘点（复用 vs 缺口）

### 4.1 已存在、直接复用（**未改**）

| 能力 | 落点 | 复用方式 |
|---|---|---|
| 执行号 | `execution_context` / `execution_recorder`（A02） | 取 `executionId` / `stepId` |
| 逐步依赖 | `policy_decision_recorder.stepDependencyScope` | 逐步语义同源 |
| 结论 ↔ 证据多对多 | `claim_evidence`（0211）+ `claim_evidence_service` | 扩展入参，不重写 |
| 证据落库（SQL / 指标） | `evidence_record_service` | 扩展 `stepId` |
| 引用锚点（版本 + 位置） | `citation_anchor` | 引用侧归一口径 |
| 文档原件按版本取 | `document_source_service` + `/documents/{key}/source?versionId=` | 字节面已具备 |
| 引用密级复核 | `history_visibility._citationsUnverifiable` | 扩展版本维 |
| 定位符原始数据 | `document_block.locator` / `graphic_evidence` | 只读消费 |

### 4.2 缺口（本包要补的）

| 缺口 | 证据 |
|---|---|
| 文档证据**无落库形态** | 全仓 `Evidence(` 构造只有 SQL_QUERY / METRIC_RESULT / WIKI_PAGE 三处，**没有 DOCUMENT** |
| 证据**记不下**资产/版本/片段/原件指针 | `evidence` 表无对应列 |
| **坐标系只存在于注释** | `pdf_region_router` 模块头声明「归一化 0..1、左上原点」，但无字段可存 |
| 绑定**不记执行号/步骤号** | `claim_evidence` 只有 claim/evidence/role |
| 引用复核**只看文档、不看版本** | `_citationsUnverifiable` 只 join `document_catalog` |
| **没有**「按证据绑定版本回查」的端点 | `evidences` 路由只有 list / by-session / detail |

---

## 5. 已知状态（本包不依赖）

- 未合并 PR：**#231（B03 · P0-06）**、**#232（D06 · P0-08）** —— 本包
  **不依赖**其代码；仅在需要其交接物时**只读**参考
  （`.worktrees/v13-b03/Harness/changes/2026-12-16-v13-b03-p0-06/`、
  `.worktrees/v13-d06/Harness/changes/2026-12-16-v13-d06-p0-08/`）。
- 生产环境：**未部署、未放行、未外发业务内容**。
- Oracle 业务源：本包**未连**（取证不依赖业务库；采购数字取自冻结夹具）。
