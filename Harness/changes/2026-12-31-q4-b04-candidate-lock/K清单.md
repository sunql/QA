# Q4-B04 · 联合候选 K 清单（v1，2026-12-31）

> 任务：`docs/1230/QA_Harness_第四批开发工作包_V1.3/B线/B04_联合候选锁定与三轮CI.md` §2.1
> 交付对象：**B06 / B07 / D05**（正式实测线）、**D08**（变更影响）
> 采集环境：worktree `.worktrees/q4-b04`（HEAD = main `e3255fdb`）、共享栈容器（localhost:8000/5173/5433）、
> 5434 隔离库 `qa_metadata_test_q4b04`
> 纪律：**未改产品代码、未写 5433（仅 SELECT）、未构建/替换镜像、未推 main、未发布、未代签**。

## 0　签发判定

**K 已签发（2027-01-01，发布负责人 孙启琳）** —— 签发记录见 **§15**；G-K1（冻结候选镜像）与 G-K2（依赖锁指纹绑定）已补齐（§14）。

| # | 缺项（技术必需项） | 现状 | 责任方 |
|---|---|---|---|
| G-K1 | **冻结候选镜像（代码 = e3255fdb）与镜像 digest** | ✅ **已冻结（2027-01-01，主控构建）**：后端 `qa-system-backend:k-e3255fdb` = `sha256:55ef8d764868efd8f3c5e0c2fcc228ff0cc50f0b4d7fb8a5339f0f68f14b5c10`；前端 `qa-system-frontend:k-e3255fdb` = `sha256:a8080daa39e42a5d88d6d724c31a2f4a34408ba60c4db85bfc2014ec07b08e91`。构建输入 = `.worktrees/k-e3255fdb`（`git worktree add --detach e3255fdb`，工作区 0 改动）；前端带 `--build-arg VITE_API_BASE_URL=http://localhost:5173/api/v1`（与现役一致）。内容自证见 §14 | **发布负责人**（签署；B08 的 `B03_IMAGE_DIGEST` 可取上列 digest） |
| G-K2 | **依赖锁指纹与冻结镜像的绑定登记**（`B03_DEPENDENCY_LOCK_SHA256`） | ✅ **已绑定（2027-01-01）**：前后端镜像均以 `e3255fdb` 树为构建上下文；镜像内 `uv.lock` sha256 实跑 = `800dac33d90c54280b5c20199e1954a324c4e1fafd9604c586d36a11313a8c42`（= §3 值 ✓）；构建上下文 `package-lock.json` = `3b46d309ca3ee0f0ebe0bdc5c010c7e81c83d0e7bf5bca441e8b8001b9b3ef25`（= §3 值 ✓） | **发布负责人**（签署） |

> ⚠️ **运行中变更（2026-12-31 23:12–23:17 +0800）**：main tip 由 `e3255fdb` 前进到 **`650bd484`**（中间 `199bae59`），两个提交均为 **docs-only**（`Harness/changes/2026-12-31-q4-authz-decisions/` 下 2 个文件，`[skip ci]`），
> 代码树与 `e3255fdb` **逐字相同**；但 **5433 的身份/授权数据已被写入**（D-01/D-02/D-14：roles 2→7、users 23、user_roles 19、data_permission_grant 60）。
> ⇒ K 的「身份/数据」快照以 §13 的**重取快照**为准；三轮 CI 的 headSha 仍为 `e3255fdb`（run `52962902434`，未起新 run）。详见 §13。
>
> 其余 7 个维度（main SHA、依赖锁值、数据库、菜单、数据、模型、开关）与「范围」**均已取值并可复核**；
> 模型/身份/三库/性能资源的**授权类**缺口单列于 §9（按 00「业务签认、技术通过与生产授权分开」，
> 不参与技术签发判定，但**阻断下游正式实测与业务签认**，不得被误读为已解决）。
> **本包不代签**：签发须由发布负责人/授权角色在补齐 G-K1/G-K2 后作出。

---

## 1　候选代码（main）

