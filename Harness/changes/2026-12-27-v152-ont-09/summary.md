# V1.5.2 C3 · ONT-09 导入确认到草稿发布（含 R4 同批端点与关系恢复）—— 结论

- **包**：C3 · ONT-09（V1.5.2 · C 知识与本体 · 第 2 批 · P0）+ 第二批 APP-02 总控划入 **R4**
- **日期**：2026-12-27
- **worktree / 分支**：`.worktrees/v152-c3` / `feat/v152-c3`
- **基线**：`origin/main = a625768c`（含第 1 批 C1 合并 `a7791984` / 迁移 0233；未 rebase / 未 merge / 未 checkout main）
- **状态**：**已实现 + 本地提交**；**未 push / 未开 PR / 未合并 / 未部署**；**未放行生产**；**未代签 G1～G5**
- **迁移**：**无**（`alembic head` 保持 `0233`；不新增 / 不修改迁移；可逆差异复用 `audit_log`）
- **代码 / 归档提交**：见 `git log`（`feat(ont09): …` / `docs(ont09): …`）

## 1. 做了什么（一句话）

1. 把 `POST /api/v1/ontology/import/apply` 从固定 409 `ONT09_DRAFT_WRITE_PENDING_INT02`
   接到 **INT-02 统一草稿服务**：预览固定 `inputDigest` / `previewDigest` / `baseReleaseId`；
   确认时重新鉴权 + 复算摘要/基线/修订 + 统一预检；确定性 `draftKey` 幂等；**只生成草稿**、
   零直写生效表；拒绝/成功写审计；上游异常显式 409 零半成品；本体页补「导入模板」弹窗
   （模板下载 / 导出 / 上传 / 逐行错误定位 / 确认）。
2. **R4 增量（独占 C1 批次事务与关系恢复）**：共享草稿服务解析**批内稳定键**
   （同批新建类可作属性所属类/父类/引用类/语义关系端点；先校验重复、缺失、跨域、歧义）；
   发布投影按依赖**先类后关系**原子写入 `ontology_class` / `ontology_relation` 并把
   可逆差异记入 `audit_log`（`RELEASE_GOVERNANCE_DIFF`）；两个新类 + 一条引用它们的
   关系**单次发布**可成功重开；失败整体回滚（含投影失败事务回滚 + 重放补齐）；
   发布后恢复前版时校验当前版本/权威关系（禁止覆盖他批后续变更与外部直写）、
   恢复关系与类、缓存失效、4 投影记账、重放两次不重复。

## 2. 关键口径

1. **确认前绑定三件事实**：`inputDigest`（模板内容）、`previewDigest`（基线+差异）、`baseReleaseId`（基线发布号）；任一不符 ⇒ 409 `ONT09_PREVIEW_STALE` / `DRAFT_BASELINE_DRIFTED`（审计 REJECT）。
2. **只生成草稿（确认阶段）**：`apply*` 只写 `knowledge_draft_change`（`draftChangeService.openDraft` 单一写入口）；审批/发布走 C1 `/knowledge-drafts/{draftKey}/approve|publish`；确认阶段生效表不变；R4 发布后由治理投影落 `ontology_class`/`ontology_relation`（先类后关系、同事务）。
3. **批次幂等**：`ont09-{previewDigest[:24]}` 确定性键；重复提交 200 `idempotent=true` 不重复建行；同摘要并发确认（唯一索引冲突）回查既有批次幂等返回；发布后重放返回 `PUBLISHED + releaseId`；已撤销/驳回 ⇒ 新后缀 `-rN`（旧批次保留）。
4. **同批稳定键（R4）**：同批 `CLASS/CREATE` 可作同批属性/父类/引用类/语义关系端点；拒绝 `DUPLICATE_CODE`（重复）、`UNKNOWN_CLASS`/`MISSING_REFERENCE`（缺失）、`CROSS_DOMAIN_REFERENCE`（属性域键或另一未发布草稿占用）、`AMBIGUOUS_KEY`（同名多条活类）；失败零写入。
5. **关系可逆恢复（R4）**：关系/类差异记 `audit_log`（`entity_type=RELEASE_GOVERNANCE_DIFF`, `entity_id=release.id`）；`semantic_release.rollback` 先校验当前 ACTIVE 是否目标直接后继（`ROLLBACK_BLOCKED_BY_NEWER_RELEASE`）与当前权威关系快照（`RELATION_RECOVERY_CONFLICT`），再同事务恢复并记录回滚副本的差异与 4 投影（SEMANTIC/DOC OK，GRAPH/VECTOR PENDING）；重放两次 `SEMANTIC_RELATION` 不重复且唯一一行。
6. **契约缺口显式拒绝**：JOIN / 责任字段 ⇒ 409 `ONT09_DRAFT_NOT_SUPPORTED`；模板含 JOIN 或责任字段时不静默丢弃。
7. **前端**：本体页「导入模板」弹窗；协议 `v152-int02/1.0`；逐行错误（file/sheet/row/column/path/field/fixHint）；非 admin 仅可预览、不可确认；开关关闭预览仍可用。

