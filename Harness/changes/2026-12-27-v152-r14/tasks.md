# R14 · 反馈页回链与质量问题双向导航 · Tasks 与回填

> 按任务书 §3 `R14.T01 → T08` 执行；逐条对照 §4 C01–C09 交证据。未实测项一律「待验 + 责任人 + 复跑条件」，不伪造、不代签。

## 1. 分步实施记录

| 步骤 | 状态 | 落点 / 证据 |
|---|---|---|
| **R14.T01 固定基线** | ✅ 通过（隔离） | `baseline.md`：HEAD `fe2fe77e`、分支 `feat/v152-r14`、迁移 head `0233`、隔离库 `qa_metadata_test_v152_r14` / Neo4j 7688、开关与角色别名、改造前基线 19 backend passed + 36 frontend passed；第一处不符 M1–M8（前端类型映射丢 `backLink`/关联字段、裸 qualityPath、未判 versionMatch、回链参数无白名单、去反馈页丢 caseId、追溯无序号 / POSSIBLE 不分、403 不清旧数据、无人工确认写面）；实际组件定位见 `baseline.md` §5 |
| **R14.T02 固定关联** | ✅ 通过（隔离）；人工确认写面已由 B4 最小补齐 | **D3 复现**：隔离错答建立真实反馈链路（`POST /answer-feedback` → `/ops-feedback/ingest` → `GET /cases/{caseId}/trace`）；记录 trace 响应的 `navigation.backLink` 位置与前端映射丢失（M1/M2）。**B4 契约核对**：`gov01-quality-link/v1` 的 `CONFIRMED` 仅来自问题证据显式 `executionId` / `feedbackCaseId`；`POSSIBLE` 仅同对象键 / 同版本；`versionMatch` 独立；无标题 / 数字匹配。**最小补契约**：新增 `POST /governance/quality/issues/{issueId}/confirm-link`（admin；案件存在 + 执行号 / 对象 / 版本可核才写；不匹配 422 / 不存在 404；新 dict 证据 + `REVIEWED` 审计事件；幂等；不改状态；无迁移），见 `design.md` §2。**核验**：同一 `issueId`/`caseId`/原 `runId`/版本可核；无关联样本保持 `POSSIBLE` 不误配；同对象异版本 `versionMatch=false` 仍仅 `POSSIBLE`；展示层仅 `CONFIRMED && versionMatch=true` 称「已确认」（中文区分四态）。证据：`test_回链_人工确认整改关联仅可核才写且不误配`、`test_回链_反馈trace映射与同对象异版本仅列为相关`、`artifacts/confirm-link-sample.json` |
| **R14.T03 消费回链** | ✅ 通过（组件级隔离）/ 真实浏览器待验 | `types/opsFeedback.ts` 保留 `navigation.backLink` + `linkedIssues.relation/versionMatch/matchedBy`；`OpsFeedbackPanel` 用 `buildSafeQualityLink` 消费授权回链经 `react-router` `Link` 站内导航；关联问题条可携带回链参数 + `issueId` 打开详情；`GovernanceQualityIssueDetail` / 横幅「去反馈页」改为 `/retrieval-evals?caseId=N`，反馈页读 `?caseId` 自动打开对应 trace；质量页保留 `objectKey/versionKey` 精确过滤与 `useTablePagination()` 分页（筛选变化回第 1 页）；深链 / 刷新 / 浏览器后退由 URL + SPA 历史保证。证据：`GovernanceQualityPanel.test.tsx`（回链过滤 / 去反馈带 caseId / 深链 / 切换记录 / 空态重试）、`v15_ops_01.test.tsx`（backLink href / 站内导航 / issueId 附带 / `?caseId` 自动打开 / 切换与迟到响应 / 长文本 / 键盘聚焦） |
| **R14.T04 限制跳转** | ✅ 通过（隔离 + 组件）/ 真实部署走查待验 | 白名单工具 `governanceQualityLink.ts`：仅 `/data-quality?tab=governanceQuality` + 5 个契约参数；拒绝外域 / 协议相对 / 其它协议 / 反斜杠 / 控制字符 / `#` / 路径编码绕过 / 重复键 / 未知键 / 键编码 / 值内 `%` `//` / 伪造对象键 kind / 非正整数 caseId、issueId；缺回链 / 非法回链 ⇒ 安全退路 `QUALITY_FALLBACK_PATH`（静态、不带参数），不推测 URL；质量页 query 清洗：非法 / 未知参数整组作废并给「清除回链定位」；后端详情先可见性后返回（不可见 404 无标题 / 版本 / 链接），trace admin-only 403；前端 403/401 清详情 / 列表 / 追溯 / 导出入口。证据：`governanceQualityLink 安全校验` 6 组用例、`v15_ops_01.test.tsx` 缺授权 / 外域 / 编码绕过循环用例、`GovernanceQualityPanel.test.tsx` 非法参数 / 伪造 issueId / 403 清空、后端 `test_反向样例`（403 / 404） |
| **R14.T05 隔离同名对象** | ✅ 通过（隔离 + 组件）；J07/J08 沿用保守隔离 | 同题目原案 + 重放（共享 `sampleKey`、不同执行号）交叉验证：trace / 回链各自只命中自己执行号的回答对象；重放保留 `replayOfCaseId`、旧运行 / 旧案不变；同对象异版本不误挂；同键异组织（dept-b）列表回链过滤空集、详情 404 无泄露、`summary.totalVisible` 不泄露；真实 Bearer 会话撤权后统计 / 详情 401/403 无旧数据；前端撤权清列表 / 汇总 / 追溯 / 旧详情 / 导出入口。J07/J08 未决沿用保守隔离（无归属仅 admin、不自动认领 / 不扩权），见 `J07-J08.md`。证据：`test_回链_两条反馈重放交叉验证与同键异组织不串单`、`test_回链_回链参数按可见范围过滤且同对象不同版本不误挂`、`test_回链_真实会话撤权后统计与详情拒绝且不泄露`、前端撤权用例 |
| **R14.T06 复检留痕** | ✅ 通过（隔离）；答案真值裁决待 A5 | 旧运行保留（issue `sourceRun` 仍原 `executionId` / `runId`）；重放另编号（新 `caseId` / 新执行号，`replayOfCaseId` 指回原案）；重复扫描不重复增单（同对象同规则同版本只刷新 / 累计命中次数）；复发重开同一条（事件追加 `RECHECK_CLOSED` → `REOPENED`）；超时 / ERROR 不记零、不自动关单；**依赖恢复后再次复检仍命中 ⇒ 保持开放**（恢复服务不等于业务已修复）；`RESOLVED` 复检仍命中退回 `IN_PROGRESS`；人工确认只写证据 / 审计事件，**不改问题状态**（B4 管状态）；D3 只呈现 trace / 回链与状态，**A5 裁决答案**（A5 真实重放待验）。证据：`test_回链_问题详情显示获准原运行版本责任人原因与复检结果`、`test_扫描与复检超时未知不记零且不自动关单`（含恢复后仍开放断言）、`test_c05_修复后复检关闭且再次出现保留前序历史`、`test_c06_复发重开且不新建问题`、`test_回链_两条反馈重放交叉验证…` |
| **R14.T07 实机移交** | ⚠️ 待验（组件级通过；真实浏览器 / 桌面 / 窄屏 / 真实登录缺失） | 组件级已证：键盘聚焦（detail / issue link `focus` + `{Enter}` 打开）、长文本完整渲染、空数据空态、失败重试（列表 / 详情 / 追溯）、可聚焦链接。**真实浏览器（真实登录、不拦截 HTTP）**、桌面与窄屏布局、外部告警 / 恢复窗口缺失 ⇒ 单列待验（见 `verification.md` 待验表，责任人与最小复跑条件已列）；未触发真实通知 / 未触碰生产 |
| **R14.T08 回退与移交** | ✅ 方案就绪（隔离验证）；独立窗口演练待验 | `rollback.md`：撤回消费端差异（前端恢复旧展示）、保留原反馈 / trace / 治理历史 / 事件流水；后端 `confirm-link` 为新增端点，回退零数据风险；移交 B4（质量契约 / 自动判定基线）、A5（答案真值 / 复测）、R18（L3 联合验收）；越权 / 不可恢复立即停止条件与恢复后权限复查已列 |

