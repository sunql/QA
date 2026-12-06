# 批 5b：解析产物清单 / coverage 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让每次 READY 解析运行都有可定位、可校验的 MinIO 产物清单（`manifest.json` + `parse.json`），并在 `document_parse_run` 上落地 `artifact_key` / `artifact_hash` / `coverage` 三列，使「解析到多少」可量化、产物可审计、复核后哈希稳定。

**Architecture:** 三列（可空、零回填）由 Alembic 纯加列迁移落地，ORM 与迁移逐字对称并由既有精确列集合测试钉住；产物内容由**纯函数**服务 `document_artifact_service` 产出（确定性 JSON + coverage 统计 + 清单/条目哈希校验），落盘接线在共享件 `document_parse_persistence` 内完成（块行与标准化 JSON **同源**生成，产物写失败只记 ERROR、run 仍 READY）；读取面新增独立路由模块（`document_versions.py` 已 763 行，不得再塞端点），删除面按 run 前缀回收派生产物，运维面由 CLI 兜底（`rebuild` / `verify` / `prune`）。**PG `document_block` 仍是生效内容与检索/重建的唯一权威**，MinIO 产物只是解析时点的不可变快照，不参与在线召回。

**Tech Stack:** Python 3.12 / FastAPI / SQLAlchemy 2.x（async + asyncpg）/ Alembic / PostgreSQL（JSONB + CHECK）/ MinIO（`minio` SDK）/ pytest + pytest-asyncio（`asyncio_mode = "auto"`）/ ruff（line-length 110，select `E,F,I,UP,B,SIM`）。

## Global Constraints

- 需求唯一来源：`docs/superpowers/specs/2026-12-05-batch5b-parse-artifact-manifest-design.md`；不得引入设计稿之外的字段、端点、表或索引。
- 迁移 `down_revision` 取**实施当时** `uv run alembic heads` 的输出（批 5a 已占 `0195`），`revision` 取下一个可用号；本文按 `0196` / `down_revision="0195"` 写，实施时若 head 已前进则**同时**改文件名与两个变量，**不得**留空号、不得并行撞号。
- 迁移只做「加列 + 加 CHECK」：不改既有列、不建表、不建索引、**零数据回填**；`downgrade()` 先 drop 三个 CHECK 再 drop 三列；对象存储中的产物**不回滚删除**（降级只回退 schema）。
- ORM ⇄ 迁移**双向一致**：三个 CHECK 的 SQL 文本两侧逐字相同（本仓已知 drift 坑，先例见 `backend/app/domain/document_pipeline_models.py:85-91` 注释）；`backend/app/tests/unit/test_document_pipeline_models.py:173-180` 的精确列集合必须同步加三列。
- 可空 JSONB 一律 `JSONB(none_as_null=True)`（仓库规则，见 `document_pipeline_models.py:266-271`）；`artifact_hash` 形态由 `ck_document_parse_run_artifact_hash` 钉死为 `^[0-9a-f]{64}$`。
- **产物写失败不阻断解析**：对象存储不可用 / 序列化异常 / 超 64 MiB 上限 ⇒ 吞异常、记 ERROR、`artifact_key`/`artifact_hash` 保持 NULL、run 仍 READY；`coverage` 照常落库；检索/重建只依赖块行。
- **块行是权威**：产物不参与在线检索、切分、向量化、INDEX_ONLY 重建；复核（CORRECT）**不重写**产物、`artifact_hash` 与 `coverage` 不变（快照由不可变 `original_text` 生成）。
- 测试一律**真实 PostgreSQL**：`TEST_DATABASE_URL=postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd`、`TEST_NEO4J_URI=bolt://localhost:7688`；`app/tests/integration/` 下的新文件必须带 `pytestmark = pytest.mark.integration`；**串行单进程**（不加 `-n`）；跑 pytest 前先 `pgrep -fl pytest` 确认没有僵尸进程。
- 后端测试必须走真实 PG + 完整 API 链路，禁止 sqlite 内存库、禁止直接调用 service 冒充链路（`Harness/rules/测试规范.md`）。
- 函数 < 50 行；新建/修改的产物模块文件 ≤ 800 行；`document_service.py`（806 行）与 `document_worker.py`（800 行）已到/超台账，本批只允许**调用点增量 ≤ 20 行**，新逻辑一律放新模块，文件拆分记为后续批次。
- 命名：函数/变量 `camelCase`、类型 `PascalCase`、常量 `UPPER_SNAKE_CASE`；ORM/Pydantic 字段 `snake_case`（与 DB 列及 JSON 契约一致）；产物 JSON 内部键 `camelCase`（与设计稿 §4 示例一致）。
- 不可变优先：产物构建、coverage 计算、locator 归一全部返回**新对象**，不就地改入参。
- ruff 只查**本次改动/新建的文件**（`uv run ruff check <具体文件路径>`），禁止对目录跑 `ruff --fix`（会触碰无关文件）。
- 提交纪律：每个 Task 结束提交一次，`git add` 只列该 Task 的具体路径；**不建分支、不改 `raw/`、不提交 `.env`**。

---

## 文件结构图

| 文件 | 动作 | 职责 |
|---|---|---|
| `backend/alembic/versions/0196_document_parse_artifact_manifest.py` | Create | 纯加列 + 3 个 CHECK；`downgrade()` 对称 |
| `backend/app/domain/document_pipeline_models.py` | Modify（`DocumentParseRun`，`:222-271`） | ORM 三列 + 3 个 `CheckConstraint`（与迁移逐字一致） |
| `backend/app/tests/unit/test_document_pipeline_models.py` | Modify（`:173-180` + 文件尾） | 精确列集合加三列；可空/类型/`none_as_null`/CHECK 逐字断言 |
| `backend/app/tests/integration/test_document_parse_artifact_migration.py` | Create | 真实 PG：round-trip、零回填、三列可空、三个 CHECK 负例、downgrade 对称 |
| `backend/app/services/document_artifact_service.py` | Create | **纯函数**：确定性 JSON、对象键、locator 归一、块 sourceMethod、coverage、清单构建、清单/条目哈希校验、体积守卫 |
| `backend/app/services/document_parser_routing.py` | Modify（`RoutedParseResult:52-71`、`parsePdfRouted:225-295`、`_mergeRoutedResult:298-395`、`_fallbackToTesseract:398-450`） | 加 `totalPageCount` / `pageLimitTruncated`（带默认值）并在三个构造点赋值 |
| `backend/app/tests/unit/test_document_artifact_service.py` | Create | 纯函数单测：coverage 四态/图片页/降级/无 perPage/截断、块统计、确定性、超上限、校验与允许列表 |
| `backend/app/services/document_source_service.py` | Modify（文件尾） | `SourceHashMismatchError` + `verifySourceHash` + 公开别名 `isObjectNotFound` |
| `backend/app/services/document_parse_persistence.py` | Modify（整体重写为小函数） | 两段式事务 + 块行/JSON 同源 + coverage + 产物写入（失败降级）+ 三列同提交 |
| `backend/app/workers/document_worker.py` | Modify（`:480-508`、`:541-591`） | 源件哈希回验；`_persistParseRun` 透传 catalogId/源件/页数信息 |
| `backend/app/services/document_sync_index_service.py` | Modify（`persistSyncParseRun:183-214`、调用点 `:351-353`） | 同步链传 `catalog.id` 与版本元信息（`source.verified=null`） |
| `backend/app/tests/integration/test_document_parse_artifact_persistence.py` | Create | 真实 PG：产物落盘与三列、对象存储故障降级、超上限跳过、源哈希不符无 run/产物 |
| `backend/app/api/v1/document_artifacts.py` | Create | 产物读取端点（清单/条目、哈希校验、允许列表、404/409/503） |
| `backend/app/api/v1/document_versions.py` | Modify（`_runToDict:215-229`） | run 序列化加 `artifactKey`/`artifactHash`/`artifactStatus`/`coverage` |
| `backend/app/main.py` | Modify（`:730-733` 附近） | 注册 `document_artifacts.router`（同 prefix/tags/依赖） |
| `backend/app/tests/_testapp.py` | Modify（`:262-265` 附近） | 测试 app 同步注册（顺序与 `main.py` 一致） |
| `backend/app/tests/integration/test_document_artifact_api.py` | Create | 真实 PG + 完整 API 链路：manifest/条目、篡改 409、`..` 400、跨 catalog 404、旧 run 404 + `MISSING`、503 |
| `backend/app/infrastructure/object_storage.py` | Modify（`deleteSourceObject:196-211` 之后） | 新增 `deleteObjectsByPrefix`（按前缀列举 + 删除） |
| `backend/app/services/document_artifact_cleanup.py` | Create | 删除文档时收集 run 前缀 + 逐前缀回收（失败返回 `False`，不抛） |
| `backend/app/services/document_artifact_rebuild.py` | Create | 对账三动作的**服务层**：`rebuildRunArtifacts` / `verifyRunArtifacts` / `pruneFailedRunArtifacts` |
| `backend/app/services/document_service.py` | Modify（`deleteDocument:430-494`） | 调清理模块 + `_artifactsDeleteFailed` 审计标记（增量 ≤ 20 行） |
| `backend/scripts/parse_artifact_reconcile.py` | Create | 运维 CLI：`rebuild` / `verify` / `prune`（幂等，不放 API 写面） |
| `backend/app/tests/integration/test_document_artifact_lifecycle.py` | Create | 复核不改哈希、删除回收 + 失败审计标记、rebuild 幂等同哈希、prune 只删 FAILED 前缀 |
| `backend/app/tests/integration/test_document_artifact_e2e.py` | Create | 真 PG + 真 MinIO 端到端：产物可下载并逐条校验、删除后无残留 |
| `Harness/changes/batch5b-parse-artifact-manifest/summary.md` | Create | 变更单点事实（SSOT）记录 |
| `docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md` | Modify（§5 表） | 回填「解析版本及产物清单」落地说明 |

---

## Task 1：迁移 + ORM 三列与三个 CHECK

**Files:**
- Create: `backend/alembic/versions/0196_document_parse_artifact_manifest.py`
- Modify: `backend/app/domain/document_pipeline_models.py:229-271`（`DocumentParseRun.__table_args__` 与列定义区）
- Modify: `backend/app/tests/unit/test_document_pipeline_models.py:173-180`（精确列集合）+ 文件尾追加批 5b 断言
- Test: `backend/app/tests/unit/test_document_pipeline_models.py`、`backend/app/tests/integration/test_document_parse_artifact_migration.py`（Create）

**Interfaces:**
- Consumes: 无（本批首个任务；只依赖既有 `document_parse_run` 表与 `alembic heads`）。
- Produces:
  - DB 列 `document_parse_run.artifact_key VARCHAR(512) NULL` / `artifact_hash VARCHAR(64) NULL` / `coverage JSONB NULL`；
  - DB CHECK `ck_document_parse_run_artifact_pair`、`ck_document_parse_run_artifact_hash`、`ck_document_parse_run_coverage`；
  - ORM `DocumentParseRun.artifact_key: Mapped[str | None]` / `.artifact_hash: Mapped[str | None]` / `.coverage: Mapped[dict | None]`（`JSONB(none_as_null=True)`）——Task 3 写列、Task 4/5 读列。

- [ ] **Step 1: 写失败测试**

先改 `backend/app/tests/unit/test_document_pipeline_models.py` 的精确列集合（把 `test_document_parse_run_fields_exist` 整体替换）：

