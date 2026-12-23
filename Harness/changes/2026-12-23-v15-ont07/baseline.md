# V1.5 ONT-07 · 本体可视化建模与多视图 —— baseline

- **包**：ONT-07（V1.5.1 · C 线 · 知识与本体）
- **日期**：2026-12-23
- **基线 HEAD**：`8d4cd0bd`（= 派单时的 `origin/main`；任务书写的 `58b3d15c` **已过期**）
- **分支 / 工作区**：`feat/v15-ont07` / `.worktrees/v152-c`
- **迁移**：**零迁移**（本包不新增表 / 列 ⇒ **不占 0229**；0229 留空给后续包）
- **任务书**：`docs/1220/QA_Harness_V1.5_18/C_知识与本体/ONT-07_本体可视化建模与多视图.md`
- **计划**：`docs/1220/QA_Development_Plan_V1.5.1.md`
- **状态**：**已实现 + 已本地提交**；**未 push / 未开 PR / 未合并 / 未部署**；
  **未放行生产**；**未代签 G1～G5**。

## 环境（严格隔离）

| 项 | 值 |
|---|---|
| PG 测试库 | `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152c`（**专用空库**；**禁止 5433**） |
| Neo4j | `bolt://localhost:7688`（**绝不可**连 7687） |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v152c`；`MILVUS_URI=http://127.0.0.1:19531`（本包用例**不需要**真实 Milvus；首跑时该库**不存在** ⇒ 2 条既有用例红 ⇒ 建库后复跑全绿，见 `verification.md §5`） |
| pytest 互斥 | `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest ...`（同机多条线串行） |
| 前端 | `cd frontend && npm ci`；`npx tsc -b` + `npm run build` + `npx vitest run` |
| 业务源 | **未连接**（采购只读，未触达生产 / 业务库） |
| 部署 | **未部署、未放行流量、未 push / 未开 PR / 未合并** |

## 与上游的关系（**不重复实现**）

| 上游 / 既有资产 | 复用内容 | 本包判定 |
|---|---|---|
| **INT-02 草稿层**（`Harness/changes/2026-12-22-v15-int02/`，迁移 0226） | `draft_change_service.openDraft`（**单一写入口**）+ `effectiveDigest`（`base_digest` 口径） | **复用，不新造写路径**。画布编辑**只落 INT-02 草稿** ⇒ 生效版在发布前**不变**；`ENABLE_KNOWLEDGE_DRAFT` 关闭时写面返回 409 `ONT07_DRAFT_DISABLED`（**产品默认关**，本包**未改默认值**） |
| **ONT-09 模板校验器** | `ontology_template_validation.finalizeTemplate` + `ontology_template_rules`（继承环 / 缺引用 / 重复编码） | **复用**。画布编辑**转成模板形状**后交给它判定 ⇒ 两个入口**同一套问题码**（`CYCLIC_INHERITANCE` / `MISSING_REFERENCE` / `DUPLICATE_CODE`） |
| **本体卡片视图**（V1.2 `ontology_class_grouping_service`） | `listVisibleClasses`（**本体类读开放**）、`buildCards`（缺项判定）、`groupByType` / `groupByOwner`（分组键） | **复用**。画布与卡片视图的「待维护」口径、分组键**同一处算出**（不复制逻辑） |
| **P0-01 目录范围** | `business_object_scope.resolveObjectDirectoryScope` | **复用**。业务对象节点按目录范围收窄 ⇒ 受限对象**连节点带绑定边一起消失** |
| **#286 本体写面收 admin** | `ontology joins / relations / restore / batch` 已 admin-only | **对齐**。画布**写**入口（`POST /canvas/drafts`）同档 admin；**只读画布对所有登录用户开放** |
| **统一对象标识** | `ontology_object_key`（后端）+ `frontend/src/utils/ontologyObjectKey.ts`（前端） | **本包新建**（两侧**逐条对齐** ⇒ 前后端同一把键） |
| **CI 基线**（第 9 次重算 `8d4cd0bd`） | `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv` | **不改**。本包新增 **1 个** `integration/test_*.py` ⇒ **需重算基线**（交 B 线 INT-08 统一核对） |

## 复用判断（逐条任务书条目）

| 任务书条目 | 现状（取证） | 判定 |
|---|---|---|
| **T02** 统一对象标识 / 搜索 / 分组 | 卡片视图有分组，列表 / 树 / 画布**没有统一对象键**（各视图各用各的 id / 名称） | **缺口** ⇒ 本包建 `ontology_object_key`（前后端各一份）+ 四视图统一 |
| **T03** 同一对象源实现树 / 列表 / 卡片 / 画布跳转 | 只有卡片视图一个对象源 | **缺口** ⇒ 本包建画布读模型（四视图同一对象源） |
| **T04** 拖放 / 连线 / 方向 / 基数写入草稿 | **无画布**；INT-02 草稿只覆盖「类 / 属性」两种类型 | **部分满足** ⇒ 本包接**类层级改父类**进草稿；**语义关系连线暂不可落草稿**（INT-02 契约未覆盖关系 ⇒ 409 `ONT07_EDIT_NOT_DRAFTABLE`，**需主控裁决**） |
| **T05** 自动布局 / 局部展开 / 撤销重做 | 无 | **缺口** ⇒ 本包实现**确定性自动布局**（网格，可复现）；**局部展开 / 撤销重做 / 布局偏好存储未实现**（见 `summary.md §5`） |
| **T06** 映射 / 知识 / 影响面板 + 并发修订 | 节点详情面板**不存在** | **缺口** ⇒ 本包建节点详情（属性 / 物理映射 / 关联知识）+ 影响预览（受影响边集合）+ 过期修订判定（`base_digest`） |
| **T07** 跨模块联验 | — | **部分满足**（见 `verification.md §2`）；**只读身份直调保存已验（403）**；**大图首屏 / 内存实测见 §4** |
| **T08** 恢复和交付 | — | **满足**（关闭画布编辑 = 关草稿层 ⇒ 写面 409，列表 / 只读画布仍在 ⇒ 回退步骤见 `rollback.md`） |

## 本包的**边界**（不越线）

- **不改** A 线（问答 / 应用）与 B 线（查询 / 指标 / 规则）契约；
- **不改** D 线（认证 / 授权 / 审计）契约；
- **不改**生产；不代签 G1～G5；不把模拟结果计入正式验收；
- **不改** `baseline.csv`；**零迁移**；
- **不改**本体生效表的写路径（画布只落草稿）；
- 本包**登记不改**的既有缺口：`ontology_class_grouping_service` 的分组服务在
  本包之前**存在 frozen dataclass 原地赋值崩溃**（见 `verification.md §3`）
  ⇒ 属**共享服务真实缺陷**，本包**定点修复**（不可变替换）并登记，不改其契约。
