# P0-09 B4（= T01）资产标识统一 — 历史 / 敏感路径按完整资产键判定

任务书 T01：

> 比较 data_asset_key、data_permission_resolver、sensitive_access_gate 和
> session_access_revalidation。**定位完整资产键被降为裸表名的位置**。复用现有
> 解析器，保持数据源、库、Schema/Owner、类型及名称语义。
>
> 必须交付的验证依据：同名异 Schema 授权差异、**缺失资产依赖的处理**、行列
> 收窄后的回放结果。

## 结论先行

- 判定核心（`resolveAssetDecision`）本来就按完整键判定，且有 C01 用例；
- **历史路径**把键降成了裸名：
  - `sensitive_access_gate._assertAssetModeStillAllowed` 把授权键解析出 `name`
    再 `.upper()` 比较；
  - `session_access_revalidation._sqlTablesNoLongerAllowed` 用
    `extractReferencedTables`（裸名）提交复核。
- 后果（RED 实测）：只授权 `PURCHASE.ORDER_DETAIL` 的用户，历史回放里
  **`FINANCE.ORDER_DETAIL` 的旧回答照常返回正文**（J01 失败）。
- 修复后：历史 / 交付路径与执行路径共用同一份解析（目录 + defaultOwnerFor +
  `_resolveRef`），完整键逐字段比对；多步快照（顶层 `sql=NULL`）也逐步复核。

## 变更清单

| 文件 | 内容 |
|---|---|
| `backend/app/services/data_permission_resolver.py` | 新增 `AssetReferenceUnresolved`、`resolveReferencedAssets()`、共享 `_resolveRefs()`（执行判定与历史复核**同一份**引用解析）；目录读失败才 503，空目录 / 解析失败 / 引用歧义 ⇒ 可隔离信号 |
| `backend/app/services/sensitive_access_gate.py` | `requiredAssets` 完整键契约；asset 模式收到裸名 / legacy 收到资产键 ⇒ 503（口径不混用）；声明依赖却缺数据源/主体 ⇒ 503；资产拒绝的明细只进服务端日志；`_assetModeOf` 公开为 `assetModeOf` |
| `backend/app/services/session_access_revalidation.py` | 按数据源口径分流：asset ⇒ 完整键 + 多步快照逐步复核 + 请求级目录缓存；legacy 逐字不变；`table_acl_enabled=false` 与执行层同序（不隔离） |
| `backend/app/tests/integration/test_p0_09_t01_asset_key_gate.py` | 13 条验收（J01 / 逐条隔离 / 多步快照 / 口径不混用 / 缺身份 / 空目录 / 不可解析 / 目录只加载一次 / ACL 关闭 / 口径归一一致性） |

## 有意没做的事（记录为残余，不是遗漏）

- **视图基表展开**：`AssetCatalog.viewDependencies` 没有写入方（内省只产出
  表/列）⇒ `_resolveRef` 的展开分支是死代码，执行路径**同样如此**。本批只
  如实复用，不声称已生效；补齐需在内省侧产出依赖，另立项。
- **行列收窄后的回放**：没有执行期策略指纹（`policy_fingerprint` 等依赖字段），
  无法判断「旧结果是在更宽的行/列范围下算出来的」。留给 **B6（P1-03 依赖字段
  冻结）**；届时有指纹才能按「旧指纹 ≠ 当前策略」隔离。
- **无表引用的 SQL**（`SELECT 1` / 纯函数）：执行层与历史层同样看不到表 ⇒
  不隔离（与执行一致）。属存量盲区。
- **legacy 模式**：逐字不变（任务书要求灰度/回滚只切列值）。

## 工作包信息

```
工作包  P0-09 T01 资产标识统一
基线     feat/p009-b3-t03（含 B3/B1/B2 三提交 + 一条本地 docs 提交）
验证     test_p0_09_t01_asset_key_gate.py 13 passed；回归 10 套件全绿（见 verification.md）
迁移     无
```
