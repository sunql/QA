# B4 · GOV-01（V1.5.2）· Tasks 与逐条回填

> 按任务书 §3 执行：`T01 → Δ → T02～T08`。
> ⚠️ **原 C01–C09 与 L3 六步分别判定（两栏分列，原包通过不代替实机联验）**；缺真实环境一律记「待验 + 责任人 + 复跑条件」，不代签 G1–G5。

## 1. 步骤执行记录（T01 → Δ → T02～T08）

| 步骤 | 状态 | 落点 / 证据 |
|---|---|---|
| **T01 差异表** | ✅ 已完成 | `baseline.md` §1–§4（HEAD `e3729816`、迁移头 `0233`、开关 / 隔离库 / 角色、#327 实际合入 `a5ec2506`、逐行差异与责任人） |
| **Δ 质量整改回链（先交契约）** | ✅ 已完成（隔离） | `linkage.py`（`gov01-quality-link/v1`）+ `context.py` + `trace.py` 共享判定；`deliverables/quality-link-trace-sample.json`（真实请求响应样例）；**未用模拟成功替代外部证据**（真实部署待验见 §4） |
| **T02 定位断点并先交样例** | ✅ 已完成（D3 已合入，D4 / C 线样例引用） | 核对 `GET /ops-feedback/cases/{caseId}/trace` 真实响应：`caseId / feedbackId / executionId / runId / linkedIssues`；给 D3 回链参数 `navigation.backLink`（含协议版本与拒绝样例 403/404）；D4 状态样例引用 `ops-02/deliverables/probe-state-samples.json`；C 线对象键/版本键复用 `ontology_object_key` 口径（未改 C 线） |
| **T03 增量接入** | ✅ 已完成（隔离） | 复用七类检测与去重键；问题详情定位原运行 / 版本 / 责任人 / 原因 / 复检结果；回链参数过滤先过可见性；复用 `/issues/{issueId}/recheck`；先写失败断言再最小修复（`test_回链_*`、`test_扫描与复检超时*`） |
| **T04 异常与恢复** | ✅ 隔离完成 / 真实环境待验 | 正常与异常扫描、复检、复发、暂停开关：`test_c03_*`、`test_c05_*`、`test_c06_*`、`test_c08_*` + 新增 `test_扫描与复检超时未知不记零且不自动关单`、`test_回链_真实会话撤权…`；admin vs 受限角色对照：`test_c04_*`、`test_回链_回链参数按可见范围过滤…`；监控快照过期引用 OPS-02 `test_snapshot_marks_stale…`；实际规模与耗时仅在隔离库测得（见 `verification.md`），生产规模 **unknown** |
| **T05 完整走查** | ⚠️ 待验（真实浏览器 / 真实部署缺失） | 组件级已测：回链过滤 / 直开详情 / 详情字段 / 非 admin 不显示 admin 链接 / 404 通用文案（`GovernanceQualityPanel.test.tsx`）；**真实浏览器从菜单进入、刷新、窄屏、键盘、真实角色走查**待有浏览器与部署环境时复跑（责任人：前端/发布负责人） |
| **T06 场景回归** | ✅ 隔离完成（C01–C09 见 §2） | 后端 `test_v15_gov_01_quality_linkage.py` 19 passed；前端定向 29 passed + 全量 `--coverage` 3640 passed；`test_governance_write_route_auth.py` 120 passed；OPS-01 / OPS-02 协核用例 8 + 2 passed |
| **T07 跨包联验** | ⚠️ 部分（契约与样例已交；接收方回执待收） | 交 `deliverables/quality-links.csv`、`scan-replay.md`、`L3-trace.csv`、`L3-exceptions.md`；D3 反馈页消费 `backLink.path` 待 D3；D4 状态对照引用待回执；业务治理负责人真实样本 / 审批待验 |
| **T08 回退与移交** | ✅ 方案 + 隔离验证（真实生产演练待验） | `rollback.md`；C08 暂停开关测试证明「停扫保留历史、再开启可恢复」；不批量改业务数据（既有 `test_c08_不批量改业务数据…`）；越权立即停止路径写入 `rollback.md` §4 |

## 2. 验收矩阵回填

### 2.1 原 C01–C09 结论栏（**本包回归判定**）

