# V1.5.2 C4 · ONT-08 基线（T01 差异表）

## 0. 实际 HEAD / 环境 / 依赖

| 项 | 值 |
|---|---|
| worktree | `.worktrees/v152-c4` |
| 分支 | `feat/v152-c4`（未 rebase / 未 merge / 未 checkout main） |
| 任务书 | `docs/1220/QA_Harness_V1.5.2_18/C_知识与本体/C4_ONT-08_AI建模发起、审阅与采纳.md`；**职责口径以 2026-12-27 第二批 APP-02 增补版总控为准**（`docs/1220/QA_Harness_V1.5.2_Batch2_APP02/00_总控与派单顺序.md` §1 C4 行 / §2.1 / §3） |
| 口径要点 | ① 先复验已合并 **#308 发起入口**，先做审阅与驳回；② 已发布类关系先测；③ 规则候选等 **B2 协议**；④ 同批新类关系等 **C3 的 R4**；⑤ 时点等 **C2 的 R3**；⑥ 模型端点不可用时只签契约结果（本轮本地 oMLX 可用 ⇒ 已跑真实基线）；⑦ **C4 只写候选适配**——共享服务（`draft_change_service` / `draft_manifest` / `draft_semantic_relation`）**未改**，按 C2→C3→C4 复核合入 |
| 基线 HEAD | `a625768c`（`origin/main` 快照；**已含第 1 批合并**：C1 迁移 0233 + 统一草稿服务；**#308 已合并** `f6556af3`） |
| 迁移头 | **0233**（本包不改迁移） |
| 开关 | `ENABLE_ONTOLOGY_MODELING`（默认 false）、`ENABLE_KNOWLEDGE_DRAFT`（默认 false）；测试内显式 `true` |
| 隔离 PG | `qa_metadata_test_v152_c4`（5434 / `qa-pg-a1`）；真实模型基线另用 `qa_metadata_test_v152_c4_baseline`；**不碰 5433 `qa_metadata`** |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688`（独立测试实例） |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v152_c4` / `127.0.0.1:19530`（本包建模路径不写向量） |
| 真实模型 | 本地 oMLX `127.0.0.1:8888/v1`，模型 `Qwen4-35B-A3B-4bit`（仅隔离基线库；仅发固定采购三表 + 制度标识，**无正文 / 无敏感数据**） |
| 角色 | 管理员 `X-User-Id: ont08-admin`（种子用户 ⇒ admin 角色 + `dbUserId`）；普通用户 `ont08-reader / X-User-Roles: user`；授权测试另建 `ont08-grant-reader`（`user`，无 admin 旁路） |
| 前置 PR 核对 | `#308` 已合入 `f6556af3`（发起入口 + 非管理员显式提示 + RULE/RELATION 提前禁用 + 备注不串行 + 术语映射延后）；**本包未重做** |
| 上游契约 | C1：`Harness/changes/2026-12-27-v152-int-02/draft-contract.json`（协议 `v152-int02/1.0`，含 `SEMANTIC_RELATION` 与 `REVOKED`） |
| 下游契约 | B2（RULE-01 审阅契约）**未合入本基线**（主线无 `2026-12-27-v152-*rule*` 归档）⇒ 登记待联；同批新类关系等 C3 R4；业务时点等 C2 R3 |

## 1. 复用（未重造）

| 能力 | 位置 | 复用方式 |
|---|---|---|
| 候选/事件域模型与迁移 0230 | `backend/app/domain/ontology_modeling_models.py`、`alembic/versions/0230_*` | 不动表结构；`VOID` 状态/事件常量与 CHECK 已有，本轮仅接线 |
| 候选提取 / 提示 / 脱敏 / 评估 | `backend/app/services/ontology_modeling/*.py` | 复用；仅补关系映射、批量作废、提示补关系类型白名单 |
| 草稿单一写入口 | `backend/app/services/knowledge/draft_change_service.py`、`draft_manifest.py`、`draft_semantic_relation.py` | C1 已提供 `SEMANTIC_RELATION` / `REVOKED` ⇒ 直接消费，不建第二套 |
| 发起建模入口（#308） | `frontend/src/api/ontologyModeling.ts`、`frontend/src/pages/discovery/ModelingPanel.tsx` | 复用；仅补「文档选择」与「草稿回读」 |
| 候选读的二次授权过滤 | `backend/app/services/ontology_modeling/modeling_redaction.py` | 实现已有但此前**API 未传 actor** ⇒ 本轮接线 |
| 真值集 / 效果基线 | `modeling_truth.py`、`modeling_evaluation.py`、`modeling_baseline.py` | 复用；真实模型基线重跑，不改真值 |
| 路由守卫登记 | `test_governance_write_route_auth.py`、`test_feature_flags_two_state.py` | 新增写路由登记 admin 门禁 |

