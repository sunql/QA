# D07 差异台账（V1.4 · 首日建立）

总控指令：「开工首日同步建立 D07 的差异台账」。本目录收集 V1.4 各包交付的**变更前后判定**，供 D07（V1.4）汇总 G1。

## 待收

| 来源包 | 应交 | 状态 |
|---|---|---|
| B04 | 变更前后判定表（FIX-02 · V3/V16/V17） | 待收 |
| D08 | 停用有效性三层次复现矩阵（FIX-04 · V5/V9） | 待收 |
| D02/D03/D04/D05/D06/D09/D10 | 各自专项判定 | 待收 |
| **D01** | **角色快照**（两组织 × 三角色）+ 解析来源取证 | **已交**（见下） |

## D01 已交（2026-12-17 · V1.4）

- **首批交接物**：[`2026-12-17-v14-d01/role-snapshot.json`](../2026-12-17-v14-d01/role-snapshot.json)
  / `.csv`（用法见 [`role-snapshot.md`](../2026-12-17-v14-d01/role-snapshot.md)）
  ⇒ 两组织 × 三角色 × 两数据源上下文的目录可见范围 + **解析来源** + 策略版本。
- **判定**：D01.01 / D01.02 / D01.04 **PASS**；D01-C04（Oracle 真实执行）**外部待验**
  （本机无实例 ⇒ 标待验，不填零）；D01-C02 **复用** V1.3 证据。

### 移交给其它包的差异项（**本包只登记，不改**）

| # | 差异项 | 事实 | 归属 | 本包动作 |
|---|---|---|---|---|
| **D01-DIFF-01** | 召回层 fail-open 残留面 | 授权不可用时 `applyTableAclRecallFilter` **跳过过滤但披露** `acl_unavailable` ⇒ 无权对象的 `source_table`（**名字本身是信息**）**可能**进候选类 | **D03 / D04**（召回层口径） | 只登记；D01.04 用例固化「必须披露」+「执行层仍拒绝」 |
| **D01-DIFF-02** | 规范键不含 datasourceId | 同一 (库, owner, 名) 在两个数据源上键串**相同** ⇒ 隔离靠授权行 `datasource_id` 列 + 目录上下文 | 既有设计（D01 只固化） | 已在 `test_v14_d01_asset_key_dialects.py` 固化 |
| **D01-DIFF-03** | 组织授权对全体成员生效 | `ORGANIZATION` 主体授权对**该组织全体成员**生效 ⇒ 组织内无法再按角色区分 ⇒ 「无权档可见 0」的对照组必须**不入组织** | 既有设计（D01 只登记） | 已写入 `role-snapshot.md` §4 与 D02 用法 |

## 生产待核对清单（SSOT：`Harness/changes/2026-12-16-v13-d07-p0-09/prod-pending.csv`）

| # | 条件 | 来源包 | 阻断放行 |
|---|---|---|---|
| 1 | 启用调度身份 pending 数 | D01 | 是 |
| 2 | 资产映射歧义清单 | D01 | 是 |
| 3 | 凭据轮换（provider 侧旧 key 吊销；**SECRET_KEY 绝不轮换**） | 用户 + 发布负责人 | 是 |
| 4 | 灰度与多副本失效传播观测 | D05 | 是 |
| **5** | **登录端点「每 IP 限流」实为全局限流（`FORWARDED_ALLOW_IPS` 未配 ⇒ `request.client.host` 恒为 nginx 容器 IP）** | **D09（LOW-3 登记）** | **是** |
| **6** | **文档删除授权面缺口：DELETE 仅挂 `getCurrentUser` + `deleteDocument` 不传 user ⇒ 密级闸不生效 ⇒ 任意登录用户可删任意密级文档** | **C02（V37 决策单 HIGH 级）** | **是** |

第 5 项已由 D09 从源码复现完整链条；修前即存在（`rate_limit.py` ＋ 部署环境变量，另一包领域）⇒ **只登记不改**；D09 的路由去重**未引入**该缺陷（实测修前同样 429），但它让 `rateLimitDep` 成为认证路由唯一限流防线 ⇒ 把这条既有缺陷放大为登录爆破面的实际弱点。

## 基线卫生（新增 integration 测试文件的包 ⇒ 合并后重算 CI 基线）

**纪律来源**：`Harness/rules/测试规范.md`「目录分片稳定性」第 ④ 条（2026-12-19 写入）。

