# ONT-01 本体门户与对象目录 — baseline.md（T01）

- 日期：2026-12-15
- 分支：`feat/ont-01-directory`（从 main `6edf8468` 拉出）
- 任务书：`docs/1211/1214/QA_ONT_Harness_V1.1/ONT-01_本体门户与对象目录_Harness_V1.1.md`
- 工作区：干净（仅 `docs/` 未跟踪用户文档）
- 本批专用测试库：`qa_metadata_test_ont01`（localhost:5433，`alembic upgrade head` → 0212）

## 1. 旧路径（已核对）

| 层 | 位置 | 观察 |
|---|---|---|
| 路由 | `backend/app/api/v1/business_object.py`（prefix `/business-objects`） | `dependencies=[Depends(getCurrentUser)]` **仅登录依赖**，无对象级授权；`listBusinessObjects` 返回 **list（无分页/无筛选参数）**；`getBusinessObject` 以 path `code` 定位 |
| 服务 | `backend/app/services/business_object_service.py` | `listObjects` = 1 条 `select(BusinessObject).order_by(code)`；`buildRead` 对**每一行**调 `_loadAttachedDomainIds`（1 条 `SELECT business_object_domain WHERE bo_code = ?`）⇒ **N+1** |
| 前端旧页 | `frontend/src/pages/BusinessObjectPage.tsx` | 仅 Table（全部行）+ 新建/编辑 Modal；**无**域导航/搜索/状态筛选/卡片视图/URL 筛选参数 |
| 前端路由 | `frontend/src/App.tsx:177` `<Route path="business-objects" ...>` | 旧入口，保留 |
| 菜单 | `backend/scripts/seed_menu_config.py:100`（code `item.businessObjects`，path `/business-objects`） | 旧菜单 |
| 角色/身份 | `getCurrentUser`（登录 + role 上下文） | 无「对象授权」实现；P0-01 的三份夹具（全权 / 两对象 / 无权 `scope-fixtures.json`）**尚未提供** ⇒ ONT-01 的权限过滤属「缺上游」：先做契约/禁用降级，等 P0-01 |

## 2. T01 基线：ORM 查询数（10 vs 30 条对象）

实测（`backend/app/tests/integration/test_ont_01_acceptance.py::TestT01Baseline`，真实 PG，`before_cursor_execute` 计数）：

| 对象数 | 返回 | SQL 总数 | `business_object_domain` SELECT 数 |
|---:|---:|---:|---:|
| 10 | 10 | **11** | **10** |
| 30 | 30 | **31** | **30** |

⇒ 每多 1 个对象多 1 条 SQL（`10 → 11`、`30 → 31`）——**确认 N+1**。最小可复现差异：对象数 +20 ⇒ SQL +20（全部来自 `buildRead → _loadAttachedDomainIds`）。

复跑：
```bash
cd backend
TEST_DATABASE_URL=postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test_ont01 \
TEST_NEO4J_URI=bolt://localhost:7688 \
uv run pytest app/tests/integration/test_ont_01_acceptance.py -q -s -p no:randomly
# → [ONT-01 T01] 10 objects: returned=10 sql=11 attachedSelects=10
#   [ONT-01 T01] 30 objects: returned=30 sql=31 attachedSelects=30
```

## 3. 未绑类 / 失效附域核查（现状）

- 测试夹具状态：`ontology_class` 未被 `business_object.header_class_id` 引用的 = **0**；`business_object_domain` 指向 `enabled=false` 域的 = **0**（当前无失效数据）。
- 核查 SQL（可复用）：
  ```sql
  SELECT count(*) FROM ontology_class oc
   WHERE NOT EXISTS (SELECT 1 FROM business_object bo WHERE bo.header_class_id = oc.id);
  SELECT count(*) FROM business_object_domain bod JOIN data_domain dd ON dd.code = bod.domain_id
   WHERE dd.enabled IS DISTINCT FROM true;
  ```
- 另：`business_object.header_class_id` 为 NOT NULL（0133 收紧）⇒ 「无主类的业务对象」在现 schema 下不可存在；「未绑类对象仍可定位/待完善」(A02) 需结合 P0-01 未绑类维护权限口径再定。

## 4. 与 6edf8468（刚合入的 bugfix）的关系

`6edf8468 fix(ontology): 补同步缺失向量前先 ensure 三核心向量集合` 改 `ontology_service.syncMissingClassEmbeddings`
（Milvus ensure + to_thread）；**不触碰** `business_object_service.py` / `business_object.py` / 前端目录页 ⇒ 对 ONT-01 无影响。
本分支即基于含该修复的 main `6edf8468`。
