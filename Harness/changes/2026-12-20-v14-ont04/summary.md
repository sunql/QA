# 变更：v14-ont04 对象实例与指标知识融合（ONT-04）

- **日期**：2026-12-20
- **作者**：Claude（ONT-04 执行）
- **Phase**：V1.4 第五批 · ONT-04（对象实例与指标知识融合）
- **状态**：in-review（可交接 ✅ / 可验收 ⚠️ 部分 / 可启用 ❌ 默认关闭且绑定前提未满足）
- **关联变更**：
  - [ONT-03 本体治理与发布影响](../2026-12-17-v14-ont03/summary.md)（公共页签注册）
  - [P1-05 本体数据知识融合](../2026-12-17-v14-p105/summary.md)（关联生效/授权查询）
  - [A03 结论↔证据绑定 / 定位符](../2026-12-17-v14-a03/summary.md)（证据信封 / locator）
  - [D03 生效绑定口径](../2026-12-17-v14-d03/summary.md)
- **迁移版本**：**无**（本包不新增/修改表结构；理由见 `design.md` §3）
- **任务书**：`docs/1211/1214/QA_Batch5_Harness_V1.4/ONT-04_对象实例与指标知识融合_Harness_V1.4.md`
- **基线**：`e8a82983`（任务书写的 `9b375b1f` 已过期 ⇒ 按实际 HEAD）

---

## 1. 需求

**交付目标**：在对象详情中按权限查看实例和指标，并从事实、制度引用回到准确的订单行、
PDF 区域或 Excel 单元格。

**验收标准（用户视角、可测量）**

1. D1/D5 跨组织同号订单分开查询；绑定无法区分同号行时**拒绝歧义**（非猜/非前端去重）；
2. A 组织逾期 2 行 60 件、供应商甲 1 行 30 件、授权 A+B 3 行 140 件；异常行
   `OPEN_QTY≥1e6` 单列 `EXCLUDED_ROWS`；翻页无重行、合计独立于当前页；
3. PDF / Excel 旧引用按**来源版本**定位（页框/页签/范围/图片锚点），换版不跳新版；
4. 访问旧引用后撤权 ⇒ 原件/预览/证据定位/缓存均不可读；撤销制度后原文/缩略图/摘录不可读；
5. 对象目录可见 ≠ 可读实例（无权 403 无总数/金额）；数据撤权但制度仍可读时文档不成为旁路；
6. 候选不参与正式判断；过期/冲突/缺依据/服务失败不混同；检索失败仍保留可核实事实；
7. 关闭新面板 ⇒ 旧工作台与采购只读入口可用、零外部副作用。

## 2. 设计评审

| 候选 | 决定 | 理由 |
|---|---|---|
| 改既有 `pending_delivery_query` 强制组织/状态 | ❌ | 会改变既有工具语义/测试与生产绑定；本包新增受控构形层（复用共享常量/片段） |
| 绑定缺组织/状态键时回落全库或前端去重 | ❌ | 会串单/误算；改为服务端拒绝 `UNAVAILABLE` 并登记给上游 |
| 新建独立证据库/关联表 | ❌ | 复用 A03 证据信封/locator 与 P1-05 relation_access（不建第二份权威表） |
| 消费 C4 结果 | ⚠️ 阻塞 | P1-04 C4 未交付；先冻结契约与 legacy 只读实现，响应如实标 `c4.available=false`/`semanticVersion=null` |
| 新入口独立开关默认关 | ✅ | `ENABLE_OBJECT_KNOWLEDGE=false`；关 ⇒ 整组 404，工作台回落（C12） |

## 3. 数据模型变更

- **无迁移 / 无新表 / 无新列**（`alembic head` 不变）。
- `procurement_query_utils.SqlDialect` 新增 `postgresql` 分支（Oracle/MySQL 输出不变）；
- `receiptAggregate` 新增加性参数 `groupColumns`（默认空 ⇒ 既有输出逐字节一致）。
- 真实阻塞登记：`document_entity_relation` 缺 `valid_from/valid_to`（归 D02/D03）；
  THBI 生产绑定缺组织键/状态键属性（归 P1-04 / 采购查询服务）。

## 4. 接口契约变更

