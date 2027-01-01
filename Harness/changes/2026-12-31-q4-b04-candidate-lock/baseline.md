# Q4-B04 · baseline（联合候选锁定与三轮 CI）

第四批 V1.3 ｜ B 线 ｜ W3 ｜ 准备与核对 ｜ 来源 K、B03、R18.G1
日期：2026-12-31 ｜ 分支 `feat/q4-b04-candidate-lock` ｜ worktree `.worktrees/q4-b04`
基点 / HEAD：`e3255fdb880e106651b32f470e050e16d93bdef5`（= main = origin/main）
性质：**准备与核对**（不改产品代码、不改 CI/基线文件、不写 5433、不推 main、不开 PR、不代签）

## 1　任务与边界

任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/B线/B04_联合候选锁定与三轮CI.md`

| 条款 | 要求 | 本包落点 |
|---|---|---|
| §2.1 | 校验旧包技术依赖与本批修复，记录 main / 镜像 / 依赖 / 数据库 / 菜单 / 数据 / 模型 / 开关及范围，生成 K 清单交正式实测线 | `K清单.md`（先交，单独提交 `d1cdc8ea`） |
| §2.2 | 同一 SHA 三轮完整 CI + 独立检查；保留 attempt / run / 分片 / 失败归因 / 人工裁决 | `verification.md` §2（三轮运行表）、`artifacts/` |
| §2.3 | 检查 G1 原 11 项；J04/J07/J08、恢复、权限、性能交对应责任包 | `verification.md` §3、`design.md` §4 |
| §3.1 | K 候选可复现；缺技术必需项不得签发 K | `K清单.md` §0、§11；`verification.md` §4 |
| §3.2 | 三次完整 CI 与门禁分列；取消或不同 SHA 不计；业务签名由 D08 汇总 | `verification.md` §2.1–§2.4；`design.md` §2 |
| §4 | 先交 K 清单启动 B06/B07/D05；后交三轮运行表及变更影响给 D08 | `K清单.md`；`verification.md` §5 |
| §5 | 回退 | `rollback.md` |

## 2　环境与基线（2026-12-31 实测）

| 项 | 值 | 证据 |
|---|---|---|
| `git status --short`（worktree） | 空（干净） | `git status --short` |
| `git rev-parse HEAD` | `e3255fdb880e106651b32f470e050e16d93bdef5` | 实测 |
| `git log -1` | `e3255fdb test(ontology): 给 test_ontology_api.py 挂 module 级 Milvus 隔离库夹具 —— 修分片漂移假红`（2026-12-31 20:15:50 +0800） | `git log -1 --format='%H %ci %s'` |
| `origin/main` / GitHub `commits/main` | 同为 `e3255fdb880e106651b32f470e050e16d93bdef5` | `git rev-parse origin/main`；`gh api repos/sunql/QA/commits/main` |
| 在途 PR | **0**（`gh pr list --state open` 空） | 实测 |
| ⚠️ 运行中 main 前进 | 23:12–23:17 +0800 main tip 由 `e3255fdb` → `650bd484`（经 `199bae59`）；2 个提交均 docs-only（`Harness/changes/2026-12-31-q4-authz-decisions/` 2 文件）+ `[skip ci]`；**代码/迁移/CI 零差异** | `git diff --name-only e3255fdb..origin/main`；`gh api .../commits/650bd484` |
| ⚠️ 5433 运行中写入（15:17Z） | D-01/D-02/D-14：roles 2→7、users 23、user_roles 19、data_permission_grant 60；`l3_acl`/`business_rule_set` 仍 0 | `K清单.md` §13；`artifacts/k-snapshot-5433-post-650bd484.txt` |
| 三轮 run 的 headSha | 仍为 `e3255fdb`（attempt 1/2/3 同 run；`[skip ci]` 未起新 run） | `gh run view 52962902434` |
| 最新 main run | **`52962902434`**（CI，event=push，head=e3255fdb，attempt 1 = success，created 2026-12-31T12:15:54Z） | `gh run view 52962902434 --json status,conclusion,attempt,headSha` |
| 该 run 的 merge-gate | run `52972768272` / check `164012987953`：**exit 5（NEEDS_REVIEW）**，core_check_exit_code=0 | `gh run view 52972768272 --log`；`gh api .../check-runs/164012987953` |
| 共享栈容器 | `qa-backend`(8000)、`qa-agent-orchestration-worker`、`qa-document-worker`、`qa-frontend`(5173)、`qa-postgres`(5433)、`qa-pg-a1`(5434)、`qa-neo4j`(7687)、`qa-neo4j-test`(7688)、`qa-milvus`(19530)、`qa-mysql-demo`(3306) 等 | `docker ps` |
| 本包隔离库 | `qa_metadata_test_q4b04@localhost:5434`（alembic **0235**，187 表） | `backend/.env`（worktree）；SQL |
| 共享只读库 | `qa_metadata@localhost:5433`（alembic **0235**，193 表）——**只 SELECT，不写** | SQL |
| 三轮驱动 | `scripts/three_round_regression.sh 52962902434 /tmp/b04-three-rounds`（后台运行，`ROUNDS=3`） | 脚本本身；`/tmp/b04-three-rounds.log` |

> **候选期间未推 main**：任何 push 都会 cancel-in-progress 掉正在跑的 attempt；本包全程无 push。

## 3　上游依赖核验（技术依赖 + 本批修复）

| 依赖包 | 状态 | 与 K / 三轮的关系 | 证据 |
|---|---|---|---|
| **Q4-B01** 健康探测复测与合并门禁 | 已完成并合入 | 交 B04：main 整轮 CI 绿色先例（run `52864739358`）、失败集差异、分片复算方法、基线重算判断（`baseline.csv` 陈旧 ⇒ 第十八次重算待做）；提供 2026-12-31 `e3255fdb` 前一条 main run 的闸门口径 | `Harness/changes/2026-12-31-q4-b01-health-probe-gate/summary.md` |
| **Q4-B02** 0235 多作用域发布状态 | 已完成并合入 | 0235 迁移可逆 / 写读一致 / 多作用域交叠；5433 只读核对（关系表 0 行、指针全空 ⇒ publishStatus 全「未知」）；缺口 #21（同库并发需隔离库） | `.../2026-12-31-q4-b02-0235-verify/summary.md` |
| **Q4-C01** 样板集成补验与 0235 回归 | 已完成并合入（`c014d8bb`） | 0235 写路径在隔离库真实触发；UI-V00/V02/V03/V04/V06；8/22 旧场景待 C04 复拍（C4..C1）；5433 未写 | `.../2026-12-31-q4-c01-sample-integration-0235/summary.md` |
| **Q4-C02** 共用样式、表单与工作台 | 已完成并合入（`430080a7`） | 前端 16 文件之一；`v32-object-workbench` 启用 ⇒ `/object-workbench` 样式真实变更；实机截图待 C04 | `.../2026-12-31-q4-c02-style-form-workbench/summary.md` |
| **Q4-C03** 应用目录/首页/帮助 | 已完成并合入（`6c2c2dd0`） | 前端改动；样板批次 `v33-applications-home`；英文态/受限账号/键盘待 C04 | `.../2026-12-31-q4-c03-app-catalog-home-help/summary.md` |
| **Q4-A01** 融合量纲与证据复测 | 已完成并合入（`7d521874`） | `backend/scripts/eval/fusion/*` 5 脚本变更 + 新增 1 个 unit 测试文件（unit 走 `ci_shard` 哈希，不影响 integration 下标） | `.../2026-12-31-q4-a01-fusion-measure/` |
| **Q4-A02** 语义/规则/文档证据联合校验 | 已完成并合入（`430080a7`） | 交 A05/D05/C05；证据文件为主 | `.../2026-12-31-q4-a02-semantic-rule-doc-check/summary.md` |
| **Q4-A03** 模型编排/工具网关/计量回归 | 已完成并合入（`430080a7`） | `agent_runtime_service.py` 1 处生产修复（失败轮 Token 计量）+ 1 新 integration 测试文件（`test_l4_failure_path_metering.py`，新增 ⇒ 分片漂移）；高危发现：编排链路零处授权闸门；模型 4 active 全未获准 | `.../2026-12-31-q4-a03-model-gateway-metering/summary.md` |
| **Q4-D02** 签认记录校正与路由基线 | 已完成并合入 | 签认单属实但主表 4 处 WAIT_USER；菜单存量口径 51/20/14；**DEF-Q4D02-01** `verify_nav_baseline.py` exit 1 | `.../2026-12-31-q4-d02-signoff-baseline/summary.md` |
| **Q4-B03** 授权快照、真实角色与检索分母对账 | 已完成并合入 | 真实角色仅 admin/user；五类业务签核角色无身份；185 格无法判定；三套检索分母口径 | `.../2026-12-31-q4-b03-authz-denominator/summary.md` |
| **Q4-B05** 三库语义集与只读环境准备 | 已完成并合入 | 三库已获准 0/3（Oracle 持 DBA；MySQL 只读但实例非获准）；R19 30 例 `not_executed` | `.../2026-12-31-q4-b05-three-db-semantic/summary.md` |
| **Q4-B08** 四组性能资源与恢复预检 | 已完成并合入 | 12 端口无监听；四组资源未分配；恢复窗口未授权；冻结镜像指纹未取值（`B03_IMAGE_DIGEST`） | `.../2026-12-31-q4-b08-perf-preflight/summary.md` |
| **Q4-B09** 七中心菜单管理与授权写路径联合验收 | 已完成并合入 | 菜单 API 43/43；存量 51/20/14；U6 未定位、U7/U8 skipped | `.../2026-12-31-q4-b09-menu-auth-write/summary.md` |
| **Q4-D01** 真值、授权与规则审批续办 | 已完成并合入 | 本轮零新批准；硬阻断 21 条；角色身份缺口 B03-ROLE；模型未获准 D03-MODEL；semantic_release 无批准人字段 | `.../2026-12-31-q4-d01-authorization-continuation/summary.md` |
| **Q4-D03** 准备 / **Q4-D10** 归档 | 已完成并合入 | L2 准备；DEF-Q4D02-01 责任 | 各目录 |
| **#403**（`79c0e598`） | **已合并** | 候选树在其之上 | `git log` |

**发现的新缺陷（不由本包修）**：见 `K清单.md` §9（A-1…A-10）。本包未发现需新修的产品代码缺陷。

## 4　既有复用

| 复用对象 | 用途 | 位置 |
|---|---|---|
| `scripts/three_round_regression.sh` | 同一 run 3 次 attempt 的「等 + 录 + 触发」驱动（**不**做判定） | 仓库根 `scripts/` |
| 上版三轮先例 | `Harness/changes/2026-12-17-v13-three-round-g1/summary.md`（候选 `29e189eb`，run `50034312600` attempt 1/2/3）—— 记录格式 `attempt{N}.json` / `attempt{N}_jobs.json` / `attempt{N}_fails.txt` | 同左 |
| B01 分片复算方法 | integration = `find app/tests/integration -name 'test_*.py' -print0 \| sort -z` 后**下标 mod 4**；unit = `app.utils.ci_shard` 哈希 | `.github/workflows/ci.yml:532-543`；B01 `verification.md` §3.1 |
| G1 原 11 项清单 | V1.5.2 INT-07 `G1.md`（8 通过 / 0 阻断 / 3 待验） | `Harness/changes/2026-12-27-v152-int-07/G1.md` |
| CI 核心集合声明 | 51 个集成文件；`.github/ci-core-test-set.json` 未改 | 闸门报告 |

## 5　K 摘要（全文见 `K清单.md`）

**K 未签发 —— 缺 G-K1 冻结候选镜像（e3255fdb 对应）+ G-K2 依赖锁指纹绑定（发布负责人）。**
已取值可复核：main `e3255fdb`；依赖锁 sha256（uv.lock `800dac33…`、package-lock `3b46d309…`）；
alembic `0235`（5433=0235/193 表，q4b04=0235/187 表）；菜单 125/71/51/20（额外隐藏 14）；
数据 `business_object` 10 / `semantic_release` 9（3 ACTIVE 无批准人）/ 关系表 0；
模型 `llm_config` 7 行 4 active（全未获准，`MiniMax-M3` 不在受控白名单）；
开关 `ENABLE_NAV_CENTERS=true` 等（`ENABLE_ONTOLOGY_ACTIONS=false` 唯一 false）。

## 6　缺口 / 待验（本包登记）

| # | 内容 | 责任 |
|---|---|---|
| 1 | **K 未签发**：缺冻结候选镜像与依赖锁绑定 | 发布负责人 |
| 2 | 模型 4 active 未获准登记（无字段/无表） | 环境方 + A 线 |
| 3 | 五类业务签核角色无平台身份；`l3_acl`=0；`business_rule_set`=0 | 平台管理员/安全负责人 + 业务负责人 |
| 4 | 三库已获准 0/3 | DBA + 发布负责人 |
| 5 | 四组性能资源/恢复窗口/冻结镜像指纹缺失（B07 不能开跑） | 环境方 + 发布负责人/运维 |
| 6 | 500 题 0/500（缺 200）、300 题 unknown、40 题 0/40 | 五类签核角色 + A04/A5 |
| 7 | CI 基线 `baseline.csv` 陈旧 ⇒ 第十八次重算待做 | 基线包（批次末） |
| 8 | `verify_nav_baseline.py` exit 1（DEF-Q4D02-01） | Q4-D10 / NAV-01 |
| 9 | 5433 的 10 对象 `publishStatus` 全「未知」（B03-6） | 数据治理 |
| 10 | 编排链路零处受控数据模型授权闸门（A03 高危） | A 线 + 安全负责人 |
| 11 | 未闭合缺口 #20 / #21 / #23 | C01/C02 · 每进程独占库 · 主控/D09 |
| 12 | 三轮 CI 的 `merge-gate exit 5` 最终人工裁决（本包只供六项证据，不代签） | 主控 / D09 |
| 13 | **三轮结果**：轮 1 success 9/9；轮 2 failure 8/9（1 条 setup TRUNCATE lock timeout，环境/夹具）；轮 3 success 9/9；门禁轮 1 exit 5、轮 2/3 exit 3（STALE_RUN，因 main 前进到 650bd484） | 主控/D09 裁决 |

## 7　脱敏声明

本文件与 `K清单.md` 不含任何口令/密钥；数据库连接价值均为脱敏形态（`<redacted>`）。
5433 全程只读 SELECT；测试写入仅发生在 `qa_metadata_test_q4b04@5434`。
