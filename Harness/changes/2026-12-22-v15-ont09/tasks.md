# V1.5.1 C 线 ONT-09（模板预检部分）· 任务对照（tasks）

- **日期**：2026-12-22
- **分支 / 基线**：`feat/v15-ont09` / `c3acbdc1`
- **范围**：可提前项 —— 版本化行业模板 + 导入只读预检 + 冲突与幂等回读 + 脱敏导出。
- **不越界**：不依赖 PR #285（INT-02 草稿隔离），不占 0226/0227，不代签 G1–G5，不改他线契约。

## 1. T01–T08 逐项对照

| 步骤 | 要求 | 本包处置 | 结论 |
|---|---|---|---|
| **T01 差异表** | 对照既有字段映射与本体写服务，追踪入口/调用链/读写/权限/开关/测试 | 见 `baseline.md` §2：既有 `ontology_service` CRUD、`batch/template + parse-csv`（仅关系）、`scripts/import_ontology.py`（脚本、无预检）、`local_import_service`（schema 内省）、`redactSecrets`、`requireAdmin`/`AclService`；冻结三套内置模板为基线样本 | ✅ 完成（静态核对） |
| **任务书 Δ** | 稳定编码预览、行列错误/冲突/无变化统计；同一文件导入两次后再导出再预览 | 预检按稳定编码对比返回 `summary`/`changes`/`issues`；导出→预检两次→再导出测试覆盖 | ⚠️ 部分（草稿写入待 INT-02；「导入」以既有 admin API 测试夹具模拟落库后验证导出/预检幂等） |
| **T02 模板** | 采购/供应商/物料模板 + 版本化 JSON；未知版本/缺必填列/重复编码有明确文件行列字段修复提示 | `ontology_template_catalog.py` 三套自包含模板（`ont-template/v1`）；JSON 与 xlsx 解析产出 `TemplateIssue{file,sheet,row,column,field,path,value,fixHint}`；单测 21 例 | ✅ 完成（模板/校验/Excel 双向） |
| **T03 依赖图与预览** | 解析依赖图并预览新增/变化/冲突/无变化；乱序父子、缺引用、循环继承定位原行；预览零写入 | `ontology_template_validation.py`：唯一性/引用/循环继承/拓扑排序；`ontology_template_service.py` 差异对比（tombstone=冲突、新增类依赖原因、缺行不删）；只读 SELECT，`writesPerformed=0` | ✅ 完成 |
| **T04 维护权限 + 草稿原子提交** | 复用维护权限和草稿服务原子提交；撤权/修订冲突不产生半成品 | **本包不新增写入路径**；`POST /ontology/import/apply` 仅 admin（非 admin 403），admin 调用返回 409 `ONT09_DRAFT_WRITE_PENDING_INT02`（blocker=INT-02），不写库、不写审计 | ⛔ 阻塞：待 INT-02 草稿写入与统一校验合入后联调（责任人：C 线 INT-02 主责） |
| **T05 幂等** | 按批次和稳定编码幂等处理；重复上传新增 0；第二次文件缺行不删原对象 | 预检按稳定编码匹配现行版：同一导出重复预检新增 0/全无变化；`deletion.policy=none`、`wouldDelete=0`、`existingNotInTemplate` 仅统计不删除 | ✅ 完成（只读幂等回读；批次写入幂等待 INT-02） |
| **T06 导出** | 导出脱敏 Excel 和 JSON；空环境重建再导出结构等价；无密钥和隐藏对象 | `GET /ontology/export?format=json\|xlsx`：字段白名单 + `redactSecrets` + 非 admin 仅 owner 部门类及依赖闭包 + 排除墓碑；集成测试验证导出→既有 admin API 空环境重建→再导出逐字段等价、Excel/JSON 预检一致 | ✅ 完成（脱敏/权限/往返；写入侧模拟见 verification） |
| **T07 跨模块联验** | 中途中断后再次提交同一批次；ONT-08 复用预览和错误模型 | 坏文件/截断 xlsx → `EXCEL_INVALID` 结构化问题且零写入；错误模型 `TemplateIssue`/`TemplateChangeItem` 已作为可复用契约（无 ONT-08 实现越界） | ⚠️ 部分（中断只读路径已验；批次提交重试待 INT-02；ONLINE-08 交接契约已就绪） |
| **T08 恢复和交付** | 停用导入、撤销指定批次未发布草稿、保留他人修改；交付模板/字段说明/错误样本/恢复记录 | 交付 `templates/*.json|xlsx`、`field-guide.md`、`error-samples.json`、`rollback.md`（含批次恢复预案）；当前无写入/无草稿 ⇒ 恢复预演待 INT-02 | ⚠️ 部分（交付物齐；撤销批次待 INT-02） |

## 2. 验收矩阵（C01–C09）回填

