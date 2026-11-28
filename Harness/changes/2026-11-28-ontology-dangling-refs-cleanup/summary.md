# 2026-11-28 · 本体悬空引用清理（指向「THBI 里不存在」的表）

## 一句话

本体里有 **8 个类**把 `source_table` 指向 **THBI 里根本不存在的 8 张表**，其中 2 个还有
**有效绑定**指向不存在的表 ⇒ 解析时被 fail-closed 跳过（不报错、查不出数）。
本次：**退役 2 条悬空绑定 + 把 8 个类的 `source_table` 清成 NULL**（本体结构一行未动）。

## 背景：怎么发现表「不存在」

THBI 是 Oracle，表清单用 **Oracle 内省**拿（`all_tables`/`all_tab_columns`），
不能拿 PG 的 `information_schema.tables` 判断 —— 那是**元数据库自己**的 PG 表。
本次的 210 张表清单来自备份工具的结构导出（`scripts/backup_oracle_schema.py --structure-only`）。

⚠️ 用 PG 侧 `information_schema` 去核对「Oracle 表存不存在」会得到**全部都不存在**的假结论。

## 受影响的 8 张表（THBI 里都没有）

| 表名 | class id | class 名 | 处置前的状态 |
|---|---|---|---|
| `DWD_PURCHASE_ORDER_LINE` | 20 | DWD_PURCHASE_ORDER_LINE | 类已退役（2026-11-25）；**绑定 id=6 仍有效** |
| `DWD_PURCHASE_REQUISITION_LINE` | 22 | DWD_PURCHASE_REQUISITION_LINE | 类已退役（2026-11-25）；**绑定 id=7 仍有效** |
| `DWD_GOODS_RECEIPT_LINE` | 14 | DWD_GOODS_RECEIPT_LINE | 类已退役，无绑定 |
| `DWD_PURCHASE_INVOICE_LINE` | 17 | DWD_PURCHASE_INVOICE_LINE | 类已退役，无绑定 |
| `DWD_ASSET_LEDGER` | 56 | 资产台账（Master） | 活类，无绑定 |
| `DIM_ASSET_CATEGORY` | 57 | 资产类别（Reference） | 活类，无绑定 |
| `ADS_COST_REDUCE_MONTHLY` | 78 | ADS_COST_REDUCE_MONTHLY | 活类，无绑定 |
| `ADS_PO_COMPLETE_RATE_PROD` | 79 | ADS_PO_COMPLETE_RATE_PROD | 活类，无绑定 |

**根因**：这 4 个活类**一条绑定都没有**（`procurement_source_binding` / `procurement_property_binding`
都查不到）⇒ 它们从未真正参与解析，`source_table` 只是一句**过时声明**，
只会误导「语义检索回填」与「CSV 清单按表名反解类 id」两处。

## 处置

1. **退役 2 条悬空绑定**（软删除，`valid_to = now()`）：它们的类 2026-11-25 已退役，
   绑定却漏退役 ⇒ 补上。**不硬删**：`procurement_source_binding.class_id` 上是
   `ON DELETE RESTRICT`，硬删类会被挡住，且会牵连本体结构。
2. **把 8 个类的 `source_table` 清成 NULL**：让「没有任何地方指向一张不存在的表」成立。

### 明确**没有**做的事（以及为什么）

- **没有硬删这 2 个类**：它们挂着 52 条 `ontology_property`、23 条 `ontology_join`、
  16 个 `coverage_cell`、2 个 `business_object`；`ontology_property.class_id` 的 FK 也是 RESTRICT
  ⇒ 硬删要么失败、要么把本体结构一起塌掉。它们**本来已是软删除态**（`valid_to` 已置），
  把漏退役的绑定一并退役就已经干净了。
- **没有删属性/关系/覆盖格**：那些是本体内容，不是悬空引用。
- **没有动 `ontology_class` 行本身**（只清了 `source_table` 一个字段）。

## 影响面

`source_table` 只有两处消费者，都**对 NULL 安全**：
- `backend/app/api/v1/ontology.py`（`_ClassIndex.add`：`if sourceTable:` 守卫）——
  CSV 清单仍可按 **类名**反解，只是不能再按那 8 张表名反解；
