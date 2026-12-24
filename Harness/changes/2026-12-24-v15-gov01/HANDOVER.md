# GOV-01 交接清单（2026-12-24 · 因 API 配额多次中断）

## 已完成（已提交）
- **迁移 0231** `backend/alembic/versions/0231_v15_gov01_quality_linkage.py`（257 行）：
  `revision="0231"` / `down_revision="0230"` ⇒ **依赖 ONT-08 的 0230**（故本分支 merge 了 `feat/v15-ont08`，
  合并顺序必须是 **ONT-08 → GOV-01**）
- **域模型** `backend/app/domain/gov_quality_models.py`（260 行）+ **schemas** `gov_quality_schemas.py`（126 行）
- **服务层** `backend/app/services/gov_quality/`（6 模块）：`checks.py` / `object_key.py` / `queries.py` /
  `rule_catalog.py` / `scanner.py` / `visibility.py`
- **API** `backend/app/api/v1/gov_quality.py`（302 行）：读端点 `GET /rules`、`/issues`、`/issues/{id}`、
  `/issues/{id}/events` 登录态；**写端点 `POST /scan` 挂 `requireAdmin`**
- **接线**：`backend/app/main.py` + `backend/app/tests/_testapp.py` + `backend/app/domain/models.py`（注册新表）
- **集成测试** `backend/app/tests/integration/test_v15_gov_01_quality_linkage.py`（898 行）

## 剩余工作
| # | 事项 | 处置方向 |
|---|---|---|
| R1 | **跑测试**：本包 integration + 相邻回归（本体/草稿/ONT-07 校验器/ONT-09 校验器/INT-01/两态表/路由守卫），记录命令+退出码+通过数 | 用专用库 `qa_metadata_test_v153c` |
| R2 | **迁移演练**：`0230 → 0231 → 0230 → 0231` 往返；单 head 校验（注意 main 上**还没有 0230** ⇒ 需先合 ONT-08，或在 worktree 内连同 0230 一起验）；**有数据时 downgrade 必须响亮失败** | 参照 RULE-01 的 `migration_drill.sh`（空库须先 `upgrade head`） |
| R3 | **ORM ⇄ 迁移 CHECK 对称**：新表的 CHECK 约束 ORM 必须声明（否则 `test_orm_check_constraints` 红 + autogenerate 提议 DROP）—— OPS-02 踩过 | 跑 `test_orm_check_constraints.py` 确认 |
| R4 | **前端**：DataQualityPage 扩展（问题列表/责任人/批次/整改/复检/趋势；**未运行≠零问题**分开显示；计数不泄露） | 复用既有 DataQualityPage |
| R5 | **验收核对**：每类一正一反样例、重复扫描不重复派发、复检关闭、问题复发可追溯、**失权用户不能通过计数反推隐藏对象** | 逐条举证进归档 |
| R6 | **归档六件套**（本 HANDOVER.md 保留） | — |
| R7 | **守卫登记确认**：新增开关（若有）同步登记 `test_feature_flags_two_state` / `test_governance_write_route_auth` | 跑这两个守卫确认 |
| R8 | **CI 基线**：新增 integration 文件已登记「需重算基线」；**未改 `baseline.csv`** | 当批合并后统一重算 |

## 硬约束（勿违反）
- **不复制受限原文** —— 只存必要标识（对象键/规则键/版本）。
- **统一对象标识**用 ONT-07 的 `backend/app/services/ontology_object_key.py`（不另造键）；
  **关联有效期**用 INT-02 的 `backend/app/services/knowledge/relation_validity.py`（唯一口径）。
- 不改其他线契约（B 归你；A 问答/证据；C 本体/文档；D 认证）；不触碰生产；**不代签 G1–G5**；数字未知写 `unknown`；测试未跑/跳过单列。
- 不改 `baseline.csv`；迁移用 **0232**（0230 ONT-08 / 0231 本包已占）；新增开关默认关。

## 第三轮增量（2026-12-24 · 主控亲自验证后）

### 已修
- **测试 import 错误**（原本**收集期即失败**，一个用例都跑不了）：
  `DocumentParseRun` / `DocumentVersion` 在 `app.domain.document_pipeline_models`（不在 `models`）、
  `KnowledgeClaim` 在 `app.domain.wiki_models` ⇒ 已改为从正确模块导入。
  ⇒ 修后 **6 passed / 7 failed**（此前是 collection error，0 执行）。

