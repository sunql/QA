# D07 · V1.4 —— 摘要（跨线增量联合验收与 G1）

QA-System　｜　Harness V1.4　｜　P0-09　｜　分支 `feat/v14-d07`　｜　基线 `origin/main` `9b375b1f`
｜　日期 2026-12-19　｜　**本包是验收包（零生产代码改动）**

## 0. 一句话

**J01–J08 + X01–X03 全部落到可重放节点并复跑全绿（168 条实测、退出码全 0）；
本轮最重要的增量是把「X02b / X03 实际由哪一层拒」拆成三条互不串扰的防线并用 1:1 变异钉住；
三栏判定 = 代码 PASS / 场景 PASS（3 项待决）/ 生产 UNKNOWN（不放行）。**

## 1. 复用 / 改动 / 实测 / 阻塞 / 下一动作（任务书 §6 要求）

### 1.1 复用（沿用，未重跑）

| 复用物 | 位置 | 说明 |
|---|---|---|
| J01–J08 表 + 六件套 | `Harness/changes/2026-12-16-v13-d07-p0-09/` | **PR #238 已合并 ⇒ 沿用**；本包只做**增量** |
| G1 代码维度三轮 | `Harness/changes/2026-12-17-v13-three-round-g1/` | 候选 `29e189eb` / run `50034312600`：三轮全 success、失败 0/0/0、headSha 逐字节一致 |
| 核心检查独立核对 | `check_core_test_set.py --run 50034312600` ⇒ exit 0 | 51 核心集成套件 0 缺失、9 作业全 success |
| 恢复对账 | `Harness/changes/2026-12-16-v13-b03-p0-06/restore-check.csv` | **57/57 PASS** + 负例 NC-1..NC-4 **四条全部检出**（exit 1）|
| D05 `_Gate` 屏障夹具 | `Harness/changes/2026-12-16-v13-d05-p0-07/` | **本包未另建夹具** |
| 共享夹具 | `backend/app/tests/integration/p009_d07_support.py` | 本包新增用例复用，**未改**（sha256 `a94c6e49…2747`）|
| 上游 13 包交接物 | 见 `platform-extra.csv` 的「上游交接物」列 | **只引用，不重跑其验证** |
| D07 差异台账 | `Harness/changes/2026-12-17-v14-d07-ledger/README.md` | **在其上续写**（新增「V1.4 · D07 已交」节 + 第 7 项阻断）|
| CI 基线 | `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv` | **1318 行**（main `e7e1eeb0` **二次重算**：1317 → 1318，**650 个核心节点换片** —— C03 的新文件按字母序排在 integration 列表很靠前 ⇒ 其后所有 integration 节点整体 +1 轮转）；失败集合对差按**新归属**比对 |

### 1.2 改动

| 文件 | 行数 | 性质 | 理由 |
|---|---|---|---|
| `backend/app/tests/integration/test_v14_d07_layers.py` | **新增**（3 用例）| 测试 | **拒绝层归属**（会话级 / 逐条指纹 / 逐条资产级）—— V1.3 归档未写明，属**假绿**风险面 |
| `Harness/changes/2026-12-17-v14-d07/`（9 文件）| **新增** | 归档 | 本包交付物（任务/设计/验证/回退/摘要 + 5 张表）|
| `Harness/changes/2026-12-17-v14-d07-ledger/README.md` | **续写**（+26 行）| 归档 | 台账续写（**未另起台账**）|
| **生产代码** | **0 行** | — | `git diff --stat` 对 `backend/app` 非测试路径**为空**；三组变异**已还原并复验** |

### 1.3 实测（命令与退出码）

