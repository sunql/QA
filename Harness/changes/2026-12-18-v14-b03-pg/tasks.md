# 任务清单

- [x] P1 冻结基线与真实 PG 旧路径证据（151 张表全量清理）
- [x] P2 分离 `_pg_reset.py`，支持 full / shadow / selective 与未知值告警回退
- [x] P3 目录快照 + 有限表锁 + 合并 EXISTS 探测 + 序列归属 + 反向 FK 闭包
- [x] P4 PG01–PG08 回归矩阵（含锁冲突、取消、权限、DDL 漂移、循环/自引用 FK）
- [x] P5 三模式测试 + ruff 通过
- [x] P6 归档与回退说明（`QA_TEST_PG_RESET=full` 重启测试进程即可回退）
