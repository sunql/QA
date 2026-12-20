# D03 · 任务书逐条落账（V1.4 · FIX-05 · V14、V22）

- **任务书**：`docs/1211/1214/QA_Harness_V1.4_W1-W4/D_本体与权限/D03_本体卡片与生效绑定_Harness_V1.4.md`
- **基线**：`origin/main` `8b443fae`（分支 `feat/v14-d03`）
- **上游交接物**：#244（ONT-02 卡片 / #244 V1.3 D03）· #245（V1.4 D02 维护侧闸门）· #244（V1.4 D01 角色快照）· #259（V1.4 D10）· #255（V1.4 ONT-03 治理面板 + `base_release_id`）· #235（V1.4 D05 跨进程撤权）· #250（V1.4 D09 启动校验 / 路由去重）
- **D10 的 D-03**（本包补交）：V27（菜单 13 类 / 68 叶 / 81）、V35（指纹实为 sha256）—— 见 `d10-sync.md`

---

## 1. 任务书边界（原话，逐条守住）

| 原话 | 本包处置 |
|---|---|
| 「复用双维度卡片、详情抽屉、深链、字段侧栏和向导。」 | **全部复用**，未新建卡片/抽屉/深链实现；只补测试与两处最小修正（计数徽标、父类有效性）。 |
| 「**新建要求父类存在**，更新已有图检测，**不将正常新增误判为环**。」 | 新建：只校验父类**存在且有效**（本次补「有效」这一层）；**不做**环检测（新建的类是叶子 ⇒ 不可能成环）⇒ 用例 `test_new_class_with_alive_parent_is_not_treated_as_cycle` 把这条**钉死**。更新：仍走图上的 `detectInheritanceCycle`（成环 ⇒ 422，无部分写入）。 |
| 「**已有类共享读取策略若与治理口径不符，记录待决，不能将类可读推导为数据可读。**」 | 见 `read-policy.md`：读开放（共享知识资产）与治理写面（admin-only）的差异**如实登记为待决**；「类可读 ⇒ 不推导数据可读」写进 `read-policy.md` 的硬约束。 |

## 2. 执行清单逐项落账

| 项 | 结论 | 证据 | 归属 |
|---|---|---|---|
| **D03.01** 复用现有卡片样本，在**真实浏览器**核同名不同人 / 部门下分组 / 类型缺失 / 责任字段缺失 / 仅待维护 / 去重数量 | ⚠️ **部分完成**：六种情形的**读数**已由真实 PG + 完整 API 链路（后端）与组件级渲染（前端）核出并落 `reproduction/card-check.csv`；**真浏览器未执行**（本环境无浏览器）⇒ 已登记「未执行 + 原因 + 复跑命令」 | `test_v14_d03_cards.py`（6 例）+ `V14D03OntologyCards.test.tsx`（4 例）+ `reproduction/card-check.csv` | 已有证据 + 仅补测 + 外部待验（真浏览器） |
| **D03.02** 保存补录后核卡片重分组、返回位置和深链；非管理员与失权角色复验；分组异常不得回落到更宽列表 | ✅ 完成（真浏览器部分除外）：补录后分组重拉（`loadGrouping`）+ 缺项清空 + 计数迁移；深链 `?classId=` 打开/关闭清 URL、陈旧 classId 清除；非管理员 / 失权角色 = 读开放但写 403、无「去维护」入口；分组端点失败 ⇒ 卡片区空态，**不**回落成更宽列表 | `test_v14_d03_cards.py`（补录后重分组 / 可见集合一致 / 非管理员与失权角色 / 非法维度 422 / 深链 404）+ `ClassTabAuthorizedView.test.tsx`（既有 7 例）+ `V14D03OntologyCards.test.tsx`（2 例） | 已有证据 + 仅补测 |
| **D03.03** 用已有继承链验证正常新建 / 父类更新 / 并发改父 / 图服务不可用，核对提交后 PG 与图关系；按失败修改 | ✅ 完成（**含 2 处修正**）：① 墓碑父类此前可被选为父类（继承链悬空）⇒ 新增「父类必须有效」校验（新建 + 改父两处）；② 并发改父丢更新 ⇒ `updateClass` 先取 `SELECT ... FOR UPDATE` 行锁。PG 与图关系逐条核对（`SUBCLASS_OF` 边的**目标 unified_id**，不是「有边」） | `test_v14_d03_inheritance.py`（9 例，含真实 Neo4j） | **需修改**（2 处） + 仅补测 |
| **D03.04** 对照 effective 计数与明细，检查父失效 / 子超期 / 候选 / 冻结版本下确认及分页总数；按已定义状态码验证 | ✅ 完成（**含 1 处修正**）：`GET /procurement-bindings?effectiveOnly=true` 的 `propertyCount` 此前用**全量**口径（候选 + 已失效子行都算）⇒ 与 `GET /effective` 自相矛盾 ⇒ 改为按生效口径。父失效 / 子超期 / 候选 / 冻结版本下确认四类场景逐条核；状态码逐条钉死（403 / 404 / 409 / 422） | `test_v14_d03_effective_bindings.py`（11 例） | **需修改**（1 处） + 仅补测 |
| **D10 的 D-03** 核对并确认 V27（菜单 13 类 / 68 叶 / 81）与 V35（指纹实为 sha256） | ✅ **确认一致**：程序定义 = 13 类 / 68 叶 / 81（`seed_menu_config.py` 的 `SECTIONS` / `ITEMS` 字面量长度 + `len(SECTIONS)+len(ITEMS)`）；指纹 = **sha256 全量 64 位十六进制、无截断**（`schema_introspection_service.py::_schemaVersion`）⇒ 与 D10 的口径**完全一致，无差异** | `d10-sync.md` + 实测命令与输出 | **确认**（并补交 D10 缺的同步件） |