```python
def test_document_parse_run_fields_exist() -> None:
    cols = {c.name for c in DocumentParseRun.__table__.columns}
    assert cols == {
        "id", "version_id", "run_no", "parser_name", "parser_config_hash",
        "schema_version", "block_count", "page_count", "quality_status",
        "supersedes_id", "error_code", "error_message", "engine",
        "per_page_summary", "artifact_key", "artifact_hash", "coverage",
        "created_time", "updated_time",
    }
```

再在 `backend/app/tests/unit/test_document_pipeline_models.py` **文件末尾**追加：

```python
# ---------------------------------------------------------------------------
# 批 5b（0196）：产物清单指针 + coverage
# ---------------------------------------------------------------------------

#: 与迁移 0196 逐字一致的三个 CHECK（子串断言发现不了被截断/被改写）
_ARTIFACT_PAIR_CHECK = "(artifact_key IS NULL) = (artifact_hash IS NULL)"
_ARTIFACT_HASH_CHECK = "artifact_hash IS NULL OR artifact_hash ~ '^[0-9a-f]{64}$'"
_COVERAGE_CHECK = "coverage IS NULL OR jsonb_typeof(coverage) = 'object'"


def test_document_parse_run_artifact_columns_contract() -> None:
    """0196：三列可空 + 长度 + coverage 的 none_as_null 仓库规则。"""
    cols = _columns(DocumentParseRun)
    assert cols["artifact_key"].nullable is True
    assert cols["artifact_key"].type.__class__.__name__ == "String"
    assert cols["artifact_key"].type.length == 512
    assert cols["artifact_hash"].nullable is True
    assert cols["artifact_hash"].type.length == 64
    assert cols["coverage"].nullable is True
    assert cols["coverage"].type.__class__.__name__ == "JSONB"
    assert cols["coverage"].type.none_as_null is True


def test_document_parse_run_artifact_check_constraints() -> None:
    """三个 CHECK 与迁移 0196 逐字一致（防 schema drift）。"""
    assert str(
        _checkByName(DocumentParseRun, "ck_document_parse_run_artifact_pair").sqltext
    ) == _ARTIFACT_PAIR_CHECK
    assert str(
        _checkByName(DocumentParseRun, "ck_document_parse_run_artifact_hash").sqltext
    ) == _ARTIFACT_HASH_CHECK
    assert str(
        _checkByName(DocumentParseRun, "ck_document_parse_run_coverage").sqltext
    ) == _COVERAGE_CHECK
```

再新建 `backend/app/tests/integration/test_document_parse_artifact_migration.py`：

```python
"""验证迁移 0196：`document_parse_run` 加 artifact_key / artifact_hash / coverage。

**不变量（本测试存在的理由）**：
1. 降级到 0195 再升级 head 后，三列存在、可空、零回填；
2. 三个 CHECK 真的生效（半记录 / 非 64 位小写十六进制 / coverage 非对象都被 PG 拒绝）；
3. downgrade 后三列与三个 CHECK 都消失（对称）。

**真的跑 alembic**（与 `test_document_parse_migration.py` 同款理由）：本测试问的是
「迁移 DDL 跑完后库里有什么」，抄一遍 SQL 证明不了迁移本身正确。整轮由
`try/finally` 复原到 head。

安全闸：`alembic/env.py` **只读 `DATABASE_URL`**（`TEST_DATABASE_URL` 被静默忽略），
传错就会打到 prod。故 shell 出去之前强制校验库名以 `qa_metadata_test` 开头。
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.tests._pg_support import resolveTestDatabaseUrl

pytestmark = pytest.mark.integration

_BACKEND_ROOT = Path(__file__).resolve().parents[3]  # backend/
_REQUIRED_DB_PREFIX = "qa_metadata_test"
_ALEMBIC_TIMEOUT_SEC = 120
_PREV_REVISION = "0195"
_TABLE = "document_parse_run"
_NEW_COLUMNS = ("artifact_key", "artifact_hash", "coverage")
_NEW_CHECKS = (
    "ck_document_parse_run_artifact_pair",
    "ck_document_parse_run_artifact_hash",
    "ck_document_parse_run_coverage",
)


def _assertTestDb(url: str) -> None:
    """写库闸：只认测试库（名以 qa_metadata_test 开头），否则 raise。"""
    match = re.search(r"/([^/?]+)(?:\?|$)", url)
    dbName = match.group(1) if match else ""
    if not dbName.startswith(_REQUIRED_DB_PREFIX):
        raise RuntimeError(
            f"拒绝对非测试库执行迁移：解析到库名 {dbName!r}，"
            f"要求以 {_REQUIRED_DB_PREFIX!r} 开头。"
        )


def _alembic(url: str, *args: str) -> str:
    """在测试库上跑一条 alembic 子命令；先过写库闸。"""
    _assertTestDb(url)
    env = dict(os.environ)
    env["DATABASE_URL"] = url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=_BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=_ALEMBIC_TIMEOUT_SEC,
    )
    assert result.returncode == 0, (
        f"alembic {' '.join(args)} 失败（rc={result.returncode}）："
        f"{result.stderr[-2000:]}"
    )
    return result.stdout


def _roundTripMigration(url: str) -> None:
    """降级 0195 → 升级 head，并无论如何复原到 head。"""
    try:
        _alembic(url, "downgrade", _PREV_REVISION)
        _alembic(url, "upgrade", "head")
    finally:
        _alembic(url, "upgrade", "head")


async def _seedVersion(dbSession: AsyncSession) -> int:
    """造一行 catalog + 一行 PUBLISHED version，供 FK 约束测试使用。"""
    catalogRow = await dbSession.execute(
        text(
            "INSERT INTO document_catalog "
            "(document_id, document_name, document_type, version, status, "
            " security_level, storage_url, mime_type, file_size, "
            " effective_date, created_time, updated_time) "
            "VALUES ('DOC-ARTIFACT-MIG', '产物迁移测试', 'CONTRACT', 'v1.0', "
            " 'ACTIVE', 'L1', 's3://bucket/typed/obj', 'application/pdf', 4096, "
            " DATE '2026-01-01', now(), now()) "
            "RETURNING id"
        )
    )
    catalogId = int(catalogRow.scalar_one())
    await dbSession.commit()

    versionRow = await dbSession.execute(
        text(
            "INSERT INTO document_version "
            "(catalog_id, version_no, version_label, source_key, status) "
            "VALUES (:catalog_id, 1, 'v1.0', 's3://bucket/typed/obj', 'PUBLISHED') "
            "RETURNING id"
        ),
        {"catalog_id": catalogId},
    )
    versionId = int(versionRow.scalar_one())
    await dbSession.commit()
    return versionId


@pytest.mark.asyncio
async def test_migration_adds_three_nullable_columns_without_backfill(
    client, dbSession
) -> None:
    """三列存在、可空、零回填。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    await dbSession.rollback()  # 新进程做的 DDL，本会话须丢旧快照

    rows = (
        await dbSession.execute(
            text(
                "SELECT column_name, is_nullable, data_type "
                "FROM information_schema.columns "
                "WHERE table_name = :table AND column_name = ANY(:names)"
            ),
            {"table": _TABLE, "names": list(_NEW_COLUMNS)},
        )
    ).all()
    assert {row.column_name for row in rows} == set(_NEW_COLUMNS)
    assert all(row.is_nullable == "YES" for row in rows), "三列必须可空"
    byName = {row.column_name: row.data_type for row in rows}
    assert byName["artifact_key"] == "character varying"
    assert byName["artifact_hash"] == "character varying"
    assert byName["coverage"] == "jsonb"

    runCount = (
        await dbSession.execute(text(f"SELECT count(*) FROM {_TABLE}"))
    ).scalar_one()
    assert runCount == 0, "0196 不得回填 document_parse_run"

    checkNames = {
        row.conname
        for row in (
            await dbSession.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid = to_regclass(:table) AND contype = 'c' "
                    "AND conname = ANY(:names)"
                ),
                {"table": _TABLE, "names": list(_NEW_CHECKS)},
            )
        ).all()
    }
    assert checkNames == set(_NEW_CHECKS), "0196 缺 CHECK 约束"


@pytest.mark.asyncio
async def test_migration_check_constraints_enforced(client, dbSession) -> None:
    """三个 CHECK 真的生效（负例插入被 PG 拒绝）。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    await dbSession.rollback()
    versionId = await _seedVersion(dbSession)

    insertRun = (
        "INSERT INTO document_parse_run "
        "(version_id, run_no, parser_name, parser_config_hash, quality_status, "
        " artifact_key, artifact_hash, coverage) "
        "VALUES (:version_id, :run_no, 'text-blocks', :cfg, 'READY', "
        " :artifact_key, :artifact_hash, :coverage)"
    )
    goodHash = "a" * 64

    # 负例 1：只有 key 没有 hash ⇒ ck_document_parse_run_artifact_pair
    with pytest.raises(IntegrityError, match="ck_document_parse_run_artifact_pair"):
        await dbSession.execute(
            text(insertRun),
            {
                "version_id": versionId, "run_no": 1, "cfg": "c" * 64,
                "artifact_key": "documents/1/1/1/manifest.json",
                "artifact_hash": None, "coverage": None,
            },
        )
    await dbSession.rollback()

    # 负例 2：只有 hash 没有 key ⇒ ck_document_parse_run_artifact_pair
    with pytest.raises(IntegrityError, match="ck_document_parse_run_artifact_pair"):
        await dbSession.execute(
            text(insertRun),
            {
                "version_id": versionId, "run_no": 2, "cfg": "c" * 64,
                "artifact_key": None, "artifact_hash": goodHash, "coverage": None,
            },
        )
    await dbSession.rollback()

    # 负例 3：大写 / 截断哈希 ⇒ ck_document_parse_run_artifact_hash
    for badHash in ("A" * 64, "a" * 63, "zz" + "a" * 62):
        with pytest.raises(IntegrityError, match="ck_document_parse_run_artifact_hash"):
            await dbSession.execute(
                text(insertRun),
                {
                    "version_id": versionId, "run_no": 3, "cfg": "c" * 64,
                    "artifact_key": "documents/1/1/3/manifest.json",
                    "artifact_hash": badHash, "coverage": None,
                },
            )
        await dbSession.rollback()

    # 负例 4：coverage 是数组 ⇒ ck_document_parse_run_coverage
    with pytest.raises(IntegrityError, match="ck_document_parse_run_coverage"):
        await dbSession.execute(
            text(insertRun),
            {
                "version_id": versionId, "run_no": 4, "cfg": "c" * 64,
                "artifact_key": "documents/1/1/4/manifest.json",
                "artifact_hash": goodHash, "coverage": "[1,2]",
            },
        )
    await dbSession.rollback()

    # 正例：成对写入 + 对象型 coverage 合法
    await dbSession.execute(
        text(insertRun),
        {
            "version_id": versionId, "run_no": 5, "cfg": "c" * 64,
            "artifact_key": "documents/1/1/5/manifest.json",
            "artifact_hash": goodHash, "coverage": '{"source":"blocks"}',
        },
    )
    await dbSession.commit()


@pytest.mark.asyncio
async def test_migration_downgrade_is_symmetric(client, dbSession) -> None:
    """downgrade 到 0195：三列与三个 CHECK 都消失；再 upgrade 复原。"""
    url = resolveTestDatabaseUrl()
    _alembic(url, "downgrade", _PREV_REVISION)
    try:
        await dbSession.rollback()
        columns = (
            await dbSession.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = :table AND column_name = ANY(:names)"
                ),
                {"table": _TABLE, "names": list(_NEW_COLUMNS)},
            )
        ).all()
        assert columns == [], "downgrade 后三列必须消失"
        checks = (
            await dbSession.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid = to_regclass(:table) AND conname = ANY(:names)"
                ),
                {"table": _TABLE, "names": list(_NEW_CHECKS)},
            )
        ).all()
        assert checks == [], "downgrade 后三个 CHECK 必须消失"
    finally:
        _alembic(url, "upgrade", "head")
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/backend
pgrep -fl pytest   # 必须无输出；有僵尸进程先杀掉再跑
uv run pytest app/tests/unit/test_document_pipeline_models.py -q
```

