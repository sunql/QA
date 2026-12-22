# B6 文档删除授权缺口 · V1.5.1 INT-07.Δ —— 摘要（summary）

> **一句话**：`DELETE /api/v1/documents/{id}` 此前仅需登录且 `deleteDocument` 不过密级闸
> （B6 HIGH）⇒ 任意登录用户可删任意密级文档；本包按 V37 建议与同 router 既有 admin 模式
> 收紧为 **admin-only + `requireAdmin` + 服务层 admin 兜底 + `getDocument(user=actor)` 密级闸**，
> 并补齐本人/他人/跨组织/撤权/后台入口负例与「拒绝后原件、索引、元数据不变」对账。

---

## 1. 结论

| 问 | 答 |
|---|---|
| **能否交接** | ✅ 可以（六件套归档 + 测试证据 + 回退说明） |
| **能否验收（技术 / 隔离环境）** | ✅ 可以 —— 新增 7 个用例项 + 既有 4 条删除链用例 **11 passed**；核心文档回归 **154 passed**；删除+图侧 **44 passed**（exit 0）；鉴权守卫 **11 passed**（exit 0） |
| **能否验收（生产 / G1 签署）** | ❌ 不可以 —— 未触碰生产；**生产仍运行旧代码**，B6 缺口直到本分支合入并发版才消除；G1～G5 未代签 |
| **是否新增开关/迁移** | 无开关、**零迁移**（head 仍 0225）、无 `baseline.csv` 改动 |
| **CI 基线** | 未新增 integration 文件（用例追加于既有 `test_document_delete_v2_shadow.py`）⇒ 分片顺序不变，**无需重算** |

## 2. 改动（3 个生产文件 + 2 个测试文件）

| 文件 | 改动 |
|---|---|
| `backend/app/api/v1/documents.py` | `deleteDocument`：`Depends(getCurrentUser)` → `Depends(requireAdmin)`；`actor=admin` |
| `backend/app/services/document_service.py` | 新增 `_requireAdminActor`（拒绝 `actor=None` / 非 admin，副作用前）；`deleteDocument` 改调 `getDocument(session, id, user=actor)` 使密级闸生效 |
| `backend/app/services/messages_zh.py` | 新增 `MSG_DOCUMENT_DELETE_FORBIDDEN` |
| `backend/app/tests/integration/test_document_delete_v2_shadow.py` | 追加 B6 授权段（7 个新用例项：3 身份参数化 + 撤权后 + 服务层无身份 + 密级闸 + admin 正例） |
| `backend/app/tests/unit/test_document_service.py` | `MockCurrentUser` 补 `roles=("admin",)` / `dbUserId=1`（不加/改断言） |

## 3. 授权口径与待裁定（不编造结论）

- **已落地**：删除仅 admin（依据：V37 §1 行 5 / §2 HIGH 建议 admin-only + 密级校验；
  同 router 处理任务/版本发布/图谱重建已 `requireAdmin`）；密级闸复用既有
  `buildClearanceFilter`（无 DB 身份 stub admin fail-closed 仅 L0/L1）。
- **待裁定（登记，不代签）**：
  - **D-B6-01** 双人复核（V37 建议，未批准、无既有机制）——待业务/安全 + 发布负责人签署；
  - **D-B6-02** 是否允许文档 `owner` 部门成员（本人）删除本部门文档——当前拒绝，待产品/业务裁定；
  - **D-B6-03** 跨组织授权语义——`document_catalog` 无 `organization_id`（V37 R-A01-01），当前由 admin-only 统一拒绝；
  - **D-B6-04** 相邻写面 `POST/PUT /api/v1/documents` 仍为任意登录用户且未过密级闸（未在 B6 范围，交主控另派）。

## 4. B6 状态变化（不改已合并 V1.4 归档）

- 原状态（`Harness/changes/2026-12-21-v14-batch47-handover/blockers.md` §B6；
  `origin/feat/v15-int07:…/prod-pending.csv` 第 6 行）：**代码事实已确认、修复方案未批准、只登记未改**。
- 本包后状态：**隔离环境已修复并验证**（RED→GREEN + 负例对账）；
  **生产仍为旧代码 ⇒ 生产缺口状态保持“待发布修复”**（未连生产，不写 0/不代签）。
- 已按要求**不修改** V1.4 归档 `blockers.md` 与 PR #284 的 INT-07 文件；由主控/INT-07 汇总结论时引用本归档。

## 5. 提交（本地，未 push / 未开 PR / 未合并）

1. 代码与测试提交：`fix(documents): B6 文档删除授权收紧为 admin-only + 密级闸 + 服务层兜底`
   （见本分支 `git log`）
2. 归档提交：`docs(v15-b6): 归档 B6 文档删除授权修复与 C09 负例证据`（本文件所在提交）

## 6. 真实阻塞与复跑条件

| 阻塞 | 责任人 | 复跑 / 解除条件 |
|---|---|---|
| 生产仍为旧代码（B6 HIGH 未消除） | 发布负责人（合入/发版审批） | 本分支合入 main 并发布后，在预发/生产按只读口径以非 admin 对低密级测试文档 DELETE 验证 403（需可丢弃文档 + 受控窗口）；**禁止试删生产正式文档** |
| D-B6-01 双人复核 | 业务/安全责任人 + 发布负责人 | 给出签署/裁决；若采纳需另立包实现（复用四眼机制） |
| D-B6-02 / D-B6-03 | 产品/业务 + D02/D03 | 明确谁可删/组织归属模型后另立包 |
| 真实 Milvus 端到端删除 | （既有向量套件覆盖） | 本包拒绝路径用替身计数验证；若需真实 Milvus 删除验收，按 B 线独立环境预约 |
