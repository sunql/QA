# APP-01 应用设计器带规则发布 · Baseline（T01 差异表）

- **包号**：A4 · APP-01（V1.5.2 · A 线 · AI 与问答 · 第 3 批 · P1）
- **任务书**：`docs/1220/QA_Harness_V1.5.2_18/A_AI与问答/A4_APP-01_应用设计器带规则发布.md`
- **基线**：`origin/main` = `e3729816`（worktree `.worktrees/baseline-13/.worktrees/v152-a4`，分支 `feat/v152-a4`）
- **迁移 head**：`0233`（唯一，`alembic heads` 输出 `0233 (head)`）⇒ **本包零迁移**（未新增 / 修改任何 ORM 表或列）
- **开关**：`ENABLE_AI_APPLICATIONS` + `ENABLE_AI_APP_DESIGNER`（**均默认关**；本包不新增开关）
- **日期**：2026-12-27

## 1. 起点：主线**已有什么**（复用为主，禁止重写）

| 面 | 既有能力 | 位置 | 本包处置 |
|---|---|---|---|
| 设计器骨架（八步向导） | 目录 / 预检 / 幂等草稿 / 版本反解 | `backend/app/services/ai_application_designer*.py`、`frontend/src/components/aiApplications/AiAppDesignerWizard.tsx` | **复用，不改清单模型**（任务书 Δ 明确） |
| 清单校验器 | 稳定摘要 / 逐项引用校验 / 空集必填 `emptyReason` | `backend/app/services/ai_application_manifest.py` | 复用；**规则分区收紧**（见 §2） |
| 版本状态机 | DRAFT → VALIDATED → GRAY → PUBLISHED / RETIRED；`expectedRevision` 乐观锁 + 行锁 | `backend/app/services/ai_application_transition_service.py` | 复用（并发发布只成功一次由此保证） |
| 规则引用分区 | `rules.items[{code, version}]`（**可选**分区）已在清单契约里 | `ai_application_manifest.py` §`_validateRules` | **复用形状**；只收紧判定 |
| RULE-01 决策表 | 版本化决策表（DRAFT → APPROVED → PUBLISHED → ARCHIVED）+ 有效期左闭右开 + 四眼审批 | `backend/app/domain/business_rule_models.py`、`app/services/business_rule/` | **只读引用**，不改 B 线契约 |
| B2 审阅协议与稳定版号 | `POST /business-rules/from-candidate/{id}`、稳定版号 `PROCUREMENT_LINE_JUDGEMENT@1`（摘要 `d51192c9…d2ef`） | `Harness/changes/2026-12-27-v152-rule-01/deliverables/*` | **直接消费**（不重做规则侧） |
| #306 待维护 / 硬错误 + 负责人与组织范围 | 第 1 步不再 422；负责人 / 组织范围维护位 | `a6612ebd` 之前的 `31f910ee` | 保留，**不重复改首步提示** |
| #309 草稿恢复 422 修复 | 客户端取信封里的 `selections`；向导逐字段白名单归一 | `a6612ebd`（**已在 main**） | 只**回归**，不平行重写 |
| #317 界面中文化 + 使用说明书 | 枚举中文、路径中文、字段归属模块 | `98f691ac`、`Harness/changes/2026-12-23-v15-batch-handover/AI-APPS-MANUAL.md` | 沿用同一口径 |
| A6 已发布应用入口 | `/chat?appKey=` 应用模式 | `eb524474`（#328） | 不动 |

## 2. 起点**缺什么**（本包要补的，且只补这三项）

| 缺口 | 现象 | 证据 | 本包补法 |
|---|---|---|---|
| **G1 真实已发布规则集联调** | 原归档 §7 明确登记「RULE-01 规则**选中**分支（`rules.items` 非空）**未跑通真实数据**」⇒ C01–C09 九项虽绿，但**没有一条走过真实已发布规则** | `Harness/changes/2026-12-24-v15-app01/verification.md` §7 | 用**生产定义模板** `PROCUREMENT_RULE_TEMPLATE`（= B2 交接件的 `samples.validRuleDefinition`，摘要 `d51192c9…d2ef`）经**真实 REST 链路**（建草稿 → 四眼审批 → 发布）造出 PUBLISHED 规则，再走设计器目录 → 预检 → 落草稿 → 发布 |
| **G2 退役 / 过期规则未被拦** | 规则校验只拦「非 PUBLISHED 且非 ARCHIVED」⇒ **已归档（退役）的规则照样能进清单并发布**，与 B2 交接契约「运行时要求当前 PUBLISHED」冲突；**有效期（`effective_from` / `effective_to`）完全没校验** | `ai_application_manifest.py::_validateRules` 旧判定 `status not in ("PUBLISHED","ARCHIVED")`；`ai_application_designer_build.py` 同一判定 | 抽出**唯一判定闸** `app/services/ai_application_rule_guard.py`，发布前校验与设计器预检**共用同一处**：退役 ⇒ `RULE_RETIRED`、过期 ⇒ `RULE_EXPIRED`、尚未生效 ⇒ `RULE_NOT_EFFECTIVE` |
| **G3 过期规则无界面提示** | 目录里规则只有 `code@version · name`，**不显示状态**（违反《界面可用性与可理解性规范》§1.1）；退役 / 过期项**仍可点**，用户填完才 422 | `ai_application_designer_catalog.py`（label 无状态）、`aiAppCatalogOptions.ts`（rules 直接透传 `item.label`） | 目录补 `effectiveFrom/effectiveTo/retired/expired/notYetEffective`；前端按中文状态**禁用**不可选项并给出中文说明（前端禁用**覆盖**后端拒绝前提，不许填完才炸） |

## 3. 本包**不做**的事（越界即停）

- **不改清单模型**（任务书 Δ：「复用八步向导，不改清单模型」）—— 只改**校验判定**与**目录字段**；
- 不改 B 线 RULE-01 的状态机、审批、发布、有效期语义；
- 不新增 alembic 迁移（head 保持 `0233`）；
- 不新增应用专属路由、不新建运行服务；
- 不新增 `api/*.ts` 导出函数（页面测试 mock 整个 API 模块 ⇒ 会把该模块覆盖率打到 0）；
- 不触碰生产、不代签 G1–G5、不改 `baseline.csv`。

## 4. 依赖与隔离

| 项 | 值 |
|---|---|
| 测试库（专用） | `qa_metadata_test_v152_a4` @ `localhost:5434`（容器 `qa-pg-a1`）⇒ **绝不碰 5433 的 `qa_metadata` 生产库** |
| Neo4j | `bolt://localhost:7688`（容器 `qa-neo4j-test`） |
| 业务源 / 生产库 | **未连接**（本包只读规则表 + 写应用草稿 / 审计 outbox） |
| 新增测试文件 | **0 个**（全部用例落在**既有** 3 个测试文件 ⇒ **CI 分片 / 基线不受影响**） |