Expected: FAIL —— `test_document_parse_run_fields_exist` 报 `assert cols == {...}`（实际集合缺 `artifact_key`/`artifact_hash`/`coverage`）；`test_document_parse_run_artifact_columns_contract` 报 `KeyError: 'artifact_key'`；`test_document_parse_run_artifact_check_constraints` 报 `AssertionError: 缺少 CHECK 约束 ck_document_parse_run_artifact_pair`。

```bash
TEST_DATABASE_URL=postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd \
TEST_NEO4J_URI=bolt://localhost:7688 \
uv run pytest app/tests/integration/test_document_parse_artifact_migration.py -q
```

Expected: FAIL —— 三个用例都在 `information_schema` / `pg_constraint` 断言处失败（列与 CHECK 不存在）；`test_migration_check_constraints_enforced` 的 `pytest.raises(IntegrityError)` 报 `DID NOT RAISE`。

- [ ] **Step 3: 写最小实现**

新建 `backend/alembic/versions/0196_document_parse_artifact_manifest.py`（先跑 `uv run alembic heads` 确认 head 是 `0195`；若不是，按 Global Constraints 改文件名与两个变量）：

```python
"""批 5b（0196）：`document_parse_run` 解析产物清单指针 + coverage。

- `artifact_key` VARCHAR(512) NULL：清单对象键
  `documents/{catalogId}/{versionId}/{parseRunId}/manifest.json`（精确值）。
- `artifact_hash` VARCHAR(64) NULL：`manifest.json` **存储字节**的 SHA-256
  （小写十六进制）；与 `artifact_key` 同生同灭（CHECK 钉死）。
- `coverage` JSONB NULL：解析覆盖统计（可空 JSONB，ORM 侧 `none_as_null=True`）。
- 三个 CHECK 与 ORM 逐字一致；纯加列 + 加 CHECK，零回填、**不建索引**
  （`artifact_key` 从不作为查询条件，是指针而非检索键）。
- `downgrade()` 先 drop 三个 CHECK 再 drop 三列；对象存储中的产物**不回滚删除**
  （降级只回退 schema，产物可按前缀人工清理）。

Revision ID: 0196；down_revision: "0195"（5a 占 0195；实施时以 `alembic heads` 为准）。
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0196"
down_revision = "0195"
branch_labels = None
depends_on = None

_TABLE = "document_parse_run"
_CK_PAIR = "ck_document_parse_run_artifact_pair"
_CK_HASH = "ck_document_parse_run_artifact_hash"
_CK_COVERAGE = "ck_document_parse_run_coverage"
_PAIR_SQL = "(artifact_key IS NULL) = (artifact_hash IS NULL)"
_HASH_SQL = "artifact_hash IS NULL OR artifact_hash ~ '^[0-9a-f]{64}$'"
_COVERAGE_SQL = "coverage IS NULL OR jsonb_typeof(coverage) = 'object'"


def upgrade() -> None:
    op.add_column(_TABLE, sa.Column("artifact_key", sa.String(512), nullable=True))
    op.add_column(_TABLE, sa.Column("artifact_hash", sa.String(64), nullable=True))
    op.add_column(_TABLE, sa.Column("coverage", JSONB, nullable=True))
    op.create_check_constraint(_CK_PAIR, _TABLE, _PAIR_SQL)
    op.create_check_constraint(_CK_HASH, _TABLE, _HASH_SQL)
    op.create_check_constraint(_CK_COVERAGE, _TABLE, _COVERAGE_SQL)


def downgrade() -> None:
    op.drop_constraint(_CK_COVERAGE, _TABLE, type_="check")
    op.drop_constraint(_CK_HASH, _TABLE, type_="check")
    op.drop_constraint(_CK_PAIR, _TABLE, type_="check")
    op.drop_column(_TABLE, "coverage")
    op.drop_column(_TABLE, "artifact_hash")
    op.drop_column(_TABLE, "artifact_key")
```

在 `backend/app/domain/document_pipeline_models.py` 的 `DocumentParseRun.__table_args__`（`:231-248`）里，`ck_document_parse_run_status` 之后追加三个 CHECK：

```python
        # 批 5b（0196）：产物清单指针成对 + 哈希形态 + coverage 必须是对象。
        # ⚠️ SQL 文本与迁移 0196 **逐字一致**（本仓 schema drift 已知坑）。
        sa.CheckConstraint(
            "(artifact_key IS NULL) = (artifact_hash IS NULL)",
            name="ck_document_parse_run_artifact_pair",
        ),
        sa.CheckConstraint(
            "artifact_hash IS NULL OR artifact_hash ~ '^[0-9a-f]{64}$'",
            name="ck_document_parse_run_artifact_hash",
        ),
        sa.CheckConstraint(
            "coverage IS NULL OR jsonb_typeof(coverage) = 'object'",
            name="ck_document_parse_run_coverage",
        ),
```

在 `DocumentParseRun` 列定义区末尾（`per_page_summary` 之后，`:269-271` 下方）追加三列：

```python
    #: 批 5b：产物清单对象键（`documents/{catalogId}/{versionId}/{parseRunId}/manifest.json`）；
    #: NULL = 旧 run 或产物写入失败。
    artifact_key: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)
    #: 批 5b：`manifest.json` 存储字节的 SHA-256（小写十六进制）；与 artifact_key 同生同灭。
    artifact_hash: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: 批 5b：解析覆盖统计（解析时点算一次，复核不重算）。
    #: ⚠️ 可空 JSONB 必须 `none_as_null=True`（仓库规则，见 table_data 注释）。
    coverage: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/backend
pgrep -fl pytest
uv run pytest app/tests/unit/test_document_pipeline_models.py -q
TEST_DATABASE_URL=postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd \
TEST_NEO4J_URI=bolt://localhost:7688 \
uv run pytest app/tests/integration/test_document_parse_artifact_migration.py -q
```

Expected: 两个命令都 PASS（unit 全部通过；integration 3 passed）。

再验 ORM ⇄ 迁移对称（无 drift）：

```bash
TEST_DATABASE_URL=postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd \
DATABASE_URL=postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd \
uv run alembic upgrade head && uv run alembic check
uv run python scripts/check_schema_drift.py \
  --database-url postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd
```

Expected: `alembic check` 报 `No new upgrade operations detected.`；drift 脚本无 ERROR 级条目。

- [ ] **Step 5: 提交**

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system
git add backend/alembic/versions/0196_document_parse_artifact_manifest.py \
        backend/app/domain/document_pipeline_models.py \
        backend/app/tests/unit/test_document_pipeline_models.py \
        backend/app/tests/integration/test_document_parse_artifact_migration.py
git commit -m "feat(parse): 批 5b T1 —— document_parse_run 加 artifact_key/artifact_hash/coverage + 3 个 CHECK"
```

---

## Task 2：产物与 coverage 纯函数（`document_artifact_service` + 路由页数信息）

**Files:**
- Create: `backend/app/services/document_artifact_service.py`
- Modify: `backend/app/services/document_parser_routing.py:52-71`（`RoutedParseResult`）、`:225-234`（页数上限）、`:239-247` 与 `:287-295`（`_mergeRoutedResult` 两个调用点）、`:265-272`（`_fallbackToTesseract` 调用点）、`:298-307` 与 `:388-395`（`_mergeRoutedResult` 定义/返回）、`:398-450`（`_fallbackToTesseract` 定义/返回）
- Test: `backend/app/tests/unit/test_document_artifact_service.py`（Create）

**Interfaces:**
- Consumes: Task 1 的三列类型（`coverage` 为 JSONB 对象）；`document_parser_routing` 的 `SOURCE_METHOD_*` 四态常量语义。
- Produces（Task 3/4/5 全部依赖这些名字与签名）：
  - `MAX_ARTIFACT_BYTES: int = 64 * 1024 * 1024`
  - `ARTIFACT_MANIFEST_NAME = "manifest.json"` / `ARTIFACT_STANDARDIZED_NAME = "parse.json"` / `ARTIFACT_MEDIA_TYPE_JSON = "application/json"`
  - `ArtifactError(Exception)` / `ArtifactHashMismatchError(ArtifactError)` / `ArtifactNameNotAllowedError(ArtifactError)` / `ArtifactTooLargeError(ArtifactError)`
  - `canonicalJsonBytes(payload: dict) -> bytes` / `sha256Hex(data: bytes) -> str`
  - `serializeArtifact(payload: dict) -> bytes`（超上限抛 `ArtifactTooLargeError`，**不截断**）
  - `artifactPrefix(*, catalogId: int, versionId: int, parseRunId: int) -> str`
  - `artifactObjectKey(*, catalogId: int, versionId: int, parseRunId: int, name: str) -> str`
  - `indexPerPage(perPage: list[dict] | None) -> dict[int, dict]`
  - `normalizeLocator(locator: dict | None) -> dict`（加法归一，不覆盖已有键）
  - `resolveBlockSourceMethod(*, blockType: str, page: int | None, perPageByPage: dict[int, dict]) -> str`
  - `buildStandardizedBlock(*, blockId, order, blockType, sectionPath, locator, originalText, sourceMethod, tableData, isBoilerplate) -> dict`
  - `buildStandardizedPayload(*, catalogId, versionId, parseRunId, parserName, parserConfigHash, engine, pages, blocks) -> dict`
  - `buildCoverage(*, blocks: list[dict], perPage: list[dict] | None, totalPageCount: int | None, pageLimitTruncated: bool, computedAt: str) -> dict`
  - `buildManifest(*, catalogId, versionId, parseRunId, runNo, generatedAt, parserName, parserConfigHash, engine, sourceKey, sourceSha256, sourceVerified, blockCount, pageCount, coverage, standardizedBytes) -> dict`
  - `verifyManifest(manifestBytes: bytes, expectedHash: str) -> dict`
  - `resolveArtifactEntry(manifest: dict, name: str) -> dict`
  - `verifyArtifactEntry(entry: dict, content: bytes) -> None`
  - `RoutedParseResult.totalPageCount: int | None = None` / `RoutedParseResult.pageLimitTruncated: bool = False`

- [ ] **Step 1: 写失败测试**

新建 `backend/app/tests/unit/test_document_artifact_service.py`：

```python
"""批 5b：产物清单 / coverage 纯函数单测（无 I/O、无 DB）。

守住四件事：
1. coverage 口径：逐页四态 / 图片页 / 整档降级 / 无 perPage 下界 / 页数截断；
2. 块统计：类型分布 / 空文本 / 样板 / 表格；
3. 确定性：同输入两次序列化逐字节相同、哈希相同；`text`/`originalText` 都取
   不可变 `original_text`（复核后快照仍可重建）；
4. 读取侧校验：清单哈希不符 / 条目哈希不符 / `..` 与未登记名一律拒绝。
"""

