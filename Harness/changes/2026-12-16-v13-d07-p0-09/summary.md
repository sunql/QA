# 变更：v13-d07-p0-09

- **日期**：2026-12-17
- **作者**：Claude（D07 执行体）
- **Phase**：V1.3 D 线 · P0-09 跨线联合验收 G1
- **状态**：in-review（代码/场景侧已交接；生产侧与 G1 整体**不可放行**）
- **关联变更**：[2026-12-15-p0-09-batch1](../2026-12-15-p0-09-batch1/summary.md)（V1.2 上游 P0-09 批次）、[2026-12-16-v13-d05-p0-07](../2026-12-16-v13-d05-p0-07/summary.md)、[2026-12-16-v13-d06-p0-08](../2026-12-16-v13-d06-p0-08/summary.md)、[2026-12-16-v13-d01-p0-01](../2026-12-16-v13-d01-p0-01/summary.md)、[2026-12-16-v13-b03-p0-06](../2026-12-16-v13-b03-p0-06/summary.md)
- **迁移版本**：无（本包**未新增迁移**；0219+ 编号未占用）
- **MEMORY**：本包结论写入 `.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode/qa-system/memory/` 下的 D07 条目（若已建）

---

## 1. 需求

**背景**：QA-System V1.3 第三批派单里，D07 是「跨线联合验收 G1」包 —— 它不实现新功能，
而是把已合入 main 的 D01/D02/D04/D05/D06 与 A01/A02/A03/B01/B02/B03 的取证结论，
与 P0-09 自己的 **J01–J08 + X01–X03** 验收矩阵逐条**对齐到同一个可重放节点**。

**为什么需要这一包（用户视角、可测量）**：各上游包各自证明了「单条线上的那一段」
（D05 证「撤权后旧字节不交付」、P0-09 batch1 证「复制不落孤立副本」、P1-03 证
「指纹不等 ⇒ 旧聚合隔离」），但**接缝** —— 「先复制 → 复制后才撤权 → 再读副本」
—— 没有任何一包单独覆盖过。**G1 放行看的是接缝，不是各段。**

**验收标准**（任务书 §3/§4）：
1. J01–J08 与 X01–X03 **逐条**绑定到自动化节点或可重放场景步骤，给出角色、
   前后状态、证据位置，并登记「已有证据 / 仅补测 / 需修改 / 外部待验」。
2. J03 必须验证**单步与多步分别收窄行列**，且**旧聚合不得复用**。
3. 模拟**复制归属登记失败**与 **PDF 已生成未交付时撤权** ⇒ 无孤立副本、无旧字节。
4. 独立复核**历史消息 / 直接下载 / 复制后续问**三个出口。
5. 复核 **J07 显式正文授权**与 **J08 旧依赖**决策，待决必须列**责任与限制**。
6. **调度身份 / 资产歧义 / 凭据轮换 / 多副本灰度**逐项记录依据，**不执行生产操作**。
7. 生产数字**未知写 unknown，不写 0**。

## 2. 设计评审

**候选方案对比**：

| 方案 | 做法 | 取舍 | 结论 |
|---|---|---|---|
| **A. 只写矩阵，不补测试** | 把上游证据整理成 `J01-J08.csv` 交差 | 交付快；但「接缝未覆盖」的缺口原样留着，G1 拿不到可重放节点 | ✗ 未选 |
| **B. 补接缝用例 + 复用上游夹具** | 新增跨包接缝用例；屏障夹具直接复用 D05 交来的 `_Gate` | 需防「假绿」（详见下）；但零生产改动、零迁移 | ✅ **选中** |
| **C. 顺带修生产缺陷** | 发现缺口就改判定 | 「尽量不改生产代码」纪律；且 J04 口径改动会**扩大正文读取** | ✗ 未选（缺口改为登记待决） |

**最终决定**：**方案 B**。理由：
- D07 的产出是**证据**（任务书「你的目标是取证与绑定，不是改实现」）。
- 零生产改动 ⇒ 本包**无需生产回退**、**无需迁移**、**不新增角色**、**不扩大正文读取**。

**关键设计取舍 —— 「假绿」的四个陷阱**（本包在设计阶段实测到并规避）：

