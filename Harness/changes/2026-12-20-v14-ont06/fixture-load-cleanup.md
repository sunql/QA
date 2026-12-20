# ONT-06 · 采购联验夹具：可复现装载与清理

> 仅用于**可销毁测试环境**（专用库 `qa_metadata_test_v14ont06` @ `localhost:5434`）。
> 不修改生产时钟；不碰共享库/生产库；业务源只读（本夹具在同实例独立 schema 建只读替身）。

## 1. 环境

```bash
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v14ont06"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v14ont06"
export MILVUS_URI="http://127.0.0.1:19531"  # 本包未用真实 Milvus ⇒ 死端口（不触碰共享实例）
export V14_ONT06_EVIDENCE_DIR="$PWD/Harness/changes/2026-12-20-v14-ont06/evidence"
```

- 固定工厂当地日期：**2026-12-14**（`Asia/Shanghai`，按日比较；测试进程内
  `FixedDate` 替身，不改生产时钟）。
- 表结构由 `integration/conftest.py` 走 Alembic `upgrade head`（head `0219`）建立；
  每个用例前 `TRUNCATE public.*`（保留 `alembic_version`）。

## 2. 装载（由测试夹具自动执行，可独立复跑）

代码入口：`backend/app/tests/integration/_v14_ont06_support.py::seedOnt06World`

1. **源库 schema `thbi`**（真实 PG 表 + D1–D7 真实行）：
   - `DROP SCHEMA IF EXISTS thbi CASCADE` → `CREATE SCHEMA thbi`；
   - `thbi.dwd_purchase_order_dtl`（含当前绑定未消费的外挂列
     `org_code`/`source_system`/`order_status`/`unit`）；
   - `thbi.dwd_goods_receipt_dtl`（`rcv_qty_stu` 支持负数量冲销行）；
   - `thbi.dim_facility` / `thbi.dim_supplier`；
   - 行数据 = `RAW_ORDERS`（D1–D7）与 `RAW_RECEIPTS`（D1 40/30、D2 10、D3 60、
     D5 20、D6 60 与冲销 -10）。
2. **元数据**（真实 PG 行）：
   - `data_source` id=1（THBI Oracle；`table_acl_enabled=true` / `asset` 口径）；
   - `schema_cache`（schema `THBI`：订单/收货/基地/供应商表）；
   - `ontology_class` + 已确认生效绑定（与 `seed_procurement_bindings` 同口径；
     **不含**组织/关闭/单位列 ⇒ 暴露绑定缺口）；
   - `business_object`：PO / GR / SUPPLIER（附 QUALITY，不授权）/ NCR（QUALITY 未绑类）；
   - 三种身份：`ont06-a`（A）/ `ont06-ab`（A+B）/ `ont06-none`（无采购权限）
     + `data_permission_asset_grant` 行谓词 + `data_permission_grant` 表级授权。
3. **执行层**：`LocalThbiAdapter` 先过真实 `assertTablesAllowed`，再把 Oracle 片段
   翻译为 PG 后在真实 PG 只读事务执行（只替换连接/方言，不复制权限/查询引擎）。

## 3. 独立复算（真值）

`_v14_ont06_support.reconcileFixture()` 只吃原始收货/订单行，不调用被测实现：

- 净收货按 `(来源, 组织, 订单号, 行号)` 汇总（冲销负数量自然扣减）；
- 未交 = `max(订单量 - 净收货, 0)`；逾期 = 承诺日 `< 2026-12-14` 且未交 `> 0`；
- 无日期 = 异常（不计逾期）；关闭行排除；按单位分组（本夹具全为「件」）。

期望：`A = 2 行 60 件`，`A+供应商甲 = 1 行 30 件`，`A+B = 3 行 140 件`。

## 4. 清理

- 每用例 teardown：`cleanupOnt06World(dbSession)` →
  `DROP SCHEMA IF EXISTS thbi CASCADE`（仅本测试库的独立 schema）。
- 元数据表由每个用例的 `TRUNCATE public.* RESTART IDENTITY CASCADE` 自动清空。
- 补收演练（T04/C10）在用例内插入的行按条件删除并**恢复夹具**（见
  `test_v14_ont06_cache_revocation.py`），不残留。

## 5. 只读脱敏演示素材（静态文件，可重建）

```bash
cd backend
.venv/bin/python ../Harness/changes/2026-12-20-v14-ont06/tools/build_ont06_fixtures.py
```

产物（`fixtures/`）：
- `ont06_policy_v1.pdf` / `ont06_policy_v2.pdf`（各 2 页，条款只说明逾期判定，不虚构处罚）
- `ont06_appendix_v1.xlsx` / `ont06_appendix_v2.xlsx`（工作表 `逾期明细`，固定单元格）
- `fixture-versions.json`（版本、生效日、sha256、页码/条款/单元格定位）

## 6. 复跑命令

```bash
cd backend
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_ont06_fixture_truth.py \
  app/tests/integration/test_v14_ont06_fixture_scope.py \
  app/tests/integration/test_v14_ont06_readonly.py \
  app/tests/integration/test_v14_ont06_cache_revocation.py
```

⚠️ 同机多条线共用测试 PG ⇒ **必须**经 `/tmp/qa_pytest_lock.py` 串行执行。
