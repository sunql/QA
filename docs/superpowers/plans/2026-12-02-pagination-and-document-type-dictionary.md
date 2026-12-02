# 通用分页模板 + 文档类型字典统一 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** ① 把列表分页做成通用模板并写入 Harness 策略（目标 5 处列表接入 + 守卫防回退）；② 文档类型统一为 12 种字典，新增「业务基础信息 → 字典配置」维护页，并接通知识问答的类型过滤链。

**Architecture:** 分页侧复用既有 `frontend/src/utils/useTablePagination.ts`（升级为正式模板 + 服务端分页模式），配源码扫描守卫（白名单基线只减不增）。字典侧新建 `system_dictionary` / `system_dictionary_item` 两表（迁移 0187）+ 字典 CRUD API（双注册）+ 前端字典配置页；字典表为文档类型 SSOT，写入校验改查字典，知识问答过滤链接通（命中后按 `document_catalog.document_type` 过滤）。

**Tech Stack:** React 19 + TypeScript strict + antd 5 + vitest；FastAPI + SQLAlchemy 2 async + Alembic + 真实 PostgreSQL；pytest。

**Spec:** `docs/superpowers/specs/2026-12-02-pagination-template-and-document-type-dictionary-design.md`

## Global Constraints

- **字典表为文档类型 SSOT**：`system_dictionary_item`（`dict_type='DOCUMENT_TYPE'`）是运行时唯一权威；前端下拉、后端写入校验都查它
- **不加 `document_catalog.document_type` 的 DB CHECK**（现无）——加了会导致字典新增的类型写不进数据
- **后端 `DocumentType` 枚举降级为「已知类型白名单」**：不再是写入硬门；不在枚举但在字典里的 code 允许写入（仅 warning 日志）
- **12 种文档类型 = `frontend/src/types/document.ts` 现行 `DOCUMENT_TYPE_OPTIONS`**；后端枚举多出的 `QUALITY`（DB 零使用）**不进字典**
- **种子 insert-if-absent**（`ON CONFLICT DO NOTHING`）+ INSERT 后 SELECT 确认恰 12 行（fail-fast，不用裸 assert）
- **迁移 0187**，`down_revision = "0186"`；ORM ⇄ 迁移逐字一致（schema drift 已知坑）
- **新路由双注册**：`backend/app/main.py` **和** `backend/app/tests/_testapp.py` 都要挂
- **菜单 seed 新增项 ⇒ 同步 `backend/app/tests/integration/test_seed_menu_config.py` 的硬编码路由集**（既有先例）
- **列表分页一律用 `useTablePagination()`**；禁止 `pagination={{ pageSize: N }}` 硬编码；弹窗内小表格用 `pagination={false}`（显式豁免）
- **守卫白名单只减不增**：现存硬编码分页登记为基线（**38 文件 / 44 处**，白名单是 `Record<file, 处数>`，文件集合与处数都相等才算通过），新写硬编码一律红
- 真实 PG 测试（`TEST_DATABASE_URL` → `qa_metadata_test_sdd:5433`，`TEST_NEO4J_URI=bolt://localhost:7688`）；**禁 sqlite 内存库**
- `camelCase` 函数 / `UPPER_SNAKE_CASE` 常量 / ORM 字段 `snake_case` / Pydantic `CamelModel`（camelCase JSON 别名）
- 不可变数据（禁止原地修改）；显式错误处理；函数 < 50 行；文件 ≤ 800 行；ruff 只查改动文件
- i18n：所有用户面向文案走 `t('key')`，**zh-CN 与 en-US 双语都要加**
- 基线红不算：catalog 2 匿名 403、ruff B008/document_parser 8、alembic check 3 红、`test_orm_check_constraints` 3 红

## 文件结构图

```
backend/
  app/models/dictionary_models.py            # 新：ORM（SystemDictionary / SystemDictionaryItem）
  app/services/dictionary_service.py         # 新：字典 service（增删改查 + 启用过滤 + 文档类型校验）
  app/api/v1/dictionaries.py                 # 新：字典路由（读=登录，写=admin）
  alembic/versions/0187_system_dictionary.py # 新：两表 + 12 项种子
  app/api/v1/documents.py                    # 改：写入校验查字典（替枚举硬门）
  app/services/rag_service.py                # 改：searchDocuments 加 document_type 过滤
  app/services/rag_qa_service.py             # 改：透传 dto.document_type
  app/domain/enums.py                        # 改：DocumentType docstring 降级说明
  app/domain/schemas.py                      # 改：字典 DTO
  app/main.py + app/tests/_testapp.py        # 改：双注册字典路由
  backend/scripts/seed_menu_config.py        # 改：菜单加 item.dictionaryConfig
  backend/app/tests/integration/test_seed_menu_config.py  # 改：硬编码路由集 +1
frontend/src/
  utils/useTablePagination.ts                 # 改：服务端分页模式补齐 + 文档
  api/dictionaries.ts                        # 新：字典 API 客户端
  hooks/useDictionaryItems.ts                # 新：拉取 + 缓存 + 降级
  pages/DictionaryConfigPage.tsx             # 新：字典配置页
  pages/AdminSystemConfigPage.tsx            # 改：接分页模板
  pages/discovery/SourcesPanel.tsx           # 改：接分页模板
  pages/discovery/RunsPanel.tsx              # 改：接分页模板
  pages/DiscoveryReviewPage.tsx              # 改：接分页模板（2 处）
  components/documents/DocumentQaInput.tsx   # 改：4 种私有常量 → 字典 12 种
  components/documents/DocumentUploadModal.tsx # 改：下拉走字典
  pages/DocumentsPage.tsx                    # 改：下拉走字典
  types/document.ts                          # 改：常量标注为降级兜底
  tests/listPaginationTemplate.test.ts       # 新：分页守卫
  tests/paginationBaselineAllowlist.ts       # 新：白名单基线
  tests/dictionarySeedConsistency.test.ts    # 新：种子 ↔ 前端常量一致
  tests/DictionaryConfigPage.test.tsx        # 新：字典页用例
  tests/DocumentQaPanel.test.tsx             # 改：12 种下拉断言
Harness/
  rules/前端列表分页规范.md                    # 新：固定开发模板
  agents/owner.md                            # 改：索引登记
```

---

### Task 1: 分页模板升级（hook 服务端模式 + 文档）

**Files:**
- Modify: `frontend/src/utils/useTablePagination.ts`
- Test: `frontend/src/utils/__tests__/useTablePagination.test.tsx`（既有文件，追加用例）

**Interfaces:**
- Consumes: 无（起点任务）
- Produces: `useTablePagination(options?: { serverTotal?: number })` → `{ pagination, reset, setPage, state }`（既有签名，**本任务只补文档与 `serverTotal` 已有能力的用例**，不改签名）；`TABLE_PAGE_SIZES: readonly number[]`（既有导出）

- [ ] **Step 1: 写失败测试** —— 在 `frontend/src/utils/__tests__/useTablePagination.test.tsx` 追加：

```tsx
it("服务端模式：传入 serverTotal 时用后端总数算页数", () => {
  const { pagination } = renderHook(() => useTablePagination({ serverTotal: 137 })).result;
  expect(pagination.total).toBe(137);
  expect(pagination.pageSize).toBe(20);
});

it("客户端模式：不传 serverTotal 时不设 total（antd 按 dataSource 长度算）", () => {
  const { pagination } = renderHook(() => useTablePagination()).result;
  expect(pagination.total).toBeUndefined();
});

it("setPage 只回第 1 页、保留用户选的 pageSize", () => {
  const { result } = renderHook(() => useTablePagination());
  act(() => result.current.pagination.onChange?.(3, 50));
  act(() => result.current.setPage(1));
  expect(result.current.state.current).toBe(1);
  expect(result.current.state.pageSize).toBe(50);
});
```

- [ ] **Step 2: 跑测试确认失败或通过** —— 服务端/客户端两条**应通过**（能力已存在）；`setPage` 那条若失败则说明实现有 bug，按测试修实现（**不删测试**）。

Run: `cd frontend && npx vitest run src/utils/__tests__/useTablePagination.test.tsx`
Expected: 3 passed（若 setPage 用例红 ⇒ 修 `useTablePagination.ts` 的 `setPage` 实现）

- [ ] **Step 3: 补 hook 头 docstring** —— 在 `frontend/src/utils/useTablePagination.ts` 的文件头注释追加「通用模板」定位说明（**逐字**）：

```
 * 【仓库通用分页模板】列表页的 antd Table 一律用本 hook，禁止硬编码
 * `pagination={{ pageSize: N }}`（缺 sizeChanger/quickJumper/total，且各页口径不一）。
 * 客户端分页：`<Table pagination={pagination} dataSource={rows} />`
 * 服务端分页：`useTablePagination({ serverTotal })` + `state` 算 limit/offset 发请求，
 *   过滤条件变化时用 `setPage(1)`（保留用户选的 pageSize）。
 * 弹窗内小表格用 `pagination={false}`（不翻页，属另一语义，不套本模板）。
 * 强制口径见 `Harness/rules/前端列表分页规范.md`，守卫测试见
 * `frontend/src/tests/listPaginationTemplate.test.ts`。
```

- [ ] **Step 4: 跑测试确认绿** —— 同 Step 2 命令，Expected: all passed

- [ ] **Step 5: 提交**

```bash
git add frontend/src/utils/useTablePagination.ts frontend/src/utils/__tests__/useTablePagination.test.tsx
git commit -m "feat(ui): 分页 hook 升级为仓库通用模板（服务端模式用例 + 模板定位文档）"
```

---

### Task 2: 分页守卫（白名单基线 + 目标 5 处强制）

**Files:**
- Create: `frontend/src/tests/paginationBaselineAllowlist.ts`
- Create: `frontend/src/tests/listPaginationTemplate.test.ts`
- Modify: `frontend/src/pages/AdminSystemConfigPage.tsx`（接模板）
- Modify: `frontend/src/pages/discovery/SourcesPanel.tsx`（接模板）
- Modify: `frontend/src/pages/discovery/RunsPanel.tsx`（接模板）
- Modify: `frontend/src/pages/DiscoveryReviewPage.tsx`（接模板，2 处）

**Interfaces:**
- Consumes: Task 1 的 `useTablePagination()`（`frontend/src/utils/useTablePagination.ts`）
- Produces: `PAGINATION_BASELINE_ALLOWLIST: Readonly<Record<string, number>>`（仓库相对路径 → 该文件内硬编码分页处数），供守卫测试与后续批次清理使用