| 包 | 新增 integration 文件 | 状态 |
|---|---|---|
| B01（#251） | 3 | ✅ 已随 `e6aec41b` 一并重算 |
| C02（#252） | 3 | ✅ 已随 `e6aec41b` 一并重算 |
| A01（#247）/ D09（#250） | 0（不触发） | — |
| **#249**（`perf/v14-b03-wiki-delete`，另一会话） | **1** | ⏳ **待其合并后并入重算**（本包由另一会话处理，未在本台账内合并） |

**为什么必须重算**：integration 分片按**排序后下标 mod 4** 切 ⇒ 中间插文件 ⇒ 其后所有文件归属轮转一位 ⇒ 旧 `baseline.csv` 里「核心节点 ↔ 分片」的对应失效 ⇒ **失败集合对差会拿错基线**（把基线本该失败判成净新增，或反之 ⇒ 闸门误裁决）。
**实测影响**：B01 + C02 共 +6 文件 ⇒ **30 个文件换片**（各分片**文件数**不变 ⇒ 负载仍均衡；**文件组合**变）⇒ 直接触发一条同片顺序依赖失败（`test_ontology_api.py::testCreateClassDuplicateAfterSoftDeleteNamesTheTombstone`，本地单跑通过、需同片邻居在场才红）。

**重算命令**（见 `Harness/rules/测试规范.md` 同条；**当批新增文件全部合并后做一次**）：
```bash
cd backend && uv run python -m pytest --collect-only -q $(python3 -c \
  "import json; print(' '.join(json.load(open('../.github/ci-core-test-set.json'))['coreIntegrationTests']))") \
  > /tmp/core_collect.txt
cd .. && python3 Harness/changes/2026-12-16-v13-b03-p0-06/tools/gen_baseline.py \
  . Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv /tmp/core_collect.txt
```
⇒ 对照：`unit/` 分片是**路径 sha256 哈希**（增删文件不移动其它文件归属）⇒ **不需**重算。

**✅ 第一次重算（2026-12-19，main `e6aec41b`；B01 +3 / C02 +3）**：baseline.csv 1277 → **1317 行**
（unit 文件 631→658、核心节点 586→599、核心套件 51 与作业 9 不变）；**197 个核心节点换片**
（0→1:55、1→2:52、2→0:33、3→1:28、0→2:6、1→3:14、2→3:9）+ **40 个纯新增节点**。

**✅ 第二次重算（2026-12-19，main `e7e1eeb0`；再加 C03 +1）**：1317 → **1318 行**
（unit 文件 658→659、核心节点 599 不变）；**650 个节点换片** —— C03 的新文件按**字母序排在
integration 列表很靠前** ⇒ 其后**所有** integration 节点整体 +1 轮转（0→1:113、1→2:292、2→3:118、3→0:127）+ 1 个纯新增节点。
⇒ **一个文件的位置就能移动半个基线** ⇒ 这就是「新增 integration 测试文件必须重算基线」的实测量级。

⇒ 失败集合对差自此按**新归属**比对。

### 第三批待并（已接管另一会话的两支 + 第五批两包）

| PR | 包 | 状态（2026-12-19 22:40） | 新增 integration 文件 |
|---|---|---|---:|
| **#249**（`perf/v14-b03-wiki-delete`） | B03-MV Wiki 批量 flush | ✅ **已合并** `178f33e0`（draft→ready；闸门 exit 5 裁决：净新增 0，基线是 ChartRenderer teardown flake） | **+1** `test_b03_wiki_vector_delete.py`（main 现 **496** 文件） |
| **#248**（`perf/v14-b03-pg-reset`） | B03-PG 夹具按实际状态清理 | ⏳ 等 CI（draft；待 `gh pr ready`；预期闸门 exit 6 `_pg_support.py`，书面裁决材料已备 `Harness/changes/2026-12-18-v14-b03-pg/ci-surface-ruling.md`） | **+1** `test_b03_pg_reset.py`（**更正**：此前本台账误写「未新增」—— 实际新增 1 个；`ci-surface-ruling.md` 亦写明） |
| **#255**（`feat/v14-ont-03`） | 第五批 ONT-03 本体治理 | ⏳ CI（两条红已修：两态表登记 `ENABLE_ONTOLOGY_GOVERNANCE` + 集成测试补 `ENABLE_SEMANTIC_RELEASE=true`，rebase 到 `8d7fb658`） | **+1** |
| **#256**（`feat/v14-p1-05`） | 第五批 P1-05 关系融合 | ⏳ CI（新开） | **+1** `test_v14_p105_graph_reconcile.py` |