## 2. 验收矩阵回填

| 编号 | 检查项 | 结论 | 证据 | 待验 / 复跑条件 |
|---|---|---|---|---|
| R14.C01 | 基线 | **通过（隔离）** | `baseline.md` §1–§6：HEAD / worktree / 环境 / 开关 / 角色 / 基线用例 / M1–M8 / 实际组件定位 | 无（真实环境相关项另列 C07） |
| R14.C02 | 固定关联 | **通过（隔离）/ 真部署待验** | 后端 `test_回链_人工确认整改关联仅可核才写且不误配`（POSSIBLE→CONFIRMED、版本 / 对象 / 执行号不匹配 422、非 admin 403、不存在 404、幂等、不改状态）、`test_回链_反馈trace映射与同对象异版本仅列为相关`；前端四态中文区分用例；`artifacts/confirm-link-sample.json` | 真实部署 + 真实管理员确认操作留痕（发布负责人 / B4）；样本为隔离 uuid 样本，不代签业务真值（A5） |
| R14.C03 | 消费回链 | **通过（组件级隔离）/ 真实浏览器待验** | `GovernanceQualityPanel.test.tsx` 去反馈带 `caseId`、回链过滤；`v15_ops_01.test.tsx` 授权 backLink href / 站内导航 / 关联问题 issueId / `?caseId` 自动打开 trace / 切换清空 / 迟到响应；`RetrievalEval.test.tsx` 页面回归 7 passed | 真实浏览器：反馈 → 问题 → 返回原反馈、刷新 / 后退 / 深链、切换记录无旧链接（前端 / 发布负责人；真实隔离栈复跑） |
| R14.C04 | 限制跳转 | **通过（隔离 + 组件）/ 真实部署待验** | `governanceQualityLink` 拒绝外域 / 协议相对 / 编码绕过 / 伪造对象 / 未知查询串 / 重复键 / 非正整数；缺回链安全退路；后端不可见 404 无标题 / 版本 / 链接、trace 403；前端 403 清数据 | 真实部署直接访问深链 / 旧链接 / 真实撤权账号（安全 / 发布负责人） |
| R14.C05 | 隔离同名对象 | **通过（隔离 + 组件）/ J07/J08 保守隔离待裁定** | `test_回链_两条反馈重放交叉验证与同键异组织不串单`（同题目两反馈、重放新旧执行、跨组织空集 / 404）；`test_回链_真实会话撤权后统计与详情拒绝且不泄露`；前端切换 / 迟到响应 / 403 清详情 / 列表 / 追溯 / 导出入口用例；`J07-J08.md` | J07 无主内容 / J08 依赖未知裁定后按当前权限复验（D1 / D2 / A5 / 治理负责人）；真实部署撤权 + 浏览器旧链接 / 复制 / 导出检查（发布负责人 / 安全） |
| R14.C06 | 复检留痕 | **通过（隔离）/ A5 答案裁决待验** | 旧运行保留 + 重放另编号 + 重复扫描不增单 + 复发重开保留前序事件（`test_c05_*` / `test_c06_*` / `test_回链_两条反馈…`）；超时 ERROR 不关单 + 恢复后复检仍命中保持开放（`test_扫描与复检超时未知不记零且不自动关单`）；`RESOLVED` 仍命中退回 `IN_PROGRESS`（`test_回链_问题详情…`）；确认不改状态 | A5 以原题 / 相同口径 / 可比快照新会话重放并给出业务真值裁决（A5 / 业务） |
| R14.C07 | 实机移交 | **待验（组件级部分通过）** | 组件级键盘 / 长文本 / 空数据 / 失败重试用例通过；真实浏览器（真实登录、不拦截 HTTP）、桌面 / 窄屏验证未执行 ⇒ 见 `verification.md` 待验表 | 需隔离后端 + 前端栈与真实管理员 / 普通用户账号；复跑命令与责任人见 `verification.md` §4；外部告警 / 恢复窗口缺失单列待验，不触发真实通知 |
| R14.C08 | 回退 | **通过（方案 + 隔离验证）/ 独立窗口演练待验** | `rollback.md`：消费端差异仅前端文件；`confirm-link` 新增端点回退零数据风险；原反馈 / trace / 治理历史保留；越权立即停止条件 | 授权独立恢复窗口按 `rollback.md` 演练并记录前后版本 / 权限 / 审计（发布负责人 / 运维） |
| R14.C09 | 交接 | **通过（隔离归档）** | 六件套 + `feedback-links.csv` + `access-denial-recurrence.md` + `J07-J08.md` + `artifacts/`；下游可定位测试名 / 文件 / 样例；未实测项单列并指定责任人 | 真实部署 / 浏览器 / A5 / J07-J08 按各表复跑条件回填；B5 按 §3 重算测试节点基线 |

