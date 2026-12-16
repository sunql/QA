# D03 · ONT-02 —— 执行清单登记

2026-12-16 ｜ 包号 **D03 · ONT-02** ｜ 基线 SHA `12699c55`

登记口径（任务书第 1 节要求逐项登记）：
**已有证据** = 主干已有实现 + 本包已复跑通过；
**仅补测** = 行为已正确，本包只补自动化断言；
**需修改** = 确认缺陷 ⇒ 已先写失败测试再最小修改；
**外部待验** = 本包无法在隔离环境取得证据 ⇒ 写明原因与复跑命令。

---

## D03.01　核 #219 是否已合并；比较共享读与按部门读；列源表/字段/责任信息的页面、接口与批准依据

| 子项 | 登记 | 证据 / 动作 |
|---|---|---|
| #219 是否已合并 | **已有证据** | `git log`：`3271b723 feat(ont02): 类详情抽屉 + 深链` 已在 main（`12699c55` 的祖先）⇒ 以主干实现为准，**未复制抽屉** |
| 共享读 vs 按部门读 | **已有证据 + 仅补测** | 口径 = **读开放**（本体类/属性是共享知识资产）；写受归属 ACL。<br>既有：`test_ontology_class_property_write_gate.py`（非 admin 仍可读 / 非 admin 写 403）、`test_ontology_class_grouping.py::test_grouping_keeps_read_open_same_as_list`。<br>本包补：`test_v13_d03_ont02_read_policy.py` 7 条（四条读路径同口径 + reader/admin 读集合逐项一致 + 写 403） |
| 源表 / 字段 / 责任信息 × 页面 / 接口 / 批准依据 | **仅补测（文档交付）** | `read-policy.md` §2 的矩阵；逐格有自动化节点或「代码级结论」标注 |
| 未确认前不得扩大范围 | **遵守** | 本包**未新增任何读侧限制**；「隐藏对象不露名称与计数」明确归 D02（目录侧） |
| 不得用前端隐藏代替后端限制 | **遵守** | 写闸在服务端（`requireAdmin` + `assertCanModify`）；本包用 403 断言证明；前端隐藏只是体验层 |

## D03.02　卡片标题 / 键盘 / classId 打开详情；属性主外键；刷新、关闭、非法链接、切换还原筛选；分组失败不得显示未核权记录

| 子项 | 登记 | 证据 / 动作 |
|---|---|---|
| 卡片标题打开详情 | **已有证据** | `ClassTabAuthorizedView.test.tsx::点卡片标题进入类详情`（#219 已带） |
| **键盘**打开详情 | **仅补测** | 本包新增 `V13D03OntologyClassDetail.test.tsx::卡片标题可用键盘（Enter）打开类详情`（标题是原生 `<button>` ⇒ 天然可达） |
| **classId** 打开详情（深链） | **已有证据 + 需修改** | 已有：`OntologyPage.test.tsx::深链 ?classId=<id> 直达类详情抽屉`。<br>**缺陷 G3/G4**：URL 的 `classId` 消失 ⇒ 抽屉不关（陈旧 `classId`）；换类 ⇒ 旧卡片的显示名串味 ⇒ 已先写失败测试再最小修改（见 `verification.md` §4） |
| 属性**主外键**正确 | **仅补测** | 本包新增断言：抽屉同时渲染「主键」「外键」标记，且属性清单只取目标类（`listPropertiesByClass(1)`） |
| **刷新** | **需修改** | **缺陷 G5**：卡片视图下点「刷新」不重拉分组 ⇒ 卡片停在旧快照。已先写失败测试再最小修改（`refreshAll`） |
| **关闭** | **已有证据 + 仅补测** | 已有：关闭 ⇒ `onDetailChange(null)`。本包补：关闭后抽屉消失 + URL 无 `classId`（V13-02） |
| **非法链接**（不存在的 classId） | **需修改** | **缺陷 G2**：404 ⇒ 永久 loading、无提示。已先写失败测试再最小修改（`failure` 状态 + 「该类不存在」提示）；后端补断言 404 |
| **切换还原筛选** | **已有证据** | `OntologyClassCard.test.tsx::沿用当前筛选条件（切换视图不丢筛选）`（列表 ⇄ 卡片共用同一 `filters` 状态） |
| **分组失败不得显示未核权记录** | **仅补测** | 本包新增：分组端点失败 ⇒ 卡片区为空态、**不渲染任何类记录**（不显示未核权数据） |

## D03.03　复测类型 3+2、采购部 4+缺部门 1、待维护 3；补到货通知负责人后张敏组 3、待维护 2、仅看待维护立即更新；同名异人、只缺部门、跨 12 张、保存失败

