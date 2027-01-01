# Q4-B04 · summary ｜ 联合候选锁定与三轮 CI

**状态：DONE_WITH_CONCERNS**（K 未签发；三轮 CI 2 过 1 败；门禁未放行）
**任务**：`docs/1230/QA_Harness_第四批开发工作包_V1.3/B线/B04_联合候选锁定与三轮CI.md` ｜ W3 ｜ 准备与核对
**候选代码**：`e3255fdb880e106651b32f470e050e16d93bdef5`（三轮 run head；提交日 2026-12-31 20:15:50 +0800）
**分支**：`feat/q4-b04-candidate-lock` ｜ worktree `.worktrees/q4-b04`（基点 `e3255fdb`）
**性质**：准备与核对（零产品改动 / 零 CI 改动 / 未写 5433 / 未推 main / 未开 PR / 未代签）
**日期**：2026-12-31 ～ 2027-01-01（三轮 attempt 2/3 跨午夜）

---

## 1　一句话结论

**K 未签发** —— 缺「e3255fdb 对应的冻结候选镜像 + digest」（G-K1）与「依赖锁指纹绑定」（G-K2，责任方=发布负责人）；
其余 K 维度（SHA / 依赖锁 / alembic 0235 / 菜单 125-51-20-14 / 数据 10-9-0 / 模型 4 active 未获准 / 开关）**均已取值可复核**。
同一 SHA `e3255fdb` 的 run `52962902434` 三轮 attempt：**轮 1 success 9/9（失败 0）**；
**轮 2 failure 8/9（失败 1：setup TRUNCATE lock timeout，环境/夹具）**；**轮 3 success 9/9（失败 0）** —— 三轮均同 SHA、未取消、均计入。
独立门禁**单列**：轮 1 **exit 5**（净丢失 2，已备六项人工确认材料＝分片漂移假红被修好，不是藏失败）；
轮 2/3 **exit 3（STALE_RUN）**——因 main 在轮 2 运行中前进到 `650bd484`（docs-only，`[skip ci]`）。**均未放行，裁决不代签**。

## 2　核心交付

| 交付 | 位置 | 状态 |
|---|---|---|
| **K 清单（先交，启动 B06/B07/D05）** | `K清单.md`（提交 `d1cdc8ea`，+ §13 运行中变更） | ✅ 已交；**K 未签发** |
| 六件套 | `baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md` | ✅ |
| 三轮 CI 记录 | `verification.md` §2、`artifacts/attempt{1,2,3}{.json,_jobs.json,_fails.txt,_meta.json}`、`three-round-driver.log` | ✅ 三轮齐 |
| 门禁证据（单列） | `artifacts/gate-check-164012987953.json`、`gate-run-52972768272-exit.txt`、`gate-run-52991627298-exit.txt`、`gate-run-53001280641-exit.txt` | ✅ |
| K 快照原始查询 | `artifacts/k-snapshot-5433.txt`（14:35Z）、`artifacts/k-snapshot-5433-post-650bd484.txt`（15:39Z 重取） | ✅ |
| 轮 2 失败证据 | `artifacts/attempt2-shard2-failure-excerpt.txt`、`artifacts/baseline-run-52953640421-shard0-excerpt.txt` | ✅ |
| G1 原 11 项检查 + 分工 | `verification.md` §3、`design.md` §4 | ✅ |
| 变更影响（交 D08） | `verification.md` §5、`design.md` §5 | ✅ |

## 3　K 清单要点

