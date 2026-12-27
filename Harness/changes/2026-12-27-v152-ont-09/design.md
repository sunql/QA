# V1.5.2 C3 · ONT-09 导入确认到草稿发布 · 设计（design / 交接字段）

## 0. 一句话

把 `POST /api/v1/ontology/import/apply` 从固定 409 `ONT09_DRAFT_WRITE_PENDING_INT02`
换成**接入 INT-02 统一草稿服务**：预览固定 `inputDigest` / `previewDigest` /
`baseReleaseId`（基线号）；确认时重新鉴权、复算摘要/基线/修订并调
`preflight`；同批次确定性 `draftKey` 幂等；**只生成草稿**（审批发布前生效版不变）；
不支持 / 上游异常显式拒绝并审计；本体页补「导入模板」弹窗（模板下载 / 导出 / 上传 /
逐行错误定位 / 确认）。

## 1. 协议版本与接口

- 协议版本：`v152-int02/1.0`（与 C1 统一预检同源，预览响应 `protocolVersion` 字段给出）。
- 新增 / 变更接口（均继承 router 级 `Depends(getCurrentUser)`；`apply*` 额外 `requireAdmin`）：

| 方法 | 路径 | 鉴权 | 契约 |
|---|---|---|---|
| POST | `/api/v1/ontology/import/apply` | admin | JSON：`{template, inputDigest, previewDigest, baseReleaseId, draftKey?}` → 201 新建 / 200 幂等或 NO_CHANGES |
| POST | `/api/v1/ontology/import/apply-xlsx` | admin | multipart：`file` + form `inputDigest, previewDigest, baseReleaseId?, draftKey?`（同 JSON 路径） |
| POST | `/api/v1/ontology/import/preview` | 登录 | **新增响应字段**：`protocolVersion, baseReleaseId, inputDigest, previewDigest`；`apply` 反映草稿层可用性（`ENABLE_KNOWLEDGE_DRAFT`） |
| POST | `/api/v1/ontology/import/preview-xlsx` | 登录 | 同上（JSON/Excel 规范模型一致 ⇒ `inputDigest` 相同） |

预览响应关键字段（`TemplatePreviewResult`）：

- `protocolVersion: "v152-int02/1.0"`
- `baseReleaseId: int | null`（当前 ACTIVE `semantic_release.id`；无 ACTIVE ⇒ null）
- `inputDigest: hex64`（规范化模板模型 SHA-256；无效模板为 null）
- `previewDigest: hex64`（绑定 `baseReleaseId + inputDigest + summary/changes/resolvedOrder/deletion/hasErrors/errorCount` 的 SHA-256）
- `apply: {available, target:"draft", blocker, message}`：开关打开 ⇒ available=true、blocker=null；关闭 ⇒ blocker=`ENABLE_KNOWLEDGE_DRAFT`
- `dryRun: true`、`writesPerformed: 0`（预览零写入保持）

确认响应（`OntologyImportApplyResult`，camelCase）：

```json
{
  "protocolVersion": "v152-int02/1.0",
  "draftKey": "ont09-<previewDigest前24位>",
  "status": "DRAFT | APPROVED | PUBLISHED | REVOKED | REJECTED | NO_CHANGES",
  "created": true,
  "idempotent": false,
  "baseReleaseId": 1,
  "inputDigest": "<hex64>",
  "previewDigest": "<hex64>",
  "itemCount": 1,
  "itemsByKind": {"CLASS": 1},
  "summary": {"classes": {"added": 1, "modified": 0, "conflict": 0, "unchanged": 0, "total": 1}, "...": "..."},
  "releaseId": null,
  "message": "草稿已创建（生效版在审批发布前不变）"
}
```

## 2. 确认链（T03 增量接入）

