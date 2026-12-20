# V1.4 缺口修复线 2 · 设计（design）

> 原则：**复用既有绑定机制与既有错误约定**；绑定判不出的口径 **fail-closed**（不猜）；
> 候选与发布**分离**；本包**不代签、不代发布**；不顺手重构、不扩张到未登记缺口。

---

## 1. `UNIT_GROUPING`（单位隔离）

### 1.1 能力判定（**单份**实现）

新增 `backend/app/services/procurement_unit_capability.py`：

```python
UNIT_PROPERTY_CANDIDATES = ("UNIT", "UNIT_CODE", "MEASURE_UNIT",
                             "MEASURE_UNIT_CODE", "QTY_UNIT", "PO_UNIT")

@dataclass(frozen=True, slots=True)
class UnitCapability:
    unitProperty: str          # 选中的本体属性名（两侧同名才允许连接）
    orderUnitColumn: str       # 订单行侧物理列
    receiptUnitColumn: str | None  # 收货行侧物理列（None = 按标准单位计）

def resolveUnitCapability(orderBinding, receiptBinding) -> UnitCapability
```

判定规则（与 ONT-04 的组织键 / 状态键判定同构）：

| 情形 | 结果 |
|---|---|
| 订单行绑定**无**单位属性 | `UnitCapabilityUnavailable(reason=BINDING_MISSING_UNIT)` ⇒ **fail-closed** |
| 收货行绑定有单位属性但**名字不同** | `reason=BINDING_UNIT_KEY_MISMATCH` ⇒ fail-closed（连接口径不一致） |
| 收货行绑定**无**单位属性 | 收货量按**标准单位**计（`RCV_QTY_STU` 命名即标准单位）⇒ 允许 |
| 两侧同名单位属性 | 收货聚合同样**按单位分组**，连接条件带单位 ⇒ 「件」的收货量永不抵「吨」 |

异常形状：`UnitCapabilityUnavailable` 直接继承 `ValidationError`（422），
`details.reason` 随响应体透出 ⇒ 前端 / 看板可归类；
ONT-04 面把它转成既有 `InstanceQueryUnavailable`（503 面，原因码同源）。

### 1.2 待到货面（ONT-06 登记缺口所在）

| 位置 | 改动 |
|---|---|
| `PendingDeliveryFilters.unitCapability()` | 纯函数现算（绑定不变 ⇒ 结果不变）；缺单位 ⇒ 抛 |
| `_receiptJoin(..., capability)` | 收货侧有单位属性时：聚合 `groupColumns` 加单位 + 连接条件带单位 |
| `buildPendingDeliverySummarySql` | 汇总**按单位分组**（`GROUP BY UNIT`），一行一个单位 |
| `buildPendingDeliveryBySupplierSql` | `GROUP BY SUPPLIER_CODE, UNIT`（同一供应商的不同单位分列两行） |
| `buildPendingDeliveryLinesSql` | 明细行带 `UNIT` |
| `_assemblePendingData` / `_summaryByUnit` | 汇总装配：**计数**（行数 / 逾期行数 / 脏行数）与单位无关 ⇒ 合计；**数量**只有单一单位贡献时才给总量，多单位 ⇒ `openQty=null` + `mixedUnits=true` + `byUnit` 分桶 |
| `_buildPendingToolResult` | 工具回答文本：多单位时**不给合并总量**（"欠交量按单位分别汇报（件、吨），不提供跨单位合计总量"），供应商 TOP 带单位 |
| `pending_delivery_rows.camelPendingRow` | 明细行加 `unit` |

**语义矩阵**：

| 场景 | 结果 |
|---|---|
| 绑定无单位属性 | 422 + `details.reason=BINDING_MISSING_UNIT`（**不返回任何数量**） |
| 单位全为「件」 | 与既有口径**逐值一致**（`openQty` 不变），额外给 `unit="件"` / `mixedUnits=false` / `byUnit` |
| 单位混「件」/「吨」 | `openQty=null`、`mixedUnits=true`、`byUnit` 两个桶；**没有任何跨单位数字** |
| 数量为 0 的单位桶 | 不算「贡献单位」⇒ 仍是单一单位口径（`openQty` 照给，单位名取有量的那个） |

### 1.3 ONT-04 受控实例 / 指标查询（同口径）

- `resolveInstanceBindingCapabilities` **委托**同一判定 ⇒ 单位能力判定**只有一份**；
- 汇总 SQL 同样 `GROUP BY UNIT`；`_mapSummary` 把多行汇总成
  「计数合计 + 数量不给（多单位时）+ `by_unit` 分桶」；
- `InstanceSummary` 新增 `unit` / `mixed_units` / `by_unit`（**加性**字段，既有字段语义不变）。

### 1.4 种子 fail-fast

`seed_procurement_bindings._assertUnitPropertyBound`：
只对**数量口径类**（`UNIT_REQUIRED_CLASSES = ("DWD_PURCHASE_ORDER_DTL",)`）生效；
缺单位属性 ⇒ `RuntimeError`（点名候选属性名 + 要去本体补哪个属性 + 工具会 422 的原因码）。
⇒ 避免「补录成功但工具一调就 422」的假象（与文件里既有的必需属性闸门同一类问题）。

### 1.5 为什么**没有**新建「单位表」

单位是**本体属性**（`procurement_property_binding` 把类属性映射到物理列），
与组织键 / 状态键**同一套**绑定机制 ⇒ 复用既有权威表，不另立门户（硬约束：不新建第二份权威表）。