| 陷阱 | 实测现象 | 本包的处置 |
|---|---|---|
| 副本无归因 ⇒ 恒隔离 | 刚复制的副本没有 `session_query_state` ⇒ 读时一律「无法归因 ⇒ 隔离」⇒ **无论撤没撤权旧值都不出现** ⇒「副本里没有旧值」是**恒真断言** | X02/X03 先让副本**经续问获得归因**，并断言「撤权前旧值可见」作前置对照 |
| 手种过期指纹 | 既有 J03 用例手种 `"0000000000000000"` ⇒ 只验「指纹不等 ⇒ 隔离」，**不验**「收窄 ⇒ 指纹真的变了」 | 用**真实授权变更**（允许列变少）把两半接起来 |
| 注入点在 flush 前 | 既有 X01 注入时消息行还没 flush ⇒ 回滚天然干净 ⇒ 证明不到「同事务」 | 注入点后移到 **flush 之后** |
| 上下文为空 ⇒ 否定断言恒真 | 若副本续问上下文本就是空的，「失权内容不进上下文」恒真 | 先断言**仍有权的回答确实进上下文** |

**算子选择**：用 `computeCurrentFingerprint`（历史可见性路径调的就是它）而**不是**
执行守卫 `assertTablesAllowed` —— 两者口径一致，但收窄后旧 SQL 可能已不可执行
（列被收走 ⇒ 守卫直接 403）⇒ 用守卫会让取证在收窄那步提前失败，测不到「收窄 ⇒
指纹变化」。

## 3. 数据模型变更

**无**。本包零生产代码改动 ⇒ 无新增/修改/删除的表、列、索引、CheckConstraint；
无 alembic 迁移（**0219+ 编号未占用**，留给真正需要迁移的变更）。

测试侧新建的**真实行**（走生产 ORM，非替身）：`data_permission_asset_grant`
（资产授权）、`session_message`（历史消息，含 `policy_fingerprint`）、
`session_query_state`（数据源归因）、`session_ownership`（归属登记）、
`document_catalog`（密级闸）、`schema_cache`（权威目录）。

## 4. 接口契约变更

**无**。本包不新增/修改/删除任何 API、DTO 字段或状态机。

被**只读消费**的既有端点（取证用）：

| 端点 | 用途 |
|---|---|
| `GET /api/v1/sessions/{id}/messages` | 历史回放可见集合 |
| `POST /api/v1/sessions/{id}/fork` | 复制（可见性过滤 + 同事务归属） |
| `POST /api/v1/sessions/{id}/export.pdf` | PDF 交付（含交付前复核） |
| `POST /api/v1/chat` | 续问（副本可见集合 / 副本获归因） |
| `GET /api/v1/documents/{key}/source` | 直接下载面（密级闸） |

## 5. 实现要点

**新增文件**（零生产改动）：

| 文件 | 行数 | 内容 |
|---|---|---|
| `backend/app/tests/integration/p009_d07_support.py` | 235 | 共享夹具：asset 世界（数据源/目录/授权/用户）、历史播种、当前指纹算子、假模型 |
| `backend/app/tests/integration/test_p0_09_v13_d07_scope.py` | 447 | J03 ×2、X01、X03 |
| `backend/app/tests/integration/test_p0_09_v13_d07_doc.py` | 239 | J04 ×2、X02 |

**复用（不重造）**：

- D05 交来的 `_Gate` 屏障夹具 `backend/app/tests/integration/p007_d05_support.py`
  ⇒ 任务书明写「勿另建夹具」，本包**直接复用**（J05/X02 取证）。
- 生产判定 `history_visibility` / `data_permission_resolver` /
  `data_permission_asset_service` / `session_fork_service` /
  `export_delivery_recheck` / `session_guard` ⇒ **全部只读消费**。

**归档产物**：`baseline.md`、`design.md`、`tasks.md`、`verification.md`、
`rollback.md`、`summary.md`（本文件）+ 三个专项交付物
`J01-J08.csv`、`g1-checklist.md`、`prod-pending.csv`。

## 6. 测试

**新增用例（7 条）**：

| 用例 | 验收项 |
|---|---|
| `test_p0_09_v13_d07_scope.py::test_j03_real_narrowing_changes_fingerprint_and_isolates_old_aggregate` | J03 单步 |
| `test_p0_09_v13_d07_scope.py::test_j03_multi_step_real_narrowing_isolates_whole_answer` | J03 多步 |
| `test_p0_09_v13_d07_scope.py::test_x01_fork_registration_failure_leaves_no_orphan_after_separate_commit` | X01 |
| `test_p0_09_v13_d07_scope.py::test_x03_copy_then_revoke_then_read_copy_reevaluates_dependencies` | X03 |
| `test_p0_09_v13_d07_doc.py::test_j04_mixed_sql_and_revoked_citation_hides_clause_keeps_numbers` | J04 |
| `test_p0_09_v13_d07_doc.py::test_j04_revoked_citation_direct_download_is_blocked` | J04 直接下载面 |
| `test_p0_09_v13_d07_doc.py::test_x02_copy_then_continue_question_uses_copy_visible_set` | X02 副本续问 |

