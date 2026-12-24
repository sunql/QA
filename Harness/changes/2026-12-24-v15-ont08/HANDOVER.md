# ONT-08 交接清单（2026-12-24 · 因 API 配额中断）

## 已完成（已提交）
- `backend/app/domain/ontology_modeling_models.py`（302 行）：3 张表
  - `ModelingRun`（`modeling_run`）
  - `ModelingCandidate`（`modeling_candidate`）
  - `ModelingCandidateEvent`（`modeling_candidate_event`）
- `backend/alembic/versions/0230_v15_ont08_modeling_candidates.py`（314 行）：`revision="0230"` / `down_revision="0229"` ⇒ 链 `0230 → 0229 → 0228 → 0227 → 0226`，**单 head**
- `backend/app/domain/models.py`：+12 行（把新模块 import 进 `Base.metadata`，供 drift 校验与 autogenerate 看见三张表）

## 剩余工作
| # | 事项 | 处置方向 |
|---|---|---|
| R1 | **服务层**：候选提取（对象/属性/主外键/术语别名/指标文档关联/业务说明/规则候选）、每条显示**来源·理由·冲突·相似对象**、逐条接受/修改/合并/驳回 | 新建 `backend/app/services/ontology_modeling_*.py`（按职责拆小文件） |
| R2 | **采纳链路**：人工接受**只生成草稿** ⇒ 接 **INT-02 单一草稿写入口**（`Harness/changes/2026-12-22-v15-int02/`）；⛔ 禁止直接发布/执行生成脚本 | 草稿 kind 用现有类型；关系类草稿类型缺口已在 ONT-07 登记（`ONT07_EDIT_NOT_DRAFTABLE`）⇒ 需主控裁决是否扩展 |
| R3 | **无来源不得自动采纳**；**撤权后不可查看受限依据**；重复运行**不制造同版重复候选**；**保留拒绝历史**；模型失败可重试 | 服务层闸门 + 用例 |
| R4 | **规则候选交 RULE-01 审阅**（不自行发布） | 输出候选，交 B 线 RULE-01（已合并） |
| R5 | **效果基线**：固定一套采购表与制度真值 ⇒ 输出推荐数/正确数/遗漏/人工采纳率/耗时；**首轮用于建立基线，不虚设准确率** | 用例 + 归档 |
| R6 | **API 层 + 接线**（`main.py` + `tests/_testapp.py`，挂 `mustChangePasswordGuard`+`rateLimitDep`+`getDataAccessScope`；写路由 admin） | — |
| R7 | **前端**：OntologyDiscoveryPage 候选溯源/审核操作 | 复用既有候选审核 UI |
| R8 | **测试**：unit + integration + 相邻回归（本体/草稿/术语候选审核/ONT-07 校验器/ONT-09 校验器） | — |
| R9 | **归档六件套**（本 HANDOVER.md 保留） | — |
| R10 | **守卫登记**：新增开关/工具面时同步登记 `test_feature_flags_two_state` / `test_governance_write_route_auth` | — |

## 硬约束（勿违反）
- ⛔ **禁止直接发布或执行生成脚本**；**无来源不得自动采纳**；**人工接受只生成草稿**。
- 只保存**必要标识**（对象键/规则键/版本），**不复制受限原文**。
- 不改其他线契约（C 线归你；A 问答/证据；B 查询/指标/规则；D 认证）；不触碰生产；**不代签 G1–G5**；数字未知写 `unknown`；测试未跑/跳过单列。
- 不改 `baseline.csv`；新增 `integration/test_*.py` ⇒ 归档声明「需重算基线」+ 文件清单。
- 迁移用 **0231**（0230 已占）；新增开关默认关。

## 第二轮增量（2026-12-24 续跑后提交）
- **服务层** `backend/app/services/ontology_modeling/`（5 模块）：`modeling_evaluation.py` / `modeling_prompt.py` /
  `modeling_review.py` / `modeling_scope.py` / `modeling_service.py`