### 剩余 7 个失败（精确清单，续跑时逐条修）
| 用例 | 失败原因 |
|---|---|
| `test_c01_同一对象同规则同版本扫描两次只出现一个未解决问题` | `TypeError: 'datasource_type' is an invalid keyword argument for DataSource` ⇒ **测试夹具字段名不存在**（查 `DataSource` 真实列名） |
| `test_c06_七类各放正常与异常样本至少十四条预期实际对照` | 同上（夹具字段名） |
| `test_c02_按类展示并跳回有权维护页` | `assert 'class:Supplier' == 'class:ORPHAN_FOR_VIEW'` ⇒ **共享库残留污染**（conftest/种子带入 `Supplier`）⇒ 断言需用「包含」而非相等（同 ONT-07 踩过的「本体类读开放」坑） |
| `test_c03_检查未运行与零问题分开显示且超时不记零` | `KeyError: 'total_visible'` ⇒ **API 响应缺字段**（补 `total_visible` 或改断言） |
| `test_c04_失权用户不能通过计数反推隐藏对象` | 计数语义（与 C03 同源） |
| `test_c05_修复后复检关闭且再次出现保留前序历史` | `assert 'CLOSED' == 'OPEN'` ⇒ **状态机**：修复后复检未关闭问题 |
| `test_c06_复发重开且不新建问题` | `assert 2 == 1` ⇒ **去重**：复发时新建了问题而非重开 |

⇒ 性质归类：**2 个是测试夹具缺陷**（字段名 / 断言口径）、**2 个是实现缺陷**（缺字段 / 状态机未关闭）、**1 个是去重缺陷**（复发重开）。
⇒ ⚠️ **续跑优先级**：先修夹具与断言（让用例能真跑），再修实现缺陷。

### 已验证的环境事实
- 库 `qa_metadata_test_v153c` 已 `alembic upgrade head` = **0231 (head)** 单 head（链 `0231 → 0230 → 0229`）；
- ⚠️ **0230 来自 ONT-08**（本分支 merge 了 `feat/v15-ont08` 的第一轮提交 `6baff2ce`）⇒
  **合并顺序必须 ONT-08 → GOV-01**，否则 main 上 0230 缺失 ⇒ 0231 悬空。

## 第四轮增量（2026-12-24 · 续跑后，已提交勿重做）
| commit | 内容 |
|---|---|
| `d7e64b24` | 修集成测试**夹具与断言口径**（7 个失败中的 **4 个**） |
| `f9723ffd` | 修 **三处实现缺陷**：① 关单复检不重开 ② 三列 `dict()` 崩类 ③ **活类判定恒假** |
| `5c85ebb3` | **前端质量联查面板**（问题列表 / 责任人 / 批次 / 整改 / 复检 / 趋势） |
| `34672af0` | `maintenancePath` 改成**前端页面路由**（原来误填 REST 接口路径） |
| `69419460` | 加开关 `ENABLE_GOV_QUALITY_SCAN`（**默认关**）⇒ 落地 C08「暂停新增扫描」 |
| 本次补提交 | 归档五件（baseline/design/tasks/rollback/summary）+ 路由守卫登记 |

**测试进展**：代理中断前已跑出 **233 passed**（具体命令与分布待归档 verification 补全）。

## 剩余工作
| # | 事项 | 处置方向 |
|---|---|---|
| R23 | ~~剩余 3 个失败复核~~ ✅ **已全部修复** —— 主控 2026-12-24 实跑 `test_v15_gov_01_quality_linkage.py` ⇒ **14 passed / 0 failed**（此前 6 passed / 7 failed）| —— |
| R24 | **补 `verification.md`**（含 233 passed 的命令/退出码/分布 + 各类一正一反覆盖 + 计数防泄露证据） | 六件套只差 verification |
| R25 | **迁移演练**：`0230 → 0231 → 0230 → 0231` 往返 + 单 head + **有数据时 downgrade 响亮失败** | ⚠️ 空库须先 `alembic upgrade head`；⚠️ alembic 读 `.env` 的 `DATABASE_URL`（须显式 export） |
| R26 | **前端复跑**：`npx tsc -b` + `npm run build` + vitest 确认 | `cd frontend && npm ci` 后跑 |
| R27 | **ORM CHECK 对称**确认（`test_orm_check_constraints.py`） | OPS-02 踩过：DB 有 ⇒ ORM 必须声明 |
| R28 | **CI 基线声明**：新增 integration 文件须在归档写明「需重算基线」+ 清单（**未改 `baseline.csv`**） | — |
| R29 | ⚠️ **合并顺序**：本包迁移 0231 `down_revision=0230` ⇒ **必须 ONT-08 先合、本包后合**（否则 0231 悬空） | 主控 |