**跑数**（真实 PostgreSQL + 完整 API 链路，pytest 串行）：

```bash
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -p no:randomly -v \
  app/tests/integration/test_p0_09_v13_d07_scope.py \
  app/tests/integration/test_p0_09_v13_d07_doc.py
→ 7 passed in 10.97s        # exit 0

# 回归（含 P0-09 / P0-07 / P0-08 / P1-03 相关 15 个套件）
→ 170 passed in 294.72s     # exit 0
```

**变异测试（防假绿，逐条实测）**：M1 单步指纹比对短路 ⇒ J03 单步红；M2 多步指纹
比对短路 ⇒ J03 多步红；M3 复制「先 commit 消息再登记归属」⇒ X01 红；M4 续问上下文
去掉可见性过滤 ⇒ X02 红；M5 资产级复核失效 ⇒ X03 红。详见 `verification.md` §3。

**覆盖率**：本包**零生产代码改动** ⇒ 不新增生产分支 ⇒ 覆盖率不变；按
`Harness/rules/测试规范.md`「执行体不自己跑全量覆盖率」，门禁由 CI 分片给出。

## 7. 安全审查

| 项 | 结论 |
|---|---|
| 是否触发 security-reviewer | **否** —— 本包**零生产代码改动**（仅新增测试与档案）⇒ 无新的判定面、鉴权面、数据出口面 |
| 本包取证涉及的安全面 | 会话可见性（复制/续问/导出）、资产键判定、文档密级闸、归属登记原子性 —— 全部**只读消费**既有实现 |
| 越权风险 | **无新增**。本包**不新增角色**、**不扩大正文读取**；J04 的「部分展示」诉求**未实现**（会扩大正文读取）⇒ 登记为待决（`g1-checklist.md` §待决 3） |
| 发现的问题 | **无 CRITICAL / HIGH**。3 项**口径差异**（J07 未落地 / J08 未决 / J04 混合形态）已登记待决并写明责任与限制 |
| 生产操作 | **无**。未部署生产、未执行生产写操作、未外发业务内容、未代签验收 |

## 8. 部署验证

**不适用**（本包零生产改动、无迁移、无配置变更 ⇒ 无可部署对象、无需 docker compose
冒烟）。

已执行的等效验证：

| 项 | 结果 |
|---|---|
| 隔离测试库 | `qa_metadata_test_v13d07`（alembic head `0218`），逐例 TRUNCATE；本包结束该库可整体销毁 |
| Neo4j / Milvus | 未写图 / 未写向量（不触发 flush 配额） |
| 生产侧 | **未执行**（纪律禁止）⇒ 登记在 `prod-pending.csv`（四项全部 **unknown**，**不写 0**） |

## 9. 关联

| 类型 | 路径 |
|---|---|
| 任务书 | `docs/1211/1214/QA_Harness_Special_Batch3_V1.3/D_本体与模型权限/D07_P0-09_跨线联合验收_G1_Harness_V1.3.md` |
| 总控派单 | `docs/1211/1214/QA_Harness_Special_Batch3_V1.3/00_总控与派单顺序.md` |
| 专项交付 | `J01-J08.csv`（→ B03/A05/发布负责人）、`g1-checklist.md`（→ 签署人）、`prod-pending.csv`（→ 发布负责人/运维） |
| 规则 | `Harness/rules/测试规范.md`、`Harness/rules/变更记录强制规范.md`、`Harness/rules/权限与安全规范.md` |
| 上游包 | `2026-12-16-v13-d01-p0-01` / `-d02-ont-01` / `-d04-p1-07` / `-d05-p0-07` / `-d06-p0-08` / `-a01-p1-02` / `-a02-p1-01` / `-a03-p1-03` / `-b01-p0-02` / `-b02-p0-04` / `-b03-p0-06` |
| 前序 P0-09 批次 | `Harness/changes/2026-12-15-p0-09-batch1/`（V1.2） |

---

## SSOT 校验清单（合并前必查）

- [x] `summary.md` 九段填齐，无 `TBD / TODO / 待补` 占位
- [x] 六件套齐（baseline / design / tasks / verification / rollback / summary）
- [x] 三个专项交付物齐（`J01-J08.csv` / `g1-checklist.md` / `prod-pending.csv`）
- [x] 生产数字**未知写 unknown，不写 0**（`prod-pending.csv` 四行）
- [x] 待决项列**责任与限制**（`g1-checklist.md` §5 三项）
- [x] 未执行项写明**复跑条件与命令**（`verification.md` §6/§7.3）
- [x] 变更记录写入路径正确（`Harness/changes/2026-12-16-v13-d07-p0-09/`）
