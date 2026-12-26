# V1.5.2 C3 · ONT-09 导入确认到草稿发布 · 任务与验收映射（tasks）

- 分支 / 基线：`feat/v152-c3` / `a625768c`
- 执行顺序：`ONT-09.T01 → Δ → T02～T08`
- 口径：复用旧证据；缺能力补最小实现；上游缺陷只交复现与消费端契约测试；不新增迁移。

## 1. T01–T08 逐项对照

| 步骤 | 要求 | 本包处置 | 结论 |
|---|---|---|---|
| **T01 差异表** | 记录实际 HEAD、开关、隔离环境、迁移头、依赖、角色；逐行标记 C01–C09 | `baseline.md`：HEAD `a625768c`（含 C1 合并）、迁移头 `0233`、独立库 `qa_metadata_test_v152_c3`、开关/角色/依赖、差异表 + 上游缺陷 C1-1/2/3 | ✅ 完成 |
| **Δ 模板确认和按批撤销** | 复用现有服务；核对本体页导入入口，缺失则补；预览摘要/基线号/批次号绑定草稿；提交前重新鉴权和校验；拒绝绕过草稿直写；保存实际请求与失败响应 | 入口缺失 ⇒ 补 `OntologyImportModal`（本体页头部「导入模板」）；预览响应新增 `baseReleaseId/inputDigest/previewDigest`；`apply*` 重验权限/摘要/基线/修订/预检后调 C1 `openDraft`；拒绝原因写 `audit_log`；`revoke` 走 C1 批次撤销；拒绝样例见 `import-batch.json` 与测试 | ✅ 完成 |
| **T02 定位断点并先交样例** | 前端核菜单、模板下载、上传、逐行错误定位与确认；复用解析/预检、固定摘要与基线、预览零写入；交协议版本与拒绝样例、当前可用范围 | 菜单既有「本体治理 → 本体管理」（`/ontology`）；弹窗完成模板目录下载、导出、上传、预览、逐行错误（file/sheet/row/column/path/field/fixHint）、确认；协议 `v152-int02/1.0`；可用范围/拒绝样例见 `import-batch.json`、`design.md §3` | ✅ 完成（真实浏览器走查待验） |
| **T03 增量接入** | 替换 `ONT09_DRAFT_WRITE_PENDING_INT02` 接 C1；按权限/摘要/修订号重验；批次幂等；禁止绕过审批写生效表；先写暴露差异断言再最小修复；上游缺陷只交复现和消费端契约测试 | 删除固定 409 路径；`ontology_import_service.py` 接入 `draftChangeService.openDraft`（唯一写入口，只写草稿）；零直写生效表；幂等键 + 后缀；`preflight` 先于 `openDraft`；上游 C1-1/2/3 复现测试 + skip 契约测试 | ✅ 完成（受 C1 上游缺口制约的条目单列） |
| **T04 异常与恢复** | 同一文件双提交、预览后撤权、并发编辑、中断重试；撤销本批并保留其他修订；空库走完整草稿发布再导出；保存执行前/拒绝/恢复记录 | 双提交幂等（新增 0 行）；撤权 403；并发编辑/基线漂移 409；中断重试零半成品且重放 PUBLISHED 不重复发布；撤销保留其他草稿；R4 起 CLASS 空库发布再导出通过（PROPERTY/JOIN 单列），关系样本全链路通过；R4 同批两类一边单次发布/回滚恢复/重放两次不重复 | ✅ 完成（C05 PROPERTY/JOIN 单列） |
| **T05 完整走查** | 模板下载、乱序上传、查看冲突、确认、刷新；预览后撤权、改修订、中断重试、撤销后核验他人草稿；页面菜单/直接链接/刷新/窄屏/键盘；保存后离开重进核对后端结果 | 后端走查由集成测试覆盖（预览→确认→审批→发布→导出→再预览；乱序父子旧证据；冲突/撤权/编辑/中断/撤销）；前端由组件测试覆盖入口/上传/预览/确认/错误/Esc/刷新重挂载/直接链接；**真实浏览器 + 隔离部署未就绪 ⇒ 待验** | ⚠️ 部分（真实浏览器走查待验） |
| **T06 执行场景回归** | 覆盖九行；先核对已有测试与当前输入再补未覆盖正反例；重点「重复无新增、撤权不留半成品、误删和敏感字段泄漏为零」；缺实例/身份/批准记录单列 | C01/C02 引用旧证据 + 补 apply 拒绝；C03/C04/C06/C07/C08/C09 补正反例；敏感字段泄漏/导出收窄引用旧证据；不降级验收标准 | ✅/⚠️ 见 §2 |
| **T07 跨包联验** | 向 C1、C2、业务建模人员交付 `import-batch.json`、`roundtrip.csv`；同一业务样本和版本；记录运行号/映射/回执；协作方未就绪先独立验证 | 交付 `import-batch.json`、`roundtrip.csv`（测试真实生成；业务样本 `V152PurchaseOrder → V152Supplier SUPPLIES` 与 C1 一致）；接收回执 **待回执**；独立验证完成 | ✅ 交付 / 回执待 |
| **T08 回退与移交** | 成功仅生成草稿、重复零重复、失败无半成品；空库导出再导入发布后结构等价；停用确认仍可预览；撤销指定批次保留他人修改；越权/泄露停路径；不可用依赖保留待验 | 成功仅确认阶段草稿（发布经审批）；重复幂等；失败零草稿 + 审计；停用（`ENABLE_KNOWLEDGE_DRAFT=false`）确认 409 零写入且预览可用；撤销保留其他草稿；R4 起 CLASS 空库重建导出通过（PROPERTY/JOIN 单列）；回滚恢复关系/类并校验他批后续变更；无迁移 | ✅ 完成（PROPERTY/JOIN 单列） |