| **#257**（`feat/v14-d06`） | V1.4 D06 历史归属与治理读取 | ⏳ CI（新开；验收包**零生产改动**，`D06-C01/C03` PASS，J07/J08 未决不签） | **+1** `test_v14_d06_history_ownership.py` |
| **#258**（`feat/v14-d04`） | V1.4 D04 模型默认值与用量核算 | ⏳ CI（新开；有生产改动：默认值唯一来源 `GET /models/defaults` + 统一计量 + 差异分类；V38 未批准不改路由） | **+2** integration 文件 |

⇒ **CI 基线已失效**（上次重算于 C03 合并时的 494 文件）⇒ 已 **统一重算一次**（不是逐 PR 重算）。

**✅ 第三次重算（2026-12-20，main `96251a85`；#256/#258 也已合并）**：
`baseline.csv` 1318 → **1326 行**（unit 文件 659→667、核心节点 599 不变、核心套件 51 与作业 9 不变）；
**integration 502 个文件**（126/126/125/125）；**599 个节点整体轮转**
（0→2:117、1→3:107、2→0:257、3→1:118）+ 8 个纯新增节点。
⇒ 本批 8 个新增 integration 文件（#249/#248/#255/#256/#257 各 1 + #258 2）**一次合并重算**完成。

**✅ 第四次重算（2026-12-20，main `5bb9eee2`；#259 D10 / #260 A02 / #261 A03 / #262 D03 合并后）**：
`baseline.csv` 1326 → **1332 行**（unit 文件 667→673；核心节点 599、核心套件 51 与作业 9 不变）；
**integration 502 → 511 个文件**（128/128/128/127）；**核心节点 0 轮转** ——
9 个新增 integration 文件均为 `test_v14_*`（A02 +4 / A03 +2 / D03 +3），
按字母序排在全部 51 个核心集成套件（`test_agent_*` … `test_user_clearance.py`）**之后**
⇒ 按下标 mod 4 切分不移动任何既有核心节点（diff 仅 6 行新增、0 行修改）；
另新增 6 个 unit 文件行（A02 +1 / D10 +5；unit 分片按路径稳定哈希 ⇒ 不移动既有行）。
⇒ 本批 9 个新增 integration 文件 + 6 个 unit 文件**一次合并重算**完成。
⚠️ 本次「0 轮转」只因为新文件名排序在核心套件之后，**不代表以后加文件不会轮转**（前三次分别轮转 197 / 650 / 599 个节点）。

**✅ 第五次重算（2026-12-20，main `5db2686a`；#267 P1-10 / #263 ONT-04 / #265 ONT-06 / #268 P1-06 / #264 ONT-05 / #266 P1-04 合并后，含 main 时间炸弹修复 `bd0c8837`）**：
`baseline.csv` 1332 → **1345 行**（unit 文件 673→683；**核心节点 599→602**；核心套件 51 与作业 9 不变）；
**integration 511 → 521 个文件**（131/130/130/130）；**既有核心节点 0 轮转**（diff 仅 13 行新增、0 行修改）——
10 个新增 integration 文件均为 `test_v14_*`（P1-10 +2 / ONT-04 +2 / ONT-06 +3 / ONT-05 +2 / P1-04 +1），
排序在 51 个核心集成套件之后 ⇒ 不移动既有核心节点；
**+3 核心节点**来自核心套件 `test_mcp_auth.py` 内新增用例（P1-06：`test_nonAdminWriteToolCall_rejected` 参数化 2 例 +
`test_adminWriteToolCall_rejectedByExternalGuard` 1 例 ⇒ shard 3）；
另新增 10 个 unit 文件行（ONT-04 1 / ONT-05 1 / ONT-06 1 / P1-04 2 / P1-06 1 / P1-10 4；unit 分片按路径稳定哈希 ⇒ 不移动既有行）。
⇒ 本批 10 个新增 integration 文件 + 10 个 unit 文件 + 3 个核心节点**一次合并重算**完成。

