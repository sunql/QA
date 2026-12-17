# D08 · 回退（rollback）

## 1. 回退验证口径（任务书）

「保留执行前复核，关闭异常工具，按有效配置重建缓存。」

本修复后，回退与日常运维的操作语义：

1. **执行前复核常驻**：`_resolveTool` 每次 reload_one —— 即使全部缓存失效
   手段都被绕过，执行面兜底仍在（这是本包的核心安全边界，不可随回退移除）。
2. **关闭异常工具**：`POST /api/v1/agent-tools/{name}/toggle {"enabled": false}`
   （admin）—— 提交成功即精确失效本进程缓存 + 下一调用 409；跨副本由执行前
   核验兜住。
3. **按有效配置重建缓存**：`invalidate()`（全量）后 `warmUp(session)`，或直接
   依赖下一次执行的 reload_one 单行重建。

## 2. 代码回退

- 单提交回退：`git revert ff8ec459`（12 个文件，无迁移、无数据写入 ⇒ revert
  即完全回退，无残留状态）。
- 回退后行为恢复到基线：层2/层3 停用穿透缺陷**重新打开**（这是已知缺陷态，
  非本包引入）；层1 既有守卫仍在。
- 回退后测试影响：`test_v14_d08_*`（13 用例）会转红 —— 这些用例就是缺陷的
  复现，转红是预期信号；`test_agent_runtime_service` / `test_agent_runtime_api`
  的 spec 更新也随 revert 还原。

## 3. 数据回退

- 无迁移、无数据回填 ⇒ 无数据回退步骤。
- 本包测试只写 `qa_metadata_test_v14d08`（可销毁库）；生产库零接触。

## 4. 回退后复核清单

- [ ] `git revert ff8ec459` 后 `pytest <起始套件>` 回到 135 passed
- [ ] 确认异常工具已 toggle 关闭（停用后层1 行为：invalidate + 409 仍成立）
- [ ] warmUp 重建缓存后 `GET /api/v1/agent-tools?enabledOnly=true` 与缓存一致
