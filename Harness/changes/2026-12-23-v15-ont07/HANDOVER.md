# ONT-07 交接清单（2026-12-23 · 因 API 配额中断两次后的准确状态）

> ✅ **已结案（2026-12-23 · 第三任）**：R1～R8 **全部完成**，归档六件套已补齐
> （`baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` /
> `summary.md`）。本文**保留**作为过程记录；**结论以 `summary.md` 为准**。
>
> | 剩余项 | 处置 | 落在哪 |
> |---|---|---|
> | R1 业务对象节点缺失 | ✅ 根因＝头类回查用错映射（用了「类 id → **父类**编码」）⇒ 新增「类 id → **自身**编码」映射 | `49aa1345` |
> | R2 `affectedEdgeKeys` 缺失 | ✅ 在编辑服务实现（边的口径**唯一来源**＝画布读模型 ⇒ 预览与画布恒等） | `49aa1345` |
> | R3 草稿开关 | ✅ 测试按 INT-02 同款做法：monkeypatch + `getSettings.cache_clear()` + **重建 app**；**产品默认仍关** | `49aa1345` |
> | R4 `object_type` 含 None | ✅ 断言改「本用例种子所在组 ∈ 分组键集合」（读开放 ⇒ 集合相等永不成立） | `49aa1345` |
> | R5 关联保存返回 None | ✅ 409 响应体补 `details={"code": ...}`（结构化码） | `49aa1345` |
> | R6 前端多视图 | ✅ 列表 / 卡片 / 层级树 / 画布 + 只读画布 + 影响预览 + 草稿入口 | `df760d74` |
> | R7 归档六件套 | ✅ 本目录六件套 + 本文 | 本次提交 |
> | R8 相邻回归 + 守卫登记 | ✅ 12 个文件 **246 passed**；画布 6 条路由登记进 `test_governance_write_route_auth`（1 写 + 5 读）；未新增 `ENABLE_*` ⇒ 两态表无需登记 | `49aa1345` |
>
> ⚠️ 额外发现并修复的**共享服务真实缺陷**：`ontology_class_grouping_service.groupByOwner`
> 对 frozen dataclass 原地赋值 ⇒ **同部门第 2 张卡片 500**（`49aa1345`）。
> ⚠️ 服务文件超 800 行 ⇒ 拆出 `ontology_canvas_detail_service.py`（`b6d2aac4`）。

---


## 已完成（已提交 `127b9e29` + 本次修复）
- `backend/app/services/ontology_object_key.py`（109 行）：**统一对象标识**（列表/卡片/树/画布同源）
  —— `classObjectKey` / `businessObjectKey` / `propertyObjectKey` / `joinObjectKey` / `relationObjectKey`
  / `objectKeyKind` / `objectKeyCode` / `classCodeFromObjectKey`
- `backend/app/services/ontology_canvas_service.py`（629 行）：画布图模型（`CanvasNode`/`CanvasEdge`/`CanvasGroup`/`CanvasGraph`/`CanvasNodeDetail`）+
  `OntologyCanvasService`（图/列表/卡片/树/节点详情/影响预览/分组）
- `backend/app/services/ontology_canvas_edit_service.py`（478 行）：`CanvasEdit`/`CanvasIssue`/`CanvasValidation`/`CanvasDraftItem`/`CanvasDraftPlan` +
  `OntologyCanvasEditService`（四类校验：继承环/缺失父类/重复边/过期修订；草稿计划；INT-02 阻塞口径）
- `backend/app/api/v1/ontology_canvas.py` + `backend/app/schemas/ontology_canvas.py`：API 层
  （读：图/列表/卡片/树/节点详情；`POST /validate`；写：`POST /drafts` **requireAdmin**）
- `backend/app/tests/integration/test_v15_ont_07_canvas.py`（5 用例）
- **接线**（本次补）：`backend/app/main.py` + `backend/app/tests/_testapp.py` 挂
  `ontology_canvas.router`（prefix `/api/v1`，依赖 `mustChangePasswordGuard`+`rateLimitDep`+`getDataAccessScope`）

