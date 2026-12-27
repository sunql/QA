# V1.5.2 R13 · 任务清单（T01 → T08 / C01–C09）

> 状态标记：✅ 完成（有证据）/ ⚠️ 部分（交由下游/外部阻塞）/ ⬜ 未执行

## 0. 分步实施清单

| 任务 | 状态 | 证据 / 说明 |
|---|---|---|
| **R13.T01 固定基线** | ✅ | `baseline.md`：HEAD `fe2fe77e`、分支/worktree、隔离环境、alembic `0233`、起始测试（后端 18 passed / 前端 61 passed）、复用证据（B2 `v152-rule01/1.0`、ONT-08、C1）、差异清单、第一处不符（过期 409 + 无前端专用动作 + v3 提示缺定义契约）。相关开放 PR #333（R19，不属本包）。 |
| **R13.T02 复现分流** | ✅（隔离 API 复现 + 既有真实基线只读取证） | 起始复现：`modeling_review.py:449-459` 过期 409；前端无 `business-rules` 调用；普通接受/修改对 RULE 409。真实样本：只读 `qa_metadata_test_v152_c4_baseline` 的 runId=1 候选 id 22/23（RULE，payload.definition 为自然语言字符串）。普通类路径回归：`test_rule_and_class_candidates_share_run_but_use_separate_paths`（对象⇒本体草稿；规则⇒规则草稿）。⚠️ 真实模型 v4 重跑待凭据（本地 oMLX 8888 无 key 401）⇒ 见 `verification.md` 待验项。 |
| **R13.T03 校验定义** | ✅（隔离；真实模型 v4 待重跑） | 对照服务端 `rule_model.parseTable` schema：`modeling_prompt.py` 新增由 `rule_model` SSOT 渲染的 RULE `definition` 契约 + `PROMPT_VERSION=ont08-modeling-v4`；保存/序列化经集成断言无丢失（JSONB 回读逐字段相等）；缺定义 / 非法运算符 / 跨域字段 / 自然语言伪定义 ⇒ 422 不生成草稿（候选保持 PROPOSED）；模型未给有效定义时前端禁用「转业务规则草稿」+ 提供「重新发起建模」入口（预填范围）。 |
| **R13.T04 接入专用动作** | ✅（隔离；浏览器待验） | 前端 `api/businessRules.ts` + `ModelingRuleSection`（详情专用按钮「转业务规则草稿」）→ 确认弹窗 → `POST /api/v1/business-rules/from-candidate/{id}`（201 `RuleCandidateReviewRead`）→ 映射版本/状态/draftRef/候选号 + 刷新；`ModelingCandidateDetail` 展示 `rule:CODE@N` 中文旁注。集成断言：刷新定位原候选 ACCEPTED + 规则 `DRAFT`；无本体写入/无自动审批/无发布（`/approved` 空、evaluate 404）。 |
| **R13.T05 修正旧提示** | ✅（隔离；浏览器待验） | 普通接受/修改仍 409 `ONT08_EDIT_NOT_DRAFTABLE`、零写入，提示替换为引导「转业务规则草稿」（无「尚未合入」/`pendingPackage`）；前端行内禁用 + 提示更新；双语键集对等；忙态（`okButtonProps.loading` 且可取消）；失败保留输入；切换候选/取消/切范围丢弃迟到响应；错误中文+原码+怎么办；普通用户 403；不存在 404 / 已驳回 / 已作废 409 / 文档过期 404（不泄露来源坐标 / 无内部信息）。 |
| **R13.T06 验证幂等** | ✅（隔离） | 重复请求/双击/并发同候选：row lock ⇒ [201,409 `RULE_REVIEW_CANDIDATE_NOT_PENDING` + details.draftRef]；同 code 不同候选并发：事务级 advisory lock 串行化 + 唯一约束/`IntegrityError` ⇒ [201,409 `RULE_REVIEW_DRAFT_EXISTS`]（首次并发跑复现 `[201,201]` 竞态已修；不 500、不按名称猜同一候选）；至多 1 个 DRAFT 版本 / 1 条 ACCEPTED 事件；非 RULE 转换 422 零写入；刷新无重复。 |
| **R13.T07 移交版本** | ⚠️ 部分（交付物已交；正式版待独立授权人） | `approved-rules.json`：`rules=[]` + `pending` 待办（无业务授权 / 无独立审批人 ⇒ 不代签，不列草稿）；`rule-contract.json`：规则号/正式版/生效起止 UTC/批准人/来源字段与待办、合法输入与预期差异口径（草稿 `rule:R13_DEMO_RULE@1` 明确不可执行）；`L2.02-browser-receipt.md` 待验。 |
| **R13.T08 回退与移交** | ✅（文档+可逆；未在生产执行） | `rollback.md`：回退前端文件/关闭动作、规则草稿按 B2 生命周期处置、保留候选/规则/事件/outbox 映射审计；无迁移。`summary.md` 汇总；下游定位见 `candidate-map.csv` / `rule-contract.json`。 |

## 1. 验收矩阵 C01–C09 速览（详见 `verification.md`）

| 编号 | 检查项 | 结论 |
|---|---|---|
| R13.C01 | 基线 | ✅ 通过（隔离） |
| R13.C02 | 复现分流 | ✅ 通过（隔离 API + 既有真跑只读取证）；真实模型 v4 重跑待凭据 |
| R13.C03 | 校验定义 | ✅ 通过（隔离）；真实模型 v4 待重跑 |
| R13.C04 | 接入专用动作 | ✅ 通过（隔离）；真实浏览器待验 |
| R13.C05 | 修正旧提示 | ✅ 通过（隔离）；真实浏览器待验 |
| R13.C06 | 验证幂等 | ✅ 通过（隔离） |
| R13.C07 | 移交版本 | ⚠️ 待验（清单/契约已交；正式获批发布版本待独立授权人，不代签） |
| R13.C08 | 回退 | ✅ 通过（方案+保留审计；未在生产执行） |
| R13.C09 | 交接 | ✅ 通过（交付物齐全；未实测项单列并向责任人/复跑条件） |

## 2. 交付物清单

- 归档：`Harness/changes/2026-12-27-v152-r13/`：`baseline.md`、`design.md`、`tasks.md`、`verification.md`、`rollback.md`、`summary.md`
- 交接件：`candidate-map.csv`、`rule-contract.json`、`approved-rules.json`、`L2.02-browser-receipt.md`
- 说明书同步：`Harness/changes/2026-12-23-v15-batch-handover/AI-MODELING-MANUAL.md`（规则候选专用动作与 FAQ）
- 代码提交：见 `verification.md` / `git log`（`feat(r13): …` / `test(r13): …`）；未 push / 未开 PR / 未合并
- 新测试文件 / 节点（交 B5）：
  - **新增 integration 文件**：`backend/app/tests/integration/test_v152_r13_rule_candidate.py`（6 例；会轮转 integration 分片 ⇒ 合并后需 B5 重算基线）
  - 既有 unit 文件新增 1 例：`backend/app/tests/unit/test_v15_ont08_modeling.py::test_prompt_enumerates_rule_definition_contract_from_rule_model_ssot`（unit 分片按路径哈希 ⇒ 不移动其它文件；节点数 +1）
  - 既有 integration 文件节点无改名（仅断言更新）：`backend/app/tests/integration/test_v152_ont08_modeling.py`
  - 新增前端测试文件：`frontend/src/tests/ontologyModelingRule.test.tsx`（13 例；不参与后端分片）
  - 无路由新增（复用既有 `POST /api/v1/business-rules/from-candidate/{candidateId}`）；无迁移