## 2. T01 差异表（对照任务书 §4 C01–C09）

| 编号 | 处置 | 改动前状态 | 差异 / 动作 | 责任人 |
|---|---|---|---|---|
| ONT-08.C01 | 联 | 表授权过滤有服务层用例；文档过期 / 密级 / 关 AI 上下文**无证据** | 补 2 条集成用例（服务层范围 + HTTP 全链路 prompt 不含无权 id） | C4 |
| ONT-08.C02 | 复 | 无来源 / 字段越界 / 脚本已有 unit + 集成用例 | 引用；补「不可解析回复仍保留 token / cost」用例（计量红线） | C4 |
| ONT-08.C03 | 复 | 同表重跑 + 拒绝历史已有 | 引用；补「同表 + 同文档重复运行」用例 | C4 |
| ONT-08.C04 | 改 | 对象只入草稿已有；**RELATION 此前 409 `ONT08_EDIT_NOT_DRAFTABLE`**；RULE 无审阅契约 | C1 已加 `SEMANTIC_RELATION` ⇒ `modeling_review` 映射关系候选草稿 + 前端放开 RELATION；RULE 等 B2 未落 main ⇒ 保持 409 登记待联 | C4 / C1 / B2 |
| ONT-08.C05 | 联 | `filterVisibleCandidates` 已实现但 **HTTP 端点未传 actor**（撤权后仍可见）；无超时重试用例 | 修 API 列表/详情/流水/处置均传 actor；补文档撤权 HTTP 404、表授权服务层隐藏、超时重试不重复用例 | C4 |
| ONT-08.C06 | 验 | 基线公式与假模型用例已有；真实模型基线停在旧 prompt | 用本地获准模型 `Qwen4-35B-A3B-4bit` 重跑 `baseline_run.py`（prompt v3），产出 `candidate-score.csv` | C4 / 模型管理员 |
| ONT-08.C07 | 复 | 非管理员读/处置 403 + 前端显式提示（#308）已有 | 引用；补非管理员发起/运行列表/批量作废 403、缺模型配置拒绝用例 | C4 |
| ONT-08.C08 | 联 | 关开关停整组路由已有；**无批量作废接口**（模型有 VOID 常量未接线） | 补 `POST /candidates/void`（已决跳过、VOID 冻结）+ 停开关保留决定恢复 + C1 草稿撤销用例 | C4 |
| ONT-08.C09 | 联 | 驳回历史 / 重提取不复活已有 | 引用；补「再采纳另一条只入草稿、不触发发布」用例 | C4 |

## 3. 新增面（契约变更）

| 面 | 变更 |
|---|---|
| 迁移 | **无**（head 仍 0233） |
| API（增） | `POST /api/v1/ontology-modeling/candidates/void`（admin） |
| API（行为） | 候选读/流水/处置**按当前授权**过滤（`actor=user`；不可见 ⇒ 404） |
| 服务 | `modeling_review` 关系候选 → C1 `SEMANTIC_RELATION/CREATE`（字段映射见 `design.md`）；`voidCandidates`；`DECIDED_STATUSES` 加入 `VOID`（重提取冻结） |
| 提示 | `PROMPT_VERSION` `ont08-modeling-v2` → `ont08-modeling-v3`：提示列出 C1 `ClassRelationType` 白名单 |
| 前端 | 发起建模支持「指定文档」；已接受候选可「查看草稿」回读；RELATION 不再提前禁用 |
| CI 基线 | **新增 2 个 integration 测试文件 + 1 个 helper**（见 verification.md §CI 基线声明）；不改 `baseline.csv` |
