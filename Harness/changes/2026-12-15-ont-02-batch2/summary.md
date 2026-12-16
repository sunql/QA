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

**T05 治理角色**（OQ-1 / OQ-2）**已于 2026-12-16 拍板**（见
`../2026-12-15-t05-governance-role-decision/decision-brief.md` §9）：
OQ-1 = admin 治理写面也要有授权记录；OQ-2 = governance 不继承 requireAdmin。
⇒ 本包「治理动作」面的写入口径改动登记为 TODO（当前仍 admin），改动面 3 个文件。


## 口径决策（2026-12-16 拍板）

见 `decisions.md`：
- **D-1**「共享类禁写」**先保持现状**（含知情代价与重新评估的触发条件）；
- **D-2** T05 的 OQ-1/OQ-2 已拍板，对本包的写入口径影响登记为 TODO（当前仍 admin）；
- **D-3** `uq_business_object_header_class` 唯一索引**不改**（它守的就是「头表类唯一」）。

## 增量（2026-12-16 线上反馈回流）

| 反馈 | 处置 | 落点 |
|---|---|---|
| 业务能力「新建业务指标」与 KPI 目录「新建业务指标」不一致 | 抽**同一个**窗口组件 `KpiCatalogFormModal`，两侧字段/校验/提交口径完全一致 | `frontend/src/components/kpi/KpiCatalogFormModal.tsx` |
| 指标详情内容少、不是 KPI 目录口径 | 业务能力区指标改挂 **KPI 目录**（`kpi_catalog` SSOT）；「管理指标」→「新增指标」 | `backend/app/services/object_workbench_service.py` + 迁移 `0215` |
| KPI 目录文案「KPI 编码/名称」 | 改「业务指标编码/业务指标名称」，新建按钮改「新建业务指标」 | `frontend/src/i18n/{zh-CN,en-US}.ts` |
| 管理本体类抽屉「重影 / 中文竖排」 | 宽表加 `scroll={{x:"max-content"}}` 横向滚动兜底 + 抽屉加宽到 1200 | `frontend/src/components/ontology/*.tsx` |
| 数据与知识「源类/目标类一边有值一边 `-`」 | 类名改由**服务端**解析（作用域外的类也能解析）并进读模型 | `source_class_name` / `target_class_name` |
| 所属类 ↔ 业务名两表无关联 | 所属类表点击即筛选业务名表，再点取消（显示全部） | `frontend/src/pages/object-workbench/ObjectFieldTable.tsx` |

### 菜单事故（2026-12-16，本地开发库）

排查菜单守卫时跑了一个「按当前种子清单清理不在清单里的行」的临时脚本，删掉了用户在
「菜单管理」里自定义的 4 个分区（本体治理 / 数据治理 / 流程管理 / Agent 管理）与 3 个条目；
因 `menu_config.parent_id`、`permission_grant.menu_code` 外键都是 **ON DELETE CASCADE**，
子项与授权一起消失且无备份。

- **恢复**：`backend/scripts/restore_local_menu.py`（幂等）重建 4 分区 + 3 条目 + 子项归位 +
  按子项复制组织授权；**角色级（USER）授权无法还原**，需在「角色授权」页补勾。
- **防复发**：新增守卫 `backend/app/tests/unit/test_menu_config_delete_guard.py`
  —— `backend/scripts/**` 与仓库根 `scripts/**` 不得删这两张表；
  `backend/app/**` 不得用原生 SQL 删（ORM 的 `delete(PermissionGrant).where(subject...)`
  是授权页 set-replace，合法）。菜单遵循 **UI 优先策略**：种子只 insert，
  用户自定义行本来就不在种子清单里 ⇒ 以清单为准清理 = 删用户数据。
- 顺带修：前端 `MetricTab.test.tsx` 断言改 `getAllByText`
  （表格开横向滚动后 rc-table 会多渲染一行 `aria-hidden` 的 measure row，重复了一遍列头文案）。