> **修订（2026-12-02 修复轮 1）**：原为 `readonly string[]`（文件级白名单）。文件级判据下，
> **白名单内**的文件新加一处硬编码不被检出 ⇒ 改为记录**处数**，
> 守卫断言「文件集合相等」+「处数相等」。详见 `task-2-report.md` 修复轮 1。

- [ ] **Step 1: 生成白名单基线** —— 先跑一次扫描拿到现存硬编码文件清单：

```bash
cd frontend/src && grep -rl "pagination={{" --include="*.tsx" pages/ components/ | grep -v tests/ | sort
```

把输出的**每一个文件**逐条登记进 `frontend/src/tests/paginationBaselineAllowlist.ts`，格式：

```ts
/** 现存硬编码分页的基线白名单（只减不增）。
 *
 * 2026-12-02 通用分页模板落地时登记：这些文件仍在用 `pagination={{ ... }}`，
 * 属**存量欠账**，逐批迁移。每移除一处就从本清单删除该行。
 * 新写列表一律禁止硬编码 ⇒ 守卫测试断言「命中文件集合 == 本清单键集合」且
 * 「每文件的硬编码处数 == 本清单记录的值」。
 *
 * 迁移理由分类：
 *   - admin 批量表（行数可控，改动风险低）→ 优先迁移
 *   - 大数据量服务端分页页 → 需同时接后端 limit/offset，另批
 *   - 弹窗/内嵌小表 → 评估是否该用 pagination={false}（另一语义）
 */
export const PAGINATION_BASELINE_ALLOWLIST: readonly string[] = [
  // pages/AdminSystemConfigPage.tsx —— 本批已迁移，从清单移除
  // pages/DataQualityPage.tsx —— 大数据量服务端分页，另批
  "pages/DataQualityPage.tsx",
  // ...（按 Step 1 扫描结果逐条登记，每行带注释说明迁移理由）
];
```

> **注意**：本 Task 的 4 个目标文件（`pages/AdminSystemConfigPage.tsx`、`pages/discovery/SourcesPanel.tsx`、`pages/discovery/RunsPanel.tsx`、`pages/DiscoveryReviewPage.tsx`）**在 Step 3 迁移完成后必须从白名单移除**。

- [ ] **Step 2: 写守卫测试（RED）** —— 新建 `frontend/src/tests/listPaginationTemplate.test.ts`：

```ts
import { describe, it, expect } from "vitest";
import { readFileSync, existsSync } from "node:fs";
import { resolve, join } from "node:path";
import { PAGINATION_BASELINE_ALLOWLIST } from "./paginationBaselineAllowlist";

const HERE = (import.meta as unknown as { dirname?: string }).dirname ?? process.cwd();
const SRC = existsSync(join(HERE, ".."))
  ? resolve(HERE, "..")
  : resolve(process.cwd(), "src");

/** 本批必须接上通用分页模板的 5 处列表。 */
const TEMPLATE_REQUIRED_FILES = [
  "pages/AdminSystemConfigPage.tsx",
  "pages/discovery/SourcesPanel.tsx",
  "pages/discovery/RunsPanel.tsx",
  "pages/DiscoveryReviewPage.tsx",
] as const;

function walk(dir: string, out: string[] = []): string[] {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) walk(full, out);
    else if (entry.name.endsWith(".tsx")) out.push(full);
  }
  return out;
}

describe("守卫：列表分页统一用通用模板", () => {
  it("扫描器本身有效（防空扫描假绿）", () => {
    const files = walk(resolve(SRC, "pages"));
    expect(files.length).toBeGreaterThan(20);
  });

  it.each(TEMPLATE_REQUIRED_FILES)("%s 用了 useTablePagination 并接到表格上", (rel) => {
    const src = readFileSync(resolve(SRC, rel), "utf-8");
    expect(src, `${rel} 未引入 useTablePagination`).toContain("useTablePagination");
    expect(src, `${rel} 未把 pagination 传给 Table`).toMatch(/pagination=\{pagination\}/);
  });

  it("硬编码 pagination 只出现在基线白名单内（白名单只减不增）", () => {
    const hits: string[] = [];
    for (const dir of ["pages", "components"]) {
      for (const file of walk(resolve(SRC, dir))) {
        if (file.includes("/tests/")) continue;
        if (readFileSync(file, "utf-8").includes("pagination={{")) {
          hits.push(relative(SRC, file));
        }
      }
    }
    const unexpected = hits.filter((h) => !PAGINATION_BASELINE_ALLOWLIST.includes(h));
    expect(unexpected, "新增了硬编码分页，请改用 useTablePagination()").toEqual([]);
  });
});
```

（补 `readdirSync` / `relative` 的 import）

- [ ] **Step 3: 迁移目标 5 处（GREEN）** —— 每处照此改法：

```tsx
// 改前
import { Table } from "antd";
<Table ... pagination={{ pageSize: 20 }} />

// 改后
import { Table } from "antd";
import { useTablePagination } from "../../utils/useTablePagination";
...
const { pagination } = useTablePagination();
...
<Table ... pagination={pagination} />
```

具体：
- `pages/AdminSystemConfigPage.tsx`：组件体内加 `const { pagination } = useTablePagination();`，Table 的 `pagination={{ pageSize: 20, hideOnSinglePage: true }}` → `pagination={pagination}`（**`hideOnSinglePage` 一并去掉** —— 统一模板不隐藏分页条）
- `pages/discovery/SourcesPanel.tsx`：`pagination={{ pageSize: 20 }}` → `pagination={pagination}`
- `pages/discovery/RunsPanel.tsx`：同上
- `pages/DiscoveryReviewPage.tsx`：两处（候选表 `:464`、发现项表 `:478`）都改；两处可共用同一个 `useTablePagination()` 实例（同一 hook 调用返回独立 state，若需相互独立则调用两次并分别命名 `pagination` / `findingsPagination`）

改完把 4 个文件从 `PAGINATION_BASELINE_ALLOWLIST` 移除。

- [ ] **Step 4: 跑测试确认绿**

Run: `cd frontend && npx vitest run src/tests/listPaginationTemplate.test.ts`
Expected: all passed（"硬编码只出现在白名单内"一条在迁移前红、迁移后绿）

- [ ] **Step 5: 跑相关既有测试确认无回归**

Run: `cd frontend && npx vitest run src/tests/AdminSystemConfigPage.test.tsx src/tests/ontologyTabPagination.test.ts`
Expected: all passed

- [ ] **Step 6: 提交**

```bash
git add frontend/src/tests/paginationBaselineAllowlist.ts frontend/src/tests/listPaginationTemplate.test.ts \
  frontend/src/pages/AdminSystemConfigPage.tsx frontend/src/pages/discovery/SourcesPanel.tsx \
  frontend/src/pages/discovery/RunsPanel.tsx frontend/src/pages/DiscoveryReviewPage.tsx
git commit -m "feat(ui): 列表分页统一用通用模板 —— 系统参数/发现源/运行/评审 + 守卫白名单基线"
```

---

### Task 3: 字典两表 + ORM + 迁移 0187 + 12 项种子

**Files:**
- Create: `backend/app/models/dictionary_models.py`
- Create: `backend/alembic/versions/0187_system_dictionary.py`
- Test: `backend/app/tests/integration/test_dictionary_migration.py`（新建）

**Interfaces:**
- Consumes: `app.domain.models` 的 `Base` / `BigIntPk` / `TimestampMixin`
- Produces:
  - ORM `SystemDictionary`（表 `system_dictionary`）：`id` / `dict_type` / `dict_name` / `description` / `enabled` / `created_time` / `updated_time`
  - ORM `SystemDictionaryItem`（表 `system_dictionary_item`）：`id` / `dict_type` / `item_code` / `item_name` / `sort_order` / `enabled` / `remark` / `created_time` / `updated_time`
  - 常量 `DOCUMENT_TYPE_DICT = "DOCUMENT_TYPE"`

- [ ] **Step 1: 写失败测试** —— 新建 `backend/app/tests/integration/test_dictionary_migration.py`：

```python
"""字典两表 + 12 项文档类型种子（迁移 0187）。"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models.dictionary_models import SystemDictionary, SystemDictionaryItem

pytestmark = pytest.mark.integration

_EXPECTED_CODES = {
    "CONTRACT", "8D_REPORT", "AUDIT_REPORT", "SPEC", "SOP",
    "QUALITY_AGREEMENT", "INSPECTION_SPEC", "REMEDIATION_REPORT",
    "PURCHASE_SPEC", "MEETING_MINUTES", "SAFETY_SHEET", "OTHER",
}
_EXPECTED_NAMES = {
    "CONTRACT": "合同", "8D_REPORT": "8D 报告", "AUDIT_REPORT": "审计报告",
    "SPEC": "规格书", "SOP": "SOP", "QUALITY_AGREEMENT": "质量协议",
    "INSPECTION_SPEC": "检验规范", "REMEDIATION_REPORT": "整改报告",
    "PURCHASE_SPEC": "采购规格", "MEETING_MINUTES": "会议纪要",
    "SAFETY_SHEET": "安全数据表", "OTHER": "其他",
}


async def test_seed_has_twelve_document_types(dbSession) -> None:
    rows = (
        await dbSession.execute(
            select(SystemDictionaryItem).where(
                SystemDictionaryItem.dict_type == "DOCUMENT_TYPE"
            )
        )
    ).scalars().all()
    assert len(rows) == 12
    assert {r.item_code for r in rows} == _EXPECTED_CODES
    assert {r.item_code: r.item_name for r in rows} == _EXPECTED_NAMES
    assert all(r.enabled for r in rows)


async def test_seed_sort_order_is_stable(dbSession) -> None:
    rows = (
        await dbSession.execute(
            select(SystemDictionaryItem)
            .where(SystemDictionaryItem.dict_type == "DOCUMENT_TYPE")
            .order_by(SystemDictionaryItem.sort_order)
        )
    ).scalars().all()
    assert [r.item_code for r in rows][:3] == ["CONTRACT", "8D_REPORT", "AUDIT_REPORT"]
    assert len({r.sort_order for r in rows}) == 12


async def test_dictionary_type_row_exists(dbSession) -> None:
    row = (
        await dbSession.execute(
            select(SystemDictionary).where(
                SystemDictionary.dict_type == "DOCUMENT_TYPE"
            )
        )
    ).scalars().one()
    assert row.dict_name == "文档类型"
```

