# P0-09 V1.2 回退方案

## 触发条件

1. 复制可见性过滤导致合法复制被拒（本人可见的回答未被复制）；
2. 交付前复核误拒（权威库抖动 ⇒ 导出 503）；
3. 复制同事务改造引入写入异常。

## 回退步骤（本批无迁移、无数据写入）

按「先恢复业务、再定位」的顺序，**三处修复可独立回退**：

| 修复 | 回退动作 | 回退后的行为 | 风险 |
|---|---|---|---|
| 复制可见性过滤 | 还原 `session_fork_service.forkSessionCopy` 的整行复制（去掉 `_hiddenAssistantIds` 与占位逻辑），`api/v1/session.py` 的 `user=_user` 参数可留（会被忽略） | 复制回到「整行复制」 | **失权回答可被复制进副本** ⇒ 安全缺口恢复（不建议长期保留） |
| 复制同事务 | `session_ownership_service.claimSessionOwnershipInSession` 可留（新增函数不影响旧路径）；把 `forkSessionCopy` 里的归属登记换回 `claimSessionOwnership`（独立短会话） | 登记失败可能留下孤立副本 | X01 缺口恢复 |
| PDF 交付前复核 | 删掉 `api/v1/session.py` 导出路由里的 `recheckExportDelivery` 调用（模块可留） | 只在生成前复核 | **窗口内撤权仍会交付旧字节** ⇒ J05/X02 缺口恢复 |

回退用命令（按文件）：

```bash
git revert <本批提交>            # 整体回退
# 或局部回退（推荐：只回退影响业务的一处）
git checkout <base> -- backend/app/api/v1/session.py
```

## 回退后复验

```bash
uv run pytest -q -p no:randomly \
  app/tests/integration/test_p0_09_t02_visible_history.py \
  app/tests/integration/test_p0_09_t03_public_example.py \
  app/tests/integration/test_p0_09_batch1_recheck.py \
  app/tests/integration/test_session_guard_api.py
```

回退后 `test_p0_09_batch1_recheck.py` 的对应用例预期失败（已知风险），其余套件应全绿。
回退属**安全降级**，须登记风险并限期修复。
