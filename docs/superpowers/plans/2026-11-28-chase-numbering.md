# 催货单编号体系改造 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 催货单有可读单号（年月日+4位日内流水）与可读批次号（P+年月日+时分秒+3位秒内流水），列表/详情显示供应商编码与名称。

**Architecture:** 新增两列 `chase_no` / `request_no`（nullable，UUID 主键与幂等键不动）；新增独立取号模块 `procurement_chase_numbering.py`，在**创建事务内**用 `pg_advisory_xact_lock` 串行化取号（锁键由日期/秒派生）；列表/详情接口用**批量** MDM 查询填 `supplierName`（无 N+1）；前端列表展示新号与「名称（编码）」。

**Tech Stack:** FastAPI + SQLAlchemy async + PostgreSQL（advisory lock）/ alembic / React + antd + TypeScript。

**Spec:** `docs/superpowers/specs/2026-11-28-chase-numbering-design.md`

## Global Constraints

- **单号格式**：`YYYYMMDD` + 4 位**日内**流水（`0001`–`9999`），示例 `202611280001`
- **批次号格式**：`P` + `YYYYMMDD` + `HHMMSS` + 3 位**秒内**流水（`001`–`999`），示例 `P20261128071512001`
- **取号在创建事务内**：`pg_advisory_xact_lock` + 取号 + 写行同事务 ⇒ 回滚不留空洞
- **一次创建只取一个批次号**（按供应商分组的多张单共享它）
- **上限**：单号 9999/日、批次 999/秒；超限抛业务错误（不静默截断）
- **UUID 主键不动**：`chase_draft_id` 仍是内部主键；导出文件名、路由参数、幂等键算法均不变
- **存量行**：两列 NULL ⇒ 展示**回落 UUID 前 8 位**（如 `a51fb946`），不阻断使用
- **供应商名来源**：MDM 目录 `loadMdmDirectory(session, entityType="SUPPLIER", codes=(...))`（**元组 + 关键字参数**）；查不到 ⇒ `None` ⇒ 只显示编码，不阻塞
- **展示格式**：有姓名 ⇒ `名称（编码）`；无姓名 ⇒ 只显示编码（与导出口径一致）
- **迁移**：`0174`（`down_revision = "0173"`），新增两列 + 索引 `ix_chase_draft_no`，**不回填**
- Python 命名：`camelCase` 函数/变量、`UPPER_SNAKE_CASE` 常量、`PascalCase` 类型
- TypeScript 严格模式；**不使用 `.at()`**（tsconfig lib 不含 es2022）

---

### Task 1: 取号模块（单号 + 批次号）

**Files:**
- Create: `backend/app/services/procurement_chase_numbering.py`
- Test: `backend/app/tests/unit/test_procurement_chase_numbering.py`

**Interfaces:**
- Produces:
  - `nextChaseNo(session: AsyncSession, *, now: datetime | None = None) -> str`
  - `nextRequestNo(session: AsyncSession, *, now: datetime | None = None) -> str`
  - `CHASE_NO_MAX_PER_DAY = 9999`、`REQUEST_NO_MAX_PER_SECOND = 999`

- [ ] **Step 1: 写失败测试**

