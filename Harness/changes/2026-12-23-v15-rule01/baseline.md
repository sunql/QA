# RULE-01 业务规则与决策表 · Baseline

- **包号**：RULE-01（V1.5.1 · B 线 · 数据与语义 · 第 3 批）
- **任务书**：`docs/1220/QA_Harness_V1.5.1/B_数据与语义/RULE-01_业务规则与决策表.md`
- **基线**：`origin/main` = `8d4cd0bd`（worktree `.worktrees/v152-b`，分支 `feat/v15-rule01`）
- **迁移 head**：0226（INT-02 占用）⇒ 本包新迁移 **0227**
  ⚠️ **顺延登记**：本包迁移与并行 **CHAT-01** 包（`0227_answer_feedback.py`）**撞号**
  ⇒ 两者都合并会产生**双 head**。主控已定：**CHAT-01 先合**（PR #295），
  **本包合并前顺延为 `0228`**（`down_revision = "0228"`）。
  ⇒ 本包**按 0227 完成开发与本地验证**（本地单 head 才能跑迁移演练），**交付时未改号**；
  顺延只改编号，**不改迁移内容与可逆性** ⇒ `verification.md §3` 的演练结论**仍然成立**。
  详见 `summary.md §7` / `verification.md §0`。
- **日期**：2026-12-23

## 1. 起点：仓库里**已有什么**（T01 差异表 · 取证结论）

| 面 | 既有能力 | 位置 | 本包处置 |
|---|---|---|---|
| 特征规则 | 特征 + 阈值档（1:N）、注册表整快照 + 精确失效 + 跨进程 `pg_notify` | `backend/app/services/feature_rule_registry.py`、`feature_rule_evaluator.py`、`feature_rule_cache_monitor.py`、`backend/app/api/v1/feature_rules.py` | **复用模式**（warmUp / invalidate / reloadOne / 写事务内 `pg_notify`），**不改**其行为 |
| 特征规则求值 | 5 个运算符、严重度取最大、特征缺失即跳过 | `backend/app/services/feature_rule_evaluator.py` | **不复用**：本包需要**决策表**（条件组合 + 优先级 + 有效期 + 空值语义），既有求值器是「单特征 × 阈值档」 |
| ONT-05 试算 | 只读沙箱试算（绑定 / 版本 / 幂等键） | `backend/app/services/ont05_dry_run_service.py` | **复用「无副作用」范式**（试算只写留痕表），**不改**其代码 |
| INT-02 草稿 | 草稿层 + 成组发布 + 有效期区间 + 投影按版本核对（迁移 0226） | `backend/app/services/knowledge/draft_change_service.py`、`draft_manifest.py` | **登记不改**（见 §3） |
| INT-01 统一查询 | 统一语义查询服务（逐入口开关、���级数据戳、语义版本投影） | `backend/app/services/unified_semantic_query.py` | **登记不改**；本包只做**规则判定层**，不改任何查询口径 |
| 采购口径 | `OVERDUE_OPEN_LINES`（净收货含冲销、关闭行排除、缺日期单列、收齐归集） | `backend/app/services/ai_application_query.py::_evaluateOverdue` | **复用为唯一权威口径**；本包**不实现第二套** |

## 2. 起点：仓库里**没有什么**（本包要补的缺口）

| 缺口 | 取证 | 影响 |
|---|---|---|
| **决策表** | 全仓 `grep decision_table / 决策表` ⇒ 零业务命中（只有注释与图表决策） | 无法表达「条件组合 + 优先级 + 有效期 + 空值语义」 |
| **规则版本历史** | `FeatureRule.version` 只是**乐观锁计数**；`rule_version` 只出现在 ONT-05 能力绑定与文档契约里 | 无「发布 → 按版本失效缓存 → 回退恢复原结论」的载体 |
| **重复 / 同级冲突 / 区间重叠校验** | 全仓 `grep priority conflict` ⇒ 零命中 | 同级冲突可发布 ⇒ 同一事实可能给出两个相反结论 |
| **审批绑定摘要** | 特征规则无审批环节 | 审批后改内容仍可发布 ⇒ 旧批准被静默覆盖 |
| **历史回放 / 版本差异** | 无 | 改阈值后无法回答「旧题结论变了没有」 |

## 3. 与 INT-02 草稿层的关系（**登记不改**）

INT-02 的「单一草稿写入口」有**三处硬编码白名单**（`draft_manifest.py` 的 `KIND_*`、
`draft_change_service.py` 的 `_resolve` / `effectiveDigest`、DB CHECK
`ck_kusiness_rule_change_target_kind`），且发布路径把候选物化成 **semantic_release 的
manifest**（`semantic_manifest_schema` 的固定形状：类 / 属性）。

⇒ 把「业务规则集」塞进 INT-02 的草稿层，需要**改 C 线的契约**（新增 kind + 白名单 +
DB CHECK 放宽 + manifest 形状），与本包纪律「不修改其他线契约」冲突。

⇒ **本包自建规则集生命周期**（`business_rule_set.status`：
`DRAFT → APPROVED → PUBLISHED → ARCHIVED`），但**保持 INT-02 的核心不变量**：
**草稿不写生效版**（编辑草稿只改 `DRAFT` 行，`PUBLISHED` 行不可变）。
⇒ 后续若 C 线愿意放开草稿 kind，RULE-01 的规则集可整体迁入（**登记为后续事项**，
见 `summary.md §接口需求`）。

## 4. 冻结样本与比较基线

| 项 | 值 |
|---|---|
| 工厂当地日期 | **2026-12-14**（固定日） |
| 单位 | 件 |
| 采购真值样本 | D1–D7（任务书 §4「复现用例数据」） |
| 口径来源 | `ai_application_query._evaluateOverdue`（**未修改**，只把净收货/未交量算式抽到共享模块） |
| 期望命中 | A 共 2 行 60 件；追问甲 1 行 30 件；A+B 3 行 140 件；D4 缺日期单列；D7 关闭排除 |
