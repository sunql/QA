# B6 文档删除授权缺口 · V1.5.1 INT-07.Δ —— 设计（design）

## 1. 问题与根因

- **现象**：`DELETE /api/v1/documents/{id}` 仅要求登录（`getCurrentUser`），且
  `DocumentService.deleteDocument` 读取文档时调用 `getDocument(session, id)` **不传 user**
  ⇒ 密级闸完全不生效。任意登录用户（含 L1 默认密级用户、其他部门、跨组织用户）可删除任意
  密级（L3 等）文档，并连带清掉 Milvus v1/v2 向量、Neo4j 图节点、解析产物与全部元数据。
- **根因两层**：① 路由层缺 admin 守卫；② 服务层删除未复用 `getDocument(..., user=...)`
  的密级闸，且服务层本身无授权兜底（直调 service 也可绕过）。
- **不可逆性**：删除是「先清影子侧 → 清指针 → 删子表 → 删 catalog」链（`document_service.py`
  §deleteDocument），V37 判定 HIGH 并建议 admin-only + 密级校验 + 双人复核。

## 2. 最小修复（沿用既有权限模型，不新建体系）

| 层 | 改动 | 依据 |
|---|---|---|
| 路由 | `documents.py::deleteDocument`：`Depends(getCurrentUser)` → `Depends(requireAdmin)`，`actor=admin` | 仓内既有 admin 守卫（同 `document_jobs.py` / `document_versions.py` / `graph/rebuild`） |
| 服务层兜底 | `document_service.py` 新增 `_requireAdminActor(actor)`：`actor is None` 或 `roles` 不含 `admin` ⇒ `PermissionDeniedError(MSG_DOCUMENT_DELETE_FORBIDDEN)`；在**任何副作用之前**执行 | 照 `model_config_service._requireAdminActor` 纵深防御模式；覆盖「后台入口 / 无身份服务调用」 |
| 密级闸 | `deleteDocument` 改为 `getDocument(session, id, user=actor)` | 复用既有 `buildClearanceFilter`；修复「不传 user ⇒ 密级闸不生效」；fail-closed（无 DB 身份的 stub admin 仅 L0/L1） |
| 错误文案 | `messages_zh.MSG_DOCUMENT_DELETE_FORBIDDEN` | 与既有中文错误文案同型 |

**判定顺序**：HTTP 层 `requireAdmin`（依赖 `getCurrentUser`）→ 403；直达服务层 →
`_requireAdminActor` → `PermissionDeniedError`（403）；再 `getDocument(..., user=actor)` 过密级闸；
全部通过后才执行影子侧清理与 DB 删除。⇒ 拒绝时**原件、向量/图索引、元数据与审计均零变化**。

## 3. 授权口径依据与待裁定项（不编造结论）

### 3.1 已落地的口径（有既有依据）

- **仅 admin 可删任何密级文档**：
  - 依据 1：`V37决策单.md` §1 表行 5 / §2 将文档删除标为 **HIGH**，建议
    「admin-only + 密级校验 + 双人复核」「高风险存量先补授权再谈双人」。
  - 依据 2：同 router/同资源域的不可逆写操作（处理任务 `document_jobs.py`、版本发布
    `document_versions.py`、图谱重建 `documents.py:481`）均已是 `requireAdmin`。
  - 依据 3：删除会不可逆清理 Milvus/Neo4j/解析产物，非普通读/写可逆操作。
- **密级闸保留**：`getDocument(..., user=actor)` 复用既有 `buildClearanceFilter`；
  本仓 admin 在 DB 身份路径映射全密级（`CLEARANCE_ALL`），无 DB 身份 stub 仅 L0/L1
  （fail-closed，安全保守）。

### 3.2 未实现 / 待裁定项（登记，不代签）

| 编号 | 事项 | 当前处置 | 需要谁裁决 |
|---|---|---|---|
| **D-B6-01** | V37 建议的「高风险双人复核」 | **未实现**（仓内无通用双人复核引擎；V37 本身标注「未批准不实现」） | 业务/安全责任人（V37 签署）＋发布负责人 |
| **D-B6-02** | 是否允许文档 `owner` 部门成员（「本人」）删除本部门文档 | **当前拒绝**（admin-only）。现有模型仅有自由文本 `owner` 部门 + `security_level`，无创建人用户 id；若放开需明确「owner 部门 ∩ 密级 ≤ 用户密级」并补策略与审计 | 产品/业务负责人 |
| **D-B6-03** | 跨组织授权的语义 | `document_catalog` 无 `organization_id`（V37 R-A01-01）；当前「跨组织」由 admin-only 门禁统一拒绝，**未实现**组织级委派模型 | 业务 + D02/D03（schema/组织归属） |
| **D-B6-04** | 相邻写面（`POST/PUT /api/v1/documents`）仍为任意登录用户且未过密级闸 | **本包未改**（B6 范围仅为删除；不改其它路由契约） | 主控分派后续包裁决 |

## 4. 改动文件

| 文件 | 改动 |
|---|---|
| `backend/app/api/v1/documents.py` | `deleteDocument` 依赖改 `requireAdmin` + docstring 说明 + `actor=admin` |
| `backend/app/services/document_service.py` | 新增 `_requireAdminActor`（`_ADMIN_ROLE` 同口径）、`PermissionDeniedError` 导入；`deleteDocument` 先鉴权再 `getDocument(..., user=actor)` |
| `backend/app/services/messages_zh.py` | 新增 `MSG_DOCUMENT_DELETE_FORBIDDEN` |
| `backend/app/tests/integration/test_document_delete_v2_shadow.py` | 追加 B6 授权段：7 个新用例项（含参数化 3 身份）、状态不变对账、正例 admin L3 删除 |
| `backend/app/tests/unit/test_document_service.py` | `MockCurrentUser` 补 `roles=("admin",)` / `dbUserId=1`（新密级闸契约所需），断言不变 |

**无迁移、无新开关、无配置默认值变化、无其它线契约改动。**

## 5. 失败语义

- 非 admin / 无身份：403（HTTP）或 `PermissionDeniedError`（服务层），**不写任何审计 DELETE 行**、**不触达 Milvus/Neo4j/对象存储/DB 删除**。
- 密级不足（无 DB 身份 stub admin 对 L2/L3）：403；拒绝后状态不变。
- 不存在的文档：admin 鉴权通过后由 `getDocument` 抛 `NotFoundError`（404）；非 admin 恒 403（不泄露存在性）。
