# 批 5c：运行看板 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 给文档入库链路做一块管理看板：队列等待/阶段耗时/失败率/复核率/可用证据比例/有效召回率，一个只读端点 + 一个前端页。

**Architecture:** 后端新增 `ops_dashboard_service`（只读聚合 + 30s TTL 缓存 + 单请求内 `REPEATABLE READ READ ONLY` 事务）与 `ops_dashboard_schemas`（CamelModel DTO）；`GET /api/v1/ops-dashboard/summary` admin-only，在 `main.py` 与 `tests/_testapp.py` **双注册**。前端新增 `/ops-dashboard` 页（30s 轮询 + `useTablePagination` 分页 + i18n 双语），菜单挂 `section.foundation`。

**Tech Stack:** FastAPI + SQLAlchemy 2 async（asyncpg）+ Alembic + React/TS + antd + vitest。

**Spec:** `docs/superpowers/specs/2026-12-05-batch5c-ops-dashboard-design.md`（唯一需求来源）

## Global Constraints

- **分母为 0 ⇒ 比例返回 `null`**，绝不返回 `0.0`（与 A5 `pageHitRate` 口径一致）。
- `sampleCount < MIN_PERCENTILE_SAMPLES(=5)` ⇒ `p50Ms`/`p95Ms` 返回 `null`，`avgMs`/`maxMs` 照常。
- 窗口：半开 `[since, until)`，按**终态时间 `finished_at`** 落窗；前端只传 `windowHours`（1..720），服务端算 UTC 窗口。
- 同一请求内全部聚合跑在**一个只读 `REPEATABLE READ` 事务**里（分子分母同快照），结束 rollback。
- **admin-only**（`requireAdmin`）；暴露队列深度与原始 `error_code`，只给 admin。
- **双注册**：`backend/app/main.py` 与 `backend/app/tests/_testapp.py` 同 prefix/tags/依赖，位置紧邻 `retrieval_eval`。
- 缓存：模块级 TTL 30s，key=`(windowHours, recallEngine)`，只缓存成功响应，`asyncio.Lock` 防击穿；测试用 `clearOpsDashboardCache()`。
- `dataNotes[].code` 用**词表**（`LEGACY_QUEUE_WAIT_MISSING` / `NO_PUBLISHED_PARSE_RUN` / `CONTRACT_DOCS_WITHOUT_CANDIDATES` / `NO_RECALL_RUN` / `RECALL_SNAPSHOT_STALE`），响应里不放中文 prose（前端映射 i18n）。
- 迁移：`document_processing_job` 加 `first_started_at` / `attempt_started_at` / `finished_at`（均 timestamptz 可空）+ 6 个索引；`down_revision` 取实施时 head 的下一个可用号，**不写死版本号**。
- 前端：统一用 `useTablePagination`（仓库分页模板，禁硬编码 `pagination={{pageSize:N}}`）；TS strict / 无 `any` / 不用 `.at()`；i18n 双语（zh-CN + en-US）。
- 真实 PG 串行单进程（跑 pytest 前 `pgrep -fl pytest`，有别的进程就停下报告）；函数 < 50 行；文件 ≤ 800；ruff 只查改动文件（既有债不算）。

## 文件结构图

```
backend/
  app/domain/document_pipeline_models.py     # 改：3 个时间列 + ORM 索引
  app/domain/ops_dashboard_schemas.py       # 新：DTO（CamelModel）
  app/services/ops_dashboard_service.py     # 新：聚合 + 缓存 + 严重度
  app/api/v1/ops_dashboard.py               # 新：只读端点
  app/main.py                               # 改：注册
  app/tests/_testapp.py                     # 改：注册
  app/tests/unit/test_ops_dashboard_metrics.py       # 新：纯函数单测
  app/tests/integration/test_ops_dashboard_api.py    # 新：端点集成
frontend/src/
  api/opsDashboard.ts                       # 新
  types/opsDashboard.ts                     # 新
  pages/OpsDashboardPage.tsx                # 新
  App.tsx / i18n/zh-CN.ts / i18n/en-US.ts   # 改：路由 + 文案
  tests/OpsDashboard.test.tsx                # 新
backend/scripts/seed_menu_config.py         # 改：菜单项
```

---

### Task 1: 迁移 + ORM 三列

