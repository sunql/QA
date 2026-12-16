# B02 · P0-04 Excel 模板图片与换版 — 回退（rollback）

## 触发条件

- 新版 Excel 解析导致隐藏页内容被发布（越权/未授权披露）；
- 合并表头/公式元数据导致行定位漂移或缓存缺失被推算为零；
- 模板重分配后自动识别覆盖人工选择，或冲突配置被静默套用；
- XLS 转换不完整仍继续发布，或缺引擎路径被误判为已转换验证。

## 回退步骤（代码级，无迁移）

1. **不切换生产流量**；在 Git 层回退本包提交 `d45ad098d35f46694f70ef9770cd4756f1bf0fe5`（或 revert PR）。
2. 本包**零迁移**，无需 `alembic downgrade`。
3. 已写入的数据（`document_parse_run.coverage.workbookConfig`、`document_upload_intent.response_ref.parseProfile`、隐藏页块 `is_boilerplate=true`）均为加性字段/语义：
   - 回退代码后旧逻辑忽略 `workbookConfig` 键（覆盖 JSONB 其余键不受影响）；
   - 旧 Worker 读取 `response_ref.parseProfile` 行为与回退前一致；换版回执多出的 `parseProfile` 字段前端可忽略；
   - 隐藏页块的 `is_boilerplate=true` 保持「不进检索」的安全姿态（宁可少发不发多）；如需恢复为旧行为（隐藏页可检索），需重新解析并清理该标记后再发布，禁止直接翻转源文件。
4. **恢复上个模板与发布版本**：
   - 模板：用 `workbook_template` 原行配置（`configVersion` 可在 `coverage.workbookConfig` 中比对）；调复核页 `reassign-template` 重新指定旧模板并重建该版本 run 的关联产物；
   - 发布版本：使用既有 B01 回退接口 `POST /api/v1/documents/{catalogId}/index-runs/rollback` 切回上一 VERIFIED 批次（PENDING/RETIRED 不可作目标，不删新批次）；
   - 受影响任务冻结：如遇活动 job，等待终态或通过既有管理流程取消后重跑；禁止原位覆盖原件（`media/orig/{sha}.xls` 与 `sources/` 保留）。
5. **核对**：
   - 检索 `published_version_id` 与 `published_index_run_id` 分别指向回退目标；
   - 旧版重新解析/提取：锚点与原哈希稳定（`version-diff.csv` 的 `old_ref_stable=PASS`）；
   - 隐藏页/未授权内容确认不在分片：重跑 `test_office_pipeline.py::test_office_xlsx_hidden_sheet_blocks_retained_but_not_indexed`；
   - 权限与数据核对由负责人按 G1 清单复核（本包不代签）。

## 本次演练（解析层）

- 旧版重提取稳定：`version-diff.csv` 全部 9 个样本 `old_ref_stable=PASS`（脚本对原版二次解析摘要比对）。
- 旧模板恢复：通过复核 API 重分配旧模板并持久化新 `workbookConfig`（`test_reassign_persists_config_and_bundle_prefers_explicit_choice` 覆盖写入路径；生产回退需按上节顺序执行）。
- B01 指针回退链路本身未修改；其真实 Milvus 回退演练依赖 PR #225 合并后在隔离库复跑。