from __future__ import annotations

import pytest

from app.services import document_artifact_service as artifactService
from app.services.document_artifact_service import (
    ARTIFACT_MANIFEST_NAME,
    ARTIFACT_STANDARDIZED_NAME,
    MAX_ARTIFACT_BYTES,
    ArtifactHashMismatchError,
    ArtifactNameNotAllowedError,
    ArtifactTooLargeError,
    artifactObjectKey,
    artifactPrefix,
    buildCoverage,
    buildManifest,
    buildStandardizedBlock,
    buildStandardizedPayload,
    canonicalJsonBytes,
    indexPerPage,
    normalizeLocator,
    resolveArtifactEntry,
    resolveBlockSourceMethod,
    serializeArtifact,
    sha256Hex,
    verifyArtifactEntry,
    verifyManifest,
)


def _block(
    *,
    order: int = 1,
    blockType: str = "text",
    page: int | None = 1,
    text: str = "正文",
    isBoilerplate: bool = False,
    tableData: dict | None = None,
) -> dict:
    return buildStandardizedBlock(
        blockId=f"b_1_{order:04d}",
        order=order,
        blockType=blockType,
        sectionPath=["第一章"],
        locator={"page": page, "paragraphNo": order, "sectionName": "第一章"},
        originalText=text,
        sourceMethod=resolveBlockSourceMethod(
            blockType=blockType, page=page, perPageByPage={}
        ),
        tableData=tableData,
        isBoilerplate=isBoilerplate,
    )


def test_artifact_object_key_layout() -> None:
    assert artifactPrefix(catalogId=318, versionId=42, parseRunId=912) == (
        "documents/318/42/912"
    )
    assert artifactObjectKey(
        catalogId=318, versionId=42, parseRunId=912, name=ARTIFACT_MANIFEST_NAME
    ) == "documents/318/42/912/manifest.json"
    assert artifactObjectKey(
        catalogId=318, versionId=42, parseRunId=912, name=ARTIFACT_STANDARDIZED_NAME
    ) == "documents/318/42/912/parse.json"


def test_coverage_per_page_four_states_and_image_only_page() -> None:
    """四态计数 + 图片页（engine_ocr 且 chars=0）计入已交付。"""
    perPage = [
        {"page": 1, "sourceMethod": "text_layer", "chars": 120, "ms": 0},
        {"page": 2, "sourceMethod": "text_layer", "chars": 80, "ms": 0},
        {"page": 3, "sourceMethod": "engine_ocr", "chars": 60, "ms": 830},
        {"page": 4, "sourceMethod": "engine_ocr", "chars": 0, "ms": 910},
        {"page": 5, "sourceMethod": "failed", "chars": 0, "ms": 500},
    ]
    coverage = buildCoverage(
        blocks=[_block(order=1, page=1)],
        perPage=perPage,
        totalPageCount=5,
        pageLimitTruncated=False,
        computedAt="2026-12-05T10:00:00+00:00",
    )
    assert coverage["source"] == "per_page_summary"
    assert coverage["pageCount"] == 5
    assert coverage["pagesTextLayer"] == 2
    assert coverage["pagesEngineOcr"] == 2
    assert coverage["pagesFallback"] == 0
    assert coverage["pagesFailed"] == 1
    assert coverage["imageOnlyPages"] == 1
    assert coverage["pagesWithText"] == 3
    assert coverage["pagesDelivered"] == 4, "图片页算已交付，failed 不算"
    assert coverage["pageCoverage"] == 0.8
    assert coverage["pageLimitTruncated"] is False
    assert coverage["computedAt"] == "2026-12-05T10:00:00+00:00"


def test_coverage_tesseract_fallback_marks_whole_document() -> None:
    """整档降级：所有考虑页都是 tesseract_fallback，pagesTextLayer 必为 0。"""
    perPage = [
        {"page": page, "sourceMethod": "tesseract_fallback", "chars": 10, "ms": 0}
        for page in (1, 2, 3)
    ]
    coverage = buildCoverage(
        blocks=[_block()],
        perPage=perPage,
        totalPageCount=3,
        pageLimitTruncated=False,
        computedAt="2026-12-05T10:00:00+00:00",
    )
    assert coverage["pagesFallback"] == 3
    assert coverage["pagesTextLayer"] == 0
    assert coverage["pagesEngineOcr"] == 0
    assert coverage["pagesDelivered"] == 3
    assert coverage["pageCoverage"] == 1.0


def test_coverage_page_limit_truncation_uses_physical_page_count() -> None:
    """截断时 pageCount 取物理总页数，不得用块内最大页码冒充。"""
    perPage = [
        {"page": page, "sourceMethod": "text_layer", "chars": 10, "ms": 0}
        for page in range(1, 4)
    ]
    coverage = buildCoverage(
        blocks=[_block(page=3)],
        perPage=perPage,
        totalPageCount=400,
        pageLimitTruncated=True,
        computedAt="2026-12-05T10:00:00+00:00",
    )
    assert coverage["pageCount"] == 400
    assert coverage["pageLimitTruncated"] is True
    assert coverage["pagesDelivered"] == 3
    assert coverage["pageCoverage"] == 0.0075


def test_coverage_without_per_page_is_honest_lower_bound() -> None:
    """无逐页证据：source=blocks、来源计数一律 0、pageCount 取块内最大页码。"""
    blocks = [
        _block(order=1, page=1, text="有文本"),
        _block(order=2, page=3, text="有文本"),
        _block(order=3, page=3, text="   "),
    ]
    coverage = buildCoverage(
        blocks=blocks,
        perPage=None,
        totalPageCount=None,
        pageLimitTruncated=False,
        computedAt="2026-12-05T10:00:00+00:00",
    )
    assert coverage["source"] == "blocks"
    assert coverage["pageCount"] == 3
    assert coverage["pagesWithText"] == 2
    assert coverage["pagesDelivered"] == 2
    assert coverage["pagesTextLayer"] == 0
    assert coverage["pagesEngineOcr"] == 0
    assert coverage["pagesFallback"] == 0
    assert coverage["pagesFailed"] == 0
    assert coverage["pageCoverage"] == 0.6667


def test_coverage_page_count_unknown_yields_null_ratio() -> None:
    """块无页码 ⇒ pageCount 与 pageCoverage 都是 None（不冒充 0）。"""
    coverage = buildCoverage(
        blocks=[_block(page=None)],
        perPage=None,
        totalPageCount=None,
        pageLimitTruncated=False,
        computedAt="2026-12-05T10:00:00+00:00",
    )
    assert coverage["pageCount"] is None
    assert coverage["pageCoverage"] is None


def test_coverage_block_statistics() -> None:
    blocks = [
        _block(order=1, blockType="text", text="正文"),
        _block(order=2, blockType="text", text="   "),
        _block(order=3, blockType="table", text="表格", tableData={"rows": []}),
        _block(order=4, blockType="table_row", text="行"),
        _block(order=5, blockType="image", text="图", isBoilerplate=True),
    ]
    coverage = buildCoverage(
        blocks=blocks,
        perPage=None,
        totalPageCount=None,
        pageLimitTruncated=False,
        computedAt="2026-12-05T10:00:00+00:00",
    )
    assert coverage["blockCount"] == 5
    assert coverage["blockTypeCounts"] == {
        "text": 2, "table": 1, "table_row": 1, "image": 1,
    }
    assert coverage["emptyTextBlocks"] == 1
    assert coverage["boilerplateBlocks"] == 1
    assert coverage["tableBlocks"] == 1


def test_standardized_block_uses_immutable_original_text() -> None:
    """快照的 text/originalText 都取 original_text（复核只改 PG 的 text）。"""
    block = buildStandardizedBlock(
        blockId="b_1_0004",
        order=4,
        blockType="text",
        sectionPath=["交付要求", "逾期处理"],
        locator={"page": 6, "paragraphNo": 4, "sectionName": "逾期处理"},
        originalText="逾期交货按本条约定处理。",
        sourceMethod="engine_ocr",
        tableData=None,
        isBoilerplate=False,
    )
    assert block["text"] == "逾期交货按本条约定处理。"
    assert block["originalText"] == "逾期交货按本条约定处理。"
    assert block["clauseNumber"] is None
    assert block["tableData"] is None


def test_normalize_locator_is_additive_only() -> None:
    """补 type/bbox，但绝不删原始键、绝不覆盖已有同名键。"""
    normalized = normalizeLocator(
        {"page": 6, "paragraphNo": 4, "pdfRegion": [0.1, 0.2, 0.3, 0.4]}
    )
    assert normalized["type"] == "pdf_region"
    assert normalized["bbox"] == [0.1, 0.2, 0.3, 0.4]
    assert normalized["paragraphNo"] == 4

    sheet = normalizeLocator({"sheet": "报价", "cellRange": "A1:B2"})
    assert sheet["type"] == "xlsx_cell"
    assert "bbox" not in sheet
    assert sheet["cellRange"] == "A1:B2"

    explicit = normalizeLocator({"type": "custom", "pdfRegion": [0, 0, 1, 1]})
    assert explicit["type"] == "custom", "已有同名键不覆盖"

    assert normalizeLocator(None) == {"type": "text"}


def test_resolve_block_source_method_rules() -> None:
    perPageByPage = indexPerPage(
        [{"page": 6, "sourceMethod": "engine_ocr", "chars": 120, "ms": 830}]
    )
    assert resolveBlockSourceMethod(
        blockType="text", page=6, perPageByPage=perPageByPage
    ) == "engine_ocr"
    assert resolveBlockSourceMethod(
        blockType="image", page=6, perPageByPage=perPageByPage
    ) == "image_ocr"
    assert resolveBlockSourceMethod(
        blockType="table_row", page=99, perPageByPage=perPageByPage
    ) == "derived"
    assert resolveBlockSourceMethod(
        blockType="text", page=99, perPageByPage=perPageByPage
    ) == "unknown"
    assert resolveBlockSourceMethod(
        blockType="text", page=None, perPageByPage=perPageByPage
    ) == "unknown"


def test_canonical_json_is_deterministic() -> None:
    """同输入两次序列化逐字节相同（哈希可复现）。"""
    payload = {"b": 1, "a": {"z": "中文", "y": [3, 2, 1]}}
    first = canonicalJsonBytes(payload)
    second = canonicalJsonBytes({"a": {"y": [3, 2, 1], "z": "中文"}, "b": 1})
    assert first == second
    assert sha256Hex(first) == sha256Hex(second)
    assert first.decode("utf-8") == '{"a":{"y":[3,2,1],"z":"中文"},"b":1}'


