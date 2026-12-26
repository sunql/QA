# CHAT-01 V1.5.2 任务与验收矩阵（tasks）

> 执行顺序 = 任务书 §3：T01 → Δ → T02～T08。逐条证据路径见 `verification.md`。

## 1. 分步实施清单

### CHAT-01.T01 建立差异表

- [x] 记录实际 HEAD（`31f910ee`）、开关（`ENABLE_ANSWER_SAMPLES` 默认 false，无新增开关）、
  隔离环境（PG 5434 `qa_metadata_test_v152_a2` / Neo4j 7688 / Milvus `qa_v152_a2`）、
  迁移头（`0232 (head)` 单 head）、依赖（Python 3.12.16 / Node 26.7.0）与测试身份
  ⇒ `baseline.md` §1–§2。
- [x] 对照 §4 C01–C09 逐行标记：已满足（C01 部分）/ 缺能力（C02 范围误用、C06 重试去重）/
  缺证据（C08 真实消息与样本隔离、C05 正文保留）/ 被阻塞（C03/C04/C05/C09 真实路径待 A1/D1/C1）
  ⇒ `baseline.md` §1。

### CHAT-01.Δ 卡片接真实回答

- [x] **隔离样本和真实接口**：样本端点仍由 `ENABLE_ANSWER_SAMPLES` 门控且默认关；真实聊天不依赖该开关；
  前端 `answerCardFromChatMessage` 分离 `answerCard`/`applicationRun`/旧字段三路；样本数据不进入真实授权输入。
- [x] **真实查询服务端派生授权范围并与用户筛选求交**：新增 `answer_scope.py`；真实查询引擎
  `ai_application_query._resolveOrganizations` 与样本端点共用 `intersectRequestedOrganizations`；
  越界 403 `ORGANIZATION_OUT_OF_SCOPE`；无授权组织空卡不回落 A。
- [x] **映射真实运行结果到消息 + 导出显式降级标记**：`utils/answerRunCard.ts` 映射
  `OVERDUE_OPEN_LINES` / `RATIO_AGGREGATE`；`AnswerCardModel` 新增 `protocolVersion` / `degraded` /
  `degradationReasons` / `runId`；`AnswerCard` 渲染 `answer-degraded` 横幅；旧消息显式
  `REAL_RUN_FIELDS_MISSING`（`utils/answerCardMessage.ts`）。
- [x] **补重试去重**：`chatStore.retryMessage` 移除失败轮次后原位重发一次；错误消息 `message-retry` 入口；
  测试「一次重试只 1 张卡、1 个助手消息」。
- [x] **旧流隔离**：沿用并回归 `streamGen` 代次锁；新增「重试后旧失败流迟到 token/done 不覆盖」断言。
- [x] **引用撤权**：卡片只展示引用标识；`openCitationEvidence` 仅数值版本传 `fetchDocumentSource`；
  403 ⇒ `answer-evidence-forbidden` 且无 `answer-evidence-content`；已获准正文保留；字符串版本（v1）标签正确。
- [x] **实际请求与失败响应 / 待验说明**：样本 403/200 实际响应摘录见 `verification.md`；
  真实 A1 响应未取得（A1 并行未交付）⇒ 按任务书要求保留**待验说明**，未用模拟成功替代外部证据。

### CHAT-01.T02 定位断点并先交样例

- [x] 对照 `MessageItem` / `AnswerCard` 与真实运行序列化结果：确认真实运行字段缺省时旧消息卡片
  `state=READY` 但无指标/范围/运行号（曾可能被误当完整回答）⇒ 改为显式降级；
  `citations.versionId` 字符串版本此前被 `asNumber` 丢弃 ⇒ 放宽为 `number|string|null`。
- [x] 保留 #305 默认收起的抽屉（未改交互；补组件测试断言默认关闭、点入口才展开）。
- [x] **合成 orgs/suppliers 不可作为真实授权输入**：样本端点改为 DB 身份派生 + 求交；文档/夹具标明样本为演练。
- [x] **普通与流式末包差异**：已记录（`design.md` §3.4）：同步 `ChatResponse` / SSE `done` /
  历史回放三路同名字段；流式 `done` 帧与同步响应同形；`answerCard` 优先于旧字段避免重复卡片。
