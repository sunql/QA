# B01-F1 · design（B1 关系表）

## 1. 范围与边界（先把「不做什么」写死）

**做**：修 D-B01-01 —— 多作用域发布同时覆盖同一对象时的 `publishStatus` 误报。

**不做**：
- ❌ 不改 0234 的列与既有写路径语义（单指针继续写）
- ❌ 不改 `semantic_release` 状态机、不改作用域归档规则
- ❌ 不按 `manifest_json` 成员关系推导或回填（明令禁止）
- ❌ 不改业务规则（A-12）、不改发布流程其它约束
- ❌ 不动 5433（dev/prod 同体库，需授权 + 备份）

## 2. 为什么不是已登记的 B2

原设计推荐 B2（加一列 `published_domain_release_id`），前提是「最多两个作用域」。
**5433 实测三作用域交叠**（GLOBAL + ASSET + PROCUREMENT）⇒ B2 不足：

| 步骤 | B2（一个域列） | 实际应得 |
|---|---|---|
| G / ASSET / PROCUREMENT 都 ACTIVE | 全局列=G，域列=**PROCUREMENT**（覆盖掉 ASSET） | — |
| 归档 PROCUREMENT | 域列→ARCHIVED，全局列→ACTIVE ⇒ PUBLISHED ✓ | PUBLISHED |
| 再归档 G | 全局列→ARCHIVED，域列→ARCHIVED ⇒ **ARCHIVED ✗** | **PUBLISHED**（ASSET 仍 ACTIVE 覆盖它，但已不在任何指针里） |

⇒ **B2 只在「全局 + 至多一个域」时正确。**

## 3. B1 方案

### 3.1 数据模型（迁移 0235）

新增关系表 `business_object_release_publication`：

| 列 | 类型 | 约束 |
|---|---|---|
| `bo_code` | varchar(20) | PK 一部分；FK → `business_object.code` **RESTRICT** |
| `release_id` | bigint | PK 一部分；FK → `semantic_release.id` **RESTRICT** |
| `created_time` | timestamptz | NOT NULL，server_default `now()` |

- 复合主键 `(bo_code, release_id)` ⇒ 同一发布重复激活**幂等**
- 索引 `ix_bo_release_publication_release`（按 release_id 反查）
- **不回填**：存量行恒空 = **未知**（不是「未发布」也不是「已发布」）
- **不改 0234**

### 3.2 写路径

`writePublishPointers` 保持写 0234 单指针，**新增**按 (对象, 发布) 落行：

```
INSERT INTO business_object_release_publication (bo_code, release_id)
VALUES ... ON CONFLICT (bo_code, release_id) DO NOTHING
```

先筛出仍存在的对象（与单指针 rowcount 口径一致：已删对象不计入）。

### 3.3 读路径（**单条 SQL**，保 ≤1 次批查契约）

`UNION ALL`：
1. 关系表覆盖（join `semantic_release` 取 version/status/domain_code）
2. **关系表无覆盖行的对象**回退 0234 存量单指针

⇒ 存量行不会因「关系表空」而把已知状态退化成未知。

### 3.4 派生语义（方案甲）

`_pickCoverage(candidates)` 排序键 `(isActive, isDomain, releaseId)` 取最大：

1. **任一 ACTIVE ⇒ `PUBLISHED`**（多条 ACTIVE 时域优先于全局、再取 releaseId 大者）
2. 否则域优先于全局派生既有映射（`ARCHIVED` / `PENDING` / `DRAFT`）
3. 未知状态字面量 ⇒ `None`（**未知保持未知**，不回落成「已发布」）
4. 无覆盖 ⇒ `PublishInfo()` 全空 ⇒ `null` = **未知**

⚠️ **`null` = 未知、不回落成「已发布」—— 与 0234 口径一致，未变。**

## 4. 连带语义变更（需授权，见缺口 #17）

1. **取消**原编排约束「同一对象不得同时被域发布与全局发布覆盖」
   ⇒ 改为允许并**如实记录**
2. 读侧来源由「单指针」改为「关系表 ∪ 存量单指针回退」
3. C01 卡片契约需 C01/C02 复核

## 5. 取舍

| 方案 | 新增迁移 | 违「不得从 manifest 推导」 | 处理任意多作用域 | 结论 |
|---|---|---|---|---|
| A 读侧回退查 ACTIVE 覆盖 | 否 | **是** | 是 | 否决 |
| B1 关系表 | 是（加表） | 否 | **是** | **采用** |
| B2 加一列域指针 | 是（加列） | 否 | **否**（≤1 域） | 不足 |
| C 归档时重定向指针 | 否 | 是（需读 manifest） | 是 | 否决（语义变更 + 歧义） |
