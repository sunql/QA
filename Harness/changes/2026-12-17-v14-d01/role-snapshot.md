# 角色快照 — 用法说明（→ A01 / D02 / D05 / D07）

> **本包的首批交接物。** V1.4 总控：「首批交接为 **D01 的角色快照**」。
> 下游按**档位（profile）**消费，**不要**按具体角色码或对象数量猜。

## 1. 文件

| 文件 | 形态 | 内容 |
|---|---|---|
| `role-snapshot.json` | JSON（`contract: v14-d01-role-snapshot-v1`） | 权威快照：6 格（2 数据源 × 3 档位） |
| `role-snapshot.csv` | CSV（15 列） | 同一份的表格形态（便于 diff / 表格工具） |

## 2. 怎么重新生成（**可复跑**）

```bash
cd backend
export V14_D01_EVIDENCE_DIR="$PWD/../Harness/changes/2026-12-17-v14-d01"
./run_d01_tests.sh -q app/tests/integration/test_v14_d01_role_snapshot.py
```

`run_d01_tests.sh` 自带隔离环境变量（测试库 5434 / Neo4j 7688 / Milvus `qa_v14d01`）
与**互斥锁**（同机只允许一个 pytest）。未设 `V14_D01_EVIDENCE_DIR` 时
**只断言、不落盘**（测试仍绿）。

## 3. 字段说明

### 3.1 顶层

| 字段 | 含义 |
|---|---|
| `contract` | 契约版本 `v14-d01-role-snapshot-v1` |
| `profiles` | 三个档位的语义说明（**消费入口**） |
| `organizations` | 两个组织 code（`V14_ORG_A` / `V14_ORG_B`） |
| `datasources` | 两个数据源别名 |
| `objects` | 六个业务对象 code |
| `rows` | **6 格快照**（见下） |

### 3.2 每格（`rows[]`）

| 字段 | 含义 | ⚠️ 注意 |
|---|---|---|
| `datasource` | 数据源别名（`v14-d01-thbi-a` / `-b`） | |
| `database` | 库名（`THBI` / `THBI2`） | 同名对象靠这一段区分 |
| `organization` | **隔离上下文**（哪个组织的授权集） | ⚠️ **不是**主体归属 |
| `organizationRedacted` | 组织 code 哈希（`ORG#<8位>`） | 归档用 |
| `profile` | 档位（`full` / `partial` / `none`） | ✅ **下游按这个消费** |
| `roleCodes` | 该格用的角色码 | `full` 档是全局 `admin` |
| `subjectUsername` | 夹具主体名 | |
| `subjectOrganizations` | 主体**实际**的组织归属 | `none` 档恒为 `[]`（见 §4） |
| `fullAccess` | 是否全表授权 | `full` 档 = `true`（admin 旁路） |
| `visibleCodes` / `queryableCodes` / `maintenanceCodes` | 可见 / 可查 / 可维护对象 code | |
| `visibleCount` / `queryableCount` | 计数 | **过滤后**的计数 |
| `grantedAssetKeys` | 有效授权的**完整资产键** | 规范串 `v1:类型:库:owner:名` |
| `grantSources` | **解析来源**：资产键 → 兑现它的主体类型 | ✅ **本轮新增** |
| `policyVersion` | 该数据源上下文的策略版本 | ⚠️ 隔离库实测 0（无基线行），**不代表**生产版本 |

## 4. 档位语义（消费契约）

| profile | 可见 | 可查 | 维护 | 授权来源 | 说明 |
|---|---:|---:|---:|---|---|
| `full` | **6** | 5 | 6 | admin 旁路 | `NCR` 无头类 ⇒ 不可查、仅维护可见 |
| `partial` | **2** | 2 | 0 | USER + ROLE + ORGANIZATION 并集 | `PO` 由 USER **+** ORGANIZATION 共同兑现；`PO_LINE` 由 ROLE 兑现 |
| `none` | **0** | 0 | 0 | 无 | 完全无授权的对照主体 |

⚠️ **`none` 档主体刻意不入任何组织**：组织授权对该组织的**全体成员**生效
⇒ 若把它放进有授权的组织，它会因组织授权而看到对象，「无权档可见 0」就不成立。
⇒ 故 `subjectOrganizations` 为 `[]`，而 `organization` 列仍标出**隔离上下文**。

## 5. 已知边界（消费前必读）

| 边界 | 影响 | 归属 |
|---|---|---|
| 规范键**不含 datasourceId** | 同一 (库, owner, 名) 在两个数据源上**键串相同** ⇒ 隔离靠授权行的 `datasource_id` 列 + 目录上下文 | 既有设计 |
| `roles.code` **全局唯一** | 同角色码跨组织 ⇒ 授权互相落地 ⇒ 本包的 `partial` 角色码**按组织分叉**（`v14_buyer_a` / `v14_buyer_b`） | 既有设计 |
| 资产键**按数据源上下文**解析 | 同一 `source_table` 在不同数据源 ⇒ 不同键 ⇒ 对象可见性按上下文不同 | 既有设计 |
| 召回层 fail-open | 授权不可用时无权对象的 `source_table` **可能**进候选类（**必须**披露 `acl_unavailable`） | 既有口径（D03 / D04），**只登记未改** |
| `policyVersion = 0` | 隔离库 `permission_policy_version` 无行 ⇒ 0 表示「无基线行」，**不**表示「版本未变」 | 需在生产侧读 |

## 6. 下游怎么用

### 6.1 D02（业务对象维护权限与目录）

按 `profile` 取期望集合，**不要**硬编码对象数量：

```python
EXPECTED_BY_PROFILE = {
    "full":    {"visible": 6, "queryable": 5, "maintenance": 6},
    "partial": {"visible": 2, "queryable": 2, "maintenance": 0},
    "none":    {"visible": 0, "queryable": 0, "maintenance": 0},
}
```

⇒ 与 V1.3 冻结契约 `p0-01-scope-v1` 的 6 / 2 / 0 **逐格对齐**。

### 6.2 A01（统一检索与业务域隔离）

- **跨组织同名**：用两个 `datasource` + `database` 段 ⇒ 同一对象名在两个上下文
  解析出**不同**的 `grantedAssetKeys` ⇒ 检索过滤必须带 `database` 段
  （只比裸名会跨组织命中）。
- **组织隔离反证**：拿 `partial` 档在**另一个**数据源上的 `visibleCodes`
  （恒为 `[]`）作为「一个组织的授权不得兑现另一个源的对象」的锚点。
- **解析来源**：用 `grantSources` 判断可见性来自组织授权还是角色授权 ⇒
  A01-C01「仅授权组织 A ⇒ 三个入口都没有 B 的片段」可据此对账。

### 6.3 D05（跨副本撤权与缓存恢复）

`grantedAssetKeys` + `grantSources` 合起来 = 「撤掉哪个主体的哪条授权会收回
哪些对象」的对照表 ⇒ 撤权后的期望集合可直接从快照推导。

### 6.4 D07（跨线联合验收与 G1）

`rows` 的 6 格即 D01 对 G1 的判定输入；`policyVersion` 需在生产侧重取
（隔离库的 0 **不可**当生产版本）。