## 2. 验收矩阵（§4 C01–C09）

| 编号 | 处置 | 结论 | 证据 |
|---|---|---|---|
| ONT-09.C01 | 复 | ✅ 通过（引用旧证据 + 补 apply 拒绝） | `test_v15_ont_09_template_preview.py::TestPreviewValidationErrors::*`（旧）；`test_v152_ont_09_import_apply.py::TestC03Revalidate::test_输入摘要被改与模板非法均拒绝`（422 `ONT09_TEMPLATE_INVALID` + issues 定位 + 零草稿 + 审计） |
| ONT-09.C02 | 复 | ✅ 通过（引用旧证据） | 旧 `unit/test_v15_ont_09_templates.py` 乱序/缺引用/循环继承；旧 `integration/...::test_duplicate_missing_ref_and_cycle_errors_located`；apply 复用同一校验（非法模板 422 零写入） |
| ONT-09.C03 | 改 | ✅ 通过 | `TestC03Revalidate::test_撤权_陈旧修订_基线漂移均拒绝且零草稿可审计`（403/409 `ONT09_PREVIEW_STALE`/409 `DRAFT_BASELINE_DRIFTED`，零草稿行 + `ONTOLOGY_IMPORT/REJECT` 审计） |
| ONT-09.C04 | 联 | ✅ 通过（草稿层幂等 + R4 CLASS 落治理表；PROPERTY/JOIN 单列） | `TestC04AndC09ApplyIdempotency::test_重复提交零重复_缺行不删_草稿发布只改快照`；`test_join与不支持字段显式拒绝不静默丢弃`；R4 `test_同批两类一边成功发布与重开`；`roundtrip.csv` |
| ONT-09.C05 | 联 | ⚠️ 部分通过（CLASS 路径通过；PROPERTY/JOIN 受 C1-3） | `TestC05DraftPublishAndExport::test_空库导出再导入发布后导出结构等价`（CLASS 发布落治理表 → 导出含）；旧证据 `test_export_json_and_xlsx_roundtrip_and_idempotent_repreview`（完整模板 admin CRUD 重建）仍通过 |
| ONT-09.C06 | 改 | ✅ 通过 | `TestC06Retry::test_中断后重试_同一批次不重复`（模拟中断 409 `ONT09_DRAFT_UPSTREAM_FAILED` 零行；重试 201；重放 200 `PUBLISHED` 幂等不重复发布） |
| ONT-09.C07 | 联 | ✅ 通过 | `test_v15_ont_09_template_preview.py::TestExportSanitizationAndPermissions::test_apply_requires_admin_and_draft_layer_disabled_is_zero_write`（403 / 409 `ONT09_DRAFT_DISABLED` 零写）；`TestC03...`（撤权 403）；`TestC07AndC08...::test_上游草稿服务属性新增异常转为显式拒绝且零草稿`（不把上游异常当成功）；导出收窄旧证据 |
| ONT-09.C08 | 改 | ✅ 通过 | `TestC07AndC08RevokeAndFlags::test_撤销指定批次保留其他草稿_停用后仍可预览`（撤销 CR1 批次、其他操作者草稿保持 DRAFT、行与审计保留、再提交新后缀键、开关关闭后预览可读+确认 409 零写） |
| ONT-09.C09 | 联 | ✅ 通过（关系样本 + R4 同批新建类+关系单次发布） | `TestC04AndC09ApplyIdempotency::test_关系往返导入两次无重复且导出保留关系`；R4 `::test_同批两类一边成功发布与重开` / `::test_导入模板同批两类一边可确认发布`；旧 roundtrip 证据仍通过；`roundtrip.csv` |