（**夹具说明**：集成测试的真实 PG 夹具在 `backend/app/tests/integration/conftest.py` ——
`client`（AsyncClient，真实 PG + 每测试 TRUNCATE + 完整 HTTP 链路）与 `dbSession`
（AsyncSession）。**没有** `asyncSession` / `asyncEngine` 夹具，别自造名字。
禁 sqlite 内存库。）

- [ ] **Step 2: 跑测试确认失败**

Run: `cd backend && .venv/bin/python -m pytest app/tests/integration/test_dictionary_migration.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'app.models.dictionary_models'`）

- [ ] **Step 3: 写 ORM** —— 新建 `backend/app/models/dictionary_models.py`：

```python
"""通用字典配置表（2026-12-02）。

- `system_dictionary`：字典**类型**（dict_type 如 'DOCUMENT_TYPE'）。本期只有
  文档类型有数据，后续可加别的字典。
- `system_dictionary_item`：字典**项**（一个 dict_type 下的可选取值）。
  文档类型（12 种）的运行时 SSOT —— 前端下拉与后端写入校验都查这里。

为什么不用 CHECK 钉死取值：`system_dictionary_item` 可运行时增删，
若在 `document_catalog.document_type` 上加 CHECK，字典新增的类型就写不进数据
⇒ 写入合法性由**应用层查字典**保证（`services/dictionary_service.py`）。
"""

from __future__ import annotations

from sqlalchemy import Boolean, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntPk, TimestampMixin

#: 文档类型字典的 dict_type 值
DOCUMENT_TYPE_DICT = "DOCUMENT_TYPE"


class SystemDictionary(Base, TimestampMixin):
    """字典类型表：一行 = 一种字典（如「文档类型」）。"""

    __tablename__ = "system_dictionary"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    dict_type: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    dict_name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<SystemDictionary dict_type={self.dict_type!r}>"


class SystemDictionaryItem(Base, TimestampMixin):
    """字典项表：一行 = 一个可选取值。"""

    __tablename__ = "system_dictionary_item"

    __table_args__ = (
        UniqueConstraint("dict_type", "item_code", name="uq_dictionary_item_code"),
        Index("ix_dictionary_item_type_enabled", "dict_type", "enabled"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    dict_type: Mapped[str] = mapped_column(String(64), nullable=False)
    item_code: Mapped[str] = mapped_column(String(64), nullable=False)
    item_name: Mapped[str] = mapped_column(String(128), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    remark: Mapped[str | None] = mapped_column(Text, nullable=True)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<SystemDictionaryItem {self.dict_type}/{self.item_code}>"
```

- [ ] **Step 4: 写迁移 0187** —— 新建 `backend/alembic/versions/0187_system_dictionary.py`：

```python
"""通用字典配置两表 + 12 项文档类型种子（0187）。

Revision ID: 0187；down_revision: 0186。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0187"
down_revision = "0186"
branch_labels = None
depends_on = None

#: 12 项文档类型种子（与 frontend/src/types/document.ts 逐字一致）
_SEED_ITEMS = (
    ("CONTRACT", "合同", 10),
    ("8D_REPORT", "8D 报告", 20),
    ("AUDIT_REPORT", "审计报告", 30),
    ("SPEC", "规格书", 40),
    ("SOP", "SOP", 50),
    ("QUALITY_AGREEMENT", "质量协议", 60),
    ("INSPECTION_SPEC", "检验规范", 70),
    ("REMEDIATION_REPORT", "整改报告", 80),
    ("PURCHASE_SPEC", "采购规格", 90),
    ("MEETING_MINUTES", "会议纪要", 100),
    ("SAFETY_SHEET", "安全数据表", 110),
    ("OTHER", "其他", 120),
)


def upgrade() -> None:
    op.create_table(
        "system_dictionary",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("dict_type", sa.String(64), nullable=False),
        sa.Column("dict_name", sa.String(128), nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_time", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_time", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dict_type", name="uq_system_dictionary_type"),
    )
    op.create_table(
        "system_dictionary_item",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("dict_type", sa.String(64), nullable=False),
        sa.Column("item_code", sa.String(64), nullable=False),
        sa.Column("item_name", sa.String(128), nullable=False),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("remark", sa.Text, nullable=True),
        sa.Column("created_time", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_time", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dict_type", "item_code", name="uq_dictionary_item_code"),
        sa.Index("ix_dictionary_item_type_enabled", "dict_type", "enabled"),
    )

    op.execute(
        sa.text(
            "INSERT INTO system_dictionary (dict_type, dict_name, description, enabled) "
            "VALUES ('DOCUMENT_TYPE', '文档类型', "
            "'作业指导书/合同/报告等文档的运行时类型字典（12 种）', TRUE) "
            "ON CONFLICT (dict_type) DO NOTHING"
        )
    )
    for code, name, sortOrder in _SEED_ITEMS:
        op.execute(
            sa.text(
                "INSERT INTO system_dictionary_item "
                "(dict_type, item_code, item_name, sort_order, enabled) "
                "VALUES ('DOCUMENT_TYPE', :code, :name, :sort, TRUE) "
                "ON CONFLICT (dict_type, item_code) DO NOTHING"
            ).bindparams(code=code, name=name, sort=sortOrder)
        )

    # INSERT 后 SELECT 确认（fail-fast，不用裸 assert —— python -O 会跳过）
    count = op.get_bind().execute(
        sa.text("SELECT count(*) FROM system_dictionary_item WHERE dict_type='DOCUMENT_TYPE'")
    ).scalar_one()
    if count != len(_SEED_ITEMS):
        raise RuntimeError(
            f"system_dictionary_item 文档类型种子必须恰 {len(_SEED_ITEMS)} 行，实际 {count}"
        )


def downgrade() -> None:
    op.drop_table("system_dictionary_item")
    op.drop_table("system_dictionary")
```

- [ ] **Step 5: 跑测试确认绿**

Run: `cd backend && .venv/bin/python -m pytest app/tests/integration/test_dictionary_migration.py -q`
Expected: 4 passed

- [ ] **Step 6: 提交**

```bash
git add backend/app/models/dictionary_models.py backend/alembic/versions/0187_system_dictionary.py \
  backend/app/tests/integration/test_dictionary_migration.py
git commit -m "feat(dict): 通用字典两表 + 12 项文档类型种子（迁移 0187）"
```

---

### Task 4: 字典 service + API（双注册）

**Files:**
- Create: `backend/app/services/dictionary_service.py`
- Create: `backend/app/api/v1/dictionaries.py`
- Create: `backend/app/schemas/dictionary.py`（DTO 按域拆文件，不塞进 4412 行的 `domain/schemas.py`）
- Modify: `backend/app/main.py`（挂载）
- Modify: `backend/app/tests/_testapp.py`（挂载）
- Test: `backend/app/tests/integration/test_dictionary_api.py`（新建）

**Interfaces:**
- Consumes: Task 3 的 `SystemDictionary` / `SystemDictionaryItem` / `DOCUMENT_TYPE_DICT`
- Produces:
  - `DictionaryService.listItems(session, *, dictType, onlyEnabled=True) -> list[SystemDictionaryItem]`
  - `DictionaryService.listDictTypes(session) -> list[SystemDictionary]`
  - `DictionaryService.createItem(session, *, dictType, dto, actor) -> SystemDictionaryItem`
  - `DictionaryService.updateItem(session, *, itemId, dto, actor) -> SystemDictionaryItem`
  - `DictionaryService.deleteItem(session, *, itemId, actor) -> None`
  - `DictionaryService.isAllowedDocumentType(session, *, code) -> bool`（写入门用）
  - 路由 `GET/POST /api/v1/dictionaries/{dictType}/items`、`PUT/DELETE /api/v1/dictionaries/items/{itemId}`

- [ ] **Step 1: 写失败测试** —— 新建 `backend/app/tests/integration/test_dictionary_api.py`：

```python
"""字典 API（真实 PG + 完整 API 链路）。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration

AUTH_ADMIN = {"X-User-Id": "admin", "X-User-Roles": "admin", "X-User-Departments": "IT"}
AUTH_USER = {"X-User-Id": "u1", "X-User-Roles": "analyst", "X-User-Departments": "procurement"}


async def test_list_items_returns_seeded_document_types(client) -> None:
    resp = await client.get("/api/v1/dictionaries/DOCUMENT_TYPE/items")
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert len(items) == 12
    assert {i["code"] for i in items} >= {"CONTRACT", "OTHER"}
    assert items[0]["code"] == "CONTRACT"  # 按 sortOrder 升序


async def test_list_items_unknown_dict_type_returns_empty(client) -> None:
    resp = await client.get("/api/v1/dictionaries/NOPE/items")
    assert resp.status_code == 200, resp.text
    assert resp.json()["items"] == []


async def test_non_admin_cannot_create_item(client) -> None:
    resp = await client.post(
        "/api/v1/dictionaries/DOCUMENT_TYPE/items",
        json={"itemCode": "X_TEST", "itemName": "测试", "sortOrder": 999},
        headers=AUTH_USER,
    )
    assert resp.status_code == 403


async def test_admin_can_create_update_delete_item(client) -> None:
    created = await client.post(
        "/api/v1/dictionaries/DOCUMENT_TYPE/items",
        json={"itemCode": "X_TEST", "itemName": "测试类型", "sortOrder": 999},
        headers=AUTH_ADMIN,
    )
    assert created.status_code == 200, created.text
    itemId = created.json()["id"]

    updated = await client.put(
        f"/api/v1/dictionaries/items/{itemId}",
        json={"itemName": "测试类型改名", "sortOrder": 998, "enabled": False},
        headers=AUTH_ADMIN,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["itemName"] == "测试类型改名"
    assert updated.json()["enabled"] is False

    # 禁用项不出现在启用列表里
    listed = await client.get("/api/v1/dictionaries/DOCUMENT_TYPE/items")
    assert "X_TEST" not in {i["code"] for i in listed.json()["items"]}

    deleted = await client.delete(
        f"/api/v1/dictionaries/items/{itemId}", headers=AUTH_ADMIN
    )
    assert deleted.status_code == 204


async def test_duplicate_code_is_rejected(client) -> None:
    resp = await client.post(
        "/api/v1/dictionaries/DOCUMENT_TYPE/items",
        json={"itemCode": "CONTRACT", "itemName": "重复合同", "sortOrder": 999},
        headers=AUTH_ADMIN,
    )
    assert resp.status_code == 409
```

（admin 身份头写法照抄 `backend/app/tests/integration/test_agent_tool_config_api.py` 的
`AUTH_ADMIN` 常量；集成夹具只有 `client` 与 `dbSession`。）