| 批 | 命令（全部经 `qa_pytest_lock.py` 串行） | 实际 | 退出码 |
|---|---|---|---|
| 起始套件（8 文件）| `pytest -vv -p no:randomly test_p0_09_t01_asset_key_gate / t02_visible_history / t03_public_example / test_p103_dependency_contract / test_p0_09_batch1_recheck / test_p0_09_v13_d07_doc / test_p0_09_v13_d07_scope` | **64 passed in 115.27s** | **0** |
| 平台类 A | `pytest -q … test_v14_d02_maintenance_scope / test_v14_d08_tool_disable_matrix / test_v14_b04_feature_rule_cache / test_v14_b04_registry_invalidation` | **37 passed in 62.37s** | **0** |
| 平台类 B | `pytest -q … test_v14_d09_route_dedup / test_v14_d09_startup_validation / test_v14_d01_role_snapshot / test_v14_a05_runner` | **49 passed in 27.65s** | **0** |
| 平台类 C | `pytest -q … test_v14_d01_joint_surfaces / test_v14_c02_review_paths_audit / test_v14_c02_wiki_import_lifecycle` | **15 passed, 29 warnings in 18.57s** | **0** |
| **⭐ 新增拒绝层** | `pytest -vv -p no:randomly test_v14_d07_layers` | **3 passed in 7.10s** | **0** |
| 变异 M1 | 同上（删 `getSessionMessages` 的 `revalidateSessionReadAccess`）| **1 failed, 2 passed** | **1** |
| 变异 M2 | 同上（`_evaluateVisible` 指纹比对置 False）| **1 failed, 2 passed** | **1** |
| 变异 M3 | 同上（`chat_context._loadRecentRounds` 逐条过滤置 False）| **1 failed, 2 passed** | **1** |
| 还原复验 | 同上 + `git diff --stat`（**空**）| **3 passed in 9.36s** | **0** |
| 迁移 | `alembic upgrade head`（专用库）| head = **0218** | **0** |

⇒ **168 条用例实测全绿，退出码全 0**；**3 组变异各自 1:1 精确杀死 1 条用例** ⇒ 新增用例**非假绿**。

### 1.4 阻塞 / 未决（**本包不代签**）

| # | 项 | 技术结果 | 决策状态 | 责任方 |
|---|---|---|---|---|
| 1 | **J04 混合依赖口径**（整条隔离 vs 保留有权数值）| PASS（红线已守；实际口径 = **整条隔离**，比字面更严）| ⚠️ **未决**；⭐ **向 A05 核的结果 = A05 未提供 J04 技术样本**（样本集 = D1–D7 采购 SQL，零 citations；撤权场景标「未执行」）⇒ **批准前不放宽** | **签署人** |
| 2 | **J07 治理角色** | 无主/混合/管理员部分 PASS | ⚠️ **未决** —— 治理角色**仓库中不存在**；D06 明示不签 | 仓库负责人 / 签署人 |
| 3 | **J08 缺依赖口径** | unknown 标记 + 恢复重判 PASS | ⚠️ **未决** —— 口径 A（现实现，存量不隔离）vs B（一律隔离，影响全部存量回答）；D06 明示「**本轮不签该项验收**」| 签署人 / G1 |
| 4 | **生产六项** | — | ⏸ **全部 UNKNOWN**（调度身份 / 资产歧义 / 凭据轮换 / 多副本传播 / 登录限流退化 / 文档删除授权面）⇒ **计数未知不写 0** | 见 `prod-pending.csv` |
| 5 | **C03 活跃任务回收** | ✅ **PASS —— 本包首次复跑其判据用例 27 passed**（exit 0）| ✅ **已合入 main**（merge `e7e1eeb0`，本包执行期间合并）⇒ **纳入代码栏**；其多副本 SSE 阻塞仍归 P1-06 | —（已闭合）|
| 6 | **工具停用真实多副本** | 三层 PASS | ⚠️ **BLOCKED-下游**（本批不部署）| D08 |
| 7 | **对象维护真浏览器 / 域内维护者身份** | 服务端矩阵 PASS | ⚠️ **BLOCKED** | 业务侧 + 外部环境 |
| 8 | **同候选三轮证据的版本适用性** | 三轮 PASS（冻结在 `29e189eb`）| ⚠️ **不覆盖当前主干 `9b375b1f`** ⇒ 最终 SHA 变化后**须重新取证** | 发布负责人 / B03 |
| 9 | **CI 基线重算义务** | — | 本包新增 1 个 integration 文件 ⇒ **需重算**（禁止分批） | 合并负责人 |

### 1.5 下一动作