---

## 2. 术语字典的候选 / 待审技术底座

### 2.1 状态机与字段（迁移 `0224`）

| 状态 | 含义 | 进 prompt？ |
|---|---|---|
| `PENDING_REVIEW` | 候选已提交，**待授权确认** | ❌ |
| `APPROVED` | 已确认并在生效窗口内 | ✅ |
| `REJECTED` | 被拒 | ❌ |
| `SUPERSEDED` | 被新版本顶替（历史版本，可回滚） | ❌ |

字段：`version`（版本号）、`effective_from` / `effective_to`（生效窗口）、
`evaluation_ref`（**评测编号**）、`submitted_by/at`（候选提交留痕）、
`reviewed_by/at` + `review_note`（授权确认留痕）、`superseded_by_id`（顶替链）。

唯一键：`uq_term_dictionary_term` → `uq_term_dictionary_term_version (term, version)`
⇒ **回滚必须有历史版本可回**（同一术语的多版本并存）。
存量行 `status=APPROVED` / `version=1` ⇒ **旧数据兼容、零数据改写、旧语义不变**。

> ⚠️ **迁移号编排**：0222 归 P1-08（PR #270）、0223 归接线消费线 ⇒ 本包用 **0224**
> （`down_revision="0223"`）；合并后链 `0224 → 0223 → 0222 → 0221`（单 head）。
> ⇒ **前置条件**：那两条线先合入 main，本分支 rebase 后再跑全套。

### 2.2 候选隔离（**结构性**，不靠开关）

`buildDictionaryText` 的数据来源从「全部词条」改为
`listPublishedTerms`（`status=APPROVED` **且** 在生效窗口内）⇒
**候选在确认前不可能进 prompt**（不是「默认关」，是「根本没有这条路径」）。

读口同步收窄：`listTerms` 只返回**已发布**词条 ⇒
`GET /term-dictionary` 对普通用户的语义**不变**（看到的就是生效中的词条）；
未确认内容只能从 **admin 限定**的 `GET /term-dictionary/candidates` 看到
（沿用本仓既有约定：含候选的读视图限 admin，普通用户不得当结论）。

### 2.3 确认入口：留好但**默认不开放**

| 动作 | 门控 | 说明 |
|---|---|---|
| `POST /term-dictionary/candidates` | `requireAdmin` | 提交候选（与既有写门禁一致） |
| `GET /term-dictionary/candidates?status=` | `requireAdmin` | 待审队列 / 历史（按状态过滤） |
| `POST /term-dictionary/{id}/confirm` | `requireAdmin` **且** `ENABLE_TERM_DICTIONARY_REVIEW`（默认关） | 授权确认 ⇒ 生效；**必须**绑定 `evaluationRef` |
| `POST /term-dictionary/{id}/reject` | 同上 | 拒绝候选 |
| `POST /term-dictionary/rollback` | 同上 | 回滚到上一**已发布**版本 |

开关**运行期**判定（服务层 `reviewEnabled()` 读 `getSettings()`），
而不是「启动期不注册路由」：评审开关需要**运行期**可开可关（测试与演练都要），
且「入口留好但默认不开放」本身就是任务书要求。
关闭时返回 422 + `ENABLE_TERM_DICTIONARY_REVIEW` 文案（**响亮**，不是静默 no-op）。

### 2.4 版本 / 生效日 / 回滚

- 提交候选 ⇒ `version = 该术语当前最大版本 + 1`；
- 确认候选 ⇒ 旧生效版本置 `SUPERSEDED`（`effective_to=now`，`superseded_by_id=新版本`），
  新版本置 `APPROVED`（`effective_from=now`）；
- 回滚 ⇒ 当前版本置 `SUPERSEDED`，**上一已发布版本**恢复 `APPROVED`
  （未发布 / 被拒的版本**不能**被回滚顶上 ⇒ 否则等于让未确认内容生效）。

### 2.5 既有 admin 直写路径：**语义不变**

`POST /api/v1/term-dictionary` 仍然是「建了就生效」（`status=APPROVED`），
返回形状只**加**了治理字段。是否把它降级为「建了也要审」= **治理裁决**（待裁决 D2），
本包**不擅自改变**既有写入口的行为。

### 2.6 明确**不做**的事

- 不代签 / 不代发布：确认入口默认关闭，且**没有任何自动确认路径**；
- 不创建 ONT-06 建议的那条候选（「逾交未交齐」）：它需要 P1-09 批准与授权人确认
  ⇒ 只把口径示例写进归档（`candidate-template.json`），**不进库、不进 prompt**；
- 不代替 G1/G2/G3，不把模拟结果计入 G3，未知一律写 `unknown` 不写 0；
- 不改 `term_dictionary` 之外的表（不新建第二份权威表）。

---

## 3. 边界与未知

- **生产侧**：本体是否已有单位属性、收货量是否真按标准单位、生产绑定现状 ⇒ **unknown**
  （不写 0）。查询层 fail-closed + 种子 fail-fast ⇒ 缺就是缺，不会静默算错。
- **本包未部署、未连生产、未写生产任何行**；未推送、未开 PR、未合并。
- **并行线冲突**：与缺口修复线 1 同基线并行，两侧改了同名文件 ⇒ 合并需人工解冲突
  （解法：`tasks.md` §4 + `rollback.md` §4）。