**本轮增量退出条件**：重复无新增（✅ 草稿层 + R4 发布幂等）、撤权不留半成品（✅）、误删为零（✅ 缺行不删 / 无 DELETE 项）、敏感字段泄漏为零（✅ 引用旧导出脱敏证据 + 新接口不新增外泄字段）。

## 3. 新增 / 修改文件清单

| 类别 | 路径 |
|---|---|
| 服务（新增） | `backend/app/services/ontology_template_digest.py`<br>`backend/app/services/ontology_template_import_plan.py`<br>`backend/app/services/ontology_import_service.py`<br>`backend/app/services/ontology_import_policy.py`<br>`backend/app/services/ontology_import_audit.py` |
| 服务 / Schema / API（修改） | `backend/app/services/ontology_template_service.py`<br>`backend/app/schemas/ontology_template.py`<br>`backend/app/api/v1/ontology_templates.py` |
| 前端（新增） | `frontend/src/components/ontology/OntologyImportModal.tsx`<br>`frontend/src/components/ontology/OntologyImportPanels.tsx`<br>`frontend/src/components/ontology/ontologyImportApi.ts`<br>`frontend/src/types/ontologyImport.ts` |
| 前端（修改） | `frontend/src/pages/OntologyPage.tsx`<br>`frontend/src/i18n/zh-CN.ts` / `en-US.ts` |
| 测试（修改既有） | `backend/app/tests/integration/test_v15_ont_09_template_preview.py`<br>`backend/app/tests/unit/test_v15_ont_09_templates.py` |
| 测试（新增） | `backend/app/tests/integration/test_v152_ont_09_import_apply.py`（**新增 integration 文件交 B5 基线**）<br>`frontend/src/tests/ontologyImportApi.test.ts`<br>`frontend/src/tests/OntologyImportModal.test.tsx`<br>`frontend/src/tests/OntologyImportEntry.test.tsx` |
| 迁移 | **无**（head 保持 `0233`） |

## 4. R4 · 同批端点与关系恢复（第二批 APP-02 总控划入，C3 唯一提交方）