## 3. 交付物清单

| 类别 | 路径 |
|---|---|
| 服务（C3） | `backend/app/services/ontology_template_digest.py`<br>`backend/app/services/ontology_template_import_plan.py`<br>`backend/app/services/ontology_import_service.py`<br>`backend/app/services/ontology_import_policy.py`<br>`backend/app/services/ontology_import_audit.py` |
| 服务（R4） | `backend/app/services/knowledge/draft_batch_context.py`<br>`backend/app/services/knowledge/draft_governance_projection.py`<br>`backend/app/services/knowledge/draft_governance_recovery.py` |
| 共享草稿/发布（R4 修改） | `backend/app/services/knowledge/draft_semantic_relation.py`<br>`backend/app/services/knowledge/draft_preflight.py`<br>`backend/app/services/knowledge/draft_change_service.py`<br>`backend/app/services/knowledge/release_projection_service.py`<br>`backend/app/services/semantic_release_service.py` |
| Schema / API | `backend/app/schemas/ontology_template.py`（预览新增摘要/基线/协议字段；apply 请求/回执）<br>`backend/app/services/ontology_template_service.py`（预览 attach 摘要与基线）<br>`backend/app/api/v1/ontology_templates.py`（`POST /import/apply` 新契约 + `POST /import/apply-xlsx`） |
| 前端 | `frontend/src/components/ontology/OntologyImportModal.tsx`<br>`frontend/src/components/ontology/OntologyImportPanels.tsx`<br>`frontend/src/components/ontology/ontologyImportApi.ts`<br>`frontend/src/types/ontologyImport.ts`<br>`frontend/src/pages/OntologyPage.tsx`（入口按钮）<br>`frontend/src/i18n/zh-CN.ts` / `en-US.ts`（`forms.ontology.import.*`） |
| 测试 | `backend/app/tests/integration/test_v15_ont_09_template_preview.py`（既有更新 apply 断言/契约）<br>`backend/app/tests/unit/test_v15_ont_09_templates.py`（+3 纯逻辑例）<br>`backend/app/tests/integration/test_v152_ont_09_import_apply.py`（**新增 integration 文件，交 B5**）<br>`backend/app/tests/integration/test_v152_r4_batch_recovery.py`（**新增 integration 文件，交 B5**）<br>`backend/app/tests/integration/_v152_ont_09_support.py` / `_v152_r4_support.py`（helper，非 test_）<br>`frontend/src/tests/ontologyImportApi.test.ts` / `OntologyImportModal.test.tsx` / `OntologyImportEntry.test.tsx` |
| 交接物 | `Harness/changes/2026-12-27-v152-ont-09/import-batch.json`<br>`.../roundtrip.csv`（C3 真实测试生成，样本 `v152-ont09-sample/v1`）<br>`.../batch-recovery.json`（R4：同批端点样本 → C4；恢复前后差异 → C2） |
| 归档 | 本目录六件套（baseline/design/tasks/verification/rollback/summary） |

## 4. 验收结论

### 4.1 ONT-09 C01–C09