- [ ] **Step 2: 跑测试确认失败**

Run: `cd backend && .venv/bin/python -m pytest app/tests/integration/test_dictionary_api.py -q`
Expected: FAIL（404 —— 路由未挂载）

- [ ] **Step 3: 写 DTO** —— 新建 `backend/app/schemas/dictionary.py`（**按域拆文件**，既有 `rbac.py` / `menu_config.py` 同款）：

```python
"""通用字典配置 DTO（2026-12-02）。"""

from __future__ import annotations

from pydantic import Field

from app.domain.schemas import CamelModel


class DictionaryItemRead(CamelModel):
    """字典项读视图（camelCase JSON 别名由 CamelModel 自动生成）。"""

    id: int
    dict_type: str
    item_code: str
    item_name: str
    sort_order: int
    enabled: bool
    remark: str | None


class DictionaryItemCreate(CamelModel):
    """字典项新增 payload。"""

    item_code: str = Field(min_length=1, max_length=64)
    item_name: str = Field(min_length=1, max_length=128)
    sort_order: int = Field(default=0, ge=0, le=99999)
    remark: str | None = Field(default=None, max_length=2000)


class DictionaryItemUpdate(CamelModel):
    """字典项更新 payload：code 不可改（防引用断裂）。"""

    item_name: str | None = Field(default=None, min_length=1, max_length=128)
    sort_order: int | None = Field(default=None, ge=0, le=99999)
    enabled: bool | None = None
    remark: str | None = Field(default=None, max_length=2000)


class DictionaryItemList(CamelModel):
    """字典项列表信封。"""

    items: list[DictionaryItemRead]
```

- [ ] **Step 4: 写 service** —— 新建 `backend/app/services/dictionary_service.py`：

```python
"""通用字典配置 service（2026-12-02）。

字典表是**运行时 SSOT**：文档类型等可选取值的权威清单。
service 层不做业务语义判断，只保证「唯一约束 + 启用过滤 + 存在性」。
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import ConflictError, NotFoundError, ValidationError
from app.models.dictionary_models import SystemDictionary, SystemDictionaryItem
from app.schemas.dictionary import (
    DictionaryItemCreate,
    DictionaryItemUpdate,
)

logger = logging.getLogger(__name__)


class DictionaryService:
    """字典类型与字典项的读写。"""

    async def listDictTypes(self, session: AsyncSession) -> list[SystemDictionary]:
        result = await session.execute(
            select(SystemDictionary)
            .where(SystemDictionary.enabled.is_(True))
            .order_by(SystemDictionary.dict_type)
        )
        return list(result.scalars().all())

    async def listItems(
        self,
        session: AsyncSession,
        *,
        dictType: str,
        onlyEnabled: bool = True,
    ) -> list[SystemDictionaryItem]:
        stmt = select(SystemDictionaryItem).where(
            SystemDictionaryItem.dict_type == dictType
        )
        if onlyEnabled:
            stmt = stmt.where(SystemDictionaryItem.enabled.is_(True))
        result = await session.execute(
            stmt.order_by(
                SystemDictionaryItem.sort_order, SystemDictionaryItem.id
            )
        )
        return list(result.scalars().all())

    async def getItem(
        self, session: AsyncSession, *, itemId: int
    ) -> SystemDictionaryItem:
        row = await session.get(SystemDictionaryItem, itemId)
        if row is None:
            raise NotFoundError(f"字典项不存在：{itemId}")
        return row

    async def createItem(
        self,
        session: AsyncSession,
        *,
        dictType: str,
        dto: DictionaryItemCreate,
        actor: str,
    ) -> SystemDictionaryItem:
        exists = (
            await session.execute(
                select(SystemDictionaryItem).where(
                    SystemDictionaryItem.dict_type == dictType,
                    SystemDictionaryItem.item_code == dto.item_code,
                )
            )
        ).scalars().first()
        if exists is not None:
            raise ConflictError(f"字典项已存在：{dictType}/{dto.item_code}")
        row = SystemDictionaryItem(
            dict_type=dictType,
            item_code=dto.item_code,
            item_name=dto.item_name,
            sort_order=dto.sort_order,
            enabled=True,
            remark=dto.remark,
        )
        session.add(row)
        try:
            await session.flush()
        except IntegrityError as exc:
            await session.rollback()
            raise ConflictError(
                f"字典项已存在：{dictType}/{dto.item_code}"
            ) from exc
        logger.info(
            "dictionary item created: %s/%s by %s", dictType, dto.item_code, actor
        )
        return row

    async def updateItem(
        self,
        session: AsyncSession,
        *,
        itemId: int,
        dto: DictionaryItemUpdate,
        actor: str,
    ) -> SystemDictionaryItem:
        row = await self.getItem(session, itemId=itemId)
        # 不可变字段：item_code / dict_type 不可改（引用它们的数据会断裂）
        if dto.item_name is not None:
            row.item_name = dto.item_name
        if dto.sort_order is not None:
            row.sort_order = dto.sort_order
        if dto.enabled is not None:
            row.enabled = dto.enabled
        if dto.remark is not None:
            row.remark = dto.remark
        await session.flush()
        logger.info("dictionary item updated: %s by %s", itemId, actor)
        return row

    async def deleteItem(
        self, session: AsyncSession, *, itemId: int, actor: str
    ) -> None:
        row = await self.getItem(session, itemId=itemId)
        await session.delete(row)
        await session.flush()
        logger.info("dictionary item deleted: %s by %s", itemId, actor)

    async def isAllowedDocumentType(
        self, session: AsyncSession, *, code: str
    ) -> bool:
        """文档类型是否在字典内且启用（写入门）。"""
        normalized = (code or "").strip().upper()
        if not normalized:
            return False
        found = (
            await session.execute(
                select(SystemDictionaryItem.id).where(
                    SystemDictionaryItem.dict_type == "DOCUMENT_TYPE",
                    SystemDictionaryItem.item_code == normalized,
                    SystemDictionaryItem.enabled.is_(True),
                )
            )
        ).scalars().first()
        return found is not None
```

（**先确认 `app/domain/exceptions.py` 里的异常类名与构造签名**：`ConflictError` / `NotFoundError` / `ValidationError` 按实际改。）

- [ ] **Step 5: 写路由** —— 新建 `backend/app/api/v1/dictionaries.py`：

```python
"""通用字典配置 API（2026-12-02）。

  GET    /api/v1/dictionaries/{dictType}/items   读启用项（登录用户）
  POST   /api/v1/dictionaries/{dictType}/items   新增项（admin）
  PUT    /api/v1/dictionaries/items/{itemId}     改项（admin）
  DELETE /api/v1/dictionaries/items/{itemId}     删项（admin）

路由挂载：app.include_router(dictionaries.router, prefix="/api/v1/dictionaries", ...)
—— **main.py 与 _testapp.py 都要挂**（双注册，既有红线）。
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getAdminOnlyActor, getCurrentUser, getDb
from app.schemas.dictionary import (
    DictionaryItemCreate,
    DictionaryItemList,
    DictionaryItemRead,
    DictionaryItemUpdate,
)
from app.services.dictionary_service import DictionaryService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["dictionaries"])


def _svc() -> DictionaryService:
    return DictionaryService()


@router.get("/{dict_type}/items", response_model=DictionaryItemList)
async def listDictionaryItems(
    dict_type: str,
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> DictionaryItemList:
    """列出某字典类型的启用项（按 sortOrder 升序）。"""
    rows = await _svc().listItems(session, dictType=dict_type, onlyEnabled=True)
    return DictionaryItemList(
        items=[DictionaryItemRead.model_validate(r) for r in rows]
    )


@router.post("/{dict_type}/items", response_model=DictionaryItemRead, status_code=201)
async def createDictionaryItem(
    dict_type: str,
    dto: DictionaryItemCreate,
    _admin: CurrentUser = Depends(getAdminOnlyActor),
    session: AsyncSession = Depends(getDb),
) -> DictionaryItemRead:
    """新增字典项（admin）。"""
    row = await _svc().createItem(
        session, dictType=dict_type, dto=dto, actor=_admin.userId
    )
    await session.commit()
    return DictionaryItemRead.model_validate(row)


@router.put("/items/{item_id}", response_model=DictionaryItemRead)
async def updateDictionaryItem(
    item_id: int,
    dto: DictionaryItemUpdate,
    _admin: CurrentUser = Depends(getAdminOnlyActor),
    session: AsyncSession = Depends(getDb),
) -> DictionaryItemRead:
    """改字典项（admin）；code/dictType 不可改。"""
    row = await _svc().updateItem(
        session, itemId=item_id, dto=dto, actor=_admin.userId
    )
    await session.commit()
    return DictionaryItemRead.model_validate(row)


@router.delete("/items/{item_id}", status_code=204)
async def deleteDictionaryItem(
    item_id: int,
    _admin: CurrentUser = Depends(getAdminOnlyActor),
    session: AsyncSession = Depends(getDb),
) -> None:
    """删字典项（admin）。"""
    await _svc().deleteItem(session, itemId=item_id, actor=_admin.userId)
    await session.commit()
```

- [ ] **Step 6: 双注册路由** —— 在 `backend/app/main.py` 与 `backend/app/tests/_testapp.py` 各加（**prefix/dependencies 两处必须逐字一致**）：

```python
from app.api.v1 import dictionaries  # 按实际 import 风格
...
app.include_router(
    dictionaries.router,
    prefix="/api/v1/dictionaries",
    tags=["dictionaries"],
    dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep)],
)
```

（**注意**：`app/main.py:557-559` 的红线 —— 必须 `app.include_router(sub_router, prefix=...)` 直挂，
**不能** `v1Router.include_router(sub, prefix=...)` 再 `app.include_router(v1Router, prefix="/api/v1")`
（FastAPI 0.141 prefix 双重叠加 bug）。
路径 `{dict_type}/items` 与 `items/{item_id}` 不冲突：前者第二段是变量、第三段固定 `items`；
后者第二段固定 `items`。若 FastAPI 报路由冲突，把 `PUT/DELETE /items/{item_id}` 改成
独立前缀 `/api/v1/dictionary-items/{item_id}`。）

- [ ] **Step 7: 跑测试确认绿**

Run: `cd backend && .venv/bin/python -m pytest app/tests/integration/test_dictionary_api.py -q`
Expected: 5 passed

- [ ] **Step 8: 提交**

