# ONT-02 增量：本体管理「类」页卡片视图（V1.2 计划 §3.1）

2026-12-16 ｜ 依据 `docs/1211/1214/QA_Development_Plan_V1.2.md` §3.1

## 1. 计划核对结论（先说分歧）

计划整体合理（7 批 25 包 / 4 条并行线 / G0–G5 里程碑都带「不满足时的回退动作」，
§3.1 的验收样例可直接转成测试用例）。实现前逐条核对现状，发现 **5 处口径分歧**，
已按下表处置并留痕（改动点都落在代码注释里）：

| # | 计划表述 | 仓内现状 | 处置 |
|---|---|---|---|
| 1 | 对象类型用「交易对象」这类**中文类型名** | `ontology_class.object_type` 是枚举 `Master/Transaction/Reference/Event`，前端 `OBJECT_TYPE_OPTIONS` 直接显示枚举值 | **沿用现有枚举**（不新建第二套类型字典 ⇒ 避免与业务对象目录的类型口径打架）。计划 W1「核实对象类型来源」的结论即此；中文化留给类型字典立项 |
| 2 | 「责任部门/人」是类的维护元数据 | `ontology_class.object_owner` **是 ACL 归属字段**：创建时由服务端从 `actor.departments[0]` 派生（DTO 不接受），并被 `AclService.assertCanModify` 用来判「owner ∈ user.departments ⇒ 可改」 | **不复用**。新增两个可空列 `responsible_department` / `responsible_user`（存**标识**：组织 code / 用户名）。把维护元数据塞进 ACL 字段 = 改一次责任人就改了权限 |
| 3 | 「未建立关联视为未填」 | 仓内没有「类 ↔ 组织/用户」的关联 | 存标识 + **服务端解析**显示名；标识解析不到 ⇒ 判未填（正好复用计划原文规则） |
| 4 | 「按稳定标识分组，避免同名合并」 | — | 分组键用标识（`organizations.code` / `users.username`），显示名另给 ⇒ 同名不同人不会被合并 |
| 5 | 「未授权类不进入组名、数量或搜索结果」 | `GET /ontology/classes` **不做**读侧过滤（只对写做 owner ACL）；既有契约「非 admin 仍可读类与属性」 | 分组端点与类列表**同口径（都开放）** ⇒ 列表与卡片集合必然一致。计划该句的「未授权」在**本体类**语境下不成立（读开放）；在**业务对象目录**语境下成立（对象级授权）⇒ 归 ONT-01 的目录侧 |

## 2. 交付了什么

### 2.1 后端

| 改动 | 位置 |
|---|---|
| 迁移 0216：`ontology_class` 增两列（`responsible_department` / `responsible_user`，均可空，**零数据回填** ⇒ 存量类自然落在「待维护」） | `alembic/versions/0216_ontology_class_responsibility.py` |
| 读模型加两字段 + 写入接受两字段（**与 `object_owner` 分开**） | `app/domain/schemas.py`、`app/services/ontology_service.py` |
| 分组服务：授权裁剪 + 名称解析 + 缺项判定 + 两种分组（纯函数可单测） | `app/services/ontology_class_grouping_service.py` |
| 读模型 schema：组标题只给 `kind` + `key`（**展示文案走 i18n**，服务端不写死中文） | `app/schemas/ontology_class_grouping.py` |
| 端点 `GET /api/v1/ontology/classes/grouping?dimension=type\|owner`（**声明在 `/classes/{id}` 之前**，否则 `grouping` 会被当 `{id}` 解析） | `app/api/v1/ontology.py` |

**缺项判定**（计划原文规则，三项分别判）：空值 / 空白字符串 / **标识解析不到** ⇒ 未填。
**待维护类数去重**：同一类缺多项只计一次。

**分组规则**：按类型 ⇒ 同类型集中，缺类型归「待维护对象类型」；
按责任 ⇒ 先部门后责任人（两级），缺部门归「待维护责任部门」（组内仍按责任人分组），
缺责任人归「待维护责任人」，两项皆缺 ⇒ 落在「待维护责任部门 / 待维护责任人」。