**✅ 第六次重算（2026-12-21，main `081c25c8`；#269 ONT-06 缺口修复 / #270 P1-08 合并后）**：
`baseline.csv` 1345 → **1347 行**（unit 文件 683→685；**核心节点 602 不变**；核心套件 51 与作业 9 不变）；
**integration 521 → 524 个文件**（131/131/131/131）；**核心节点 0 轮转**（diff 仅 2 行新增、0 行修改）——
P1-08 的 3 个新 integration 文件（`test_v14_p108_management.py` / `_runtime.py` / `_procurement_migration.py`）
排序在核心集成套件之后；另新增 2 个 unit 文件行（P1-08）。
⇒ 本批（#269 无新增 integration / #270 +3 个）**一次合并重算**完成。

**✅ 第七次重算（2026-12-21，main `338d7360`；#273 P1-10 委托授权 / #272 缺口修复线 2 合并后）**：
`baseline.csv` 1347 → **1353 行**（unit 文件 685→686；**核心节点 602→607**；核心套件 51 与作业 9 不变）；
**integration 524 → 529 个文件**（133/132/132/132）；**既有核心节点 0 轮转**（diff 仅 6 行新增、0 行修改）——
新增 5 个核心节点来自 #272 的**术语评审新端点**在核心套件 `test_governance_write_route_auth.py` 内被参数化收集
（`POST /api/v1/term-dictionary/candidates`、`/rollback`、`/{id}/confirm`、`/{id}/reject` 四条写路由 +
`GET /api/v1/term-dictionary/candidates` 一条 admin 读路由）；另新增 1 个 unit 文件行（`test_v14_gapfix2_unit_capability.py`）。
⇒ 本批（#273 +1 integration / #272 +2 integration 与 +5 核心节点）**一次合并重算**完成。

**✅ 第八次重算（2026-12-21，main `3ee31cf6`；#275 关联有效期写入口合并后）**：
`baseline.csv` 1353 → **1355 行**（unit 文件 686→688；**核心节点 607 不变**；核心套件 51 与作业 9 不变）；
**integration 529 → 530 个文件**（133/133/132/132）；**核心节点 0 轮转**（diff 仅 2 行新增、0 行修改）——
#275 的 1 个新 integration 文件（`test_v14_relvalid_write.py`）排序在核心集成套件之后；
另新增 1 个 unit 文件行（`test_v14_relvalid_write.py`，路径哈希分片）。
⇒ **一次合并重算**完成（本批 +1 integration / +1 unit）。

**✅ 第九次重算（2026-12-23，main `bf152f67`；V1.4 #277/#279 + V1.5 首批 #284–#293 合并后）**：
`baseline.csv` 1355 → **1376 行**（unit 文件 688→699；**核心节点 607→617**；核心套件 51 与作业 9 不变）；
**integration 530 → 538 个文件**（135/135/134/134）；**既有核心节点 0 轮转**（diff 仅 21 行新增、0 行修改）——
8 个新增 integration 文件（INT-02 / INT-03 / INT-01 / INT-04 / INT-07 ×3 / ONT-09）均为 `test_v15_*`，
排序在 51 个核心集成套件（… `test_user_clearance.py`）**之后** ⇒ 不移动既有核心节点；
**+10 核心节点**来自 #286 的 ontology 写路由守卫新增参数化（核心套件 `test_governance_write_route_auth.py`：
8 条写路由 `requireAdmin` + 2 条只读 POST `getCurrentUser`）；
另新增 11 个 unit 文件行（#277 1 / #279 1 / V1.5 9；路径哈希分片 ⇒ 不移动既有行）。
⇒ **一次合并重算**完成（本批 +8 integration / +11 unit / +10 核心节点）。

**✅ 第十次重算（2026-12-24，main `b7a10eda`；V1.5/V1.5.1 第二批 #295–#299 合并后）**：
`baseline.csv` 1376 → **1388 行**（unit 文件 699→704；**核心节点 617→624**；核心套件 51 与作业 9 不变）；
**integration 538 → 544 个文件**（136/136/136/136）；**既有核心节点 0 轮转**（diff 仅 12 行新增、0 行修改）——
6 个新增 integration 文件（`test_v15_chat_01_answer_samples.py` / `test_v15_int_05_open_api_mcp.py` /
`test_v15_int_06_crossdb_snapshot.py` / `test_v15_ont_07_canvas.py` / `test_v15_ops_02_health_api.py` /
`test_v15_rule_01_rule_lifecycle.py`）均为 `test_v15_*`，排序在 51 个核心集成套件**之后** ⇒ 不移动既有核心节点；
**+7 核心节点**来自核心套件内新增参数化用例（#286 的 ontology 写路由守卫 +10、#272 术语评审 +5 等的合并去重后净增）。
另新增 5 个 unit 文件行（路径哈希分片 ⇒ 不移动既有行）。
⇒ **一次合并重算**完成（本批 +6 integration / +5 unit / +7 核心节点）。