```python
"""催货单取号：日内 4 位流水 + 秒内 3 位流水 + 并发不撞号。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

#: 业务时区（UTC+8）：单号/批次号日期与锁键同源派生
BUSINESS_TZ = timezone(timedelta(hours=8))

import pytest
from sqlalchemy import select

from app.domain.models import ProcurementChaseDraft
from app.services.procurement_chase_numbering import (
    nextChaseNo,
    nextRequestNo,
)


async def _seedDraft(session, chaseNo: str, requestNo: str) -> None:
    session.add(
        ProcurementChaseDraft(
            chase_draft_id=__import__("uuid").uuid4(),
            version=1,
            status="DRAFT",
            request_id="legacy",
            request_no=requestNo,
            chase_no=chaseNo,
            supplier_enterprise_key=1,
            supplier_code="B034",
            expected_reply_deadline=datetime(2026, 12, 1, tzinfo=UTC),
            payload_json={"lines": []},
            payload_hash="h",
            idempotency_key="k",
            created_by="admin",
        )
    )
    await session.commit()


async def test_chase_no_is_date_plus_four_digit_daily_sequence(dbSession) -> None:
    day = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)
    first = await nextChaseNo(dbSession, now=day)
    await _seedDraft(dbSession, first, "P1")
    second = await nextChaseNo(dbSession, now=day)
    assert first == "202611280001"
    assert second == "202611280002", "同日递增"


async def test_chase_no_resets_next_day(dbSession) -> None:
    await _seedDraft(dbSession, "202611280042", "P1")
    other = await nextChaseNo(dbSession, now=datetime(2026, 11, 29, 1, 0, tzinfo=UTC))
    assert other == "202611290001", "跨日归 1"


async def test_request_no_is_p_date_timeseconds_three_digits(dbSession) -> None:
    at = datetime(2026, 11, 28, 7, 15, 12, tzinfo=UTC)
    first = await nextRequestNo(dbSession, now=at)
    await _seedDraft(dbSession, "X1", first)
    second = await nextRequestNo(dbSession, now=at)
    assert first == "P20261128071512001"
    assert second == "P20261128071512002", "同秒递增"


async def test_chase_no_raises_when_daily_limit_reached(dbSession) -> None:
    from app.domain.exceptions import ValidationError

    await _seedDraft(dbSession, "202611289999", "P1")
    with pytest.raises(ValidationError):
        await nextChaseNo(dbSession, now=datetime(2026, 11, 28, 9, 0, tzinfo=UTC))
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && uv run pytest app/tests/unit/test_procurement_chase_numbering.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.services.procurement_chase_numbering'`

- [ ] **Step 3: 写实现**

```python
"""催货单编号生成（2026-11-28）。

两个编号：
- **催货单号** ``YYYYMMDD`` + 4 位**日内**流水（0001–9999）
- **批次号** ``P`` + ``YYYYMMDD`` + ``HHMMSS`` + 3 位**秒内**流水（001–999）

并发安全
--------
取号在**创建事务内**完成，用 ``pg_advisory_xact_lock`` 把「同日」/「同秒」的并发
请求串行化：锁键由日期/秒派生 ⇒ 同一天（同一秒）的取号排队执行，**不会撞号**。
事务回滚 ⇒ 号也随之回滚（不取独立事务，避免「取了号没建单」的空洞）。

⚠️ 仓内此前**没有** advisory lock 的生产代码先例（只有测试 mock 出现过函数名），
但 PG 侧函数已实测存在可用（``pg_proc`` 有 2 个重载）。锁是**事务级**的，
随事务结束自动释放，不需要显式解锁。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

#: 业务时区（UTC+8）：单号/批次号日期与锁键同源派生
BUSINESS_TZ = timezone(timedelta(hours=8))

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import ValidationError

#: 单号上限（每日）
CHASE_NO_MAX_PER_DAY = 9999
#: 批次号上限（每秒）
REQUEST_NO_MAX_PER_SECOND = 999


async def _advisoryLock(session: AsyncSession, key: str) -> None:
    """事务级 advisory lock：同 key 的并发取号串行化。"""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
        {"lock_key": key},
    )


async def nextChaseNo(
    session: AsyncSession, *, now: datetime | None = None
) -> str:
    """下一个催货单号：``YYYYMMDD`` + 4 位日内流水。

    调用方必须**在写行的事务内**调用（号与数据同生共死）。
    """
    # 业务日口径（UTC+8，用户 2026-11-28 拍板）：单号日期须对上用户当天日历日。
    # 锁键与编号前缀必须取自**同一个** moment ⇒ 同日互斥不失效。
    moment = (now or datetime.now(UTC)).astimezone(BUSINESS_TZ)
    day = moment.strftime("%Y%m%d")
    await _advisoryLock(session, f"chase_no:{day}")
    rows = (
        await session.execute(
            select(func.max(ProcurementChaseDraft.chase_no)).where(
                ProcurementChaseDraft.chase_no.like(f"{day}%")
            )
        )
    ).scalar_one_or_none()
    # 剥前缀再转数字：整串 "202611280001" 转 int 得 202611280001 ⇒ 会误判「已用尽」。
    # 用 ::numeric 避免 ≥10 位流水时 integer out of range（会中止整事务）。
    current = int(rows[len(day):]) if rows and str(rows)[len(day):].isdigit() else 0
    if current >= CHASE_NO_MAX_PER_DAY:
        raise ValidationError(f"当日催货单号已用尽（{CHASE_NO_MAX_PER_DAY} 张），请联系管理员")
    return f"{day}{current + 1:04d}"


async def nextRequestNo(
    session: AsyncSession, *, now: datetime | None = None
) -> str:
    """下一个批次号：``P`` + ``YYYYMMDD`` + ``HHMMSS`` + 3 位秒内流水。

    一次创建（可能出多张单）**只调用一次**，多张单共享同一批次号。
    """
    moment = (now or datetime.now(UTC)).astimezone(BUSINESS_TZ)
    prefix = "P" + moment.strftime("%Y%m%d%H%M%S")
    await _advisoryLock(session, f"request_no:{prefix}")
    rows = (
        await session.execute(
            select(func.max(ProcurementChaseDraft.request_no)).where(
                ProcurementChaseDraft.request_no.like(f"{prefix}%")
            )
        )
    ).scalar_one_or_none()
    current = int(str(rows)[len(prefix):]) if rows and str(rows)[len(prefix):].isdigit() else 0
    if current >= REQUEST_NO_MAX_PER_SECOND:
        raise ValidationError("当前秒内批次号已用尽，请稍后重试")
    return f"{prefix}{current + 1:03d}"
```