```bash
git add backend/app/services/dictionary_service.py backend/app/api/v1/dictionaries.py \
  backend/app/domain/schemas.py backend/app/main.py backend/app/tests/_testapp.py \
  backend/app/tests/integration/test_dictionary_api.py
git commit -m "feat(dict): 字典 CRUD API（读=登录/写=admin，双注册）"
```

---

### Task 5: 文档类型写入校验改查字典 + 知识问答过滤链接通

**Files:**
- Modify: `backend/app/api/v1/documents.py`（写入校验；QA 路由透传）
- Modify: `backend/app/services/rag_service.py`（`searchDocuments` 加 `document_type` 过滤）
- Modify: `backend/app/services/rag_qa_service.py`（透传 `dto.document_type`）
- Modify: `backend/app/domain/enums.py`（`DocumentType` docstring 降级说明）
- Test: `backend/app/tests/integration/test_document_type_dictionary.py`（新建）

**Interfaces:**
- Consumes: Task 4 的 `DictionaryService.isAllowedDocumentType(session, *, code)`
- Produces: `RagService.searchDocuments(query_text, *, security_level=None, user=None, top_k=5, session=None, document_type=None) -> list[dict]`（新增关键字参数 `document_type`，默认 None = 不过滤）

- [ ] **Step 1: 写失败测试** —— 新建 `backend/app/tests/integration/test_document_type_dictionary.py`：

```python
"""文档类型以字典为 SSOT：写入校验 + 知识问答过滤（真实 PG + 完整链路）。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration


async def test_upload_rejects_type_not_in_dictionary(client) -> None:
    """字典里没有的类型 ⇒ 400「文档类型未配置」。"""
    resp = await client.post(
        "/api/v1/documents/upload-async",
        files={"file": ("a.xlsx", b"not-really-xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"documentType": "NOT_IN_DICT", "processingMode": "INDEX"},
    )
    # 上传接口的 documentType 在 Form 里；先确认路由与字段名再断言
    assert resp.status_code in (400, 422)


async def test_search_documents_filters_by_document_type(
    dbSession, monkeypatch
) -> None:
    """searchDocuments 传 document_type 时按 catalog 类型过滤。

    ⚠️ 注意：仓库**已有** `filterDocumentHits`（`app/services/knowledge/document_search.py:62`，
    已支持 `documentTypes`）—— 但那是**知识检索服务**（M2-1 编排）的纯函数，
    **文档中心问答走的是另一条链**（`rag_service.searchDocuments` → Milvus
    `searchDocumentChunks` → `listDocuments` 回填），**不经过** `filterDocumentHits`。
    ⇒ 本任务在 `rag_service.searchDocuments` 内实现过滤（命中后按 catalog 类型筛）。
    """
    ...
```

> **实施提示（打桩）**：`rag_service.searchDocuments` 的过滤发生在
> `searchDocumentChunks(...)` 之后、`listDocuments` 回填处 ⇒ 用 `monkeypatch` 替换
> **模块内**的 `searchDocumentChunks`（`app.services.rag_service.searchDocumentChunks`）
> 返回固定 hits（含两个不同 `document_id`），再用 `monkeypatch` 替换
> `RagService._doc_svc.listDocuments` 返回两条不同 `document_type` 的 catalog 行
> （或直接在真实 PG 里插两条 `document_catalog` 行，让回填走真查询）。
> 断言：`searchDocuments(..., document_type="CONTRACT")` 的结果只含 CONTRACT 那条的
> `document_id`。
> 参照打桩风格：`backend/app/tests/unit/test_knowledge_document_search.py`
> 的 `_hit()` / `_catalog()` 辅助函数（那里测的是另一条链，**只抄风格不抄断言**）。

- [ ] **Step 2: 跑测试确认失败**

Run: `cd backend && .venv/bin/python -m pytest app/tests/integration/test_document_type_dictionary.py -q`
Expected: FAIL（过滤未实现）

- [ ] **Step 3: 改写入校验** —— `backend/app/api/v1/documents.py:636-645` 段，把

```python
    from app.domain.enums import DocumentSecurityLevel, DocumentType
    ...
    docType = DocumentType((document_type or "OTHER").strip().upper())
```

改为：

```python
    from app.domain.enums import DocumentSecurityLevel, DocumentType
    from app.services.dictionary_service import DictionaryService
    ...
    normalizedType = (document_type or "OTHER").strip().upper()
    # 文档类型以**字典表**为 SSOT（system_dictionary_item / DOCUMENT_TYPE）：
    # 字典可运行时增删，故不能用 DB CHECK 或枚举做硬门。
    if not await DictionaryService().isAllowedDocumentType(
        session, code=normalizedType
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"文档类型未配置：{normalizedType}",
        )
    docType = normalizedType
```

（**注意**：`docType` 后续用法若要求 `DocumentType` 枚举实例 ⇒ 改为字符串并同步下游；先读该函数全貌再改。枚举 `DocumentType` 仍 import 用于「已知类型白名单」告警：不在枚举但在字典内 ⇒ 允许 + `logger.warning`。）

- [ ] **Step 3b: DTO 层枚举校验必须一并放开（否则前面的路由改动形同虚设）** ——
  `backend/app/domain/schemas.py` 的 `DocumentCreate.document_type`（`:3123`）、
  `DocumentUpdate.document_type`（`:3140`）、`DocumentRead.document_type`（`:3162`）
  现在都用 **`DocumentType` 枚举**做 Pydantic 校验 ⇒ 字典里有但枚举里没有的类型
  在 **DTO 层就被 422 拒掉**，路由层根本走不到。

  改法：
  - `DocumentCreate.document_type` / `DocumentUpdate.document_type`：
    `DocumentType` → **`str`**（`Field(default="CONTRACT", min_length=1, max_length=30)` /
    `str | None = Field(default=None, min_length=1, max_length=30)`）——
    **真正的合法性判断交给应用层查字典**（Step 3 已做）。
  - `DocumentRead.document_type`：读视图可以保留枚举（读的是库里已有值），
    但若库里出现字典新增的值，`model_validate` 会失败 ⇒ **改为 `str`** 更安全。
  - ORM 层 `DocumentCatalog.document_type`（`app/domain/models.py:1820`）声明为
    `Mapped[DocumentType]` 但列是 String(30) ⇒ 读取时 ORM 会做枚举转换，
    遇到字典新增值会抛 `ValueError` ⇒ **该注解也改为 `Mapped[str]`**
    （`_enumValue(...)` 之类的取值处若依赖枚举，读代码后按字符串处理）。
  - ⚠️ **改这些 DTO/ORM 注解属于破坏性变更** ⇒ 必须跑既有回归：
    `test_document_catalog_api.py`（含 `ALL_DOCUMENT_TYPES` 13 项清单）、
    `test_document_service*.py`、以及任何断言 `document_type` 为枚举实例的用例。
  - 若发现既有代码依赖 `dto.document_type` 是枚举实例（如 `dto.document_type.value`），
    一并改成字符串访问。
  - ✅ **已探查确认**：全仓只有 2 处依赖枚举实例，且都已有兼容写法 ——
    `document_service.py:84` 用 `entity.document_type.value if hasattr(entity.document_type, "value") else entity.document_type`
    （改字符串后走 else 分支，行为不变）；
    `document_service.py:228` 直接赋值 `dto.document_type`（改字符串后即字符串）。

- [ ] **Step 4: 改 `searchDocuments` 加过滤** —— `backend/app/services/rag_service.py`：

```python
    async def searchDocuments(
        self,
        query_text: str,
        *,
        security_level: str | None = None,
        user: CurrentUser | None = None,
        top_k: int = 5,
        session: AsyncSession | None = None,
        document_type: str | None = None,
    ) -> list[dict]:
```

在 hits 回填 `name_by_id` 的同一段，**复用**那次 `listDocuments` 查询把 `document_type` 一起取回，并过滤：

```python
        # 按 document_type 过滤（字典统一后的类型口径）：
        # Milvus 不存业务维度 ⇒ 命中后按 document_catalog.document_type 过滤。
        # 过滤后不足 top_k 不回填（口径限制，见设计文档 §2.3）。
        if document_type and session is not None:
            normalized = document_type.strip().upper()
            kept: list[dict] = []
            type_by_id: dict[str, str] = {}
            if name_by_id:
                rows = await self._doc_svc.listDocuments(
                    session, document_ids=list(name_by_id.keys()),
                )
                type_by_id = {r.document_id: r.document_type for r in rows}
            for hit in hits:
                docId = hit.get("document_id")
                if type_by_id.get(docId, "").upper() == normalized:
                    kept.append(hit)
            hits = kept
```

（**注意**：`name_by_id` 的回填块在 `if not hits: return []` 之后 ⇒ 需把过滤块放在回填块**之后**，且 `type_by_id` 的查询与 `name_by_id` 的查询可合并为一次 —— 实现时优先合并成一次 `listDocuments` 查询并同时取 name 与 type。）

- [ ] **Step 5: 改 QA 透传** —— `backend/app/services/rag_qa_service.py:149-154`：

```python
        chunks = await self._rag_svc.searchDocuments(
            dto.question,
            top_k=dto.top_k,
            security_level=dto.security_level,
            session=session,
            document_type=dto.document_type,
        )
```

- [ ] **Step 6: 改枚举 docstring** —— `backend/app/domain/enums.py` 的 `DocumentType`：

```python
class DocumentType(str, Enum):
    """文档类型（Phase 5.1）—— **已知类型白名单**，不是运行时全集。

    ⚠️ 2026-12-02 起：运行时可选取值的 SSOT 是**字典表**
    `system_dictionary_item`（`dict_type='DOCUMENT_TYPE'`）—— 前端下拉与
    后端写入校验都查它；字典可运行时增删，故**写入不再用本枚举做硬门**
    （也不加 DB CHECK，否则字典新增的类型写不进数据）。
    本枚举的用途：① 开发期已知类型白名单；② 回归测试清单；
    ③ 不在枚举但在字典内的 code 允许写入（仅 warning 日志）。
    新增运行时类型**无需改本枚举**。
    """
```

- [ ] **Step 7: 跑测试确认绿**

Run: `cd backend && .venv/bin/python -m pytest app/tests/integration/test_document_type_dictionary.py -q`
Expected: all passed

- [ ] **Step 8: 跑相关回归**

Run: `cd backend && .venv/bin/python -m pytest app/tests/integration/test_document_catalog_api.py app/tests/unit/test_knowledge_document_search.py -q`
Expected: all passed（枚举 13 项的既有回归清单仍绿）

- [ ] **Step 9: 提交**

