# P1-05 · 专项交付物（脱敏演示数据）

> 生成命令（**只读**、幂等；不改任何数据）：
> ```bash
> cd backend
> DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14p105" \
> TEST_NEO4J_URI="bolt://localhost:7688" \
> .venv/bin/python -m scripts.p105_relation_report \
>   --out-dir ../Harness/changes/2026-12-17-v14-p105/deliverables \
>   --entity-type ONTOLOGY_PROPERTY \
>   --entity-key "PURCHASE_ORDER_LINE.PROMISED_DELIVERY_DATE" \
>   --changed-field PROMISED_DELIVERY_DATE \
>   --baseline demo-base-v1 --candidate demo-cand-v2
> ```

⚠️ **数据来源**：**隔离测试库** `qa_metadata_test_v14p105`（5434）里的**脱敏演示数据**
（供应商名「演示供应商（脱敏）」、文档名「采购订单管理制度（旧版）」等）。
**不是**生产数据、**不是**业务真实内容；本包**未**触达生产库、**未**外发任何业务内容。

| 文件 | 内容 | 关键读法 |
|---|---|---|
| `relation-map.csv` | 关系盘点（逐行） | `source=REVIEWED` ⇒ 来源**可证**（走过复核）；`source=UNATTRIBUTED` ⇒ 来源**不可证**（人工 ∪ 自动，**不可再分**）⇒ **不得**当作已批准。`keyForm=AMBIGUOUS` ⇒ 同号多归属（ERP + SRM 两行同 `enterprise_code`）⇒ 裸键不可分辨 |
| `C3-contract.json` | C3 影响分析契约 + 本次结果 | `completeness=PARTIAL` ⇒ 命中的「催交清单」依赖是**登记夹具**（非 schema 推导）⇒ **不得**签成生产影响完整；`recheckToken` 供 ONT-03 激活前重验 |
| `impact-paths.csv` | 逐条影响路径 | `steps` 是路径上的节点（`>` 分隔）；`edgeSource=REGISTERED` ⇒ 登记依赖；`visibility=VISIBLE` 才可见（被裁剪项**不进**本表 ⇒ 名称与数量都不泄漏） |
| `graph-replay.csv` | 权威库 ↔ 图投影对账明细 | `state=MATCHED` 一致；`MISSING_IN_GRAPH` 缺边；`ORPHAN_IN_GRAPH` 孤儿边（PG 已撤销）；`GRAPH_NODE_MISSING` 供应商端点节点未入图（属主数据补齐范围，不是漂移） |
| `authorized-relations.csv` | 授权关联查询结果（对象权限 ∩ 文档权限） | 该文件是**当前调用方口径**下的可见集 ⇒ 受限用户看不到隐藏名称与数量 |

**本次演示数据的对账结论**：生效关联 2 条（均 `UNATTRIBUTED` ⇒ 无审核痕迹）、
候选 1 条 `PENDING`（⇒ 该三元组的人工维护写入会被 409 挡住）、
异常 1 条 `AMBIGUOUS_ENTITY_KEY`、图侧 1 条 `GRAPH_NODE_MISSING`、
C3 可见路径 6 条（覆盖指标 / KPI / 文档 / 催交清单 / 应用五类下游）。
