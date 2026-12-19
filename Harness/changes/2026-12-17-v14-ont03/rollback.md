# ONT-03 · 回退（恢复前后对账）

> 任务书 §6：「先停异常激活，关闭新入口。由原服务复核目标后按副本式流程恢复；
> 不可核验时保持受限。**不得直接改库指针或恢复已经失效的批准。**」

## 一、本包引入的**可回退单元**

| 单元 | 类型 | 回退方式 | 风险 |
|---|---|---|---|
| `ENABLE_ONTOLOGY_GOVERNANCE` 开关 + `/api/v1/ontology-governance/*` 路由 | **纯新增**（只读） | **关开关**即可（整组 404）⇒ 工作台回落到原页面 | 无（只读面，无数据） |
| 迁移 `0219`（`semantic_release.base_release_id`） | **加列**（可空、不回填） | `alembic downgrade 0218`（**仅**在无生产数据依赖该列时）；或**保留列**（NULL 无害） | 低：列可空、不回填、无 CHECK 依赖它 |
| `activate` 的**基线判定** | 既有路径的**加严** | 去掉判定即回到旧行为（但会**重新打开**「旧批准覆盖新基线」的缺口 ⇒ **不建议**） | 中：回退等于放弃安全闸门 |
| `activate` 的**影响面 fail-closed 闸门** | 既有路径的**加严** | 同上（回退等于放弃「影响未知不得激活」） | 中：同上 |
| `BASELINE_MATCH` / `IMPACT_ASSESSMENT` 校验项 | **新增校验行** | 随发布行的覆盖写自然消失；不需清理 | 无 |
| 前端「发布治理」页签 | **纯新增** | 关开关 ⇒ 页签不出现（探测失败） | 无 |

## 二、**首选**回退路径（不动数据、不动迁移）

1. **停异常激活**：把 `ENABLE_ONTOLOGY_GOVERNANCE=false`（新入口整体消失），
   并按需**暂停发布写操作**（语义发布组本身已有 `requireAdmin` + 发布闸门，
   必要时从运维侧暂停该端点的调用方）。
2. **关闭新入口后复核旧页**：`GET /api/v1/semantic/releases` 仍可用（开关**独立**），
   已发布语义与 `audit_log` **不受影响**（只读面 ⇒ 没有写副作用）。
   复跑命令：`python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest
   app/tests/integration/test_v14_ont03_governance.py -q -p no:randomly`
   （其中 `test_治理开关关闭时无路由且原发布管理可用` 即该断言）。
3. **若需回退发布内容**（业务语义回 V1）：**由原服务按副本式流程恢复** ——
   `semanticReleaseService.rollback(releaseId=<历史版本 id>, version=<新版本号>, actor=...)`
   ⇒ 产生**新的发布标识**、历史行**保持 ARCHIVED**。
   ⛔ **不得**直接改库指针（把某行 `status` 改成 `ACTIVE`）。
   ⛔ **不得**恢复**已经失效的批准**（基线已漂移的候选 ⇒ 重审后重新走提案发布）。

## 三、迁移回退（`0219 → 0218`）的前后对账

| 对账项 | 回退前 | 回退后 |
|---|---|---|
| `semantic_release` 表结构 | 含 `base_release_id`（可空）+ FK + 索引 | 列、FK、索引全部删除 |
| 存量发布行 | `base_release_id` 全为 NULL 或已绑定值 | **保留**（列删除后数据随列消失）⇒ ⚠️ **已绑定基线的发布行会丢失基线信息** |
| ACTIVE 唯一性 | `uq_semantic_release_one_active` 不变 | 不变 |
| 状态机 / 发布闸门 / 校验表 | 不变 | 不变 |
| 治理面板 | 只读面，不依赖该列 | 不变（仍可工作；基线判定退化为「不阻断」） |

⚠️ **建议**：**不 downgrade 迁移**，只**关开关**。
理由：`base_release_id` 是「这份候选基于哪一版审出来的」的**事实记录**，
删列 = 删事实；且回退迁移会让「回退后再前滚」时基线信息无法恢复。
只有在**必须**回到 `0218`（例如与其它批次迁移冲突）时才 downgrade，
且**先导出一列** `base_release_id` 到运维侧再操作。

## 四、不可核验时「保持受限」

若当前生效快照 / 基线状态**无法核验**（例如库指针被手工改过、发布行与
`manifest_hash` 不一致 ⇒ `SemanticReleaseIntegrityError`）：

- **不得**激活任何新候选（`activate` 会在完整性校验失败时拒绝并落证据）；
- **不得**回滚到无法核验的源（`_requireRollbackSource` 拒绝 DRAFT / schema 不符 / 非域切片）；
- **保持受限**：面板的「影响面」如实显示 `UNKNOWN` ⇒ 前端显示「不得激活」。

## 五、回退后的复跑清单

```bash
cd backend
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/integration/test_v14_ont03_governance.py \
  app/tests/integration/test_semantic_release_service.py \
  -q -p no:randomly
```
