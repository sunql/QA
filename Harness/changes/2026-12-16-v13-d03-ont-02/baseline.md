# D03 · ONT-02 —— 起跑基线

2026-12-16 ｜ 包号 **D03 · ONT-02** ｜ 任务书 `docs/1211/1214/QA_Harness_Special_Batch3_V1.3/D_本体与模型权限/D03_ONT-02_类详情与工作台回归_Harness_V1.3.md`

## 1. 版本与环境

| 项 | 值 |
|---|---|
| 基线 SHA | `12699c55`（origin/main） |
| 分支 / 工作区 | `feat/v13-d03-ont-02` / `.worktrees/v13-d03`（本包**全部改动只在此工作区**） |
| 前端依赖 | `npm ci --frozen`（`package-lock.json`），Node 本机 |
| 后端依赖 | `uv sync --frozen --extra dev`（`backend/`） |
| 测试库（PG） | `qa_metadata_test_v13d03`（`localhost:5433`）—— **专用、可销毁**；`TEST_DATABASE_URL` 与 `DATABASE_URL` 同指 |
| Milvus 逻辑库 | `qa_v13d03`（`MILVUS_TEST_DB_NAME`）—— **未 drop `default` 库的任何集合** |
| Neo4j | `bolt://localhost:7688`（**未碰 7687 生产实例**） |
| Oracle 业务源 | **只读**，本包未连 |
| 生产 | **未部署**、未切流量、未外发业务内容、未代签验收 |

> ⚠️ 本机同一时间只允许一条线跑 pytest（同一测试库 TRUNCATE 互锁）。本包的 pytest 批次
> 全部**串行**执行；与其它线的并行期已避开（见 `verification.md` 的时间线）。

## 2. 起跑时主干**已有**的能力（直接复用，不重做）

| 能力 | 落地提交 | 位置 | 本包处置 |
|---|---|---|---|
| 本体类**卡片视图**（双维度分组 + 待维护判定 + 去维护入口） | `f46761a1` | `frontend/src/components/ontology/ClassCardGrid.tsx`、`ClassTab.tsx` | **复用**，只做回归 |
| 迁移 0216（`responsible_department` / `responsible_user`，可空、零回填） | `f46761a1` | `backend/alembic/versions/0216_ontology_class_responsibility.py` | **复用** |
| 分组服务（授权裁剪 → 读开放、名称解析、缺项判定） | `f46761a1` → `3271b723` | `backend/app/services/ontology_class_grouping_service.py` | **复用**（未改后端生产代码） |
| **类详情抽屉 + 深链 `?classId=`** | `3271b723`（PR #219，已合并 main） | `frontend/src/components/ontology/ClassDetailDrawer.tsx`、`OntologyPage.tsx` | **复用**，**未复制实现**；本包只补行为断言与修缺陷 |
| 分组端点 | `f46761a1` | `GET /api/v1/ontology/classes/grouping`（**必须声明在 `/classes/{id}` 之前**） | **复用** |
| 写侧 admin 门禁 + owner ACL | 既有 | `backend/app/api/v1/ontology.py`（`requireAdmin`）+ `AclService.assertCanModify` | **复用**（本包只取证，不改口径） |
| 既有契约「非 admin 仍可读类与属性」 | 既有 | `backend/app/tests/integration/test_ontology_class_property_write_gate.py` | **复用**（本包新增用例与之对齐） |
| 对象工作台（范围 / 冲突保留 / 旧五页签） | 批次 2（`98ca5b66` / `42731bb1`） | `backend/app/tests/integration/test_ont_02_acceptance.py`、`frontend/src/pages/object-workbench/` | **复用**（D03.04 复测） |
| D01 授权夹具（`scope-proof.json` 等） | PR #223（**在审，未合并**） | `.worktrees/v13-d01/Harness/changes/2026-12-16-v13-d01-p0-01/` | **只读消费**（目录稳定键 + 三组期望）⇒ 登记在 `read-policy.md` §3；**未移植代码** |

## 3. 起跑时**缺**的（= 本包的缺口）

| 编号 | 缺口 | 影响 |
|---|---|---|
| G1 | **没有**任何用例锁住「读开放 vs 归属控写」的四条读路径 + 责任字段/归属列的不变量 | D03.01/D03.04 无可执行证据 |
| G2 | 抽屉的**失败态**未处理：非 403 错误（404 非法链接 / 断网 / 5xx）⇒ **永久 loading**，无提示 | D03.02「非法链接」不成立 |
| G3 | URL 上的 `classId` 消失（浏览器返回 / 同页去参）⇒ 抽屉**不关** ⇒ 陈旧 `classId` | D03.04「浏览器返回」不成立；V13-02 不成立 |
| G4 | 换类后 `detailCard` **不重置** ⇒ 新类可能显示**上一个类**的部门/责任人显示名 | 数据串味 |
| G5 | 卡片视图下点「刷新」**不重拉分组** ⇒ 卡片停在旧快照 | D03.02「刷新」不成立 |
| G6 | 深链直达（无卡片上下文）时抽屉显示**编码**而非名称（`/organizations`、`/users` 是 admin-only ⇒ 前端无法解析） | 详情与卡片呈现不一致 |
| G7 | i18n 文案与实际口径**不符**：`detail.denied` 写「仅 owner 部门成员或 admin 可查看」，而 #219 起读侧已开放 | 误导用户 |
| G8 | 「补录前后脱敏截图」**无证据**（共享 e2e 链不 mock 登录态 ⇒ 既有 e2e 在本机全红） | 交付物缺失 |
| G9 | 卡片**键盘**可达性、属性**主外键**标记、`classId` 深链的**关闭**语义，均无用例 | D03.02 无证据 |

## 4. 起跑时**已知且不在本包范围**的既有红（**不重复劳动**）

| 编号 | 现象 | 归属 | 本包处置 |
|---|---|---|---|
| E1 | `test_ontology_api.py::testSyncMissingEmbeddings` 红（断言「去重数 == 缺失类数」在**属性向量也写入**时不成立） | 既有（`Harness/changes/2026-12-16-ont02-class-card-view/summary.md` U3 已登记） | **不修**（是独立缺陷，需单独批次）；本包**单列**并做同环境复现对照 |
| E2 | `test_ontology_reconcile_sync.py::TestEmbeddingSyncCoversProperties::test_syncs_missing_class_and_property_vectors` 单独跑绿、批量跑红 | 既有（顺序/状态相关） | **不修**；本包用「去掉本包新文件的同命令」做对照，证明与本包无关 |
| E3 | `test_alembic_0088.py::test_0091_creates_wiki_ontology_link_tables` 在本隔离库红 | **环境所致**：该用例把库名写死 `qa_metadata_test`，与本包隔离库名 `qa_metadata_test_v13d03` 不符 ⇒ 自带闸门 `_assertTestDb` 抛错 | **不修**（闸门是对的）；见 `verification.md` 的复跑命令 |
| E4 | 共享 e2e 链（`frontend/e2e/support/mockApi.ts`）**不 mock 登录态** ⇒ 既有 e2e 用例全部跳登录页而红 | 既有 | **不改共享 mock**（避免越界到别的线）；本包另起**自包含** spec 取证 |