| 编号 | 输入与操作 | 必须断言 | 本包结果 | 证据（测试节点） |
|---|---|---|---|---|
| ONT-09.C01 | 未知版本、缺必填列、重复编码 | 明确文件、行列、字段和修复提示 | ✅ 通过 | `unit/test_v15_ont_09_templates.py::test_unknown_template_version_rejected_with_fix_hint` / `::test_duplicate_class_code_reports_row_and_first_occurrence` / `::test_excel_missing_required_column_reports_sheet_column_hint`；`integration/test_v15_ont_09_template_preview.py::TestPreviewValidationErrors::test_unknown_version_returns_located_issue` / `::test_duplicate_missing_ref_and_cycle_errors_located` / `::test_excel_missing_required_column_reports_sheet_row_column` |
| ONT-09.C02 | 乱序父子、缺引用和循环继承 | 乱序可解析，错误定位到原行，预览零写入 | ✅ 通过（只读预检） | `unit/...::test_out_of_order_parent_child_resolves_parent_first` / `::test_out_of_order_parent_child_in_excel_resolves` / `::test_missing_references_report_field_and_dependency_reason` / `::test_cycle_inheritance_detected_and_located`；`integration/...::test_duplicate_missing_ref_and_cycle_errors_located`（`writesPerformed=0` + DB 行数不变） |
| ONT-09.C03 | 提交时撤权或修订冲突 | 批次不产生半成品，拒绝原因可审计 | ⛔ 阻塞（INT-02） | 当前 `apply` 恒 409 不写库；`integration/...::TestExportSanitizationAndPermissions::test_apply_requires_admin_and_reports_int02_dependency`（非 admin 403 / admin 409 + details.code + DB 行数不变）。撤权/修订冲突审计待 INT-02 合入后复跑 |
| ONT-09.C04 | 重复上传及第二次文件缺一行 | 重复新增 0，缺行不删原对象 | ✅ 通过 | `integration/...::TestPreviewDiffAndRoundtrip::test_export_json_and_xlsx_roundtrip_and_idempotent_repreview`（重复预检 added=0、unchanged=总数）；`::test_tombstoned_class_is_conflict_and_missing_rows_never_deleted`（`deletion.policy=none`、`wouldDelete=0`、既有类仍在） |
| ONT-09.C05 | 模板导出后在空环境重建再导出 | 结构等价，无密钥和隐藏对象 | ✅ 通过（重建以既有 admin API 夹具模拟，草稿写入待 INT-02） | `integration/...::test_export_json_and_xlsx_roundtrip_and_idempotent_repreview`（JSON/Excel 预检一致、再导出全等、约束/责任/父子/连接/关系逐字段等价）；`::TestExportSanitizationAndPermissions::test_export_excludes_secrets_unauthorized_and_tombstones`（密钥脱敏、墓碑与他部门资源排除） |
| ONT-09.C06 | 中途中断后再次提交同一批次 | 可判定已提交或回滚，重试不重复发布 | ⛔ 阻塞（INT-02：无批次写入路径） | 只读侧：`integration/...::TestPreviewValidationErrors::test_interrupted_corrupt_excel_does_not_pollute`（损坏文件零写入）。批次写入/重试待 INT-02 合入后复跑 |
| ONT-09.C07 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | ✅ 通过（当前只读边界） | `integration/...::test_apply_requires_admin_and_reports_int02_dependency`（非 admin 403；依赖不可用 409 + `blocker=INT-02`、`writesPerformed=0`，不报成功）；`::test_export_excludes_secrets_unauthorized_and_tombstones`（非 admin 导出仅本部门） |
| ONT-09.C08 | 停用导入，撤销指定批次未发布草稿，保留其他用户修改 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | ⛔ 阻塞（INT-02：无草稿写入可撤销） | 已交付恢复预案 `rollback.md` §2–§3；当前无任何写入/草稿（DB 行数与审计零变化由 C07 用例覆盖） |
| ONT-09.C09 | 同一文件导入两次后导出再预览 | 第二次无重复对象，往返后编码及关系保持一致 | ✅ 通过（只读幂等回读口径） | `integration/...::test_export_json_and_xlsx_roundtrip_and_idempotent_repreview`（`preview1`/`preview2` 均 `unchanged=总数`、`added=0`；导出逐字节一致；连接/关系编码保持） |

## 3. 交付给下游

| 方向 | 可复用契约 | 证据路径 |
|---|---|---|
| **ONT-07 画布校验** | `ontology_template_json.parseJsonTemplate` + `ontology_template_validation.finalizeTemplate` + `ontology_template_rules`（无 IO，行列/路径可定位，循环继承/引用/重复/约束同一份）；`TemplateIssue` 模型 | `backend/app/services/ontology_template_validation.py`、`ontology_template_json.py`、`ontology_template_rules.py`、`backend/app/schemas/ontology_template.py` |
| **ONT-08 批量采纳** | 预览/错误模型：`TemplatePreviewResult`（`summary`/`changes`/`issues`/`deletion`/`apply`）+ `TemplateChangeItem`（status 四态 + fields + dependsOn） | `backend/app/schemas/ontology_template.py`、`backend/app/services/ontology_template_service.py` |
| **INT-02 草稿写入** | `POST /ontology/import/apply` 当前显式 409（`ONT09_DRAFT_WRITE_PENDING_INT02`）；合入草稿单一写入口后在此接入「生成草稿」并保持返回契约 | `backend/app/api/v1/ontology_templates.py`、`rollback.md` §3 |

## 4. 已知未覆盖 / 阻塞（如实登记）

| 项 | 状态 | 责任人 | 复跑条件 |
|---|---|---|---|
| C03 / C06 / C08 写入侧（撤权/修订冲突/中断重试/批次撤销） | ⛔ 阻塞 | C 线 INT-02 主责 | PR #285（含 0226）合入 main 后，本分支 rebase，接通 `apply` → 草稿入口并补写路径测试 |
| 真实「空环境导入」经由统一写入口 | ⚠️ 以既有 admin API 测试夹具模拟落库 | C 线 ONT-09 + INT-02 | INT-02 接入后用 `apply` 落草稿→发布链路重放往返用例 |
| 前端页面（模板下载/预检/导出 UI） | 未做（本包后端能力） | 前端/后续联调 | 后续 UI 包按现有请求封装接入 |
| 生产侧模板/导入现状 | **unknown** | 运维/业务 | 生产只读核对（本包未连生产） |
| 新增 integration 文件 → CI 基线 | ⚠️ 需重算 | INT-08 | 合并后按 `Harness/rules/测试规范.md` 重生成 `baseline.csv` |