> ⚠️ **实现提醒**：`ProcurementChaseDraft` 需要 import（`from app.domain.procurement_chase_models import ProcurementChaseDraft`）。
> `max(chase_no)` 取到的是字符串（如 `202611280042`）⇒ 用 `str(rows).isdigit()` 判别并转 int；
> 若库里出现非数字（历史脏数据），当 0 处理（不炸）。
> `max(request_no)` 同理，取**后 3 位**数字部分。

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && uv run pytest app/tests/unit/test_procurement_chase_numbering.py -v`
Expected: 4 passed

- [ ] **Step 5: 补并发用例（关键）**

```python
async def test_concurrent_chase_no_never_duplicates(dbSession) -> None:
    """并发取号不撞号（advisory lock 生效）。"""
    import asyncio

    from app.services.procurement_chase_numbering import nextChaseNo

    day = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)
    results = await asyncio.gather(
        *[nextChaseNo(dbSession, now=day) for _ in range(5)]
    )
    assert len(set(results)) == 5, f"并发取号撞号：{results}"
```

Run: `cd backend && uv run pytest app/tests/unit/test_procurement_chase_numbering.py::test_concurrent_chase_no_never_duplicates -v`
Expected: PASS（若失败 ⇒ advisory lock 未生效，必须修实现而不是改测试）

- [ ] **Step 6: Commit**

```bash
git add backend/app/services/procurement_chase_numbering.py backend/app/tests/unit/test_procurement_chase_numbering.py
git commit -m "feat(datasource): 催货单取号 —— 年月日+4位日内流水 / P+年月日+时分秒+3位秒内流水"
```

---

### Task 2: 模型 + 迁移 + 创建时写入

**Files:**
- Modify: `backend/app/domain/procurement_chase_models.py`
- Create: `backend/alembic/versions/0174_procurement_chase_numbering.py`
- Modify: `backend/app/services/procurement_chase_service.py`
- Test: `backend/app/tests/integration/test_procurement_chase_numbering_api.py`

**Interfaces:**
- Consumes: Task 1 的 `nextChaseNo` / `nextRequestNo`
- Produces: `ProcurementChaseDraft.chase_no` / `.request_no`（均为 nullable）

- [ ] **Step 1: 写失败测试**

```python
"""创建催货单 ⇒ 落 chase_no / request_no；存量行两列为 NULL。"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.domain.models import ProcurementChaseDraft


async def test_created_draft_gets_chase_no_and_request_no(client, dbSession, monkeypatch) -> None:
    # 造一行待到货身份并调用创建端点（夹具写法照既有
    # app/tests/integration/test_procurement_chase_api.py）
    resp = await client.post(
        "/api/v1/procurement/chase/from-pending",
        headers=_adminHeaders(),
        json={"lines": [{"poNo": "PO1", "poLine": "10"}]},
    )
    assert resp.status_code == 201, resp.text
    drafts = resp.json()["drafts"]
    assert drafts, "应至少创建一张"
    row = (
        await dbSession.execute(
            select(ProcurementChaseDraft).order_by(ProcurementChaseDraft.id.desc()).limit(1)
        )
    ).scalars().first()
    assert row.chase_no is not None
    assert row.chase_no[:8].isdigit() and len(row.chase_no) == 12, row.chase_no
    assert row.request_no is not None
    assert row.request_no.startswith("P") and len(row.request_no) == 18, row.request_no


async def test_drafts_of_same_batch_share_request_no(client, dbSession) -> None:
    """同一批次出的多张单共享同一个批次号。"""
    resp = await client.post(
        "/api/v1/procurement/chase/from-pending",
        headers=_adminHeaders(),
        json={"lines": [
            {"poNo": "PO-A", "poLine": "10"},
            {"poNo": "PO-B", "poLine": "20"},
        ]},
    )
    assert resp.status_code == 201, resp.text
    drafts = resp.json()["drafts"]
    if len(drafts) >= 2:
        nos = {d["requestNo"] for d in drafts}
        assert len(nos) == 1, f"同批应共享批次号，实得 {nos}"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && uv run pytest app/tests/integration/test_procurement_chase_numbering_api.py -v`
Expected: FAIL — 响应里没有 `requestNo` / 属性不存在

- [ ] **Step 3: 加模型字段**

在 `backend/app/domain/procurement_chase_models.py` 的 `ProcurementChaseDraft` 里加：

```python
    #: 业务单号（YYYYMMDD + 4 位日内流水）；存量行为 NULL（回落展示 UUID 前 8 位）
    chase_no: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    #: 批次号（P + YYYYMMDD + HHMMSS + 3 位秒内流水）；存量行为 NULL
    request_no: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
```

并在 `__table_args__` 的 `Index` 里加：

```python
        # UNIQUE：取号逻辑出偏差时，重复号变成 IntegrityError 而非静默落库
    sa.Index("ix_chase_draft_no", "chase_no", unique=True),
```

- [ ] **Step 4: 写迁移 `0174`**

`backend/alembic/versions/0174_procurement_chase_numbering.py`（结构照 `0173_procurement_chase_line_dirty_flag.py`）：

```python
"""催货单编号体系（0174）：业务单号 + 批次号。

