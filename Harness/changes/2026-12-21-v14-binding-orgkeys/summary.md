
---

## 补记（2026-12-21 · 收尾：两面接线 + 原因码不遮蔽 + 候选名单扩展）

### A. 本包实际交付

| 项 | 内容 |
|---|---|
| **三类能力一次判定** | 新增 `procurement_query_utils.resolveProcurementCapabilities` ⇒ 组织 / 状态 / 来源 / 单位**一次**判定、**全部**缺失原因码一次上报（`missing`），主码仍取判定顺序第一项。**不改任一判定口径**（仍由 `resolveQueryBindingCapabilities` 与 `procurement_unit_capability.resolveUnitCapability` 两份单源给出），只做合并与排序 ⇒ **不建第二份权威判定** |
| **候选名单扩展（关键发现）** | 生产 THBI 本体里**已存在**：`COM_CODE`（公司/组织维度，订单行与收货行**同名**，与 `DIM_FACILITY.LEGCPY_0` 对齐）⇒ 可承担组织键角色；`PO_UOM`（采购单位，订单行与收货行**同名**）⇒ 可承担单位角色 ⇒ **两侧同名天然满足判定约束** ⇒ **本体侧可能不需要新建属性**（仍需业务确认哪一列是采购口径，见下） |
| **候选顺序敏感** | 新增候选名放在既有名**之后**（`COM_CODE` 在 `ORG_CODE` 之后、`PO_UOM` 在 `UNIT` 之后）⇒ 既有绑定（绑 `ORG_CODE` / `UNIT`）解析结果**逐条不变**（有专门用例钉住） |
| **单位码单一来源** | `UNIT_CAPABILITY_REASONS` 由 frozenset 改为**有序元组**（唯一权威定义）⇒ 聚合方的 `CAPABILITY_REASON_ORDER` 由它构造 ⇒ 单位码不在聚合方另抄一遍 |
| **两个面接线** | 待到货工具面（`pending_delivery_sql` / `pending_delivery_query`）与 ONT-04 受控实例查询面（`object_instance_query`）都改用聚合判定 ⇒ 两个面拿到**同一份**缺口清单 |
| **既有错误形状保持** | 待到货面：primary 是**单位**码 ⇒ 仍抛 `UnitCapabilityUnavailable`（422，`details.reason` = 该码，#272 建立的契约）；primary 是组织/状态/来源 ⇒ 仍抛 `BindingResolutionError`（422），**新增** `details.reason` 与 `details.missing` |

### B. 一处回归已修（重要教训）

接线后**催货回查面 6 条红**（`test_procurement_chase_api.py`）：根因是 `pending_delivery_sql._receiptJoin` 的
**兜底路径**（`capabilities` 缺省）也走了聚合判定 ⇒ 把单位要求**扩张**到了催货面与到货跟踪概览
（这两个面按缺口线 2 的 F1 观察项**未登记单位缺口**、应维持既有行为）。
⇒ 修法：`_receiptJoin` 兜底改用**只判组织/状态/来源**的 `_requireQueryCapabilities`；
单位仍是**可选维度**（`unitCapability=None` ⇒ 不带单位列）⇒ **未越界扩张**。
（催货面回查 SQL 与待到货明细的差异因此仍是「差异不止 WHERE」，与缺口线 2 的登记一致。）

### C. 仍待业务裁决（**本包不代签**）

- 收货行同时存在 `PO_UOM`（采购单位）与 `STK_UOM`（库存单位）⇒ **跨侧比较用哪一列属采购口径裁决**
  （本包**不代签**）：若业务确认收货侧比 `PO_UOM`，则两侧同名 ⇒ 直接可用；
- 状态键候选是否需要补生产 THBI 的实际状态列名（本包未擅自加）。

### D. 测试

- **新增** `backend/app/tests/unit/test_v14_binding_orgkeys.py`（14 例，纯函数）：
  一次判定全部上报（缺单位 / 缺组织+单位 / 缺状态+单位 / 四项全缺 / 主码优先级 / message 不重复 reason /
  单位码单一来源）+ 候选顺序敏感（既有 `ORG_CODE`/`UNIT` 解析不变 / `COM_CODE`/`PO_UOM` 可承担角色 /
  两侧不同名报不匹配码 / 候选名单外属性视为未绑）。
- 受影响既有套件（采购口径 / 单位 / ONT-04 / 催货 / 到货跟踪 / 鉴权守卫 / 两态表 等 15 文件）⇒ **199 passed**（207.11s，exit 0）。
- ruff 全绿；`git diff --check` 干净；`alembic heads` 保持 **0225** 单 head（**本包无迁移**）。

---

## 补记 2（2026-12-21 · 采购口径裁决落地：收货侧 = `STK_UOM`）

### A. 业务裁决（已确认，不代签）

**收货行单位属性 = `STK_UOM`（库存单位）**；订单行单位属性 = `PO_UOM`（采购单位）。
⇒ 两侧**属性名不同**（原先的实现要求「同名才连接」）⇒ 必须支持**显式跨侧配对**。

### B. 实现

