# 变更：D03 · 本体卡片与生效绑定（V1.4）

- **日期**：2026-12-20
- **作者**：Claude（执行）／phase3-reconciler（提交身份）
- **Phase**：V1.4 · W2–3 · D 线 · FIX-05（**V14、V22**）
- **状态**：done（范围内）；⚠️ 真浏览器与正式联调**待外部待验**
- **分支**：`feat/v14-d03`（**未 push、未开 PR、未合并**）
- **基线**：`origin/main` `8b443fae`
- **代码提交**：`48b659fd`
- **迁移版本**：**无**（head 仍 0219；未占用 0220+）
- **关联变更**：
  - 上游：#244（ONT-02 卡片 / V1.3 D03）· #245（V1.4 D02 维护侧闸门）· #244（V1.4 D01 角色快照）· #255（V1.4 ONT-03）· #235（V1.4 D05）· #250（V1.4 D09）
  - 并行：#259（V1.4 D10）—— 本包**补交**其缺的 D-03 同步件，见 [`d10-sync.md`](./d10-sync.md)
  - 同批：`2026-12-17-v14-d02`（D02 维护侧权限）· `2026-12-17-v14-ont03`（治理面板 + `base_release_id`）
- **MEMORY**：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-v14-d03.md`（待写）

---

## 1. 需求（用户视角）

「本体管理 → 类」的卡片视图已经能看了（ONT-02/#244）。**D03 要做的是把它和「生效绑定」这条线核一遍**，
并把核出来的洞补上：

- 卡片上的**六种情形**（同名不同人 / 部门下分组 / 类型缺失 / 责任字段缺失 / 仅待维护 / 去重数量）到底读出来是什么样？
- 用户点「去维护」**补录**之后，卡片会不会**重分组**？补录完还能不能回到原来的位置和深链？
  **非管理员 / 失权角色**来点会怎样？分组接口**挂掉**时，会不会**悄悄回落成更宽的列表**？
- 继承链上：正常新建 / 改父类 / **两个请求同时改父** / **图服务挂了** —— 提交后 PG 和图**对不对得上**？
- 采购侧的「**生效绑定**」：**父失效 / 子超期 / 候选 / 冻结版本下确认**四种情形，计数与明细**会不会泄漏**？分页总数怎么算？

**做完是什么样**：读数可复核（CSV）、四种失败路径都有明确状态码、三处实测出来的洞被**最小**修掉
（且**没有放宽任何权限**）、D10 缺的 V27/V35 同步件补齐并确认一致。

## 2. 设计评审

见 [`design.md`](./design.md)（三处修正的候选方案与取舍表）。
一句话结论：**复用为主 + 3 处最小修正**，全部**只收紧 / 只改展示**。

| 修正 | 性质 | 是否放宽边界 |
|---|---|---|
| 父类必须**存在且有效** | **收紧**（原本会被接受的「墓碑父类」写入现在 422） | ❌ 不放宽 |
| `updateClass` 加行锁 | 并发时序（不改变任何单请求结果） | ❌ 不放宽 |
| `effectiveOnly=true` 的条数走生效口径 | **收紧**（条数不再含候选/已失效子行） | ❌ 不放宽 |
| 卡片组徽标显示该组**总数** | 纯展示 | ❌ 不涉及 |

**被明确否决的方案**（记在案，避免后来人重复走）：
① 把 `PUT /ontology/classes/{id}` 改成 owner ACL（**放宽** + 仓内无可核验的维护者身份）；
② 加逐卡 `canMaintain` 字段（admin-only 写面下**恒等于** `isAdmin` ⇒ 纯冗余；
若按 owner ACL 口径下发还会**制造**「前端说能维护、后端 403」的新裂缝）；
③ 把图同步挪到 commit 之前（引入「图领先于 PG」的新不一致模式，且改变既有安全边界）。

## 3. 数据模型变更

**无**。未新增/修改表、列、索引、CHECK 约束；未新增迁移（head 仍 0219）。

## 4. 接口契约变更

**无端点新增 / 无路径变更 / 无请求字段变更**。**响应语义**有两处收紧（已在端点 docstring 写明）：

| 端点 | 变化 |
|---|---|
| `GET /api/v1/procurement-bindings?effectiveOnly=true` | `propertyCount` 由**全量**改为**生效**口径（候选 + 已失效子行不再计入）⇒ 与 `GET /effective` 一致 |
| `POST/PUT /api/v1/ontology/classes*` | 父类**已失效（墓碑）**时 ⇒ **422**（新文案 `MSG_PARENT_CLASS_EXPIRED`，点名父类 id + 失效时间 + 处置路径） |

状态码矩阵（实测）：

| 场景 | 状态码 |
|---|---|
| 非 admin 写本体类 / 读 admin 绑定视图 | **403** |
| 深链指向不存在的类 | **404** |
| 父已确认后再确认子 / 重复确认子 | **409** |
| 确认已失效的子 / 父已失效时建子 / 成环 / 父类墓碑 | **422** |
| 非法分组维度 | **422** |
| 图服务不可用 + 改父 | **422**（fail-closed） |

## 5. 实现要点

| 文件 | 要点 |
|---|---|
| `backend/app/services/ontology_service.py` | 新增 `_resolveAliveParent()`（存在 + 有效两层）；`createClass` / `updateClass` 改用它；`updateClass` 最前加 `SELECT ... FOR UPDATE` 行锁 |
| `backend/app/services/messages_zh.py` | 新增 `MSG_PARENT_CLASS_EXPIRED` |
| `backend/app/api/v1/procurement_bindings.py` | `listBindings` 传 `onlyEffectiveCounts=effectiveOnly` |
| `frontend/src/components/ontology/ClassCardGrid.tsx` | 组徽标 `count={allCards.length}`（原 `ownCards.length`）；二级组补 `data-testid` |

依赖注入点：本体类写端点的 `requireAdmin`（**未动**）；分组端点的 router 级 `getCurrentUser`（**未动**）。

## 6. 测试

| 文件 | 用例数 | 覆盖 |
|---|---|---|
| `backend/app/tests/integration/test_v14_d03_cards.py` | 11 | D03.01 六种情形 + D03.02（补录后重分组 / 可见集合一致 / 非管理员与失权角色 / 非法维度 / 深链 404） |
| `backend/app/tests/integration/test_v14_d03_inheritance.py` | 9 | D03.03 四场景（**真实 Neo4j**：PG 的 `parent_class_id` + 图上 SUBCLASS_OF 的目标 unified_id） |
| `backend/app/tests/integration/test_v14_d03_effective_bindings.py` | 11 | D03.04（候选 / 子超期 / 父失效孤儿 / 计数自洽 / admin 详情 / 冻结版本下确认 / 状态码 / 无服务端分页） |
| `frontend/src/tests/V14D03OntologyCards.test.tsx` | 7 | 组件级（同名不同人 / 类型缺失 / 仅看待维护 / 去重数量 / 徽标总数 / 分组异常不回落 / 非管理员无入口） |

- **本包 3 份集成**：**20 passed**（12.9s）
- **前端 4 个文件**（含既有 3 个）：**62 passed**；`tsc -b` 通过；`npm run build` 通过
- **假绿防线**：拿掉 3 处修正 ⇒ **4 条用例转红**（实测）⇒ 非恒真断言
- ⚠️ **新增 3 个 integration 文件 ⇒ 需重算 CI 基线**（P0-06：分片按排序下标 mod 4 ⇒ 整体轮转）⇒ **交 P0-06 / D07**，本包**不**自行改基线文件

## 7. 安全审查

| 触发条件 | 命中 | 结论 |
|---|---|---|
| 认证 / 授权代码 | ✅（`requireAdmin` 依赖面、ACL 口径） | **未放宽任何边界**；3 处修正全部是收紧或纯展示。⚠️ **1 项待决**登记在 `read-policy.md` §4.1（服务层 owner ACL 在 HTTP 路径不可达 ⇒ 需业务+安全裁决，**本包不改**） |
| 用户输入 | ✅（父类 id、维度参数） | 父类 id 走 ORM 参数化查询；维度参数走 `Query(pattern=...)` ⇒ 非法值 422 |
| SQL 注入 | ✅ | 无字符串拼接 SQL；`SELECT ... FOR UPDATE` 为参数化查询 |
| 数据库查询 | ✅ | 新增的 `FOR UPDATE` 只锁**目标行**，不锁表 ⇒ 不扩大锁范围 |
| 外部 API / 凭据 | ❌ | 本包不调用外部 API；**无明文凭据**入库（测试库口令只在本机 `/tmp`，不入仓） |
| 文件 / 支付 / 加解密 | ❌ | 不涉及 |

**结论**：**无 CRITICAL / HIGH**；MEDIUM 1 项 = 「服务层 owner ACL 与 HTTP 写面口径不一致」⇒ **登记待决**（业务+安全裁决），非本包可决。

## 8. 部署验证

⚠️ **本包未部署生产**（任务书纪律：不得部署 / 不得放行流量）。
⇒ **docker compose 冒烟 = N/A（未部署）**；**真实数据验证 = N/A（未部署）**。

可执行的等价冒烟（在隔离测试库上，**完整 API 链路**）：

```bash
# 隔离环境（端口 5434 / Neo4j 7688；Milvus 隔离库 qa_v14d03）
uv run alembic upgrade head                       # exit 0（head=0219）
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_d03_cards.py \
  app/tests/integration/test_v14_d03_inheritance.py \
  app/tests/integration/test_v14_d03_effective_bindings.py