| 编号 | 处置 | 结论 | 证据（隔离真栈：PG 5434 + 完整 API） | 待验 / 复跑条件 |
|---|---|---|---|---|
| GOV-01.C01 | 复 | **通过（复用 + 回归）** | `test_c01_同一对象同规则同版本扫描两次只出现一个未解决问题`（19 passed 本次重跑） | 生产真实规模待验（运维） |
| GOV-01.C02 | 联 | **通过（隔离 API + 组件）/ 真实走查待验** | `test_c02_按类展示并跳回有权维护页`、`test_回链_问题详情…`（OWNER_MISSING 原因/责任人）、C06 七类正反（MAPPING_INVALID）；前端「去维护」跳转组件测试 | 真实浏览器从菜单进入并跳转有权维护页（前端/发布负责人；有浏览器环境复跑） |
| GOV-01.C03 | 联 | **通过（隔离）/ 真实部署待验** | `test_c03_检查未运行与零问题分开显示且超时不记零`、`test_c03_扫描类出错时该类不记零也不关单`、`test_扫描与复检超时未知不记零且不自动关单`；OPS-02 `test_snapshot_marks_stale_unknown_and_keeps_not_configured_distinct`（2 passed） | 真实依赖故障演练（运维；授权窗口） |
| GOV-01.C04 | 联 | **通过（隔离）/ 真实撤权走查待验** | `test_c04_失权用户不能通过计数反推隐藏对象`、`test_c04_单条问题不可见时返回404不泄露存在性`、`test_回链_回链参数按可见范围过滤…`、`test_回链_真实会话撤权后统计与详情拒绝且不泄露`；OPS-01 `test_导出同权限_受限仅本人_管理员全量_取件前撤权`（8 passed 组内） | 真实部署撤权 + 浏览器旧链接/复制检查（发布负责人/安全） |
| GOV-01.C05 | 联 | **通过（隔离）/ A5 真值待验** | `test_c05_修复后复检关闭且再次出现保留前序历史`、`test_c05_批次扫描关单保留旧证据`、`test_回链_问题详情…`（RESOLVED 仍命中 ⇒ IN_PROGRESS；超时 ERROR 不改状态） | A5 以原题/相同口径重放并与业务真值共同判通过（A5） |
| GOV-01.C06 | 验 | **通过（隔离，真实栈）** | `test_c06_七类各放正常与异常样本至少十四条预期实际对照`（10 正 + 7 负）、`test_c06_复发重开且不新建问题`；运营统计 / 同权导出 / 问题回链实证见 `verification.md` §3 | 真实部署七类样本规模与耗时（运维/业务） |
| GOV-01.C07 | 复 | **通过（复用 + 回归）** | `test_c07_写接口要求admin且读接口要求登录`（4 个写端点非 admin 403）、`test_governance_write_route_auth.py` 120 passed；回链/详情无权 404、非 admin trace 403 | 依赖不可用的真实环境演练待验（运维） |
| GOV-01.C08 | 验 | **通过（隔离）/ 独立窗口恢复演练待验** | `test_c08_不批量改业务数据且保留历史与原报告`、`test_c08_扫描开关关闭时暂停新增扫描且历史保留`（停扫保留历史；重开可恢复）；审计流水追加写 | 独立窗口暂停 / 恢复演练与生产审计核对（发布负责人；按 `rollback.md` 复跑） |
| GOV-01.C09 | 联 | **通过（隔离）/ 真实部署待验** | `test_c06_复发重开且不新建问题`（连续两次扫描不重复、修订后再扫重开同一条且保留 `RECHECK_CLOSED`/`REOPENED` 事件）；`test_c05_批次扫描关单保留旧证据` | 真实部署连续扫描与修订回归（发布负责人） |

### 2.2 L3 六步结论栏（**独立判定，不由 C 栏代替**）

