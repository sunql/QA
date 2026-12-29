# D01 · 隔离环境与真实验收授权准备 · baseline

- **单号**：D01 ·《QA Harness 下一批收口 V1.0》D 线 · W0
- **日期**：2026-12-29（UTC 记录）
- **worktree**：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/d01`
- **分支**：`feat/d01-env-auth`（未 rebase / 未 merge / 未 checkout main）
- **实际 HEAD**：`d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`（`fix(v13-batch2): NAV 视觉收口批次 2 整改包 … (#380)`）
- **origin/main**：`d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`（HEAD == origin/main）
- **起始工作区**：干净工作区上存在上一位中断者留下的未跟踪目录
  `Harness/changes/2026-12-29-v10-d01/`（tools 4 个、deliverables 4 个、evidence 1 个）——
  **本包在其基础上继续完成，未重写**，新增 tools 3 个、deliverables 与六件套若干。
- **代码差异**：**无业务代码差异；无迁移；无 CI/权限/阈值改动**；无 frontend/i18n 改动。
- **远端操作**：仅按要求提交并推送分支 `feat/d01-env-auth`；**未开 PR、未合并、未生产发布**。
- **严格禁止项**：未写 `5433 qa_metadata`（仅只读 SELECT 验证 head）；未写生产；未触碰
  `5180/18000/ui06`、`dev12`、`dev1820`；未修改主检出目录；未改 R17/R18/R19/R20 原证据。

## 1. 输入与规则

| 类别 | 路径 |
|---|---|
| 任务书 | `docs/1227/QA_Harness_下一批收口_V1.0/D线/D01_隔离环境与真实验收授权准备.md` |
| 总控 | `docs/1227/QA_Harness_下一批收口_V1.0/00_总控与派单顺序.md` |
| 核查/交接/总表 | `01_最新代码核查与复用清单.md`、`02_依赖与接口交接.md`、`03_验收与证据总表.md` |
| 复用基线 | `Harness/changes/2026-12-27-v152-r17/`、`...-r13/approved-rules.json`、`...-r18/`、`...-r19/`、`...-r20/` |
| 规则 | `CLAUDE.md`、`Harness/rules/变更记录强制规范.md` |

## 2. 候选与环境快照（实测，不含密钥）

| 项 | 实测值 | 结论 |
|---|---|---|
| 候选源码 | HEAD `d3d6731a`；分支 `feat/d01-env-auth`；`origin/main` 同 SHA | 本包基线 |
| 迁移 head | 隔离库 `5434/qa_metadata_test_d01` = `0234`（186 表）；共享库 `5433/qa_metadata` 只读观察 = `0234` | 一致；未写 5433 |
| 共享栈镜像（只读观察，**未用于 D01**） | `qa-system-backend`（tag `nav-1229`）digest `sha256:8b979e5f…`，创建 `2026-12-29T10:49:09Z`；`qa-system-frontend`（tag `nav-1229`）digest `sha256:c98f0bb1…`，创建 `2026-12-29T14:01:03Z`；worker 同 backend digest | 记录镜像指针；D01 不操作共享栈 |
| D01 隔离后端 | `http://127.0.0.1:18001`（worktree 源码 uvicorn，非容器）；`/api/v1/health` HTTP 200 | PASS |
| D01 隔离前端（浏览器入口） | `http://localhost:5181`（vite dev，`NAV_UI_BACKEND_URL=http://127.0.0.1:18001`，`/api` 代理通） | PASS |
| 隔离元数据库 | PG `localhost:5434 / qa_metadata_test_d01`（alembic `0234`，186 表） | PASS |
| 隔离 Milvus | `http://localhost:19530` 逻辑库 `qa_d01`（本包新建，原环境不存在）；集合空 | PASS |
| 隔离 Neo4j | `bolt://localhost:7688`（`qa-neo4j-test`，非共享 7687） | PASS |
| 隔离 MySQL demo | `127.0.0.1:3306 / wms_demo`，`qa_readonly` 仅 `GRANT SELECT ON wms_demo.*`；写探针 INSERT/UPDATE/DELETE/CREATE 均被拒 1142 | PASS |
| MinIO | `localhost:9000` bucket `qa-knowledge-sources`（只读探针：存在、594 对象；未写入） | PASS |
| 业务库连接性（平台既有凭据） | THBI Oracle `192.168.205.70:1521/X3V71ORA` 版本 19.29.0.0.0；SRM-TH-01 MySQL `10.10.101.55:3306/srm_company_taihong` 版本 8.0.34 | 连接性 PASS；**非** R19 获准隔离实例/最小权限账号 |
| 开关 | `APP_ENV=development`、`AUTH_MODE=real`、`AUTH_STUB_ENABLED=0`、`ENABLE_NAV_CENTERS=true`、`WIKI_VECTOR_SYNC_ENABLED=false` | 隔离配置已记录 |
| 菜单（实测） | 管理员可见 70 个菜单码（58 item + 9 section + 3 其它） | 菜单开关生效；详见 inventory |
| 模型配置 | 隔离库 `llm_config` **0 行**；`embedding_provider` 3 行（仅 1 行 active：Ollama bge-m3 `localhost:11434/v1`，dim 1024） | 真实 LLM 凭据 **BLOCKED** |
| 主机资源 | 18 逻辑核 / 64 GiB / 数据盘 926 GiB（余 250 GiB）；Node v26.7.0、Python 3.12.16 | 单实例可用；R20 四组实例未分配 |
| 隔离测试身份 | 6 个（admin_a/admin_b/buyer_proc/legal_proc/user_plain/reviewer_b），身份开通 6/6 PASS；角色/撤权/回滚 14/14 PASS | PASS（仅隔离环境） |

## 3. 已实现、只做回归不重开发

- `#369/#370/#371/#372/#373/#374/#380` 已合并实现；`business_object_publish.py` + `0234` 迁移已实现。
- R12–R20 既有 Harness（含 R17 待签/争议/锚点、R13 approved-rules 空表、R18 54 行预置台账、
  R19 三库记录、R20 四组框架）只读引用/挂接，不重建、不覆盖。
- D01 不实施生产写入、不扩大权限、不隐式发布、不自动合并。

## 4. 上一位中断者已产出（保留并沿用）

- `tools/`: `env_probe.py`、`provision_datasource.py`、`provision_identities.py`、`verify_identity_matrix.py`
- `deliverables/`: `datasource-matrix.json`、`identity-matrix.json`、`role-matrix.csv`、`role-verification.json`
- `evidence/`: `env-probe.json`（接手时含 2 项 ERROR）

## 5. 本包续做清单

1. 修复并重跑环境探针（`asyncio` import；创建隔离 Milvus 库 `qa_d01`；本机代理绕过）→ 8/8 PASS。
2. 启动隔离前端 5181（worktree 软链 `node_modules`，沿用仓库既有约定）→ 浏览器入口 PASS。
3. 新增 `capture_inventory.py` 采集环境清单（SHA/镜像/连接/迁移/模型/开关/入口/资源）。
4. 新增 `build_approval_checklist.py` 生成 A-00～A-15 审批清单与统计（不代签）。
5. 新增 `build_evidence_index.py` 生成 evidence-index 约定索引 + R18 54 行 hooks 覆盖表。
6. 补齐六件套（baseline/design/tasks/verification/rollback/summary）、runbook、blockers。
7. 提交并推送分支 `feat/d01-env-auth`（不开 PR、不合并）。
