# R1 操作方法 · 生产采购「待到货」状态键补全（数仓 → 本体 → 绑定 → 收口）

> 日期：2027-01-02　｜　适用环境：生产（5433 `qa_metadata` + THBI 业务库）
> 前置：R3 已上线（状态键缺失时**降级放行**并显式标注「未排除已关闭/取消行」）；本文件是**回到严格模式**的路径。
> 纪律：每步「停下条件」不满足即停；不代签业务口径；5433 写入需**用户明确授权 + 当日备份**。

## 0　现状事实（2027-01-02 实测，来源：5433 只读查询 + THBI schema 快照）

| 事实 | 值 | 影响 |
|---|---|---|
| 订单行本体类 | `DWD_PURCHASE_ORDER_DTL`（class_id=**19**），属性 30 个 | 属性名/物理列一一对应，`source_column` 全部非空 |
| 订单行**物理表**列数 | **35** 列，逐列核对**无任何状态/关闭列** | 闸门要求的 `LINE_STATUS/ORDER_STATUS/STATUS_CODE/ORDER_LINE_STATUS` 在该表**不存在** ⇒ 单纯"补绑定"无解，必须先有物理列 |
| 物理表未入本体的 5 列 | `REQUIRED_DELIVERY_DATE, IS_FUTURES, IS_OUTSUPPLIER, ORDER_CONFIRM_NO, EXTRACT_TIME` | 说明本体是某时点快照，增列后需刷新 schema |
| 已确认源绑定 | id=**5**（class 19 / ds 1 / THBI / DWD_PURCHASE_ORDER_DTL / BASE），属性绑定 **30** 条，`confirmed_by=m1-b-confirm` | **已确认 ⇒ 属性集合已冻结** ⇒ 不能直接加属性绑定 |
| 收货源绑定 | id=**3**，属性绑定 **41** 条（含 `COM_CODE`→`COM_COM`） | 组织键口径已闭合（本次 422 只剩 STATUS 一项） |
| 订单绑定里的组织键 | `COM_CODE`→`COM_CODE` 已绑定 | 同名同口径 ⇒ 组织键判定通过 |
| 唯一索引 | `uq_procurement_source_binding_active (class_id, datasource_id, schema_name, source_table, binding_role) WHERE valid_to IS NULL` | 失效旧绑定后**同键位可新建**（partial unique index） |
| 关闭态判定字面量 | `CLOSED_STATUS_VALUES = ('CLOSED','CLOSE','CANCELLED','CANCELED','已关闭')`，比较式 `UPPER(col) NOT IN (...)`，**NULL 视为未关闭** | ⚠ **值域必须落在这个集合里**，否则绑上了也排不掉关闭行（见 Step 1.3） |
| 关闭标志的真实位置 | `DWD_PURCHASE_ORDER_EXEC_DTL.PO_CLOSE_FLAG`（订单关闭否）、`PO_LINE_CLOSE_FLAG`（订单是否关闭）——**另一张表**，该表**无组织键**（无 COM_CODE 等） | 不能直接当订单行绑定列（SQL 的 FROM 只取订单行表；resolver 也按类映射列）⇒ 只能"下沉到订单行表" |
| 关联键 | EXEC_DTL 有 `PO_NO` + `PO_LINE_NO`（与订单行表同粒度） | 数仓可在 DWD 视图上按 `PO_NO+PO_LINE_NO` 取该标志下沉 |

## 1　Step 1 — 业务口径签字（**业务负责人 + 数仓**，我方不代签）

必须书面确认 3 件事，缺一不得进入 Step 2：

1. **「关闭行」的业务定义**：订单行处于什么状态算"关闭/取消"，从哪个上游字段取（ERP 行状态？`PO_LINE_CLOSE_FLAG`？）。
2. **值域映射**：闸门只认 `CLOSED / CLOSE / CANCELLED / CANCELED / 已关闭`（大小写归一，NULL 视为未关闭）。若上游给的是 `Y/N`、`1/0`、`正常/关闭` 等 ⇒ **必须做一次映射**（推荐在 DWD 视图里 `CASE` 成 `CLOSED`/`CANCELLED`/`OPEN`），或在另立开发包里扩展 `CLOSED_STATUS_VALUES`（那是代码改动，需重新评审）。
3. **取值覆盖范围**：历史数据是否回填（建议至少回填近 N 个月，否则老订单永远算"未关闭"）。

> 签字落点：`Harness/changes/2027-01-03-procurement-status-r3-r1/summary.md` 的「R1 口径签字」表（责任人/日期/范围/依据/到期/复测）。