**Files:**
- Create: `backend/alembic/versions/0196_ops_dashboard_job_times.py`（版本号按实施时 head 定）
- Modify: `backend/app/domain/document_pipeline_models.py`
- Test: `backend/app/tests/integration/test_document_pipeline_models.py`（既有精确列集合断言同步）

**Interfaces:**
- Produces: `DocumentProcessingJob.first_started_at` / `.attempt_started_at` / `.finished_at`（均 `Mapped[datetime | None]`）+ 6 个索引（见下）。

- [ ] **Step 1: 写失败测试**

在 `app/tests/integration/test_document_pipeline_models.py` 的精确列集合断言里加三列，并新增：

```python
async def test_job_time_columns_nullable_and_indexed(client):
    from sqlalchemy import inspect as saInspect
    async with dbModule.getSessionFactory()() as s:
        insp = saInspect(await s.connection())
        cols = {c["name"]: c for c in insp.get_columns("document_processing_job")}
        for name in ("first_started_at", "attempt_started_at", "finished_at"):
            assert name in cols
            assert cols[name]["nullable"] is True
        idx = {i["name"] for i in insp.get_indexes("document_processing_job")}
        assert "ix_document_job_finished_at" in idx
        assert "ix_document_job_first_started_at" in idx
```

- [ ] **Step 2: RED**

Run: `TEST_DATABASE_URL=... .venv/bin/python -m pytest app/tests/integration/test_document_pipeline_models.py -q -p no:randomly`
Expected: FAIL（列不存在）。

- [ ] **Step 3: 实现**

ORM（`document_pipeline_models.py`）：

```python
    #: 首次被 Worker 领取的时间（批 5c 看板：队列等待 = first_started_at - created_time）
    first_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: 当前 attempt 开始时间（阶段耗时基准）
    attempt_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: 终态时间（失败或成功；窗口按它落）
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
```

`__table_args__` 追加 6 个索引：`ix_document_job_finished_at`、`ix_document_job_first_started_at`、`ix_document_job_attempt_started_at`、`ix_document_job_state_stage`、`ix_document_job_kind_stage`、`ix_document_job_created_at`。

迁移：`revision` = 实施时 head 的下一个可用号；`down_revision` = 实施时 `alembic heads`；`upgrade()` 加三列 + 六索引；`downgrade()` 反向（先 drop 索引再 drop 列）。

- [ ] **Step 4: GREEN**

Run: `DATABASE_URL=...qa_metadata_test_sdd .venv/bin/alembic upgrade head && DATABASE_URL=... .venv/bin/alembic check`
Expected: upgrade 成功；check 零新增 diff；模型测试绿。

- [ ] **Step 5: 提交**

```bash
git add backend/alembic/versions/0196_ops_dashboard_job_times.py \
        backend/app/domain/document_pipeline_models.py \
        backend/app/tests/integration/test_document_pipeline_models.py
git commit -m "feat(ops): 批 5c T1 —— 任务时间列与看板索引（迁移）"
```

---

### Task 2: Worker 写任务时间戳（三列的写入方）

**Files:**
- Modify: `backend/app/workers/document_worker.py`（领取 SQL / 成功 SQL / 失败 SQL / RETRY 回队 SQL）
- Modify: `backend/app/api/v1/document_jobs.py`（`_retryFailedJob` 的 RETRY 回队 SQL）
- Test: `backend/app/tests/integration/test_document_worker.py`（追加）、`backend/app/tests/integration/test_document_jobs_api.py`（追加）

**Interfaces:**
- Consumes: Task 1 的三列 `first_started_at` / `attempt_started_at` / `finished_at`。
- Produces: 三列被真实写入（否则看板窗口恒空）。

- [ ] **Step 1: 写失败测试**

在 `app/tests/integration/test_document_worker.py` 追加：
1. 领取任务后（`claimNextJob`）⇒ `first_started_at` 与 `attempt_started_at` 非空；
2. `finishJob(ok=True)` 后 ⇒ `finished_at` 非空、`attempt_started_at` 保留；
3. 失败回队（`ok=False`，未达上限）⇒ `finished_at` **为空**（未终态）、`attempt_started_at` 保留 ⇒ 下次领取刷新；
4. 失败达上限（FAILED）⇒ `finished_at` 非空；
5. `POST /documents/{id}/jobs` kind=RETRY ⇒ 该行 `finished_at` 清空（新一轮 attempt）、`attempt` 归零。

- [ ] **Step 2: RED**