## 3. 本包**不做**的事（边界）

| 不做 | 理由 |
|---|---|
| 正式联调（G1/G2 候选 + 第四批 P1-04 + G3） | 总控口径：现在做不了 ⇒ 全部标「待签署后联调」+ 复跑条件；**不**替代 G1/G2 签署、**不**把模拟结果计入 G3。 |
| 采购实际催交 / 发送 / ERP 写回 / 生产变更 | 任务书「排除询价及催货状态机、审批、外发和 ERP 写入」；本包只读采购绑定表。 |
| push / 开 PR / 合并 | 任务书纪律。 |
| 放宽本体类写权限（把 `requireAdmin` 改成 owner ACL） | 会**放宽**边界（与 D02「代码可启用（收紧写权限、不放宽任何边界）」相反）⇒ 只登记为**待决**（`read-policy.md` §4）。 |
| 修 `routing_metrics_service.py` 的 L3 恒空桶 | 归属 A 线（D-01），D10 已登记为「阻塞在作者裁决」⇒ 本包不越界。 |
| 修 `seed_menu_config.py` / `schema_introspection_service.py` 的过时注释 | D10 已在 main `40adbc3d` 修掉并加了守卫 ⇒ 本包**不重复**修，只做核对确认。 |

## 4. 本包**新增**的测试文件 ⇒ CI 基线

| 文件 | 类型 | 说明 |
|---|---|---|
| `backend/app/tests/integration/test_v14_d03_cards.py` | integration | D03.01 + D03.02 |
| `backend/app/tests/integration/test_v14_d03_inheritance.py` | integration | D03.03 |
| `backend/app/tests/integration/test_v14_d03_effective_bindings.py` | integration | D03.04 |
| `frontend/src/tests/V14D03OntologyCards.test.tsx` | 前端 vitest | D03.01 / D03.02 / D03.04 的组件级 |

⚠️ **新增 3 个 integration 文件 ⇒ 需重算 CI 基线**（P0-06 的基线是「按 `find` 排序后下标 mod 4」分片 ⇒ 新增文件会**整体轮转**分片归属）。⇒ **交 P0-06 / D07 重算**，本包**不**自行改基线文件。
