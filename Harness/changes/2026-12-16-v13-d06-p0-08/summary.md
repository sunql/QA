# 变更：v13-d06-p0-08（P0-08 历史归属与治理读取）

- **日期**：2026-12-16
- **作者**：Claude（QA-System 专项补齐 V1.3 · D 线）
- **Phase**：Harness V1.3 · D_本体与模型权限 · 包号 **D06 · P0-08**
- **状态**：in-review（代码已提交；**未合并主干、未部署生产、未 push**）
- **关联变更**：[2026-12-15-p0-08-batch1](../2026-12-15-p0-08-batch1/summary.md)（V1.2 P0-08）· [2026-12-12-p008-phase-a](../2026-12-12-p008-phase-a/summary.md)（P0-08 首版）
- **迁移版本**：无（本包**零迁移、零 DDL**）
- **MEMORY**：本包**未新增** MEMORY 条目（与同批 V1.3 包一致）；按
  [变更记录强制规范](../../rules/变更记录强制规范.md) §一.3，**合并前**需补 1 条 MEMORY
  索引（登记为合入前待办，见 `tasks.md`）

---

## 1. 需求

P0-08 的会话归属隔离已在主干实现（PR #203 / #204 一带）。V1.3 的 D06 要的不是
重做，而是**补齐四类主体在六个操作上的可见集合矩阵**、**核对正文读取的审批依据与
审计**、并在隔离副本做**只读盘点 + 复用既有演练**。

验收标准（用户视角、可测量）：

1. 「普通用户 / 普通管理员 / 治理授权 / 无主会话」四类主体 × 「列表 / 分页 / 详情 /
   复制 / 续问 / 导出」六操作，**逐格**有结论 + 自动化节点；
2. T05 未批准 ⇒ **不新增角色**、**不扩大正文读取**；
3. 拒绝访问**不新增**消息 / 任务 / 副本，审计按既有规则写入；
4. 缺失历史依赖**不伪造**执行时权限；
5. 隔离副本只读盘点 + 回填 / 回退演练可复跑；生产**只交核对单**。

## 2. 设计评审

唯一的行为变更 = **管理员治理通道收紧为只读**。四个候选方案对比见
[design.md §2](design.md)（A 采纳 / B 写入不计入归属 / C 写入后通知属主 / D 新增治理角色）。

| 方案 | 结论 |
|---|---|
| **A：admin 分支把「写」与「复制」同口径拒绝（读取不变）** | **采纳**：与既有 `copy` 规则同源；与 research 域「归属守卫不绕过 admin，避免 admin 误写他人会话」（`session_claim.py`）一致；改动集中在一处；不新增角色 |
| B：允许写，但写入行不计入归属 | 否决：归属表与消息行不一致，事后无法分辨 admin 内容 |
| C：允许写，写后改判为冲突并通知属主 | 否决：仍造成属主被锁死（C03 要求属主可读），且新增通知面跨包 |
| D：新增「治理授权」角色 | 否决：**T05 未批准** ⇒ 任务书硬约束「未批准不新增角色」 |

另有两个**刻意保留**的可见集合不一致（已批准设计 / 另包范围），记录不改，见
[design.md §5](design.md)。

## 3. 数据模型变更

**无**。本包不改表 / 列 / 索引 / CheckConstraint，**无迁移**。

涉及但**未改动**的既有模型：`session_ownership`（登记表）、
`session_ownership_backfill_batch` / `session_ownership_backfill_item`（回填台账）、
`audit_log`（`SESSION_ACCESS` 动作，CheckConstraint 未动）。

## 4. 接口契约变更

**无路径 / 无 DTO / 无状态机变更。** 唯一可见的口径变化：

| 场景 | 修复前 | 修复后 |
|---|---|---|
| 管理员 `POST /api/v1/chat`（他人 / 无主会话） | 200 | **403** `{"detail": "治理访问仅限只读，管理员不得向他人或无主会话写入内容"}` |
| 管理员 `POST /api/v1/chat/stream`（他人 / 无主会话） | 200 | **403**（同文案） |
| 管理员 `DELETE /api/v1/sessions/{id}`（他人 / 无主会话） | 204 | **403**（同文案） |
| 管理员**读**（详情 / 导出 / 用量 / 证据 / 列表） | 200 + `SESSION_ACCESS` 审计 | **不变** |
| 管理员 `POST /api/v1/sessions/{id}/fork`（他人 / 无主） | 403 | **不变** |
| 公共示例副本（写 / 删 / 续问） | 403 | **不变** |

**读侧零变化**（没有任何路径由拒变放行）；写侧只由放行收紧为拒绝。

## 5. 实现要点