Run: `TEST_DATABASE_URL=...qa_metadata_test_sdd TEST_NEO4J_URI=bolt://localhost:7688 .venv/bin/python -m pytest app/tests/integration/test_document_worker.py -q -p no:randomly`
Expected: 新用例 FAIL（三列恒 NULL）。

- [ ] **Step 3: 实现**

`app/workers/document_worker.py`：
- 领取 SQL（`:88` 附近）：`SET state='LEASED', lease_token=:token, lease_until=:until, first_started_at = COALESCE(first_started_at, :now), attempt_started_at = :now`
- 成功 SQL（`:158`）：追加 `finished_at = :now`
- 失败 SQL（`:168`）：`finished_at = CASE WHEN attempt + 1 >= :max_attempts THEN :now ELSE NULL END`（未终态 ⇒ 保持空）
- `app/api/v1/document_jobs.py` `_retryFailedJob` 的回队 SQL：追加 `finished_at = NULL, attempt_started_at = NULL`（新一轮 attempt 从零算；`first_started_at` 保留 ⇒ 累计首次等待）

- [ ] **Step 4: GREEN**

Run: 同 Step 2 命令 + `app/tests/integration/test_document_jobs_api.py`
Expected: 全绿（既有 worker 用例零回归）。

- [ ] **Step 5: 提交**

```bash
git add backend/app/workers/document_worker.py backend/app/api/v1/document_jobs.py         backend/app/tests/integration/test_document_worker.py backend/app/tests/integration/test_document_jobs_api.py
git commit -m "feat(ops): 批 5c T2 —— Worker 写任务时间戳（首次领取/终态/RETRY 重置）"
```

---

### Task 3: 索引补强（0198）+ 历史终态时间戳回填

**Files:**
- Create: `backend/alembic/versions/0198_ops_dashboard_indexes.py`
- Modify: `backend/app/domain/document_pipeline_models.py`（`DocumentProcessingJob.__table_args__` 补部分索引）
- Create: `backend/scripts/backfill_job_timestamps.py`
- Test: `backend/app/tests/integration/test_document_pipeline_models.py`（追加）

**Interfaces:**
- Consumes: Task 1 的三列；Task 2 的写入方。
- Produces:
  - 迁移 **0198**：`ix_document_job_finished_at` 改为**部分索引** `WHERE finished_at IS NOT NULL`；补跨表索引
    `ix_document_parse_run_created_at(document_parse_run.created_time)`、
    `ix_document_index_run_created_at(document_index_run.created_time)`（看板的 parse/index 耗时查询要扫这两表）。
  - 回填脚本 `python -m scripts.backfill_job_timestamps`：把**历史终态**行
    （`state IN ('SUCCEEDED','FAILED')` 且 `finished_at IS NULL`）的 `finished_at` 设为 `updated_time`，
    并把 `first_started_at`/`attempt_started_at` 置 NULL（历史行没有可靠取值 ⇒ 不冒充）；
    可重复执行（幂等）；输出受影响行数。

- [ ] **Step 1: 写失败测试**

在 `app/tests/integration/test_document_pipeline_models.py` 追加：
1. `ix_document_job_finished_at` 是**部分索引**（inspector 的 `dialect_options` 含 `postgresql_where`，
   或直接查 `pg_indexes.indexdef` 含 `WHERE`）；新列**无 server_default**（`cols[name].get("default") is None`）；
2. 两条跨表索引存在（`pg_indexes` 查 `document_parse_run` / `document_index_run`）；
3. 回填脚本幂等：造一行 `state='SUCCEEDED'` 且 `finished_at IS NULL` ⇒ 跑脚本后 `finished_at == updated_time`；
   再跑一次行数不变。

- [ ] **Step 2: RED**

Run: `TEST_DATABASE_URL=...qa_metadata_test_sdd .venv/bin/python -m pytest app/tests/integration/test_document_pipeline_models.py -q -p no:randomly`
Expected: 新断言 FAIL（部分索引/跨表索引/回填脚本不存在）。

- [ ] **Step 3: 实现**

- 迁移 0198（down_revision 0197）：删普通索引 `ix_document_job_finished_at` → 建**部分索引**
  `... ON document_processing_job (finished_at) WHERE finished_at IS NOT NULL`；另建两条跨表索引；
  ORM `__table_args__` 同步（部分索引用 `sa.Index(..., postgresql_where=sa.text("finished_at IS NOT NULL"))`）。