**✅ 第十一次重算（2026-12-25，main `85d85138`；V1.5/V1.5.1 全部 18 包合并后）**：
`baseline.csv` 1376 → **1428 行**（unit 文件 699→708；**核心节点 624→660**；核心套件 51 与作业 9 不变）；
**integration 544 → 550 个文件**（138/138/137/137）；**既有核心节点 0 轮转**（diff 仅 40 行新增、0 行修改）——
本批新增 **7 个 integration 文件**（`test_v15_app_01_designer.py` / `_publish.py`、`test_v15_chat_02_analysis.py`、
`test_v15_gov_01_quality_linkage.py`、`test_v15_ont08_modeling.py`、`test_v15_ops_01_ai_ops.py` +
共享夹具 `_v15_app01_support.py`）与 1 个 unit 文件（`test_v15_ops_01_metrics.py`）；新增 integration 文件
均为 `test_v15_*` ⇒ 排序在 51 个核心集成套件**之后** ⇒ 不移动既有核心节点。
**+36 核心节点**来自核心套件内新增参数化用例（#286 本体写路由守卫 + #288 术语/ONT-05 守卫 + #297 路由守卫 等的合并去重后净增）。
⇒ **一次合并重算**完成（本批 +7 integration / +1 unit / +36 核心节点）。

**✅ 第十二次重算（2026-12-27，main `ecfdb9a9`；V1.5.2 第 1 批 7 包 #310–#316 合并后）**：
`baseline.csv` 1428 → **1428 行**（unit 文件 708 不变；核心节点 660 不变；核心套件 51 与作业 9 不变）——**0 行变更**；
**integration 550 → 553 个文件**（139/138/138/138）；**既有核心节点 0 轮转**（diff 0 行）——
本批新增 **3 个 integration 文件**（C1 `test_v152_int02_semantic_draft.py` / `test_v152_int02_projection.py` +
D1 `test_v15_int_07_permission_matrix.py`）；均排序在 51 个核心集成套件**之后** ⇒ 不移动既有核心节点。
⇒ **一次合并重算**完成（本批 +3 integration / +0 unit / +0 核心节点）。

**✅ 第十三次重算（2026-12-27，main `a5ec2506`；V1.5.2 第二批 9 包 #320–#328 合并后）**：
`baseline.csv` 1428 → **1435 行**（unit 文件 708 不变；**核心节点 660→667**；核心套件 51 与作业 9 不变）；
**integration 553 → 563 个文件**（141/141/141/140）；**既有核心节点 0 轮转**（diff 仅 7 行新增、0 行修改）——
本批新增 **10 个 integration 文件**（B2 `test_v152_rule_01_ai_review.py`、C2 `test_v152_ont_07_canvas.py` +
`test_v152_ont_07_validity.py`、C3 `test_v152_ont_09_import_apply.py` + `test_v152_r4_batch_recovery.py`、
C4 `test_v152_ont08_modeling.py` + `test_v152_ont08_recovery.py`、D2 `test_v152_int_05_three_ends.py` +
`test_v152_int_05_revocation.py`、A6 `test_v152_app02_entry.py`）；均排序在 51 个核心集成套件**之后**
⇒ 不移动既有核心节点。
**+7 核心节点**全部来自核心套件 `test_governance_write_route_auth.py` 的**参数化路由守卫**新增
（B2 `/business-rules/from-candidate/{id}`、C4 `/ontology-modeling/candidates/void`、A6 `/me/ai-applications`
等新路由的 admin 门禁登记）。
⇒ **一次合并重算**完成（本批 +10 integration / +0 unit / +7 核心节点）。

**✅ 第十四次重算（2026-12-27，main `92b540ca`；V1.5.2 第 3 批 3 包 #329–#331 合并后）**：
`baseline.csv` 1435 → **1435 行**（unit 708 不变；核心节点 667 不变；核心套件 51 / 作业 9 不变）——**0 行变更**；
**integration 563 → 564 个文件**（141/141/141/141）；**既有核心节点 0 轮转**——
新增 1 个 integration 文件 `test_v152_app_01_l1_joint.py`（A4-L1 联合验收，7 例）；排序在 51 个核心套件**之后** ⇒ 不移动既有核心节点。
B4 只扩既有文件（integration 节点 +5 / frontend +6）、A5 改既有测试文件（无新增文件）⇒ 不改 `baseline.csv`。
⇒ **一次合并重算**完成（本批 +1 integration / +0 unit / +0 核心节点）。

