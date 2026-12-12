# P0-08 回退方案

## 触发条件

1. 严格归属导致**合法业务**大面积不可用（例如某组织共享账号的历史会话无人能读），
   且无法通过回填/授权快速恢复；
2. 归属登记表或回填批次出现数据错误，需要撤销本包写入；
3. 迁移 0205 在目标库执行失败或需要整体回退版本。

> 越权、数据丢失、迁移不可逆、放宽既有保护属于**停止条件**：出现时不回退到
> fail-open，而是保持严格守卫并显式报告（见任务书 §5）。

## 恢复前提

- 已备份目标库（至少三张新表 + `audit_log` CHECK 定义）；
- 已确认批次 id（apply 输出 / `session_ownership_backfill_batch` 表）；
- 回退操作在**只读预演结果**已复核的前提下执行；
- 非测试库需 `--i-understand` + `--allow-non-test`（生产回填/回退由运维包执行）。

## 操作顺序

### A. 只回退某个回填批次（推荐，最小影响）

```bash
# 0) 先看批次规模（脱敏）
python -m scripts.session_ownership_backfill dry-run

# 1) 按批次回退
python -m scripts.session_ownership_backfill rollback \
  --batch-id <apply-batch-id> --operator <ops> --i-understand [--allow-non-test]

# 2) 对账：只应看到本批 applied 行被 reverted；人工修订行进 conflict
```

回退语义：
- 本批**插入型**登记行（`previous_user_id IS NULL`）在版本未变时删除；
- 本批**更新型**行在版本未变时恢复原归属，`change_version +1`；
- 当前版本 ≠ `change_version_after`（期间人工修订）⇒ `status=conflict`，**不覆盖**。

### B. 代码回退（仅在 A 无法恢复合法业务时）

1. 先执行 A 撤销本包写入（避免登记行悬空）；
2. 回退代码到 P0-08 之前的版本（恢复 fail-open）；
3. 迁移可保留（三张新表无副作用），也可在确认无引用后 `alembic downgrade 0204`。

### C. 迁移回退

```bash
alembic downgrade 0204    # 删三表 + 恢复 audit_log 旧 CHECK（演练已验证 exit 0）
alembic upgrade head      # 0205（head）
```

## 恢复后复验

1. `dry-run`：计数与回退前对账（不含 conflict 增量）；
2. `assertSessionOwnership` 行为：无主/冲突仍拒绝，本人可读；
3. 关键套件：`test_session_guard_api.py`、`test_p0_08_acceptance.py`；
4. 迁移后 `alembic current` = `0205`；
5. 生产回退后抽查：普通用户列表不再出现他人/无主会话；管理员访问登记表归属他人的会话有 `SESSION_ACCESS` 审计。

## 残留

- `audit_log.action` 的 `SESSION_ACCESS` 取值在 downgrade 时被移除；若已有审计行
  含该取值，downgrade 会因 CHECK 不满足而失败 —— 需先归档/删除相关审计行或保留新 CHECK。
- `session_ownership` 中由公开示例（`is_public=true`）登记的副本不随批次回退删除；
  如需清理，按 sessionId 显式删除（副本自身不含原件引用）。
- 回退**不会**恢复「无主放行」：这是本包的停止条件，不是回退目标。
