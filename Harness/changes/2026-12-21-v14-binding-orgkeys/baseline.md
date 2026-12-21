# baseline · 绑定补组织/状态键

- **基线 HEAD**：`2fed8ffd`（本地 main 起点；含 #274 关系有效期包）　｜　**迁移 head**：`0225 (head)`
- **上游已合入**：`2026-12-20-v14-ont06-fix`（采购口径 + 单位闸门）、`2026-12-20-v14-gapfix2`（单位判定单份）、
  `2026-12-21-v14-ont04-relvalidity`（有效期口径）、`2026-12-21-v14-batch47-handover`（待裁决清单 C1/C2）
- **本包改动**：`services/procurement_query_utils.py`（聚合判定 + 候选名单）、`services/procurement_unit_capability.py`（候选名单 + 有序原因码）、
  `services/pending_delivery_sql.py`、`services/pending_delivery_query.py`、`services/object_instance_query.py`（两面接线）+ 2 个新测试文件
- **CI 相关面**：**未触**（`config.py` / `main.py` / `_testapp.py` / 迁移 / seed 脚本 / `.github/**` 均未改）
- **新增 integration 文件**：**0** ⇒ **无需重算 CI 基线**；新增 1 个 unit 文件（路径哈希分片，不触发）