**✅ 第十五次重算（2026-12-27，main `ddb40635`；V1.5.2 第三批 ONT-10 增补版 C5 #332 合并后）**：
`baseline.csv` 1435 → **1435 行**（**0 行变更**：unit 708 / 核心节点 667 / 核心套件 51 / 作业 9 均不变）；
**integration 564 → 564 个文件**（141/141/141/141）；**既有核心节点 0 轮转**——
C5 无新增 integration 文件（只扩既有 `test_v152_int02_projection.py` +4 用例）⇒ 不改 `baseline.csv`。
⇒ 重算确认**无变化**（本批 +0 integration / +0 unit / +0 核心节点）。

**✅ 第十六次重算（2026-12-28，main `1d461769`；V1.5.2 第三批 R12～R20 补单 #333/#334/#335/#337/#338/#339/#340/#341/#342/#336 + 菜单收口 #343 合并后）**：
`baseline.csv` 1435 → **1444 行**（unit 文件 708→**709**、核心节点 667→**675**（+8），核心套件 51 / 作业 9 不变）；
**integration 564 → 566 个文件**（142/142/141/141）；**659 个既有核心节点轮转**
（0→1:322、1→2:118、2→3:109、3→0:110）——
新增 2 个 integration 文件（R13 `test_v152_r13_rule_candidate.py`、#343 `test_collapse_analytics_menu.py`）按字母序排在核心套件**之前** ⇒ 其后节点整体 +2 换片；
新增 1 个 unit 文件（R18 `test_v152_r18_ledger_guard.py`；unit 分片按路径哈希 ⇒ 不移动既有行）；
新增 8 个核心节点均在既有核心套件 `test_governance_write_route_auth.py`（R15 +7 写路由、R14 +1 读路由）。
其余 R 包（R12/R14/R16/R17/R19/R20）未新增 integration 文件、未改核心套件节点数 ⇒ 不触发额外轮转。
⇒ 本批 +2 integration / +1 unit / +8 核心节点，**一次合并重算**完成。

**✅ 第十七次重算（2026-12-28，main `bb657e10`；NAV 整改 #349 NAV-07 + #350 NAV-04 + #352 NAV-R03 + #355/#356/#358 合并后）**：
`baseline.csv` 1444 → **1445 行**（unit 文件 709 不变、核心节点 675→**676**（+1）、核心套件 51 / 作业 9 不变）；
**integration 566 → 567 个文件**（142/142/142/141）；**362 个既有核心节点轮转**
（0→1:49、1→2:146、2→3:97、3→0:70）——
新增 1 个 integration 文件 #349 `test_nav_migration.py`（字母序在核心套件之前）⇒ 其后节点换片；
新增 1 个核心节点 = #352 回归 `test_data_access_guard.py::test_recycledDatasourceIdDoesNotInheritStaleAdapter`（既有核心套件内 +1）。
另：`frontend.timeout-minutes` 20→40 已随 #358 同步进 job 行（见本次重算前的补充说明）。
⇒ 本批 +1 integration / +1 核心节点，**一次合并重算**完成。

**补充（2026-12-28，NAV 整改）**：`frontend.timeout-minutes` 20→40（`ci.yml` + `baseline.csv` 的 job 行 timeout_min 同步；
`gen_baseline.py` 复核输出逐字节一致），根因见 `Harness/changes/2026-12-28-nav-frontend-timeout/summary.md`。

## 既有证据（V1.3 已归档，直接引用不重跑）

- G1 代码维度三轮：`Harness/changes/2026-12-17-v13-three-round-g1/`
- D07（V1.3）八件套：`Harness/changes/2026-12-16-v13-d07-p0-09/`
- 总控 §1：「PR 证据只适用于其对应版本」「已有同版有效证据不重跑」

## V1.4 · D07 已交（2026-12-19 · 分支 `feat/v14-d07`）

**交付物**：[`../2026-12-17-v14-d07/`](../2026-12-17-v14-d07/)（任务 / 设计 / 验证 / 回退 / 摘要 +
`J01-J08.csv` / `X01-X03.csv` / `platform-extra.csv` / `prod-pending.csv` / `g1-checklist.md`）。

