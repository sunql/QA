# V1.5.1 C 线 ONT-09（模板预检部分）· 基线（baseline）

- **日期**：2026-12-22
- **worktree**：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v15-c`
- **分支**：`feat/v15-ont09`
- **基线 commit**：`c3acbdc1`（= 开工时 `origin/main`：`docs(v15): 入库 V1.5 开发计划与 18 份增量任务书`）
- **迁移基线**：开工时 `alembic head` = **0225**（唯一 head）。
  本包**不新增迁移**、**不占 0226/0227**（0226 留给未合入的 PR #285／INT-02 草稿隔离）。
- **并行前置（未依赖）**：PR #285（INT-02 草稿隔离，含迁移 0226 + 草稿单一写入口契约）**尚未合入 main** ⇒
  本分支不 import/不依赖其代码，仅按 main 既有本体 API 做**只读预检**；「批量确认只生成草稿」的写入链路
  登记为待 INT-02 合入后的联调项（`blocker = INT-02`）。
- **约束**：不修改其他线契约（A 问答/评测、B 查询/指标/规则、D 身份/授权/审计）、不改 `baseline.csv`、
  不触碰生产、不代签 G1–G5；未知数字写 `unknown`；测试未跑/跳过单列。

## 1. 输入文件

| 文件 | 用途 |
|---|---|
| `docs/1220/QA_Harness_V1.5.1/00_总控与派单顺序.md` | §1 C 线首批指令（可提前做 ONT-09 模板预检）；§2 表 C ONT-09 行（「已有解析和映射 ⇒ 补模板版本、导入预检、冲突与幂等回读」） |
| `docs/1220/QA_Harness_V1.5.1/C_知识与本体/ONT-09_行业模板与批量导入导出.md` | ONT-09 任务书（T01–T08、C01–C09、验收矩阵、交付/回退） |
| `docs/1220/QA_Development_Plan_V1.5.1.md` | §6 ONT-09 范围与验收 |

## 2. 基线代码事实（recon）

| 既有能力 | 位置 | 结论 |
|---|---|---|
| 本体 CRUD（类/属性/指标/join/语义关系） | `backend/app/api/v1/ontology.py`、`backend/app/services/ontology_service.py` | 写路径已存在；读路径登录可见 |
| 关系清单 CSV 模板 + 解析 | `GET /ontology/batch/template`、`POST /ontology/batch/parse-csv`、`OntologyBatchService` | 仅 joins/relations（无类/属性；无版本；无差异预览） |
| 本体 JSON 导入脚本 | `backend/scripts/import_ontology.py`、`export_ontology.py` | 脚本型（非 API）、无行列错误、无预览、无版本字段；写库直接走 Service |
| 本地导入预览（schema 内省） | `local_import_service.py`、`import_conflict_resolver.py`、`POST /datasources/{id}/import-preview` | 按数据源 schema 提议类/属性/join，非行业模板文件；冲突模型可参考 |
| 既有字段映射 | `source_table` / `source_column` / `ref_class_id`、`ontology_join(s)` | 模板映射沿用列名约定与 `makeJoinKey` 幂等键 |
| 权限 | `requireAdmin`（写门禁）、`AclService`（owner 部门 ACL）、`CurrentUser`（stub/JWT） | 预检只读登录即可；`apply` 需 admin；导出按 owner 收窄 |
| 脱敏工具 | `app/infrastructure/security/redaction.py::redactSecrets` | 复用：URL userinfo、query 凭据、裸 `sk-` 密钥 |
| 测试基础设施 | `app/tests/_pg_support.py`、`integration/conftest.py`、`/tmp/qa_pytest_lock.py` | 真实 PG + 完整 API 链路；串行锁必须用 |

**基线缺口（本包要补）**：
1. 无**版本化行业模板**（采购 / 供应商 / 物料）与稳定编码/父子/属性类型/约束/映射/责任归属；
2. 无 **JSON/Excel 导入预检**（新增/修改/冲突/无变化统计 + 行列错误 + 依赖原因），且无「缺行不删」策略；
3. 无 **按稳定编码幂等回读**（重复导入新增为 0）与「断开导出→重建→再导出」等价验证；
4. 无**导出脱敏 + 权限收窄**（排除密钥、墓碑、他部门资源）；
5. 批量确认（草稿写入）依赖 INT-02 单一草稿入口，当前只能登记。

## 3. 隔离环境

- **PostgreSQL**：`TEST_DATABASE_URL=postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v151c`
  （独立可销毁测试库；**禁止 5433 开发库**；Alembic `upgrade head` 至 0225 由测试夹具执行）
- **Neo4j**：`TEST_NEO4J_URI=bolt://localhost:7688`（**禁止 7687 生产实例**）
- **Milvus**：`MILVUS_TEST_DB_NAME=qa_v151c`；`MILVUS_URI=http://127.0.0.1:19531`（本环境**端口未监听**，死端口；本包不依赖真实 Milvus）
- **串行执行**：所有 pytest 经 `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly ...`
- **真实数据库**：真实 PostgreSQL + 完整 API 链路 + 真实数据库对象（无 sqlite 内存库；断言经 ORM/SQL 落库行）
- **生产**：未部署、未连生产、未写生产任何行；生产侧模板/批量导入现状 = **unknown**

## 4. 文件清单（新增 / 修改）

**新增生产代码**
- `backend/app/schemas/ontology_template.py` — 模板/预检/导出 DTO（camelCase 契约）
- `backend/app/services/ontology_template_common.py` — 公共常量/定位类型/问题项构造（无 IO）
- `backend/app/services/ontology_template_rules.py` — 字段级校验（类型/长度/约束）
- `backend/app/services/ontology_template_json.py` — JSON 解析（路径定位）
- `backend/app/services/ontology_template_validation.py` — 语义校验（版本/去重/引用/循环继承/拓扑序）
- `backend/app/services/ontology_template_catalog.py` — 内置采购/供应商/物料模板（`ont-template/v1`）
- `backend/app/services/ontology_template_excel.py` — xlsx 读写（Meta/Classes/Properties/Joins/Relations）
- `backend/app/services/ontology_template_service.py` — 预检差异对比、缺行不删策略
- `backend/app/services/ontology_template_export.py` — 导出（脱敏 + 权限收窄）
- `backend/app/api/v1/ontology_templates.py` — 6 条路由（templates list/get、export、preview、preview-xlsx、apply）

**修改**
- `backend/app/main.py`、`backend/app/tests/_testapp.py` — 注册 `ontology_templates.router`（同 ontology 依赖链）

**新增测试**
- `backend/app/tests/unit/test_v15_ont_09_templates.py`（unit 哈希分片，**无需重算基线**）
- `backend/app/tests/integration/test_v15_ont_09_template_preview.py`（⚠️ **新增 integration 文件 ⇒ 需重算 CI 基线**）

**归档**
- `Harness/changes/2026-12-22-v15-ont09/`（本六件套 + 模板/字段说明/错误样本/恢复记录）

## 5. 不触碰面

- 无数据库迁移（不占 0226/0227）。
- 不改 `baseline.csv`、不改 CI 分片配置、不调 CI 门槛。
- 不修改既有本体写 API / 既有 batch 关系引擎 / 既有本地导入契约。
- 不引用 PR #285（INT-02）代码；未创建/未发布任何草稿。
- 前端改动：**无**（本包为后端模板/预检/导出能力；前端接入待后续联调，未伪称已完成）。
