# ONT-06 缺口修复线 · 回退（rollback）

- **迁移**：无（零 DDL；head 保持 `0221`）⇒ 无需 `alembic downgrade`。
- **数据**：修复只改查询/缓存/读路径与 TOOL 步骤 output_json 的加性字段；不修改
  业务表/元数据库既有行；回退代码后新增的 `policyDependency` 字段被旧代码忽略。
- **生产**：本线未部署、未 push、未合并、未触碰生产/共享库。

## 1. 代码回退（按提交）

当前分支 `fix/v14-ont06-gaps` 提交顺序：

1. `fa2c88df` — `fix(query): C03/C04/C10 ...`（查询口径 + 缓存新鲜度）
2. `6c2a24ef` — `fix(security): C07 ...`（历史重验）
3. （归档/证据提交）— `docs(ont06-fix): ...`

回退方式：
- 整体回退：`git revert --no-commit <docs> <6c2a24ef> <fa2c88df>`（或按需逐条 revert）；
- 仅回退某缺口：revert 对应提交即可；两者修改文件重叠仅在
  `test_v14_ont06_cache_revocation.py`（测试）与 `pending_delivery_query.py`（仅第一提交）。

## 2. 回退后的行为与预期

| 回退项 | 回退后行为 | 影响面 |
|---|---|---|
| C07（`6c2a24ef`） | Copilot 会话 / Agent 运行返回原始 `final_answer` | **安全回退**：撤权后历史回答不再按当前权限隔离 —— 仅在确认上层有等价防护时使用 |
| C03/C04（`fa2c88df`） | 回到缺口行为：A=3 行 80、A+B=4 行 70、D4 不单列、关闭行计入 | ONT-06 缺口复现用例需同步回退；生产只读统计数字变化 |
| C10（`fa2c88df`） | 同日缓存回到「仅权限版本/身份/日期隔离、无数据新鲜度戳」 | 同日补收可能读到旧缓存 |

## 3. 配置/开关

- 无新增配置项/开关；无数据库对象变更；无缓存需要手动清理（进程内缓存重启即清空，
  跨进程经既有 `permission_policy_version` 通知失效；`clearPendingResultCache()` 仍可用）。
- 若回退 C03/C04 后绑定仍含新增属性（`ORG_CODE`/`ORDER_STATUS`/`SOURCE_SYSTEM`）：
  旧代码只消费必需属性，多余绑定属性无害（`resolveBinding` 返回全部已绑定列）。
- 若回退 `test_v14_ont06*` 断言：ONT-06 原缺口登记证据已在 git 历史中，可用
  `git show 58b3d15c:Harness/changes/2026-12-20-v14-ont06/evidence/...` 恢复原快照。