| 编号 | 结论 | 已证（隔离） | 未证 / 待验（责任人 · 复跑条件） |
|---|---|---|---|
| L3.01 | **待验（隔离部分通过）** | 普通用户 `POST /api/v1/answer-feedback` 提交负反馈 ×2 次；admin 导入后同执行仅 1 案（`dedupe: duplicateFeedbackSubmitted=2 / casesForExecution=1`，`quality-link-trace-sample.json`）；原运行/执行标识：`executionId` + `runId` 由 `trace.identifiers` 返回 | **真实错答样本（如逾期行映射错误）+ 真值 + 真实用户路径**未在隔离环境外执行（A5/A4/业务）；禁止改业务源。复跑条件：A5 提供可复现错答原题、真值、原运行；真实部署下重复点击提交 |
| L3.02 | **待验（隔离部分通过）** | 真实请求 `trace`：`caseId=1 → feedbackId=1 → executionId=… → runId=run-… → linkedIssues[1]`；同一对象**另一版本**问题 `relation=POSSIBLE / versionMatch=false`，只有显式证据问题为 `CONFIRMED`；`backLink` 参数可定位 `/data-quality?tab=governanceQuality&objectKey=…&versionKey=…&caseId=…`；非 admin trace 403、不存在 404；质量页回链过滤按可见性 + 版本精确命中 | `/ops-dashboard`、`/usage`、真实运营账号浏览器走查、D3 反馈页消费 `backLink.path`（D3 前端）、真实对象/版本/规则样本（C 线 / 治理负责人）；无权限不给正文 |
| L3.03 | **待验（隔离部分通过）** | 扫描/复检超时 ⇒ `ERROR`，`categoryStates` ≠ `OK`，既有问题不关单、不记零（`test_扫描与复检超时…`）；监控快照过期 ⇒ `unknown/isStale`（OPS-02 用例 2 passed）；七类正反 + 同键开放问题不重复（C06 用例）；派单责任人可通过 `POST /issues/{id}/acknowledge?responsibleUser=…` 落库并在详情显示（`test_回链_问题详情…`） | `/status` 真实依赖不可用 / 恢复后扫描两次的真实环境演练；将已确认问题指派给数据 / 规则 / 本体 / 知识维护者的真实组织角色与审批（治理负责人 / 运维）；「未定位原因不得默认归错数据」需业务确认 |
| L3.04 | **待验（隔离部分通过）** | 责任人修订后问题页复检：仍命中 ⇒ 退回 `IN_PROGRESS`（保持开放）；通过 ⇒ `CLOSED` + `closeEvidence` + `lastRecheck.outcome=NOT_HIT`；复检超时 ⇒ `ERROR` 不改状态；旧错误证据/事件保留 | **A5 以原题、相同口径、可比快照新会话重放**及「复检 + 业务真值均通过才允许关闭」的双条件签认（A5 / 业务）；真实授权维护页修订与审批发布（治理负责人）；本轮仅验证 GOV-01 侧复检与关闭证据 |
| L3.05 | **待验（隔离部分通过）** | 反馈 → 问题：trace `linkedIssues` + `navigation.backLink`；问题 → 原运行/反馈：详情 `sourceRun`、`feedbackLinks`（仅 admin）；复发保留前序 `RECHECK_CLOSED` → `REOPENED` 事件；重复反馈不新增案件、重复读取不增计（OPS-01 `test_R11…` 通过）；真实重放独立计量（`feedback-trace.json` / `app-event-fields.json` 既有证据） | 真实页面双向导航与审计复核（浏览器）；真实重放运行独立计量在真实部署下复验（A5 / D3）；复发追前次整改需真实样本 |
| L3.06 | **待验（隔离部分通过）** | 跨部门（`dept-b`）列表回链过滤空集、`summary.totalVisible=0`、单条 404 无标题/版本/链接；真实 Bearer 撤权后详情/汇总 401/403 无旧数据；非 admin 不能写（403）；OPS-01 导出取件前撤权拒绝（8 passed 组内）；J07/J08 未裁定 ⇒ 保守隔离、不自动认领/不扩权并登记 `L3-exceptions.md` | 真实部署切换无权组织 / 撤权账号访问统计、详情、旧链接、复制、导出全链路（安全 / 发布负责人）；**J07 无主内容 / J08 依赖未知**待 D1/D2 裁定与 A5 回放（D1/D2/A5）；「未签不得认定已解决」 |

> **退出条件核对**：同一问题复检保留历史（✅ 事件追加 + 关闭证据 + 复发重开）；跨组织用户无法从数量或链接获知受限对象（✅ 隔离已验证；真实部署待验）。

## 3. L3 专项分工四条登记（增补版新增）