### 2.2 前端

- 「类」页加**视图切换**（列表 / 卡片）；卡片视图按类型 / 按责任两种维度分组，
  组标题可展开收起、显示类数量，「仅看待维护」筛选 + **去重后**的待维护计数；
- 卡片显示类名称、类编码、对象类型、责任部门、责任人、维护状态（待维护时逐项列出缺项）；
- 有写权限的点「去维护」⇒ 打开**现有类编辑表单**并定位到首个缺项字段；
- 类编辑表单新增「责任部门 / 责任人」两个选择项（候选来自 `organizations` / `users`）。

## 3. 测试

| 范围 | 结果 |
|---|---|
| 后端新增 `test_ontology_class_grouping.py`（8 条：类型分组 / 未建立关联 / 责任两级分组 / 授权裁剪 / admin 全量 / 非法维度 422 / **同名不同人不合并** / **仅缺部门保留责任人**） | **8 passed** |
| 后端本体相关回归（`-k "ontology"`） | 505 passed，**1 条既有红** `test_ontology_api.py::testSyncMissingEmbeddings`（**已验证与本次改动无关**：在干净 HEAD worktree + 全新测试库上同样红 ⇒ 计数断言依赖 id 序列/seed 形态，见 §4 U3） |
| 前端新增 `OntologyClassCard.test.tsx`（9 条：分组渲染 / 计数 / 缺项提示 / 去维护回调 / 只读无按钮 / 仅看待维护 / 维度切换 / 责任两级 / **筛选沿用** / 展开收起） | **9 passed** |
| 前端新增 `ClassTabAuthorizedView.test.tsx`（4 条：authorizedOnly 列表裁剪 / 未开启保持原语义 / 切卡片后集合一致 / **保存失败**） | **4 passed** |
| 前端本体相关回归（12 个文件） | **161 passed**（含深链用例 + 403 提示用例） |
| 后端分组/验收/写闸门回归（分组 8 + 验收 2 + 写闸门 + ontology_api） | **64 passed**（唯一红 `testSyncMissingEmbeddings` = **既有 flake**，已验证与本次无关） |
| 前端类型检查 `tsc -b` | 通过 |

## 3.1 用户实测反馈的三个问题（2026-12-16 14:00）

| # | 反馈 | 根因 | 修法 |
|---|---|---|---|
| 1 | 「维护了部门和责任人，保存成功后仍提示待维护、实际没保存」 | **保存载荷没带新字段**：`handleSubmit` 的 payload 只提交了 `objectType`/`objectOwner` ⇒ 后端 `exclude_unset` 视为未修改 ⇒ 两列始终为 NULL | 载荷补 `responsibleDepartment`/`responsibleUser`（清空显式传 null）；保存成功后**重新拉取分组**（否则卡片仍显示旧缺项标记）；刷新放在 toast **之前**（toast 抛错不能连带跳过刷新） |
| 2 | 「编辑窗口里还有第三个『责任部门/人』输入框，是不是没用了」 | 它是 **ACL 归属**（`object_owner`：创建时由服务端从操作者部门派生，DTO **不接受** ⇒ 改了也不生效），**不是**维护元数据 | 改为**只读 disabled + 说明气泡**（与表单里的「责任部门 / 责任人」明确区分）；载荷**不再发** `objectOwner`（发了也是被忽略的幻觉） |
| 3 | 「有主数据类型的类却没有主数据类型的分类；已维护的应在上、缺少的在下」 | 类型组的服务端 `label` 为 null ⇒ 前端落到「未命名类型」；组序是服务端的「首次出现序」 | 组标题改用**枚举中文名**（`enums.objectType.*`，与表单「对象类型」下拉一致：主数据 Master / 交易单据 Transaction / …）；组序改为**已维护在前、「待维护…」组最后**，类型组按枚举固定序 |

## 4. 未完成 / 已知取舍（如实登记）

