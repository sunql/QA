# P1-05 · 本体数据知识融合｜第五批 Harness 增量任务书 V1.4

QA-System · 2026-12-19 · 知识与语义后端牵头 · 待执行

**交付目标**　统一业务对象、属性、指标、实例与文档的有效关联。让工作台和问答读到相同的授权关系，同时为语义发布提供可复核的依赖路径。

## 1. 直接交给 Codex 的指令

在 sunql/QA 中独立执行 P1-05。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、测试规范及同主题变更。核对实际 HEAD 与 [本次基线 9b375b1f](https://github.com/sunql/QA/commit/9b375b1f8084818996299b09e1622c22a997cd3b)，保留用户改动。先建任务对照表，再按 T01～08 完成可执行部分。已有等价实现及有效证据直接复用，证据不足先复验，覆盖不足仅补测试。只有已复现的功能缺口才最小修改。逐项留存失败、修复、回归与恢复结果。

**开工顺序**　三包可以并行做源码核对、旧行为录制、契约、隔离测试及开关后的最小实现。正式联调采用已核验的 G1/G2 候选及第四批 P1-04 的实际交付，另核对 G3 相关回归证据。若候选与开发分支不同，先对齐差异，重跑受影响场景。未取得签署时继续独立项，标明真实阻塞。不得替代 G1/G2 签署或将模拟结果计入 G3。采购只做脱敏只读演示，禁止实际催交、发送、ERP 写回、生产变更、擅自推送及合并。

## 2. 代码定位与边界

document_relation_targets 已有业务对象、类、指标和属性的目标查找，DocumentService 已有关系 CRUD。KnowledgeFacade 和 document_search 已消费实体过滤。复用现有关系评审页、发现 proposal、清理和图服务。先查清两条审核路径是否都约束运行态，不能单凭关系记录存在认定已批准。

- [backend/app/services/document_service.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/document_service.py)
- [backend/app/services/document_relation_targets.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/document_relation_targets.py)
- [backend/app/services/knowledge/document_search.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/knowledge/document_search.py)
- [backend/app/services/knowledge/facade.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/knowledge/facade.py)
- [backend/app/services/object_workbench_service.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/object_workbench_service.py)
- [backend/app/api/v1/documents.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/api/v1/documents.py)
- [backend/app/api/v1/ontology_discovery.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/api/v1/ontology_discovery.py)
- [frontend/src/pages/DocumentRelationReviewPage.tsx](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/frontend/src/pages/DocumentRelationReviewPage.tsx)

```bash
git status --short --branch
git rev-parse HEAD
git grep -nE 'DocumentEntityRelation|searchRelationTargets|listRelations|GraphRelationService|filterDocumentHits|claim_evidence|document_relation' -- backend/app backend/scripts frontend/src Harness/changes | head -100
git ls-files backend/app/tests frontend/src | grep -Ei 'DocumentEntityRelation|searchRelationTargets|listRelations|GraphRelationService|filterDocumentHits|claim_evidence|document_relation|p105'
```

**前置与分工**　接 P1-04 的实际语义版本、计划依赖和实例键，P1-03 的执行与证据标识，P1-02 的检索授权，B01 的知识版本，C02 的清理与复核。D03 的一跳展示范围不等同于完整下游影响。旧关系盘点、影子查询与 C3 契约测试可先行。

**最小契约**　优先映射现有 DTO。对象以 code，类、属性和指标用原稳定标识，实例键含来源、组织、业务主键及行号。文档标识、版本、片段与原文位置分层引用。关联保留类型、方向、证据来源、审核、有效时间、撤销原因和修订。PG 是审核与版本权威，Neo4j 是投影，Milvus 负责检索，不自行授权。

C3 输入为对象、变更字段、基线、候选及核对时点。输出包含可见影响项、逐条路径、依赖修订集合、完整性、阻断原因及重验凭据。区分已验证零影响、权限裁剪、来源未知与超时。缺少应用登记时可用明确登记的依赖作夹具，不能把模拟结果签成生产影响完整。

**三包交接**　P1-05 维护关联、授权关联查询与 C3 影响数据，先交稳定样例。ONT-03 维护发布前重验与治理界面；ONT-04 维护实例、指标和知识界面，消费 P1-04 的 C4 与 P1-02/03 的 C5。ONT-03 统一提交工作台公共页签注册，ONT-04 提供独立面板和接入测试。共用契约由提供方维护，消费方不得自建第二份权威表。先约定共享文件、迁移头和集成顺序。外部业务源只读，身份与授权由服务端确定。证据只保留脱敏标识和定位，不写凭据、敏感正文或完整连接串。

**公共夹具**　隔离环境准备采购订单明细、承诺交期字段、逾期行数指标、催交清单与采购助手三个下游项，以及同一制度的旧版、新版和一个待审关联。设全权管理员、受限业务用户、已撤权用户。提交版本、关联、权限和预期结果清单，各包在各自隔离环境复现相同逻辑数据，不共享可写库。

## 3. 执行清单

### P1-05.T01　R1 盘点关系与来源

从关系维护、自动发现、人工确认、正式检索和清理五个入口追踪到同一实体。导出按来源分组的独立计数，识别同名异域、孤立、失效与缺版本记录。

- [ ] **完成判据**　每个入口有实际代码和数据样例。旧记录总数可对账，歧义进入待核，不按名称自动合并。

### P1-05.T02　R1 冻结关联键与兼容规则

对对象、类、字段、指标、实例各建允许和拒绝样例。核实唯一约束及可扩展字段，兼容旧读。必要时先预演增量迁移与历史回填。

- [ ] **完成判据**　供应商更名不改变稳定键。同号异组织不互查。重复导入不复制有效关系，预演不改数据。

### P1-05.T03　R2 候选审核

复用两条现有审核路径，统一服务端状态检查。提交时绑定来源、目标、审核时的文档版本和修订；复审时检查变更与授权。

- [ ] **完成判据**　未审、拒绝、撤销项不对普通查询生效；同请求重试幂等，过期审核不可覆盖新版本。

### P1-05.T04　R2 版本与有效期

统一时区与生效边界，遵循已有生效规则，缺规定的区间建议左闭右开。换版后按现有规则重验，区分当前关联与授权历史追溯。

- [ ] **完成判据**　生效前、边界时刻、过期后各有断言；旧定位不静默指向新版，历史访问仍重验权限。

### P1-05.T05　R2 图同步与恢复

核对已有事件、图清理与重试路径，补缺失的提交后可靠重放。按关系与修订去重，迟到更新不得复活已撤销边。模拟 PG 提交后图服务中断。

- [ ] **完成判据**　重启可补偿，权威库和投影可对账；图延迟时当前查询仍排除失效关系。禁止全量清库重建。

### P1-05.T06　R2 提供 C3 影响分析

从字段反查指标、清单、文档和应用。按对象类型和版本防循环，保留多条真实依赖路径，遇未采集的路径明确标未知。生成版本摘要供 ONT-03 激活前重验。

- [ ] **完成判据**　三项预置下游全命中。循环和共享节点不导致无限遍历，超时不返回假零，受限用户看不到隐藏名称或数量。

### P1-05.T07　R3 授权关联查询

对对象权限与文档权限取交集，在计数、分页、检索及交付时检查。比较工作台、Chat 与 Agent 的同身份同版本结果。

- [ ] **完成判据**　更名、失效、撤权与跨组织均符合预期；原始链接、缓存和关联摘要没有旁路。接口失败不扩大范围。

### P1-05.T08　R4 交付与恢复

交 C3 成功、空、过期、裁剪和故障样例，提供关系查询契约，联合两工作台重放换版、图延迟、回退。

- [ ] **完成判据**　两消费方可独立验契约；交付旧新关系对账、恢复时间和未解决的真实依赖。

## 4. 验收矩阵

| 编号 | 输入与操作 | 预期与断言 | 状态 |
|---|---|---|---|
| P1-05.C01 | 供应商名称变化但稳定键未变 | 仍指向同一对象 | 待验证 |
| P1-05.C02 | 同号不同组织订单行 | 只能读取授权实例 | 待验证 |
| P1-05.C03 | 同一候选重复提交或重复批准 | 有效关系唯一，审计可追 | 待验证 |
| P1-05.C04 | 待审、驳回或撤销后检索 | 不参与正式依据 | 待验证 |
| P1-05.C05 | 新旧制度在边界时刻切换 | 按批准版本和有效期取值 | 待验证 |
| P1-05.C06 | 审核后源片段换版 | 过期批准不自动作用于新片段 | 待验证 |
| P1-05.C07 | 图同步中断后恢复并重放 | 最终对账一致，期间不返回已撤销边 | 待验证 |
| P1-05.C08 | 撤销后旧事件迟到 | 不会复活历史关联 | 待验证 |
| P1-05.C09 | 修改承诺交期并加入环路 | 三项下游路径完整，遍历终止 | 待验证 |
| P1-05.C10 | 无影响与查询超时分别执行 | 明确区分空集与未知 | 待验证 |
| P1-05.C11 | 缩权后查同一关系及缓存 | 无越权元数据和引用 | 待验证 |
| P1-05.C12 | 关掉新读路径或回退关系版本 | 保留审计，旧模式仍按当前权限过滤 | 待验证 |

## 5. 起始回归与补测

从仓库根目录运行。先核对测试、应用和 Alembic 的实际目标为独立可销毁的 PostgreSQL，使用脱敏夹具，同库串行。不能用 SQLite 或模拟服务替代真实集成。若环境未就绪，继续静态分析和隔离单测，并提供缺失依赖与复跑入口。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_knowledge_document_search.py app/tests/unit/test_semantic_compiler.py app/tests/integration/test_p103_v13_a03_claim_map.py)
  shopt -s nullglob
  for x in app/tests/{unit,integration}/test_v14_p105*.py; do
    suites+=("$x")
  done
  for x in "${suites[@]}"; do test -f "$x"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

