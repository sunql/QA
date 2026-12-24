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
