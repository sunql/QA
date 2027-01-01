# Q4-B04 · tasks（联合候选锁定与三轮 CI）

日期：2026-12-31 ｜ 分支 `feat/q4-b04-candidate-lock` ｜ 基点 `e3255fdb`
图例：✅ 完成 ｜ ⏳ 进行中（等 attempt） ｜ ⚠️ 待验/外部依赖 ｜ 🚫 明确不做

## T0　准备（任务书纪律）

| 步骤 | 结果 | 状态 |
|---|---|---|
| 读任务书 B04 + 00 + 01 + 05 | 已读 | ✅ |
| `git status --short` / `git rev-parse HEAD` / `git log -1` | 干净；HEAD=`e3255fdb880e106651b32f470e050e16d93bdef5`；`test(ontology): …分片漂移假红` | ✅ |
| 核对 `origin/main` 与在途 PR | `origin/main`=GitHub main=`e3255fdb`；`gh pr list --state open`=0 | ✅ |
| 核对上游依赖（B01/B02/C01/C02/C03/A01/A02/A03/D02/B03/B05/B08/B09/D01/D03/D10） | 均已合入；关键结论见 `baseline.md` §3 | ✅ |

## T1　K 清单（**先交**，启动 B06/B07/D05）

| 步骤 | 命令 / 证据 | 结果 | 状态 |
|---|---|---|---|
| T1.1 代码 SHA / 工作树 / 范围 | `git rev-parse`、`git log`、`git diff --name-only 79c0e598..e3255fdb` | 25 个非文档文件；无 alembic/.github/scripts/docker 改动 | ✅ |
| T1.2 镜像 / 容器 | `docker ps`、`docker image inspect`、`docker inspect qa-backend` env | 后端 `9e55e022a071`（12-31 09:05，`d9d1ffcd` 树）；前端 `da2a4f9626e0`（12-30 14:09）⇒ **不含候选改动** | ✅ |
| T1.3 依赖锁指纹 | `shasum -a 256 backend/uv.lock frontend/package-lock.json` | uv.lock `800dac33…`；package-lock `3b46d309…` | ✅ |
| T1.4 数据库 / 迁移 | `alembic/versions` 末文件；5433/5434 SQL | 代码 head=0235（down 0234）；5433=0235/193 表；q4b04=0235/187 表 | ✅ |
| T1.5 菜单快照（5433 只读） | `SELECT`（见 `K清单.md` §5） | 125 行；有 path 71；可见叶 **51**；隐藏叶 **20**；额外隐藏 **14** | ✅ |
| T1.6 数据快照（5433 只读） | `SELECT count(*)` | business_object 10；semantic_release 9（3 ACTIVE）；关系表 0；指针非空 0；roles 2；l3_acl 0；business_rule_set 0 | ✅ |
| T1.7 模型（5433 只读） | `llm_config` / `system_config` | 7 行 4 active；全 `chat`；受控白名单 3 个（不含 `MiniMax-M3`）；无获准字段/表 | ✅ |
| T1.8 开关（容器 env） | `docker inspect qa-backend`（密钥已滤） | `ENABLE_NAV_CENTERS=true` 等 18 个 true；`ENABLE_ONTOLOGY_ACTIONS=false` 唯一 false | ✅ |
| T1.9 K 签发判定 | `K清单.md` §0 | **K 未签发**（缺 G-K1 冻结候选镜像 + G-K2 依赖锁绑定；责任：发布负责人） | ✅ |
| T1.10 提交 K 清单 | `git commit` `d1cdc8ea` | 仅 `K清单.md` | ✅ |

## T2　三轮 CI（同一 SHA `e3255fdb`、同一 run `52962902434` 三次 attempt）

