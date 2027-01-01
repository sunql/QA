# Q4-C01 · baseline ｜ 样板集成补验与 0235 回归

> **性质**：仅补验收证据（任务书「仅补证据」）。**不改产品代码、不改迁移、不改 i18n、不改 CI 面、不代签、不发布、不合并、不推 main、不开 PR。**
> 唯一需求来源：`docs/1230/QA_Harness_第四批开发工作包_V1.3/C线/C01_样板集成补验与0235回归.md`
> 上游：B02（`Harness/changes/2026-12-31-q4-b02-0235-verify/`）｜ 下游：C04、D02、B04

## 1. 执行基线

| 项 | 值 | 取证 |
|---|---|---|
| 分支 | `feat/q4-c01-sample-integration-0235` | `git rev-parse --abbrev-ref HEAD` |
| 基点 HEAD（= main） | **`430080a773c2ac21b1ff8854958c957dfb823460`**（W1 三包已合入） | `git log -1` |
| 工作区 | 仅本包产物未跟踪；产品代码零改动 | `git status --short` |
| 采集日期 | 2026-12-31 | — |
| 旧候选（#403 / UI-V15 证据） | `b8979ad2`（`UI-V15.md` 判定表 68 行） | `docs/nav/evidence/UI-V15.md` |
| 候选关系 | `b8979ad2` → `430080a7`：**8 个提交**（`79c0e598` #403 0235 + UI-V15-B；W0 证据；`7d521874` A01；`430080a7` W1 三包含 C02） | `git log b8979ad2..430080a7 --oneline`；`git merge-base --is-ancestor b8979ad2 430080a7` = 0 |
| G1 签认 | **已签认**（2026-12-30，`UI-V15-G1-签认单.md` §6）⇒ 样板版本锁定；UI-V14 开启；分组 274px 暂时保持；DEV-17 不修（保留中文） | — |
| B02 交付 | `Harness/changes/2026-12-31-q4-b02-0235-verify/`（0235⇄0234 往返可逆；读侧 1 条 UNION ALL；三作用域交叠；未知不回落；5433 指针全空） | B02 summary |
| 共享栈（**只读未写**） | 5433 `qa_metadata`（alembic 0235 / 193 表 / bo 10 / sr 9 / 关系表 0 / 指针 0）/ 8000 / 5173（**旧构建，未用**） | `evidence/00-env-snapshot.json` → `shared5433ReadOnly` |
| 本包隔离栈 | 前端 5191（vite dev，最新源码）/ 后端 **8041**（uvicorn）/ 库 **5434 `qa_metadata_test_q4c01`** / Neo4j 7688 | `logs/*`、`tools/q4c01_run_stack.sh` |
| 端口选择 | 独占 8041/5191（避开共享 8000/5173、并行包 8017/8018/5179/8019/18000） | `lsof` |

### 1.1 候选差异（`b8979ad2` → `430080a7`）——影响旧图有效性

| 领域 | 提交 / 文件 | 对旧 25 张图的影响 |
|---|---|---|
| 发布链 0235 | `79c0e598`：新增 `backend/alembic/versions/0235_business_object_release_publication.py`；改 `backend/app/services/business_object_publish.py`（关系表 + 单指针 `UNION ALL`；域优先派生） | 旧图基于 **0234 单指针** ⇒ **不能证明 0235 多作用域发布链**；发布/状态/回滚场景必须按 0235 重拍（本包已做） |
| 前端 C02 | `430080a7`（7 个 `frontend/src` 文件）：`theme/navSampleScope.ts` 批次化（启用 `v31-business-objects` + **新增 `v32-object-workbench`**）；`BusinessObjectFormModal.tsx` 双列/取消保护；`object-workbench/ObjectWorkbenchIntro.tsx` / `ObjectWorkbenchPage.tsx` 分区与 admin 闸门；`BusinessObjectPage.tsx` 取消重置 + 详情带 `perspective` | `/object-workbench` 样式**真实变更**（旧 `readonly_workbench` 图不代表新候选）；表单弹窗不在旧 22 场景内 |
| 其它 | A01/A02/A03（评测/计量/联合校验）不涉及 V31 前端；W0 证据包不改产品 | 旧图可作历史基线，不得当 0235 新证据 |

## 2. 环境与数据基线

### 2.1 隔离栈（为什么不用共享栈）