```bash
git add backend/app/api/v1/documents.py backend/app/services/rag_service.py \
  backend/app/services/rag_qa_service.py backend/app/domain/enums.py \
  backend/app/tests/integration/test_document_type_dictionary.py
git commit -m "feat(dict): 文档类型写入校验查字典 + 知识问答类型过滤链接通"
```

---

### Task 6: 前端字典 API 客户端 + hook + 字典配置页 + 菜单

**Files:**
- Create: `frontend/src/api/dictionaries.ts`
- Create: `frontend/src/hooks/useDictionaryItems.ts`
- Create: `frontend/src/pages/DictionaryConfigPage.tsx`
- Modify: `frontend/src/App.tsx`（路由）
- Modify: `backend/scripts/seed_menu_config.py`（菜单项）
- Modify: `backend/app/tests/integration/test_seed_menu_config.py`（硬编码路由集 +1）
- Modify: `frontend/src/i18n/zh-CN.ts` / `en-US.ts`（双语键）
- Test: `frontend/src/tests/DictionaryConfigPage.test.tsx`（新建）

**Interfaces:**
- Consumes: Task 4 的 API（`GET/POST/PUT/DELETE /api/v1/dictionaries/...`）
- Produces:
  - `listDictionaryItems(dictType: string): Promise<DictionaryItem[]>`（`api/dictionaries.ts`）
  - `createDictionaryItem(dictType, payload)` / `updateDictionaryItem(itemId, payload)` / `deleteDictionaryItem(itemId)`
  - `useDictionaryItems(dictType: string, fallback: {value,label}[]): { items, loading, error, reload }`
  - 路由 `/dictionaries`（`DictionaryConfigPage`）
  - 菜单项 `item.dictionaryConfig`（parent `section.foundation`）

- [ ] **Step 1: 写失败测试（前端）** —— 新建 `frontend/src/tests/DictionaryConfigPage.test.tsx`：

```tsx
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import DictionaryConfigPage from "../pages/DictionaryConfigPage";
import { listDictionaryItems } from "../api/dictionaries";

vi.mock("../api/dictionaries", () => ({
  listDictionaryItems: vi.fn(),
  createDictionaryItem: vi.fn(),
  updateDictionaryItem: vi.fn(),
  deleteDictionaryItem: vi.fn(),
}));

describe("字典配置页", () => {
  beforeEach(() => {
    vi.mocked(listDictionaryItems).mockResolvedValue([
      { id: 1, dictType: "DOCUMENT_TYPE", itemCode: "CONTRACT", itemName: "合同", sortOrder: 10, enabled: true, remark: null },
      { id: 2, dictType: "DOCUMENT_TYPE", itemCode: "OTHER", itemName: "其他", sortOrder: 20, enabled: true, remark: null },
    ]);
  });

  it("渲染字典项表格", async () => {
    render(<DictionaryConfigPage />);
    await waitFor(() => expect(screen.getByText("CONTRACT")).toBeInTheDocument());
    expect(screen.getByText("合同")).toBeInTheDocument();
  });

  it("表格接入通用分页模板（有共 N 条）", async () => {
    render(<DictionaryConfigPage />);
    await waitFor(() => expect(screen.getByText("CONTRACT")).toBeInTheDocument());
    expect(screen.getByText(/共 \d+ 条/)).toBeInTheDocument();
  });
});
```

（`useAuthStore` 的 admin 判定照既有 admin 页的写法注入；i18n 渲染用 `t()` ⇒ 测试里 i18n 实例已在 setup 中注册。
**字段名是 `itemCode` / `itemName`**（后端 CamelModel 的 camelCase 别名），不是 `code` / `name`。）

- [ ] **Step 2: 写失败测试（菜单 seed）** —— 在 `backend/app/tests/integration/test_seed_menu_config.py` 的**硬编码路由集**（约 :195-225 那处）加 `"/dictionaries"`，并加断言：

```python
async def test_dictionary_config_menu_item_seeded(dbSession) -> None:
    from app.models.menu_config import MenuConfig
    row = (
        await dbSession.execute(
            select(MenuConfig).where(MenuConfig.code == "item.dictionaryConfig")
        )
    ).scalars().one()
    assert row.path == "/dictionaries"
    assert row.parent_id is not None
```

- [ ] **Step 3: 跑测试确认失败**

Run: `cd frontend && npx vitest run src/tests/DictionaryConfigPage.test.tsx` → Expected: FAIL（模块不存在）
Run: `cd backend && .venv/bin/python -m pytest app/tests/integration/test_seed_menu_config.py -q` → Expected: FAIL（菜单项未种）

- [ ] **Step 4: 写 API 客户端** —— 新建 `frontend/src/api/dictionaries.ts`：

```typescript
/** 通用字典配置 API 客户端（2026-12-02）。 */

import { httpClient } from "./client";

/** ⚠️ `httpClient` 的 baseURL 已是 `/api/v1`（`src/config.ts`）⇒ 路径**不带** `/api/v1` 前缀。 */
const PREFIX = "/dictionaries";

export interface DictionaryItem {
  id: number;
  dictType: string;
  itemCode: string;
  itemName: string;
  sortOrder: number;
  enabled: boolean;
  remark: string | null;
}

export interface DictionaryItemPayload {
  itemCode: string;
  itemName: string;
  sortOrder: number;
  remark?: string | null;
}

export interface DictionaryItemUpdatePayload {
  itemName?: string;
  sortOrder?: number;
  enabled?: boolean;
  remark?: string | null;
}

/** 列出某字典类型的启用项（按 sortOrder 升序）。 */
export async function listDictionaryItems(
  dictType: string,
): Promise<DictionaryItem[]> {
  const res = await httpClient.get<{ items: DictionaryItem[] }>(
    `${PREFIX}/${encodeURIComponent(dictType)}/items`,
  );
  return res.data.items ?? [];
}

export async function createDictionaryItem(
  dictType: string,
  payload: DictionaryItemPayload,
): Promise<DictionaryItem> {
  const res = await httpClient.post<DictionaryItem>(
    `${PREFIX}/${encodeURIComponent(dictType)}/items`,
    payload,
  );
  return res.data;
}

export async function updateDictionaryItem(
  itemId: number,
  payload: DictionaryItemUpdatePayload,
): Promise<DictionaryItem> {
  const res = await httpClient.put<DictionaryItem>(
    `${PREFIX}/items/${itemId}`,
    payload,
  );
  return res.data;
}

export async function deleteDictionaryItem(itemId: number): Promise<void> {
  await httpClient.delete(`${PREFIX}/items/${itemId}`);
}
```

（**命名照既有惯例**：`api/roles.ts` 用 `listRoles` / `createRole` / `updateRole` / `deleteRole`，
返回 `res.data`。后端 `CamelModel` 自动 camelCase ⇒ DTO 字段是 `itemCode` / `itemName` / `sortOrder`，
**不是** `code` / `name` —— 计划里的旧写法要按此更正。）

- [ ] **Step 5: 写 hook** —— 新建 `frontend/src/hooks/useDictionaryItems.ts`：

```typescript
/** 拉取字典项（运行时优先，失败降级到静态兜底常量）。 */

import { useCallback, useEffect, useState } from "react";
import { listDictionaryItems } from "../api/dictionaries";

export interface DictionaryOption {
  value: string;
  label: string;
}

export interface UseDictionaryItemsResult {
  items: DictionaryOption[];
  loading: boolean;
  error: string | null;
  reload: () => void;
}

/** 拉字典项；失败时降级到 fallback（保证下拉不为空，与后端「读取失败不毁页面」一致）。 */
export function useDictionaryItems(
  dictType: string,
  fallback: readonly DictionaryOption[],
): UseDictionaryItemsResult {
  const [items, setItems] = useState<DictionaryOption[]>([...fallback]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  const reload = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    listDictionaryItems(dictType)
      .then((rows) => {
        if (cancelled) return;
        setItems(rows.map((r) => ({ value: r.itemCode, label: r.itemName })));
        setError(null);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : String(err));
        setItems([...fallback]);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [dictType, tick]);

  return { items, loading, error, reload };
}
```

- [ ] **Step 6: 写字典配置页** —— 新建 `frontend/src/pages/DictionaryConfigPage.tsx`：

要点（实现时按既有 admin 页风格补全）：
- `const { pagination } = useTablePagination();` 并接到 Table
- 顶部 `dictType` 页签（当前只有 `DOCUMENT_TYPE`；后续字典类型从 API 拉或先硬编码一个数组）
- 表格列：code（只读）/ name / sortOrder / enabled（Switch）/ remark / 操作（改、删）
- 新增/编辑用 antd `Modal` + `Form`
- admin 判定：`(user?.roles ?? []).includes("admin")`（照 `DocumentsPage.tsx:524` 既有写法）；非 admin 不渲染新增/编辑/删除按钮
- i18n 键（**中英双语都加**）：`dictionaryConfig.*`（title / dictType / code / name / sortOrder / enabled / remark / actions / add / edit / delete / createTitle / editTitle / codeRequired / nameRequired / deleteConfirm / saveFailed / loadFailed / adminOnly）

- [ ] **Step 7: 注册路由 + 菜单 seed + 路由集** ——

`frontend/src/App.tsx` 加：

```tsx
import DictionaryConfigPage from "./pages/DictionaryConfigPage";
...
<Route path="dictionaries" element={<DictionaryConfigPage />} />
```

`backend/scripts/seed_menu_config.py` 在 `section.foundation` 的子项里加（**sort_order 取 425，插在 item.documents(420) 与 item.usage(430) 之间**）：

```python
{"parent": "section.foundation", "code": "item.dictionaryConfig", "label_key": "menu.item.dictionaryConfig", "icon_code": "database", "sort_order": 425, "path": "/dictionaries"},
```

`backend/app/tests/integration/test_seed_menu_config.py` 的硬编码路由集（`:188-232` 的 `frontend_routes` set 字面量）加 `"/dictionaries"`，并加 Step 2 的断言。

前端 i18n 加 `menu.item.dictionaryConfig`（zh: 「字典配置」/ en: 「Dictionaries」）。
**中英键集必须对等** —— `frontend/src/tests/menuI18n.test.ts:44-55` 直接比对两侧
`Object.keys` 排序后相等，漏一个立即红。

- [ ] **Step 8: 跑测试确认绿**

Run: `cd frontend && npx vitest run src/tests/DictionaryConfigPage.test.tsx` → Expected: all passed
Run: `cd backend && .venv/bin/python -m pytest app/tests/integration/test_seed_menu_config.py -q` → Expected: all passed