| 步骤 | 结果 | 状态 |
|---|---|---|
| T2.1 启动驱动（后台） | `nohup bash scripts/three_round_regression.sh 52962902434 /tmp/b04-three-rounds &`；日志 `/tmp/b04-three-rounds.log` | ✅ |
| T2.2 轮 1（attempt 1） | CI 9/9 success；merge-gate failure（exit 5）；失败用例 0 | ✅ |
| T2.3 轮 2（attempt 2） | completed 23:34（23:36 记录）；CI **failure 8/9**；失败 1：`test_v15_int02_draft.py::test_关联区间重叠被拒绝`（setup TRUNCATE lock timeout，环境/夹具）；门禁 run `52991627298` exit 3（STALE_RUN） | ✅ |
| T2.4 轮 3（attempt 3） | completed 00:39（00:43 记录）；CI **success 9/9**；失败 0；门禁 run `53001280641` exit 3（STALE_RUN） | ✅ |
| T2.5 记录归档 | `/tmp/b04-three-rounds/` 全部 18 个文件 + 驱动日志 + 3 份 attempt meta → `artifacts/` | ✅ |
| T2.6 分片 / 失败归因 / 取消或异 SHA 检查 | 三轮同 SHA `e3255fdb`、均 completed、均未取消 ⇒ 三轮均计入；轮 2 失败归因=环境/夹具锁超时（非代码回归）；门禁单列（exit 5 / exit 3 / exit 3） | ✅ |
| T2.7 门禁 exit 5 人工确认材料 | 基线 2 failed→0；用例仍在（:1524/:1604）；分片 0（idx 320、144 文件）；计数 1380 不变；skipped 恒 9；无采集面裁剪；核心集合 OK | ✅（轮 1 数据） |
| T2.8 复核分片归属 | 本地按 `find|sort|mod 4` 复算：0/1/2/3 = 144/144/144/143 = CI 日志逐字一致；`test_ontology_api.py` idx 320→shard 0 | ✅ |

## T3　G1 原 11 项检查与分工

| 步骤 | 结果 | 状态 |
|---|---|---|
| T3.1 核对 11 原编号与四态 | 引 `Harness/changes/2026-12-27-v152-int-07/G1.md`：J01/J02/J03/J05/J06/X01/X02/X03 通过；J04/J07/J08 待验；阻断 0 | ✅ |
| T3.2 核对 10 个 G1 测试文件在候选树存在 | 全部 OK（`verification.md` §3.2） | ✅ |
| T3.3 分工交责任包 | J04→D01+D08；J07→D01+D07；J08→D07+D01；恢复→B07(+B08)；权限→B03+B06+D06；性能→B07(+B08)；整体复核→D08 | ✅ |
| T3.4 不重跑 / 不代签 | 仅引用原证据；未跑 11 项套件（本包非其主责） | ✅ |

## T4　变更影响（交 D08）

| 步骤 | 结果 | 状态 |
|---|---|---|
| T4.1 代码/迁移/CI 变更面 | `git diff` 统计（25 非文档文件；alembic/.github/scripts/docker 零改动） | ✅ |
| T4.2 写成 `verification.md` §5 + `design.md` §5 | 见文件 | ✅ |

## T5　交付六件套

| 文件 | 状态 |
|---|---|
| `K清单.md` | ✅（已提交 `d1cdc8ea`） |
| `baseline.md` / `design.md` / `tasks.md` / `rollback.md` / `summary.md` | ✅ |
| `verification.md`（含三轮表与结论；轮 2/3 已补） | ✅ |
| `artifacts/attempt{1,2,3}*.json` / `round*` / 日志 / 门禁 / K 快照 / 失败摘录 | ✅ |

## ⚠️ 待验 / 外部依赖（不阻塞本包提交，但不得视为已解决）

- **三轮结论**：轮 1 success 9/9、轮 2 failure 8/9（setup lock timeout）、轮 3 success 9/9；门禁轮 1 exit 5、轮 2/3 exit 3（STALE_RUN）；均待主控/D09 裁决，不代签。
- **运行中变更**：main 前进到 `650bd484`（docs-only，`[skip ci]`）；5433 被写入 D-01/D-02/D-14（roles 7 / users 23 / grants 60）。

- K 签发：G-K1/G-K2（发布负责人）→ 补齐后由授权角色签发，**本包不代签**。
- 模型获准（环境方+A 线）、业务签核角色身份（平台管理员/安全负责人+业务负责人）、三库获准（DBA+发布负责人）、
  四组资源与恢复窗口（环境方+发布负责人/运维）、名册签核（五类角色+A04/A5）。
- CI 基线 `baseline.csv` 第十八次重算（基线包）；`verify_nav_baseline.py` exit 1（D10/NAV-01）；
  5433 publishStatus 全「未知」（数据治理）；编排授权闸门（A 线+安全负责人）。
- 缺口 #20（C01 契约复核）、#21（同库并发需隔离库）、#23（exit 5 人工裁决）。

## 🚫 明确不做

- 不改产品代码；不改 `.github/workflows/`、`.github/ci-core-test-set.json`、CI 基线文件。
- 不构建/替换镜像；不写 5433；不推 main；不开 PR；不合并；不发布；不代签。
- 不重跑 G1 11 项套件；不用 mock 替代真实 run/真实查询。
