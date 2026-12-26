# 变更：v152-int-07 · V1.5.2 INT-07 权限、证据与 G1 复验（D1）

- **日期**：2026-12-27
- **包号**：**D1 · INT-07**（D 线 · 平台与运营 · P0 · 第 1 批）
- **分支 / worktree**：`feat/v152-d1` / `.worktrees/v152-d1`
- **基线**：`origin/main` `31f910ee31f3b4b8bee16a38ecb1cb3edaddb023`（未 rebase/merge）
- **迁移**：**无**（head 仍 `0232`，唯一）
- **测试库**：`qa_metadata_test_v152_d1@localhost:5434`（专用可销毁隔离库）
- **状态**：**已完成（增量证据 + 首日身份契约 + G1 材料）**；**G1 未代签**；**未 push / 未开 PR / 未合并**
- **沿用归档**：`Harness/changes/2026-12-22-v15-int07/`（V1.5 #284）、`Harness/changes/2026-12-22-v15-b6-delete-auth/`（#290）

## 1. 结论

| 判定 | 结论 |
|---|---|
| **能否交接** | **能**：`permission-matrix.csv`（协议 `v152-int07-matrix-v1`）+ 真实 Bearer 拒绝样例 + `J04-decision.md` + `G1.md` + `prod-pending.md` 已交付 |
| **能否通过验收** | **有条件 / 不得判 G1 通过**：11 项逐项可查（8 通过 / 3 待验 / 0 阻断 / 0 经批准不适用），阻断性越权 0；但 J04 策略未裁决（`J04-decision.md`）、J07 治理角色不存在、J08 存量口径未决、B5 同版三轮与独立门禁未到位、生产待查全 UNKNOWN |
| **是否可启用** | **否**：生产未知项未放行；口径未决；外部真实客户端委托成功路径不可达 |
| **可合并 / 可联调 / 可验收** | 可合并：是（无生产代码改动）；可联调：是（身份与拒绝样例可复用）；可验收：有条件；可启用：否 |

## 2. 改动

**零生产代码改动**（`git diff --stat 31f910ee..HEAD -- backend/app` 仅 `tests/`）；**零迁移**；**零公共配置改动**。

| 文件 | 变更 |
|---|---|
| `backend/app/tests/integration/test_p0_09_v13_d07_doc.py` | 追加 **3 条** J04 V1.5.2 用例（存量历史整条隔离 / 数据面保留+续问重算 / 数据收窄） |
| `backend/app/tests/integration/test_v15_int_07_permission_matrix.py` | **新增文件** **4 条**真实 Bearer 权限矩阵用例（本体+table-acl / 文档删除+密级+相邻 PUT / 数据源维护现状 / A·A+B·撤权·admin 数据范围） |
| `Harness/changes/2026-12-27-v152-int-07/` | 归档：六件套 + `permission-matrix.csv` + `J04-decision.md` + `G1.md` + `prod-pending.md` + `artifacts/matrix-*.json` |

**本地提交（未 push）**：
- 测试提交：`480b727e` `feat(int07): V1.5.2 增量复验——J04 两条路径与真实 Bearer 权限矩阵`
- 归档提交：本提交（`docs(int07): …`，见 `git log -1`）

## 3. 实测（真实 PostgreSQL + 完整 API 链路；pytest 串行）

| 项 | 结果 |
|---|---|
| 新增/补测用例（5 个文件中的本包改动面 23 节点） | **23 passed**（A=6、B=4、C=13） |
| 任务书 §5 指定 3 套件 | **13 passed**（`test_v15_int_07_int05_rejection.py` 2 + `test_v15_int_07_run_visibility.py` 6 + `test_v15_int_07_wiki_audit.py` 5） |
| 全部 28 个套件同版复跑（批次 E） | **382 passed, 2 skipped, 1 warning in 320.46s，exit 0** |
| 跳过（单列，非失败） | ① `test_v14_a03_citation_export_and_revoke.py:459` 未设 `P103_V14_A03_EVIDENCE_DIR`；② `test_v15_int03_fusion.py:287` 未配置真实模型档环境变量 |
| **阻断性越权** | **0**（无任何断言观察到越权内容外泄） |
| **未跑** | B5 同版三轮（阻塞）、独立门禁（未运行，合并后按 B03-P0-06）、生产待查 15 项（UNKNOWN）、A5/C1 联调回执（待收）、真实多副本部署（本机副本数=1） |

> 重试记录：新增矩阵文件首轮 1 条失败是**测试自身缺陷**（`expire_all()` 后访问 ORM 属性
> 触发 `MissingGreenlet`），两次只改测试代码（先改 int id、再改 username 捕获），最终批次 E
> 全绿；生产代码未改。逐条命令/环境/角色/开关/输入摘要/预期/实际/退出码见 `verification.md`。

## 4. C01–C09 逐条结论（详见 `G1.md` §2）