| 文件 | 改动 |
|---|---|
| `backend/app/api/v1/session_guard.py`（+22 行含注释） | admin 分支新增：`if isWrite: raise HTTPException(status_code=statusCode, detail=MSG_SESSION_ADMIN_WRITE_FORBIDDEN)`。位置在**审计写入之后**（跨用户访问尝试必须留痕）。前置条件：`facts.has_records or facts.registry_owner is not None` 且 `not isSoleOwner` ⇒ **全新会话**与**本人独占会话**的写入不受影响 |
| `backend/app/services/messages_zh.py`（+5 行） | 新增 `MSG_SESSION_ADMIN_WRITE_FORBIDDEN` |
| `backend/app/tests/integration/test_session_guard_api.py`（+433 行） | 13 条新用例：管理员写边界（6）、四类主体矩阵（6）、V13-01 零副作用（1） |
| `backend/app/tests/integration/test_chat_history_api.py`（+28/-5） | 种子行加 `owner` 参数（默认 NULL = 历史无主）；两条删除用例显式带归属者 |

关键设计点：

- **复用**既有 `loadSessionOwnershipFacts`（登记表 ∪ 消息行并集）、`_auditAdminSessionAccess`
  （独立短会话 commit，审计不随请求事务回滚）、`HistoryVisibility`（逐条可见性求值器）、
  `forkSessionCopy`（逐条过滤 + 同事务登记）、`session_ownership_backfill_service`
  （互斥分类 + 条件更新 + 批次回退）。
- **不新增 integration 测试文件**：CI 的 integration 分片是「排序后下标 mod N」
  ⇒ 增删文件会让其它文件分片归属整体轮转 ⇒ 失败集合对差出噪声。新增用例一律加进
  **已在核心集合内**的 `test_session_guard_api.py`。

## 6. 测试

| 套件 | 结果 | 退出码 |
|---|---|---|
| 基线（修复前 3 套件） | 53 collected / **53 passed** | 0 |
| RED（新用例，修复前） | **6 failed, 7 passed** | 1（预期红） |
| `test_session_guard_api.py`（修复后） | **38 passed** | 0 |
| P0-08/P0-09 四套件（最终态） | **85 passed** | 0 |
| **CI 核心 integration 集合（51 套件）** | **599 passed in 741.78s** | **0** |
| 定向 unit（引用 `messages_zh` / `session_guard` 的 5 个模块） | **208 passed** | 0 |
| `test_chat_history_api.py`（连带调整后） | **27 passed** | 0 |
| 回退演练（stash ⇒ 6 红 ⇒ pop ⇒ 全绿） | 见 `verification.md` §3 | 1 / 0 |
| `git diff --check` | 无输出 | 0 |

新增用例（`test_session_guard_api.py`）：`TestD06AdminWriteBoundary`（6）、
`TestD06RoleMatrix`（6）、`TestD06V13_01ZeroSideEffect`（1）。

覆盖率：改动模块 `app/api/v1/session_guard.py` + `app/services/messages_zh.py` 合计
**94.69%**（≥ 80% 门槛，见 `verification.md` §7）；`messages_zh.py` 100%。

## 7. 安全审查

触发条件命中（认证 / 授权 / 用户输入 / 外部 API）⇒ 走 security-reviewer 口径的
**人工逐条自查**（本包未部署、未 push，未做独立评审代理）。

| 级别 | 项 | 结论 |
|---|---|---|
| **HIGH（已修）** | 管理员写入他人会话 ⇒ 原属主被锁死（可用性 + 授权完整性） | 已修（`session_guard.py` admin 分支） |
| **HIGH（已修）** | 管理员删除他人 / 无主会话（破坏性写，销毁排障证据） | 已修（同上） |
| **MEDIUM（已修）** | 无主会话被管理员写入 ⇒ 永久失去回填 / 认领路径 | 已修（同上） |
| MEDIUM（记录不改） | 管理员**列表**读取不写审计（逐会话审计只在详情 / 导出面） | 既有设计；写 N 条审计会放大列表面成本。记录于 `role-matrix.csv` |
| LOW（记录） | 混合归属会话在列表可见但详情全 403 | PR #204 已批准设计（预览不跨归属者）；记录 |
| LOW（记录） | 公共示例副本不在任何普通用户列表 | 无列表端点（仅服务层创建）；另包 |
| 无 | 侧信道 | 拒绝文案**不回显**归属者 / 标题 / 费用 / 附件地址（既有 `MSG_SESSION_NOT_OWNED` 中性文案口径不变）；新增文案不含会话标识 |
| 无 | 注入 / 加密 / 支付 / 文件系统 | 不涉及 |

## 8. 部署验证

- **本包未部署生产、未切流量、未外发业务内容、未代签验收、未 push**（代码提交
  `c3b696a1` 在分支 `feat/v13-d06-p0-08`，工作区 `.worktrees/v13-d06`）。
