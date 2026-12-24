# APP-01 低代码应用设计器 · Baseline

- **包号**：APP-01（V1.5.1 · A 线 · AI 与问答 · 第 3 批）
- **任务书**：`docs/1220/QA_Harness_V1.5.1/A_AI与问答/APP-01_低代码应用设计器.md`
- **基线**：`origin/main` = `b7a10eda`（worktree `.worktrees/v153-b`，分支 `feat/v15-app01`）
- **迁移 head**：`0229`（唯一）⇒ **本包零迁移**（未新增/修改任何 ORM 表）
- **新增开关**：`ENABLE_AI_APP_DESIGNER`（**默认关**）
- **日期**：2026-12-24

## 1. 起点：仓库里**已有什么**（T01 差异表 · 取证结论）

| 面 | 既有能力 | 位置 | 本包处置 |
|---|---|---|---|
| 应用模型（**唯一来源**） | 应用头 + 不可变版本 + 授权 + 评测报告 + 数据集 + 会话/运行 + 灰度命中 | `backend/app/domain/ai_application_models.py`（P1-08 / INT-04） | **复用，不改表** |
| 应用 DTO | `extra="forbid"` 请求体 + 读模型 | `backend/app/domain/ai_application_schemas.py` | **追加**设计器 DTO（不改既有字段） |
| 清单规范化与校验 | 稳定摘要 / 逐项引用校验 / 空集必填 `emptyReason` / 差异 | `backend/app/services/ai_application_manifest.py` | **复用**；仅追加 **可选** `rules` 分区 + `design` 过程态分区 |
| 版本状态机 | DRAFT → VALIDATED → GRAY → PUBLISHED / RETIRED；`expectedRevision` 乐观锁 + 行锁 | `backend/app/services/ai_application_transition_service.py` | **复用**（并发发布只成功一次由此保证） |
| 应用管理页 | 卡片 / 详情 / 校验 / 灰度 / 发布 / 回退 / 差异 / 历史 | `frontend/src/pages/AiApplicationsPage.tsx`、`components/aiApplications/*` | **保留**，新增「设计器入口」并列 |
| 已发布资源来源 | 语义发布（ACTIVE/ARCHIVED）、业务对象、KPI 指标（PUBLISHED）、知识快照（VALID）、模型配置（chat/vision）、只读工具白名单、角色、决策表（RULE-01 PUBLISHED）、数据集 | 各领域表 | **只读引用**，不改任何来源表的写入路径 |
| 采购只读口径 | `OVERDUE_OPEN_LINES` / `RATIO_AGGREGATE` | `backend/app/services/ai_application_query.py` | **复用**（不改口径） |
| INT-02 草稿隔离 | 草稿层 + 成组发布 | `backend/app/services/knowledge/` | 应用侧**已发布资源**选择器直接读生效表，不读草稿层 |
| RULE-01 决策表 | 版本化决策表（PUBLISHED/ARCHIVED） | `backend/app/domain/business_rule_models.py` | **只读引用**（`code` + `version`）；**未就绪时走无规则分支**（`rules.items = []` + `emptyReason`） |

## 2. 既有能力的**缺口**（本包要补的）

| 缺口 | 现象 | 本包补法 |
|---|---|---|
| 获准资源选择器 | 清单只能整份 JSON 提交，业务人员无从得知「哪些资源可用」 | `GET /designer/catalog`：只列**已发布 / 已启用 / 只读白名单内**的资源 |
| 八步向导 | 只有「编辑草稿 = 贴整份 JSON」 | 前端 `AiAppDesignerWizard`（八步）+ 服务端按步骤推导清单 |
| 保存与发布**分开** | 现有 API 允许「建版本即带任意清单」 | 设计器 `POST /designer/drafts` 只落 DRAFT；发布仍是独立的 `publish` 动作（带期望修订号） |
| 幂等保存 | `createVersion` 每次都新建版本 | 设计器按**配置内容摘要**（去过程态）复用同一 DRAFT |
| 资源失效预检 | 校验只在保存后手动触发 | `POST /designer/preview`：不写库的「下一步」预检，字段级定位 |
| 配置变更 ⇒ 旧评测失效 | 候选摘要含 `evaluationReports` 会自引用 | `candidateDigest` 排除 `evaluationReports` **与** `design`（过程态）⇒ 配置变更必然改摘要，步骤推进不改摘要 |

## 3. 本包**不做**的事（越界即停）

- 不新增应用专属路由到业务面（INT-05 消费既有发布契约，本包**不新建运行服务**）；
- 不让业务方录入连接串 / 任意 SQL / 脚本 / 未批准工具（DTO `extra="forbid"` + 服务端白名单 + 凭据/SQL 特征扫描）；
- 不改 B 线规则契约、不改 C 线本体/文档契约、不改 D 线认证契约；
- 不触碰生产、不代签 G1–G5、不改 `baseline.csv`。
