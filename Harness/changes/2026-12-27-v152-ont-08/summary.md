# V1.5.2 C4 · ONT-08 AI 建模发起、审阅与采纳（第 2 批）

- **任务书**：`docs/1220/QA_Harness_V1.5.2_18/C_知识与本体/C4_ONT-08_AI建模发起、审阅与采纳.md`
- **职责口径**：以 2026-12-27 第二批 APP-02 增补版总控为准（`docs/1220/QA_Harness_V1.5.2_Batch2_APP02/00_总控与派单顺序.md`）：先复验 #308 发起入口、先做审阅与驳回；已发布类关系先测；规则候选等 B2 协议；同批新类关系等 C3 的 R4；时点等 C2 的 R3；模型端点不可用时只签契约结果（本轮本地 oMLX 可用 ⇒ 已跑真实基线）；**C4 只写候选适配**（共享服务未改，按 C2→C3→C4 复核合入）
- **worktree / 分支**：`.worktrees/v152-c4` / `feat/v152-c4`
- **基线 HEAD**：`a625768c`（已含第 1 批 C1 迁移 0233 + 统一草稿服务；**#308 已合并** `f6556af3`）
- **代码提交**：`b16f5c2d`（本归档随 docs 提交）
- **迁移**：**无新增 / 无修改**（head 仍 `0233`）
- **开关**：`ENABLE_ONTOLOGY_MODELING`（默认 false）、`ENABLE_KNOWLEDGE_DRAFT`（默认 false）
- **状态**：代码 + 测试 + 归档六件套 + `modeling-trace.json` / `candidate-score.csv` 齐备；
  **未 push / 未开 PR / 未合并 / 未部署**；**未代签 G1–G5**

## 一句话

在既有 ONT-08（#302 + #308）上完成 V1.5.2 增量收口：**关系候选接入 C1 的 `SEMANTIC_RELATION` 草稿**（规则候选仍交 B2 审阅，契约未落 main ⇒ 保持 409 登记待联）、**候选读/流水/处置全部按当前授权过滤**（撤权后不可见）、**按批作废未发布候选**（保留人工决定）、**真实模型基线重跑**并修掉真实模型暴露的关系类型越界（提示 v3 由 C1 白名单同源渲染）；前端补「指定文档」发起与「查看草稿」回读。

## 改动清单

| 层 | 文件 | 变更 |
|---|---|---|
| 服务 | `backend/app/services/ontology_modeling/modeling_review.py` | RELATION → `SEMANTIC_RELATION/CREATE`（`sourceClass`→`sourceClassName` 等，仅三元组 + description）；RULE 409 明确 `pendingPackage=RULE-01`；新增 `voidCandidates`（仅 PROPOSED/INVALID，已决/已 VOID/不存在跳过，写 `VOID` 事件） |
| 服务 | `backend/app/services/ontology_modeling/modeling_prompt.py` | 提示契约 v3：列出 C1 `ClassRelationType` 白名单（SSOT 同源） |
| 域 | `backend/app/domain/ontology_modeling_models.py` | `DECIDED_STATUSES` 加入 `VOID`（重复提取冻结、不复活） |
| API | `backend/app/api/v1/ontology_modeling.py` | 列表/详情/流水/accept/modify/merge/reject 均以 `actor=user` 走二次授权过滤（不可见 ⇒ 404）；新增 `POST /candidates/void`（admin） |
| Schema | `backend/app/schemas/ontology_modeling.py` | `CandidateVoidRequest` / `CandidateVoidRead` |
| 守卫 | `backend/app/tests/integration/test_governance_write_route_auth.py` | 新写路由登记 admin 门禁 |
| 前端 | `api/ontologyModeling.ts`、`ModelingPanel.tsx`、`modelingCandidateDetail.tsx`、`modelingStartModal.tsx`、`modelingColumns.tsx`、i18n zh/en | 发起建模支持指定文档；已接受候选可「查看草稿」回读（`getKnowledgeDraft` 只读）；RELATION 不再提前禁用接受/修改（RULE 仍禁用）；i18n 双语键同步 |
| 测试 | 新增 `test_v152_ont08_modeling.py`(12) / `test_v152_ont08_recovery.py`(3) / `_v152_ont08_support.py`；更新 `test_v15_ont08_modeling.py`(1 节点改契约)、`unit/test_v15_ont08_modeling.py`(+1 提示白名单例) | C01–C09 增量覆盖（真实 PG + 完整 API 链路） |