| 序 | 动作 | 触发条件 / 责任人 |
|---|---|---|
| 1 | **签署人裁决三项待决**（J04 口径 / J07 治理角色 / J08 缺依赖口径）| 立即可做；**D07 不代签** |
| 2 | **生产六项只读核对**（调度身份 / 资产歧义 / 登录限流实况 / 文档删除授权面）| 生产只读连接 + 维护窗口；运维 + 发布负责人 |
| 3 | **provider 旧 key 吊销**（6 把 LLM + 1 把 embedding）| 用户在 provider 后台；**SECRET_KEY 绝不轮换** |
| 4 | **多副本失效传播观测** | 生产部署完成 + 受控灰度窗口；发布负责人 |
| 5 | **最终 SHA 变化后按新候选重新取证**（同候选三轮 + 核心检查 + 恢复）| 发布负责人 / B03 |
| 6 | **合并本包时与当批其它新增文件一起重算 CI 基线** | 合并负责人 |
| 7 | **C03 合并**后纳入「活跃任务回收」类并重跑其判据用例 | 合并负责人 |
| 8 | **G2**（A05 汇总）：正式评分 BLOCKED（业务批准 = 0）⇒ 需业务签核 | 业务负责人 + A05 |
| 9 | **切换**（Chat / Agent / API 逐个评审）| **发布负责人另行授权**（总控 §5）|

## 2. ⭐ 本包最重要的增量：把「拒绝层」拆开

### 2.1 问题

V1.3 归档把 X02b 与 X03 各写成「PASS」，**没写哪一层拒的**。
但生产代码里这是**三个独立函数**：

| 层 | 入口 | 生产代码 | 拒绝形态 |
|---|---|---|---|
| **会话级** | `GET /sessions/{id}/messages` | `api/v1/session.py` → `revalidateSessionReadAccess` → `services/sensitive_access_gate.py::_assertAssetModeStillAllowed` | **整会话 403**（`TABLE_ACCESS_DENIED`），响应是**错误体**（无 `messages`）|
| **逐条 · 指纹级** | 同上（正文已加载后）| `services/history_visibility.py::_evaluateVisible`（`policy_fingerprint` 比对）| **200 + 逐条中性占位** |
| **逐条 · 资产级** | `POST /chat` | `services/chat_context.py::_loadRecentRounds`（`visibility.isVisible`）| 该条回答**不进模型上下文** |

### 2.2 ⚠️ 假绿风险（任务书 §3「分支证据不能直接代签」）

`getSessionMessages` 里 `revalidateSessionReadAccess` 在 `loadFullMessages` **之前**调用 ⇒
**X03 的 403 抛出时，逐条指纹比对根本没被执行** ⇒
**把 X03 的 PASS 记成「逐条指纹防线已验」= 假绿**。

### 2.3 本包的处置：三条鉴别性用例 + 三组 1:1 变异

| 用例 | 授权状态 | 会话级 | 逐条 | 响应形态 ⇒ 唯一可能的拒绝层 |
|---|---|---|---|---|
| `test_x03_full_revoke_blocks_at_session_level` | **全量撤权** | **拒** | 不可达 | 403 + 错误体 ⇒ **会话级** |
| `test_x03_narrow_revoke_isolates_at_per_item_fingerprint` | **列级收窄**（资产键仍在授权集）| **放行** | **拒**（指纹）| 200 + `narrowed` ⇒ **逐条指纹** |
| `test_x02b_exclusion_is_per_message_asset_level` | 同名异 owner 从未授权 | **放行** | **拒**（资产级）| 200 + 不进上下文 ⇒ **逐条资产级** |

⇒ **M1/M2/M3 各只杀死 1 条（1:1）** ⇒ 三条防线**互相独立**，且**各自确实有效**。

## 3. 三栏判定（总控 §5 · G1 由 D07 汇总）

| 维度 | 判定 | 要点 |
|---|---|---|
| **代码** | **PASS** | 三轮 + 核心检查独立核对（exit 0）+ 恢复 57/57（含四条负例）+ 本包 168 条本地全绿。⚠️ 但**三轮证据冻结在 `29e189eb`**，不覆盖当前主干 `9b375b1f` ⇒ 最终 SHA 变化后须重新取证 |
| **场景** | **PASS（含 3 项口径待决）** | J01–J08 + X01–X03 全部有可重放节点；**拒绝层归属已分离钉住**；三项待决**已登记责任方与限制**，不阻塞签署讨论，但**不签**这三项本身 |
| **生产** | **UNKNOWN（不放行）** | 六项全部 UNKNOWN，**计数未知不写 0**；**SECRET_KEY 绝不轮换**；本包**未连生产、未取生产数字、未轮换任何密钥、未部署生产** |