- [ ] **Step 9: 提交**

```bash
git add frontend/src/api/dictionaries.ts frontend/src/hooks/useDictionaryItems.ts \
  frontend/src/pages/DictionaryConfigPage.tsx frontend/src/App.tsx \
  frontend/src/i18n/zh-CN.ts frontend/src/i18n/en-US.ts \
  frontend/src/tests/DictionaryConfigPage.test.tsx \
  backend/scripts/seed_menu_config.py backend/app/tests/integration/test_seed_menu_config.py
git commit -m "feat(dict): 字典配置页（业务基础信息→字典配置）+ 菜单 seed + API 客户端"
```

---

### Task 7: 文档类型下拉统一到字典（12 种）+ 种子一致性守卫

**Files:**
- Modify: `frontend/src/components/documents/DocumentQaInput.tsx`（删私有 4 种常量）
- Modify: `frontend/src/components/documents/DocumentUploadModal.tsx`
- Modify: `frontend/src/pages/DocumentsPage.tsx`
- Modify: `frontend/src/types/document.ts`（常量标注降级兜底）
- Create: `frontend/src/tests/dictionarySeedConsistency.test.ts`
- Modify: `frontend/src/tests/DocumentQaPanel.test.tsx`（12 种断言）

**Interfaces:**
- Consumes: Task 6 的 `useDictionaryItems(dictType, fallback)`
- Produces: `DOCUMENT_TYPE_FALLBACK_OPTIONS`（在 `types/document.ts` 导出，值为现行 12 项，标注为「字典不可用时的降级兜底」）

- [ ] **Step 1: 写失败测试** —— 新建 `frontend/src/tests/dictionarySeedConsistency.test.ts`：

```ts
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const HERE = (import.meta as unknown as { dirname?: string }).dirname ?? process.cwd();
const REPO = resolve(HERE, "..", "..");

/** 前端降级兜底常量（12 项）。 */
import { DOCUMENT_TYPE_FALLBACK_OPTIONS } from "../types/document";

describe("守卫：字典种子与前端类型常量一致", () => {
  it("前端兜底常量恰 12 项且 code 唯一", () => {
    expect(DOCUMENT_TYPE_FALLBACK_OPTIONS).toHaveLength(12);
    const codes = DOCUMENT_TYPE_FALLBACK_OPTIONS.map((o) => o.value);
    expect(new Set(codes).size).toBe(12);
  });

  it("后端迁移种子 code 集合与前端常量一致", () => {
    const src = readFileSync(
      resolve(REPO, "backend/alembic/versions/0187_system_dictionary.py"),
      "utf-8",
    );
    const seeded = [...src.matchAll(/\("([A-Z_0-9]+)",\s*"[^"]*",\s*\d+\)/g)].map(
      (m) => m[1],
    );
    expect(seeded).toHaveLength(12);
    expect(new Set(seeded)).toEqual(
      new Set(DOCUMENT_TYPE_FALLBACK_OPTIONS.map((o) => o.value)),
    );
  });

  it("知识问答不再有私有的 4 种类型常量", () => {
    const src = readFileSync(
      resolve(HERE, "..", "components", "documents", "DocumentQaInput.tsx"),
      "utf-8",
    );
    expect(src).not.toContain("POLICY");
    expect(src).not.toContain("GUIDE");
  });
});
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd frontend && npx vitest run src/tests/dictionarySeedConsistency.test.ts` → Expected: FAIL（`DOCUMENT_TYPE_FALLBACK_OPTIONS` 不存在 / 知识问答仍含 POLICY）

- [ ] **Step 3: 改 `types/document.ts`** —— 把现有 `DOCUMENT_TYPE_OPTIONS` 改名为 `DOCUMENT_TYPE_FALLBACK_OPTIONS` 并加注释：

```ts
/**
 * 文档类型**降级兜底常量**（12 项）。
 *
 * ⚠️ 2026-12-02 起，运行时 SSOT 是**字典表** `system_dictionary_item`
 * （`dict_type='DOCUMENT_TYPE'`）—— 前端下拉走 `useDictionaryItems("DOCUMENT_TYPE", …)`，
 * 本常量仅在字典**读取失败**时降级使用，保证下拉不为空。
 * 与后端迁移 0187 的种子逐字一致（守卫：`frontend/src/tests/dictionarySeedConsistency.test.ts`）。
 */
export const DOCUMENT_TYPE_FALLBACK_OPTIONS: { value: DocumentType; label: string }[] = [
  { value: "CONTRACT", label: "合同" },
  { value: "8D_REPORT", label: "8D 报告" },
  { value: "AUDIT_REPORT", label: "审计报告" },
  { value: "SPEC", label: "规格书" },
  { value: "SOP", label: "SOP" },
  { value: "QUALITY_AGREEMENT", label: "质量协议" },
  { value: "INSPECTION_SPEC", label: "检验规范" },
  { value: "REMEDIATION_REPORT", label: "整改报告" },
  { value: "PURCHASE_SPEC", label: "采购规格" },
  { value: "MEETING_MINUTES", label: "会议纪要" },
  { value: "SAFETY_SHEET", label: "安全数据表" },
  { value: "OTHER", label: "其他" },
];
```

**同时保留** `export const DOCUMENT_TYPE_OPTIONS = DOCUMENT_TYPE_FALLBACK_OPTIONS;`（既有 3 个消费点先不改名，减少改动面；后续批次再统一）。**改名前先跑** `grep -rn "DOCUMENT_TYPE_OPTIONS" frontend/src` 确认所有引用点。

- [ ] **Step 4: 改 `DocumentQaInput.tsx`** —— 删除私有 4 种常量，改用字典：

```tsx
import { useDictionaryItems } from "../../hooks/useDictionaryItems";
import { DOCUMENT_TYPE_FALLBACK_OPTIONS } from "../../types/document";

export function DocumentQaInput({ loading, onSend }: Props) {
  const { items: documentTypeOptions } = useDictionaryItems(
    "DOCUMENT_TYPE",
    DOCUMENT_TYPE_FALLBACK_OPTIONS,
  );
  ...
  <Select options={documentTypeOptions} ... />
```

- [ ] **Step 5: 改上传与文档中心下拉** —— `DocumentUploadModal.tsx:388` 与 `DocumentsPage.tsx:1006`：

```tsx
const { items: documentTypeOptions } = useDictionaryItems(
  "DOCUMENT_TYPE",
  DOCUMENT_TYPE_FALLBACK_OPTIONS,
);
...
<Select options={documentTypeOptions} />
```

（`DocumentsPage.tsx:233` 的**列表列渲染**用 `DOCUMENT_TYPE_OPTIONS.find(...)` 取显示名 ⇒ 改成从字典 items 里找；找不到时回退显示原始 code。）

- [ ] **Step 6: 更新 `DocumentQaPanel.test.tsx` 断言** —— 原本若断言 4 个选项，改成断言 **12 个**（或断言「包含 CONTRACT 与 OTHER」且「不含 POLICY/GUIDE」）。

- [ ] **Step 7: 跑测试确认绿**

Run: `cd frontend && npx vitest run src/tests/dictionarySeedConsistency.test.ts src/tests/DocumentQaPanel.test.tsx` → Expected: all passed

- [ ] **Step 8: 跑前端全量 + tsc**

Run: `cd frontend && npx vitest run && npx tsc --noEmit` → Expected: all passed / exit 0

- [ ] **Step 9: 提交**

```bash
git add frontend/src/types/document.ts frontend/src/components/documents/DocumentQaInput.tsx \
  frontend/src/components/documents/DocumentUploadModal.tsx frontend/src/pages/DocumentsPage.tsx \
  frontend/src/tests/dictionarySeedConsistency.test.ts frontend/src/tests/DocumentQaPanel.test.tsx
git commit -m "feat(dict): 文档类型下拉统一到字典（12 种）—— 知识问答不再用 4 种死开关"
```

---

### Task 8: Harness 策略 + 变更记录 + wiki 回填

**Files:**
- Create: `Harness/rules/前端列表分页规范.md`
- Modify: `Harness/agents/owner.md`（索引登记）
- Create: `Harness/changes/2026-12-02-pagination-and-document-type-dictionary/summary.md`
- Modify: `Harness/wiki/data-model.md`（字典表 SSOT 登记）

**Interfaces:**
- Consumes: Task 1-7 的全部产出
- Produces: 无代码接口（文档产出）

- [ ] **Step 1: 写规则文件** —— 新建 `Harness/rules/前端列表分页规范.md`：

