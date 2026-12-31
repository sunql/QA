# Q4-B03 · 验证记录

任务：Q4-B03 授权快照、真实角色与检索分母对账 ｜ 2026-12-31
候选 SHA：`84167252` ｜ 分支：`feat/q4-b03-authz-denominator` ｜ 环境：本地 worktree + 只读共享库 5433

## 1　命令记录（含退出码与原始结果）

### 1.1　基线核对

```
$ git rev-parse HEAD
84167252...
$ git log --oneline -3
84167252 docs(q4): 第四批 W0 Wave 1 四包证据（B01/B02/D01/D02）
3ad8f4cc docs(nav): G1 签认两栏落签 + 主表 4 处 WAIT_USER 追加当前结论
2e388836 docs(b01-f1): 修正决定书抬头自相矛盾 —— 签署状态「部分完成」→「齐全 2/2」
$ git status --short
（干净，除本包目录）
```
退出码 0。

### 1.2　只读共享库探测

```
$ PGPASSWORD=*** psql -h localhost -p 5433 -U qa_user -d qa_metadata -Atc \
    "select count(*) from information_schema.tables where table_schema='public'"
193
$ PGPASSWORD=*** psql -h localhost -p 5434 -U qa_user -d qa_metadata_test_q4b03 \
    -Atc "select version_num from alembic_version"
0235
```
退出码 0。5433 head 0235、193 表；5434 专用库 head 0235、**空库**（本包判定未使用）。

### 1.3　T4 对账工具（只读采集 + 矩阵生成）

```
$ cd backend
$ B03_SHARED_PG_URL="postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata" \
  .venv/bin/python ../Harness/changes/2026-12-31-q4-b03-authz-denominator/tools/q4b03_reconcile.py \
    --out-dir ../Harness/changes/2026-12-31-q4-b03-authz-denominator/artifacts
```
**退出码 0**。原始输出：

```json
{
  "matrixRows": 726,
  "verdictCounts": {
    "L0|已授权": 136,
    "L2|已授权": 154,
    "L1|已授权": 106,
    "L2|未授权": 101,
    "L1|未授权": 44,
    "L1|无法判定（缺 source_table 绑定）": 20,
    "L0|无法判定（缺角色码）": 40,
    "L2|无法判定（缺角色码）": 75,
    "L1|无法判定（缺角色码）": 50
  },
  "candidateVisibility": {
    "admin_sunql": 10,
    "user_demo_procurement": 7,
    "buyer_CG004": 7
  },
  "recallChain": {
    "admin_sunql":       { "kept": 214, "dropped": 0   },
    "user_demo_procurement": { "kept": 34, "dropped": 180 },
    "buyer_CG004":       { "kept": 35, "dropped": 179 }
  }
}
```

工具内置护栏：`_guard()` 检查连接目标必须是回环 `5433/qa_metadata`，
否则 `SystemExit`（退出码 1）。全程仅 `SELECT`。

### 1.4　T10 用**生产函数本身**复核矩阵（关键验证）

```
$ cd backend
$ B03_SHARED_PG_URL="postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata" \
  .venv/bin/python ../Harness/changes/2026-12-31-q4-b03-authz-denominator/tools/q4b03_verify_against_live.py \
    --matrix   ../Harness/.../artifacts/authorization-matrix.csv \
    --clearance ../Harness/.../artifacts/clearance-matrix.csv \
    --out      ../Harness/.../artifacts/live-verification.json
```
**退出码 0**。原始输出：

```json
{
  "comparedCells": 435,
  "mismatchCount": 0,
  "verdict": "一致：矩阵即生产代码输出"
}
```

**这条验证的意义**：`q4b03_reconcile.py` 是**按源码口径重算**；本脚本**直接调用仓库里
真正的判定函数**——`knowledge/permission.resolveKnowledgeScope`（L2）、
`document_clearance.buildClearanceFilter`（密级）、
`data_permission_service.DataPermissionService.resolveEffective`（L1）——
让它们连同一个只读库取真实输出，再与矩阵**逐格比对**。
435 格（L1 业务对象 150 + L2 域 75 + L2 业务对象 150 + 密级 60）**零不一致**
⇒ 矩阵不是「我的理解」，是「生产代码的输出」。

### 1.5　T8 Milvus v2 治理维度探针（恒空实例）