- 回填脚本 `backend/scripts/backfill_job_timestamps.py`：连接 DB（读 `DATABASE_URL`），
  `UPDATE document_processing_job SET finished_at = updated_time WHERE state IN ('SUCCEEDED','FAILED') AND finished_at IS NULL`，
  再 `UPDATE ... SET first_started_at = NULL, attempt_started_at = NULL WHERE first_started_at IS NULL`（无操作，幂等）；
  打印受影响行数；`--dry-run` 可只统计不写。

- [ ] **Step 4: GREEN**

Run: 同 Step 2 命令 + `alembic upgrade head`（两库）+ `alembic check`（零新增）
Expected: 全绿。

- [ ] **Step 5: 提交**

```bash
git add backend/alembic/versions/0198_ops_dashboard_indexes.py         backend/app/domain/document_pipeline_models.py backend/scripts/backfill_job_timestamps.py         backend/app/tests/integration/test_document_pipeline_models.py
git commit -m "feat(ops): 批 5c T3 —— 部分/跨表索引（0198）+ 历史终态时间戳回填脚本"
```

---

### Task 4: 指标聚合服务（纯函数 + 查询层 + 缓存）

**Files:**
- Create: `backend/app/services/ops_dashboard_service.py`
- Test: `backend/app/tests/unit/test_ops_dashboard_metrics.py`（Create）

**Interfaces:**
- Produces:
  - `OPS_DASHBOARD_CACHE_TTL_SECONDS = 30.0`、`MIN_PERCENTILE_SAMPLES = 5`
  - `percentiles(samples: list[int]) -> dict`（`sampleCount/avgMs/p50Ms/p95Ms/maxMs`；样本 <5 ⇒ p50/p95 为 None；空 ⇒ 全 None/0）
  - `ratio(numerator: int, denominator: int) -> float | None`（denominator=0 ⇒ None）
  - `severityFor(*, queueOldestSeconds: int | None, failureRate: float | None, recallStale: bool | None) -> dict`（`{"queue","failure","recall"}` ∈ `ok|warn|bad`）
  - `async collectDashboard(session, *, windowHours: int, recallEngine: str, now: datetime) -> dict`（全部聚合；只读 `REPEATABLE READ` 事务；返回设计稿 DTO 形状）
  - `async getDashboardSummary(session_factory, *, windowHours: int, recallEngine: str) -> dict`（30s TTL 缓存 + `asyncio.Lock`）
  - `clearOpsDashboardCache() -> None`
  - `DATA_NOTE_CODES: frozenset[str]`

- [ ] **Step 1: 写失败测试**

```python
"""批 5c T2：看板指标纯函数（无 DB）。"""
from __future__ import annotations

from app.services.ops_dashboard_service import (
    DATA_NOTE_CODES, MIN_PERCENTILE_SAMPLES, percentiles, ratio, severityFor,
)


def test_ratio_returns_null_when_denominator_zero():
    assert ratio(0, 0) is None
    assert ratio(3, 4) == 0.75


def test_percentiles_null_for_small_samples():
    out = percentiles([100, 200])
    assert out["sampleCount"] == 2
    assert out["p50Ms"] is None and out["p95Ms"] is None
    assert out["avgMs"] == 150 and out["maxMs"] == 200


def test_percentiles_values_with_enough_samples():
    out = percentiles(list(range(1, 11)))
    assert out["sampleCount"] == 10
    assert out["p50Ms"] is not None and out["p95Ms"] is not None
    assert out["maxMs"] == 10


def test_severity_thresholds():
    assert severityFor(queueOldestSeconds=10, failureRate=0.0, recallStale=False)["queue"] == "ok"
    assert severityFor(queueOldestSeconds=100000, failureRate=0.5, recallStale=True)["failure"] == "bad"


def test_data_note_codes_are_closed_vocabulary():
    assert "LEGACY_QUEUE_WAIT_MISSING" in DATA_NOTE_CODES
    assert all(code.isupper() for code in DATA_NOTE_CODES)
```

- [ ] **Step 2: RED**

Run: `.venv/bin/python -m pytest app/tests/unit/test_ops_dashboard_metrics.py -q -p no:randomly`
Expected: `ModuleNotFoundError: app.services.ops_dashboard_service`。

- [ ] **Step 3: 实现**