- **C01** ✅ 通过（旧证据引用 + apply 拒绝非法模板 422 定位/零写/审计）
- **C02** ✅ 通过（旧证据引用：乱序/缺引用/循环继承定位 + 零写；apply 复用校验）
- **C03** ✅ 通过（撤权 403 / 陈旧摘要 409 / 基线漂移 409，零草稿 + 审计 REJECT）
- **C04** ✅ 通过（草稿层幂等新增 0、缺行不删；R4 起 CLASS 发布落治理表；PROPERTY/JOIN 单列）
- **C05** ⚠️ 部分通过（CLASS 空库重建导出通过；含 PROPERTY/JOIN 完整模板仍受 C1-3 限制，单列；旧 admin CRUD 完整模板往返证据仍通过）
- **C06** ✅ 通过（中断 409 零半成品 → 重试 201 → 重放 PUBLISHED 幂等不重复发布）
- **C07** ✅ 通过（非 admin 403；开关关闭 409 `ONT09_DRAFT_DISABLED` 零写且预览仍可用；上游异常显式 409 不报成功；导出收窄引用旧证据）
- **C08** ✅ 通过（按 `draftKey` 撤销保留其他操作者草稿/历史；停用后仍可预览；审计保留；再提交新后缀键）
- **C09** ✅ 通过（关系样本 + R4 同批新建类+关系单次发布往返；旧 roundtrip 证据仍通过）

### 4.2 R4（第二批 APP-02 增补）

| 断言 | 结论 | 证据 |
|---|---|---|
| 同批两类一边可解析并**单次发布**、重开可见 | ✅ 通过 | `test_v152_r4_batch_recovery.py::TestR4SameBatchPublish::test_同批两类一边成功发布与重开`、`::test_导入模板同批两类一边可确认发布`；`batch-recovery.json` `sameBatchEndpointSample` / `importSameBatchSample` |
| 批内稳定键校验（重复/缺失/跨域/歧义）零写入 | ✅ 通过 | `::test_批内校验_重复缺失跨域歧义零写入` |
| 失败整体回滚（审批失效 / 投影失败事务回滚 + 重放补齐） | ✅ 通过 | `::test_发布失败整体回滚与投影失败重放补齐` |
| 草稿撤销 vs 发布后恢复分开留证 | ✅ 通过 | `TestR4RollbackRecovery::test_草稿撤销与发布后恢复分开留证`；`batch-recovery.json` `draftRevoke` / `recovery` |
| 发布后恢复前版：权威关系/有效期/缓存/投影 + 重放两次不重复 | ✅ 通过（同测试） | `recovery.before/after/replay`；`resolveEffectiveRelations` 有效期一致；`semanticRegistry` 读到回滚副本；SEMANTIC 重放 `attempts=2`、关系不重复、投影 4 行唯一 |
| 禁止覆盖他批后续变更 / 外部直写 | ✅ 通过 | `::test_回滚拒绝覆盖他批后续变更`（`ROLLBACK_BLOCKED_BY_NEWER_RELEASE`）、`::test_回滚拒绝外部直写冲突`（`RELATION_RECOVERY_CONFLICT`，零覆盖） |
| 同摘要并发确认幂等 | ✅ 通过 | `TestR4Concurrency::test_同摘要并发确认幂等不重复` |
| 未拆两次发布 | ✅ 单次发布 | 首测 `releases == 2`（base + 单一发布） |

## 5. 已复用 / 实际修改 / 剩余阻塞 / 判定

**已复用**：ONT-09 旧三套模板 / 解析 / 共享校验器 / 预检差异与缺行策略 / 脱敏导出与权限收窄；INT-02 统一草稿（`openDraft/approve/revoke/publish`、`preflightItems`、`SEMANTIC_RELATION`、投影记账）；R3 有效期口径（`relation_validity.py` 左闭右开，不在导入器重定）。
**实际修改**：见 §3；R4 独占 C1 批次事务与关系恢复（按总控 §2.1 授权）；未改 B/A/D 线。

**剩余阻塞 / 待验与复跑条件**：

| # | 事项 | 归属 / 复跑条件 |
|---|---|---|
| 1 | `PROPERTY` 仍只进 semantic manifest、不落 `ontology_property`；`JOIN` 无草稿类型；`responsible*` 不在 CLASS 白名单 | 主控/C1 契约裁决（C1-2 剩余 / C1-3）；当前显式拒绝不静默 |
| 2 | 前端真实浏览器走查（登录部署、窄屏/键盘实测、保存后重进网络回执） | 本环境无隔离部署+浏览器；组件测试覆盖入口/上传/预览/确认/错误/关闭/Esc/刷新；隔离部署后按 `tasks.md T05` 复跑 |
| 3 | 接收回执（C1 / C2 / C4 / 业务建模人员） | 协作方未就绪 ⇒ **待回执**；`batch-recovery.json` 已含 C4 同批端点样本与 C2 恢复前后差异 |
| 4 | 生产迁移/启用；跨域/多 domain 并发治理差异隔离 | `unknown`（本批不放行生产、未连生产）；发布负责人另行安排 |
| 5 | 新增 integration 文件 CI 基线 | B5 重算：`test_v152_ont_09_import_apply.py`、`test_v152_r4_batch_recovery.py`（helper `_v152_*_support.py` 非 test_） |

