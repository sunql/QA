# verification · 绑定补组织/状态键

## 环境
- PG：`localhost:5434/qa_metadata_test_v14bindkeys`（真实 PostgreSQL + 完整 API 链路 + 真实对象）
- Neo4j：`bolt://localhost:7688`　｜　Milvus：死端口 `127.0.0.1:19531`（未使用，已如实登记）
- pytest：**串行**（`python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly ...`）

## 命令与结果

| # | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 1 | `pytest -q -p no:randomly app/tests/unit/test_v14_binding_orgkeys.py` | 0 | **14 passed**（10.06s） |
| 2 | `pytest -q -p no:randomly`（15 个受影响文件：采购口径 / 单位 / ONT-04 / 催货 / 到货跟踪 / 鉴权守卫 / 两态表 / L0 / P0-07 / 种子） | 0 | **199 passed**（207.11s） |
| 2b | 采购口径裁决（收货侧 `STK_UOM`）落地后复跑（17 个受影响文件 + 新契约文件） | 0 | **208 passed**（220.72s） |
| 2c | 修「单位错抢在 ACL 之前」顺序回归后复跑（18 个受影响文件，**含 `test_table_acl_end_to_end.py`**） | 0 | **218 passed**（216.16s） |
| 3 | `ruff check`（本包 4 个改动文件 + 2 个新测试文件） | 0 | All checks passed |
| 4 | `git diff --check` | 0 | 无输出 |
| 5 | `alembic heads` | 0 | **0225 (head)**（本包**无迁移**） |

## 过程中的一处回归（已修，有价值）

接线后**催货回查面 6 条红** ⇒ 根因：`_receiptJoin` 的**兜底路径**（`capabilities` 缺省）也走了聚合判定
⇒ 把单位要求扩张到「催货回查面」「到货跟踪概览」（这两个面按缺口线 2 的 F1 观察项**未登记单位缺口**）。
⇒ 修法：兜底改用只判组织/状态/来源的 `_requireQueryCapabilities`（单位保持可选维度）。
⇒ 复跑 199 passed。**教训**：通用构形的兜底路径不得引入该面未登记的能力要求。

## 一处**顺序**回归（已修）：单位错曾抢在 ACL 之前

CI `integration shard 1` 红在 `test_table_acl_end_to_end.py::test_deterministic_pending_delivery_denied_with_table_name`
（期望 403 `TABLE_ACCESS_DENIED`，实得 422 `BINDING_MISSING_UNIT`）⇒ 根因是本包一度把**单位判定提到入口**，
破坏「权限边界优先」的执行顺序。修法：入口只判组织/状态/来源（**单位缺口附带**在 `details.missing`，一次报全），
单位判定仍由 **builder**（ACL 之后）抛 ⇒ 218 passed。

## 一处被夹具掩盖的假绿（已修）

`pending_delivery_sql._receiptJoin` 的单位 JOIN 条件左侧此前用**订单侧属性名**当收货表列名
（`R.{unit.unitProperty}`）⇒ 属性名 ≠ 物理列名时（生产：属性 `UNIT` → 列 `PO_UOM`）生成
**不存在的列** ⇒ SQL 报错；夹具里属性名 == 列名 ⇒ 一直绿 ⇒ **假绿**。
⇒ 修为 `R.{unit.receiptUnitColumn} = O.{unit.orderUnitColumn}`（两侧各用各自的物理列）。

## 未执行 / 外部待验

- 生产 THBI 的**实际**属性名与列名（`COM_CODE` / `PO_UOM`）来自生产本体核对，**本机无法复核** ⇒ 标 **unknown**；
- 收货侧 `PO_UOM` vs `STK_UOM` 取哪一列属**采购口径裁决**（本包不代签）；
- G1/G2/G3 未签署；未部署生产 / 未放行流量。