```python
"""运行看板聚合（批 5c）：只读、30s 缓存、单请求同快照。"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime, timedelta
from typing import Any

logger = logging.getLogger(__name__)

OPS_DASHBOARD_CACHE_TTL_SECONDS = 30.0
MIN_PERCENTILE_SAMPLES = 5
DATA_NOTE_CODES = frozenset({
    "LEGACY_QUEUE_WAIT_MISSING", "NO_PUBLISHED_PARSE_RUN",
    "CONTRACT_DOCS_WITHOUT_CANDIDATES", "NO_RECALL_RUN", "RECALL_SNAPSHOT_STALE",
})

_cache: dict[tuple[int, str], tuple[float, dict]] = {}
_cacheLock = asyncio.Lock()


def ratio(numerator: int, denominator: int) -> float | None:
    """比例；分母为 0 ⇒ None（不返回 0.0，避免假绿）。"""
    if denominator <= 0:
        return None
    return numerator / denominator


def percentiles(samples: list[int]) -> dict[str, Any]:
    """统计；样本 < MIN_PERCENTILE_SAMPLES ⇒ p50/p95 为 None。"""
    ordered = sorted(int(v) for v in samples)
    count = len(ordered)
    if count == 0:
        return {"sampleCount": 0, "avgMs": None, "p50Ms": None, "p95Ms": None, "maxMs": None}
    avg = sum(ordered) / count
    def _pct(p: float) -> int:
        index = max(0, min(count - 1, int(round(p * (count - 1)))))
        return ordered[index]
    enough = count >= MIN_PERCENTILE_SAMPLES
    return {
        "sampleCount": count, "avgMs": round(avg, 1),
        "p50Ms": _pct(0.5) if enough else None,
        "p95Ms": _pct(0.95) if enough else None,
        "maxMs": ordered[-1],
    }
```

`collectDashboard`：在 `async with session_factory() as session:` 内先
`await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))`，
然后依次跑队列/耗时/失败/复核/证据/召回聚合，最后 `await session.rollback()`。
召回读 `retrieval_eval_run` 最新一行（`engine IS NULL` 对应 `recallEngine="baseline"`），算
`ageHours` 与 `stale`（阈值 48h），无行 ⇒ `recall=None` + `dataNotes` 加 `NO_RECALL_RUN`。

- [ ] **Step 4: GREEN**

Run: `.venv/bin/python -m pytest app/tests/unit/test_ops_dashboard_metrics.py -q -p no:randomly`
Expected: 5 passed。

- [ ] **Step 5: 提交**

```bash
git add backend/app/services/ops_dashboard_service.py backend/app/tests/unit/test_ops_dashboard_metrics.py
git commit -m "feat(ops): 批 5c T2 —— 看板指标聚合（比例/分位/严重度 + 只读快照）"
```

---

### Task 5: 只读端点 + DTO + 双注册

**Files:**
- Create: `backend/app/domain/ops_dashboard_schemas.py`
- Create: `backend/app/api/v1/ops_dashboard.py`
- Modify: `backend/app/main.py`、`backend/app/tests/_testapp.py`
- Test: `backend/app/tests/integration/test_ops_dashboard_api.py`（Create）

**Interfaces:**
- Produces: `GET /api/v1/ops-dashboard/summary?windowHours=24&recallEngine=baseline`；DTO 见设计稿「响应 DTO」。
- Consumes: Task 2 的 `getDashboardSummary`；`requireAdmin`（`app/dependencies.py:405-416`）。

- [ ] **Step 1: 写失败测试**

新建 `backend/app/tests/integration/test_ops_dashboard_api.py`：

```python
"""批 5c T3：看板端点（admin-only / 参数校验 / 形状 / 缓存）。"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration
ADMIN = {"X-User-Id": "ops-admin", "X-User-Roles": "admin"}
VIEWER = {"X-User-Id": "ops-viewer", "X-User-Roles": "viewer"}


async def test_summary_requires_admin(client):
    resp = await client.get("/api/v1/ops-dashboard/summary", headers=VIEWER)
    assert resp.status_code == 403


async def test_summary_returns_expected_shape(client):
    resp = await client.get("/api/v1/ops-dashboard/summary?windowHours=24", headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    for key in ("generatedAt", "window", "severity", "queue", "timing",
                "failures", "review", "evidence", "recall", "dataNotes"):
        assert key in body, key
    assert body["window"]["hours"] == 24
    assert body["timing"]["queueWait"]["sampleCount"] >= 0
    assert body["recall"] is None or "metrics" in body["recall"]


async def test_summary_rejects_bad_window(client):
    resp = await client.get("/api/v1/ops-dashboard/summary?windowHours=0", headers=ADMIN)
    assert resp.status_code == 422
```

