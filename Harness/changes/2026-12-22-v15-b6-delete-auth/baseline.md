# B6 文档删除授权缺口 · V1.5.1 INT-07.Δ —— 基线复用表（baseline）

- **包号**：B6（V1.5.1 D 线首批唯一最高优先项 · INT-07.Δ 首个差异验证 · C09）
- **工作区**：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v15-d`
- **分支**：`fix/v15-b6-delete-auth`
- **基线 SHA**：`c3acbdc1`（= `origin/main`；PR #284 的 INT-07 改动尚未合入 main，不在本分支）
- **归档**：`Harness/changes/2026-12-22-v15-b6-delete-auth/`
- **迁移 head**：`0225`（本分支实测版本目录尾部 `0225_relation_validity_window.py`）；本包**零迁移**
- **测试库**：`qa_metadata_test_v151d`（`localhost:5434`，专用可丢弃库）
- **测试外部依赖**：Neo4j `bolt://localhost:7688`（**绝不使用 7687**）；Milvus `http://127.0.0.1:19531` 且 `MILVUS_TEST_DB_NAME=qa_v151d`；MinIO 本机测试容器 `qa-objects`（`localhost:9000`，凭据运行时从容器环境读取，不落归档）
- **纪律**：pytest 串行（`python3 /tmp/qa_pytest_lock.py …`）；真实 PostgreSQL + 完整 API 链路；**不触碰生产**；**不代签 G1～G5**；未跑/依赖不齐单列。

---

## 1. 输入与规则（开工前已读）

| 输入 | 位置 / 要点 |
|---|---|
| V1.5.1 总控 | `docs/1220/QA_Harness_V1.5.1/00_总控与派单顺序.md`：§1 D 线首批「优先处理 B6」；§2 表 D INT-07「B6 仍为高风险」；§2.1「B6 由 D 线处置，禁止在生产试删」 |
| INT-07 任务书 | `docs/1220/QA_Harness_V1.5.1/D_平台与运营/INT-07_跨模块权限、证据与G1联验.md`：§3 Δ（追踪 DELETE→deleteDocument 的身份传递，服务层核验操作权限/组织/密级；C09 隔离夹具：有权/他人无权/跨组织/撤权/无身份服务调用；拒绝时原件、元数据、图和向量索引不变） |
| B6 背景 | `Harness/changes/2026-12-21-v14-batch47-handover/blockers.md` §B6（第 49 行，唯一 HIGH） |
| V37 决策单 | `Harness/changes/2026-12-17-v14-c02/deliverables/V37决策单.md` §1 表行 5 + §2：删除为不可逆影子侧链，建议 **admin-only + 密级校验 + 高风险双人复核**（未批准项不作结论） |
| INT-07 取证 | `origin/feat/v15-int07:Harness/changes/2026-12-22-v15-int07/prod-pending.csv` 第 6 行（源码级）：`DELETE /api/v1/documents/{id}` 仅挂 `getCurrentUser`，`deleteDocument` 调 `getDocument` 不传 user ⇒ 密级闸不生效 |

## 2. 修复前源码事实（基线实测）

| 面 | 修复前事实 | 位置（基线 `c3acbdc1`） |
|---|---|---|
| 路由依赖 | `DELETE /api/v1/documents/{documentId:int}` 仅 `Depends(getCurrentUser)`（任意登录用户） | `backend/app/api/v1/documents.py:765-772` |
| 密级闸 | `DocumentService.deleteDocument` 调 `self.getDocument(session, id)`（**不传 user**）⇒ 不执行 `buildClearanceFilter` | `backend/app/services/document_service.py:535-552`（调用点 `:552`） |
| 服务层授权 | 无任何 admin/owner/组织校验，仅把 `actor` 用于审计字段 | `backend/app/services/document_service.py:535-620+` |
| 文档模型 | `document_catalog` 无 `organization_id`；`owner` 为自由文本部门（≤100 字符）；`security_level ∈ {L1,L2,L3}`；无「文档创建人用户 id」列 | `backend/app/domain/models.py:2361-2407`；V37 R-A01-01 |
| 既有密级模型 | `buildClearanceFilter`：`dbUserId=None` ⇒ 仅 L0/L1；DB admin / compliance_officer / l3_acl ⇒ 全密级；restricted ⇒ L2；默认 L1 | `backend/app/services/document_clearance.py:49-90` |
| 同 router 其它写路由 | 处理任务/发布版本/图谱重建/回滚等为 **admin-only**（`requireAdmin`）；向量化为密级闸 + owner 部门或 admin；`PUT /{id}`/`POST ""` 目前仍为任意登录用户（**相邻观察，不在 B6 改动范围**） | `documents.py:481,688,723,740,765,1000`；`document_jobs.py:295,338`；`document_versions.py:307,645`；`document_vectorize_service.py:66-80` |
| 唯一 HTTP 删除入口 | 全仓仅 `DELETE /api/v1/documents/{id}` 删除文档目录（`relations/{id}` 是关联删除，不同对象）；服务层直调方：eval/duel 清理脚本（均显式 `roles=("admin",)`） | `grep -rn "deleteDocument\|@router.delete" backend/app` |

## 3. 复用表（既有测试/资产，不重写）

| 资产 | 用途 | 本包动作 |
|---|---|---|
| `backend/app/tests/integration/test_document_delete_v2_shadow.py` | deleteDocument 侧效应链（v2 影子、恶意 id） | **扩展**（追加 B6 授权段；不新增 integration 文件 ⇒ 零分片轮转） |
| `backend/app/tests/integration/test_document_catalog_api.py` | 目录 CRUD + 删除级联 + `_FakeSourceStorage` | **复用**其 `_FakeSourceStorage`；不修改断言 |
| `backend/app/tests/integration/test_document_audit.py` | DELETE 审计契约（before 有 / after=None） | 回归复跑 |
| `backend/app/tests/unit/test_document_service.py` | 文档服务单测（含 delete Milvus 语义） | 仅补 actor mock 的 `roles/dbUserId`（新授权契约所需），断言不变 |
| `_createUserWithRole`（`test_model_config_rbac.py`）/ `_mintTokenFromId`（`test_documents_clearance.py`） | 真实 DB 用户/角色/会话造数模式 | 在 B6 测试内按同型自建小 helper（含组织关联），不改既有 helper |

## 4. CI 基线卫生

- 本包**未新增** integration 测试文件（用例追加到既有 `test_document_delete_v2_shadow.py`）⇒ 按「排序后下标 mod 4」的分片顺序**不变**，**无需重算** `baseline.csv`；本包**不改** `baseline.csv`。
- 既有 `test_document_service.py` 只增加 mock 字段（`roles` / `dbUserId`），不改变用例数。
