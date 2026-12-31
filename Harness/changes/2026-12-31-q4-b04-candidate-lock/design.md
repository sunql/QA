# Q4-B04 · design（联合候选锁定与三轮 CI）

## 1　总体思路

按任务书 §2 与 00 总控「B04 先发 K 清单再收三轮 CI，正式业务线无需等三轮结束才准备」：

1. **先出 K 清单**（`K清单.md`，独立提交 `d1cdc8ea`）——只做只读实测 + 指纹记录，
   不构建镜像、不改代码、不写 5433；缺技术必需项时**如实写「K 未签发 —— 缺 X」并指名责任方**。
2. **同时启动同一 SHA 的三轮完整 CI**（驱动脚本在后台跑，轮 2/3 各约 60 分钟，不阻塞文档与核对）。
3. **G1 原 11 项只做「检查 + 分工」**，不重跑、不代签；J04/J07/J08、恢复、权限、性能交对应责任包。
4. **变更影响单列**交 D08；业务签名由 D08 汇总。

## 2　三轮 CI 的判定规则（设计口径）

| 规则 | 口径 |
|---|---|
| 「三轮」定义 | **同一 run 的三次 attempt**（轮 1 = 既有 push run attempt 1；轮 2/3 由 `gh run rerun` 复跑）。同 SHA `e3255fdb` |
| 驱动 | `bash scripts/three_round_regression.sh 52962902434 /tmp/b04-three-rounds`（`ROUNDS=3`）。脚本只做「等 + 录 + 触发」 |
| 每轮记录 | `attempt{N}.json` / `attempt{N}_jobs.json` / `attempt{N}_fails.txt`（以及 `round{N}*` 别名）；归档到本目录 `artifacts/` |
| **取消 / 异 SHA 不计** | attempt 若被 `cancel-in-progress` 取消、或 head SHA ≠ `e3255fdb`，该轮**作废**（不进入三轮表），必要时应补跑使有效轮数 = 3 |
| **CI 与门禁分列** | ① 三轮完整 CI = run `52962902434` 的 9 个 job 结论；② 独立门禁 = `merge-gate / failure-set-diff`（run `52972768272` / check）；**两者不混算**；门禁自身的 `failure` 不并入 pytest 失败集合 |
| 失败归因 | 每轮失败集来自 `gh run view --log-failed` 的 `FAILED ` 行（脚本 `attempt{N}_fails.txt`）；归因到「代码 / 超时 / 取消 / 环境 / 检查关联」 |
| 分片 | integration = 排序后**下标 mod 4**（`ci.yml:532-543`）；复算与 CI 日志的 `Shard N: X test files` 逐字比对；unit = `ci.utils.ci_shard` 哈希 |
| 人工裁决 | 门禁 exit 5（净丢失失败用例）须人工确认「不是把失败藏起来」；本包只交确认材料（用例仍在 / 被执行 / 计数不变 / 采集面未缩），**不代签** |
| 历史 | 既有 attempt 1 可复用（同一 run / 同 SHA）；轮 2/3 必须等 attempt 计数**真的增长**才算触发成功（脚本内建） |

### 2.1 门禁 exit 5 的成因与预期处理

- run `52962902434` 的 merge-gate：**exit 5（NEEDS_REVIEW）**。
  闸门报告（check `164012987953`）：
  - 基线 run `52953640421`（head `c014d8bb`）：失败 **2** 条
  - 本轮 run `52962902434`（head `e3255fdb`）：失败 **0** 条
  - 净新增 0 / **净丢失 2** ⇒ 「须人工确认不是把失败藏起来了」
- 丢失的两条 = `test_ontology_api.py::testSyncMissingEmbeddings` 与
  `::testSyncMissingEmbeddingsWithClassAndPropertySameId`（见 `verification.md` §2.4）。
- 成因：A03 新增 `test_l4_failure_path_metering.py`（排序下标 288）⇒ `test_ontology_api.py` 下标 319→320，
  从 shard 3 漂到 shard 0；`qa_ci` Milvus 库惰性创建 ⇒ `database not found`。
  `e3255fdb` 给该文件加 module 级 Milvus 隔离库夹具（+19 行，唯一改动）⇒ 两用例转绿。
- **人工裁决说明**（本包给出，裁决不代签）：见 `verification.md` §2.4 六项确认材料。
- 历史说明：前几轮 main 的 merge-gate 红是**被后续 push 取消**的 exit 3（600+ cancelled 历史），不是 CI 失败；
  本包候选期间**不推 main**，避免 cancel-in-progress 清掉正在跑的 attempt。
- **运行中 main 前进导致的 exit 3（轮 2/3 门禁）**：main 在轮 2 运行中被 docs-only push 前进到 `650bd484`（`[skip ci]`，未起新 run）；
  门禁工具 `ci_head.resolveHeadFreshness` 以「run head == 分支当前 head」判新鲜度 ⇒ 判 `STALE_RUN` 并退出 3。
  该 exit 3 属「PR run 已过期 / 须重跑或换基线后再对差」，**不是 CI 失败**；门禁单列，不与 pytest 失败集合混算。
  三轮 CI 的 headSha 仍恒为 `e3255fdb`（同一 run 的 3 次 attempt）。

## 3　K 签发判定（技术必需项 vs 授权类缺口）

`K清单.md` §0 将缺口分两类：

- **技术必需项（阻塞签发）**：候选可复现所需的客观字段——代码 SHA、镜像+digest、依赖锁指纹（及其与镜像绑定）、
  数据库迁移版本、菜单快照、数据快照、模型登记、开关、范围。
  当前缺：**G-K1 冻结候选镜像（e3255fdb 对应）与 digest**、**G-K2 依赖锁指纹与冻结镜像的绑定**。