- [ ] **Step 2: RED**

Run: `TEST_DATABASE_URL=... .venv/bin/python -m pytest app/tests/integration/test_ops_dashboard_api.py -q -p no:randomly`
Expected: FAIL（404 路由不存在）。

- [ ] **Step 3: 实现**

`ops_dashboard.py`：

```python
"""运行看板只读端点（批 5c）。"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query

from app.dependencies import CurrentUser, requireAdmin
from app.domain.ops_dashboard_schemas import OpsDashboardSummaryRead
from app.infrastructure.database import getDb
from app.services.ops_dashboard_service import getDashboardSummary

router = APIRouter(prefix="/ops-dashboard", tags=["ops-dashboard"])


@router.get("/summary", response_model=OpsDashboardSummaryRead)
async def readOpsDashboardSummary(
    windowHours: int = Query(default=24, ge=1, le=720),
    recallEngine: Literal["baseline", "paddle", "docling"] = Query(default="baseline"),
    _admin: CurrentUser = Depends(requireAdmin),
) -> OpsDashboardSummaryRead:
    """看板汇总（admin-only；30s 缓存）。"""
    from app.infrastructure.database import getSessionFactory

    summary = await getDashboardSummary(
        getSessionFactory(), windowHours=windowHours, recallEngine=recallEngine
    )
    return OpsDashboardSummaryRead.model_validate(summary)
```

DTO：`ops_dashboard_schemas.py` 用 `CamelModel`，字段照设计稿「响应 DTO」逐字段声明（比例字段 `float | None`）。

双注册：`main.py` 与 `_testapp.py` 各加

```python
    from app.api.v1 import ops_dashboard
    ...
    app.include_router(
        ops_dashboard.router, prefix="/api/v1",
        tags=["ops-dashboard"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep)],
    )
```

（位置紧邻 `retrieval_eval` 注册；两处 prefix 一致。）

- [ ] **Step 4: GREEN + 路由守卫回归**

Run: `TEST_DATABASE_URL=... .venv/bin/python -m pytest app/tests/integration/test_ops_dashboard_api.py app/tests/integration/test_route_auth_guard.py -q -p no:randomly`
Expected: 全绿（守卫文件能识别新端点已鉴权）。

- [ ] **Step 5: 提交**

```bash
git add backend/app/domain/ops_dashboard_schemas.py backend/app/api/v1/ops_dashboard.py \
        backend/app/main.py backend/app/tests/_testapp.py \
        backend/app/tests/integration/test_ops_dashboard_api.py
git commit -m "feat(ops): 批 5c T3 —— 看板只读端点（admin/缓存/双注册）"
```

---

### Task 6: 前端 API client + 类型

**Files:**
- Create: `frontend/src/api/opsDashboard.ts`
- Create: `frontend/src/types/opsDashboard.ts`
- Test: `frontend/src/tests/opsDashboardApi.test.ts`（Create）

**Interfaces:**
- Produces: `fetchOpsDashboardSummary(params?: {windowHours?: number; recallEngine?: "baseline"|"paddle"|"docling"}) => Promise<OpsDashboardSummary>`。

- [ ] **Step 1: 写失败测试**

```tsx
/** 批 5c T4：看板 API client。 */
import { describe, expect, it, vi } from "vitest";
import { fetchOpsDashboardSummary } from "../api/opsDashboard";

describe("opsDashboard api", () => {
  it("passes windowHours and recallEngine", async () => {
    const get = vi.fn().mockResolvedValue({ data: { generatedAt: "x" } });
    vi.doMock("../api/client", () => ({ httpClient: { get } }));
    await fetchOpsDashboardSummary({ windowHours: 48, recallEngine: "baseline" });
    expect(get).toHaveBeenCalledWith("/ops-dashboard/summary", {
      params: { windowHours: 48, recallEngine: "baseline" },
    });
  });
});
```

- [ ] **Step 2: RED** → Expected: `Module not found: ../api/opsDashboard`。
- [ ] **Step 3: 实现**（照 `frontend/src/api/client.ts` 的 `httpClient` 形态与 camelCase 参数）
- [ ] **Step 4: GREEN** → `cd frontend && npx vitest run src/tests/opsDashboardApi.test.ts` ⇒ 1 passed；`npx tsc --noEmit` 0。
- [ ] **Step 5: 提交** `git add frontend/src/api/opsDashboard.ts frontend/src/types/opsDashboard.ts frontend/src/tests/opsDashboardApi.test.ts && git commit -m "feat(ops-ui): 批 5c T4 —— 看板 API client 与类型"`

