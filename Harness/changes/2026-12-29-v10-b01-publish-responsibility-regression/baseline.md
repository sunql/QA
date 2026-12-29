# B01 · 基线与缺口

- **任务包**：B01｜业务对象发布与责任信息回归（QA Harness 下一批收口 V1.0 · B 线 · W0）
- **基线**：`origin/main` = `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`（#380「NAV 视觉收口批次 2 整改包」已合并）
- **工作分支**：`feat/b01-publish-responsibility-regression`（worktree `.worktrees/b01`，独立提交，不自动合并）
- **已合并的相关实现**：#370 = `694b8d00`「业务对象责任归属契约落地（发布状态判定 BLOCKED，不造字段）」
- **隔离环境**：真实 PostgreSQL `localhost:5434`（容器 `qa-pg-a1`），**自建库** `qa_metadata_test_b01`；
  Neo4j 测试实例 `bolt://localhost:7688`（`qa-neo4j-test`）；Milvus 独立库名 `qa_v14b01`（本包不写向量）。
- **禁止触碰**：5433（`qa_metadata` = dev/prod 同体库）、`qa_metadata_test_ui06` / `dev12` / `dev1820`（他人专用库）。

---

## 1. 基线已实现（本包**只回归，不重做**）

| # | 已实现项 | 位置 | 状态 |
|---|---|---|---|
| 1 | 迁移 0234：`business_object.published_release_id` BIGINT **可空** + FK→`semantic_release(id)`（ON DELETE **RESTRICT**）+ 索引 `ix_business_object_published_release` | `backend/alembic/versions/0234_business_object_published_release.py`（`down_revision = "0233"`） | ✅ 已落地 |
| 2 | 发布指针写路径：激活与**回滚副本激活**在同一事务内写指针 | `app/services/semantic_release_service.py::activate`（`writePublishPointers`）、`app/services/semantic_release_support.py::_activateCopy` | ✅ 已落地 |
| 3 | 读模型：指针 → `semantic_release.status` 的**唯一映射表**（ACTIVE→PUBLISHED / ARCHIVED→ARCHIVED / VALIDATED→PENDING / DRAFT→DRAFT / 指针空→null） | `app/services/business_object_publish.py` | ✅ 已落地 |
| 4 | 批读：指针解析**至多 1 条 SQL**（`resolvePublishInfos`） | 同上 | ✅ 已落地 |
| 5 | 责任装配：部门/人**各自独立**，标识与显示名分开，缺失各自明确 | `app/services/business_object_responsibility.py` | ✅ 已落地 |
| 6 | 接口字段：`BusinessObjectRead` 已有 `publish_status` / `published_release_id` / `published_release_version` / `responsible_department(_name)` / `responsible_user(_name)` | `app/domain/schemas.py` | ✅ 已落地 |
| 7 | 历史证据（**不覆盖、不重写**） | `docs/nav/evidence/UI-B03.md` | ✅ 保留原貌 |

**边界遵守**：本包**不新建**状态字段、API、迁移；**不使用**旧 PR 的 BLOCKED 结论
（旧结论 `BLOCKED-UI-B03-PUBLISH` 已被 main 的 `UI-B03.md` §0 明确解除）。

---

## 2. 缺口（本包要**回归验证**的部分）

#370 已实现功能，**但以下路径在既有测试中无覆盖**（逐条对照
`backend/app/tests/integration/test_business_object_publish_api.py`、
`test_business_object_published_release_migration.py`、
`test_business_object_responsibility_api.py` 的用例清单得出）：

| # | 缺口 | 任务书对应 | 本包处理 |
|---|---|---|---|
| G1 | **回滚（副本式激活）写指针**无覆盖：回滚后指针应指向**新副本**，历史行不复活 | §2.3 / §3 | 新增用例 |
| G2 | **域 / 全局交叠**无覆盖：全局发布与域发布互不归档 ⇒ 单指针「后写者赢」 | §2.3（B03-5） | 新增用例 + **确认错误投影** |
| G3 | **先后归档**无覆盖：新版不再覆盖的对象保留旧指针 ⇒ 派生「已归档」 | §2.3（B03-5） | 新增用例 |
| G4 | **存量行（B03-6 历史缺失）**无覆盖：迁移前已发布、迁移未回填 ⇒ 指针恒 NULL，**不得**从 manifest 成员关系或「域已启用」推断「已发布」 | §2.2 / §2.3 | 新增用例（**真实迁移往返**复现） |
| G5 | **迁移无未授权写入**无覆盖：行数不变、存量行指针恒 NULL（不回填） | §3 | 新增用例 |
| G6 | **VALIDATED→PENDING** 读模型无覆盖（只有 DRAFT 兜底） | §2.2 | 新增用例 |
| G7 | **只维护部门时不误显示责任人**无显式覆盖 | §2.4（B03-7/8） | 新增用例 |
| G8 | **责任部门/人各自独立**、**标识解析不到实体**分别无覆盖 | §2.4（B03-7/8） | 新增用例 |
| G9 | **发布指针专用批查询数**无专项度量（既有只断言「总数相同」，未断言「≤1 次读 `semantic_release`」） | §3 | 新增用例 |

---

## 3. 前置条件与确认结论

| 前置 | 结论 |
|---|---|
| #370 已合并 | ✅ `694b8d00` 在 main 历史中；`0234` 与 `business_object_publish.py` 均在 `origin/main` |
| 候选 head | ✅ 隔离库 `alembic heads` = **0234 (head)**，`alembic current` = 0234 |
| 5433 写禁令 | ✅ 本包全部写操作落在 `qa_metadata_test_b01`（5434）；5433 只做**只读**核对，且本包未对其发起任何写 |
| 真实目标环境迁移未确认 | ⚠️ **BLOCKED**：5433 `qa_metadata` 的实际 `alembic_version` 未经授权核对（见 `blockers.md`） |

## 4. 已有测试基线（回归起点）

```
$ cd backend && ./run_b01_tests.sh \
    app/tests/unit/test_business_object_publish.py \
    app/tests/integration/test_business_object_publish_api.py \
    app/tests/integration/test_business_object_published_release_migration.py \
    app/tests/integration/test_business_object_responsibility_api.py
...
======================== 40 passed, 1 warning in 39.48s ========================
```
（退出码 0；见 `evidence/baseline-existing-tests.log`）