| 项 | 值 | 证据 |
|---|---|---|
| main SHA | **`e3255fdb880e106651b32f470e050e16d93bdef5`** | `git rev-parse HEAD origin/main`（两者一致）；`git log -1 --format='%H %ci'` = `2026-12-31 20:15:50 +0800` |
| commit 标题 | `test(ontology): 给 test_ontology_api.py 挂 module 级 Milvus 隔离库夹具 —— 修分片漂移假红` | `git log -1` |
| 最近 10 个 main 提交（候选构成） | `e3255fdb` ← `c014d8bb`(C01 证据) ← `6c2c2dd0`(C03) ← `430080a7`(W1 三包 A02/A03/C02) ← `7d521874`(A01) ← `6fb6b3ee`(W0 Wave2 证据) ← `84167252`(W0 Wave1 证据) ← `3ad8f4cc` ← `2e388836` ← `d9d1ffcd` ← `79c0e598`(#403 合并) | `git log --oneline -12 main` |
| 工作树 | 干净（`git status --short` 空） | 实测 |

## 2　镜像 / 镜像 tag（共享栈实际运行态）

| 容器 | 镜像 tag | Image ID | Created | 与候选关系 |
|---|---|---|---|---|
| `qa-backend`（8000） | `qa-system-backend:latest` = `qa-system-backend:nav-1231-0235` | `sha256:9e55e022a0712afcc712d323d790485312c9c440d2986d701095dd338cd9bb39`（短 `9e55e022a071`） | 2026-12-31 09:05:01 +0800（`2026-12-31T01:05:01Z`） | **旧**：树 = `d9d1ffcd`（`79c0e598` + 2 条 docs）⇒ 缺 A01/A03 后端改动 |
| `qa-agent-orchestration-worker` | `qa-backend:offline` | 同上 `9e55e022a071` | 同上 | 同上 |
| `qa-document-worker` | `qa-backend:offline` | 同上 `9e55e022a071` | 同上 | 同上 |
| `qa-frontend`（5173） | `qa-system-frontend:latest` = `qa-system-frontend:pre-batch2-final` | `sha256:da2a4f9626e0bfa53c4f5011f8071d0f8a0d77096372a29f25a9778eca4a1ac2`（短 `da2a4f9626e0`） | 2026-12-30 14:09:00 +0800（`2026-12-30T06:09:00Z`） | **旧**：早于 #403（12-31 07:46）与 W1 前端（C02 18:38 / C03 19:00） |

**「镜像 ≠ 候选」的代码差异（可复核）**：

- 后端自旧镜像基线 `d9d1ffcd` 之后变了 9 个文件：`app/services/agent_runtime_service.py`（A03 计量漏记修复）、
  `app/tests/integration/test_ontology_api.py`、`test_l4_failure_path_metering.py`、`test_q4_a01_unit_convention.py`、
  `scripts/eval/fusion/{scoring,unit_convention,v152_mode_results,v15_runner_judge,value_compare}.py`。
  证据：`git diff --name-only d9d1ffcd..e3255fdb -- backend/`
- 前端自 `d9d1ffcd` 之后变了 16 个文件（C02 表单/工作台、C03 应用目录/首页等）：
  `git diff --name-only d9d1ffcd..e3255fdb -- frontend/`
- 镜像无 commit 标签（`docker image inspect ... .Config.Labels` 为空）⇒ 只能按构建时间 + 差异文件核对，
  **不能宣称镜像含候选代码**。
- 旧镜像 tag 说明：`qa-system-backend:pre-1231-0235` / `qa-system-backend:nav-1229` = `8b979e5f209f`（回退锚点，非候选）。

## 3　依赖锁指纹（候选树 = e3255fdb）

| 文件 | SHA-256 | 命令 |
|---|---|---|
| `backend/uv.lock` | `800dac33d90c54280b5c20199e1954a324c4e1fafd9604c586d36a11313a8c42` | `shasum -a 256 backend/uv.lock` |
| `frontend/package-lock.json` | `3b46d309ca3ee0f0ebe0bdc5c010c7e81c83d0e7bf5bca441e8b8001b9b3ef25` | `shasum -a 256 frontend/package-lock.json` |

> 指纹已算；**未绑定冻结镜像**（见 §0 G-K2）。B08 要求的 `B03_DEPENDENCY_LOCK_SHA256` 应取本表值并以冻结镜像的
> 实际构建输入复核（`docker build` 上下文须为 e3255fdb 树）。

## 4　数据库（迁移 / schema）

| 项 | 值 | 证据 |
|---|---|---|
| 迁移 head（代码） | **`0235`**（`0235_business_object_release_publication.py`，`down_revision = "0234"`） | `ls backend/alembic/versions \| tail`；文件 `:47` |
| 候选期新增迁移 | **无**（`79c0e598..e3255fdb` 未改 `backend/alembic`） | `git diff --name-only 79c0e598..e3255fdb -- backend/alembic`（空） |
| 5433 共享库 `qa_metadata` | `alembic_version = 0235`；**193** 张 public 表 | `docker exec qa-postgres psql -U qa_user -d qa_metadata -Atc ...`（只读 SELECT） |
| 本包隔离库 `qa_metadata_test_q4b04`（5434） | `alembic_version = 0235`；**187** 张 public 表 | `docker exec qa-pg-a1 psql -U qa_user -d qa_metadata_test_q4b04 -Atc ...` |
| 0235 可逆性 / 写读路径 | B02 已验：0234⇄0235 往返对称；写路径 `writePublishPointers` / 读路径 `resolvePublishInfos` 真实 PG + API 一致；多作用域交叠符合方案甲 | `Harness/changes/2026-12-31-q4-b02-0235-verify/summary.md` §1 |
| 0235 写路径生产态 | **从未触发**（5433 关系表 0 行、指针全空） | 见 §6 数据；B02 C3 |

## 5　菜单快照（5433 `qa_metadata`，**只读 SELECT**）

> ⚠️ **存量口径**（下游 B06/B07/D05/D09 现场核验必须按此口径，不要按 03 表基线口径）。

| 项 | 值 | SQL / 证据 |
|---|---|---|
| `menu_config` 总行数 | **125** | `SELECT count(*) FROM menu_config` |
| 有 `path` 的行（叶） | **71** | `WHERE path IS NOT NULL AND path <> ''` |
| **可见叶** | **51** | 同上 `AND visible = true` |
| **隐藏叶** | **20** | 同上 `AND visible = false` |
| 中心 / 分组 / 无 path 行 | `center.*` 7 / `group.*` 34 / 无 path 54 | 同上 |
| 全表 visible 分布 | true 103 / false 22 | `SELECT count(*) FILTER (WHERE visible)` |
| 基线隐藏 7 码比对 | 6 一致 + **1 反向**（`item.procurementBindings` 基线隐藏、存量可见） | B09 `baseline.md` §2.1 |
| **额外隐藏 14 码**（基线未标隐藏、存量隐藏） | `item.dataQualityGenerate`·`item.dataQualityReport`·`item.dataQualityRuleParams`·`item.kpiGovernance`·`item.opsDashboard`·`item.reports`·`item.researchCompare`·`item.researchSession`·`item.retrievalEval`·`item.supplier360`·`item.supplierRisk`·`item.wikiGraph`·`item.wikiImport`·`item.wikiPages` | B09 `baseline.md` §2.2 |
| 七中心导航（admin） | 7 中心 / 29 组 / 53 页；warnings 13 条均 `OUTSIDE_CENTER`（契约预期） | B09 §1 |
| 基线 68 码在库情况 | 68 码全在、路径零漂移；退役 3 码为 `visible=false` 墓碑 | D02 `summary.md` §3 R3 |
| ⚠️ 官方基线校验工具 | `docs/nav/tools/verify_nav_baseline.py` **exit 1**（`KeyError: 'SECTIONS'`，DEF-Q4D02-01）⇒ 菜单基线校验**不可用官方工具复现**；本快照由 SQL 实查 + D02 只读替代工具（exit 0 / 30 断言）支撑 | D02 `verification.md` T6；责任：Q4-D10 / NAV-01 |

## 6　数据快照（5433 `qa_metadata`，**只读 SELECT**）

| 项 | 值 | 证据 |
|---|---|---|
| `business_object` | **10** | `SELECT count(*) FROM business_object` |
| `semantic_release` | **9**（ACTIVE 3 / ARCHIVED 3 / DRAFT 2 / VALIDATED 1） | `GROUP BY status` |
| `business_object_release_publication`（0235 关系表） | **0** | `SELECT count(*)` |
| `business_object.published_release_id` 非空 | **0** | `WHERE published_release_id IS NOT NULL` |
| 10 个对象 `publishStatus` | **全部「未知」**（关系表 0 + 指针空）⇒ 非「修复已生效」，是数据治理缺口 B03-6 | B02 `baseline.md` §3.2 |
| `roles` | **2** 行：`admin`（绑定 6 用户）/ `user`（5 用户）；共 15 用户（4 个无角色） | `SELECT r.code, count(ur.user_id) ...`；D01 summary §2.1 |
| `l3_acl` / `business_rule_set` | **0** / **0** | `SELECT count(*)` |
| `approval_task` | 24 行，`subject_type` 全 `workflow_instance`（与业务规则无关，不可当批准证据） | D01 summary §2.3 |
| `ai_application_grant` | 0 行 | B09 §1 |
| 语义批准状态 | `semantic_release` 9 行**无批准人字段** ⇒ 3 条 ACTIVE **仅存在、非已获业务批准**；`approved-rules.json` `rules: []` | D01 summary §2.3 |

## 7　模型快照（5433 `qa_metadata`，**只读 SELECT**）

| 项 | 值 | 证据 |
|---|---|---|
| `llm_config` 行数 | **7**，其中 active **4** | `SELECT id, model_name, provider, is_active, capability_type, weight FROM llm_config` |
| active 4 行 | id 1 `deepseek-chat` / id 3 `Qwen3.8-27B-4bit` / id 9 `MiniMax-M3` / id 12 `Qwen4-35B-A3B-4bit`（provider：`openai_compatible_proxy`；能力全 `chat`） | 同上 |
| 受控数据模型白名单 | `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS = Qwen3.8-27B-4bit,Qwen4-35B-A3B-4bit,deepseek-chat` ⇒ **`MiniMax-M3` 不在白名单** | `SELECT key, value FROM system_config WHERE key LIKE 'LLM%'` |
| **获准登记** | **不存在**：`llm_config` 无 approver 类字段、仓内无 `model_approval` 类表（`information_schema` 枚举仅 `approval_task`） | A03 `baseline.md` §1.4；`SELECT table_name ... LIKE '%approv%'` |
| 其他 | 无 vision 模型登记（7 行全 `chat` ⇒ vision 能力池恒空 ⇒ 503）；3/4 active 模型单价 0 | A03 summary §2.1 |

## 8　开关（共享栈 `qa-backend` 容器 env；`docker/.env` 为 gitignored 本地配置）

| 类别 | 值 |
|---|---|
| 运行模式 | `APP_ENV=development`、`AUTH_MODE=real`、`LOG_LEVEL=INFO` |
| 数据库 | `DATABASE_URL=postgresql+asyncpg://qa_user:<redacted>@postgres:5432/qa_metadata`（容器内网；宿主 `localhost:5433`） |
| 外部服务 | `NEO4J_URI=bolt://neo4j:7687`、`MILVUS_URI=http://milvus-standalone:19530`、`MILVUS_COLLECTION=ontology_embeddings`（**以上为容器值，密钥已脱敏**） |
| **七中心** | **`ENABLE_NAV_CENTERS=true`** |
| 其余 `ENABLE_*=true`（18 项） | `ENABLE_AGENT_ORCHESTRATION` · `ENABLE_AI_APPLICATIONS` · `ENABLE_AI_APP_DESIGNER` · `ENABLE_ANSWER_SAMPLES` · `ENABLE_CHAT_ANALYSIS` · `ENABLE_GOV_QUALITY_SCAN` · `ENABLE_KNOWLEDGE_DRAFT` · `ENABLE_KNOWLEDGE_FACADE` · `ENABLE_OBJECT_KNOWLEDGE` · `ENABLE_ONTOLOGY_GOVERNANCE` · `ENABLE_ONTOLOGY_MODELING` · `ENABLE_OPEN_API_DOMAIN_PORT` · `ENABLE_OPS_METRICS` · `ENABLE_SEMANTIC_REGISTRY_NL2SQL` · `ENABLE_SEMANTIC_REGISTRY_RAG` · `ENABLE_SEMANTIC_RELEASE` · `ENABLE_WORKFLOW`（+ `ENABLE_NAV_CENTERS`） |
| 唯一 false | `ENABLE_ONTOLOGY_ACTIONS=false` |
| 其他 | `NL2SQL_NO_SCOPE_ROW_LIMIT=1000`、`EMBEDDING_MODEL=bge-m3:latest` |
| 证据 | `docker inspect qa-backend --format '{{range .Config.Env}}{{println .}}{{end}}'`（已过滤密钥） |

> ⚠️ 开关是**共享栈当前进程**的取值；K 签发时应随冻结候选镜像/部署配置一并冻结（G-K1）。

## 9　身份与授权类缺口（不参与技术签发判定，交下游/授权方，**不得误读为已解决**）

> ⚠️ 本表为 **14:35Z 快照**（`e3255fdb` 时点）；15:17Z 起 5433 已写入 D-01/D-02/D-14（roles 2→7、users→23、grants→60）——**以 §13 重取快照为准**。
> 其中 A-1（B03-ROLE）已建 5 个角色码 + 账号（是否可登录/生效**待验**）；`l3_acl`/`business_rule_set` 仍为 0。

| # | 缺口 | 现状 | 责任方 | 阻断谁 |
|---|---|---|---|---|
| A-1 | **五类业务签核角色在平台无身份**（B03-ROLE） | `roles` 仅 `admin`/`user`；`l3_acl`=0；`business_rule_set`=0 ⇒ 纸面签核无法在平台留痕 | 平台管理员 / 安全负责人 + 业务负责人 | A05/A06 合法评测身份、D05/D08 |
| A-2 | **模型端点无业务获准登记**（D03-MODEL） | 4 active 全未获准；无获准字段/表；`MiniMax-M3` 不在受控白名单 | 环境方 + A 线 | B06（G3 模型计量）、D05/D06/D08 |
| A-3 | **三库已获准 0/3**（B05-ORA / B05-MYSQL） | Oracle 账号持 DBA 角色；MySQL 仅只读但实例非获准夹具 | DBA + 发布负责人 | B06（R19 30 例 `not_executed`） |
| A-4 | **四组性能资源 + 恢复窗口 + 冻结镜像指纹**（B08-QUOTA / RESTORE / KEYS） | 12 端口无监听；无实例配额；恢复窗口未授权；env JSON 未产出 | 环境方 + B05；发布负责人 + 运维 | B07 |
| A-5 | **名册/题库签核**（A04-40/300/500 等） | 40 题 0/40、300 题 unknown、500 题 0/500；300 唯一题 < 500（缺 200） | 五类签核角色 + A04/A5 | A05/A06、B06 |
| A-6 | **编排链路零处受控数据模型授权闸门**（A03 高危） | `recordAuthorization` 仅 chat+研究；`assertAuthorizedForControlledData` 仅 chat+研究+Agent 直跑 | A 线 + 安全负责人 | D08/D06（安全面） |
| A-7 | **CI 基线 `baseline.csv` 陈旧** | integration 口径可复现于 `f2e45d72`（567 文件）vs 当前 575 个；unit 缺 6 文件；`core-suite` 46/51、`core-node` 630/676 分片列不符 ⇒ **第十八次重算待做** | 基线包（批次末，B01 记「B04 锁 K 后」） | 门禁判定（非 K 字段） |
| A-8 | **`verify_nav_baseline.py` exit 1**（DEF-Q4D02-01） | `KeyError: 'SECTIONS'`（#349 改名 `LEGACY_SECTIONS`） | Q4-D10 / NAV-01 | 菜单基线官方工具复现 |
| A-9 | **5433 的 10 个对象 `publishStatus` 全「未知」**（B03-6） | 0235 关系表 0 行 + 指针全空 ⇒ 写路径生产态未触发 | 数据治理（需发布动作授权） | D05/D08 观测 |
| A-10 | 未闭合缺口 #20 / #21 / #23 | #20 C01 卡片契约复核（C01/C02）；#21 同库并发跑测需隔离库（每进程独占 `qa_metadata_test*`）；#23 merge-gate exit 5 的**人工裁决** | 见各条 | D09 / B06 / 主控 |

## 10　范围（K 覆盖 / 不覆盖）

**K 覆盖（= main `e3255fdb` 树）**

- `#403`（`79c0e598`）及其后：W0 13 包证据（A01/B01/B02/B03/B05/B08/B09/C07/C01/D01/D02/D03/D10）+ W1 5 包
  （A02/A03/A04/C02/C03）+ C01/C03 证据提交 + `e3255fdb` 分片夹具修复。
- 相对 `79c0e598` 的非文档改动 **25 个文件**：后端 9（含 `agent_runtime_service.py` 1 处生产改动、
  3 个测试文件、5 个 `scripts/eval/fusion` 脚本）+ 前端 16（C02/C03 页面与测试）；
  **未改** `backend/alembic`、`.github`、`scripts/`、`docker/`（`git diff --name-only 79c0e598..e3255fdb -- ...` 为空）。
- 数据库迁移版本 `0235`；菜单存量口径 51 可见叶；数据 `business_object` 10 / `semantic_release` 9 /
  关系表 0；模型 `llm_config` 4 active；开关如上表。

**K 不覆盖**

- **UI 全站迁移 U1–U4**（C04/C05/C06/D04）及任何**晚于 e3255fdb 的提交**——如整站 UI 改动晚于 K，
  须按 00「K 与推广版不一致时 B04 重锁并复跑」处理，不能宣称旧 K 包含新 UI。
- **W4–W6 正式实测**（B06/B07/D05/A05/D06/A06/D07/D08）的结果与结论。
- 业务签认（D08 汇总）与生产发布授权（不在本批授权内）。
- `baseline.csv` 的第十八次重算（A-7，非 K 字段）。

## 11　复现命令（K 可复核）

```bash
# 1) 代码
git rev-parse HEAD origin/main            # 期望 e3255fdb880e106651b32f470e050e16d93bdef5
git log -1 --format='%H %ci'
# 2) 依赖锁
shasum -a 256 backend/uv.lock frontend/package-lock.json
# 3) 镜像
docker ps --format '{{.Names}}\t{{.Image}}'
docker image inspect qa-system-backend:latest qa-system-frontend:latest --format '{{.Id}} {{.Created}}'
# 4) 迁移
ls backend/alembic/versions | tail -2          # 0235 为 head
docker exec qa-postgres psql -U qa_user -d qa_metadata -Atc "SELECT version_num FROM alembic_version;"
docker exec qa-pg-a1 psql -U qa_user -d qa_metadata_test_q4b04 -Atc "SELECT version_num FROM alembic_version;"
# 5) 菜单（只读）
docker exec qa-postgres psql -U qa_user -d qa_metadata -Atc \
 "SELECT count(*), count(*) FILTER (WHERE path IS NOT NULL AND path<>''),
         count(*) FILTER (WHERE path IS NOT NULL AND path<>'' AND visible),
         count(*) FILTER (WHERE path IS NOT NULL AND path<>'' AND NOT visible) FROM menu_config;"
# 6) 数据 / 模型 / 身份（只读）
docker exec qa-postgres psql -U qa_user -d qa_metadata -Atc \
 "SELECT (SELECT count(*) FROM business_object), (SELECT count(*) FROM semantic_release),
         (SELECT count(*) FROM business_object_release_publication),
         (SELECT count(*) FROM llm_config WHERE is_active),
         (SELECT count(*) FROM roles);"
# 7) 开关
docker inspect qa-backend --format '{{range .Config.Env}}{{println .}}{{end}}' | grep '^ENABLE_'
```

## 12　交接

| 对象 | 交什么 | 注意事项 |
|---|---|---|
| **B06 / B07 / D05** | 本 K 清单（v1）作为候选基线；**在 G-K1/G-K2 补齐并签发前不得对外称「K 已锁定」** | 现场核验按**存量口径**（可见叶 51）；模型/身份/三库/资源缺口见 §9 |
| **D08** | 本清单 + `verification.md` 的三轮 CI 运行表 + 变更影响 | 业务签认由 D08 汇总，本包不代签 |
| **D09** | 菜单存量口径 51/20/14；verify_nav_baseline 缺陷 DEF-Q4D02-01 | 不擅自统一 17 vs 20 口径差 |

## 13　运行中变更（2026-12-31 23:12–23:17 +0800）与重取快照

| 项 | 变更前（`e3255fdb`，14:35Z 快照） | 变更后（main tip `650bd484`，15:39Z 重取） | 证据 |
|---|---|---|---|
| main tip | `e3255fdb` | **`650bd484f8afca266205d790128f7dfb615940a9`**（父 `199bae59`，再父 `e3255fdb`） | `gh api repos/sunql/QA/commits/main`；`git rev-parse origin/main` |
| 新增提交内容 | — | `199bae59` docs（20 条授权/审批决定记录，孙启琳 2026-12-31，`[skip ci]`）；`650bd484` docs（授权落库实施记录，`[skip ci]`） | `gh api repos/sunql/QA/commits/<sha>` |
| 代码树差异 | — | **仅 2 个 docs 文件**（`Harness/changes/2026-12-31-q4-authz-decisions/{decision-authorization-batch,applied-2026-12-31-batch1}.md`）；**无代码/迁移/CI 改动** | `git diff --name-only e3255fdb..origin/main` |
| roles | 2（admin/user） | **7**：admin / user / `procurement_business` / `legal_contract` / `security_permission` / `data_semantics` / `session_product` | 5433 SQL（只读）；`artifacts/k-snapshot-5433-post-650bd484.txt` |
| users / user_roles | 15 / 11 | **23 / 19**（admin 8、user 6，五个业务角色各 1） | 同上 |
| `data_permission_grant` | 54（D01 记） | **60**（+6） | 同上 |
| `l3_acl` / `business_rule_set` | 0 / 0 | **0 / 0**（未变） | 同上 |
| 业务对象 / 发布 / 菜单 / 模型 | 10 / 9 / 123 关系表0 / 125 / 4 active | **10 / 9 / 0 / 125 / 4 active（未变）** | 同上 |

**对 K / 三轮记录的影响（必须如实计入）**：

1. **三轮 CI 的 SHA**：run `52962902434` 的 headSha 始终是 `e3255fdb`（attempt 1/2/3 均同一 run）；新提交 `[skip ci]`，**未起新 run、未取消 attempt**。
2. **候选代码**：`650bd484` 的代码树 = `e3255fdb`（仅 +2 docs 文件）⇒ **三轮 CI 对代码面仍有效**；
   但 **K 的 main SHA 字段若按 main tip 记为 `650bd484`**，则与三轮 run 的 `e3255fdb` 不同字形 ⇒
   须由发布负责人/主控决定：以 `e3255fdb`（run head，代码树相同）作为 K 候选 SHA 并在签发记录写明
   「`650bd484` 仅 docs 差异」，或**重锁 K 为重锁 SHA 并重跑同 SHA 三轮**。
3. **身份/数据快照**：5433 已在 15:17Z 被写入（D-01/D-02/D-14）⇒ §6/§9 的旧快照**已过时**；
   签发 K 前必须用本节重取快照（`artifacts/k-snapshot-5433-post-650bd484.txt`）。
   `l3_acl`=0、`business_rule_set`=0 仍为空 ⇒ 密级授权/业务规则审批缺口**未因本次落库而消失**；
   五类业务签核角色**已有角色码与账号**（B03-ROLE 部分缓解，但是否可登录/权限是否生效本包未验，**待验**）。
4. **`199bae59` 决定记录**：20 条决定（含 B03-ROLE、D03-MODEL、B08 配额/恢复窗口、A04-300/500 等）已签署；
   本包只**记录其存在**，不据此宣称任一缺口已闭合——落库范围仅 D-01/D-02/D-14（见 `650bd484` 记录）。
5. **未重跑三轮**：因为代码树相同且 run head 未变，本包按「同一 SHA 三次 attempt」口径继续；
   如主控判定 K 必须重锁到 `650bd484`，按任务书 §5 重锁并重跑正式矩阵（本包不代签）。

---

## 14　冻结候选镜像记录（2027-01-01 · 主控构建）

| 项 | 后端 | 前端 |
|---|---|---|
| tag | `qa-system-backend:k-e3255fdb` | `qa-system-frontend:k-e3255fdb` |
| image id / digest | `sha256:55ef8d764868efd8f3c5e0c2fcc228ff0cc50f0b4d7fb8a5339f0f68f14b5c10` | `sha256:a8080daa39e42a5d88d6d724c31a2f4a34408ba60c4db85bfc2014ec07b08e91` |
| 构建输入 | `.worktrees/k-e3255fdb`（`git worktree add --detach e3255fdb`，工作区 0 改动） | 同左 + `--build-arg VITE_API_BASE_URL=http://localhost:5173/api/v1` |
| 构建命令 | `docker build -f docker/Dockerfile.backend -t qa-system-backend:k-e3255fdb .` | `docker build -f docker/Dockerfile.frontend --build-arg VITE_API_BASE_URL=http://localhost:5173/api/v1 -t qa-system-frontend:k-e3255fdb .` |

### 内容自证（镜像 ≠ 只信 build 成功）

| 检查 | 结果 |
|---|---|
| 镜像内 alembic 最高迁移 | **`0235_business_object_release_publication.py`** ✓ |
| 镜像内 `agent_runtime_service.py` 的 `_addFailedRoundUsage`（A03 修复） | **2 处** ✓ |
| 镜像内 `test_ontology_api.py` 的 `ensureMilvusTestDatabase`（`e3255fdb` 夹具修） | **1 处** ✓ |
| 镜像内 `uv.lock` sha256 | `800dac33d90c5428…` ✓（= §3 依赖锁指纹） |
| 前端 bundle 文件名 | `index-C_jQloqv.js` / `index-UX2Rcaq0.css`（与旧镜像 `index-CutQ7njP.js` 不同 ⇒ 含新前端代码）✓ |
| 前端 bundle API 基址 | `http://localhost:5173/api/v1` ✓（与现役一致） |
| 前端 bundle 含 C03 文案 | `已发布应用`、`暂无授权菜单` ✓ |

### 备注

- 共享栈（5173/8000）**仍在跑旧镜像**（后端 `9e55e022a071` / 前端 `da2a4f9626e0`）—— 本次**只冻结镜像，未切换部署**（是否把共享栈切到 K 候选是另一步，需发布负责人授权）。
- 镜像名带 `k-e3255fdb` 尾缀；**未改** `qa-system-backend:latest` / `qa-backend:offline` / `qa-system-frontend:latest` 这几个现役引用名。
- K 的**签发**仍属发布负责人（孙启琳）—— 本记录只补齐 G-K1/G-K2 证据，**不代签**。

---

## 15　K 签发记录（2027-01-01）

| 项 | 值 |
|---|---|
| 签发人 | **孙启琳**（发布负责人） |
| 签发日期 | **2027-01-01** |
| 结论 | **K 已签发（锁定候选 K）** |
| **候选代码 SHA** | **`e3255fdb`** —— = 三轮 CI（run `52962902434`）的 headSha、= 冻结镜像的构建输入、= §1 候选 SHA |
| 冻结候选镜像 | 后端 `qa-system-backend:k-e3255fdb` = `sha256:55ef8d764868…`；前端 `qa-system-frontend:k-e3255fdb` = `sha256:a8080daa39e4…`（见 §14） |
| 依赖锁指纹 | `uv.lock` `800dac33…`；`package-lock.json` `3b46d309…`（见 §3 / §14 绑定） |
| 三轮 CI | 轮 1 success 9/9 · **轮 2 failure 8/9**（`LockNotAvailableError` 锁超时，**非产品回归**；已于 `e56c921e` 处置：加诊断 + CI 锁等待 30s）· 轮 3 success 9/9。**签发时知悉并接受该轮失败** |
| 有效期 | 自 2027-01-01 起，至 **K 被重锁 / 替换**为止（无固定到期日） |
| 依据 | 本清单 §1–§14；三轮 CI run `52962902434`；`e56c921e` 锁超时处置（`Harness/changes/2027-01-01-q4-pg-lock-timeout-fix/summary.md`） |

### 签发说明

1. **K 的代码面以 `e3255fdb` 为准**（冻结镜像与三轮 CI 均基于它）。
   `e3255fdb` 之后 main 上的非文档改动**只有测试基建 2 个文件**
   （`.github/workflows/ci.yml` 的 `QA_TEST_PG_RESET_LOCK_TIMEOUT_MS: 30000` +
   `backend/app/tests/_pg_reset.py` 的锁超时诊断）——
   排除 `Harness/` 与这 2 个文件后 `git diff --name-only e3255fdb 23f15597` **为空 ⇒ 产品代码零改动**。
   ⇒ 本次**不重锁 K**；若日后要把这 2 个测试基建改动纳入 K，须按任务书 §5 重锁并重跑三轮。
2. **K 签发 ≠ 各「授权实测」已通过**。§9 的授权类缺口**未因签发而消失**：
   三库获准 0/3（B05-ORA/MYSQL 维持待验）· 四组性能实例与恢复窗口未分配 · 模型端点获准未登记 ·
   `l3_acl`=0 / `business_rule_set`=0 · 500 题缺 200 等 —— 仍阻断 B06 / B07 / D05 的正式实测。
3. 共享栈**仍跑旧镜像**（`9e55e022a071` / `da2a4f9626e0`）——本次只签发/冻结镜像，**未切换部署**。
4. K 签发后**不得**在 K 冻结期内改动候选代码面；如需改动须重锁（§5 回退）。

| 角色 | 姓名 | 结论 | 日期 |
|---|---|---|---|
| **发布负责人** | **孙启琳** | **K 已签发** | **2027-01-01** |