---

### Task 7: 前端看板页（路由/菜单/i18n/轮询/分页）

**Files:**
- Create: `frontend/src/pages/OpsDashboardPage.tsx`
- Modify: `frontend/src/App.tsx`、`frontend/src/i18n/zh-CN.ts`、`frontend/src/i18n/en-US.ts`、`backend/scripts/seed_menu_config.py`
- Test: `frontend/src/tests/OpsDashboard.test.tsx`（Create）

**Interfaces:**
- Consumes: Task 4 的 `fetchOpsDashboardSummary`；`useTablePagination`（`frontend/src/utils/useTablePagination.ts`）。
- Produces: 路由 `/ops-dashboard`；菜单项 `item.opsDashboard`（`section.foundation`，path `/ops-dashboard`）。

- [ ] **Step 1: 写失败测试**

```tsx
/** 批 5c T5：看板页渲染。 */
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const summary = {
  generatedAt: "2026-12-05T00:00:00Z",
  window: { hours: 24, since: "x", until: "y" },
  severity: { queue: "ok", failure: "warn", recall: "ok" },
  queue: { active: 2, byState: { QUEUED: 2, LEASED: 0, RUNNING: 0 },
           oldestQueuedSeconds: 30, byStage: [], waitByStageKind: [] },
  timing: { queueWait: { sampleCount: 0, avgMs: null, p50Ms: null, p95Ms: null, maxMs: null },
            parse: { sampleCount: 0, avgMs: null, p50Ms: null, p95Ms: null, maxMs: null },
            index: { sampleCount: 0, avgMs: null, p50Ms: null, p95Ms: null, maxMs: null },
            jobTotal: { sampleCount: 0, avgMs: null, p50Ms: null, p95Ms: null, maxMs: null },
            endToEnd: { sampleCount: 0, avgMs: null, p50Ms: null, p95Ms: null, maxMs: null } },
  failures: { byStage: [], byErrorCode: [], runLevel: { parse: [], index: [] } },
  review: { blocks: { reviewed: 0, total: 0, rate: null, byStatus: {} },
            clauseCandidates: { reviewed: 0, total: 0, rate: null, accepted: 0,
                                acceptanceRate: null, byStatus: {} },
            workInstruction: { graphicRelations: { reviewed: 0, total: 0, rate: null },
                               graphicEvidence: { reviewed: 0, total: 0, rate: null },
                               workbookIssues: { reviewed: 0, total: 0, rate: null } } },
  evidence: { documents: { applicable: 0, withAccepted: 0, aiReady: 0, rate: null },
              clauses: { accepted: 0, reviewed: 0, rate: null } },
  recall: null,
  dataNotes: [],
};

describe("OpsDashboardPage", () => {
  it("渲染队列与耗时卡片", async () => {
    const { OpsDashboardPage } = await import("../pages/OpsDashboardPage");
    render(<OpsDashboardPage />);
    await waitFor(() => expect(screen.getByTestId("ops-queue-active")).toBeTruthy());
  });
});
```

- [ ] **Step 2: RED** → Expected: 模块不存在。
- [ ] **Step 3: 实现**
  - 页面：顶部三张严重度卡（queue/failure/recall）+ 队列表（按 stage/kind）+ 耗时表（timing.* 五行，用 `useTablePagination`）+ 失败率表 + 复核率表 + 证据/召回卡 + `dataNotes` 提示（i18n 映射 code→文案）。
  - 轮询：`useEffect` + `setInterval(30_000)`，卸载清理；`windowHours` Select（24/72/168/720）。
  - 路由：`App.tsx` 加 `<Route path="ops-dashboard" element={<OpsDashboardPage />} />`（放在受 `RequireAuth` 的路由组内）。
  - 菜单：`seed_menu_config.py` 的 `section.foundation` 块加 `{"parent": "section.foundation", "code": "item.opsDashboard", "label_key": "menu.item.opsDashboard", "icon_code": "dashboard", "sort_order": 427, "path": "/ops-dashboard"}`。
  - i18n：zh-CN + en-US 各加 `menu.item.opsDashboard` 与 `opsDashboard.*` 文案（**两端键集必须相同**）。