| 编号 | 处置 | 结论 | 关键证据 |
|---|---|---|---|
| C01 | 复 | **通过** | `test_p0_09_t01_asset_key_gate.py`；`test_p0_09_v13_d07_scope.py`（J01/J03） |
| C02 | 联 | **待验**（技术红线通过；J04 裁决 + 联调回执） | `test_p0_09_t02_visible_history.py`；新增 3 条 J04；`J04-decision.md` |
| C03 | 联 | **待验**（独立侧通过；联调回执未到） | `test_p0_09_batch1_recheck.py`；`test_p0_07_v13_d05.py::test_d05_03b/03c/03d` |
| C04 | 验 | **待验**（技术断言通过；J07/J08 口径未决） | J06/X01/X03/J07/J08 套件；`test_v14_d06_history_ownership.py::test_d06_03/04`；`test_v15_int_07_run_visibility.py` |
| C05 | 联 | **通过（隔离副本）**（真实多副本单列） | `test_v14_d08_tool_disable_matrix.py`；`test_agent_orchestration_worker_claim.py`；研究任务租约套件 |
| C06 | 验 | **待验**（材料已交；B5 三轮阻塞） | `G1.md` §1–§5；`prod-pending.md` |
| C07 | 复 | **通过** | `test_v15_int_07_int05_rejection.py`；D05 权威不可用 503；会话审计失败 503 |
| C08 | 验 | **通过（隔离环境）**（生产恢复演练未开展） | `test_d05_03c/03d`；ONT-06 缓存版本；`test_d06_04` 恢复五面；`rollback.md` |
| C09 | 复 | **通过（隔离夹具；#290 已合并，生产待发布后复验）** | `test_document_delete_v2_shadow.py` B6 7 用例；真实 Bearer 矩阵 |

## 5. 下游交接物（T07）

| 交付物 | 路径 | 接收人 |
|---|---|---|
| 权限矩阵（协议 `v152-int07-matrix-v1`） | `Harness/changes/2026-12-27-v152-int-07/permission-matrix.csv` | 全部线、发布负责人 |
| 拒绝样例（实际请求/响应摘要） | `Harness/changes/2026-12-27-v152-int-07/artifacts/matrix-{ontology-acl,document,datasource,data-scope}.json` | 全部线 |
| J04 裁决单（待业务+安全） | `Harness/changes/2026-12-27-v152-int-07/J04-decision.md` | A 线（A5）、业务/安全负责人、发布负责人 |
| G1 材料（11 项 + C01–C09 + 联验台账） | `Harness/changes/2026-12-27-v152-int-07/G1.md` | 发布负责人、全部线 |
| 生产待查表（15 项） | `Harness/changes/2026-12-27-v152-int-07/prod-pending.md` | 发布负责人、运维 |

**统一业务样本 / 版本**：采购 D1–D7，固定日 2026-12-14，单位 件；A=2 行 60 件 / 追问甲=1 行 30 件 / A+B=3 行 140 件；`V15-ORG-A` ↔ snapshot `PROC-2026-12-14` ↔ `POLICY-PROC-001` ↔ #287 batch `v15-int03-revoke` sha `c32d55026b274a1bbffd16c8bb4de954f668d071`。
**接收回执**：待收（协作方未就绪时已先完成独立验证；见 `G1.md` §5）。

## 6. 遗留阻塞与复跑条件

| 阻塞 | 责任方 | 解除 / 复跑条件 |
|---|---|---|
| J04 策略裁决（整条隔离 vs 保留获准事实+授权重算） | 采购业务负责人 + 安全/权限负责人 | 签署 `J04-decision.md`；按选择回填/补测并复跑 `test_p0_09_v13_d07_doc.py` + J02 套件 |
| B5 同版三轮 + 独立门禁 | B5（INT-08）/ 发布负责人 | 冻结候选 + 三轮完整 CI + 独立门禁；本包不另跑 |
| CI 基线重算 | B5 / 合并负责人 | 本包新增 1 个 integration 文件 + 7 个节点（`baseline.md` §5），合并后一次重算并登记 `ci-core-test-set.json`；**未改 `baseline.csv`** |
| J07 治理角色（D-02） | 签署人 | 角色落库后补角色矩阵用例并复跑 `test_session_guard_api.py` |
| J08 存量无依赖口径（D-03/D-04） | 签署人 + 业务责任人 | 裁决后改写 N05 哨兵断言并复跑 |
| D-05/D-06 Wiki 审计/角色门 | Wiki 治理线 + 发布负责人 | 方案批准后补断言 |
| D-07 流式单帧后撤权策略 | 发布负责人 + 安全责任人 | 策略核定后补中途撤权用例 |
| D-B6-04 文档 POST/PUT 相邻写面 | 业务责任人 + 发布负责人 | 批准后另立包收紧并改矩阵 sentinel |
| 数据源维护 CRUD 权限 | 产品 + 业务责任人 | 裁定后另批改守卫并改矩阵 sentinel |
| 生产待查 15 项（含 B6 生产待发布后复验） | 发布负责人 / 运维 | 只读核对按 `prod-pending.md`；**禁止生产试删** |
| A5/C1 联调回执；下游接收回执 | A5 / C1 / 各线 | 同一样本/运行号回填 `G1.md` §5 |
| INT-05 外部客户端成功路径 | INT-04 + INT-05 | 交付已发布应用 + 测试身份 + 授权委托 |

## 7. 纪律遵守

- 未改生产代码 / 未加迁移 / 未改公共配置；未触碰生产（未连生产库、未部署、未改配置、**未轮换任何密钥——`SECRET_KEY` 绝不轮换**）。
- **未代签** G1～G5；J04 裁决单签署区留空；生产未知项**未写 0 / 未写已核对**。
- **未给已有管理员保护的语义激活接口叠加守卫**（核实 `main.py:969-984` include 层 `requireAdmin` + `test_semantic_release_route_auth.py` 9 路由全 admin）。
- 未重复开发各模块权限引擎；复用既有证据同版复跑；相邻写面按未收紧现状记 sentinel（非批准）。
- 未知/阻塞项不转通过；测试跳过/未跑单列；未修改测试门槛或 `baseline.csv`。
- 未 push、未开 PR、未合并。
