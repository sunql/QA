# 设计

1. `_truncateAll` 保留外层 `timedOperation("postgres","pg.truncate",...)` 与签名，委托 `_pg_reset.executeReset(engine)`。
2. `full` 沿用原表范围与单事务 `TRUNCATE ... RESTART IDENTITY CASCADE`，增加连接后 `current_database()` 核实与外键触及保护对象检查。
3. `shadow` 在同一短事务完成目录快照、有限锁等待（`SHARE ROW EXCLUSIVE`）、批量 EXISTS 探测与 FK 闭包计算后，仍执行 `full`。
4. `selective` 仅对非空表、拥有已推进序列（`pg_sequences.last_value IS NOT NULL`）的空表及其反向 FK 传递闭包执行一次合并 `TRUNCATE`。
5. 安全回退：分区继承、RLS、TRUNCATE 触发器、目录漂移或序列不可读时回滚并在新事务回退 `full` 一次；权限错误、锁冲突（默认 3000ms 有界）、死锁与取消异常直接抛出，不吞错、不重试。