**独立门禁单列**：#749 **九项常规作业成功**、**独立 failure-set-diff 失败**（main push run 无 PR 语境，
属预期口径）⇒ **不计入 pytest 失败集合**，但**状态原样保留**，与「9 作业全绿」并存、互不代签。

## 4. 能否交接 / 能否验收 / 是否可启用（逐项）

| 项 | 结论 |
|---|---|
| **能否交接** | ✅ **能** —— 代码（1 个测试文件）+ 归档（9 文件）+ 交付物（5 张表）+ 台账续写齐备；证据含样本指纹 / 角色 / 环境别名 / 命令 / 退出码 / 实际与预期 / 跳过原因 / 下游接收人；**无明文凭据 / 个人信息 / 未脱敏业务正文** |
| **能否验收** | ⚠️ **部分** —— **代码栏可签**（PASS）；**场景栏可签**（含 3 项待决登记）；**生产栏不可签**（六项 UNKNOWN）；**三项待决本身不签**（J04 / J07 / J08 归签署人）；**G2 未通过**（业务批准 = 0）|
| **是否可启用** | ❌ **不可启用** —— ① 生产条件未知（总控 §5「任何越权、恢复失败、生产条件未知均不放行」）；② 三项待决未决且**批准前不放宽**；③ 同候选三轮证据不覆盖当前主干（现已含 C03，仍待按新候选重取）；④ C03 虽已合入，但其**多副本 SSE 阻塞**未解（P1-06）；⑤ **切换须由发布负责人另行授权**（总控 §5）|
| **本包自身是否需回退** | ❌ **不需要** —— 零生产代码改动、未 push、未开 PR ⇒ 撤销 = 本地清理（`rollback.md` §2）|

## 5. 交接清单

| 交付物 | 内容 | 接收人 |
|---|---|---|
| `Harness/changes/2026-12-17-v14-d07/J01-J08.csv` | J01–J08 + V14-01/V14-02 逐条：**本轮技术结果** 与 **决策状态分列** | 发布负责人 / A05 |
| `Harness/changes/2026-12-17-v14-d07/X01-X03.csv` | X01–X03 + V14-X 判据行：**实际拒绝层** + 变异证据 | 发布负责人 / A05 |
| `Harness/changes/2026-12-17-v14-d07/platform-extra.csv` | **平台类回归单列**（23 行：规则误降级 / 工具停用 / 对象维护 / 活跃任务回收 / CI 归因 / 启动去重 / 文档生命周期 / 统一检索 / 语义召回 / 题库缺件）| 发布负责人 |
| `Harness/changes/2026-12-17-v14-d07/prod-pending.csv` | 生产六项 + 本包 CI 基线义务（**计数未知不写 0**）| 发布负责人 / 运维 |
| `Harness/changes/2026-12-17-v14-d07/g1-checklist.md` | G1 三栏判定 + 待决清单 + 签署建议（**不代签**）| 发布负责人 / A05 |
| `Harness/changes/2026-12-17-v14-d07/{tasks,design,verification,rollback,summary}.md` | 任务 / 设计 / 验证 / 回退 / 摘要 | 仓库负责人 |

## 6. 纪律遵守声明

- **未部署生产**、**未扩大灰度**、**未外发业务内容**、**未代签验收**、**未 push**、**未开 PR**。
- **未轮换任何密钥**（**SECRET_KEY 绝不轮换**）；**未连生产**；**未取生产数字**。
- **未修改**上游包归档、`Harness/rules/`、CI 配置、迁移目录（**零生产代码改动**）。
- **未另建** D05 屏障夹具、未另起 J01–J08 同名用例、未另起台账。
- **测试库隔离**：`qa_metadata_test_v14d07` @ 5434；**未连/未清**其它 `qa_metadata_test_v14*`。
- **pytest 全程串行**（经 `qa_pytest_lock.py`）。
- **新增 integration 文件 ⇒ 已在归档写明「需重算 CI 基线」**（`prod-pending.csv` 第 7 行 + `g1-checklist.md` §8）。