- [ ] **Step 4: GREEN**
  - `cd frontend && npx vitest run src/tests/OpsDashboard.test.tsx src/i18n` ⇒ 全绿
  - `npx tsc --noEmit` ⇒ 0
  - `npx vitest run`（全量）⇒ 无回归
- [ ] **Step 5: 提交**

```bash
git add frontend/src/pages/OpsDashboardPage.tsx frontend/src/App.tsx \
        frontend/src/i18n/zh-CN.ts frontend/src/i18n/en-US.ts \
        backend/scripts/seed_menu_config.py frontend/src/tests/OpsDashboard.test.tsx
git commit -m "feat(ops-ui): 批 5c T5 —— 运行看板页（队列/耗时/失败/复核/召回）"
```

---

### Task 8: 端到端验证 + A5 + 文档收口

**Files:**
- 验证无代码；Modify: `Harness/changes/2026-12-05-batch5c-ops-dashboard/summary.md`（Create）、`Harness/wiki/document-pipeline.md`、MEMORY

- [ ] **Step 1: 后端回归（串行单进程）**

```bash
pgrep -fl pytest
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' \
.venv/bin/python -m pytest \
  app/tests/unit/test_ops_dashboard_metrics.py \
  app/tests/integration/test_ops_dashboard_api.py \
  app/tests/integration/test_document_pipeline_models.py \
  app/tests/integration/test_document_worker.py \
  app/tests/integration/test_document_catalog_api.py -q -p no:randomly
```
Expected: 全绿（除 catalog 2 基线红）。

- [ ] **Step 2: 前端全量**：`cd frontend && npx vitest run && npx tsc --noEmit` ⇒ 全绿、0 错。
- [ ] **Step 3: A5 回归**：`cd backend && DOCUMENT_VECTOR_COLLECTION=v2 .venv/bin/python -m scripts.eval.run_eval --run --corpus-only` ⇒ 五项逐项等于基线（0.9877/1.0/0.9839/1.0/1.0）。
- [ ] **Step 4: 真栈冒烟**：重建后端 + 前端镜像 + 迁移；`POST /api/v1/ops-dashboard/summary`（admin）返回 200 且六块指标齐全；普通用户 403；前端 `/ops-dashboard` 页可打开并展示队列/耗时/复核/召回。
- [ ] **Step 5: 文档收口 + Commit**

```bash
git add Harness/changes/2026-12-05-batch5c-ops-dashboard Harness/wiki/document-pipeline.md \
        backend/scripts/eval/results/<本次归档>.json
git commit -m "docs(ops): 批 5c 收口——运行看板验证回填"
```

---

## 验证清单

- [ ] 迁移：三列可空 + 6 索引、ORM⇄迁移对称、`alembic check` 零新增
- [ ] 比例分母 0 ⇒ null；样本 <5 ⇒ p50/p95 null
- [ ] 窗口按终态时间；单请求同快照（REPEATABLE READ READ ONLY）
- [ ] admin 403；非法参数 422；端点双注册（main + _testapp）
- [ ] 缓存 30s + `clearOpsDashboardCache()`
- [ ] `dataNotes` 只用词表 code
- [ ] 前端：分页模板、i18n 双语键集一致、30s 轮询清理
- [ ] A5 不退步；前端全量绿；ruff 净新增 0

## 关键陷阱（写给实现者）

1. **比例别用 0 代替「无数据」**：`rate: null` 与 `rate: 0` 语义不同，前端要分别展示。
2. **窗口按 `finished_at`**：只有终态任务落窗；在途任务只出现在队列实时快照。
3. **一个请求一个快照**：所有聚合必须同一事务（否则分子分母跨时刻漂移）。
4. **`requireAdmin` 依赖链**要能被 `test_route_auth_guard.py` 识别（端点不得另起鉴权写法）。
5. **双注册漏一处** ⇒ 集成测试 404（历史上 `/documents` 路由顺序出过同类问题）。
6. **队列等待需要 `first_started_at`**：历史行没有 ⇒ 不进样本 + `dataNotes` 计数（别用 0 冒充）。
7. **前端分页用 `useTablePagination`**：硬编码 `pagination={{pageSize:20}}` 会被
   `listPaginationTemplate.test.ts` 守卫拦下。
8. **测试环境**：跑 pytest 前 `pgrep -fl pytest`；同库并发 TRUNCATE 会制造幻影失败。
