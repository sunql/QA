# ONT-02 对象工作台与建模交互 —— 汇总（batch 2）

> 2026-12-15 · 分支 `feat/ont-02-object-workbench`（基点 `6bbbcb82`）· 工作区 `.worktrees/b2-ont02/`
> 归档目录：`Harness/changes/2026-12-15-ont-02-batch2/`

## 1. 交付了什么

**后端**（+2258 行）

| 文件 | 作用 |
|---|---|
| `backend/app/services/object_workbench_service.py` | 对象上下文装配（主类/关联类/字段/关系/能力位）+ 字段乐观并发写入 + 建模重名检查 |
| `backend/app/services/object_workbench_access.py` | 资产键授权口径的实例查询能力位（fail-closed） |
| `backend/app/api/v1/object_workbench.py` | 三个端点：`GET /{code}`、`PUT /{code}/fields/{propertyId}`、`GET /modeling-check` |
| `backend/app/schemas/object_workbench.py` | 请求/响应契约（冲突回传服务端当前值与 revision） |

**前端**（+3259 行）

| 文件 | 作用 |
|---|---|
| `frontend/src/pages/object-workbench/*` | 详情页、字段侧栏、字段抽屉、建模向导、取数 hook |
| `frontend/src/components/ontology/*Tab.tsx` | 五个本体页签新增**可选** `scopeClassIds`（不传 = 原语义逐字不变） |
| `frontend/src/types/objectWorkbench.ts` / `api/objectWorkbench.ts` | 类型与 API |

**归档**：`baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` /
`summary.md` / `component-map.md` / `report.md`

## 2. 关键口径（不重复实现已有能力）

- **本体写入不搬家**：类/指标/Join/语义关系本体的增删改**仍走原入口**；工作台只做
  「对象范围收敛的只读复用 + 受控跳转」。键标志/外键引用**不开放**在工作台
  （改动会破坏 Join 目录与 NL2SQL 口径）。
- **字段元数据**才走新入口：admin + 乐观并发（revision 比对）+ 审计（复用 `OntologyService.updateProperty`）。
- **共享字段禁写**：共享类写入 409 `SHARED_FIELD_BLOCKED`（本体表无草稿层 ⇒ 不能污染生效版）。
- **冲突保留输入**：409 回传服务端当前值与 revision，前端保留用户输入并提供「载入服务端当前值」。
- **授权 fail-closed**：资产键授权缺失 ⇒ `canQueryInstances=false`（复用 P0-01 口径，未另建一套）。
- **空主类禁查禁发**、**未验证关系不产生 SQL**（编译器只读 `ontology_join`）。

## 3. 实测结果

| 范围 | 结果 |
|---|---|
| 后端单测 `test_object_workbench_service.py` | **18 passed** |
| 后端集成 `test_ont_02_acceptance.py` | **22 passed** |
| 前端 `ont_02.test.tsx` + `ont_02_wizard.test.tsx` + `objectScope.test.ts` + `objectWorkbenchApi.test.ts` | **33 passed** |
| 前端类型检查 `tsc --noEmit` | 无输出（通过） |
| 后端覆盖率（`COVERAGE_CORE=sysmon`） | **94.65%**（430 语句 / 23 未覆盖）≥ 80% 门禁 |
| 旧目录页回归 `ont_01.test.tsx` | 17 条既有用例全绿 |

环境：专用库 `qa_metadata_test_ont02`（5433，alembic head `0213`）、测试 Neo4j `7688`
（**7687 生产端口未触碰**）。

## 4. 未完成 / 阻塞（如实登记，不粉饰）

| 编号 | 事项 | 责任方 |
|---|---|---|
| U1 | 语义关系的**基数/分区**显式展示（本体模型无该列） | ONT-03 / 本体模型变更 |
| U2 | 目录级**对象可见性**按授权收窄（P0-01 `deriveObjectScope` 未接线，ONT-01 遗留） | ONT-01 / P0-01 |
| U3 | 草稿/生效版**双层存储**（本体表无草稿层 ⇒ 共享类禁写） | 本体侧独立立项 |
| U4 | 建模转送审的**审批承载**（`ENABLE_WORKFLOW` 默认关、无本体审批面） | ONT-03 / P1-04 |
| U5 | 指标多源作用域的**前端**可见性（服务端口径已正确，页签过滤口径待补） | P1-04 |
| E02 / E09 | 联合验收证据未产出 | 依赖 ONT-03 / P1-04 / P1-05 与生产发布窗口 |

## 5. 待本包之外的决策

**T05 治理角色**（OQ-1 / OQ-2）仍未拍板 ⇒ 本包的「治理动作」面目前按
「admin + 审计」实现；若决策为独立 `governance` 角色，工作台的写入口权限判定需相应调整
（范围可控：集中在 `object_workbench_access.py` 与路由守卫）。


## 口径决策（2026-12-16 拍板）

见 `decisions.md`：
- **D-1**「共享类禁写」**先保持现状**（含知情代价与重新评估的触发条件）；
- **D-2** T05 的 OQ-1/OQ-2 已拍板，对本包的写入口径影响登记为 TODO（当前仍 admin）；
- **D-3** `uq_business_object_header_class` 唯一索引**不改**（它守的就是「头表类唯一」）。
