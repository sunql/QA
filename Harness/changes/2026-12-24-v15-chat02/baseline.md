# CHAT-02 · 基线与差异表（T01）

- **包**：CHAT-02（V1.5.1 · A 线 · AI 与问答 · 第 3 批）
- **分支 / 工作区**：`feat/v15-chat02` / `.worktrees/v153-a`
- **基线 HEAD**：`origin/main` = `05bd638d`（feat(v15-app01)）
- **迁移 head**：**0229**（本包**零迁移**；0230 / 0231 已被并行包占用）
- **日期**：2026-12-24

## 1. 起始环境（实测口径）

| 项 | 值 |
|---|---|
| 后端 venv | `backend/.venv/bin/python`（主仓 venv，工作区代码优先） |
| 测试库 | `postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v153a` |
| Neo4j | `bolt://localhost:7688` |
| Milvus | `http://127.0.0.1:19531`，`MILVUS_TEST_DB_NAME=qa_v153a` |
| pytest 串行 | `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly …` |
| 前端 | `npm ci` → `npx tsc -b` → `npm run build` → `npm test`（vitest） |

## 2. 已有基础（复用，不重写）

| 来源 | 复用的东西 | 本包怎么用 |
|---|---|---|
| **INT-01（#288）** | `unified_semantic_query.runUnifiedQuery` + `object_instance_service.listInstances`（`workbench_drilldown` 入口已接线） | 下钻**唯一**取数路径；本包**不写 SQL、不复制统计口径** |
| **CHAT-01（#298）** | 回答卡片 / 证据联动 / `executionId` / 反馈入口 | 下钻请求携带 `executionId`；前端在回答卡片里挂下钻面板 |
| **ONT-04（V1.4）** | 受控实例查询（组织键 / 状态键 / 单位分组 / 净收货 / 冲销） | 行级口径全部由统一服务承担 |
| **M4 / A8** | `report_instance` 表 + ReportsPage | **零迁移**存储收藏 / 分析件（模板码 `CHAT_` 前缀，与 M4 台账隔离） |
| **P0-07 T05** | `sensitive_access_gate`（权威权限复核） | 交付点复核思路沿用（对象资产授权 + 行级授权在统一服务内） |
| **INT-07（#284）** | 交付时鉴权 / 撤权语义 | 生成 / 下载 / 复制 / 分享 / 历史回看**每处重新判权** |

## 3. T01 差异表（逐行登记）

| 能力 | 入口 / 调用链 | 权限 | 开关 | 结论 |
|---|---|---|---|---|
| 指标 ⇒ 明细行 | 既有 `GET /api/v1/object-knowledge/workbench/{code}/instances` | 对象资产授权 + 行级授权 | `ENABLE_OBJECT_KNOWLEDGE` + `UNIFIED_SEMANTIC_QUERY_ENTRIES` | **复用**（工作台口径）⇒ **补**面向问答的绑定与筛选回显 |
| 回答卡片 → 明细下钻 | 无 | — | — | **需修改**（新增 `/api/v1/chat-analysis/*`） |
| 收藏（问题 + 筛选） | 无（M4 报告台账不是收藏面） | — | — | **需修改**（复用 `report_instance` 存储） |
| 分析件（Excel / 报告） | 既有 `evaluation_report_export_service`（评估报告口径，字段不同） | 评估报告 ACL | — | **需修改**（口径不同：受控明细 + 口径/版本/来源/缺口） |
| 导出 / 下载重判权 | `POST /sessions/{id}/export.pdf` 会话级复核 | 会话归属 + 数据源复核 | — | **不复用**（分析件是**查询定义**而非会话导出）⇒ 自行实现**逐点重验** |
| 分享 | `evaluation_report_share_service`（**匿名 token**） | token only | — | **不复用**（匿名分享与「接收人按自己权限重取」冲突）⇒ 分享改为「带身份重判权」 |
| 复制 / 历史回看 | 无 | — | — | **需修改** |
| 撤权后旧链接 | 无 | — | — | **需修改**（本包核心验收） |

## 4. 真值（总控 §9.1）

**采购**（工厂当地日期 2026-12-14，单位件）：A 共 **2 行 60 件**；追问甲 **1 行 30 件**；
授权 A+B **3 行 140 件**；同日 D1 再收 30 ⇒ A 只剩 D6 的 **30 件**；
缺日期行单列；已关闭行排除。

**生产**（演练假设）：同期间同工厂同单位两行计划 100 / 50，完成 80 / 30 ⇒
**110/150 = 73.33%**（合计完成 ÷ 合计计划，**不是**行比例平均）；零总计划显示无数据；
跨期记录排除。⚠️ 该口径为**演练假设**，正式采用前由生产负责人核定超产 / 零计划 /
返工 / 单位 / 时区规则。**本包未在生产侧实现该口径**（生产计划行未接入统一服务，
见 `summary.md` 的阻塞登记）。

## 5. 起始测试（相邻能力回归）

- `backend/app/tests/integration/test_v14_a03_citation_export_and_revoke.py`
- `backend/app/tests/integration/test_v14_d07_layers.py`

（与本包无直接耦合：它们验证的是**会话导出**与**分层装配**；本包新增独立文件
`test_v15_chat_02_analysis.py` 覆盖本包 9 个场景组。）