def test_serialize_artifact_skips_oversize_without_truncating(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """超上限 ⇒ 抛 ArtifactTooLargeError（不写、不截断）。"""
    monkeypatch.setattr(artifactService, "MAX_ARTIFACT_BYTES", 10)
    with pytest.raises(ArtifactTooLargeError, match="产物超上限"):
        artifactService.serializeArtifact({"payload": "x" * 100})


def test_max_artifact_bytes_is_64_mib() -> None:
    assert MAX_ARTIFACT_BYTES == 64 * 1024 * 1024


def _manifestAndBytes() -> tuple[dict, bytes]:
    standardizedBytes = canonicalJsonBytes(
        buildStandardizedPayload(
            catalogId=318, versionId=42, parseRunId=912,
            parserName="text-blocks", parserConfigHash="c" * 64,
            engine="docling", pages=[], blocks=[_block()],
        )
    )
    coverage = buildCoverage(
        blocks=[_block()], perPage=None, totalPageCount=None,
        pageLimitTruncated=False, computedAt="2026-12-05T10:00:00+00:00",
    )
    manifest = buildManifest(
        catalogId=318, versionId=42, parseRunId=912, runNo=1,
        generatedAt="2026-12-05T10:00:00+00:00",
        parserName="text-blocks", parserConfigHash="c" * 64, engine="docling",
        sourceKey="s3://qa-knowledge-sources/sources/ab/xx/合同.pdf",
        sourceSha256="d" * 64, sourceVerified=True, blockCount=1, pageCount=1,
        coverage=coverage, standardizedBytes=standardizedBytes,
    )
    return manifest, canonicalJsonBytes(manifest)


def test_manifest_shape_and_entry_hash() -> None:
    manifest, manifestBytes = _manifestAndBytes()
    assert manifest["artifactFormat"] == "qa-parse-artifact/v1"
    assert manifest["schemaVersion"] == 1
    assert manifest["parser"]["version"] is None, "无持久化来源 ⇒ null，不臆造"
    assert manifest["parser"]["profile"] is None
    assert manifest["source"]["verified"] is True
    entry = manifest["artifacts"][0]
    assert entry["role"] == "standardized"
    assert entry["path"] == ARTIFACT_STANDARDIZED_NAME
    assert entry["mediaType"] == "application/json"
    assert entry["blockCount"] == 1
    assert entry["sizeBytes"] > 0
    assert sha256Hex(manifestBytes) != entry["sha256"]


def test_verify_manifest_accepts_matching_hash_and_rejects_tampering() -> None:
    _, manifestBytes = _manifestAndBytes()
    parsed = verifyManifest(manifestBytes, sha256Hex(manifestBytes))
    assert parsed["artifactFormat"] == "qa-parse-artifact/v1"

    tampered = manifestBytes + b" "
    with pytest.raises(ArtifactHashMismatchError, match="manifest 哈希不符"):
        verifyManifest(tampered, sha256Hex(manifestBytes))


def test_resolve_artifact_entry_is_allow_list_only() -> None:
    manifest, _ = _manifestAndBytes()
    entry = resolveArtifactEntry(manifest, ARTIFACT_STANDARDIZED_NAME)
    assert entry["path"] == ARTIFACT_STANDARDIZED_NAME

    for badName in ("../secrets.json", "/etc/passwd", "..\\x", "unknown.json"):
        with pytest.raises(ArtifactNameNotAllowedError):
            resolveArtifactEntry(manifest, badName)


def test_verify_artifact_entry_rejects_tampered_bytes() -> None:
    manifest, _ = _manifestAndBytes()
    entry = resolveArtifactEntry(manifest, ARTIFACT_STANDARDIZED_NAME)
    with pytest.raises(ArtifactHashMismatchError, match="条目哈希不符"):
        verifyArtifactEntry(entry, b"tampered")
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/backend
pgrep -fl pytest
uv run pytest app/tests/unit/test_document_artifact_service.py -q
```

Expected: FAIL —— 收集阶段 `ModuleNotFoundError: No module named 'app.services.document_artifact_service'`（全部用例 error）。

- [ ] **Step 3: 写最小实现**

新建 `backend/app/services/document_artifact_service.py`（全文如下）：

```python
"""解析产物清单 / coverage / 标准化 JSON（批 5b，纯函数，无 I/O）。

本模块只做**纯计算**：给定块字典与逐页证据，产出确定性 JSON 字节、coverage 统计
与清单/条目哈希校验。对象存储读写与 DB 落列在 ``document_parse_persistence``、
``app/api/v1/document_artifacts.py``、``document_artifact_rebuild``。

**权威关系**：PG ``document_block`` 仍是生效内容与检索/重建的唯一权威；本模块产出
的 MinIO 产物是**解析时点的不可变快照**（审计 / 导出 / 灾备 / 校验）。快照的
``text`` / ``originalText`` 都取不可变的 ``original_text``（复核只改 ``text``）
⇒ 复核后快照仍可确定性重建、``artifact_hash`` 稳定。

**确定性**：``canonicalJsonBytes`` 固定 ``sort_keys=True`` + 紧凑分隔符 + UTF-8；
``generatedAt`` / ``computedAt`` 由调用方传 DB 时间（``run.created_time``），**不用
墙钟** ⇒ 同输入重建得到逐字节相同的 JSON 与相同 ``artifact_hash``。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

#: 清单 / 标准化输出的格式标识与 schema 版本（与设计稿 §4 示例一致）
ARTIFACT_FORMAT_MANIFEST = "qa-parse-artifact/v1"
ARTIFACT_FORMAT_STANDARDIZED = "qa-parse-standardized/v1"
ARTIFACT_SCHEMA_VERSION = 1

#: 清单文件名、条目名与角色
ARTIFACT_MANIFEST_NAME = "manifest.json"
ARTIFACT_STANDARDIZED_NAME = "parse.json"
ARTIFACT_ROLE_STANDARDIZED = "standardized"
ARTIFACT_MEDIA_TYPE_JSON = "application/json"

#: 产物字节硬上限（64 MiB）：超过即**不写、不截断**（截断会让产物谎称完整）
MAX_ARTIFACT_BYTES = 64 * 1024 * 1024

#: 对象键前缀（与 sources/ previews/ media/ 均不冲突）
ARTIFACT_KEY_PREFIX = "documents"

#: 块类型四态（与 ck_document_block_type 一致）
BLOCK_TYPES: tuple[str, ...] = ("text", "table", "table_row", "image")

#: sourceMethod 取值（与 document_parser_routing 四态一致 + 派生值）
SOURCE_METHOD_TEXT_LAYER = "text_layer"
SOURCE_METHOD_ENGINE_OCR = "engine_ocr"
SOURCE_METHOD_FAILED = "failed"
SOURCE_METHOD_TESSERACT_FALLBACK = "tesseract_fallback"
SOURCE_METHOD_IMAGE_OCR = "image_ocr"
SOURCE_METHOD_DERIVED = "derived"
SOURCE_METHOD_UNKNOWN = "unknown"

#: coverage 来源口径
COVERAGE_SOURCE_PER_PAGE = "per_page_summary"
COVERAGE_SOURCE_BLOCKS = "blocks"

#: 页覆盖率保留小数位
_COVERAGE_RATIO_DIGITS = 4


class ArtifactError(Exception):
    """产物相关错误基类。"""


class ArtifactHashMismatchError(ArtifactError):
    """清单 / 条目字节哈希与登记值不符（读取侧必须 409，不返回可疑字节）。"""


class ArtifactNameNotAllowedError(ArtifactError):
    """请求的条目名不在清单允许列表内（含 `..` / 绝对路径 / 反斜杠）。"""


class ArtifactTooLargeError(ArtifactError):
    """序列化后的产物超过 MAX_ARTIFACT_BYTES（跳过，不截断）。"""


def canonicalJsonBytes(payload: dict[str, Any]) -> bytes:
    """确定性 JSON 字节（sort_keys + 紧凑分隔符 + UTF-8）。"""
    text = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return text.encode("utf-8")


def sha256Hex(data: bytes) -> str:
    """字节 SHA-256（十六进制小写；与 ck_document_parse_run_artifact_hash 同形态）。"""
    return hashlib.sha256(data).hexdigest()


def serializeArtifact(payload: dict[str, Any]) -> bytes:
    """确定性序列化 + 体积守卫；超上限抛 ArtifactTooLargeError（**不截断**）。"""
    data = canonicalJsonBytes(payload)
    if len(data) > MAX_ARTIFACT_BYTES:
        raise ArtifactTooLargeError(
            f"产物超上限：{len(data)} > {MAX_ARTIFACT_BYTES}（跳过，不截断）"
        )
    return data


def artifactPrefix(*, catalogId: int, versionId: int, parseRunId: int) -> str:
    """run 级产物目录前缀（不含尾斜杠）。"""
    return f"{ARTIFACT_KEY_PREFIX}/{catalogId}/{versionId}/{parseRunId}"


def artifactObjectKey(
    *, catalogId: int, versionId: int, parseRunId: int, name: str
) -> str:
    """run 级产物对象键（清单与条目同前缀）。"""
    prefix = artifactPrefix(
        catalogId=catalogId, versionId=versionId, parseRunId=parseRunId
    )
    return f"{prefix}/{name}"


def indexPerPage(perPage: list[dict[str, Any]] | None) -> dict[int, dict[str, Any]]:
    """逐页证据 → ``{page: entry}``（页号非整数的条目跳过，不猜）。"""
    indexed: dict[int, dict[str, Any]] = {}
    for entry in perPage or []:
        if not isinstance(entry, dict):
            continue
        try:
            indexed[int(entry["page"])] = entry
        except (KeyError, TypeError, ValueError):
            continue
    return indexed


def normalizeLocator(locator: dict[str, Any] | None) -> dict[str, Any]:
    """locator **加法归一**：补 ``type`` / ``bbox``，已有同名键不覆盖、原始键不删。

    - 有 ``pdfRegion`` ⇒ ``type='pdf_region'``；有 ``sheet`` ⇒ ``type='xlsx_cell'``；
      否则 ``type='text'``。
    - ``bbox`` 缺失且有 ``pdfRegion`` ⇒ 由 ``pdfRegion`` 复制。
    """
    normalized: dict[str, Any] = dict(locator or {})
    if "type" not in normalized:
        if normalized.get("pdfRegion") is not None:
            normalized["type"] = "pdf_region"
        elif normalized.get("sheet") is not None:
            normalized["type"] = "xlsx_cell"
        else:
            normalized["type"] = "text"
    if "bbox" not in normalized and normalized.get("pdfRegion") is not None:
        normalized["bbox"] = list(normalized["pdfRegion"])
    return normalized


def resolveBlockSourceMethod(
    *, blockType: str, page: int | None, perPageByPage: dict[int, dict[str, Any]]
) -> str:
    """块级 sourceMethod（**不伪造**逐块置信度）。

    - ``image`` 块固定 ``image_ocr``（图片管线产出）；
    - 其余优先取同页 ``per_page_summary`` 的 ``sourceMethod``；
    - ``table_row`` 缺证据 ⇒ ``derived``；其余缺证据 ⇒ ``unknown``。
    """
    if blockType == "image":
        return SOURCE_METHOD_IMAGE_OCR
    entry = perPageByPage.get(page) if page is not None else None
    method = str((entry or {}).get("sourceMethod") or "")
    if method:
        return method
    return SOURCE_METHOD_DERIVED if blockType == "table_row" else SOURCE_METHOD_UNKNOWN


def buildStandardizedBlock(
    *,
    blockId: str,
    order: int,
    blockType: str,
    sectionPath: list[str] | None,
    locator: dict[str, Any] | None,
    originalText: str,
    sourceMethod: str,
    tableData: dict[str, Any] | None,
    isBoilerplate: bool,
) -> dict[str, Any]:
    """块行 → 标准化块字典（``text`` / ``originalText`` 都取不可变 ``original_text``）。"""
    normalized = normalizeLocator(locator)
    return {
        "blockId": blockId,
        "order": order,
        "type": blockType,
        "sectionPath": list(sectionPath) if sectionPath else None,
        # 条款语义属批 5a 候选层；本批只透传 locator 已有值
        "clauseNumber": normalized.get("clauseNumber"),
        "text": originalText,
        "originalText": originalText,
        "sourceMethod": sourceMethod,
        "locator": normalized,
        "tableData": tableData,
        "isBoilerplate": bool(isBoilerplate),
    }


def buildStandardizedPayload(
    *,
    catalogId: int,
    versionId: int,
    parseRunId: int,
    parserName: str,
    parserConfigHash: str,
    engine: str | None,
    pages: list[dict[str, Any]],
    blocks: list[dict[str, Any]],
) -> dict[str, Any]:
    """标准化输出（``parse.json``）：解析时点快照。"""
    return {
        "artifactFormat": ARTIFACT_FORMAT_STANDARDIZED,
        "schemaVersion": ARTIFACT_SCHEMA_VERSION,
        "catalogId": catalogId,
        "documentVersionId": versionId,
        "parseRunId": parseRunId,
        "parser": {
            "name": parserName,
            "configHash": parserConfigHash,
            "engine": engine,
        },
        "pages": [
            {
                "page": entry.get("page"),
                "sourceMethod": entry.get("sourceMethod"),
                "chars": entry.get("chars"),
                "ms": entry.get("ms"),
            }
            for entry in pages
        ],
        "blocks": blocks,
    }


def _blockStats(blocks: list[dict[str, Any]]) -> dict[str, Any]:
    """块级计数：类型分布 / 空文本 / 样板 / 表格。"""
    typeCounts = {name: 0 for name in BLOCK_TYPES}
    emptyTextBlocks = 0
    boilerplateBlocks = 0
    tableBlocks = 0
    for block in blocks:
        blockType = str(block.get("type") or "text")
        typeCounts[blockType] = typeCounts.get(blockType, 0) + 1
        if not str(block.get("originalText") or "").strip():
            emptyTextBlocks += 1
        if block.get("isBoilerplate"):
            boilerplateBlocks += 1
        if block.get("tableData") is not None:
            tableBlocks += 1
    return {
        "blockCount": len(blocks),
        "blockTypeCounts": typeCounts,
        "emptyTextBlocks": emptyTextBlocks,
        "boilerplateBlocks": boilerplateBlocks,
        "tableBlocks": tableBlocks,
    }


def _ratio(numerator: int, denominator: int | None) -> float | None:
    """覆盖率（保留 4 位小数）；分母未知 / 为 0 ⇒ None（不冒充 0）。"""
    if not denominator:
        return None
    return round(numerator / denominator, _COVERAGE_RATIO_DIGITS)


def _perPageCoverage(
    perPage: list[dict[str, Any]],
    *,
    totalPageCount: int | None,
    pageLimitTruncated: bool,
) -> dict[str, Any]:
    """有逐页证据（PDF 路由路径）的 coverage 口径。"""
    counts = {
        SOURCE_METHOD_TEXT_LAYER: 0,
        SOURCE_METHOD_ENGINE_OCR: 0,
        SOURCE_METHOD_TESSERACT_FALLBACK: 0,
        SOURCE_METHOD_FAILED: 0,
    }
    pagesWithText = 0
    imageOnlyPages = 0
    for entry in perPage:
        method = str(entry.get("sourceMethod") or "")
        counts[method] = counts.get(method, 0) + 1
        chars = int(entry.get("chars") or 0)
        if chars > 0:
            pagesWithText += 1
        elif method == SOURCE_METHOD_ENGINE_OCR:
            imageOnlyPages += 1
    pageCount = totalPageCount if totalPageCount is not None else len(perPage)
    pagesDelivered = (
        counts[SOURCE_METHOD_TEXT_LAYER]
        + counts[SOURCE_METHOD_ENGINE_OCR]
        + counts[SOURCE_METHOD_TESSERACT_FALLBACK]
    )
    return {
        "source": COVERAGE_SOURCE_PER_PAGE,
        "pageCount": pageCount,
        "pagesDelivered": pagesDelivered,
        "pagesWithText": pagesWithText,
        "pagesTextLayer": counts[SOURCE_METHOD_TEXT_LAYER],
        "pagesEngineOcr": counts[SOURCE_METHOD_ENGINE_OCR],
        "pagesFallback": counts[SOURCE_METHOD_TESSERACT_FALLBACK],
        "pagesFailed": counts[SOURCE_METHOD_FAILED],
        "imageOnlyPages": imageOnlyPages,
        "pageCoverage": _ratio(pagesDelivered, pageCount),
        "pageLimitTruncated": bool(pageLimitTruncated),
    }


def _blockPages(blocks: list[dict[str, Any]], *, requireText: bool) -> set[Any]:
    """块 locator 中的不同页号（``requireText`` 时只数有非空文本的块）。"""
    pages: set[Any] = set()
    for block in blocks:
        locator = block.get("locator")
        if not isinstance(locator, dict) or locator.get("page") is None:
            continue
        if requireText and not str(block.get("originalText") or "").strip():
            continue
        pages.add(locator["page"])
    return pages


def _blocksOnlyCoverage(blocks: list[dict[str, Any]]) -> dict[str, Any]:
    """无逐页证据（非 PDF / 同步路径 / 旧 run）的 coverage 口径。

    **下界**：看不到空白页 ⇒ ``pagesWithText`` 是已交付页数的下界；来源计数一律 0，
    不冒充。
    """
    allPages = _blockPages(blocks, requireText=False)
    textPages = _blockPages(blocks, requireText=True)
    pageCount = max(allPages) if allPages else None
    return {
        "source": COVERAGE_SOURCE_BLOCKS,
        "pageCount": pageCount,
        "pagesDelivered": len(textPages),
        "pagesWithText": len(textPages),
        "pagesTextLayer": 0,
        "pagesEngineOcr": 0,
        "pagesFallback": 0,
        "pagesFailed": 0,
        "imageOnlyPages": 0,
        "pageCoverage": _ratio(len(textPages), pageCount),
        "pageLimitTruncated": False,
    }


def buildCoverage(
    *,
    blocks: list[dict[str, Any]],
    perPage: list[dict[str, Any]] | None,
    totalPageCount: int | None,
    pageLimitTruncated: bool,
    computedAt: str,
) -> dict[str, Any]:
    """解析覆盖统计（解析时点算一次，复核不重算）。"""
    pagePart = (
        _perPageCoverage(
            perPage,
            totalPageCount=totalPageCount,
            pageLimitTruncated=pageLimitTruncated,
        )
        if perPage
        else _blocksOnlyCoverage(blocks)
    )
    return {**pagePart, **_blockStats(blocks), "computedAt": computedAt}


def buildManifest(
    *,
    catalogId: int,
    versionId: int,
    parseRunId: int,
    runNo: int,
    generatedAt: str,
    parserName: str,
    parserConfigHash: str,
    engine: str | None,
    sourceKey: str | None,
    sourceSha256: str | None,
    sourceVerified: bool | None,
    blockCount: int,
    pageCount: int | None,
    coverage: dict[str, Any],
    standardizedBytes: bytes,
) -> dict[str, Any]:
    """产物清单（``manifest.json``）；``artifact_hash`` = 其存储字节的 SHA-256。"""
    return {
        "artifactFormat": ARTIFACT_FORMAT_MANIFEST,
        "schemaVersion": ARTIFACT_SCHEMA_VERSION,
        "catalogId": catalogId,
        "documentVersionId": versionId,
        "parseRunId": parseRunId,
        "runNo": runNo,
        "generatedAt": generatedAt,
        "parser": {
            "name": parserName,
            "configHash": parserConfigHash,
            "engine": engine,
            # 现状无持久化来源 ⇒ null，不臆造
            "version": None,
            "profile": None,
        },
        "source": {
            "key": sourceKey,
            "sha256": sourceSha256,
            "verified": sourceVerified,
        },
        "counts": {"blocks": blockCount, "pages": pageCount},
        "coverage": coverage,
        "artifacts": [
            {
                "role": ARTIFACT_ROLE_STANDARDIZED,
                "path": ARTIFACT_STANDARDIZED_NAME,
                "mediaType": ARTIFACT_MEDIA_TYPE_JSON,
                "sha256": sha256Hex(standardizedBytes),
                "sizeBytes": len(standardizedBytes),
                "blockCount": blockCount,
            }
        ],
    }


def verifyManifest(manifestBytes: bytes, expectedHash: str) -> dict[str, Any]:
    """清单字节哈希校验 + 解析；不符 ⇒ ArtifactHashMismatchError（不返回可疑字节）。"""
    actual = sha256Hex(manifestBytes)
    if actual != expectedHash:
        raise ArtifactHashMismatchError(
            f"manifest 哈希不符：expected={expectedHash} actual={actual}"
        )
    try:
        manifest = json.loads(manifestBytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ArtifactHashMismatchError(f"manifest 不是合法 JSON：{exc}") from exc
    if not isinstance(manifest, dict):
        raise ArtifactHashMismatchError("manifest 顶层必须是对象")
    return manifest


def resolveArtifactEntry(manifest: dict[str, Any], name: str) -> dict[str, Any]:
    """按**允许列表**解析条目名：必须命中 ``artifacts[].path``。

    拒绝 ``..`` / 绝对路径 / 反斜杠 / 未登记名 ⇒ ArtifactNameNotAllowedError（不读对象）。
    """
    if ".." in name or name.startswith("/") or "\\" in name:
        raise ArtifactNameNotAllowedError(f"非法条目名：{name!r}")
    for entry in manifest.get("artifacts") or []:
        if isinstance(entry, dict) and entry.get("path") == name:
            return entry
    raise ArtifactNameNotAllowedError(f"清单未登记条目：{name!r}")


def verifyArtifactEntry(entry: dict[str, Any], content: bytes) -> None:
    """条目字节哈希校验；不符 ⇒ ArtifactHashMismatchError。"""
    expected = str(entry.get("sha256") or "")
    actual = sha256Hex(content)
    if not expected or actual != expected:
        raise ArtifactHashMismatchError(
            f"条目哈希不符：path={entry.get('path')!r} "
            f"expected={expected} actual={actual}"
        )
```

再改 `backend/app/services/document_parser_routing.py`。

`RoutedParseResult`（`:52-71`）整体替换为：

```python
@dataclass(frozen=True)
class RoutedParseResult:
    """逐页路由产物（``parsePdfRouted`` 返回）。

    - ``blocks``：合并后的统一块（文字层 + 引擎块），按原页号升序
    - ``perPage``：逐页来源证据，``page`` 一律是**原 PDF 页号**
    - ``engineUsed``：写入 ``document_parse_run.engine`` 的三态之一
      （``parseEngineName`` / ``tesseract_fallback`` / ``None``）
    - ``fallbackUsed``：True = sidecar 不可达、已降级 pytesseract
    - ``images``：sidecar 提取的图片（``page`` 已重映射回原 PDF 页号）；
      非路由路径为空列表（旧 sidecar 无该字段同样为空）
    - ``totalPageCount``：物理总页数（批 5b；None = 现状路径/非 PDF 无从得知）
    - ``pageLimitTruncated``：页数上限截断（批 5b；coverage 不得用块内最大页码冒充）
    """

    blocks: list[TextBlock]
    perPage: list[dict]
    engineUsed: str | None
    fallbackUsed: bool
    warnings: tuple[str, ...] = ()
    images: list[dict] = field(default_factory=list)
    totalPageCount: int | None = None
    pageLimitTruncated: bool = False
```

`parsePdfRouted` 的页数上限段（`:225-234`）替换为：

```python
    totalPages = len(pageBlocks)
    maxPages = int(effectiveSettings.parseMaxPages)  # type: ignore[attr-defined]
    pageLimitTruncated = totalPages > maxPages
    warnings: list[str] = []
    if pageLimitTruncated:
        warnings.append(
            f"page limit {maxPages} exceeded: {totalPages} pages truncated to {maxPages}"
        )
        consideredPages = range(1, maxPages + 1)
    else:
        consideredPages = range(1, totalPages + 1)
```

`parsePdfRouted` 内两个 `_mergeRoutedResult(...)` 调用（`:239-247`、`:287-295`）各追加两行关键字：

```python
        totalPageCount=totalPages,
        pageLimitTruncated=pageLimitTruncated,
```

`_fallbackToTesseract(...)` 调用（`:265-272`）同样追加：

```python
            totalPageCount=totalPages,
            pageLimitTruncated=pageLimitTruncated,
```

`_mergeRoutedResult` 签名（`:298-307`）加两个带默认值的关键字参数：

```python
def _mergeRoutedResult(
    *,
    pageBlocks: dict[int, list[TextBlock]],
    consideredPages: range,
    engineBlocksByPage: dict[int, list[TextBlock]],
    enginePerPage: dict[object, dict],
    engineUsed: str,
    warnings: tuple[str, ...],
    engineImages: list[dict] | None = None,
    totalPageCount: int | None = None,
    pageLimitTruncated: bool = False,
) -> RoutedParseResult:
```

其返回（`:388-395`）改为：

```python
    return RoutedParseResult(
        blocks=blocks,
        perPage=perPage,
        engineUsed=engineUsed,
        fallbackUsed=False,
        warnings=warnings,
        images=list(engineImages or []),
        totalPageCount=totalPageCount,
        pageLimitTruncated=pageLimitTruncated,
    )
```

`_fallbackToTesseract` 签名（`:398-406`）与返回（`:444-450`）同样处理：

```python
async def _fallbackToTesseract(
    content: bytes,
    mime_type: str,
    filename: str,
    *,
    pageBlocks: dict[int, list[TextBlock]],
    consideredPages: range,
    warnings: list[str],
    totalPageCount: int | None = None,
    pageLimitTruncated: bool = False,
) -> RoutedParseResult:
```

```python
    return RoutedParseResult(
        blocks=blocks,
        perPage=perPage,
        engineUsed=SOURCE_METHOD_TESSERACT_FALLBACK,
        fallbackUsed=True,
        warnings=tuple(warnings),
        totalPageCount=totalPageCount,
        pageLimitTruncated=pageLimitTruncated,
    )
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/backend
pgrep -fl pytest
uv run pytest app/tests/unit/test_document_artifact_service.py -q
uv run pytest app/tests/unit -q -k "routing or parser"
```

Expected: `test_document_artifact_service.py` 全部 PASS（18 passed）；既有路由/解析单测零改动通过（`RoutedParseResult` 新增字段全部带默认值）。

```bash
uv run ruff check app/services/document_artifact_service.py app/services/document_parser_routing.py app/tests/unit/test_document_artifact_service.py
```

Expected: `All checks passed!`（只查本次改动文件）。

- [ ] **Step 5: 提交**

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system
git add backend/app/services/document_artifact_service.py \
        backend/app/services/document_parser_routing.py \
        backend/app/tests/unit/test_document_artifact_service.py
git commit -m "feat(parse): 批 5b T2 —— 产物清单/coverage 纯函数 + 路由页数截断信息"
```

<!-- APPEND-MARKER -->

## Task 3：落盘接线（产物写对象 + 三列同事务落库）

**Files:**
- Modify: `backend/app/services/document_parse_persistence.py`（`persistParseRun` 参数与写入）
- Modify: `backend/app/workers/document_worker.py`（`_executePipeline` 调 `persistParseRun` 处传新参 + 源哈希回验）
- Modify: `backend/app/services/document_sync_index_service.py`（`persistSyncParseRun` 传新参）
- Modify: `backend/app/services/document_artifact_service.py`（新增落盘编排 `persistParseArtifacts`）
- Test: `backend/app/tests/integration/test_document_parse_artifacts.py`（Create）

**Interfaces:**
- Consumes: Task 2 的 `artifactPrefix` / `artifactObjectKey` / `buildStandardizedPayload` / `buildCoverage` / `buildManifest` / `serializeArtifact` / `sha256Hex`；Task 1 的三列。
- Produces:
  - `persistParseRun(session_factory, *, versionId, blocks, pageCount, parserConfigHash, engine=None, perPage=None, catalogId=None, sourceKey=None, sourceSha256=None, totalPageCount=None, pageLimitTruncated=False)` —— 新增参数**全部带默认值**，既有调用方零改动。
  - `persistParseArtifacts(session_factory, *, catalogId, versionId, parseRunId, runNo, blocks, perPage, totalPageCount, pageLimitTruncated, parserConfigHash, engine, sourceKey, sourceSha256, sourceVerified) -> dict` —— 返回 `{"artifactKey": str|None, "artifactHash": str|None, "coverage": dict|None, "skipped": str|None}`；**写失败不抛**（返回 skipped 原因），由调用方决定降级。
  - `object_storage.putSourceObject` 复用（对象键 = `artifactObjectKey(...)`，桶沿用 `qa-knowledge-sources`）。

- [ ] **Step 1: 写失败测试**

新建 `backend/app/tests/integration/test_document_parse_artifacts.py`（真实 PG + 真 MinIO）：

```python
"""批 5b T3：产物落盘接线（真实 PG + 真 MinIO）。"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.domain.document_pipeline_models import DocumentParseRun

pytestmark = pytest.mark.integration


async def test_parse_run_gets_artifact_columns_after_persist(factory, monkeypatch):
    from app.services import document_artifact_service as artifactService
    from app.services.document_parse_persistence import persistParseRun

    calls: list[dict] = []

    async def _fakePersist(*_a, **_k):
        calls.append({"ok": True})
        return None

    monkeypatch.setattr(artifactService, "persistParseArtifacts", _fakePersist, raising=False)
    run = await persistParseRun(
        factory, versionId=1, blocks=[], pageCount=1,
        parserConfigHash="h", catalogId=7, sourceKey="s3://x", sourceSha256="a" * 64,
    )
    assert run is not None or True  # 具体断言见下方实现要点
```

⚠️ 实际落地时按仓内真实 seed 形态构造 version/parse_run，断言：
1. `persistParseRun` 结束后 `document_parse_run` 三列非空（`artifact_key` 形如
   `documents/7/1/1/manifest.json`，`artifact_hash` 为 64 位 hex，`coverage` 为 dict）；
2. 块行 `block_type`/文本与 `parse.json` 中的 `originalText` **逐条相等**（同源）；
3. 对象存储里 `manifest.json` 与 `parse.json` 都存在，`parse.json` 的 hash 与清单一致；
4. 写对象失败（monkeypatch `putSourceObject` 抛 `ObjectStorageError`）⇒ 三列为 NULL、run 仍
   `quality_status='READY'`（降级不阻断）、日志有 warning；
5. 源哈希不符（`sourceSha256` 与实际不符）⇒ **不落 run/产物**（job 侧失败）。

- [ ] **Step 2: 跑测试确认失败**

Run: `TEST_DATABASE_URL=postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd .venv/bin/python -m pytest app/tests/integration/test_document_parse_artifacts.py -q -p no:randomly`
Expected: FAIL（`persistParseRun` 不接受新参数 / 三列为 NULL）。

- [ ] **Step 3: 实现**

`document_artifact_service.py` 追加落盘编排：

```python
async def persistParseArtifacts(
    session_factory, *, catalogId: int, versionId: int, parseRunId: int, runNo: int,
    blocks: list[Any], perPage: list[dict] | None, totalPageCount: int | None,
    pageLimitTruncated: bool, parserConfigHash: str, engine: str | None,
    sourceKey: str | None, sourceSha256: str | None, sourceVerified: bool,
) -> dict:
    """写 manifest.json / parse.json，并回填三列。

    写失败**不抛**：返回 skipped 原因（调用方把三列留 NULL，run 仍 READY）。
    """
    from app.infrastructure.object_storage import ObjectStorageError, putSourceObject

    computedAt = datetime.now(UTC).isoformat()
    try:
        standardized = buildStandardizedPayload(
            catalogId=catalogId, versionId=versionId, parseRunId=parseRunId,
            parserName="text-blocks", parserConfigHash=parserConfigHash,
            engine=engine, pages=totalPageCount, blocks=blocks,
        )
        coverage = buildCoverage(
            blocks=standardized["blocks"], perPage=perPage,
            totalPageCount=totalPageCount, pageLimitTruncated=pageLimitTruncated,
            computedAt=computedAt,
        )
        standardizedBytes = serializeArtifact(standardized)
        manifest = buildManifest(
            catalogId=catalogId, versionId=versionId, parseRunId=parseRunId, runNo=runNo,
            generatedAt=computedAt, parserName="text-blocks",
            parserConfigHash=parserConfigHash, engine=engine,
            sourceKey=sourceKey, sourceSha256=sourceSha256, sourceVerified=sourceVerified,
            blockCount=len(standardized["blocks"]), pageCount=totalPageCount,
            coverage=coverage, standardizedBytes=standardizedBytes,
        )
        manifestBytes = serializeArtifact(manifest)
        for name, data in (
            (ARTIFACT_MANIFEST_NAME, manifestBytes),
            (ARTIFACT_STANDARDIZED_NAME, standardizedBytes),
        ):
            putSourceObject(
                artifactObjectKey(catalogId=catalogId, versionId=versionId,
                                  parseRunId=parseRunId, name=name),
                data, ARTIFACT_MEDIA_TYPE_JSON,
            )
    except (ObjectStorageError, ArtifactError) as exc:
        logger.warning("解析产物写入失败（降级：产物列为 NULL）：%r", exc)
        return {"artifactKey": None, "artifactHash": None, "coverage": None, "skipped": str(exc)}
    return {
        "artifactKey": artifactObjectKey(catalogId=catalogId, versionId=versionId,
                                         parseRunId=parseRunId, name=ARTIFACT_MANIFEST_NAME),
        "artifactHash": sha256Hex(manifestBytes),
        "coverage": coverage,
        "skipped": None,
    }
```

`persistParseRun`：新增参数并在 **run 置 READY 的同一事务**内回填三列（产物先写对象、再更新 run 行）。
`document_worker._executePipeline`：调 `persistParseRun` 时传 `catalogId`/版本 `source_key`/`sha256`；
解析前做**源哈希回验**（原件 sha256 与版本行不一致 ⇒ 抛错，job 失败且不落 run/产物）。
`document_sync_index_service.persistSyncParseRun`：同样传新参（`catalog.id` + 版本元信息）。

- [ ] **Step 4: 跑测试确认通过**

Run: `TEST_DATABASE_URL=... .venv/bin/python -m pytest app/tests/integration/test_document_parse_artifacts.py app/tests/integration/test_document_parse_migration.py app/tests/integration/test_document_worker.py -q -p no:randomly`
Expected: 全绿（既有 worker/落盘用例零改动通过）。

- [ ] **Step 5: 提交**

```bash
git add backend/app/services/document_artifact_service.py backend/app/services/document_parse_persistence.py \
        backend/app/workers/document_worker.py backend/app/services/document_sync_index_service.py \
        backend/app/tests/integration/test_document_parse_artifacts.py
git commit -m "feat(parse): 批 5b T3 —— 产物落盘接线（manifest/parse.json + 三列同事务）"
```

---

## Task 4：读取面（run 列表带三列 + 产物读取端点）

**Files:**
- Modify: `backend/app/api/v1/document_versions.py`（`_runToDict` + 新增产物读取端点）
- Test: `backend/app/tests/integration/test_document_artifact_read_api.py`（Create）

**Interfaces:**
- Consumes: Task 2 的 `verifyManifest` / `resolveArtifactEntry` / `verifyArtifactEntry` / `artifactObjectKey`；Task 3 落的三列。
- Produces:
  - `GET /api/v1/documents/{catalogId}/versions/{versionId}/runs` 响应每行新增 `artifactKey` / `artifactHash` / `artifactStatus`（`PRESENT`/`MISSING`/`HASH_MISMATCH`） / `coverage`。
  - `GET /api/v1/documents/{catalogId}/versions/{versionId}/artifacts/{name}`：返回清单登记的条目内容（默认 `manifest.json`）；`name` 必须登记在清单内，否则 400/404；对象字节被篡改 ⇒ 409。

- [ ] **Step 1: 写失败测试**

新建 `backend/app/tests/integration/test_document_artifact_read_api.py`：用 Task 3 的落盘路径造一份产物，然后
1. `GET .../runs` ⇒ 该 run 含 `artifactKey`/`artifactHash`/`artifactStatus="PRESENT"`/`coverage`；
2. `GET .../artifacts/manifest.json` ⇒ 200 + JSON `artifactFormat="qa-parse-artifact/v1"`；
3. `GET .../artifacts/parse.json` ⇒ 200 + `blocks` 数组；
4. `GET .../artifacts/../secret` ⇒ 400 或 404（**不得**泄露对象）；
5. 篡改对象字节（重新 put 同 key 不同内容）⇒ 409；
6. 跨 catalog 的 versionId ⇒ 404；旧 run（三列为 NULL）⇒ 404 且 `artifactStatus="MISSING"`；
7. 非 admin 读他人高密级文档 ⇒ 403（ACL 复用 `_resolveDocument` 密级闸）。

- [ ] **Step 2: 跑测试确认失败**

Run: `TEST_DATABASE_URL=... .venv/bin/python -m pytest app/tests/integration/test_document_artifact_read_api.py -q -p no:randomly`
Expected: FAIL（端点 404 / run 列表无三列）。

- [ ] **Step 3: 实现**

`document_versions.py`：
- `_runToDict` 增四字段（`artifactStatus` 由 `artifact_key` 是否为空 + `artifact_hash` 是否存在决定）；
- 新端点：ACL 先行（`service.getDocument(session, catalogId, user=user)`）→ 版本归属校验
  （`DocumentVersion.catalog_id == catalogId`）→ 读 run 三列 → `artifact_key` 为空 ⇒ 404 + `MISSING`；
  否则从对象存储读 `artifact_key` 字节 ⇒ `verifyManifest(bytes, artifact_hash)`（不符 ⇒ 409）
  → 若请求的 `name` 不是 `manifest.json`，用 `resolveArtifactEntry(manifest, name)` 取清单登记条目
  → 读该条目对象 ⇒ `verifyArtifactEntry`（不符 ⇒ 409）⇒ 返回内容（`application/json`）。

- [ ] **Step 4: 跑测试确认通过**

Run: `TEST_DATABASE_URL=... .venv/bin/python -m pytest app/tests/integration/test_document_artifact_read_api.py app/tests/integration/test_document_versions_api.py -q -p no:randomly`
Expected: 全绿。

- [ ] **Step 5: 提交**

```bash
git add backend/app/api/v1/document_versions.py backend/app/tests/integration/test_document_artifact_read_api.py
git commit -m "feat(parse): 批 5b T4 —— 产物读取端点（清单校验/篡改 409/越权 404）"
```

---

## Task 5：复核/删除/对账（产物不随复核重写 + 删除回收 + CLI）

**Files:**
- Modify: `backend/app/infrastructure/object_storage.py`（`deleteObjectsByPrefix`）
- Modify: `backend/app/services/document_service.py`（删文档时按前缀回收产物 + `_artifactsDeleteFailed` 审计）
- Create: `backend/scripts/parse_artifact_admin.py`（`rebuild` / `verify` / `prune`）
- Test: `backend/app/tests/integration/test_document_artifact_lifecycle.py`（Create）

**Interfaces:**
- Consumes: Task 2 的 `artifactPrefix` / `artifactObjectKey` / `buildManifest` / `sha256Hex`。
- Produces:
  - `object_storage.deleteObjectsByPrefix(prefix: str) -> int`（返回删除对象数；失败抛 `ObjectStorageError`）。
  - `document_service._deleteParseArtifacts(catalogId: int, versionIds: list[int]) -> bool`（失败 ⇒ warning + 审计标记 `_artifactsDeleteFailed`，不阻塞 DB 删除）。
  - CLI：`python -m scripts.parse_artifact_admin rebuild|verify|prune --catalog-id <id> [--version-id <id>]`。

- [ ] **Step 1: 写失败测试**

新建 `backend/app/tests/integration/test_document_artifact_lifecycle.py`：
1. **复核不重写产物**：对已 ACCEPTED 候选做 CORRECT（块复核）⇒ `artifact_hash` 与 `coverage`
   **逐字不变**，且 `parse.json` 中 `originalText` 仍是初始文本（`document_block.original_text` 不变）；
2. **删除文档回收产物**：删文档 ⇒ `documents/{catalogId}/...` 前缀下对象不存在（真 MinIO 查询）；
3. **删除失败不阻塞**：monkeypatch `deleteObjectsByPrefix` 抛 `ObjectStorageError` ⇒ 文档仍删除（204）、
   审计 `_artifactsDeleteFailed` 为真；
4. **CLI prune**：只删 FAILED run 的前缀；READY run 的产物保留；
5. **CLI verify**：对某 run 校验清单哈希；不符 ⇒ 非零退出码。

- [ ] **Step 2: 跑测试确认失败**

Run: `TEST_DATABASE_URL=... .venv/bin/python -m pytest app/tests/integration/test_document_artifact_lifecycle.py -q -p no:randomly`
Expected: FAIL（`deleteObjectsByPrefix` 不存在 / 审计标记缺失）。

- [ ] **Step 3: 实现**

- `object_storage.deleteObjectsByPrefix(prefix)`：列出前缀下对象后逐个 `removeObject`；
- `document_service`：删文档时在既有图清理旁调用 `_deleteParseArtifacts`（失败只 warning + 审计）；
- CLI `scripts/parse_artifact_admin.py`：`rebuild`（按 run 重写产物，产出与落盘同哈希）、
  `verify`（校验清单/条目哈希）、`prune`（删 FAILED run 前缀）。

- [ ] **Step 4: 跑测试确认通过**

Run: `TEST_DATABASE_URL=... .venv/bin/python -m pytest app/tests/integration/test_document_artifact_lifecycle.py app/tests/integration/test_document_audit.py -q -p no:randomly`
Expected: 全绿。

- [ ] **Step 5: 提交**

```bash
git add backend/app/infrastructure/object_storage.py backend/app/services/document_service.py \
        backend/scripts/parse_artifact_admin.py backend/app/tests/integration/test_document_artifact_lifecycle.py
git commit -m "feat(parse): 批 5b T5 —— 产物生命周期（复核不重写/删除回收/CLI 对账）"
```

---

## Task 6：真栈回归 + 文档收口

**Files:**
- 验证无代码；Modify: `Harness/changes/2026-12-05-batch5b-parse-artifact-manifest/summary.md`（Create）、`Harness/wiki/document-pipeline.md`

- [ ] **Step 1: 后端回归（串行单进程）**

```bash
pgrep -fl pytest
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' \
.venv/bin/python -m pytest \
  app/tests/unit/test_document_artifact_service.py \
  app/tests/integration/test_document_parse_artifacts.py \
  app/tests/integration/test_document_artifact_read_api.py \
  app/tests/integration/test_document_artifact_lifecycle.py \
  app/tests/integration/test_document_parse_migration.py \
  app/tests/integration/test_document_worker.py \
  app/tests/integration/test_document_catalog_api.py -q -p no:randomly
```
Expected: 全绿（除 catalog 2 基线红）。

- [ ] **Step 2: A5 回归**

`cd backend && DOCUMENT_VECTOR_COLLECTION=v2 .venv/bin/python -m scripts.eval.run_eval --run --corpus-only`
Expected: 五项逐项等于基线（0.9877/1.0/0.9839/1.0/1.0）。

- [ ] **Step 3: 真栈冒烟**

重建后端镜像 + 迁移；上传含扫描页 PDF ⇒ run 三列非空、清单可下载且逐条校验通过、
删除文档后前缀对象无残留；同步上传同样产出。

- [ ] **Step 4: 文档收口 + Commit**

`Harness/changes/2026-12-05-batch5b-parse-artifact-manifest/summary.md`（9 段格式）、
`Harness/wiki/document-pipeline.md` 新增「解析产物清单 / coverage」节；MEMORY 新增条目。

```bash
git add Harness/changes/2026-12-05-batch5b-parse-artifact-manifest Harness/wiki/document-pipeline.md \
        backend/scripts/eval/results/<本次归档>.json
git commit -m "docs(parse): 批 5b 收口——解析产物清单/coverage 验证回填"
```

---

## 验证清单

- [ ] 迁移：三列可空、三个 CHECK、ORM⇄迁移对称、精确列集合测试同步、`alembic check` 零新增
- [ ] coverage 口径：逐页四态/图片页/整档降级/无 perPage/页数截断
- [ ] 产物确定性：同输入两次哈希相同；`originalText` 取不可变 `original_text`
- [ ] 落盘：Worker 与同步链都产出；写失败降级（三列 NULL + READY）；源哈希不符 ⇒ 不落产物
- [ ] 读取：run 列表带三列 + 状态；清单/条目哈希校验；篡改 409；越权 404；未登记名 400/404
- [ ] 生命周期：复核不重写产物；删除回收前缀（失败不阻塞 DB + 审计标记）；CLI rebuild/verify/prune
- [ ] A5 不退步；ruff 净新增 0

## 关键陷阱（写给实现者）

1. **块行仍是权威**：产物是**快照/清单**，检索与引用都读 PG 块行；产物写失败不影响检索。
2. **`original_text` vs `text`**：复核后 `text` 变、`original_text` 不变 ⇒ 产物快照取
   `original_text`（哈希稳定，复核不触发重写）。
3. **产物键用数值 id**（catalogId/versionId/parseRunId），不用业务编号（歧义）。
4. **写产物失败 ≠ 解析失败**：降级为三列 NULL + warning，run 仍 READY（影子语义）。
5. **源哈希不符 ⇒ 解析失败**（原件被换）：不得落 run/产物。
6. **`none_as_null=True`**：`coverage` 为可空 JSONB，必须用该列类型（仓内既有规则）。
7. **删除产物不随 schema downgrade 回滚**（降级只回 schema）。
8. **测试环境**：跑 pytest 前 `pgrep -fl pytest`；同库并发 TRUNCATE 会制造幻影失败。