## 本次已修的两个真实问题
1. **实现缺陷**：`ontology_canvas_edit_service.py:262` 写成 `await session.execute(...).scalars()`
   ⇒ **await 绑错位置**（`.scalars()` 挂在未 await 的调用上）⇒ 运行期
   `AttributeError: 'coroutine' object has no attribute 'scalars'`。已修为
   `(await session.execute(...)).scalars()`。已用脚本全量扫过 3 个新文件 ⇒ **仅此 1 处**。
2. **测试缺陷（断言与既有契约冲突）**：本体类是**读开放**的共享知识资产
   （`OntologyClassGroupingService.listVisibleClasses` 明写「读开放」，与既有
   `GET /ontology/classes` 同口径）⇒ 画布里必然还有别的活类（含 conftest/种子带入的采购域类）
   ⇒ 原断言「集合相等」**永不成立**。已改为「本用例种子在」（`<=`）。

## 剩余工作（精确清单，按优先级）
| # | 事项 | 现状 / 报错 | 处置方向 |
|---|---|---|---|
| **R1** | **业务对象节点缺失** | admin 图里没有 `object:RESTRICTED_OBJECT` ⇒ `_visibleObjects`（`resolveObjectDirectoryScope`）没返回它 | 查 `business_object_scope` 对 `primary_domain_id=PROCUREMENT` + `header_class_id` 的可见性口径；补种子（可能需 `visible_roles` 或对象 ACL 行） |
| **R2** | **`affectedEdgeKeys` 缺失** | `OntologyCanvasEditService` 无该属性（测试期望它） | 要么在服务层实现（编辑影响边集合），要么调整测试期望 |
| **R3** | **草稿开关** | `POST /drafts` 返回 409 `ONT07_DRAFT_DISABLED`（`ENABLE_KNOWLEDGE_DRAFT` 默认关） | 测试用 `monkeypatch.setenv("ENABLE_KNOWLEDGE_DRAFT","true")` + `getSettings.cache_clear()`；**产品**仍默认关 |
| **R4** | **`object_type` 含 None** | 断言 `{None,'Transaction'} == {'Transaction'}` ⇒ conftest/种子带入的类 `object_type` 为空 | 断言只针对本用例种子，或实现对 `object_type` 空值的分组兜底（「待维护」/未分类） |
| **R5** | **关联保存返回 None** | `TypeError: 'NoneType' object is not subscriptable` | 查 `POST /drafts`（或关系保存端点）返回体组装路径 |
| **R6** | **前端多视图** | 未做（列表/卡片/树/画布 + 只读画布 + 影响预览） | 复用 `ontology_object_key` 统一标识；写操作接草稿入口 |
| **R7** | **归档六件套** | 只有本 HANDOVER.md | 补 baseline/design/tasks/verification/rollback/summary |
| **R8** | **相邻回归 + 守卫登记** | 未跑 | 跑本体 CRUD / 草稿 / ONT-09 校验器相关套件；**新增开关/工具面须同步登记「集合相等型守卫」**（两态表 `test_feature_flags_two_state`、路由守卫 `test_governance_write_route_auth`） |

## 硬约束（勿违反）
- 画布编辑写入**必须走 INT-02 草稿单一写入口**（`Harness/changes/2026-12-22-v15-int02/`），不新造写路径；
- 写操作**走 admin 守卫**（#286 已把 ontology joins/relations/restore/batch 收 admin-only）；只读画布对所有登录用户开放；
- **校验器与 ONT-09 共用**（`backend/app/services/ontology_template_validation.py` / `ontology_template_rules.py`）；
- 不改其他线契约（A 问答/应用；B 查询/指标/规则；D 认证）；不触碰生产；**不代签 G1–G5**；数字未知写 `unknown`；
- 不改 `baseline.csv`；新增 `integration/test_*.py` ⇒ 归档声明「需重算基线」+ 文件清单；
- 迁移用 **0229**（0226 INT-02 / 0227 CHAT-01 / 0228 RULE-01 已占）；本包**优先零迁移**。