| 编号 | 事项 | 说明 |
|---|---|---|
| U1 | ~~列表与卡片可见集合一致性只对 admin 成立~~ | **已收口**：`ClassTab` 新增 `authorizedOnly` 开关（**只在本体管理页开**），列表按分组端点返回的授权集合裁剪 ⇒ 列表与卡片可见集合一致；对象工作台的「管理本体类」抽屉保持原语义（那里由**对象范围**决定）。分组端点失败 ⇒ **回退不裁剪**（可用性优先；真正的边界在服务端） |
| U2 | ~~卡片视图分页未做~~ | **已收口**：分组内**增量分页**（每组默认 12 张，「显示更多（还有 N 个）」按批展开）—— 计划 W1「先筛选、分组和计数，再分页加载卡片」的落地形态。**筛选条件沿用**也已做（切视图不丢筛选） |
| U3 | 既有红 `test_ontology_api.py::testSyncMissingEmbeddings` | 与本次改动无关（干净 HEAD 同样红）：断言「同步插入的 ontology_id 去重数 == 缺失类数」在**属性向量也被写入**时不成立（类 id 与属性 id 同号会互相抵消）⇒ 需单独修测试口径 |
| U4 | ~~卡片标题进入类详情未做~~ | **已收口**（抽屉式）：卡片标题可点 ⇒ 打开类详情抽屉（类字段 + 该类属性清单）。**为什么是抽屉不是路由**：仓内没有「类详情」路由，新开路由要牵深链/菜单守卫/面包屑/ACL 入口，抽屉与既有「管理本体类」抽屉同款、改动面最小 |
| U6 | **详情按 id 直取的读侧 ACL** | **结论：本体类/属性的读是「开放」的，不加读侧 ACL**。既有契约锁着「非 admin 仍可读类与属性」（`test_ontology_class_property_write_gate`）—— 本体类是**共享知识资产**，只有**写**受 owner ACL 约束。⚠️ 我第一版按 owner ACL 收紧读侧 ⇒ **打破了既有契约**（CI `integration shard 0` 因此红），已撤回。⇒ ONT-01「详情直接访问复核」的落地形态 = **详情与列表同口径（都开放）**；「隐藏对象不露名称与计数」属**业务对象目录**（对象级授权，P0-01 资产键），**不在本体类页范围** ⇒ 留待 ONT-01 在目录侧做 |
| U7 | 类详情**深链**未做 | **已收口**：本体管理页把选中类写进 URL（`?classId=<id>`）⇒ 复制链接直达；抽屉按 id 取类 + 属性（读开放 ⇒ 不存在无权场景） |
| U5 | ~~同名不同人 / 仅缺部门 的分组用例~~ | **已收口**：后端两条用例（同名显示名不同用户名 ⇒ 两个责任人组；仅缺部门 ⇒ 落「待维护责任部门」且**保留已知责任人**）；前端补「保存失败：弹窗不关、卡片仍待维护」 |

## 4.1 迁移链连续升级验证（P0-06 计划行）

隔离库 `qa_metadata_test_migchain`：

| 步骤 | 结果 |
|---|---|
| `alembic upgrade 0205` | 从零建到 0205 ✓ |
| `alembic upgrade head`（0205 → 0216 连续 11 个迁移） | **全绿** ✓（含 0213 可空化、0214 能力维度、0215 对象↔KPI、0216 责任归属） |
| 落地核对 | `business_object_kpi` / `claim_evidence` / `data_permission_grant` 三表在位；`ontology_class.responsible_department` / `responsible_user` 两列在位 ✓ |
| `alembic downgrade 0215` → `upgrade head` | 往返可逆 ✓ |
| `alembic check`（漂移） | **本次改动零新增漂移** ✓（0216 的列注释与 ORM 声明逐字一致；仓内既有漂移 `procurement_chase_*` / `entity_mapping` FK / `procurement_object_reconciliation_journal` 是**历史存量**，非本次引入） |

## 5. 关联

- 计划：`docs/1211/1214/QA_Development_Plan_V1.2.md` §3.1
- 同批变更：`Harness/changes/2026-12-15-ont-02-batch2/summary.md`（工作台主体）
- 守卫：`backend/app/tests/integration/test_menu_baseline_snapshot.py`（菜单基线，同日）
