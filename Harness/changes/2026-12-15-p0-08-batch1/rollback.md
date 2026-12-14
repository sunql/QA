# P0-08 V1.2 回退方案

## 触发条件

1. 预览按 owner 过滤导致本人正常会话预览缺失（回归）；
2. 或需暂停回填批次（生产侧，见 `batch-restore.md` 的 `rollback --batch-id`）。

## 代码回退（本批改动）

本批仅改动 2 个服务文件 + 2 个测试文件，无迁移、无数据写入：

```
git revert <本批提交>   # 或还原以下文件
backend/app/services/session_history_service.py
backend/app/services/token_usage_service.py
```

回退后混合归属会话的列表预览会恢复为「取会话 max(id) 消息」（即重新存在预览泄露），
因此回退仅用于阻断合法业务故障，并应同时记录安全风险，优先修复而非长期回退。

## 数据回退（回填批次）

仅回退本批写入且期间未被人工修改的记录；期间人工修订的行保留并登记 `conflict`：

```bash
cd backend
DATABASE_URL=<隔离/目标库> python -m scripts.session_ownership_backfill rollback \
  --batch-id <apply-batch-id> --operator <ops> --i-understand [--allow-non-test]
```

回退不恢复「无主放行」：严格守卫始终生效。

## 回退后复验

```bash
uv run pytest -q -p no:randomly \
  app/tests/integration/test_p0_08_acceptance.py \
  app/tests/integration/test_p0_08_c05.py \
  app/tests/integration/test_session_guard_api.py \
  app/tests/unit/test_session_history_channel.py
```

期望：56 passed（回退代码后 `test_t03_mixed_owner_previews_never_show_other_owner_content`
预期重新失败，属已知风险，不应在生产回退后长期保留）。
