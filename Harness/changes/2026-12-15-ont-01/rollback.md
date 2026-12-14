# ONT-01 — rollback.md

- 关闭/回滚本轮：`git checkout main`（旧入口 `BusinessObjectPage` 不变；`App.tsx` 旧路由保留）
- 迁移 0213 可逆：`alembic downgrade 0212`（会删除 header_class_id 为 NULL 的行）
- T05 批量加载为服务内改动、无行为破坏：`GET /api/v1/business-objects` 返回形状不变（数组 + 同样字段）
- 复测：跑 `test_business_object_api.py` / `test_ont_01_acceptance.py` 全绿（60 passed / 1 skipped）