```
$ docker exec qa-backend env | grep -E "AUTH_MODE|ENABLE_SEMANTIC|ENABLE_KNOWLEDGE"
AUTH_MODE=real
ENABLE_KNOWLEDGE_DRAFT=true
ENABLE_KNOWLEDGE_FACADE=true
ENABLE_SEMANTIC_REGISTRY_NL2SQL=true
ENABLE_SEMANTIC_REGISTRY_RAG=true
ENABLE_SEMANTIC_RELEASE=true

$ docker logs qa-backend 2>&1 | grep -E "治理维度|恒空"
ERROR:app.main:🚨 语义注册表 RAG v2 有行但治理维度全空：{'metric': 12} ⇒ 带过滤的召回恒空（fail-closed）。请检查回填的维度解析（scripts/backfill_registry_v2.py）。
```
退出码 0。本地探针（`registryRagReadiness()`，Milvus `default` 库）：
`class 234 行 / 206 带维度`、`property 9982 / 7445`、`metric 12 / 0`。
完整记录：`evidence/01-milvus-v2-governance-dimension-probe.log`。

### 1.6　纪律自查

```
$ git status --short
?? Harness/changes/2026-12-31-q4-b03-authz-denominator/
$ git diff --check
（无输出 = 无空白错误）
```
- **未跑 pytest**（并行纪律：同机并行跑 pytest 会假红；本包不改产品代码）。
- **未对 5433 写入**：工具内 SQL 全部为 `SELECT`；无 `INSERT/UPDATE/DELETE/DDL`。
- **未对 5434 写入**：专用库空库，本包判定不需要写。
- **未改生产代码**：`git status` 仅本包目录新增。
- **未改 `.github/workflows/`**、未改 CI 基线文件。

## 2　逐项验收核对（任务书 §3）

| 任务书 §3 要求 | 本包结果 | 结论 |
|---|---|---|
| ① 批准范围可复算，未标注数据不视为正确 | 矩阵 726 格每格带判定函数 + 表名 + 判定条件；435 格经生产函数复核 | ✅ **通过**（复算路径已建立） |
| ② 越权 0 | 执行层口径 0 例；145 格「未授权」均有对应拒绝路径；无「不应见却可见」格 | ✅ **通过（0 例）** |
| ③ 未授权原文不写日志 | 本包全部产物无文档原文、无凭据；`authz-snapshot.json` 明确不含口令/token/api_key/secret | ✅ **通过** |
| ④ 撤权后重放不能取回旧证据 | **未实测** —— 无撤权身份、无写授权行权限、`permission_policy_version.version=0`（版本失效路径从未触发） | ⚠️ **待验**（记入失败清单 F3） |
| ⑤ 缺样本或凭据不交正式通过 | 法务身份不存在；185 格无法判定 ⇒ **本包不签**「应见已见 / 应见未见」正式结论 | ✅ **按规则处理**（记待验，不代签） |

## 3　证据可复核性

| 产物 | 复核方式 |
|---|---|
| `authorization-matrix.csv` | 每行 `evidence` 列写明判定函数名 + 表名 + 判定条件；可用 T10 脚本一键复核 |
| `clearance-matrix.csv` | 同上（`document_clearance.buildClearanceFilter`） |
| `retrieval-denominator.json` | 每个数字标注来源 SQL / 函数；口径与数字一一对应 |
| `live-verification.json` | 含 15 个用户的**生产函数真实输出**全量（可见域 / 可见业务对象 / clearance / 授权表集） |
| `evidence/02-read-side-policy-paths.md` | 7 个读侧过滤点 + 5 类 fail-closed，全部带 `file:line` |
| `evidence/03-l-axis-ambiguity.md` | 三套 L 口径的辨析，全部带 `file:line` |

## 4　缺陷登记（本包新发现，须独立跟进）