```
POST /ontology/import/apply (admin)
  ├─ ENABLE_KNOWLEDGE_DRAFT=false ⇒ 409 ONT09_DRAFT_DISABLED（零写入；预览仍可用）
  ├─ 解析模板（JSON / Excel 共用校验器）→ errors ⇒ 422 ONT09_TEMPLATE_INVALID（审计 REJECT）
  ├─ 复算预览/差异（只读 SELECT）→ 摘要 / 基线 / 冲突复验
  ├─ 已有同批次（幂等）⇒ 200 created=false（含发布后重放 PUBLISHED，不重复发布）
  ├─ inputDigest / baseReleaseId / previewDigest 不符 ⇒ 409 ONT09_PREVIEW_STALE / DRAFT_BASELINE_DRIFTED（审计 REJECT）
  ├─ conflicts ⇒ 409 ONT09_CONFLICT_PRESENT（审计 REJECT）
  ├─ buildDraftPlan：不支持项 ⇒ 409 ONT09_DRAFT_NOT_SUPPORTED（审计 REJECT）
  ├─ 无差异 ⇒ 200 status=NO_CHANGES（不建空草稿）
  ├─ preflightItems（C1 统一预检）→ !ok ⇒ 409 ONT09_PREFLIGHT_FAILED（审计 REJECT）
  ├─ draftKey 解析：确定性键 / 显式键校验 / 已撤销→后缀 -rN
  └─ draftChangeService.openDraft（唯一写入口；只写 knowledge_draft_change）
       ├─ 上游异常 ⇒ rollback + 审计 REJECT + 409 ONT09_DRAFT_UPSTREAM_FAILED（零草稿行）
       └─ 成功 ⇒ 201 + 审计 CREATE（draftKey / 摘要 / 项数）
```

### 2.1 差异 → 草稿项映射（`ontology_template_import_plan.py`）

| 模板差异 | 草稿 kind / operation | 载荷（camelCase，与 C1 契约同形） |
|---|---|---|
| 类 added | `CLASS / CREATE` | `className` + `classAlias/description/sourceTable/objectType/parentClassName`（非 null） |
| 类 modified | `CLASS / UPDATE`（targetId=生效类 id） | 差异字段映射（`classAlias/description/sourceTable/objectType/parentClassName`） |
| 属性 added | `PROPERTY / CREATE` | `className, propertyName, propertyAlias, description, dataType, isPrimaryKey, isForeignKey, refClassName, sourceColumn, unit, businessAliases, allowedValues, isNotNull, minValue, maxValue, regexPattern` |
| 属性 modified | `PROPERTY / UPDATE`（targetId=生效属性 id） | 差异字段映射（不含身份键） |
| 关系 added | `SEMANTIC_RELATION / CREATE` | `sourceClassName, targetClassName, relationType, description?` |
| 关系 modified | `SEMANTIC_RELATION / UPDATE`（targetId=生效关系 id） | `{"description": 新值}` |
| join added/modified | — | **不支持**：`ONT09_JOIN_NOT_DRAFTABLE` |
| 类责任字段（新增/修改） | — | **不支持**：`ONT09_FIELD_NOT_DRAFTABLE`（INT-02 CLASS 载荷白名单不含 `responsible*`） |
| 同批新类属性/关系端点 | — | 由 C1 统一预检拒 `UNKNOWN_CLASS`（`ONT09_PREFLIGHT_FAILED`） |

**缺行策略不变**：不生成 `DELETE` 项；`deletion.policy="none"`、`wouldDelete=0`。

### 2.2 摘要 / 基线 / 修订重验

- `inputDigest`：JSON 与 Excel 解析出的规范 `OntologyTemplate` 同摘要（模板正文被改即拒）。
- `previewDigest`：含 `baseReleaseId`、输入摘要、差异与问题 ⇒ 预览后发生并发编辑/基线变化即变。
- 打开草稿时 C1 仍记每项 `base_digest` / `base_release_id`；发布时 C1 再复核 `DRAFT_BASE_STALE` / `DRAFT_BASELINE_DRIFTED`（双保险）。
- 提交时权限：路由 `requireAdmin`（非 admin 403；撤权后无法提交）。

### 2.3 批次幂等（C04 / C06 / C08）

- 确定性批次键：`ont09-{previewDigest[:24]}`（显式 `draftKey` 优先）。
- 重复提交（同输入摘要 + 同 `previewDigest` 派生键，且既有草稿项签名一致）：
  - 未撤销 / 未驳回 ⇒ 200 `created=false, idempotent=true`，**不重复建行**；
  - 已发布 ⇒ 返回 `status=PUBLISHED` + `releaseId`（发布后重放可判定「已提交」，不重复发布）；
  - 已撤销/已驳回 ⇒ 分配 `-r2`…（保留旧批次行与审计，新建批次）。
