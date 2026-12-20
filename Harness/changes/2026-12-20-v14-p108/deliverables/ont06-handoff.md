# P1-08 → ONT-06 交接：采购问题、数据、条款与证据对照

- **来源**：P1-08 采购只读应用（`procurement-readonly` v1 清单）
- **数据快照**：D1–D7（工厂当地日期固定 `2026-12-14`，按日比较）；`ai_application_dataset_row`
  的 `procurement_demo_v1` 数据集（真实 PG 行，隔离测试专用）。
- **状态**：隔离测试逐项通过（C05/C06）；**采购负责人正式确认待签署（待确认）**。
- **对照表**：`deliverables/ont06-handoff.csv`

## 1. 问题 → 过滤 → 真值对照

| 问题 | 身份（DB 角色/组织） | 过滤参数 | 真值预期 | 隔离实测（P1-08） |
|---|---|---|---|---|
| 截至今天哪些订单已过承诺交期仍未交齐？ | `p108-proc`（`P108_PROC_VIEWER`，组织 A） | `filters={}` | 2 行 60 件（D1、D6）；D4 无日期单列；D7 已关闭排除；D3 已交齐；D2 未到期；D5 属 B 不可见 | 2 行 60 件：D1、D6；`anomaliesNoDate=[D4]`、`excludedClosed=[D7]`、`settled=[D3]`；请求 `organizationCodes=["B"]` → 403 `ORGANIZATION_OUT_OF_SCOPE` 且无 PO01 回显 |
| 只看供应商甲 | `p108-proc` | `filters.supplierKeys=["甲"]` | 1 行 30 件（D1） | 1 行 30 件（D1） |
| 切 A+B 授权 | `p108-proc-ab`（组织 A、B） | `filters={}` | 3 行 140 件（D1+D5+D6） | 3 行 140 件（D1、D5、D6）；按组织行键隔离（D1/D5 同 PO/行号不碰撞） |

**口径实现**（通用 `OVERDUE_OPEN_LINES` 引擎，不按应用编码分支）：
- 净收货含冲销（D6 60 + (-10) = 50 ⇒ 未交 30）；按组织/订单号/行号归属（数据集行带组织维度）；
- 已关闭状态排除（D7）；无日期单列异常（D4）；未到期不逾期（D2）；已交齐记 settled（D3）；
- 不同单位不直接加总：结果含 `overdueByUnit[]`，多单位时 `overdueQty=null`（D1~D7 均为「件」）。

## 2. 条款与证据定位回查

| 引用 ID | 文档 / 版本 | 定位 | 文本（脱敏） | 回查端点 |
|---|---|---|---|---|
| `policy-v1-art2` | `ont06_policy_v1.pdf` / `v1` | `page:1;section:第二条` | 承诺到货日期早于工厂当地当天，且未交数量大于 0 的订单行，判定为逾期。 | `GET /api/v1/ai-applications/procurement-readonly/citations/policy-v1-art2`（重验权限） |
| `appendix-v1-overdue` | `ont06_appendix_v1.xlsx` / `v1` | `sheet:逾期明细;cell:B2` | `A / PO01-10 / 2026-12-13 / 30` | 同上（按 citationId） |

- 运行结果含 `citations[]`（citationId/snapshotId/documentId/versionId/locator）；
  证据端点 `GET /runs/{runId}/evidence` 每次重验当前权限与清单知识快照，返回完整定位文本；
- **缺口登记（未改预期）**：现有采购旧查询/绑定仍存在 ONT-06 已登记缺口（跨组织同号碰撞/关闭行未排除/
  无日期未单列）；P1-08 的只读应用清单通过通用数据集引擎按新口径实现，**未改写既有 Agent/编译器/检索**；
  正式口径仍需采购负责人确认。

## 3. 只读与零写入（C06）

- 清单 `actions.items=[]`（显式 emptyReason）；`tools.blockedCategories` 覆盖
  `RFQ/CHASE/APPROVAL/SEND/WRITE`；只读白名单仅 `pending_delivery_query`；
- 诱导调用写工具（`procurement_chase_create` 等）在 `POST /tools/guard` 执行前 403
  `TOOL_WRITE_CATEGORY`；探针表（`procurement_chase_draft/line`、`procurement_rfq_draft`、
  `workflow_instance`、`business_command`、`approval_task`、`audit_outbox`）前后计数不变；
- 采购只做脱敏只读演示：不催交、不发送、不审批、不 ERP 写回。

## 4. 未覆盖 / 待确认（不代签）

- 真实生产/采购数据与文档管线联调（当前为 D1–D7 隔离夹具 + 脱敏条款素材）；
- G1/G2/G3 正式签署；P1-09 正式批准题=0；
- 采购负责人对 D1–D7 真值、条款定位与授权边界的确认：**待确认**（`signing-status.md`）。