| # | 缺陷 | 证据 | 影响 | 归属 |
|---|---|---|---|---|
| **D-B03-01** | `document_clearance` 的 clearance 列表含 **`L0`**，但 `document_catalog.security_level` 的 CHECK 约束只允许 `L1/L2/L3` ⇒ **`L0` 是死档位**，永远不命中任何文档行 | `backend/app/domain/enums.py:375-380`、`backend/app/domain/models.py:2473-2474`、`backend/app/services/document_clearance.py:29-31`；`document_catalog` 实测 L0 = 0 行 | 口径误导：`CLEARANCE_DEFAULT = ["L0","L1"]` 的实际效果是「只放行 L1」，读代码会以为「L0+L1 两档」 | 产品缺陷 ⇒ **单独立项**，不在本包授权内 |
| **D-B03-02** | `ROLE user` 的 36 张表授权中，**3 张在 `schema_cache`（ds=1）中查不到物理表**：`ADS_SUPPLIER_360` / `ADS_SUPPLIER_ORDER_DETAIL` / `DWS_ITEM_PRICE_MONTHLY` | `artifacts/retrieval-denominator.json` → `identities.*.grantedButNotInSchemaCache`；`metadata_snapshot#7`（228 表）中亦无 | 授权行指向不存在的表 ⇒ 该 3 张表既不可见也不可执行；授权清单与实际目录不一致 | **数据治理**（授权名单与源目录对账） |
| **D-B03-03** | Milvus v2 `metric` 集合 **12 物理行 / 0 带治理维度** ⇒ 生产 metric 向量召回**恒空** | `evidence/01`；`docker logs qa-backend` 实测报错 | metric 类型实体在生产**永远召回不到**；启动期已告警但未修 | **A03 / 运维**（回填 `scripts/backfill_registry_v2.py` 的维度解析） |
| **D-B03-04** | `permission_policy_version.version = 0` ⇒ 授权写路径（`commitGrantWrite` → `bumpPolicyVersion`）**从未被调用过** | `artifacts/authz-snapshot.json` → `policyVersion` | 版本绑定缓存的失效路径在当前库**不可复现**；「撤权即时生效」只有执行层 `authoritative=True` 路径可证 | **平台侧**（确认授权写路径是否真在用） |
| **D-B03-05** | `data_source.visible_roles` 全部 NULL ⇒ **L0 对所有用户恒放行**，不构成任何约束 | `artifacts/authz-snapshot.json` → `dataSources` | 矩阵 L0 层 136 格全部「已授权」；L0 层**目前无区分力** | 平台侧（确认 L0 是否还需保留/是否有别的判据） |
| **D-B03-06** | `data_source.table_acl_enabled` 仅 ds=1 = true，其余 7 个源 = false ⇒ **授权面只覆盖一个数据源** | `artifacts/authz-snapshot.json` → `dataSources` | `phase13_realdata_pg` / `SRM-TH-01` / `LQ- Supply` / `asset-demo-mysql` 等源**只做 L0，不校验表** | **B05 / B06**（三库验收时按源逐一核对开关） |
| **D-B03-07** | `business_object_release_publication` 存量行恒空 = **未知**（非「未发布」），且 `business_object.published_release_id` 全部 NULL | `artifacts/authz-snapshot.json`；0235 迁移注释明确禁止回填 | 「业务对象是否已发布」**不可从库里判** ⇒ 不得把空表读成「未发布」 | 业务侧（补发布动作或书面确认未知） |

## 5　本包**不签**的项（明确留给下游）

| 项 | 原因 | 责任方 |
|---|---|---|
| 「应见已见 / 应见未见」的正式结论 | 185 格无法判定；「应见」的基准（业务签核角色码）不存在 | 平台管理员 + 业务负责人（D01 `B03-ROLE`） |
| 密级 L2 的授权范围 | 无 `compliance_officer` / `restricted_viewer` 角色码、`l3_acl` 0 行、`restricted_access` 全 false | 安全负责人 + 法务（D01 `B03-L2`） |
| 撤权后重放不取回旧证据 | 无撤权身份；`version=0` ⇒ 版本路径未跑过；本包无写权限 | 平台管理员（授权写路径）+ B04 |
| O-14 建模漏报分母对齐 | 真值域与授权快照域表级 0 重叠 ⇒ 不可相减 | 业务建模人员 + C4（D01 `B03-O14`） |
| 正式评测身份口径（admin 还是普通用户） | 二者候选表覆盖不同（10 vs 7） | 业务建模人员 + C4（D01 `B03-CAND-VIS`） |

## 6　复验条件（下游拿到本包后如何复算）

```bash
cd <worktree>/backend
export B03_SHARED_PG_URL="postgresql+asyncpg://$USER:$PW@localhost:5433/qa_metadata"
OUT=../Harness/changes/2026-12-31-q4-b03-authz-denominator

# ① 重算矩阵（只读；护栏拒绝非 5433/qa_metadata）
.venv/bin/python $OUT/tools/q4b03_reconcile.py --out-dir $OUT/artifacts

# ② 用生产函数复核矩阵（退出码 0 = 零不一致）
.venv/bin/python $OUT/tools/q4b03_verify_against_live.py \
  --matrix $OUT/artifacts/authorization-matrix.csv \
  --clearance $OUT/artifacts/clearance-matrix.csv \
  --out $OUT/artifacts/live-verification.json
```

**通过判据**：① exit 0 且 `matrixRows = 726`；② exit 0 且 `mismatchCount = 0`。