| 维度 | 值 | 证据 |
|---|---|---|
| main SHA（K 候选代码） | `e3255fdb880e106651b32f470e050e16d93bdef5`（三轮 run head） | `git rev-parse`；`gh run view 52962902434` |
| main tip（运行时已前进） | `650bd484f8afca266205d790128f7dfb615940a9`（经 `199bae59`，2 个 docs-only 提交，`[skip ci]`；**代码树逐字同 e3255fdb**） | `git diff --name-only e3255fdb..origin/main` |
| 镜像（共享栈） | 后端 `qa-system-backend:latest`/`nav-1231-0235` ID `9e55e022a071`（12-31 09:05，树 ≈ `d9d1ffcd`）；前端 `qa-system-frontend:latest` ID `da2a4f9626e0`（12-30 14:09） | `docker ps` / `docker image inspect`；**均早于候选改动 ⇒ 缺冻结候选镜像** |
| 依赖锁 | `uv.lock` `800dac33…`；`package-lock.json` `3b46d309…` | `shasum -a 256` |
| 数据库 | alembic head **0235**（down 0234）；5433 `0235`/193 表；q4b04 `0235`/187 表 | SQL（5433 只读） |
| 菜单（存量口径） | `menu_config` **125** 行；有 path **71**；**可见叶 51**；**隐藏叶 20**；**额外隐藏 14**（+ 反向 1 `item.procurementBindings`） | 5433 SQL；B09/D02 |
| 数据 | `business_object` **10**；`semantic_release` **9**（3 ACTIVE 无批准人）；`business_object_release_publication` **0**；指针非空 0 ⇒ publishStatus 全「未知」 | 5433 SQL；B02/B03-6 |
| 模型 | `llm_config` 7 行 / **4 active**，全未获准（无字段/无表）；受控白名单 3 个不含 `MiniMax-M3` | 5433 SQL；A03 |
| 开关 | `ENABLE_NAV_CENTERS=true` 等 18 个 true；`ENABLE_ONTOLOGY_ACTIONS=false` 唯一 false；`APP_ENV=development`、`AUTH_MODE=real` | 容器 env（密钥已脱敏） |
| 身份（运行中已变） | 14:35Z：roles 2 / users 15 / grants 54；**15:17Z 落库后：roles 7**（+5 业务角色）/ **users 23** / user_roles 19 / grants 60；`l3_acl`=0、`business_rule_set`=0（未变） | `K清单.md` §13；`artifacts/k-snapshot-5433-post-650bd484.txt` |
| 范围 | main `e3255fdb`（#403 + W0 13 包 + W1 5 包 + C01/C03 证据 + 夹具修复）；25 个非文档文件；无迁移/CI 改动；**不含** U1–U4 全站迁移与晚于 e3255fdb 的提交 | `git diff --name-only 79c0e598..e3255fdb` |

## 4　三轮 CI（同一 SHA `e3255fdb`，run `52962902434`）

| 轮 | attempt | headSha | 末态 | CI 9 job | 失败用例 | 取消/异 SHA | 门禁（单列） |
|---|---:|---|---|---|---:|---|---|
| 1 | 1 | `e3255fdb…` | completed | **success 9/9** | 0 | 否 / 否 | run `52972768272` → **exit 5**（净丢失 2） |
| 2 | 2 | `e3255fdb…` | completed | **failure 8/9** | 1：`test_v15_int02_draft.py::test_关联区间重叠被拒绝`（ERROR at setup，TRUNCATE lock timeout） | 否 / 否 | run `52991627298` → **exit 3**（STALE_RUN） |
| 3 | 3 | `e3255fdb…` | completed | **success 9/9** | 0 | 否 / 否 | run `53001280641` → **exit 3**（STALE_RUN） |

- **取消或异 SHA 不计**：三轮均 completed、同 SHA ⇒ 三轮全部有效。
- **轮 2 失败归因**：`ERROR at setup` —— conftest 的 `TRUNCATE TABLE public.* ... RESTART IDENTITY CASCADE`
  被 `asyncpg.exceptions.LockNotAvailableError: canceling statement due to lock timeout` 中断；
  该分片汇总 `1597 passed, 22 skipped, 1 error in 3708.17s`；`test_v15_int02_draft.py` 不在 `e3255fdb` 改动集、轮 1 同片 success
  ⇒ **环境/夹具锁超时，非产品代码回归**；如实计入，不伪造重跑，最终判定交主控/D09。
- **门禁 exit 5（轮 1，main 前进前）**：基线 run `52953640421`（`c014d8bb`）失败 2 → 本轮失败 0 ⇒ 净丢失 2
  （`test_ontology_api.py` 两用例）。六项确认材料：用例仍在 `:1524/:1604`、修复后通过（本地亦 2 passed）、
  总数 1380 不变、skipped 恒 9、分片 idx 320→shard 0（复算 144/144/144/143 与 CI 一致）、无采集面/核心集合缩小
  ⇒ **是分片漂移假红被 `e3255fdb` 夹具修好，不是藏失败**；放行裁决不代签。
- **门禁 exit 3（轮 2/3）**：`STALE_RUN` —— run head `e3255fdb` ≠ 分支当前 head `650bd484`（main 运行中被 docs-only push 前进）；
  `ci_head.resolveHeadFreshness` 判过期；`core_check_exit_code=0`。这是门禁设计行为，**不是 CI 失败**。
  ⇒ 三次门禁均未签发「可合并」（轮 1 待人工确认、轮 2/3 过期）。

## 5　G1 原 11 项（检查 + 分工，不重跑不代签）

- 沿用 `Harness/changes/2026-12-27-v152-int-07/G1.md`：**通过 8（J01/J02/J03/J05/J06/X01/X02/X03）/ 阻断 0 / 待验 3（J04/J07/J08）**。
- 候选树内 10 个 G1 测试文件**全部存在**（exit 0）。
- 分工：**J04**→D01(+D08)；**J07**→D01+D07；**J08**→D07+D01；**恢复**→B07(+B08)；**权限**→B03+B06+D06；**性能**→B07(+B08)；11 项整体复核→D08。

