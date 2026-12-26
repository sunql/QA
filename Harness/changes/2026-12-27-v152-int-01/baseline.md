# B1 · INT-01 统一查询与关联有效时点 · Baseline（V1.5.2 第 1 批）

- **日期**：2026-12-27
- **任务书**：`docs/1220/QA_Harness_V1.5.2_18/B_数据与语义/B1_INT-01_统一查询与关联有效时点.md`
- **基线 commit**：`31f910ee`（`origin/main`）
- **分支 / worktree**：`feat/v152-b1` @ `.worktrees/v152-b1`
- **代码提交**：`8fcb18b1`（`feat(int01): 统一查询业务时点 validityAt 下传检索与关联有效期过滤`）
- **同主题旧归档（复用证据）**：`Harness/changes/2026-12-22-v15-int01/`（`bf152f67` / PR #288）
- **迁移**：**无新增 / 无修改**；head 仍 `0232`（`alembic heads` 实测）
- **工作区起始状态**：干净（`31f910ee`），无未跟踪待办。

## 1. 起始环境

| 项 | 值 |
|---|---|
| 隔离测试库 | `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_b1`（专用空库；未触碰 5433 `qa_metadata`） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688` |
| Python | `backend/.venv/bin/python`（真实 PostgreSQL + 完整 API 链路） |
| 固定业务时点 | 采购固定工厂当地日期 `2026-12-14`，单位「件」；关联有效期判定时刻 `FIXED_NOW=2026-12-14T12:00:00Z`；业务时区 `Asia/Shanghai` |
| 开关（默认） | `UNIFIED_SEMANTIC_QUERY_ENTRIES=""`；`KNOWLEDGE_RELATION_VALIDITY_ENTRIES=""`（本包新增，默认空）；`ENABLE_OBJECT_KNOWLEDGE=false`；`ENABLE_SEMANTIC_QUERY=false`；`CHAT_DOC_CONTEXT*` / `*_UNIFIED` / `V14_A02_RETRIEVAL_PORT_*` 默认关 |
| 角色/输入 | 夹具 `userA`（组织 A）/ `userAB`（A+B）/ `admin`；无授权身份（C07）；D1–D7 + PO06 真值 |

## 2. 采购真值（沿用总控 §3.3）

D1 逾期 30；D2 今日到期不逾期；D3 已结清；D4 缺日期异常单列；D5 B 组织同号逾期 80（A 不可见）；D6 冲销后逾期 30；D7 已关闭排除。
A 共 2 行 60 件；A+甲 1 行 30 件；授权 A+B 3 行 140 件；D1 再收 30 后 A 只剩 D6 30 件；等量跨行调整总量不变但行集切换。

## 3. 任务书 T01 差异表（起始审计：已满足 / 缺能力 / 缺证据 / 阻塞）

| 项 | 起始状态（`31f910ee` 源码核对） | 处置 | 责任人 |
|---|---|---|---|
| C01 缺组织/状态键 → 不可用不给零值 | **已满足**（#288 `test_c01_*`；`unified_semantic_query` 绑定能力判定） | 复测引用 | B1 |
| C02 D1–D7 真值、异常行、关闭行 | **已满足**（#288 `test_c02_*`） | 复测引用 | B1 |
| C03 A甲 30 / A+B 140、行键与单位一致 | **已满足（工作台两入口）**；chat/app/rest 入口未接统一语义查询 | 联调（范围限制） | B1 + A1/D2 |
| C04 D1 补收 30 + 跨行等量调整 | **已满足（统一路径）**；旧路径无行级戳（已知差异） | 补时点/缓存隔离断言 | B1 |
| C05 切版草稿不参与 / 钉住拒绝 / ACTIVE 可追溯 | **已满足（隔离夹具）**；真实 C1 切版联调未做 | 引用 + 待 C1 联调 | B1 + C1 |
| C06 混合单位不合计 / 异常单列 / 错误不吞没 | 单位/异常/422 已满足；Oracle/MySQL 未运行 | 引用 + 三库待 B3 | B1 + B3 |
| C07 权限不足 / 依赖不可用 | **已满足**（403 / UNAVAILABLE） | 复测引用 | B1 + D1 身份 |
| C08 逐入口关闭 / 旧路径回退 | 工作台两入口回退已满足；**关联检索侧无 `validityAt` 下传/回退开关** | **缺能力（本包补）** | B1 |
| C09 等量反向调整重查下钻 | **已满足（统一路径，行级 dataStamp）**；**时点未进统一缓存键** | **缺能力（本包补）** | B1 |
| Δ/T02/T03 业务时点经检索传关联判定，过滤 `related_entities` 与 `entityKeys`，缓存按发布号/时点/组织/数据戳隔离 | **缺能力**：`resolveEffectiveRelations` 有 `validityAt` 参数但**所有生产调用方均未传**（`document_search` 未传）；`object_knowledge_service` 用墙钟 `_now()`；检索链路无 `validityAt` 字段；统一查询缓存无 `validityAt` / 解析后 `releaseId` | **缺能力（本包补）** | B1 |
| 对象知识面板业务时点 | 无 `validityAt` 入参，无法按请求时点回放 | 缺能力（本包补） | B1 |
| T04 完整 manifest 下解释计划四列对照 | **缺证据 / 阻塞**：隔离夹具仅有最小 `semantic_release` 行，无完整 C4 manifest | 待验（不代签） | B1 + C1 |
| 生产 THBI 组织/状态键、ACTIVE 发布号 | **未知**（`unknown`，未连生产） | 待验 | 业务/DBA |

## 4. 复用清单（不改写已有功能）

| 复用项 | 路径 |
|---|---|
| 关联有效期判定唯一口径 | `backend/app/services/knowledge/relation_validity.py`（左闭右开 `VALIDITY_END_IS_INCLUSIVE=False`、`Asia/Shanghai` 签署时区） |
| 生效关联查询（含 `validityAt`） | `backend/app/services/knowledge/relation_access.py::resolveEffectiveRelations` |
| 统一语义查询服务 / 行为级数据戳 | `backend/app/services/unified_semantic_query.py`（#288） |
| ONT-04 受控 SQL | `backend/app/services/object_instance_query.py`（不改） |
| 采购口径工具 | `procurement_query_utils.py`、`pending_delivery_query.py`（不改） |
| 检索入口适配 / 端口 | `knowledge/entry_adapter.py`、`retrieval_port_binding.py`、`retrieval_execution_port.py`（仅加性透传） |
| 测试夹具 | `integration/_v14_ont04_support.py`（D1–D7 + PO06，`FIXED_TODAY=2026-12-14`、`FIXED_NOW=2026-12-14T12:00:00Z`） |
