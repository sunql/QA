# V1.5.2 R13 · RULE 候选转业务规则草稿 —— baseline（T01）

- **包**：R13 · RULE 候选转业务规则草稿（V1.5.2 · 第三批增补 · C 线；C4 主责建模与前端 / B2 转换契约与测试）
- **日期**：2026-12-27
- **任务书**：`docs/1220/QA_Harness_V1.5.2_R12-R18/C线/R13_RULE候选转业务规则草稿.md`
- **总控**：`docs/1220/QA_Harness_V1.5.2_R12-R18/00_总控与派单顺序.md`；对照 `00_补充_代码审计未闭环项.md`
- **worktree**：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v152-r13`
- **分支**：`feat/v152-r13`（基线 `origin/main` = **`fe2fe77e0ed325085945ef8c921f41dd30149e36`**；未 rebase / 未 merge / 未 checkout main）
- **实际 HEAD（起始）**：`fe2fe77e0ed325085945ef8c921f41dd30149e36`
- **迁移头**：`0233 (head)`（唯一；本包**不新增 / 不修改迁移**）
- **工作区已有改动（起始）**：`git status --short` 为空（worktree 干净；主仓的未跟踪 `docs/1220/*` / 归档不在本 worktree 分支内）
- **相关开放 PR**：`gh pr list` 仅见 `#333 feat(r19): V1.5.2 补单 — INT-06 语义识别率度量与两库实机腿待验`（`feat/v152-r19`，不属于本包，未触碰）；按派单，本包作为本地分支交付、**不 push / 不开 PR / 不合并**；本 worktree 未创建 PR。

## 环境（严格隔离）

| 项 | 值 |
|---|---|
| worktree | `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v152-r13` |
| PostgreSQL | `qa-pg-a1` @ `localhost:5434`，专用库 **`qa_metadata_test_v152_r13`**（**绝不碰 5433 `qa_metadata` 生产库**） |
| Neo4j | `bolt://localhost:7688`（`qa-neo4j-test`） |
| Milvus | `http://localhost:19530`，逻辑库 `MILVUS_TEST_DB_NAME=qa_v152_r13`；`WIKI_VECTOR_SYNC_ENABLED=0` |
| pytest 串行 | `python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest …`（同机多条线共享锁） |
| 开关 | `ENABLE_ONTOLOGY_MODELING=true`、`ENABLE_KNOWLEDGE_DRAFT=true`（测试内 monkeypatch；默认关）；业务规则路由始终注册、写面 admin |
| 角色 | 管理员 `X-User-Id: ont08-admin`（种子用户 ⇒ admin 角色 + dbUserId）；普通用户 `ont08-reader / X-User-Roles: user` |
| 真实模型端点 | 本地 oMLX `http://127.0.0.1:8888/v1` 可达但**未持凭据**（无 key 返回 HTTP 401）⇒ 本轮未重跑真实模型；使用既有真跑基线库只读取证（见下「真实样本」） |
| 生产 / 业务源 | **未连接**；未部署；未 push；未开 PR；未合并；未代签 |

## 基线测试（改动前，HEAD fe2fe77e）

| 套件 | 命令（隔离环境） | 退出码 | 结果 |
|---|---|---|---|
| 后端既有集成（起始回归） | `TEST_DATABASE_URL=…/qa_metadata_test_v152_r13 pytest -q -p no:randomly app/tests/integration/test_v152_rule_01_ai_review.py app/tests/integration/test_v152_ont08_modeling.py` | 0 | **18 passed**（26.26s） |
| 前端既有建模套件 | `npx vitest run src/tests/ontologyModeling.test.tsx src/tests/ontologyModelingActions.test.tsx src/tests/ontologyModelingLabels.test.tsx` | 0 | **61 passed**（3 files，4.53s） |

## 复现分流（T02 / R13.C02）——现状与第一处不符

| 路径 | 起始现状（fe2fe77e） | 判定 |
|---|---|---|
| 后端普通接受 | `backend/app/services/ontology_modeling/modeling_review.py:449-459` 对 `RULE` 仍抛 `409 ONT08_EDIT_NOT_DRAFTABLE`，消息「RULE 候选交 RULE-01 审阅（**B2 审阅契约尚未合入**）」，`details.pendingPackage=RULE-01` | **过期提示**：B2 `rule_review.py` + `POST /api/v1/business-rules/from-candidate/{candidateId}` 已在基线（`business_rules.py:92-108`，协议 `v152-rule01/1.0`，201 `RuleCandidateReviewRead`） |
| 后端专用动作 | `from-candidate` 已存在（admin），只落 `DRAFT` 规则版本；缺定义 422 `RULE_REVIEW_DEFINITION_MISSING`、非法定义 422 `RULE_REVIEW_DEFINITION_INVALID`、已有草稿 409 `RULE_REVIEW_DRAFT_EXISTS`、非 PROPOSED 409 `RULE_REVIEW_CANDIDATE_NOT_PENDING`、非 RULE 422 `RULE_REVIEW_CANDIDATE_NOT_RULE` | **复用**（不重写）；本轮只补事务/可见性边界与端到端用例 |
| 前端 | `frontend/src/api/ontologyModeling.ts` 无 RULE 专用请求（`grep business-rules frontend/src` = 0）；`modelingColumns.tsx` 对 RULE 的接受/修改置灰且提示「审阅契约待联调」；`modelingCandidateDetail.tsx` 无 RULE 动作 | **缺实现**（本轮 T04/T05 补） |
| 建模生成 | `modeling_prompt.py` `ALLOWED_PAYLOAD_KEYS.RULE` 列出了 `definition`，但提示**未说明它是决策表定义对象** | **缺契约**（T03 追到生成点）；真实样本取证见下 |
| 候选保存 / 序列化 | `modeling_service._upsertCandidate` 存 `dict(draft.payload)` 进 JSONB；`GET /candidates` 原样返回 `payload` | **无丢失点**；本轮加回读断言 |

### 真实候选取证（只读既有基线库，不改写）

来源：隔离基线库 `qa_metadata_test_v152_c4_baseline`（5434，独立测试库）的 `modeling_run` id=1（`Qwen4-35B-A3B-4bit` / `ont08-modeling-v3`）的 `modeling_candidate`：

| 字段 | 候选 id 22 | 候选 id 23 |
|---|---|---|
| candidateType / targetKey | `RULE` / `rule:RULE-PO-HEADER-ITEM-001` | `RULE` / `rule:RULE-SUP-PO-002` |
| status / sources | `PROPOSED` / 表 T_PO、T_PO_ITEM；列 T_PO_ITEM.PO_NO；文档 `PROC-POLICY-2026@v1.0`（sourceId=1） | `PROPOSED` / 表 T_PO、T_SUPPLIER；列 T_PO.SUPPLIER_CODE；文档 `PROC-SUPPLIER-EVAL-2026@v1.0`（sourceId=1） |
| payload.definition 实际形态 | **自然语言字符串**（「每条采购订单明细（T_PO_ITEM.PO_NO）必须归属于一张已存在的采购订单…」） | **自然语言字符串**（「采购订单上的供应商编码（T_PO.SUPPLIER_CODE）必须在供应商主数据 T_SUPPLIER 中存在…」） |
| 直接转草稿的结果（按当前 `parseCandidateDefinition`） | 422 `RULE_REVIEW_DEFINITION_INVALID`（`definition 不是合法 JSON`） | 同左 |
| 处置 | 该样本是 v3 提示的产物 ⇒ 本轮提示 v4 补决策表定义契约；既有候选不可直接转草稿，需重新发起建模（前端提供入口） | 同左 |

> 注：`Harness/changes/2026-12-27-v152-ont-08/modeling-trace.json` 的 `realRun.candidates` 只保留 5 个字段
> （未含 `payload`）⇒ 本轮直接只读查基线库补全取证；未修改该归档 / 未修改基线库。

### 第一处与预期不符

`modeling_review.py` 的 409 提示仍把 B2 契约当作「尚未合入」（实际已在基线）且前端无 RULE 专用动作 ⇒ 规则候选在界面上**无法进入**已存在的 `from-candidate` 转换入口；
同时真实模型产出的 `payload.definition` 是自然语言（生成提示缺决策表定义契约）⇒ 即便接上入口也必然 422。

## 复用证据（同 SHA / 前置包）

| 能力 | 证据 | 本轮 |
|---|---|---|
| B2 转换契约 `v152-rule01/1.0`（`POST /from-candidate`、`GET /{code}/review`、`GET /approved`、四眼审批、发布/回退） | `Harness/changes/2026-12-27-v152-rule-01/`、`test_v152_rule_01_ai_review.py`（6 例，本轮回归重跑） | 复用；不重写求值 / 审批 / 发布 |
| ONT-08 发起建模 / 候选生成 / 候选处置 / 草稿回读 | `Harness/changes/2026-12-27-v152-ont-08/`、`test_v152_ont08_modeling.py`、`test_v15_ont08_modeling.py` | 复用；普通类/属性/关系/术语路径保持原样 |
| C1 草稿体系（`SEMANTIC_RELATION` 等） | `Harness/changes/2026-12-27-v152-int-02/` | 未触；规则候选不走本体草稿 |
| 界面可用性 / 双语规范 | `Harness/rules/界面可用性与可理解性规范.md`、`Harness/rules/国际化与多语言规范.md` | 本轮新增文案双语 + 前置禁用 + 动作一句话说明 |

## 差异清单（改动范围，T01 快照）

| 文件 | 改动 |
|---|---|
| `backend/app/services/ontology_modeling/modeling_review.py` | RULE 分支 409 提示替换为专用动作引导（去过期 `pendingPackage` / 「尚未合入」）；保留防绕过（仍不落本体草稿 / 不写生效规则） |
| `backend/app/services/ontology_modeling/modeling_prompt.py` | `PROMPT_VERSION` v3 → **v4**；新增由 `rule_model` SSOT 渲染的 RULE `definition` 契约（对象结构 / 行与条件键 / 运算符 / 域字段目录 / 严重度） |
| `backend/app/services/business_rule/rule_review.py` | 最小事务保护：并发撞 `(code,version)` 唯一约束 ⇒ 回滚 + 409 `RULE_REVIEW_DRAFT_EXISTS`（不 500）；`NOT_PENDING` details 加 `draftRef`（可回到已有草稿）；文档来源过期/停用 ⇒ 与建模读面同口径 404 `RULE_REVIEW_CANDIDATE_NOT_FOUND`（不泄露来源坐标） |
| `backend/app/tests/unit/test_v15_ont08_modeling.py` | 提示 v4 + RULE definition 契约单测（+1 例；既有 prompt 版本断言更新） |
| `backend/app/tests/integration/test_v152_ont08_modeling.py` | 既有 RULE 409 用例断言更新（旧提示已替换） |
| `backend/app/tests/integration/test_v152_r13_rule_candidate.py` | **新增**：C02–C06 跨包集成用例（真实 PG + 完整 API 链路） |
| `frontend/src/api/businessRules.ts` | **新增**：`createBusinessRuleFromCandidate`（`POST /business-rules/from-candidate/{id}`，201 `RuleCandidateReviewRead`） |
| `frontend/src/pages/discovery/ruleCandidate.ts` | **新增**：纯判定（定义对象检查 / 前置禁用 / `rule:` 引用解析 / 规则状态中文） |
| `frontend/src/pages/discovery/modelingRuleSection.tsx` | **新增**：RULE 详情专区（「转业务规则草稿」+ 缺失/非法定义时的「重新发起建模」入口） |
| `frontend/src/pages/discovery/modelingCandidateDetail.tsx` | 接入 RULE 专区；`rule:CODE@N` 草稿引用旁注中文 + 规则审阅指引 |
| `frontend/src/pages/discovery/ModelingPanel.tsx` | 专用动作弹窗 / 提交 / 201 结果映射（版本、状态、`draftRef`、候选号）/ 刷新定位；失败保留输入；切换候选/取消/切范围丢弃迟到响应；重新发起建模预填范围 |
| `frontend/src/pages/discovery/modelingActionModal.tsx` | `rule` 动作类型；忙态改用 `okButtonProps.loading`（避免 antd `confirmLoading` 吞掉取消 ⇒ 可取消在途请求） |
| `frontend/src/pages/discovery/modelingColumns.tsx` | RULE 提示文案更新为引导专用动作（普通接受/修改仍禁用） |
| `frontend/src/pages/discovery/modelingLabels.ts` | 错误码 `RULE_REVIEW_*` 中文「怎么办」映射 |
| `frontend/src/i18n/zh-CN.ts` / `en-US.ts` | 新增/更新 `ontologyModeling.*` 双语键（键集对等） |
| `frontend/src/tests/ontologyModelingRule.test.tsx` | **新增**：API 真实现直连 + 专用动作 / 前置禁用 / 重新生成 / 失败保留 / 忙态 / 迟到响应 / 错误提示 / 双语键集（13 例） |

> 无 alembic 迁移；无新增写路由（复用既有 `POST /api/v1/business-rules/from-candidate/{candidateId}`，已在 `test_governance_write_route_auth.py` 登记 admin）；未改 `draft_change_service.py` / 应用向导 / 决策表求值 / 有效期规则。