| 项 | 内容 |
|---|---|
| **候选名单拆分** | 订单侧 `UNIT_PROPERTY_CANDIDATES`（UNIT, PO_UOM, …）／收货侧**独立** `RECEIPT_UNIT_PROPERTY_CANDIDATES`（UNIT, **STK_UOM**, PO_UOM, …）⇒ 收货侧不再先命中「采购单位」`PO_UOM`（口径漂移）。⚠ 收货侧 `STK_UOM` 排在 `PO_UOM` 前（裁决优先库存单位）；`UNIT` 仍排最前 ⇒ 既有夹具解析结果不变 |
| **显式配对表** | `UNIT_ATTRIBUTE_PAIRS = (("PO_UOM", "STK_UOM"),)` ⇒ 声明「订单采购单位 ↔ 收货库存单位 **属同一单位口径**（系数 1，无需换算）」⇒ 命中即允许按单位分组抵减。**未**在配对表里的跨侧不同名组合 ⇒ 仍 fail-closed（`BINDING_UNIT_KEY_MISMATCH`）⇒ 不猜、不静默跨单位抵减 |
| **能力对象补字段** | `UnitCapability.receiptUnitProperty`（收货侧**属性名**）⇒ 两侧可不同名 |

### C. ⭐ 修掉一处**被夹具掩盖的假绿**（真实缺陷）

`pending_delivery_sql._receiptJoin` 的单位 JOIN 条件此前是：

```python
f" AND R.{unit.unitProperty} = O.{unit.orderUnitColumn}"   # ❌ 左侧用【订单侧属性名】当收货表列名
```

⇒ 属性名 ≠ 物理列名时（生产：本体属性 `UNIT` → 物理列 `PO_UOM`）会生成**不存在的列** ⇒ SQL 直接报错；
**夹具里属性名恰好 == 列名**（`UNIT: "UNIT"`）⇒ 一直绿 ⇒ **假绿**。

⇒ 修为两侧各用各自的物理列：`R.{unit.receiptUnitColumn} = O.{unit.orderUnitColumn}`。

### D. 测试

- **新增/更新** `backend/app/tests/unit/test_v14_binding_orgkeys.py`（**17** 例）：
  一次判定全部上报（缺单位 / 缺组织+单位 / 缺状态+单位 / 四类全缺 / 主码优先级 / message 不重复 reason /
  单位码单一来源）+ 候选顺序敏感 + **业务裁决配对**（`PO_UOM`↔`STK_UOM` 命中）+ **收货侧优先 `STK_UOM`**
  + 未配对的跨侧不同名仍 fail-closed + 候选名单外属性视为未绑。
- 受影响既有套件（17 文件）⇒ **208 passed**（220.72s，exit 0）。
- ruff 全绿；`git diff --check` 干净；`alembic heads` = **0225** 单 head（本包无迁移）。

### E. 业务裁决闭环（2026-12-21 已确认）

- ✅ **收货侧单位属性 = `STK_UOM`**（库存单位）；订单侧 = `PO_UOM`（采购单位）⇒ 配对表已落地。
- ✅ **「暂时不需要尺度换算」**（业务确认）⇒ 配对按**同一口径、系数 1** 成立 ⇒ 本包口径**闭环**。
  （若日后确认采购单位与库存单位**尺度不同**（如 吨 ↔ 千克），需另加**换算机制** —— 属新工作项。）
- ⚠️ **状态键：业务裁决「暂不动」** ⇒ **接受现状**：生产绑定不带状态键 ⇒
  待到货 / ONT-04 汇总对该绑定 **fail-closed**（422 `BINDING_MISSING_STATUS` / ONT-04 503 `UNAVAILABLE`）
  ⇒ **采购只读面在生产暂不启用**（有意的安全行为，非缺陷）；启用前需先确认状态键的本体属性名/列名。
- ⚠️ 生产 THBI 的**实际属性/列名**本机无法复核 ⇒ 标 `unknown`（不影响上述口径实现）。

---

## 补记 3（2026-12-21 · 修「单位错抢在 ACL 之前」的顺序回归）

### A. 回归现象

CI 的 `Backend / integration shard 1` 红在
`app/tests/integration/test_table_acl_end_to_end.py::test_deterministic_pending_delivery_denied_with_table_name`：
期望 **403 `TABLE_ACCESS_DENIED`**（引用禁表 ⇒ 越权拒绝），实际得到 **422 `BINDING_MISSING_UNIT`**。

### B. 根因（顺序语义）

本包一度把**单位判定提到入口**（聚合判定一次判全）⇒ 执行顺序变成
「入口能力（含单位）→ 表 ACL 守卫 → builder」⇒ **单位错抢在 ACL 之前**
⇒ 破坏了**「权限边界优先」**的安全语义：表都无权访问时，应报 **403 越权**，而不是 422 口径缺失。

### C. 修法（保住安全优先级 + 保留「一次报全」）

| 位置 | 改动 |
|---|---|
| `procurement_unit_capability.probeUnitGaps`（新） | **探测**单位缺口，**不抛** ⇒ 可在别处失败时附带 |
| `procurement_query_utils.resolveQueryBindingCapabilities` | 组织/状态/来源缺失时，把**单位缺口一并附上**（`details.missing` 含两项）⇒ **补录方一次看全**，但**不抢先抛单位错** |
| 待到货入口（`pending_delivery_query`） | 恢复「只判组织/状态/来源」⇒ 单位判定仍由 **builder** 抛（ACL 之后） |
| ONT-04 面（`object_instance_query`） | 同样恢复**两段判定**（先组织/状态/来源、后单位） |

⇒ 最终顺序：**入口能力（组织/状态/来源；单位缺口附带）→ 表 ACL 守卫(403) → 单位判定(builder)**，
既保住权限边界优先，又让补录方一次看到全部缺口。

### D. 测试

- 新增 `test_unit_gap_is_attached_without_preempting_acl`（钉住「附带但不抢先」）。
- `test_v14_binding_orgkeys.py` ⇒ **18 例**；受影响既有 **18 个文件**（含 `test_table_acl_end_to_end.py`）⇒ **218 passed**（216.16s，exit 0）。
- ruff 全绿；`git diff --check` 干净；`alembic heads` = **0225** 单 head。