- 显式 `draftKey` 冲突（内容不同/已撤销/已驳回）⇒ 409 `ONT09_DRAFT_KEY_CONFLICT`。

### 2.4 审计（拒绝原因可审计）

- `audit_log`：`entity_type="ONTOLOGY_IMPORT"`、`entity_id=NULL`、`action="REJECT" | "CREATE"`、
  `after_json` 记录 `{code, draftKey?, expected/actual?, issues/conflicts/unsupported?}`；
  审计失败只记日志不掩盖主流程结论。
- 批次草稿行保留（不删除历史）；批次撤销由 C1 `revokeDraft` 置 `REVOKED` 并写
  `reviewed_by`（保留行/审计）。

## 3. 拒绝码表（交接）

| HTTP | `details.code` | 触发 | 写入 |
|---|---|---|---|
| 403 | `PERMISSION_DENIED` | 非 admin 调 `apply*`（含预览后撤权；`requireAdmin`） | 无 |
| 422 | `ONT09_TEMPLATE_INVALID` | 模板校验出错（未知版本/缺必填/重复编码/环等） | 审计 REJECT |
| 409 | `ONT09_PREVIEW_STALE` | 模板内容被改（field=`inputDigest`）或预览后并发编辑（field=`previewDigest`） | 审计 REJECT |
| 409 | `DRAFT_BASELINE_DRIFTED` | `baseReleaseId` 与当前 ACTIVE 发布不一致 | 审计 REJECT |
| 409 | `ONT09_CONFLICT_PRESENT` | 预览存在 `conflict`（墓碑占名等） | 审计 REJECT |
| 409 | `ONT09_DRAFT_NOT_SUPPORTED` | JOIN 变更 / 不支持字段（`unsupported[]`） | 审计 REJECT |
| 409 | `ONT09_PREFLIGHT_FAILED` | C1 统一预检未通过（issues 原样带回；协议 `v152-int02/1.0`） | 审计 REJECT |
| 409 | `ONT09_DRAFT_DISABLED` | `ENABLE_KNOWLEDGE_DRAFT` 关闭（依赖不可用） | 零写入（不写审计） |
| 409 | `ONT09_DRAFT_KEY_CONFLICT` | 显式 draftKey 已被不同批次/已撤销占用 | 审计 REJECT |
| 409 | `ONT09_DRAFT_UPSTREAM_FAILED` | 上游草稿服务异常（如 C1-1 PROPERTY CREATE） | rollback + 审计 REJECT + 零草稿行 |
| 200 | —（`status=NO_CHANGES`） | 模板与现行生效版无差异 | 无 |

## 4. 前端界面（本体页导入入口）

- 入口：`/ontology` 头部按钮「导入模板」（菜单「本体治理 → 本体管理」既有）；
  `OntologyPage.tsx` 挂载 `OntologyImportModal`（`components/ontology/OntologyImportModal.tsx`）。
- 弹窗能力：
  - 模板目录（`GET /ontology/templates`）下载 JSON / Excel；导出当前本体 JSON / Excel；
  - 上传 `.json` / `.xlsx` → 只读预检（协议版本 / 基线号 / 摘要、差异统计、问题明细含
    sheet/row/column/path/field/fixHint、差异明细含 before→after、缺行不删策略）；
  - 确认生成草稿：按钮仅 admin 且 `apply.available` 且无 errors/conflicts 时可点；
    展示草稿回执（批次号/状态/项数/发布号/幂等说明）；后端拒绝原因就地展示；
  - 窄屏 `width={980}` + `maxWidth: 96vw`；键盘 Esc 关闭；直接链接 `/ontology` 可达；刷新后弹窗关闭。
- 文案：`zh-CN.ts` / `en-US.ts` 双语（`forms.ontology.import.*`）。
- 请求封装：`components/ontology/ontologyImportApi.ts`（**不新增 `api/*.ts` 导出函数**）；
  xlsx 上传走 `axios.postForm`（保留 multipart boundary），失败 `normalizeError` 归一化文案。
- 分页：弹窗内小表 `pagination={false}`（分页规范豁免的「弹窗内小表」语义，不写硬编码分页对象）。

