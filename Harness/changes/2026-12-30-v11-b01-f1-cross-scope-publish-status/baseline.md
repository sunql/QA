# B01-F1 · baseline

## 1. 执行基线

| 项 | 值 |
|---|---|
| 对照主线 | `b8979ad2`（origin/main） |
| 本包提交 | `c19a57d2`（D-B01-01 修复）→ `e7b4fdc2`（CI selective + G1 签认，同 PR #403） |
| PR | #403（分支 `docs/ui-v15-b-after`），**挂起未合并** |
| 采集日期 | 2026-12-30 |

## 2. 修复前的状态（0234 单指针）

- `business_object.published_release_id`（0234）：**单指针**，一个对象只能记「一个」发布。
- `semantic_release` 作用域 = 全局（`domain_code IS NULL`）或某个域；
  `_lockActivesInScope` **只归档同作用域**的 ACTIVE
  ⇒ **全局与各域可以同时**有 ACTIVE 发布覆盖同一对象。
- 写路径 `writePublishPointers`：**后激活者赢**（覆盖写）。
- 归档 `archive()`：**不写指针** ⇒ 指针所指发布变 `ARCHIVED` ⇒
  `derivePublishStatus` 映射为 `ARCHIVED`。

## 3. 缺陷复现（D-B01-01）

**5433 实测（2026-12-30，只读）**：

```
AR / MATERIAL / PO / GR / INVOICE / SUPPLIER
  各被 3 个 ACTIVE 发布同时覆盖：GLOBAL + ASSET + PROCUREMENT
```

**复现路径**（既有回归 `test_domain_and_global_overlap_keeps_last_writer` 已登记）：

1. 全局发布 G 激活（覆盖 X）→ 指针 = G
2. 域发布 D 激活（覆盖 X）→ 指针 = D（**覆盖掉 G**）
3. D 归档 → 指针所指变 `ARCHIVED` → X 派生 `ARCHIVED`
4. **但 G 仍 ACTIVE 且覆盖 X** ⇒ 卡片误显示「已归档」

## 4. 修复前已登记的设计结论（原 B01 包）

- 方案 A / C（读侧或归档时按 `manifest` 成员关系推导）**否决**：
  本仓明令禁用该推导（既会漏也会留）。
- 方案 B2（加一列 `published_domain_release_id`）**被推荐**，
  但前提假设是「最多两个作用域」。
- 本包当时采用**方案 D**：接受现状 + 登记已知限制 + 提交 B2 设计**待授权**。
- 编排约束：同一业务对象**不得**同时被域发布与全局发布覆盖；
  若必须同时覆盖，约定「域发布优先」并在**发布评审显式记录**。

## 5. 授权基线

**缺口 #17**（基线时点）：`publishStatus` 的跨作用域派生语义**未取得业务授权**
（A-01～A-15 无对应条目；A-12 只覆盖业务规则）。
→ **2026-12-30 已解决**：决定书 `decision-publish-semantics.md`，**2/2 已签**（发布负责人 + 业务负责人 孙启琳）。