| 项 | 结论 |
|---|---|
| **D07.01** | PR #238 **已合并**（原始 PR SHA `e5303f7c` / **合并 SHA `3b39650d`**，squash，父 `29e189eb`）⇒ **沿用** V1.3 归档，**未另起 J01–J08 同名用例** |
| **D07.02** | 复跑 **64 passed**（8 套件，exit 0）+ 平台类 **37 / 49 / 15 passed**（exit 0）+ **新增 3 条拒绝层归属用例 3 passed**（exit 0）⇒ 共 **168 条**实测全绿 |
| **D07.02 · ⭐ 拒绝层归属** | **X03 = 会话级**（403，错误体无 `messages`）｜**X02b = 逐条（消息级）**（200 + 不进上下文）｜**逐条指纹 = 独立第三条防线**（列级收窄 ⇒ 200 + `policyStatus=narrowed`）⇒ **3 组变异 1:1 精确杀死** ⇒ 非假绿 |
| **D07.03** | J04：**A05 未提供 J04 技术样本**（样本集 = D1–D7 采购 SQL，零 citations；撤权场景标未执行）⇒ 裁决只能由签署人做，**批准前不放宽**；J07/J08：**D06 明示「本轮不签该项验收」** ⇒ 决策状态未决 |
| **D07.04** | 四类平台回归**各自独立**记录（`platform-extra.csv` 23 行）；**生产六项全部 UNKNOWN**（不写 0）。⭐ **活跃任务回收（C03）**：C03 在本包执行期间**合并**（merge `e7e1eeb0`）⇒ 本包**首次复跑其判据用例 27 passed**（exit 0）⇒ **纳入代码栏**（多副本 SSE 阻塞仍归 P1-06）|
| **D07.05** | **代码 PASS** ／ **场景 PASS（含 3 项口径待决）** ／ **生产 UNKNOWN（不放行）**；#749「九项常规作业成功 + 独立 failure-set-diff 失败」**状态原样保留**（单列披露）|

**新增的阻断项 / 义务**

| # | 项 | 状态 | 责任方 |
|---|---|---|---|
| 7 | **本包新增 1 个 integration 文件**（`test_v14_d07_layers.py`）⇒ `integration/` 分片**再次轮转** ⇒ **需重算 CI 基线**（**禁止分批重算**，须与当批其它新增文件合并后做一次）| PENDING（本包未合并 ⇒ 基线尚未因本包变化）。⚠️ **注意量级**：C03 那 1 个文件（按字母序靠前）就造成 **650 个核心节点换片**（1317 → 1318 行）⇒ 本包文件的位置同样会移动大批节点 | 合并负责人（与 B01 +3 / C02 +3 / C03 +1 同一人）|

**本包对既有证据的修正（V1.3 归档未写明）**

> V1.3 把 X02b 与 X03 各写成「PASS」，**没写哪一层拒的**。
> `api/v1/session.py` 的 `getSessionMessages` 里 `revalidateSessionReadAccess` 在 `loadFullMessages` **之前**调用
> ⇒ **X03 的 403 抛出时，逐条指纹比对根本没被执行** ⇒ **把 X03 的 PASS 记成「逐条指纹防线已验」= 假绿**。
> 本包用 M1/M2 两组 1:1 变异把三层拆开（见 `2026-12-17-v14-d07/verification.md` §2.4–§2.5）。

---

## V1.5 · INT-07 续写（2026-12-22 · 分支 `feat/v15-int07` · 基线 `00fd8735`）

**本台账在 V1.5 的权威副本已迁到新目录** ⇒
[`../2026-12-22-v15-int07/`](../2026-12-22-v15-int07/)（六件套 +
`J01-J08.csv` / `X01-X03.csv` / `new-cases.csv` / `platform-extra.csv` /
`prod-pending.csv` / `g1-checklist.md`）。本节只记录**台账级增量**。

### 1. 11 项矩阵：V1.5 同版复核结论