## 5. 边界与已知限制

1. **不写生效表**：成功只生成 `knowledge_draft_change` 行；生效表不变。审批/发布走 C1
   `/knowledge-drafts/{draftKey}/approve`、`/publish`（admin）。
2. **上游 C1-1 / C1-2 / C1-3** 见 `baseline.md §4`；本包只交复现与消费端契约测试，
   不改 C1 草稿服务 / 迁移 / 接口契约。
3. **同批新类**：属性/语义关系端点必须是当前活类（C1 契约）；需要先发布类草稿。
4. **前端真实浏览器走查**：本环境未提供可登录隔离部署与浏览器；组件测试覆盖入口/上传/
   预览/确认/错误/关闭/Esc，真实浏览器证据保留 `待验`（复跑见 `verification.md`）。
5. **生产**：开关默认关闭；本包不放行生产、未连生产、未代签 G1–G5。

## 6. 交接字段（T07 下游）

- 交付文件：`import-batch.json`（批次成功/拒绝样例 + 消费者映射）、`roundtrip.csv`
  （同一样本版本 `v152-ont09-sample/v1` 的往返逐项结果）。
- 接收方：C1（上游缺陷 C1-1/C1-2/C1-3 复现）、C2（ONT-07 画布可复用同一 `preflight`/`revoke`
  契约与摘要/批次键口径）、业务建模人员（模板下载 → 上传 → 预览 → 确认 → 批次撤销流程）。
- 关键口径：
  - 一次导入 = 一个 `draftKey`；按批次撤销只用该键；
  - 确认前必须携带同一次预览的 `inputDigest` / `previewDigest` / `baseReleaseId`；
  - 生效版仅在 C1 `approve` + `publish` 后变化；
  - 业务样本：`V152PurchaseOrder → V152Supplier`（`SUPPLIES`，说明「采购订单由供应商供应」），
    与 C1 `draft-contract.json.samples[create]` 同一业务样本与版本。

## 7. R4 · 同批端点与关系恢复（第二批 APP-02 增补，C3 唯一主责）

### 7.1 同批稳定键解析与校验（`draft_batch_context.py`）

共享草稿服务（`openDraft` / `POST /knowledge-drafts/preflight` / 发布重解析）在同一次
草稿批次内解析**批内稳定键**：

- `CLASS/CREATE` 的 `className` 进入批内类集合；同批的 `PROPERTY/CREATE`
  所属类、`CLASS` 父类、`PROPERTY` 引用类、`SEMANTIC_RELATION` 端点均可解析为
  **同批新建类**（不再要求已发布到治理表）；
- 写入前先校验四类问题，失败零写入（无草稿行 / 无类 / 无关系）：
  - **重复**：同批同类名 / 同批同（类, 属性）键重复 ⇒ 409 `DUPLICATE_CODE`；
  - **缺失**：引用既非活类也不在本批 ⇒ 422 `UNKNOWN_CLASS` / `MISSING_REFERENCE`；
  - **跨域**：引用命中属性域键，或类编码/端点只存在于**另一未发布草稿**
    （跨批次/跨域；类创建同名占用也拒）⇒ 409 `CROSS_DOMAIN_REFERENCE`
    （`details.otherDraftKey` 可选）；
  - **歧义**：同名多条活类 ⇒ 409 `AMBIGUOUS_KEY`；
- 解析顺序：歧义 → 活类 → 同批新建 → 跨域/缺失。

### 7.2 按依赖原子写入与治理投影（`draft_governance_projection.py`）

- 发布后投影阶段（`SEMANTIC_RELATION` 执行器）按依赖写入：**先类**（父先子后）、
  **后语义关系**，在同一事务内完成；任何一步失败整体 rollback（`FAILED` 可重放）。
- `CLASS` 草稿项落到 `ontology_class`（`CREATE` upsert / `UPDATE` 更新 / `DELETE` 软删）；
  关系按三元组 upsert / 删除不存在 no-op（幂等）。
- 可逆差异记入既有审计表（**无迁移 / 无新表**）：`audit_log.entity_type =
  "RELEASE_GOVERNANCE_DIFF"`、`entity_id = semantic_release.id`、`action = CREATE`、
  `after_json = {releaseId, classDiff, relationDiff, relationsAfter}`（仅在有差异时写）。