# ⇒ exit 0 / 20 passed
```

前端冒烟：`npx vitest run <4 个文件>` ⇒ exit 0 / 62 passed；`npm run build` ⇒ exit 0。

⚠️ **上线无手工动作**：无迁移、无 DDL、无种子变更、无配置变更。

## 9. 关联

- 任务书：`docs/1211/1214/QA_Harness_V1.4_W1-W4/D_本体与权限/D03_本体卡片与生效绑定_Harness_V1.4.md`
- 总控：`docs/1211/1214/QA_Harness_V1.4_W1-W4/00_总控与派单顺序.md`
- 规则：`Harness/rules/测试规范.md`（真实 PG + 完整 API 链路）、`Harness/rules/开发流程规范.md`
- 本包档案：
  - [`read-policy.md`](./read-policy.md) —— 读/写/数据三层边界 + 3 项待决（**→ D07**）
  - [`d10-sync.md`](./d10-sync.md) —— V27 / V35 核对（**→ D10**，D-03 结案）
  - [`tasks.md`](./tasks.md) · [`baseline.md`](./baseline.md) · [`design.md`](./design.md) · [`verification.md`](./verification.md) · [`rollback.md`](./rollback.md)
  - [`reproduction/dump_card_check.py`](./reproduction/dump_card_check.py) + `reproduction/card-check.csv`（**→ D07**）
- 上游变更：`../2026-12-16-ont02-class-card-view/summary.md`（ONT-02 卡片）· `../2026-12-17-v14-d02/summary.md`（D02 维护侧）· `../2026-12-17-v14-ont03/state-map.md`（ONT-03 权威状态）· `../2026-12-17-v14-d01/role-snapshot.md`（D01 角色快照）
- 待重算 CI 基线：`2026-12-14-p006-test-baseline`（P0-06）

---

## 10. 判定（逐项）

| 维度 | 结论 | 说明 |
|---|---|---|
| **能否交接** | ✅ **能** | 代码已提交（`48b659fd`）；档案六件套 + 三份专项齐全；D10 的 D-03 已补交并**确认与 D10 口径一致、无差异**；上游 #244/#245/#255/#235/#250 的口径**全部已对齐**；待决项已**显式登记**而非悄悄放过 |
| **能否验收** | ✅ **能（本包范围内）** | D03.01–D03.04 的可执行部分全部有**实测读数**（后端真实 PG + 完整 API 链路 + 真实 Neo4j；前端组件级），且有**假绿防线**（拿掉修正就变红）；⚠️ **真浏览器核验未执行**（无浏览器环境）⇒ **浏览器层面的那一层是「外部待验」，不算本轮通过** |
| **是否可启用** | ⚠️ **代码可启用；生产启用须 G1/G2 通过 + 发布授权** | 3 处修正**全部只收紧 / 只改展示**，**未放宽任何权限边界**；无迁移、无 DDL ⇒ 上线无手工动作。但：**未部署生产**、**未放行流量**、**真浏览器未验**、**正式联调未做** ⇒ 本包**不构成启用授权**，只构成「代码可进合并队列」的结论 |

## 11. 剩余阻塞 / 交办

| # | 事项 | 交办 | 复跑条件 |
|---|---|---|---|
| 1 | **重算 CI 基线**（本包新增 3 个 integration 文件 ⇒ 分片整体轮转） | **P0-06 / D07** | 合并前 |
| 2 | **真浏览器**核卡片六种情形 + 补录前后脱敏截图 | **D07 / 联调批次** | 起真栈 + G1/G2 签署后 |
| 3 | **正式联调**（G1/G2 候选 + 第四批 P1-04 + G3） | **总控排期** | 签署后；**本包模拟结果不得计入 G3** |
| 4 | 待决：服务层 owner ACL 与 HTTP 写面（admin-only）口径不一致 | **业务 + 安全（D02 归口）** | 业务给出「可核验的维护者身份」口径后 |
| 5 | 残留：并发改父的图同步顺序（图上最终边可能 ≠ PG 终值） | **D07 / P1-05 增量对账** | 「补图信息」可手工修复；持续对账属别的包 |
| 6 | 跨进程撤权（D05 `_Gate`）场景下的 403 断言 | **D05 夹具就绪后** | 重跑本包 3 份集成 |