## 验收结论（C01–C09）

| 编号 | 结论 | 核心证据 |
|---|---|---|
| C01 | **通过** | 过期/归档/关 AI/L2/L3 文档不进 scope、不进 prompt；HTTP 运行 `documentIds` 仅含有权文档 |
| C02 | **通过** | 缺来源/越界/脚本标 INVALID、不执行、不采纳（复用）；不可解析回复仍记 token/cost；真实模型 0 INVALID（v3） |
| C03 | **通过** | 同表同文档重跑 1 条候选 revision=2；驳回历史 REJECTED + REEXTRACTED 可查 |
| C04 | **通过（RULE 待 B2）** | 对象→CLASS 草稿、关系→SEMANTIC_RELATION 草稿并可回读；生效类/关系/发布版本不变；RELATION 端点类不存在 422 `UNKNOWN_CLASS`；RULE 409 `ONT08_EDIT_NOT_DRAFTABLE` |
| C05 | **通过** | 文档过期后候选列表空、详情/流水/处置 404；撤表 grant 服务层不可见；模型超时 FAILED + 重试仅 1 条 |
| C06 | **通过（首轮基线）** | 真实模型 `Qwen4-35B-A3B-4bit` + 真值 `proc-truth-v1`：25 推荐 / 8 正确 / 3 遗漏 / 17 误判；decided=0、adoptionRate=null；耗时 238464ms；`candidate-score.csv` |
| C07 | **通过** | 普通用户读/发起/批量作废 403；前端显式提示「AI 建模需要管理员权限」；缺模型配置 400 且不建运行 |
| C08 | **通过** | 关开关整组 404 且人工决定保留；批量作废只动 PROPOSED/INVALID；C1 草稿 revoke→REVOKED；重跑不复活；无新增类/发布 |
| C09 | **通过** | 驳回 A→重提取→采纳 B：A 历史可查、B 仅 1 条 CLASS/CREATE 草稿、无发布版本、生效类计数不变 |

退出条件：**发起、审阅、草稿回读均可在界面完成**（组件测试 + 构建 + 接口证据），**未授权、未批准的结果不进入生效版本**（接受前后 `ontology_class` / `ontology_relation` / `semantic_release` 不变，无自动发布路径）。**真实浏览器走查待验**（见下）。

## 交付文件

- `Harness/changes/2026-12-27-v152-ont-08/modeling-trace.json`（协议 `v152-ont08-modeling-trace/1.0`；真实模型运行号/scopeKey/候选清单/映射/成功与拒绝样例）
- `Harness/changes/2026-12-27-v152-ont-08/candidate-score.csv`（真实模型首轮基线逐类分数；非正式准确率）
- `tools/baseline_to_score.py`、`tools/build_modeling_trace.py`（复跑生成工具）
- 六件套：`baseline.md`、`design.md`、`tasks.md`、`verification.md`、`rollback.md`、`summary.md`

## 剩余阻塞 / 待联 / 待验