| 编号 | V1.4（`8d7fb658`） | V1.5（`00fd8735`） | 变化 |
|---|---|---|---|
| J01 | PASS | **PASS**（同版复跑 exit 0） | — |
| J02 | PASS | **PASS**（同版复跑 exit 0） | — |
| J03 | PASS | **PASS**（同版复跑 exit 0） | — |
| J04 | PASS（整条隔离），⚠️ 未决 | **PASS（整条隔离）**，⚠️ **仍未决** | J04 技术样本**仍未到位**（等 A 线 INT-03）⇒ D-01 |
| J05 | PASS | **PASS**（asset + legacy **两条口径均复跑**） | — |
| J06 | PASS | **PASS**（同版复跑 exit 0） | — |
| J07 | PARTIAL，⚠️ 未决 | **PARTIAL**，⚠️ **仍未决** | 治理角色仍不存在 ⇒ D-02 |
| J08 | PARTIAL，⚠️ 未决 | **PARTIAL**，⚠️ **仍未决** | 消息侧 D-03；**新增第二处同族未决 D-04**（Agent 运行侧存量无依赖历史不隔离） |
| X01 | PASS | **PASS** | — |
| X02 | PASS | **PASS**（两条口径均复跑） | — |
| X03 | PASS（会话级） | **PASS** | **新增**：Agent 运行面同族两面（403 / 占位 + `policyDependency` 剥离） |

⇒ **11 个原编号各一条**（`J01-J08.csv` 8 条 + `X01-X03.csv` 3 条）；**新增 13 条独立**在
`new-cases.csv`（**不混入原编号**）。

### 2. 本轮新增的**缺口固化**（现状 ≠ 批准）

| # | 缺口 | 固化用例 | 待决 |
|---|---|---|---|
| D-04 | Agent 运行侧**存量无依赖历史不隔离** | `test_v15_int_07_run_visibility.py::test_legacy_run_without_dependency_snapshot_keeps_answer` | 签署人 + 业务责任人 |
| D-05 | **Wiki 写工具审计缺口**（创建/更新无审计行或无操作人） | `test_v15_int_07_wiki_audit.py`（N07/N08） | Wiki 治理线 + 发布负责人 |
| D-06 | **Wiki 写面无角色门**（任意已认证用户可写删） | `test_v15_int_07_wiki_audit.py::test_any_authenticated_user_can_write_wiki_page` | 业务责任人 + 发布负责人 |
| D-07 | **流式（SSE）后续片段无撤权复查** | 无用例（**只登记边界**） | 发布负责人 + 安全责任人 |

### 3. 生产待核对清单：从 6 项扩到 **13 项**

V1.4 的 6 项**全部保留且状态不变**（1/2/4/5/6 = UNKNOWN，3 = 待用户吊销，7 = CI 基线义务）。
**新增 7 项**：8 Agent 运行重验的生产组合版复验 · 9 Wiki 写面生产审计抽查 ·
10 外部开放面生产拒绝路径 + 真实客户端委托 · 11 真实多副本部署下的租约/停用传播 ·
12 流式撤权边界（策略未核定）· 13 存量无依赖历史口径裁决。

⇒ **13 项全部 UNKNOWN / 待吊销 / 待裁决**，**不写 0**、**不代签**。
明细见 `../2026-12-22-v15-int07/prod-pending.csv`。

### 4. 本台账此前「待收」项的 V1.5 状态

| 来源包 | 待收内容 | V1.5 状态 |
|---|---|---|
| B04 | 变更前后判定表（FIX-02 V3/V16/V17） | **不在 D 线职责**（归 B 线 INT-01）⇒ 本台账**不再等待**，移交 |
| D08 | 停用有效性三层次复现矩阵（FIX-04 V5/V9） | **已收**：`Harness/changes/2026-12-17-v14-d08/tool-state.csv`（14 行）；V1.5 **同版复跑 exit 0**（含真实子进程跨副本层）；真实多副本部署仍 UNKNOWN |
| D02～D06/D09/D10 | 各自专项判定 | 由各包归档自持；D09（FIX-01 V1/V2/V25）**本轮未复跑**，在 `platform-extra.csv` P-01 **单列** |
| D01 | 角色快照 + 解析来源取证 | **已收**（沿用）；生产调度身份/歧义仍 UNKNOWN |

### 5. CI 基线卫生（V1.5 新增义务）

本包新增 **3 个** integration 文件 ⇒ `integration/` 分片**再次轮转** ⇒ **需重算基线**。
**本包未改 `baseline.csv`**（纪律：交 B 线 INT-08 / 合并负责人**一次**重算）。
清单：`test_v15_int_07_run_visibility.py`（6）/ `test_v15_int_07_wiki_audit.py`（5）/
`test_v15_int_07_int05_rejection.py`（2）。