- **API** `backend/app/api/v1/ontology_modeling.py`（342 行）+ **schemas** `schemas/ontology_modeling.py`（239 行）
- **接线**：`main.py` + `tests/_testapp.py`；**守卫已同步登记**：
  `test_feature_flags_two_state` 加 `("ENABLE_ONTOLOGY_MODELING", ("/api/v1/ontology-modeling",))`；
  `test_governance_write_route_auth` 已更新
- **草稿入口**：`services/knowledge/draft_change_service.py` + `draft_manifest.py` 增补（接 INT-02 单一写入口）
- **单测** `backend/app/tests/unit/test_v15_ont08_modeling.py`（360 行）

## 剩余工作（续）
| # | 事项 | 处置方向 |
|---|---|---|
| R11 | **跑测试**：本包 unit + 相邻回归（本体/草稿/术语候选审核/ONT-07+ONT-09 校验器/两态表/路由守卫/ORM CHECK 对称），记录命令+退出码+通过数 | 专用库 `qa_metadata_test_v153d` |
| R12 | **集成测试**：候选提取→审核→采纳进草稿的端到端链路（当前只有 unit） | 新增 integration 文件（归档声明「需重算基线」） |
| R13 | **迁移演练**：`0229 → 0230 → 0229 → 0230` 往返 + 单 head + **有数据时 downgrade 响亮失败** | 空库须先 `upgrade head`（RULE-01 踩过） |
| R14 | **效果基线**：固定采购表与制度真值 ⇒ 推荐数/正确数/遗漏/人工采纳率/耗时；**首轮建立基线，不虚设准确率** | 用例 + 归档 |
| R15 | **前端**：OntologyDiscoveryPage 候选溯源（来源/理由/冲突/相似对象）+ 逐条接受·修改·合并·驳回 | 复用既有候选审核 UI |
| R16 | **归档六件套**（本 HANDOVER.md 保留） | — |
| R17 | **ORM ⇄ 迁移 CHECK 对称**确认（OPS-02 踩过：DB 有 ⇒ ORM 必须声明） | 跑 `test_orm_check_constraints.py` |

## 第三轮增量（2026-12-24 · 续跑后）
已提交（勿重做）：
- `75443104` 修两处真实缺陷 + **集成测试** + **效果基线**（真值 / 端点）
- `f699b1d8` **前端候选溯源与逐条处置** + **迁移 0230 演练脚本**
- `6f1892dc` **提示契约补齐**（payload 白名单 + targetKey 写法）⇒ 真实模型不再全判越界
- 本次补提交：`modeling_redaction.py`（230 行，新增）+ `modeling_service.py`（+33/-5）

## 剩余工作
| # | 事项 | 处置方向 |
|---|---|---|
| R18 | **跑全量相关测试并记录**：本包 unit + integration + 相邻回归（本体/草稿/术语候选审核/ONT-07+ONT-09 校验器/两态表/路由守卫/**ORM CHECK 对称** `test_orm_check_constraints.py`），记命令+退出码+通过数 | 专用库 `qa_metadata_test_v153d` |
| R19 | **跑迁移演练脚本**（`0229→0230→0229→0230` 往返 + 单 head + 有数据时 downgrade 响亮失败） | 脚本已存在；⚠️ 空库须先 `alembic upgrade head`；⚠️ alembic 读 `.env` 的 `DATABASE_URL`（须显式 export） |
| R20 | **归档六件套**（`baseline/design/tasks/verification/rollback/summary`，保留本 HANDOVER.md） | — |
| R21 | **前端 `tsc -b` + `build` + vitest** 复跑确认 | `cd frontend && npm ci` 后跑 |
| R22 | **CI 基线声明**：新增 integration 文件须在归档写明「需重算基线」+ 清单（**未改 `baseline.csv`**） | — |