- 隔离环境验证：PG `qa_metadata_test_v13d06`（5433，可销毁）· Milvus
  `MILVUS_TEST_DB_NAME=qa_v13d06` · Neo4j `bolt://localhost:7688` · Oracle **未连接**。
- 真实数据验证脚本：既有 `backend/scripts/session_ownership_backfill.py`（幂等、
  只读 dry-run + 受护栏的 apply/rollback）⇒ 本包在隔离库跑通七步演练，证据见
  `evidence/`；生产只交**核对单**（只读命令 + 判据），见 `audit-proof.md` §6。
- **上线前须知（行为变化）**：管理员不再能往用户会话里追问 / 删除用户会话 ⇒
  需提前通知运维；受影响的既有数据（管理员曾写入他人会话 ⇒ 那些会话现为冲突态）
  列入人工复核清单（**本包不代为修复**）。

## 9. 关联

- 任务书：`docs/1211/1214/QA_Harness_Special_Batch3_V1.3/D_本体与模型权限/D06_P0-08_历史归属与治理读取_Harness_V1.3.md`
- 总控派单：`docs/1211/1214/QA_Harness_Special_Batch3_V1.3/00_总控与派单顺序.md`
- Wiki：[会话归属与治理读取](../../wiki/session-ownership.md)（本包新建）·
  [数据权限](../../wiki/data-permission.md) · [审计日志系统](../../wiki/audit-log-system.md)
- Rules：[权限与安全规范](../../rules/权限与安全规范.md) ·
  [测试规范](../../rules/测试规范.md) · [变更记录强制规范](../../rules/变更记录强制规范.md)
- 关联变更：[2026-12-15-p0-08-batch1](../2026-12-15-p0-08-batch1/summary.md) ·
  [2026-12-12-p008-phase-a](../2026-12-12-p008-phase-a/summary.md)
- 交接对象：**D07 · P0-09 跨线联合验收**（专项交付：`role-matrix.csv`、
  `ownership-counts.csv`、`audit-proof.md`）

---

## 10. 判定（逐项）

| 项 | 判定 | 依据 / 前提 |
|---|---|---|
| **能否交接** | **能** | 六件套（baseline / design / tasks / verification / rollback / summary）+ 三份专项（role-matrix / ownership-counts / audit-proof）+ 证据目录齐全；全部命令与退出码可复跑；未执行项均列明原因与复跑命令 |
| **能否验收** | **可提交 D07 联合验收（部分）** | C01–C06、X01、X02、V13-01 全绿（绑定自动化节点）；**V13-02 只完成前半**（混合归属列表不暴露他人预览已取证），后半「未知依赖策略未决」⇒ **本轮不签该项验收**，交 D07/G1 裁决。**尚不是生产验收**：X-1（生产盘点）/ X-2（治理授权角色决策）/ X-3（公共示例列表入口）/ X-4（真机非 stub 读面）未执行 |
| **是否可启用** | **可在测试环境启用 / 可提交主干评审；不得切换生产流量** | ① 未获发布批准；② 生产行为变化（管理员写入他人会话由 200 变 403）需先通知运维；③ 既有「管理员已写入他人会话」的存量会话为冲突态，需人工复核清单（不代为修复）；④ 生产只交核对单，未做任何生产写入 |

### 10.1 两条跨线运维提醒（超出本包代码范围，但影响并行执行）

1. **跨线 pytest 互斥锁失效**：`/tmp/qa_pytest_lock.py` 因 PEP 446（`os.open` 的 fd
   默认不可继承）在 `execvp` 后丢失锁 ⇒ 同机多线**实际并发**（本包实测到两条线同时
   跑）。已就地修复为 `os.set_inheritable(lockFd, True)`（工具在 /tmp，不在仓库），
   **请各线同步该修复**（详见 `tasks.md` X-6）。
2. **`pytest-cov` 对 `app/api/v1/session_guard.py` 的行归属不可信**（62% 与行为断言
   矛盾，单测探针已取证）⇒ 覆盖率以**行为断言**为准（详见 `tasks.md` X-5）。

## 11. 交接给 D07 的清单

1. `role-matrix.csv`：四类主体 × 会话类别 × 六操作逐格结论 + 自动化节点 + 已知差异；
2. `ownership-counts.csv`：隔离副本只读盘点（脱敏 sessionId + 互斥分类 + 计数块）；
3. `audit-proof.md`：正文读取审批依据、审计写入点与 fail-closed 口径、缺失历史依赖
   的处理、生产核对单（只读命令 + 判据）；
4. 需 D07 裁决：V13-02 后半（未知依赖策略）、J07 的「经授权治理人员」角色（T05）、
   管理员写收紧的存量影响面。