- **授权类缺口（记入 K 清单、交下游/授权方，不冒充技术项）**：模型获准、业务签核角色身份、三库获准、
  四组资源与恢复窗口、名册签核、编排授权闸门、CI 基线重算、verify_nav_baseline 缺陷、
  5433 publishStatus 未知、缺口 #20/#21/#23。
- 依据：00 总控「**业务签认、技术通过与生产授权分开**」；任务书 §3.1「缺技术必需项不得签发 K」。
- **不代签**：签发由发布负责人/授权角色在补齐 G-K1/G-K2 后作出；本包只交证据。

## 4　G1 原 11 项检查与分工（不做重跑、不代签）

- 源头：`Harness/changes/2026-12-27-v152-int-07/G1.md`（11 原编号：J01–J08、X01–X03；四态 8 通过 / 0 阻断 / 3 待验）。
- 本包**只做**：核对 11 项对应测试文件在候选树 `e3255fdb` 仍存在（10 个文件均 OK），沿用原结论；
  不重跑（引旧版且差异分析见 `verification.md` §3）。
- **分工交对应责任包**（避免等后置验收才锁 K）：

| 项 | 内容 | 交谁 | 依据 |
|---|---|---|---|
| **J04** | 制度文档失权策略裁决（整条隔离 vs 保留授权事实 + 重算） | **D01**（授权/签认续办）+ **D08**（汇总）；裁决人=采购业务负责人+安全/权限负责人 | G1.md §6 D-01；D01 `approval-checklist.csv` |
| **J07** | 「经授权治理人员」角色不存在（治理角色） | **D01**（B03-ROLE 角色码）+ **D07**（J07/J08 安全验收） | G1.md §6 D-02；D07 任务书 §2.4 |
| **J08** | 存量无依赖历史口径（消息侧 / Agent 运行侧） | **D07**（J07/J08 安全验收）+ **D01**（口径裁决人） | G1.md §6 D-03/D-04；D07 任务书 §2.4 |
| **恢复** | 恢复对账 / 恢复窗口 / 快照 / 回滚 | **B07**（12 组性能实测与恢复对账，依赖 B08 预检）；恢复窗口授权=发布负责人+运维 | B07 任务书 §2/§3；B08 summary §2 |
| **权限** | 权限/撤权/越权零泄漏 | **B03**（授权矩阵/策略 7 读侧过滤点）+ **B06**（三库 45 例权限零泄漏）+ **D06**（三端撤权/回退） | B03 summary；B06/D06 任务书 |
| **性能** | 12 组性能 + 性能 p95 口径 | **B07**（正式）+ **B08**（预检/资源） | B07/B08 任务书 |
| 11 项整体 | G1 最终复核 | **D08**（联合验收/冻结） | D08 任务书 §2.2 |

## 5　变更影响（交 D08）

| 维度 | 候选相对 `79c0e598`（#403 合并）的变更 | 影响 |
|---|---|---|
| 后端生产代码 | 1 文件 1 处：`agent_runtime_service.py`（A03 失败轮 Token 计量补记）+ 5 个 `backend/scripts/eval/fusion/*` 脚本（A01 融合量纲/计分） | 影响 G3 模型计量口径；不影响数据面 schema |
| 后端测试 | 3 文件：`test_ontology_api.py`（夹具）、`test_l4_failure_path_metering.py`（新）、`test_q4_a01_unit_convention.py`（新） | `test_l4_failure_path_metering.py`（integration，新）使 integration 排序下标 +1 ⇒ 分片漂移 ⇒ 需重算基线（A-7） |
| 前端 | 16 文件：C02（表单/工作台/共享样式）、C03（应用目录/首页/帮助） | `/object-workbench` 样式真实变更（C02 §3.1）；V31 样板批次启用 `v32-object-workbench`、`v33-applications-home`；整站迁移 U1–U4 未含在 K |
| 迁移 | **无**（`backend/alembic` 零改动，仍 0235） | 无需新迁移对账；0235 写路径 5433 仍未触发（B03-6） |
| CI / 门禁文件 | **无**（`.github` / `scripts` / `docker` 零改动） | 门禁规则不变；CI 面未变 |
| 证据 / 文档 | 389 个 `Harness/changes` + 40 个 `docs/nav` 文件 | 仅证据新增，不改产品 |
| 运行中变更 | main tip 前进到 `650bd484`（经 `199bae59`；2 个 docs-only 文件，`[skip ci]`；代码树同 `e3255fdb`）；5433 被写入 D-01/D-02/D-14（roles 2→7、users 23、grants 60） | 见 `K清单.md` §13、`verification.md` §2.8 |
| 对下游 | B06：模型 4 active 未获准、三库 0/3、名册未签 ⇒ 不能宣称可正式开跑；B07：资源/恢复窗口缺 ⇒ 不能开跑；D05：身份/模型/规则未批；D08：K 未签发 + 业务签认汇总 | 见 `K清单.md` §9/§13、`verification.md` §5 |

## 6　边界与不做

- 不改产品代码、不改 `.github/workflows/`、`.github/ci-core-test-set.json` 与 CI 基线文件。
- 不构建/替换镜像（只读 inspect）；不写 5433；不推 main / 不开 PR / 不合并 / 不发布。
- 不重跑 G1 11 项、不代签、不伪造 run ID 或计数；缺证写「待验」。