## 6　变更影响（交 D08）

- 相对 `79c0e598`（#403）：454 文件（+140,011/-409），其中**非文档 25 个**（后端 9 = 1 生产 + 3 测试 + 5 脚本；前端 16）；
  后端生产改动 1 处（`agent_runtime_service.py` A03 计量修复）+ A01 5 个 eval 脚本；前端 C02/C03 16 文件；
  **迁移零改动、CI/门禁/脚本/docker 零改动**。
- 下游：B06（模型未获准 / 三库 0/3 / 名册未签）、B07（四组资源 / 恢复窗口缺）、D05（身份/模型/规则未批）、
  D08（K 未签发 + 业务签认汇总）、D09（菜单存量口径 51/20/14 + DEF-Q4D02-01）。
- 重锁条件：任何晚于 `e3255fdb` 的新提交或 UI 全站迁移纳入候选 ⇒ 重锁 K + 重跑同 SHA 三轮。
  ⚠️ 运行中 main 已前进到 `650bd484`（docs-only；代码树同 `e3255fdb`）⇒ 是否以 `650bd484` 重锁由主控/发布负责人裁定。

## 7　concerns（如实登记，不代签）

| # | concern | 状态 / 责任 |
|---|---|---|
| 1 | **K 未签发**：缺冻结候选镜像+digest（G-K1）与依赖锁绑定（G-K2） | 发布负责人 |
| 2 | **三轮 CI 非全绿**：轮 2 failure（1 条 setup TRUNCATE 锁超时，环境/夹具；轮 1/3 success） | 主控/D09 裁定；复验条件=重跑或放宽夹具锁超时（需授权） |
| 3 | **三道门禁均未放行**：轮 1 exit 5（净丢失 2，待人工确认材料已备）；轮 2/3 exit 3（STALE_RUN，因 main 前进到 650bd484） | 主控/D09 |
| 4 | **main 运行中前进** `e3255fdb`→`650bd484`（docs-only，`[skip ci]`）：K 的 main SHA 与三轮 run head 字形不同；是否重锁/重跑待裁 | 主控 + 发布负责人 |
| 5 | **5433 运行中被写入**（D-01/D-02/D-14，15:17Z）：roles 2→7、users 23、grants 60；K 身份/数据快照已过时（§13 已重取）；`l3_acl`/`business_rule_set` 仍 0；五类业务签核角色可登录/生效**待验** | D01/主控；本包只记录不宣称闭合 |
| 6 | 模型 4 active 仍**未获准登记**（无字段/无表；`MiniMax-M3` 不在白名单）；`199bae59` 有 D03-MODEL 决定但落库范围仅 D01/D02/D14 | 环境方 + A 线 |
| 7 | 三库已获准 0/3（Oracle 持 DBA；MySQL 只读但实例非获准） | DBA + 发布负责人 |
| 8 | 四组性能资源 / 恢复窗口 / 冻结镜像指纹缺失（B07 不能开跑） | 环境方 + 发布负责人/运维 |
| 9 | 500 题 0/500（缺 200）、300 题 unknown、40 题 0/40（`199bae59` 有决定，落库/执行未验） | 五类签核角色/A04/A5 |
| 10 | `baseline.csv` 陈旧 ⇒ 第十八次重算待做 | 基线包（批次末） |
| 11 | `verify_nav_baseline.py` exit 1（DEF-Q4D02-01） | Q4-D10 / NAV-01 |
| 12 | 5433 的 10 对象 `publishStatus` 全「未知」（B03-6） | 数据治理 |
| 13 | 编排链路零处受控数据模型授权闸门（A03 高危） | A 线 + 安全负责人 |
| 14 | 缺口 #20 / #21 / #23（#23 = 门禁 exit 5 人工裁决；#22 轮 2 失败归因见上） | C01/C02 · 每进程独占库 · 主控/D09 |

## 8　提交

| 提交 | 内容 |
|---|---|
| `d1cdc8ea` | `K清单.md`（先交，启动 B06/B07/D05） |
| `de3ef26b` | 六件套 + 门禁 exit 5 人工确认材料（轮 1 已记） |
| `85259d8d` | K 快照原始查询证据（5433 只读） |
| `4bfc0c5e` | 修正文件计数（后端 9 = 1 生产 + 3 测试 + 5 脚本） |
| `c72593a1` | 轮 2 记录 + 运行中 main 前进与 5433 重取快照 |
| `7dae14fb` | 轮 3 记录 + 三轮结论 + summary 定稿 + `artifacts/` |