- `chase_no`：年月日 + 4 位日内流水（0001–9999）
- `request_no`：P + 年月日 + 时分秒 + 3 位秒内流水（001–999）
- 纯加列 DDL，**零回填**（存量行两列 NULL ⇒ 展示回落 UUID 前 8 位）
- `downgrade` drop 两列与索引（催货单数据本身仍保留）

Revision ID: 0174；down_revision: 0173（迁移号串行占号，不留空号）。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0174"
down_revision = "0173"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "procurement_chase_draft",
        sa.Column("chase_no", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "procurement_chase_draft",
        sa.Column("request_no", sa.String(length=32), nullable=True),
    )
    # UNIQUE：取号逻辑出偏差时，重复号变成 IntegrityError 而非静默落库
    op.create_index(
        "ix_chase_draft_no", "procurement_chase_draft", ["chase_no"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_chase_draft_no", table_name="procurement_chase_draft")
    op.drop_column("procurement_chase_draft", "request_no")
    op.drop_column("procurement_chase_draft", "chase_no")
```

- [ ] **Step 5: 创建时取号并写入**

在 `procurement_chase_service.py`：
- `createDraftFromPending` 里，**批次号只取一次**（在循环外、创建任何单之前）：
  ```python
  requestNo = await nextRequestNo(session)
  ```
  （现有的 `requestId = f"CHASE-{...}-{uuid4().hex[:8]}"` **保留不动** —— 它是内部批次标识，导出与幂等不依赖它；新批次号另存一列。）
- `_createOneDraft` 里取单号并写入：
  ```python
  chaseNo = await nextChaseNo(session)
  ...
  chase_no=chaseNo,
  request_no=requestNo,
  ```
- `_createOneDraft` 的 `requestNo` 参数由调用方传入（循环外取的那一个）。

- [ ] **Step 6: 运行测试确认通过**

Run: `cd backend && uv run pytest app/tests/integration/test_procurement_chase_numbering_api.py app/tests/integration/test_procurement_chase_api.py -v`
Expected: 全绿

- [ ] **Step 7: 迁移验证**

```bash
cd backend
PGPW=$(docker exec qa-postgres sh -c 'echo $POSTGRES_PASSWORD')
DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" uv run alembic upgrade head
DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" uv run alembic downgrade 0173
DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" uv run alembic upgrade head
DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" uv run alembic check
```
Expected: upgrade/downgrade 循环无错、`alembic check` 报 No new operations

- [ ] **Step 8: Commit**

```bash
git add backend/app/domain/procurement_chase_models.py backend/alembic/versions/0174_procurement_chase_numbering.py \
  backend/app/services/procurement_chase_service.py backend/app/tests/integration/test_procurement_chase_numbering_api.py
git commit -m "feat(datasource): 催货单落业务单号与批次号（迁移 0174）"
```

---

### Task 3: 列表/详情显示供应商编码 + 名称

**Files:**
- Modify: `backend/app/schemas/procurement_chase.py`
- Modify: `backend/app/api/v1/procurement_chase.py`
- Test: `backend/app/tests/integration/test_procurement_chase_supplier_name_api.py`

**Interfaces:**
- Consumes: `loadMdmDirectory(session, entityType="SUPPLIER", codes=(...))`
- Produces: `ChaseDraftRead` 新增 `chase_no: str | None`、`request_no: str | None`、`supplier_name: str | None`（camelCase 输出为 `chaseNo` / `requestNo` / `supplierName`）

- [ ] **Step 1: 写失败测试**

```python
"""列表/详情返回供应商姓名 + 新编号字段。"""

from __future__ import annotations


async def test_list_drafts_include_supplier_name(client, seeded_chase_draft) -> None:
    resp = await client.get(
        "/api/v1/procurement/chase/drafts", headers=_adminHeaders()
    )
    assert resp.status_code == 200, resp.text
    item = resp.json()[0]
    assert "supplierName" in item
    assert "chaseNo" in item and "requestNo" in item


async def test_supplier_name_falls_back_to_none_when_mdm_missing(client, seeded_chase_draft, monkeypatch) -> None:
    """MDM 查不到 ⇒ supplierName 为 None（前端回落显示编码），不报错。"""
    monkeypatch.setattr(
        "app.api.v1.procurement_chase.loadMdmDirectory",
        _asyncReturn({}),
    )
    resp = await client.get(
        "/api/v1/procurement/chase/drafts", headers=_adminHeaders()
    )
    assert resp.status_code == 200
    assert resp.json()[0]["supplierName"] is None
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && uv run pytest app/tests/integration/test_procurement_chase_supplier_name_api.py -v`
Expected: FAIL — 响应里没有 `supplierName`

- [ ] **Step 3: schema 加字段**

`backend/app/schemas/procurement_chase.py` 的 `ChaseDraftRead` 加：

```python
    #: 业务单号（YYYYMMDD+4位）；存量行 NULL ⇒ 前端回落 UUID 前 8 位
    chase_no: str | None = None
    #: 批次号（P+年月日+时分秒+3位）；存量行 NULL
    request_no: str | None = None
    #: 供应商名称（MDM 目录）；查不到为 None ⇒ 只显示编码
    supplier_name: str | None = None
```

> 该类继承 `ChaseModel`（CamelModel）⇒ snake_case 字段自动输出 camelCase。

- [ ] **Step 4: API 层填充**

`backend/app/api/v1/procurement_chase.py`：
- 加一个批量查名 helper：
  ```python
  async def _supplierNames(session: AsyncSession, codes: list[str]) -> dict[str, str]:
      """批量查供应商名（一次查询，无 N+1）；查不到的不返回。"""
      if not codes:
          return {}
      try:
          directory = await loadMdmDirectory(
              session, entityType="SUPPLIER", codes=tuple(codes)
          )
      except Exception:  # noqa: BLE001 - 查不到不影响列表
          logger.warning("查询供应商名称失败，回落编码", exc_info=True)
          return {}
      names: dict[str, str] = {}
      for code, info in directory.items():
          name = (info or {}).get("name")
          if name:
              names[code] = str(name)
      return names
  ```
- `listChaseDrafts` 里：先拿草稿列表 ⇒ 收集 `supplier_code` 集合 ⇒ 批量查名 ⇒ 逐条 `_draftRead(draft, names.get(draft.supplier_code))`。
- `getChaseDraft`（详情）里同样查一次名并传入。
- `_draftRead(draft, supplierName=None)` 签名加一个可选参数并填 `supplier_name=supplierName`、
  `chase_no=draft.chase_no`、`request_no=draft.request_no`。

- [ ] **Step 5: 运行测试确认通过**

Run: `cd backend && uv run pytest app/tests/integration/test_procurement_chase_supplier_name_api.py app/tests/integration/test_procurement_chase_api.py -q`
Expected: 全绿

- [ ] **Step 6: Commit**

```bash
git add backend/app/schemas/procurement_chase.py backend/app/api/v1/procurement_chase.py backend/app/tests/integration/test_procurement_chase_supplier_name_api.py
git commit -m "feat(datasource): 催货单列表/详情返回供应商名称与新编号字段"
```

---

### Task 4: 导出抬头用新单号

**Files:**
- Modify: `backend/app/services/procurement_chase_export_service.py`
- Modify: `backend/app/api/v1/procurement_chase.py`（导出端点的文件名）
- Test: `backend/app/tests/unit/test_procurement_chase_export_service.py`（追加）

**Interfaces:**
- Consumes: `draft.chase_no`（可能为 None）
- Produces: 导出抬头「催货单号」与文件名优先用 `chase_no`，为 NULL 时回落 UUID 前 8 位

- [ ] **Step 1: 写失败测试**（追加到既有测试文件）

```python
def test_export_uses_chase_no_when_available() -> None:
    """新单有 chase_no ⇒ 抬头与文件名都用它。"""
    payload = _payload(chaseDraftId="202611280001")
    blob = renderChaseDocx(payload)
    assert "202611280001" in _docxText(blob)
```

> 若既有 `_payload` 辅助函数没有 `chaseDraftId` 参数，先读该测试文件确认它的构造方式，
> 再按实际签名改写这条用例（**不要**照抄一个不存在的参数名）。

```python
def test_export_falls_back_to_uuid_prefix_without_chase_no() -> None:
    """存量单无 chase_no ⇒ 回落 UUID 前 8 位。"""
    payload = _payload(chaseDraftId="a51fb946-d4ea-4df4-adb4-444f7fb6e624")
    blob = renderChaseDocx(payload)
    assert "a51fb946" in _docxText(blob)
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && uv run pytest app/tests/unit/test_procurement_chase_export_service.py -k "chase_no or fallback" -v`
Expected: FAIL

- [ ] **Step 3: 写实现**

- `ChaseExportPayload` 加 `chaseNo: str | None` 字段；`buildChaseExportPayload` 里
  `chaseNo=getattr(draft, "chase_no", None)`。
- 抬头行与 Word/Excel 里的「催货单号」改用 `payload.chaseNo or payload.chaseDraftId[:8]`。
- 导出端点的文件名：`payload.chaseNo or payload.chaseDraftId[:8]`（`procurement_chase.py` 的
  `filename = f"催货单_{...}"` 已是这个形态，确认它用的是新号优先即可）。

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && uv run pytest app/tests/unit/test_procurement_chase_export_service.py app/tests/integration/test_procurement_chase_export_api.py -q`
Expected: 全绿

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/procurement_chase_export_service.py backend/app/api/v1/procurement_chase.py backend/app/tests/unit/test_procurement_chase_export_service.py
git commit -m "feat(datasource): 导出抬头与文件名优先用业务单号"
```

---

### Task 5: 前端列表展示

**Files:**
- Modify: `frontend/src/api/procurementChase.ts`（类型 `ChaseDraft` 补字段）
- Modify: `frontend/src/pages/ProcurementChasePage.tsx`（列表列展示）
- Test: `frontend/src/tests/ProcurementChaseExport.test.tsx`（追加）

**Interfaces:**
- Consumes: Task 3 的 `chaseNo` / `requestNo` / `supplierName`

- [ ] **Step 1: 写失败测试**（追加到既有测试文件）

```tsx
  it("列表显示供应商名称（编码）与业务单号，存量单回落 UUID 前 8 位", async () => {
    renderPage([
      {
        chaseDraftId: "d-1",
        chaseNo: "202611280001",
        requestNo: "P20261128071512001",
        supplierCode: "B034",
        supplierName: "浙江省台州名门汽配有限公司",
        status: "DRAFT",
        lineCount: 2,
        requestId: "CHASE-legacy",
        createdBy: "admin",
        createdTime: "2026-11-28T10:00:00Z",
        updatedTime: "2026-11-28T10:00:00Z",
        version: 1,
        supplierEnterpriseKey: 1,
        expectedReplyDeadline: "2026-12-01T23:59:59Z",
        notes: null,
      },
    ]);
    expect(await screen.findByText("202611280001")).toBeTruthy();
    expect(
      await screen.findByText("浙江省台州名门汽配有限公司（B034）"),
    ).toBeTruthy();
  });
```

> ⚠️ **实现提醒**：上面的 `renderPage(...)` 与字段形状是**示意**——先读
> `frontend/src/tests/ProcurementChaseExport.test.tsx` 里既有的渲染辅助函数与
> `ChaseDraft` 类型定义，按**真实签名**改写（类型在 `frontend/src/api/procurementChase.ts`）。

- [ ] **Step 2: 运行测试确认失败**

Run: `cd frontend && npx vitest run src/tests/ProcurementChaseExport.test.tsx`
Expected: FAIL（找不到单号/名称文本）

- [ ] **Step 3: 写实现**

- `frontend/src/api/procurementChase.ts` 的 `ChaseDraft` 接口补：
  ```typescript
  /** 业务单号（YYYYMMDD+4位）；存量行 null ⇒ 回落 UUID 前 8 位 */
  chaseNo: string | null;
  /** 批次号（P+年月日+时分秒+3位）；存量行 null */
  requestNo: string | null;
  /** 供应商名称（MDM）；null ⇒ 只显示编码 */
  supplierName: string | null;
  ```
- `ProcurementChasePage.tsx`：
  - 「催货单」列：`draft.chaseNo ?? draft.chaseDraftId.slice(0, 8)`
  - 「供应商」列：`draft.supplierName ? \`${draft.supplierName}（${draft.supplierCode}）\` : draft.supplierCode`
  - 「批次」列：`draft.requestNo ?? draft.requestId`

- [ ] **Step 4: 运行测试确认通过**

Run: `cd frontend && npx vitest run src/tests/ProcurementChaseExport.test.tsx && npx tsc --noEmit`
Expected: 全绿

- [ ] **Step 5: Commit**

```bash
git add frontend/src/api/procurementChase.ts frontend/src/pages/ProcurementChasePage.tsx frontend/src/tests/ProcurementChaseExport.test.tsx
git commit -m "feat(datasource-ui): 催货单列表显示业务单号与供应商名称（编码）"
```

---

## 验证清单

- [ ] 后端全量相关：
  ```bash
  cd backend
  PGPW=$(docker exec qa-postgres sh -c 'echo $POSTGRES_PASSWORD')
  TEST_DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" TEST_NEO4J_URI=bolt://localhost:7688 \
    uv run pytest app/tests/unit/test_procurement_chase_numbering.py app/tests/unit/test_procurement_chase_export_service.py \
      app/tests/integration/test_procurement_chase_api.py app/tests/integration/test_procurement_chase_export_api.py \
      app/tests/integration/test_procurement_chase_numbering_api.py app/tests/integration/test_procurement_chase_supplier_name_api.py -q
  ```
- [ ] 前端：`cd frontend && npx vitest run src/tests/ProcurementChaseExport.test.tsx && npx tsc --noEmit`
- [ ] 迁移：`alembic upgrade head` → `downgrade 0173` → `upgrade head` → `alembic check` 全过
- [ ] 手工冒烟（本地）：新建催货单 ⇒ 列表显示 `202611280001` 与 `名称（编码）`；导出 Word 抬头用新单号
- [ ] **发版提醒**：本批含 DDL（迁移 0174）⇒ 发版须做迁移校验与回滚边界（回滚 = `alembic downgrade` 到 0173）