- `backend/app/api/v1/research.py`（`tableById` → `or ""`）—— 检索回填少一个表名提示。

`resolveBinding()` 走的是 `procurement_source_binding`，与本次改动无关 ⇒ **解析行为不变**。

## 生产执行 SQL（生产元数据库另有一份，需单独跑）

生产机上的 PG 与本地**不是同一份数据** ⇒ 上面的 UPDATE 在生产要再跑一次。
先**查**（确认生产的行 id 与本地一致），再**改**：

```sql
-- ① 先查：生产上这 8 张表 / 2 条绑定是不是同样状态
SELECT b.id, b.class_id, c.class_name, b.source_table, b.datasource_id, b.schema_name,
       (b.valid_to IS NULL) AS active
FROM procurement_source_binding b JOIN ontology_class c ON c.id = b.class_id
WHERE b.source_table IN ('DWD_PURCHASE_ORDER_LINE','DWD_PURCHASE_REQUISITION_LINE')
ORDER BY b.id;

SELECT c.id, c.class_name, c.source_table, (c.valid_to IS NULL) AS active
FROM ontology_class c
WHERE c.source_table IN ('ADS_COST_REDUCE_MONTHLY','ADS_PO_COMPLEUTE_RATE_PROD','DIM_ASSET_CATEGORY',
                         'DWD_ASSET_LEDGER','DWD_GOODS_RECEIPT_LINE','DWD_PURCHASE_INVOICE_LINE',
                         'DWD_PURCHASE_ORDER_LINE','DWD_PURCHASE_REQUISITION_LINE')
ORDER BY c.id;

-- ② 再改（一个事务）
BEGIN;
UPDATE procurement_source_binding
SET valid_to = now(), updated_time = now()
WHERE valid_to IS NULL
  AND source_table IN ('DWD_PURCHASE_ORDER_LINE','DWD_PURCHASE_REQUISITION_LINE');

UPDATE ontology_class
SET source_table = NULL, updated_time = now()
WHERE source_table IN ('ADS_COST_REDUCE_MONTHLY','ADS_PO_COMPLETE_RATE_PROD','DIM_ASSET_CATEGORY',
                       'DWD_ASSET_LEDGER','DWD_GOODS_RECEIPT_LINE','DWD_PURCHASE_INVOICE_LINE',
                       'DWD_PURCHASE_ORDER_LINE','DWD_PURCHASE_REQUISITION_LINE');
COMMIT;
```

⚠️ **不要用 class id / binding id 硬编码**（生产的 id 未必与本地一致）⇒ 上面的 SQL
按 `source_table` 匹配，更稳。

## 回滚

本地快照（改动前的行）已存 **`backups/ontology/dangling_refs_before_20261128.txt`**（本地、不入库）。
回滚 SQL：

```sql
BEGIN;
UPDATE ontology_class SET source_table = 'DWD_ASSET_LEDGER' WHERE id = 56;   -- …按快照逐条还原
UPDATE procurement_source_binding SET valid_to = NULL, updated_time = now() WHERE id IN (6,7);
COMMIT;
```

## 验证

本地（`qa_metadata`）改完后：

- 有效绑定里，源表不在 THBI 210 张表清单内的 ⇒ **0 条**；
- 活类里 `source_table` 不在 THBI 清单内且**不是元数据库自己的 PG 表**（`ai_chat_*` / `bill_*` /
  `receipt_finance_bill` / `abarbeitung_order` 这 20 个是**正常的**）⇒ **0 个**；
- 测试库 `qa_metadata_test_mainline` ⇒ 本来就没有这些悬空引用，**无需处理**；
- 本地栈 `health=ok`，后端日志无 ERROR。

## 相关

- [[qa-system-ontology-class-no-datasource-binding]]（类无源绑定必炸）
- [[qa-system-schema-ssot-alignment]]
- `scripts/backup_oracle_schema.py`（THBI 表清单的权威来源：Oracle 内省）