## 3. 新增 / 变更测试节点汇总（交 B5；不改 `baseline.csv`）

| 类型 | 文件 | 变更 |
|---|---|---|
| 后端 integration（既有） | `app/tests/integration/test_v15_gov_01_quality_linkage.py` | 19 → **21**（+2）：`test_回链_人工确认整改关联仅可核才写且不误配`、`test_回链_两条反馈重放交叉验证与同键异组织不串单`；另 `test_扫描与复检超时未知不记零且不自动关单` 增补恢复后断言（节点数不变） |
| 后端 integration（既有） | `app/tests/integration/test_governance_write_route_auth.py` | 写路由登记 +1 参数化节点：`POST-/api/v1/governance/quality/issues/{issueId}/confirm-link`（120 → 121） |
| 前端（既有） | `src/tests/GovernanceQualityPanel.test.tsx` | 11 → **27**（+16：四态关联展示 / 去反馈带 caseId / 非法参数 / 伪造 id / 切换迟到 / 403 清空 / 详情 403 重试 + 键盘 / 空态 / 长文本 / 安全校验 6 组） |
| 前端（既有） | `src/pages/__tests__/v15_ops_01.test.tsx` | 7 → **16**（+9：backLink 站内导航 / 四态关联 / 非法回链退路 / 切换迟到 / 追溯 403 重试 / 列表 403 清空 / 深链 caseId / 长文本 / OpsMetricsPanel 撤权 2 例；其中运营面板原有测试重试增强） |
| 前端（既有，仅夹具） | `src/tests/RetrievalEval.test.tsx`、`src/tests/governanceQualityPanelInteractions.test.tsx` | 节点数不变（7 / 5）；前者补 `MemoryRouter` 包裹（页面内子组件用 Router hook），后者断言扫描状态中文「已完成」与错误 Alert 选择器 |
| 新增源文件（非测试） | `frontend/src/utils/governanceQualityLink.ts`、`frontend/src/pages/quality/qualityIssueColumns.tsx` | 无新增测试文件 ⇒ backend integration 分片文件面不变（交 B5 登记 2 个新增非测试源文件） |
| `baseline.csv` | — | **未改**（交 B5 按 P0-06 重算节点；无新增 / 删除 / 重命名 integration 文件） |

## 4. 未决事项

见 `summary.md` §4、`verification.md` §4、`J07-J08.md`（真实浏览器 / 真实部署、A5 真值、J07/J08、外部告警与恢复窗口、独立回退演练、G1–G5 不代签）。