新增（开关 `ENABLE_OBJECT_KNOWLEDGE=true` 时挂载；只读）：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/object-knowledge/workbench/{code}/instances` | 实例列表（筛选/稳定分页/行键/恢复位置/汇总/异常行单列；状态 READY/EMPTY/NO_BINDING/UNAVAILABLE；无权 403 无总数） |
| GET | `/api/v1/object-knowledge/workbench/{code}/metrics/{metricCode}` | 指标解释（C4 未交付如实标注；legacy 汇总普通未交/逾期/缺日期/异常行；逾期下钻） |
| GET | `/api/v1/object-knowledge/workbench/{code}/knowledge` | 正式依据 / 候选 / 仍可核实事实；依据状态五态 + UNAVAILABLE 降级 |
| GET | `/api/v1/object-knowledge/workbench/{code}/evidence/{evidenceId}` | 按版本定位（脱敏 locator；每次重验密级/AI 上下文/版本归属/会话归属） |

前端：`ObjectKnowledgePanel` 注册到 ONT-03 `EXTRA_WORKBENCH_SECTIONS`（不工作台页面本体）；
`ProcurementPendingDeliveryPage` 支持 `?supplierKeys=` 入口参数。

## 5. 实现要点

| 文件 | 职责 |
|---|---|
| `backend/app/services/object_instance_query.py`（新） | 受控 SQL 构形：组织键强校验、关闭行排除、净收货/下限 0、异常阈值单列、PG/Oracle 方言 |
| `backend/app/services/object_instance_service.py`（新） | 能力位/权限门、绑定解析、执行守卫调用、状态机、身份/权限版本缓存 key |
| `backend/app/services/object_metric_service.py`（新） | 指标解释 + C4 未交付契约标记 + 逾期下钻路径 |
| `backend/app/services/object_knowledge_service.py`（新） | 正式依据/候选/依据状态/降级事实（复用 P1-05 与 A03 文档版本） |
| `backend/app/services/object_evidence_service.py`（新） | 证据定位脱敏白名单 + 多次重验 + 会话归属 |
| `backend/app/api/v1/object_knowledge.py`（新） | 4 个只读端点，`Cache-Control: no-store` |
| `backend/app/schemas/object_knowledge.py`（新） | camelCase DTO 契约 |
| `backend/app/config.py` / `main.py` / `tests/_testapp.py` | 独立开关 + 双挂载（main 与 _testapp） |
| `backend/app/services/procurement_query_utils.py` | `SqlDialect` postgresql；`receiptAggregate(groupColumns)`（加性） |
| `frontend/src/pages/object-workbench/ObjectKnowledgePanel.tsx`（新） | 渐进加载面板（实例→指标→依据→证据） |
| `frontend/src/pages/object-workbench/useObjectKnowledge.ts`（新） | 请求序号（迟到不覆写）+ 身份变化清空 + 404/403 语义 |
| `frontend/src/api/objectKnowledge.ts`、`types/objectKnowledge.ts`（新） | API/DTO 映射 |
| `frontend/src/pages/object-workbench/objectWorkbenchSections.tsx` | 追加页签注册（探测失败不显示） |
| `frontend/src/i18n/{zh-CN,en-US}.ts` | 双语同键集文案 |
| `frontend/src/pages/ProcurementPendingDeliveryPage.tsx` | 支持 `?supplierKeys=` 入口参数 |

## 6. 测试

- **新增单测** `backend/app/tests/unit/test_v14_ont04_query_contract.py`：16 例。
- **新增集成（真实 PG + 完整 API 链路 + 真实 PG THBI 替身）**：
  - `backend/app/tests/integration/test_v14_ont04_instances.py`：9 例（C01/C02/C05/C08/C09/T02/T04）
  - `backend/app/tests/integration/test_v14_ont04_knowledge_evidence.py`：9 例（C03/C04/C06/C07/C10/C11/C12/T05）
  - 共用夹具 `backend/app/tests/integration/_v14_ont04_support.py`（D1–D7 + 异常行 + 绑定 + 资产行谓词）
- **前端**：`frontend/src/tests/ont04Knowledge.test.tsx`（16 例）、`frontend/e2e/ont_04.spec.ts`（1 例，脱敏截图）。
- **最终回归**：起始回归 + 新增 = **86 passed**（退出码 0）；受影响旧套件 **181 + 21 + 7 + 59 + 15 passed**；
  前端 **54 passed** + build 成功 + e2e 1 passed。详见 `verification.md`。
- **窗口化失败/修复**：`test_feature_flags_two_state` 因新开关未登记先红 → 登记后 15 passed。

## 7. 安全审查（security-reviewer 口径自查）

| 级别 | 项 | 处置 |
|---|---|---|
| CRITICAL/HIGH | 无 | — |
| MEDIUM | 新端点可能扩大实例/证据暴露面 | 全部复用执行层守卫（行/列/脱敏/只读）；对象头表资产授权 fail-closed；403 不返回总数/金额；证据不返回 `originalPointer`/原文摘录/存储地址；`ai_context_enabled=false` 拒绝；会话证据先归属+数据权限复核 |
| MEDIUM | 缓存跨用户/缩权复用 | key 绑定身份/范围/权限版本/语义/知识版本/绑定签名/日期/分页；版本读不到不缓存；前端身份变化清空 |
| LOW | 证据定位符可能含地址字段 | 白名单 `sanitizeEvidenceLocator`（只保留定位字段/锚点；丢弃未知与地址类键） |
| — | SQL 注入 / 多语句 | 仅参数化 ORM 读取；业务查询通过既有只读适配器 + SQL Guard；构形标识符来自解析后绑定列；值用 `escapeLiteral` |
| — | 外部副作用 | 全端点 GET 只读；C12 断言 `procurement_chase_draft` 0→0；不发消息/不写 ERP/不建任务 |

## 8. 部署验证

- **未部署生产**；未 push/合并；未触碰共享库。
- API 冒烟（隔离 PG + 真实 HTTP 链路）与 e2e mock 冒烟见 `verification.md`；
  迁移：无（`alembic current` 不变）。
- 真实数据验证：`deliverables/source-query-reconciliation.md`（D1–D7 人工对账 vs API 实测全部 MATCH）；
  生产数字/生产恢复时间 **unknown**（不写 0）。

## 9. 关联

- 任务书：`docs/1211/1214/QA_Batch5_Harness_V1.4/ONT-04_对象实例与指标知识融合_Harness_V1.4.md`
- 归档：`Harness/changes/2026-12-20-v14-ont04/`（baseline / design / tasks / verification / rollback / summary + deliverables/）
- Rules：`Harness/rules/测试规范.md`（真实 PG + 禁 sqlite + 新增 integration 需重算基线）
- 前序变更：`2026-12-17-v14-ont03`、`2026-12-17-v14-p105`、`2026-12-17-v14-a03`、`2026-12-17-v14-d03`
- 下游：ONT-05（脱敏实例句柄/授权重查协议）、ONT-06（问题-数据-条款-证据演示链）

---

## 附：交接结论

| 结论 | 判定 | 理由 |
|---|---|---|
| **能否交接** | **是** | 六件套 + 专项交付齐备；接口契约/状态枚举/授权重查协议/命令/退出码/证据路径可复算；真实阻塞写明复跑条件 |
| **能否验收** | **部分（否）** | C01–C12 隔离实测均有节点绑定并通过；**T07 联验未执行**（C4 未交付 / G1、G2 未签署 / ONT-03 合练未做 / A05-Chat 对照未做）；生产 Oracle 与真实业务文档语料未验 |
| **是否可启用** | **否（默认关闭）** | 开关默认关；启用前需 P1-04 交付 C4、生产 THBI 绑定补齐组织键/状态键（否则新面板 `UNAVAILABLE`）、完成 G1/G2 签署与联验；回退只需关开关（无迁移/无数据变更） |

**已复用**：对象头表资产授权、执行层行/列/脱敏守卫、权限版本缓存、P1-05 生效/授权关联、
A03 证据信封/locator/版本归属、P0-08 会话归属、ONT-03 页签注册、采购只读底座。
**仅补测**：验收矩阵 C01–C12 与前端状态/竞态/双语文案。
**实际修改**：新增受控实例/指标/知识/证据查询层与 4 个只读端点、独立开关与页签注册、
前端渐进面板与身份隔离；`SqlDialect` 增 PG 分支、收货聚合加性组织分组；采购页支持 supplier 入参。
**真实阻塞（登记，未实现）**：
1. **P1-04 C4 未交付** ⇒ T04 语义版本/粒度/受控条件无法消费；T07 不可执行；
2. **生产 THBI 绑定缺组织键/状态键**（及可能的冲销标志形态）⇒ 需 P1-04/采购查询服务补绑定；
3. **P1-05 关系有效期 schema 缺口**（`valid_from/valid_to`）⇒ 归 D02/D03；
4. **G1/G2 未签署 / ONT-03 合练 / 真实 Oracle 与真实语料** ⇒ 生产级验收待上游/环境；
5. claim-map 执行级视图未在工作台面板展开（复用同一证据行/信封；证据以 ID 定位）。
**后续负责包**：C4/绑定缺口 → P1-04 + 采购查询服务；有效期 schema → D02/D03；
联验/签署 → G1/G2 签署人 + ONT-03 + ONT-05/ONT-06；CI 基线重算 → B03（本包 +2 integration 文件）。