## 2　Step 2 — 数仓侧：在订单行表补一列（**数仓/数据团队执行**）

### 2.1 目标
在 THBI 的 `DWD_PURCHASE_ORDER_DTL`（视图或物化表，随现状）上**增一列**订单行状态，例如 `PO_LINE_STATUS`。

### 2.2 取值来源（三选一，按可行性排序）
- **A（推荐）**：从 `DWD_PURCHASE_ORDER_EXEC_DTL.PO_LINE_CLOSE_FLAG` 按 `PO_NO + PO_LINE_NO` 关联下沉，再按签字口径 `CASE` 成 `CLOSED` / `CANCELLED` / `OPEN`（或 `NULL`=未关闭）。
- **B**：从 ERP 订单行状态字段直接取，同上做值域映射。
- **C**：若上游本来就有一个"订单行状态"标准字段，直接映射。

### 2.3 交付给数仓的口径说明（可直接转给他们）
```
目标表：THBI.DWD_PURCHASE_ORDER_DTL
新增列：PO_LINE_STATUS  VARCHAR2(32)   -- 名字可自定，但值域必须满足下述
值域：  'CLOSED'   -- 已关闭
        'CANCELLED'-- 已取消
        'OPEN'     -- 未关闭（也允许 NULL）
        其余值请统一映射到上面三类，不要留 'Y'/'N'/'1'/'0'
粒度：  一行一订单行（与 PO_NO + PO_LINE_NO 对齐）
回填：  近 12 个月历史数据
验收：  SELECT PO_LINE_STATUS, COUNT(*) FROM ... GROUP BY PO_LINE_STATUS;
        （结果只应出现 OPEN/CLOSED/CANCELLED/NULL 四类）
```

### 2.4 停下条件
- 数仓反馈「该列已存在且值域已符合」⇒ 跳过 Step 2，直接 Step 3。
- 数仓反馈「无法加列 / 无此上游字段」⇒ **停**，回到 Step 1 讨论替代口径（如改用 `VALIDATION_STATUS` 的**订单头**状态，属行级语义变化，需重新评审）。

### 2.5 刷新 schema 快照（我方，Step 3 之前）
本体属性依赖 `ontology_property.source_column`，而属性发现依赖 schema 快照（`schema_cache`）。
- 刷新方式：走既有的**本体发现/快照**流程（`/api/v1/ontology/discovery/sources` → `snapshots` → `runs`，或既有 seed/采集脚本）——**不要手写 SQL 改 `schema_cache`**。
- 验证（只读）：新列出现在 `schema_cache` 的 THBI 表列清单里。

## 3　Step 3 — 本体侧：给订单行类加一个状态属性（我方，admin）

- 接口：`POST /api/v1/ontology/properties`（admin-only）；或本体属性管理页「新增属性」。
- 参数：

| 字段 | 值 | 说明 |
|---|---|---|
| `class_id` | **19** | `DWD_PURCHASE_ORDER_DTL` |
| `property_name` | **`ORDER_STATUS`** | ⚠ **必须落在闸门候选名单内**：`LINE_STATUS` / `ORDER_STATUS` / `STATUS_CODE` / `ORDER_LINE_STATUS`。闸门按**属性名**匹配，不是物理列名 |
| `property_alias` | 「订单行状态」 | 中文名（本体属性页必填语义） |
| `source_column` | Step 2 的**物理列名**（如 `PO_LINE_STATUS`） | 属性↔物理列映射；绑定时还会用它生成属性绑定 |
| `data_type` | `STRING` | |
| `unit` | 留空 | |

- 停下条件：`source_column` 留空 ⇒ 该属性**无法绑定**（绑定会失败）；必须填。
- 注意：`ontology_property` 有唯一约束 `uq_class_property (class_id, property_name)` ⇒ 属性名不能与既有 30 个属性重名。

## 4　Step 4 — 绑定侧：重建订单行源绑定（我方，admin）

**为什么不能直接加属性**：已确认源绑定的**属性集合已冻结**（`ProcurementBindingService._assertParentEditable`：父已确认 ⇒ 禁止改子集合）。所以必须"失效 → 重建 → 逐条确认 → 确认源绑定"。