- 任务书要求「测试用你的专用库」；共享 5433 为 dev/prod 同库（**只读**），且 5173 前端 bundle 是 2026-12-29 旧构建（未含 C02 改动）⇒ 不能拿 5173 冒充最新候选。
- 本包在 **5434 `qa_metadata_test_q4c01`**（本包专用库）上起同一份 **最新候选 `430080a7`** 前后端（5191/8041），**不启动/不重建任何容器**。
- 专用库来源：`qa_metadata_test_q4c07`（= 5433 存量的 0235 测试克隆：alembic 0235、193 表、menu_config 125、visible=false 22、bo 10、sr 9）经 `pg_dump → psql` 重建；之后本包写入种子与发布数据。
- `tools/q4c01_run_stack.sh` 内置 `assert_test_dsn()`（DSN 必须含 `qa_metadata_test_`，否则拒绝启动）。

### 2.2 开关（采集期间）

`ENABLE_NAV_CENTERS=true`、`ENABLE_SEMANTIC_RELEASE=true`、`ENABLE_AI_APPLICATIONS=true`、`ENABLE_AI_APP_DESIGNER=true`、`ENABLE_AGENT_ORCHESTRATION=true`、`ENABLE_WORKFLOW=true`、`AUTH_MODE=real`、`RATE_LIMIT_ENABLED=false`、`WIKI_VECTOR_SYNC_ENABLED=false`、`KNOWLEDGE_VECTOR_SYNC_ENABLED=false`、`DOCS_EMBEDDING_ENABLED=false`。

### 2.3 合成身份（口令仅环境变量 `Q4C01_PASSWORD`，不落盘/不进证据）

| 身份 | 角色 | 授权 |
|---|---|---|
| `q4c01_admin` | admin | 超管旁路（7 中心 / 51 可见入口） |
| `q4c01_user` | user | 直授 12 码（含业务+技术视角叶；含 1 个隐藏叶 `item.kpiGovernance`）+ 全数据源全表资产授权（8 行） |
| `q4c01_noauth` | user | 无有效授权；另直授 1 个存量隐藏叶 `item.dataQualityReport`（验证授权隐藏） |

### 2.4 B02 承接对象与发布种子

`tools/q4c01_setup.py` 建 `B02OBJ01`（PROCUREMENT + 附域 QUALITY）/ `B02OBJ02`（PROCUREMENT）/ `B02OBJ03`（QUALITY），
头表类 `B02HeaderA/B/C`（源表映射到 schema_cache 可解析表；责任元数据：A 部门+责任人、B 空、C 仅部门）。
`tools/q4c01_publish.py setup-scopes` 在隔离库**真实触发**发布：全局 v1 → PROCUREMENT v1 → QUALITY v1 → 全局 v2（三作用域交叠）；
之后 T3 依次回滚 / 逐域归档 / 恢复（详见 `verification.md` §3）。

## 3. 旧图基线（#403 / b8979ad2）

- 旧图：`docs/nav/ui/shots/v13-after/` 中 `*_after_b8979ad2.png` / `*_full.png` 共 **25 张**（22 场景；含 1024/390/883 三张 `_full`）。
- 判定表：`docs/nav/evidence/UI-V15.md` §5 共 **68 行**（67 PASS + DEV-17 用户决定不修）。
- 映射与差异：`evidence/10-old-shots-mapping.csv`（22 行：旧场景 → 旧图 → 新候选是否重拍 → 新证据 → 需重拍项）。
- **旧图零改写**；新图落 `docs/nav/ui/shots/q4-c01-0235/`（32 张）+ `docs/nav/ui/run-q4-c01-0235.json`。

## 4. 已知边界（不算本包缺陷）

| # | 事实 | 定性 |
|---|---|---|
| B1 | 5433 上 10 对象 `publishStatus` 全「未知」（关系表 0 + 指针全空） | B03-6 既有数据治理缺口；**本包只在隔离库触发写路径，未写 5433** |
| B2 | 5433/5173 共享栈前端为旧构建 | 本包用隔离栈（5191 最新源码）取证 |
| B3 | `docs/nav/tools/verify_nav_baseline.py` 在 HEAD 仍 exit 1（DEF-Q4D02-01） | 主责 NAV-01 / 批次末基线包；本包**未改**该工具 |
| B4 | 后端启动告警「采购本体绑定 seed 失败」（DWD_PURCHASE_ORDER_DTL 缺状态列） | 既有缺口（C07 已登记）；本包记录不改 |
| B5 | 专用库从 `qa_metadata_test_q4c07` 克隆 ⇒ 继承 C07 合成身份 | 隔离测试库内，已用 `q4c01_*` 身份取证；不影响 5433 |
