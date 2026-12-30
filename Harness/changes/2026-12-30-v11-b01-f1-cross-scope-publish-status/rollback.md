# B01-F1 · rollback

## 1. 代码回退

`git revert c19a57d2`（或 revert PR #403 的 squash 提交）。
回退后读侧回到「单指针」，行为与 `b8979ad2` 逐字一致。

## 2. 迁移回退

```
alembic downgrade 0234
```

`0235.downgrade()` 顺序与 upgrade 对称：先 `drop_index`，再 `drop_table`
（FK 随表一并摘）。

**已实跑验证**（2026-12-30，库 `qa_metadata_test_mig0235`）：

```
alembic upgrade head        → 0234 -> 0235 建表成功
alembic downgrade 0234      → 0235 -> 0234
SELECT count(*) FROM information_schema.tables
  WHERE table_name='business_object_release_publication'   → 0
```

## 3. 回退的影响面

| 项 | 影响 |
|---|---|
| 存量数据 | **零影响**（0235 不回填；降级只摘空表） |
| 0234 的列与索引 | **不受影响**（0235 不改 0234） |
| 读侧行为 | 回到单指针 ⇒ 三作用域交叠对象**恢复误报 ARCHIVED** |
| 已写入的关系表行 | 随表一并删除（无其它表引用它） |

## 4. 不可回退的项

- 若 5433 已应用 0235，**降级需环境方授权**（dev/prod 同体库）。
  **本包未在 5433 执行任何迁移。**

## 5. 回退判据

出现以下任一即回退：
- 读侧把「未知」误判成「已发布」（`null` 语义被破坏）
- 批查 SQL 数超过 1 条（契约回归）
- 任一作用域 ACTIVE 时仍派生 `ARCHIVED`