| # | 项 | 责任人 / 复跑条件 |
|---|---|---|
| 1 | **B2 协议**：RULE 候选保持 409（`pendingPackage=RULE-01`） | B2 合入 main 后复跑 `test_rule_candidate_*`，把映射改为审阅单号；C4 已提供 `modeling-trace.json` 接收字段 |
| 1b | **C3 的 R4 同批新类关系**：已发布类关系已测；同批新建类未生效不能作端点（422 `UNKNOWN_CLASS`） | C3 交同批端点解析样本后复跑关系候选（同批类 + 关系）；C1 契约 `sameBatchNewClass` |
| 1c | **C2 的 R3 业务时点**：本包未自定时点口径（文档过滤沿用既有 status/ai_context/密级） | R3 稳定后按其口径复跑文档候选过期用例 |
| 2 | **真实浏览器走查**（菜单进入 / 直接链接 / 刷新 / 窄屏 / 键盘 / 截图） | 本地无隔离部署与浏览器会话；在有隔离环境按任务书 T05 复跑（组件测试 60 例 + 全量 3456 例 + build 已绿） |
| 3 | 表级撤权 HTTP 面 | 建模端点 admin-only 且 admin 表授权旁路；服务层真实 PG 用例已验证；如 D1 提供非 admin 治理身份可补 HTTP 面 |
| 4 | 跨候选草稿依赖（一候选一草稿） | 已知限制：RELATION 端点类须已生效（422 UNKNOWN_CLASS）、DESCRIPTION 目标须已生效（409）；需先发布类再处置关系/说明 |
| 5 | 正式准确率 / 人工采纳率 | 业务人工处置候选后才有非空 adoptionRate；真值版本变更须升 `proc-truth-v1` |
| 6 | CI 基线重算 | **交 B5**：新增 2 个 integration 文件 + 1 helper；1 个既有节点改名、1 个写路由登记 +1、unit +1；**未改 `baseline.csv`** |

## 下游交接

- **C1（INT-02）**：消费 `v152-int02/1.0` 的 `SEMANTIC_RELATION` 与 `REVOKED`；成功样例（draftKey `ont08-{id}` + 回读 DRAFT）与拒绝样例（422 UNKNOWN_CLASS）见 `modeling-trace.json.crossSystemTrace.c1`。
- **B2（RULE-01）**：待审阅契约；当前拒绝样例 409 `ONT08_EDIT_NOT_DRAFTABLE`（`candidateType=RULE`、`pendingPackage=RULE-01`）。
- **A5（INT-03）**：`candidate-score.csv` + `modeling-trace.json`（同一业务样本 `proc-truth-v1` / `scopeKey e801523b...` / `runId 1`）；回执待收。

## 已做部分与边界（按增补版总控）

- **#308 发起入口复验**：管理员发起 201 / 运行可追踪、非管理员前端显式提示且按钮禁用 / 后端 403、RULE 提前禁用（RELATION 本轮放开）、备注不串行、术语映射延后（证据：`ontologyModeling.test.tsx`、`ontologyModelingLabels.test.tsx`、`test_non_admin_cannot_start_list_or_void`）。
- **先做审阅与驳回**：accept / modify / merge / reject / 事件流水 / 重复提取冻结 / 批量作废均真实 PG 用例；驳回后重提取再采纳另一条见 C09。
- **已发布类关系**：`SEMANTIC_RELATION/CREATE` 草稿 + 回读 DRAFT + 生效表不变；`UNKNOWN_CLASS` 422 拒绝样例。
- **共享服务未改**：仅改建模候选适配（`services/ontology_modeling/*`、`api/v1/ontology_modeling.py`、建模前端与测试）；`draft_change_service.py` / `draft_manifest.py` / `draft_semantic_relation.py` 未动，按 C2→C3→C4 复核合入。
- **模型端点不可用分支**：本次本地 oMLX 可用 ⇒ 已跑真实基线；若目标环境端点不可用，按总控只签契约结果（数字待验）。

## 复跑条件

1. 独立测试库 `qa_metadata_test_v152_c4`（5434）+ Neo4j 7688 + Milvus 逻辑库 `qa_v152_c4`；`TEST_DATABASE_URL` 显式导出；同机 pytest 经 `/tmp/qa_pytest_lock.py` 串行。
2. 命令见 `verification.md` §1 / §2；真实模型基线见 §3（独立库 `qa_metadata_test_v152_c4_baseline`，`alembic upgrade head` 至 0233）。
3. 前端：`npx tsc -b` → 定向 3 文件（60 例）→ `npx vitest run --coverage`（退出码 0、functions ≥80%、无 Errors 行）→ `npm run build`。
4. B2 合入后重跑规则候选用例；浏览器环境就绪后补 T05 走查证据。