| 要求 | 本包处置 | 结论 / 证据 |
|---|---|---|
| 构造两个新类和一条引用它们的关系；核验 0233 后草稿与 manifest 范围；区分草稿撤销与发布后恢复 | 草稿 3 项（2 CLASS + 1 SEMANTIC_RELATION，`manifest_json` 无 `relations` 分区）；草稿撤销与发布后恢复分开记录 | `batch-recovery.json` `scopeAfter0233` / `draftRevoke` / `recovery`；`test_v152_r4_batch_recovery.py::TestR4SameBatchPublish::test_同批两类一边成功发布与重开`、`TestR4RollbackRecovery::test_草稿撤销与发布后恢复分开留证` |
| 共享草稿服务解析批内稳定键；先校验重复、缺失、跨域、歧义；按依赖原子写入 | `draft_batch_context.py` 批内上下文 + 四类拒绝码；`openDraft`/`preflight`/发布重解析共用；`materializeClasses` 父先子后 + 关系后写（同一投影事务） | `::test_批内校验_重复缺失跨域歧义零写入`、`TestR4SameBatchPublish::test_导入模板同批两类一边可确认发布` |
| 关系变化纳入版本快照或可逆差异；恢复先校验当前版本，禁止覆盖他批后续变更 | `RELEASE_GOVERNANCE_DIFF`（audit 可逆差异，无迁移）；`planRollbackRestoration` 校验当前 ACTIVE 直接前驱 + 当前权威关系快照 | `::test_回滚拒绝覆盖他批后续变更`、`::test_回滚拒绝外部直写冲突` |
| 成功重开有两类一边，失败整体回滚 | 单次发布（base + 1 release）；成功后两类/一边在 manifest + 治理表 + 导出可见；审批 stale 零写入；投影失败类+关系事务回滚并重放补齐 | 同名首测；`::test_发布失败整体回滚与投影失败重放补齐` |
| 发布后恢复前版，对比权威关系、有效期、缓存和投影，重放两次无重复 | 回滚副本恢复关系（移除新增）/类（软删新增），`validity` 前后一致，`semanticRegistry` 失效，4 投影目标记账，SEMANTIC_RELATION 重放两次 `attempts=2` 不重复 | `::test_草稿撤销与发布后恢复分开留证`；`batch-recovery.json` `recovery` |
| 若仅能分两次发布，明确提示并标未完成 | **已单次发布**（未拆两次；测试断言 release 数 = base + 1） | 首测 `releases == 2` |
| 交 `batch-recovery.json`；交 C4 同批端点解析样本；交 C2 恢复前后差异；有效期消费 R3 | `batch-recovery.json`（`sameBatchEndpointSample`/`importSameBatchSample` → C4；`recovery.before/after` → C2）；有效期仅比对未重定 | 归档 `batch-recovery.json`（测试生成） |
| 同文件二次确认、同摘要并发确认、预检后撤权及修订变化各测一次 | 同文件二次确认/修订变化/撤权在 C03/C04/C06/C08；同摘要并发在 `TestR4Concurrency::test_同摘要并发确认幂等不重复` | 测试节点与 `import-batch.json` |

**新增/修改（R4）**：

- 新增服务：`backend/app/services/knowledge/draft_batch_context.py`、
  `backend/app/services/knowledge/draft_governance_projection.py`、
  `backend/app/services/knowledge/draft_governance_recovery.py`
- 修改共享草稿服务：`draft_semantic_relation.py`、`draft_preflight.py`、
  `draft_change_service.py`、`release_projection_service.py`、`semantic_release_service.py`
  （R4 独占范围：批次事务与关系恢复）
- 新增测试：`backend/app/tests/integration/test_v152_r4_batch_recovery.py`
  （**新增 integration 文件，交 B5**）+ helper `_v152_r4_support.py`（非 test_）
- 交付物：`Harness/changes/2026-12-27-v152-ont-09/batch-recovery.json`
- 迁移：**无**（head 保持 `0233`；可逆差异复用 `audit_log`，不建表/不加投影目标）