### 4.1 方式 A（推荐，走既有脚本，属性最全）
```bash
# ① 失效旧源绑定（连带其 30 条属性绑定级联失效，历史行保留可追溯）
#    接口：POST /api/v1/procurement-bindings/5/expire   （admin-only）
#    ⚠ 唯一索引是 partial(valid_to IS NULL) ⇒ 失效后同键位可新建

# ② 重建（幂等脚本；会为该类绑定**所有 source_column 非空**的属性 ⇒ 含新加的 ORDER_STATUS）
cd backend && python -m scripts.seed_procurement_bindings
#    预期输出：DWD_PURCHASE_ORDER_DTL → 新建（其余类「已存在且已确认」）
#    ⚠ 脚本末尾会做「查询口径必需属性」终态校验 ⇒ 状态组命中后才不抛错
```
### 4.2 方式 B（纯 API 手工，适合不想跑脚本时）
```bash
# ① POST /api/v1/procurement-bindings        {class_id:19, datasource_id:1, schema_name:"THBI",
#                                             source_table:"DWD_PURCHASE_ORDER_DTL", binding_role:"BASE"}
# ② 对该类全部 31 个属性（含新 ORDER_STATUS）逐个 POST /api/v1/procurement-bindings/{id}/properties
#      {property_id, source_column, key_ordinal}
#      key_ordinal：仅主键属性给序号，且**从 1 起连续**（该类 3 个主键属性）
# ③ 逐个 POST .../properties/{propertyBindingId}/confirm
# ④ POST /api/v1/procurement-bindings/{id}/confirm
```

### 4.3 回滚（Step 4 后、Step 5 前发现问题时）
1. **首选**：把 `system_config.PROCUREMENT_STATUS_FILTER_MODE` 改回 `relaxed` ⇒ 立即回到 R3 行为，**无需发版**。
2. **彻底回退绑定**：失效新建的源绑定 → 再跑 `seed_procurement_bindings` 重建。
   ⚠ **陷阱**：seed 会绑定该类**所有 `source_column` 非空**的属性 ⇒ 若 Step 3 加的 `ORDER_STATUS` 属性仍在本体上，重建会**再次绑上它**。要彻底回退 ⇒ 先把该本体属性删除/失效（或把它的 `source_column` 置空），再重建。

### 4.4 停下条件
- `seed_procurement_bindings` 仍报「缺少查询口径必需属性（候选之一）：['LINE_STATUS','ORDER_STATUS',...]」⇒ **停**：说明属性没绑上（Step 3 的 `source_column` 空？属性名不在候选名单？绑定没确认？）——不要反复重跑脚本。

## 5　Step 5 — 验证（**关键：不只看 422 消失**）

```bash
# ① 闸门自检：不再 422
curl -s -o /dev/null -w "%{http_code}\n" \
  "http://127.0.0.1:8000/api/v1/procurement/pending-delivery/lines?monthsBack=12&minOverdueDays=0&offset=0&limit=20" \
  -H "Authorization: Bearer <管理员 token>"

# ② 口径核对（R3 放宽期 vs 现在的 summary 数字）
#    未交量/逾期量应当**下降或持平**；完全不变 ⇒ 值域没匹配上 ⇒ 回 Step 2.3
# ③ 抽查：对一张已知关闭订单，确认它**不再**出现在逾期行里

# ④ 启动日志不再出现「采购本体绑定 seed 失败」
docker logs qa-backend --since 10m 2>&1 | grep -E "采购本体绑定 seed|ERROR" | head
```

## 6　Step 6 — 收口：关闭 R3 放宽开关

- `system_config` 行 `PROCUREMENT_STATUS_FILTER_MODE` 改为 `strict`（admin UI「系统参数」页改值，或 SQL UPDATE —— 后者要写审计，优先走 UI/接口 `PUT /api/v1/admin/system-config`）。
- 验证：开关生效**无需重启**（按请求读取）；复测上面的 ① ④ 仍为 200 / 无 ERROR。
- 观察期：建议 `strict` 保持 ≥ 1 个发布周期，再评估是否关闭 R3 代码路径。

## 7　责任与风险速查

| 步骤 | 责任方 | 风险 |
|---|---|---|
| 1 口径签字 | 业务负责人 + 数仓 | 不签字 ⇒ 数字口径无依据，R1 不得开工 |
| 2 增列 + 值域映射 | 数仓 | 值域不匹配 ⇒ 绑上了仍排不掉关闭行（Step 5.② 才能发现） |
| 3 本体加属性 | 我方 admin | `property_name` 不在候选名单 ⇒ 闸门认不出 |
| 4 重建绑定 | 我方 admin | 旧绑定失效后重建失败 ⇒ 期间该面不可用（用 R3 开关兜底） |
| 5 验证 | 我方 | 只看 422 消失会漏掉"值域不对" |
| 6 收口 | 我方 | 切 strict 后若值域仍不对 ⇒ 重新 422（此时 R3 已关 ⇒ 用户端报错；故 Step 5.② 必须先过） |