| # | 分工 | 本包执行与结论 | 证据 / 遗留 |
|---|---|---|---|
| 1 | **D3 先交协议（B4 核）** | ✅ 复核 #327 实际合入 `a5ec2506`（非候选 `fb8d0723`）；`GET /ops-feedback/cases/{caseId}/trace` 真响应映射 `caseId / feedbackId / executionId / runId / linkedIssues` 与问题 id；发现候选按 `objectKey` 查问题导致同对象命中即当关联 ⇒ 新增共享 `linkage.py` 区分 `CONFIRMED`（显式证据执行号/案件号）与 `POSSIBLE`（仅同对象键）；**两个同对象不同版本问题**实测：`versionMatch=false` 的那个仅 `POSSIBLE`，显式回链的那个 `CONFIRMED`；无新持久化 / 无迁移 / 无唯一约束变更；**禁止标题或数字匹配**（代码只用 `object_key` / `version_key` / 证据显式标识） | `test_回链_反馈trace映射与同对象异版本仅列为相关`；`deliverables/quality-link-trace-sample.json`；`design.md` §2 |
| 2 | **B4 主责** | ✅ 在 `GovernanceQualityPanel.tsx` 与 `gov_quality.py` 复用既有扫描与 `/issues/{issueId}/recheck`；角色路由已核（读=登录+可见性、写=requireAdmin、`test_governance_write_route_auth.py` 120 passed）；问题详情显示获准原运行 / 版本 / 责任人 / 原因 / 复检结果；管理员专属操作（扫描 / 认领 / 整改 / 复检 / 详情管理按钮 / 反馈回链 / 跳运行看板）非 admin 不渲染且后端 403；无权对象（列表空集 / summary 不计 / 详情 404 无标题版本链接）；**未改 D3 反馈页**，仅交回链参数 `gov01-quality-link/v1` 并两端共用 `linkage.py` | `test_回链_问题详情…`、`test_回链_回链参数…`、`test_回链_真实会话撤权…`；前端 `GovernanceQualityPanel.test.tsx` 11 tests；`design.md` §3–§6 |
| 3 | **D3 / D4（B4 配合核对）** | ✅ 复跑证据并登记：① 同一执行两次模型调用 / 重试反馈 / 重新打开历史 / 审批重放：`test_多次模型调用只计一次问答量…`、`test_重复提交同一反馈不重复建案…`、`test_R11…` 通过（问答量 `COUNT(DISTINCT execution_id)`，模型量逐次 `session_token_usage`）；② 真实降级 / 正常 / 失败 / 旧未知：`test_显式降级口径_历史未知单列_不误报降级` 通过（旧未知 `known=false` 单列，不冒充降级/未降级）；③ 导出按当前 `OpsScope` 重验、撤权后拒绝：`test_导出同权限_受限仅本人_管理员全量_取件前撤权` 通过；④ 扫描超时 & 监控快照过期 ⇒ 未知/异常、不记零、不自动关单：本包新用例 + OPS-02 `test_snapshot_marks_stale…` 通过；⑤ **外部告警凭据与独立恢复窗口不足 ⇒ 另记待验**（OPS-02 `alert-receipts.md` 外发恒 0、阈值未签、独立窗口演练待验，见 `L3-exceptions.md`） | 8 passed（ops-01 定向）+ 2 passed（ops-02 定向）；详见 `verification.md` §3 |
| 4 | **D1/D2 与 A5（B4 配合）** | ⏳ **待验**：J07 无主内容、J08 依赖未知分别回放由 D1/D2 与 A5 执行；本包在裁定前**保守隔离**（J07 无归属问题仅 admin 可见，非 admin fail-closed；不自动认领 / 不扩权；**不自动把无主历史认领**）；「A5 返回复测运行与原题差异；B4 据复检证据更新状态、保留复发历史」——B4 侧复检状态更新与复发历史已就绪（L3.04/L3.05 隔离证据），待 A5 回放结果回填 | `L3-exceptions.md` E-01/E-02；责任人 D1/D2/A5；复跑条件：J07/J08 裁定 + A5 返回原题与复测运行差异后，按当前权限复验并回填 |

## 4. 新增 / 变更测试节点汇总（交 B5；**不改 `baseline.csv`**）

| 类型 | 文件（既有，无新增测试文件） | 变更 |
|---|---|---|
| 后端 integration | `app/tests/integration/test_v15_gov_01_quality_linkage.py`（14 → **19**） | +5 节点：`test_回链_反馈trace映射与同对象异版本仅列为相关`、`test_回链_问题详情显示获准原运行版本责任人原因与复检结果`、`test_回链_回链参数按可见范围过滤且同对象不同版本不误挂`、`test_扫描与复检超时未知不记零且不自动关单`、`test_回链_真实会话撤权后统计与详情拒绝且不泄露` |
| 后端 unit | — | 无变化 |
| 前端 | `src/tests/GovernanceQualityPanel.test.tsx`（6 → 11）、`src/tests/governanceQualityApi.test.ts`（12 → 13） | +6 节点（回链过滤 / 非 admin 无案件号 / 详情字段 / 404 通用错误 / 非 admin 无管理员操作 / 回链参数透传） |
| 新增源文件（非测试） | `backend/app/services/gov_quality/linkage.py`、`backend/app/services/gov_quality/context.py`、`frontend/src/pages/quality/GovernanceQualityIssueDetail.tsx` | 无新增测试文件 ⇒ CI 分片文件面不变；测试节点 +5 integration / +0 unit / +6 frontend |
| `baseline.csv` | — | **未改**（交 B5 重算） |

## 5. 未决事项

见 `summary.md` §4 / `L3-exceptions.md`（真实部署走查、D3 反馈页链接消费、A5 回放与 J07/J08、外部告警回执、独立恢复窗口、生产规模耗时、G1–G5 不代签）。