```markdown
# 前端列表分页规范

## 目标

系统中所有**列表页**的分页行为统一，避免同一仓库内出现「有的页能切页大小、有的页只有分页条」的口径分裂。

## 强制口径

1. **列表表格一律用通用模板** `useTablePagination()`（`frontend/src/utils/useTablePagination.ts`）：

   ```tsx
   import { useTablePagination } from "../utils/useTablePagination";

   const { pagination } = useTablePagination();
   <Table pagination={pagination} dataSource={rows} columns={columns} />
   ```

2. **禁止硬编码** `pagination={{ pageSize: N }}` —— 缺 `showSizeChanger` / `showQuickJumper` /
   `showTotal`，且各页 pageSize 不一致。

3. **弹窗内小表格用 `pagination={false}`**（显式豁免）—— 那是「不翻页」的另一语义，
   不套本模板，也不计入守卫的违规集合。

4. **服务端分页**：传后端 total，用 hook 的 `state` 算 limit/offset：

   ```tsx
   const { pagination, state, setPage } = useTablePagination({ serverTotal: total });
   // 过滤条件变化时 setPage(1)（保留用户选的 pageSize），请求用 state.pageSize
   ```

5. **页大小档位**固定 `10 / 20 / 50 / 100`（`TABLE_PAGE_SIZES`），默认 20。

## 守卫生效位置

`frontend/src/tests/listPaginationTemplate.test.ts`：

- 目标页强制接入模板；
- **白名单基线**（`frontend/src/tests/paginationBaselineAllowlist.ts`）——
  现存硬编码分页的**存量欠账**清单，**只减不增**：新写硬编码一律测试红。
  清单是 `Record<string, number>`（文件 → 该文件内硬编码分页**处数**）：
  迁移掉几处就减几处，新增几处就加几处；守卫断言「文件集合相等」+「处数相等」，
  堵住「白名单文件内新增一处」不被检出的漏洞。

## 关联

- 模板实现：`frontend/src/utils/useTablePagination.ts`
- 本体管理页的先例：`frontend/src/components/ontology/*Tab.tsx` + 守卫
  `frontend/src/tests/ontologyTabPagination.test.ts`
- 变更记录：`Harness/changes/2026-12-02-pagination-and-document-type-dictionary/summary.md`
```

- [ ] **Step 2: owner.md 索引登记** —— 在 `Harness/agents/owner.md` 的「规则 `rules/`」段追加：

```markdown
- [前端列表分页规范](../rules/前端列表分页规范.md) - 列表分页统一用 `useTablePagination()` + 守卫白名单基线
```

- [ ] **Step 3: 写变更记录** —— 新建 `Harness/changes/2026-12-02-pagination-and-document-type-dictionary/summary.md`，按
`Harness/rules/变更记录强制规范.md` 的 9 段结构填写（**不许 TBD/TODO 占位**）：

```markdown
# 通用分页模板 + 文档类型字典统一

## 1. 背景与问题
（分页：系统参数/本体发现 5 处硬编码；文档类型：知识问答 4 种 vs 目录/上传 12 种，后端枚举 13 种；
且知识问答的 documentType 后端从未生效——死开关）

## 2. 方案与决策
（决策表逐条：字典表为 SSOT / 不加 DB CHECK / 枚举降级 / 过滤链接通 / 复用既有 hook / 白名单基线）

## 3. 实现清单
（按任务列文件）

## 4. 数据模型
（两表字段 + 12 项种子；迁移 0187）

## 5. 接口契约
（4 个字典端点 + searchDocuments 新增 document_type）

## 6. 测试与验收
（各层用例 + 实测结果）

## 7. 影响面与部署
（迁移先于镜像；双注册；菜单 seed + 路由集同步；前端重建镜像）

## 8. 迁移与冒烟
（0187 upgrade/downgrade；冒烟端点清单）

## 9. 遗留与后续
（38 文件 / 44 处白名单待清理；关联类型 9 种未字典化；Milvus 无 document_type 维度 ⇒ 命中后过滤不回填）
```

- [ ] **Step 4: wiki 回填** —— 在 `Harness/wiki/data-model.md` 追加「通用字典配置」小节：
写清两表结构、`DOCUMENT_TYPE` 为文档类型 SSOT、写入校验查字典而非枚举、
枚举降级为已知白名单、迁移 0187 号。

- [ ] **Step 5: 提交**

```bash
git add Harness/rules/前端列表分页规范.md Harness/agents/owner.md \
  Harness/changes/2026-12-02-pagination-and-document-type-dictionary/summary.md \
  Harness/wiki/data-model.md
git commit -m "docs(harness): 前端列表分页规范入策略 + 变更记录 + data-model 回填"
```

---

### Task 9: 端到端验证（真实栈）

**Files:**
- 无代码改动（纯验证；发现问题回到对应任务修）

**Interfaces:**
- Consumes: Task 1-8 全部产出
- Produces: 验证证据（进变更记录 §6）

- [ ] **Step 1: 迁移到本地开发库** —— 部署门禁：本地 DB 与测试库都要到 head。

```bash
cd backend && .venv/bin/python -m alembic upgrade head
cd backend && .venv/bin/python -m alembic current   # 期望 0187
```

- [ ] **Step 2: 真实 PG 集成测试全绿**

```bash
cd backend && .venv/bin/python -m pytest \
  app/tests/integration/test_dictionary_migration.py \
  app/tests/integration/test_dictionary_api.py \
  app/tests/integration/test_document_type_dictionary.py \
  app/tests/integration/test_seed_menu_config.py \
  app/tests/integration/test_document_catalog_api.py -q
```

- [ ] **Step 3: 前端全量 + tsc**

```bash
cd frontend && npx vitest run && npx tsc --noEmit
```

- [ ] **Step 4: ruff 只查改动文件**

```bash
cd backend && .venv/bin/python -m ruff check \
  app/models/dictionary_models.py app/services/dictionary_service.py \
  app/api/v1/dictionaries.py alembic/versions/0187_system_dictionary.py \
  app/services/rag_service.py app/services/rag_qa_service.py \
  app/api/v1/documents.py app/domain/enums.py app/domain/schemas.py
```

- [ ] **Step 5: 端到端冒烟（真实容器）** —— 重建镜像并重启：

```bash
./scripts/build_backend_images.sh --skip-base
docker tag qa-system-backend:latest qa-backend:offline
./scripts/build_frontend_image.sh
cd docker && docker compose --profile document up -d --no-build --no-deps --force-recreate backend frontend document-worker
```

（**注意**：`document-worker` 用 `qa-backend:offline` 镜像名，必须打 tag 否则跑旧码；
容器名冲突时先 `docker rm -f <旧容器>`。）

冒烟：
1. `GET /api/v1/dictionaries/DOCUMENT_TYPE/items` ⇒ 12 项（登录态）
2. 上传文档 `documentType=NOT_IN_DICT` ⇒ 400；`documentType=SOP` ⇒ 202
3. `GET /api/v1/menu-config` ⇒ 含 `item.dictionaryConfig`
4. 前端 `/dictionaries` ⇒ 200 且渲染 12 项 + 分页条
5. 知识问答面板的类型下拉 ⇒ 12 项（不是 4 项）

- [ ] **Step 6: 收口** —— 把验证结果写进变更记录 §6，提交：

```bash
git add Harness/changes/2026-12-02-pagination-and-document-type-dictionary/summary.md
git commit -m "docs(changes): 通用分页模板 + 文档类型字典统一 —— 验证结果回填"
```

---

## 验证清单

- [ ] 迁移 0187 round-trip + 种子恰 12 行 + `alembic current` = 0187
- [ ] 字典 API 读写 + ACL（非 admin 403）+ 唯一约束 409
- [ ] 文档类型写入校验：字典内可写 / 字典外 400 / 禁用 400
- [ ] 知识问答 `documentType` 过滤真正生效（citations 只含该类型）
- [ ] 5 处目标列表接入通用分页模板；分页守卫绿；白名单只减不增
- [ ] 字典配置页渲染 + 增删改 + 分页模板接入
- [ ] 知识问答类型下拉 = 12 项（不再是 4 种死开关）
- [ ] 字典种子 ↔ 前端兜底常量 code 集合一致
- [ ] 菜单 seed 新增 `item.dictionaryConfig` + 硬编码路由集同步
- [ ] 前端全量 + tsc 0；后端相关集成全绿；ruff 改动文件全绿
- [ ] Harness 规则 + owner 索引 + 变更记录 9 段 + data-model 回填

## 明确不做

- 关联类型（9 种 `DOC_RELATION_TYPE_OPTIONS`）字典化 —— 另一维度，另批
- 38 文件 / 44 处存量硬编码分页一次迁完 —— 白名单只减不增，逐批清理
- Milvus 侧存 document_type 维度做向量层过滤 —— 本批命中后过滤
- 过滤后不足 top_k 时回填 —— 需二次查询，本批不做
- 字典项国际化多语言字段 —— 后端目前仅中文（既有规范）
- 字典项生效值域校验 —— 不做

## 关键陷阱（写给实现者）

1. **双注册**：`main.py` 与 `_testapp.py` 都要挂字典路由（既有红线）。
2. **菜单 seed 加路由 ⇒ 同步 `test_seed_menu_config.py` 的硬编码路由集**（既有先例）。
3. **不加 DB CHECK**：加了字典新增的类型就写不进数据（用户已裁决）。
4. **`DocumentType` 枚举降级**：`documents.py` 里若下游代码要求枚举实例 ⇒ 改成字符串并同步下游（先读全貌再改）。
5. **`searchDocuments` 过滤块位置**：必须在 `if not hits: return []` **之后**，且 `name_by_id` 回填块之后；过滤用的类型查询尽量与 name 回填合并成一次 `listDocuments` 调用。
6. **`DocumentQaInput` 的 4 种含后端不存在的 `POLICY`/`GUIDE`** —— 删干净（守卫测试断言不含这两个串）。
7. **`DOCUMENT_TYPE_OPTIONS` 有 3 个既有消费点** —— 改名时保留别名导出，避免一次改太多。
8. **`useTablePagination` 已在 19 个文件使用** —— **不改签名**，只补文档与服务端模式用例。
9. **`pagination={false}` 有 33 处**（弹窗内小表）—— **属豁免语义**，守卫不要把它们算违规。
10. **白名单守卫**：扫描范围是 `frontend/src/pages/**` 与 `components/**` 的 `.tsx`；命中集合必须 ⊆ 白名单。
11. **i18n 双语**：zh-CN 与 en-US 都要加键（`tsc` 抓不到 i18n 漏键）；`menuI18n.test.ts`
    直接比对两侧键集相等 ⇒ 漏一个立即红。
12. **测试用真实 PG**：禁 sqlite 内存库；测试库 `qa_metadata_test_sdd:5433`；
    集成夹具只有 `client` 与 `dbSession`（**没有** `asyncSession` / `asyncEngine`）。
13. **前端 API 路径不带 `/api/v1`**：`httpClient` 的 baseURL 已是 `/api/v1`
    （`frontend/src/config.ts`）⇒ 写 `/dictionaries/...`，不是 `/api/v1/dictionaries/...`。
14. **DTO 字段名是 camelCase**：后端 `CamelModel` 自动 `to_camel` ⇒
    `item_code` → **`itemCode`**、`item_name` → **`itemName`**（不是 `code` / `name`）。
15. **`filterDocumentHits` 不是这条链**：知识检索服务（`app/services/knowledge/document_search.py`）
    已有带 `documentTypes` 的过滤纯函数，但**文档中心问答走 `rag_service.searchDocuments`**，
    不经过它 ⇒ 别误以为过滤已存在而跳过实现。
16. **admin 鉴权用 `getAdminOnlyActor`**（`app/dependencies.py:382`，主流惯例），
    不是 `requireAdmin`；service 层不重复校验 admin，路由层 `Depends(...)` 后传 actor 做审计。
17. **主键类型用 `BigIntPk`**（`app/domain/models.py:87`），不是裸 `BigInteger`。
18. **异常用领域异常**：`NotFoundError`(404) / `ConflictError`(409) / `ValidationError`(422)，
    映射源 `app/domain/exceptions.py:230` `statusForError`；**不要自己抛 HTTPException**。
19. **service 不 commit**：路由层 `await session.commit()`（既有惯例）。
20. **主键/引用不可变**：字典项的 `item_code` / `dict_type` 不可改（引用它们的数据会断裂）——
    Update DTO 不含这两个字段。