| 子项 | 登记 | 证据 / 动作 |
|---|---|---|
| 类型 3+2 | **已有证据** | `test_ontology_class_grouping_acceptance.py::test_sample_matches_plan_expected_counts`（Transaction=3 / pendingType=2 / total=5） |
| 采购部 4 + 缺部门 1 | **已有证据** | 同上（department:purchase=4 / pendingDepartment=1） |
| 待维护 3 | **已有证据** | 同上（pendingCount=3，两种维度一致、去重） |
| 补到货通知负责人后张敏组 3 / 待维护 2 | **已有证据** | `::test_maintaining_owner_moves_card_out_of_pending` |
| 仅看待维护**立即**更新 | **已有证据 + 仅补测** | 已有：`ClassTabAuthorizedView.test.tsx::保存成功后：卡片不再显示「待维护」`（分组被重新拉取）；本包补 e2e 视觉证据（`03-card-after.png`，待维护 3→2） |
| **同名异人** | **已有证据** | `test_ontology_class_grouping.py::test_same_display_name_different_users_are_not_merged`（分组键=username） |
| **只缺部门** | **已有证据** | `::test_only_department_missing_keeps_known_owner`（落 pendingDepartment 且保留已知责任人） |
| **跨 12 张** | **已有证据** | `OntologyClassCard.test.tsx::组内卡片过多时按「显示更多」增量展开`（默认 12 张 + 批量展开） |
| **保存失败** | **已有证据** | `ClassTabAuthorizedView.test.tsx::保存失败：弹窗保持打开，卡片仍是「待维护」` |
| **补录前后脱敏截图** | **需修改（本包新增）** | 共享 e2e 链不 mock 登录态 ⇒ 既有 e2e 在本机全红（既有红 E4）⇒ 本包**自包含**新增 `frontend/e2e/v13-d03-ontology-class-card.spec.ts`（浏览器层 mock，**数据全为虚构**），产出 `evidence/01..05*.png` |

## D03.04　更新责任字段不得改 object_owner；普通只读用户不能写；复测工作台范围、冲突保留、旧入口与浏览器返回

| 子项 | 登记 | 证据 / 动作 |
|---|---|---|
| 更新责任字段**不得改** object_owner | **仅补测** | 本包新增 `test_updating_responsibility_fields_keeps_object_owner`（admin 改责任字段 ⇒ 归属列逐字不变）+ `test_object_owner_cannot_be_declared_by_client`（客户端声明 `objectOwner` ⇒ 归属列不变；⚠️ 当前 DTO 未设 `extra="forbid"` ⇒ **静默忽略**，已登记为 X-5 待决） |
| 普通只读用户**不能写** | **已有证据 + 仅补测** | 既有：`test_ontology_class_property_write_gate.py`（非 admin 写类/属性 ⇒ 403）。本包补：非 admin **只改责任字段**也 403（`test_reader_cannot_write_responsibility_fields`） |
| 工作台**范围** | **已有证据** | `test_ont_02_acceptance.py::TestObjectScope`（本包整文件复跑通过） |
| **冲突保留** | **已有证据** | `::TestOptimisticConcurrency::test_c05_second_writer_gets_conflict_and_keeps_input`（后提交者 409 + 输入保留 + 服务端值不被覆盖） |
| **旧入口**（原五页签与原权限） | **已有证据** | `::TestLegacyRegression` + `::TestObjectQueryAccess`（本包整文件复跑通过） |
| **浏览器返回** | **需修改** | **缺陷 G3**：URL 去掉 `classId` ⇒ 抽屉不关 ⇒ 陈旧 `classId`（V13-02）。已先写失败测试再最小修改 |
| U1 / U5 留 P1-04 | **遵守** | 本包**未**实现 U1（fork 复制过滤）/ U5（草稿审批）⇒ 明确留 P1-04（另一条线） |
| 草稿审批留 ONT-03 | **遵守** | 本包**未**碰草稿审批 ⇒ 留 ONT-03 |

---

## 本包**未执行**项（不生成空报表）

| 编号 | 项 | 原因 | 复跑命令 |
|---|---|---|---|
| N-1 | 生产（AUTH_MODE=real）下未登录 ⇒ 401/403 | 本地/测试是 stub 模式（无头请求回落含 admin 的默认桩身份）⇒ 测不出 real 语义；不部署生产 | 生产同构环境：`curl -i http://<host>/api/v1/ontology/classes`（无 Authorization）⇒ 期望 403 |
| N-2 | 语义搜索（`GET /ontology/search`）在读开放下的运行时用例 | 需 Milvus 已同步向量 + 本地 embedding 服务；**Milvus 为共享实例**，本轮不写共享集合 | `MILVUS_TEST_DB_NAME=qa_v13d03 uv run pytest -q -p no:randomly app/tests/integration/test_ontology_api.py -k search`（先跑 `POST /ontology/embeddings/sync`） |
| N-3 | 非 admin 真机深链展示（名称而非编码） | 需真机 + 真实非 admin 账号（本包无生产访问权） | 真机：非 admin 打开 `/ontology?classId=<id>` ⇒ 抽屉应显示部门/责任人**名称** |
| N-4 | 真机（真实后端 + Milvus + Neo4j）的端到端联验 | 本包是隔离环境取证；生产联验属发布负责人职责 | 见 `rollback.md` §4 的回退演练步骤（发布负责人执行） |