**判定**：
- **可合并**：是（本地分支；隔离环境回归通过；无迁移；默认开关行为不变）
- **可联调**：是（`import-batch.json` / `roundtrip.csv` / `batch-recovery.json` + 拒绝码表已交付）
- **可验收**：部分（C01–C04/C06–C09 通过；C05 部分受 C1-3；R4 全项通过；UI 真实浏览器走查待验）⇒ **不签正式通过 / 不代签 G1–G5**
- **可启用**：否（`ENABLE_KNOWLEDGE_DRAFT` 默认关；生产未放行、未部署）

## 6. 下游交接（T07 / R4）

| 接收方 | 交付物 | 关键口径 | 回执 |
|---|---|---|---|
| C1 | `import-batch.json`、`batch-recovery.json`、测试节点 | R4 接管批次事务：同批端点 / 可逆差异 / 回滚校验；剩余 PROPERTY/JOIN 单列 | **待回执** |
| C2（ONT-07） | `batch-recovery.json` `recovery.before/after/replay`、`design.md §7` | 恢复前后差异：live 类/墓碑/权威关系/投影/缓存/有效期一致；有效期消费 R3 | **待回执** |
| C4（ONT-08） | `batch-recovery.json` `sameBatchEndpointSample` / `importSameBatchSample`、`design.md §7.1` | 同批新建类作语义关系端点解析样本（两类一边、单次发布、draftKey/releaseId/权威关系） | **待回执** |
| 业务建模人员 | `import-batch.json`、`roundtrip.csv`、`design.md §5` | 模板下载→上传→预览（逐行错误）→确认→批次撤销；样本 `V152PurchaseOrder→V152Supplier SUPPLIES`（`v152-ont09-sample/v1`） | **待回执** |
| B5（INT-08） | 本归档 §7 + `tasks.md` | 新增 integration 文件清单 | **待登记** |

## 7. 测试跳过 / 未跑（单列）与 CI 基线

**单列（skip / 未跑）**：

| 项 | 原因 | 复跑条件 |
|---|---|---|
| 真实浏览器走查（菜单/窄屏/键盘/保存重进网络回执） | 无隔离登录部署与浏览器环境 | 隔离部署后按 `tasks.md T05` 复跑 |
| 生产验证 / 跨 domain 恢复 | 本批不放行生产 | 发布负责人安排 |
| 全量 unit/integration 本地门禁 | 测试规范禁止本地全量当门禁 | CI 分片（交 B5 重算） |
| PROPERTY 落治理表 / JOIN 草稿 | 契约未覆盖（C1-3） | 主控/C1 契约扩展后补 |

**CI 基线（交 B5）**：
- 未修改 `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv`。
- **新增 integration 测试文件 2 个**（合并后需重算基线/分片）：
  - `backend/app/tests/integration/test_v152_ont_09_import_apply.py`
  - `backend/app/tests/integration/test_v152_r4_batch_recovery.py`
  - 配套 helper：`_v152_ont_09_support.py`、`_v152_r4_support.py`（非 `test_*.py`，不进收集/分片）
- `unit/` 未新增文件（既有 `test_v15_ont_09_templates.py` +3 例；走路径哈希分片不轮转）
- 既有 integration 文件 `test_v15_ont_09_template_preview.py` 修改 2 个用例断言（不增文件）

## 8. 纪律自查

| 项 | 状态 |
|---|---|
| 未改 `baseline.csv` / 未调分片 | ✅ |
| 无迁移 / 未修改已执行迁移 | ✅（head 保持 `0233`） |
| 未触碰生产 / 未连业务源 | ✅ |
| 未代签 G1–G5 / 未 push / 未开 PR / 未合并 | ✅ |
| 真实 PG + 完整 API 链路；独立库；同机单 pytest 串行 | ✅ |
| 未重写已有功能 / 按 R4 授权改共享草稿批次事务与关系恢复 | ✅ |
| 不把未知 / 上游异常当作成功 | ✅（`ONT09_DRAFT_DISABLED` / `ONT09_DRAFT_UPSTREAM_FAILED` / 拒绝码 / 待验单列） |
| 未知写 `unknown` | ✅（生产数字未知） |