以上仅是起始回归。若已有套件移动则改成实际路径。补测优先扩展已有测试，新增可用 test_v14_p105_*.py。每个 C 编号都要绑定真实测试节点，另跑受影响旧套件。记录退出码、收集及通过数、跳过原因、替身、依赖版本与报告。保持项目原覆盖率门槛，不用空集、重试覆盖失败或调低标准。新增 integration 测试文件须在归档声明“需重算基线”，交 B03 在当批全部合入后统一重算一次。三个包不能各自改分片清单。


## 6. 交付、回退与交接

**专项交付**　relation-map.csv、C3-contract.json、impact-paths.csv、graph-replay.csv 和授权结果对照。原 .03.01～06 对应 T02～07；T01 与 T08 分别承接基线和交接。

**回退**　暂停新关系写入和故障消费者，复核历史目标的有效性与当前授权后恢复已批准关系，按修订重放图事件。旧路径不具备授权条件时暂时关闭关联展示。

同主题优先续写，否则归档至 `Harness/changes/<日期>-v14-p105/`。baseline.md 记录 HEAD 与复用判断，design.md 记录契约、配置与迁移决定，tasks.md 对应 T/C 编号，verification.md 保存命令与证据路径，rollback.md 保存恢复前后对账，summary.md 分列已复用、仅补测、实际修改、真实阻塞与后续负责包。涉及迁移须核实唯一 head、旧数据兼容、升级和恢复。最终分别报告可交接、可验收、可启用三项结论。

G3 联合回放使用 P1-09 的同一批 300 道已确认样本，记录模型、提示词、权限、数据、知识及语义版本。按适用子集计分，报告样本 ID、分母、失败和未覆盖范围。注入错误口径、过时引用、权限失败验证退化检测与阻断。任何越权或重复业务副作用均阻断相关放行。G5 的 500 题扩容留在原评测包。