- [x] **协议版本与拒绝样例**：`deliverables/card-fixtures.json`（`chat01-card/v2` + R1–R7 拒绝样例）
  与 `deliverables/scope-redaction.md`（当前可用范围与待验）。

### CHAT-01.T03 增量接入

- [x] **用 A1 字段归一化消息，缺少数据给明确状态**：
  `answerCardFromApplicationRun` 对缺 `result` / 缺 `organizationCodes` / 缺核心指标 / 未识别 `kind` /
  运行失败均给 `UNAVAILABLE` + 原因码；旧消息给 `degraded` + `REAL_RUN_FIELDS_MISSING`。
- [x] **授权域从服务端派生，与筛选求交；无交集返回空或拒绝**：
  越界 ⇒ 403 `ORGANIZATION_OUT_OF_SCOPE`；无授权组织 ⇒ `EMPTY / NO_AUTHORIZED_SCOPE`；
  真实运行行/请求范围越界 ⇒ `SCOPE_VIOLATION` 整体隐藏。
- [x] **按会话、消息及运行号隔离旧流和重试**：`streamGen` 代次锁 + `retryMessage` 移除失败轮次重发；
  `runId`/`executionId` 进卡片模型；反馈仍按 `executionId` 关联原执行。
- [x] **先写暴露差异的断言，再最小修复**：样本端点范围负例（红→绿）、范围切换 140→60（旧 B 标签清除）、
  重试去重/旧流、降级显式标记、越界整体隐藏等测试先复现/断言。
- [x] **上游缺陷只交复现与消费端契约测试**：`answerRunCard.test.ts` 为消费端契约；真实 A1 字段联调待其交付
  （未改 A1 代码；缺外部字段的记录在 `summary.md` §4）。

### CHAT-01.T04 异常与恢复

- [x] **篡改组织及供应商筛选**：
  - 组织：仅授权 A 请求 `orgs=A,B` / `orgs=B` ⇒ 403，响应无 `PO01/140/80`（集成测试）；
  - 供应商：仅授权 A 传 `suppliers=甲` ⇒ 1 行 30 件、仅 A、无 B/80（集成测试）；
  - 前端样本面板 403 ⇒ `answer-status-forbidden`，不渲染旧卡片。
- [x] **快速切换会话 / 旧流**：既有 `streamGen` 回归 + 重试迟到旧流不覆盖新卡片（组件测试）。
- [x] **重复提交与撤权重开**：重试一次只一张卡（组件测试）；引用重新鉴权 403 不泄露摘要且保留获准正文
  （组件测试）；反馈重复提交无幂等键管控属 D3/OPS-01（本包只保证关联 `executionId`，未代其实现）。
- [x] **同步核对数字、图表、网络返回及复制内容**：
  - 数字：服务端 `overdueLines/overdueQty/numerator/denominator/value` 逐字取（契约测试断言不从行重算）；
  - 图表：混合单位强制表格不混加；前端不发明图型（样本服务端选图测试保留）；
  - 网络返回：集成测试走真实 HTTP 断言状态码/响应体；`card-fixtures.json` 固化形状；
  - 复制内容：消息正文仍由 `ReactMarkdown` 原样渲染，卡片不内联引用正文；未改复制路径（无新增复制入口）。
- [x] **附件不可用时保留获准文本**：引用打开 403 时答案正文仍在（组件测试），无摘要泄露。
- [x] **执行前 / 拒绝时 / 恢复后可核查记录**：
  执行前基线见 `baseline.md`；拒绝时响应/断言见 `verification.md`；恢复（开关关闭 / 回退面）
  见 `rollback.md` §3 复跑清单与结果。

### CHAT-01.T05 完整走查

