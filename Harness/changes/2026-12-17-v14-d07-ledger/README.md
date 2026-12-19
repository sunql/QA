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

**✅ 已重算（2026-12-19，main `e6aec41b`）**：`Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv` 1277 → **1317 行**
（unit 文件 631→658、核心节点 586→599、核心套件 51 与作业 9 不变）；**197 个核心节点换片**
（0→1:55、1→2:52、2→0:33、3→1:28、0→2:6、1→3:14、2→3:9）+ **40 个纯新增节点**（今日各包新测试）。
⇒ 失败集合对差自此按**新归属**比对。

## 既有证据（V1.3 已归档，直接引用不重跑）

- G1 代码维度三轮：`Harness/changes/2026-12-17-v13-three-round-g1/`
- D07（V1.3）八件套：`Harness/changes/2026-12-16-v13-d07-p0-09/`
- 总控 §1：「PR 证据只适用于其对应版本」「已有同版有效证据不重跑」