- **单次发布**：两个新类 + 一条引用它们的关系在**同一次发布**内完成（不拆两次发布；
  若环境仅能分两次发布，按任务书标未完成——本包已达成单次）。

### 7.3 发布后恢复前版（回滚 `semantic_release_service.rollback` + `draft_governance_recovery.py`）

1. **恢复前校验当前版本**：读取新于目标版本的可逆差异；若当前 ACTIVE 不是目标版本的
   直接后继（`currentActive.baseReleaseId != sourceReleaseId`）⇒ 409
   `ROLLBACK_BLOCKED_BY_NEWER_RELEASE`（禁止覆盖他批后续变更）。
2. **校验当前权威关系**：当前 `ontology_relation` 快照必须等于最新版本的
   `relationsAfter`，否则 409 `RELATION_RECOVERY_CONFLICT`（外部直写/其他写入不被覆盖）。
3. **倒序求逆**（关系 + 类）：逐版本反向校验当前状态与 `after` 一致后还原 `before`；
   生成「当前 → 目标历史版本」的恢复计划；任何不一致均 409，零写入。
4. **同事务恢复 + 记账**：回滚副本激活（`base_release_id` 指向被归档的 ACTIVE，供
   后续回滚链校验）后，同一事务内恢复 `ontology_relation`（删新增 / 复原删改）、
   `ontology_class`（软删新增 / 复原更新），并：
   - 为回滚副本写 `RELEASE_GOVERNANCE_DIFF`（内含恢复差异与 `relationsAfter`）；
   - 为回滚副本写 4 个投影目标行：`DOCUMENT_RELATION`/`SEMANTIC_RELATION` = `OK`
     （含 `sourceDigest` / `objectKeys`），`GRAPH`/`VECTOR` = `PENDING`；
   - 提交后 `semanticRegistry.invalidate()`（缓存失效，`GET /active` 读到回滚副本）。
5. **重放两次不重复**：`POST /knowledge-drafts/releases/{id}/projections/replay`
   `targets=["SEMANTIC_RELATION"]` 对回滚副本走可逆差异（`applyRelationDiff`；
   DELETE 对已软删类仍可定位，absent ⇒ no-op）⇒ 状态 `OK`、`attempts` 递增、
   关系行不重复、`(release,target)` 仍唯一一行。
6. **有效期**：本包不重定有效期口径（消费 R3 / `relation_validity.py` 左闭右开）；
   恢复前后比对 `document_entity_relation` 窗口与 `resolveEffectiveRelations(validityAt)`
   结果保持一致（证据见 `batch-recovery.json`）。

### 7.4 R4 拒绝码

| HTTP | `details.code` | 触发 |
|---|---|---|
| 409 | `DUPLICATE_CODE` | 同批类/属性键重复；关系三元组重复（既有或同批） |
| 422 | `UNKNOWN_CLASS` / `MISSING_REFERENCE` | 端点/父类/引用类/所属类缺失 |
| 409 | `CROSS_DOMAIN_REFERENCE` | 引用属性域键 / 另一未发布草稿独占的类编码 |
| 409 | `AMBIGUOUS_KEY` | 同一类名存在多条活类 |
| 409 | `ROLLBACK_BLOCKED_BY_NEWER_RELEASE` | 回滚目标不是当前 ACTIVE 的直接前驱（会覆盖他批） |
| 409 | `RELATION_RECOVERY_CONFLICT` | 当前权威关系/类与版本记录不一致（外部修改）/ 恢复快照不匹配 |

### 7.5 交接与交付（R4）

- `batch-recovery.json`（测试真实生成）包含：
  - `sameBatchEndpointSample` / `importSameBatchSample` → **交 C4**（同批新类端点解析样本：
    两类一边、单次发布、draftKey / releaseId / 权威关系）；
  - `recovery.before/after/replay` → **交 C2**（恢复前/后差异：live 类、权威关系、
    墓碑、投影、缓存、有效期）；
  - `draftRevoke`（草稿撤销留证，与发布后恢复分开）；
  - `guards` / `guardNewerRelease` / `guardExternalWrite`（拒绝覆盖证据）。
- 有效期消费 R3（C2），导入器不重定口径。