- [x] **脚本/组件层覆盖**：`/chat` 普通问题（旧消息/纯文本）、真实运行卡片（采购/生产/降级/越界）、
  打开证据 403、重试、样本抽屉默认收起、样本关闭仍显示真实消息均有自动化测试。
- [ ] **真实浏览器走查待验**：隔离环境未起可用于浏览器走查的前后端页面（无浏览器/无 A1 真实消息），
  按任务书要求单列**待验**（不签正式通过；复跑条件：起隔离栈 + A1 字段就绪）；**未降级验收标准**。
- [ ] 直接从菜单进入 / 刷新 / 窄屏 / 键盘的**人工**浏览器记录：**待验**（同上；组件层已覆盖 antd 控件可访问性）。

### CHAT-01.T06 执行场景回归

- [x] 覆盖 §4 九行：C01–C09 逐条见 §2；先核对已有 V1.5.1 测试与当前输入，补未覆盖正反例：
  - 关闭样本仍可展示真实消息（C08 新断言）；
  - 越权筛选不扩大范围（C02 新断言 + 集成 403/收窄）；
  - 一次重试无重复卡片（C06 新断言）；
  - 引用失权保留正文 / 真实运行降级 / 越界整体隐藏（C05/C07/C09 新断言）。
- [x] 缺实例/身份/批准记录项单列（§2 待验项 + `verification.md` §4），不降级标准。

### CHAT-01.T07 跨包联验

- [x] 向 A3、A5、D3 交付 `deliverables/card-fixtures.json`、`deliverables/scope-redaction.md`
  （同一业务样本 D1–D7 / 生产双行 / 同一协议版本 `chat01-card/v2`；跨系统记录 `runId`/`executionId` 映射、
  成功与拒绝样例）。
- [x] **协作方暂未就绪时先完成独立验证**：A3（第 2 批）、A5（第 3 批）、D3（第 2 批）未在工作区就绪
  ⇒ 交付物已生成，回执状态 **待接收**（`scope-redaction.md` §4.1），未伪造回执。

### CHAT-01.T08 回退与移交

- [x] **无权行、合计、图表、引用均不泄露**：越界 403（无 `PO01/140/80`）；真实运行 `SCOPE_VIOLATION`
  行/合计/图/引用全清空；无授权组织空卡；引用 403 无摘要；证据仅展示标识。
- [x] **重试一次只出现一张卡片**：组件测试（1 用户 + 1 助手 + 1 卡片）。
- [x] **样本抽屉关闭也能正常聊天**：抽屉默认关闭（未改 #305）；样本关闭时真实消息卡片正常渲染。
- [x] **异常退纯文本且保留授权过滤**：`answerCardFromChatMessage` 无可展示内容返回 `null`（旧纯文本原样）；
  服务端异常/缺字段给 `UNAVAILABLE`/`EMPTY` 显式状态，不伪造成功；组织范围派生仍生效。
- [x] **关闭新展示，保留原文字与授权证据路径**：回退面见 `rollback.md`（关 `ENABLE_ANSWER_SAMPLES` / revert
  卡片映射；正文/图表/SQL/引用路径不变；引用撤权路径未被改写）。
- [x] **任何越权立即停止受影响路径**：回退触发条件与动作见 `rollback.md` §2。
- [ ] **不可用依赖保留待验，不修改测试门槛**：A1/D1/C1 外部材料未齐 ⇒ C05/C09/C03/C04 真实路径
  与浏览器走查保留**待验**（`verification.md` §4）；未调低任何阈值。

## 2. 验收矩阵回填（C01–C09）

