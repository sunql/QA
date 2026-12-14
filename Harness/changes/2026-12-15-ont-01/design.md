# ONT-01 — design.md

## 契约 / 变更归属

- 业务对象逻辑 objectId = 现有 `code`；`headerClassId` 可空（0213 放开；未绑类对象「质量异常 NCR」无主类，目录展示待完善）。
- 唯一主责：业务对象 schema 变更归 ONT-01（本包）；权限过滤契约属 P0-01（未提供 `scope-fixtures.json` ⇒ 阻塞）。
- 无新表：迁移 0213 仅 `ALTER TABLE business_object ALTER COLUMN header_class_id DROP NOT NULL`；
  唯一索引 `uq_business_object_header_class` 保留（PG UNIQUE 视 NULL 互不相等）。
- 所有权重接口返回兼容：`GET /api/v1/business-objects` 仍是数组（分页/筛选为后续兼容扩展）。

## T05 批量加载

- 旧：`listBusinessObjects` 对每行 `buildRead` → `_loadAttachedDomainIds` ⇒ 1 + N SQL。
- 新：`BusinessObjectService.listObjectReads` — 1 条 `business_object` 查询 + 1 条
  `business_object_domain WHERE bo_code IN (...)` 批量查询 + 内存分组 ⇒ 恒定 2 条 SQL。
- 单行 `buildRead` 保留（get/create/update 用）。

## 迁移 0213

- upgrade：`business_object.header_class_id` nullable 放开
- downgrade：先 `DELETE FROM business_object WHERE header_class_id IS NULL` 再收紧（与 0133 upgrade 同口径）
- 可逆往返 exit 0（见 verification.md）
