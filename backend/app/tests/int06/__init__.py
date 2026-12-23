"""INT-06 · Oracle / MySQL / PostgreSQL 三库执行对照（V1.5.1 B 线 · 第 2 批）。

本包是**三库对照的可移植底座**：

- ``snapshot``：同一脱敏快照（等价夹具）+ 列类型映射 + 各方言 DDL/DML + 真值；
- ``loader``：按方言装载快照并回查（三套驱动适配，缺实例时只登记不执行）；
- ``scenarios``：对照场景（走**生产 builder** 生成的 SQL）+ 归一化 + 摘要。

⚠️ **口径纪律**：本包**不另写第二套采购统计口径**——所有对照 SQL 一律由
``app.services.object_instance_query`` 的生产 builder 生成（含方言分叉），
本包只负责「同一快照 → 三库装载 → 同一 SQL → 结果归一化比对」。
"""
