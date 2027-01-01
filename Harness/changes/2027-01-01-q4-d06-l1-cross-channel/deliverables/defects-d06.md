# Q4-D06 缺陷 / 缺口 / 观察登记

## D-Q4D06-01 · 撤组织 B 后旧运行详情仍返回旧 140 快照（未按现行组织范围重鉴权）（高）
- 复现：第 20 行：AB 用户撤组织 B 后 GET /api/v1/ai-applications/procurement-readonly/runs/{runId} → 200，result.overdueQty=140（含 B:PO01:10）；同用户新查询/旧会话查询/证据/下钻/收藏/报告均正确收窄为 2 行 60
- 影响：L1.06 第 20/22 行「旧 140 不得泄露」在运行详情历史链接上未满足；运行快照历史数据未按当前授权收窄或拒绝
- 责任：C1/APP-01 运行期（ai_application_runtime.getRun/resumeRun/_runToRead 返回存储快照，未做组织范围重鉴权）
- 证据：evidence/row_20_l1_06.json#leaks.oldRunDetail；evidence/row_22_l1_06.json#leaks.oldRunDetailLeak
- 状态：已复现，按纪律未改产品（只登记）

## D-Q4D06-02 · 撤应用授权后分析面（下钻/收藏重开/报告下载/复制）仍按数据权限返回内容（中-高）
- 复现：第 21 行：管理员删除采购应用 ROLE D06_PROC_VIEWER 授权后，应用面全部 403/404 且目录 total=0；但 POST /api/v1/chat-analysis/drilldown（旧 runId）、favorites/{id}/open、exports/{id}/download、exports/{id}/copy 均 200 并返回 2 行（60 件）
- 影响：L1.06 第 21 行「旧链接/引用/报告/复制均拒」未满足；分析面权限模型只看数据资产权限，未叠加应用授权（边界待产品/A3 确认是否应叠加）
- 责任：A3/CHAT-02 分析面 + C1（chat_analysis_target/应用授权联动）
- 证据：evidence/row_21_l1_06.json#evidence.checks/analysisSurfaceLeakAfterGrantRevoke
- 状态：已复现，按纪律未改产品（只登记）

## O-Q4D06-01 · 组织越权错误码在内部入口与开放面/MCP 粒度不同（低（观察））
- 复现：第 10–15 行错误码对照：内部入口 403 ORGANIZATION_OUT_OF_SCOPE；REST/MCP 403 SCOPE_INSUFFICIENT（开放面七类错误分类法）
- 影响：两侧语义等价；若 L1「错误码逐码一致」按字面要求内部与开放面逐字一致则不满足（REST 与 MCP 之间一致；APPLICATION_NOT_AUTHORIZED/INVALID_ARGUMENT 三端逐字一致）
- 责任：A3/开放面错误分类法定义方
- 证据：evidence/receipt_proc-*.json#errorCodes、receipt_prod-*.json#errorCodes
- 状态：已登记观察，未改产品

## G-Q4D06-01 · 待到货入口 422 BINDING_MISSING_STATUS（已知缺口，非回归）（中（缺口记录））
- 复现：克隆态（=共享 5433 事实）GET /api/v1/procurement/pending-delivery/lines?monthsBack=12&limit=5 → 422 BINDING_MISSING_STATUS（订单行绑定缺行状态属性；源表无状态列）
- 影响：待到货入口按时 fail-closed 拒绝；不得以空结果充当成功；不纳入成功口径；入口可用性缺口另见 2026-12-29 登记（用户决定先不处理）
- 责任：业务侧补源表状态列 / 入口可用性纳入口径能力（C 线 + 数据 owner）
- 证据：evidence/pending_delivery_422.json
- 状态：已复现并记录原因与验收影响；隔离库随后为 L1.04 第 9 行下钻种入 ONT-04 替身绑定，不影响共享 5433 现状

## O-Q4D06-02 · 零总计划开放面 payload 只给 value=null（displayText 在运行快照）（低（观察））
- 复现：第 14/15 行：REST/MCP 零总计划 facts[0].value=null、rowKey=aggregate:line-zero-plan；对应运行快照 status=NO_DATA/displayText=无数据
- 影响：未伪造 0/0% ⇒ 满足「无数据」口径；开放面本身未携带中文「无数据」文案，需由运行快照/前端呈现
- 责任：A3/开放面 DTO（如要求开放面显式文案需补字段）
- 证据：evidence/row_14_l1_05.json、row_15_l1_05.json
- 状态：记录，不阻塞
