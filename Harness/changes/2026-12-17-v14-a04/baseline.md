# A04 · V1.4 基线（题库缺件与批准快照）

```
工作包    A04 · V1.4（W1–3 · P1-09 增量）
分支      feat/v14-a04（基线 origin/main 55a8f2db）
代码提交  30ca1938（未 push、未开 PR —— 按隔离纪律由负责人合并）
执行日期  2026-12-18
测试库    qa_metadata_test_v14a04 @ localhost:5434（专用、可销毁；alembic head = 0218）
```

## 1. 任务书与已知基础

| 项 | 内容 |
|---|---|
| 任务书 | `docs/1211/1214/QA_Harness_V1.4_W1-W4/A_问答与评测/A04_题库缺件与批准快照_Harness_V1.4.md` |
| 总控 | `docs/1211/1214/QA_Harness_V1.4_W1-W4/00_总控与派单顺序.md` |
| 已知基础（任务书原话） | 「复用 #236 的审批、真值、争议、来源、范围及评分模块。**40 道候选、12 项争议为起查值，执行时重算**，不重建 300 题名册。」 |
| 消费方 | **A05**（`run_fusion`，已在 main `792f7759`）⇒ 产物须能被 `run_fusion` 直接消费 |

## 2. 复用（**不重造**）

| 复用物 | 位置 | 状态 |
|---|---|---|
| 审批 / 真值 / 争议 / 来源 / 范围 / 评分模块 | `backend/scripts/eval/fusion/{approval,truth_status,disputes,sources,scope,scoring}.py` | 已在 main，**只增不改语义** |
| 契约与校验 | `backend/scripts/eval/fusion/schema.py`（`fusion-case-v1`） | 同上 |
| 快照 | `backend/scripts/eval/fusion/manifest.py` | 同上（V1.4 增批次/评分器版本/适用性） |
| CLI | `backend/scripts/eval/p1_09_review.py`（associate / precheck / manifest / checklist / score） | 同上（V1.4 增 actions / sets） |
| 题库 | `backend/scripts/eval/fixtures/fusion/cases.jsonl`（**40 行，未改动**） | sha256 `0e4dcf1cee53797367b03aaf429fbd0b45a0000100807e5e27b41da80845a649` |
| 名册 | `.../roster.jsonl`（300 行 = 40 正式 + 260 `CAND-*`，**未改动**） | sha256 `287282b80175bf5a96e21ea4916425c1573b27d13c49799030b5ed0ebb4ae593` |
| 四模式计划 | `.../plans.jsonl`（160 行，**全部 `planned`**，未改动） | sha256 `f49d308d5f9e2c76b4b3b33c1f9ae67648faaebaeb5a5fc5278f25ac0ccdfce8` |
| V1.3 归档 | `Harness/changes/2026-12-16-v13-a04-p1-09/`（缺件表 433 行 / 批准快照 / scoring-checks.md） | 本轮**重算**后的产物另存本目录 |

⇒ **300 题名册未重建**（sha256 与 #236 一致）；**40 题题库未改动**（sha256 与 #236 一致）。

## 3. 起查值 vs 本轮重算值

| 项 | 起查值（#236） | 本轮重算（HEAD `55a8f2db`） | 差异 |
|---|---:|---:|---|
| 口径争议登记 | 12 | **12**（Q1～Q12） | 一致 |
| 受争议影响题数 | 39 / 40 | **39 / 40**（`FUSION-006` 无争议；`FUSION-039` 仅被 Q12 文本提及） | 一致 |
| 定位异常（锚点不可核） | 6 | **6**（`FUSION-015`～`020`） | 一致 |
| 范围异常（跨组织） | 3 | **3**（`FUSION-003` / `004` / `005`） | 一致 |
| 缺件表行数 | 433 | **473** | **+40** = 40 题逐题登记「未绑定模型版本」（V1.4 新增模型维度） |
| 业务已批准题数 | 0 | **0** | 一致（既定事实） |
| 批准集合哈希 | `e3b0c442…b855` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | 一致（空集哈希 = `sha256(空串)`） |
| 清单哈希 | `8767af79…106a` | **`6be3e5a4125bbff587014500ca019a82979c5204b63a31d88c7a52fa14d8a139`** | **变**（V1.4 增批次 / 评分器版本 / 模型版本 / 样本指纹 / 两个集合哈希） |

> **清单哈希变化是预期的**：V1.4 给快照增加了批次身份与两个集合哈希 ⇒ 内容变了 ⇒ 哈希必变。
> 旧快照仍保留在 `2026-12-16-v13-a04-p1-09/`，可回退核对（见 `rollback.md`）。

## 4. V1.4 相对 V1.3 的**新增维度**（本包增量）

| 维度 | V1.3 | V1.4 |
|---|---|---|
| 模型 | ❌ 无 | ✅ `model_ref` / `model_binding` / 批次 `model_versions` |
| 签核凭据有效期 | ❌ 无 | ✅ `review_valid_until` / `reviewer_signed_at`（过期 ⇒ 原签核失效） |
| 样本指纹绑定 | ❌ 无 | ✅ `signed_fixture_sha256`（样本变更 ⇒ 原签核失效） |
| 动作执行题 | ❌ 无 | ✅ 执行形态判定 + 等价只读替代（保留原 ID 映射 + 差异 + 重新送审） |
| 预跑集 / 正式集 | ❌ 只区分候选/批准 | ✅ 两个集合**分开产出**，各自带哈希 |
| 批次身份 | ❌ 无 | ✅ 批次号 + 评分器版本 + 数据版本 + 模型版本 + 样本指纹 + 题库指纹 |

## 5. 环境与隔离

| 项 | 值 |
|---|---|
| Python | `.venv`（`uv sync --frozen --extra dev`） |
| 测试库 | `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14a04` |
| 迁移 | `alembic upgrade head` ⇒ **0218**（A04 无 DDL，无新迁移） |
| Neo4j | `bolt://localhost:7688`（A04 本身不依赖 Neo4j；A05 冒烟依赖） |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v14a04`（本包未用） |
| pytest | 串行（`python3 /tmp/qa_pytest_lock.py …`） |
| 禁连 | `qa_metadata` / `qa_metadata_test` / 其它线的 `qa_metadata_test_v14*`（本轮**未**触碰） |

> ⚠️ **一次误连已记录**：首次跑测试时 `export DATABASE_URL=… TEST_DATABASE_URL="$DATABASE_URL"`
> 写在同一条 `export` 里 ⇒ `TEST_DATABASE_URL` 取到**旧值（空）** ⇒
> `resolveTestDatabaseUrl()` 走了「改写库名」分支，把目标指向 `qa_metadata_test`。
> 该次 `alembic upgrade head` **在第一步即失败**（`Can't locate revision identified by '0159'`），
> **未执行任何 DDL**（该库的 alembic 版本来自另一条线，本工作区的迁移链不含 0159）。
> 修正后改为两条独立 `export`，全部命令复跑通过；`qa_metadata_test` 未被本轮改动。