| 编号 | 处置 | 输入与操作 | 必须断言 | 结论 | 证据 |
|---|---|---|---|---|---|
| CHAT-01.C01 | 复 | 旧纯文本、空结果和中断流 | 可读、明确无数据、中断未完成三种状态分开 | **通过（隔离）**：旧纯文本不套卡；空结果 `EMPTY` 不写 0；中断显示未完成不显示已完成；旧字段消息显式降级 | `v15_chat_01.test.tsx` · `answerRunCard.test.ts` |
| CHAT-01.C02 | 改 | A+B 切回A；越权篡改组织 | 140变60，旧范围与缓存明细清除；越权不扩范围 | **通过（隔离）**：A+B 140 → 重置 A 60 且旧 B 标签清除；仅授权 A 请求 A,B ⇒ 403 `ORGANIZATION_OUT_OF_SCOPE` 无 `PO01/140/80`；默认用全部授权组织 | 集成 `test_tampered_org_filter_cannot_expand_scope` / `test_server_derived_scope_grants_all_authorized_orgs_by_default` / `test_followup_scope_and_reset_over_http`；组件 C02 新用例 |
| CHAT-01.C03 | 联 | 时间序列、分类、混合单位三组 | 趋势、条形、表格分别命中，不能混加 | **样本路径通过（隔离）**；**真实路径待验（A1）**：样本 line/bar/table 互斥回归；真实运行混合单位 `overdueQty=null` + 强制表格不混加（契约测试） | 集成 `test_chart_kind_selection_over_http`；`answerRunCard.test.ts`；组件 C03 三例 |
| CHAT-01.C04 | 联 | 换页后追问甲，再重置 | 总量不随页变，筛选30件，重置60件 | **样本路径通过（隔离）**；**真实路径待验（A1）**：翻页 total=3/140、追问 30、重置 60；真实运行 `total` 取服务端字段（行集缺失仍呈现服务端 total 并标降级） | 集成 `test_paging_over_http_keeps_total_and_metric`；`answerRunCard.test.ts`；组件 C04 |
| CHAT-01.C05 | 联 | PDF、Excel 换版或失权后点击 | 授权版本定位正确，失权无摘要泄露，反馈关联原执行 | **前端/契约通过（隔离）**；**真实 PDF/Excel 换版与撤权待验（C1+D1+A1）**：只展示标识、重开 403 只显示失权且保留获准正文；字符串版本 v1 标签保留；反馈 `executionId` 落库/关联 | `v15_chat_01.test.tsx` C05 两例；`answerRunCard.test.ts`；集成反馈 4 例 |
| CHAT-01.C06 | 改 | 新问题先返回，旧流随后结束 | 旧结果不覆盖新卡片，错误重试不重复展示 | **通过（隔离）**：旧流不覆盖新卡片；错误后重试一次只 1 张卡/1 助手消息；旧失败流迟到帧丢弃 | `v15_chat_01.test.tsx` C06 两例（新增重试用例）+ 重试按钮用例 |
| CHAT-01.C07 | 复 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | **通过（隔离）**：样本 403 失权横幅不渲染卡；口径不可用 ≠ 空态；样本失败不伪造卡；真实运行缺范围/缺指标/运行失败/越界均显式 UNAVAILABLE/EMPTY；无授权组织空卡 | `v15_chat_01.test.tsx` C07 + 样本 403；`answerRunCard.test.ts`；集成越权/空卡 |
| CHAT-01.C08 | 复 | 关闭新展示，保留原文字与授权证据路径 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | **通过（隔离）**：样本关闭仍展示真实消息卡片；#305 抽屉默认收起；关闭样本端点 404；回退零迁移/零数据残留；复跑清单见 rollback §3 | `v15_chat_01.test.tsx` V1.5.2 两例 + 抽屉用例；集成 disabled/404 |
| CHAT-01.C09 | 联 | 先展示完整答复，再撤权并重新打开引用 | 卡片不自行重算，图表及抽屉不暴露已撤内容 | **前端/契约通过（隔离）**；**真实撤权重开待验（D1+C1+A1）**：卡片只取服务端数字（无算术）；越界 `SCOPE_VIOLATION` 图/表/引用全隐藏；引用 403 无摘要；抽屉默认关闭不占布局 | `answerRunCard.test.ts`；`v15_chat_01.test.tsx` C09 相关用例 |

> 「待验（A1/D1/C1）」= 外部真实数据/身份/版本材料未到位，**不把模拟成功写成通过**，未签 G1–G5。
