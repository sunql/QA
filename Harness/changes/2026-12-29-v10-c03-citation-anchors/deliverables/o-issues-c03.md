# C03 · O 项追踪（O-5 / O-10 / R17-N1 + 联 B02 的 O-13/O-14/O-15）

> 口径：只登记本包**实测**；未取得授权/环境的一律 BLOCKED/NOT_RUN，不补造、不代签。

| 项 | 现状（基线） | 本包实测 / 交付 | 证据路径 | 状态 | 阻塞 / 责任人 / 复跑条件 |
|---|---|---|---|---|---|
| **O-5** 引用粒度（文档级 vs 页级） | 生产文档检索证据 `ref=document_id`（文档级）；题库页级 `DOC-EVAL-001#p1` ⇒ 结构性 `CITATION_ANCHOR_MISMATCH` | 最小更正：命中带页码 ⇒ `ref=DOC#pN` + `sourceRef.page/chunkId`；无页码保持文档级（不猜页）；`contract_fixture` 命中补 `page_number=1`；单测/集成见 `verification.md`；`v152_mode_results` 判 `page_level` | `backend/app/services/knowledge/document_search.py`、`backend/scripts/eval/fusion/contract_fixture.py`、`test_knowledge_document_search.py`、`test_c03_citation_anchor_contract.py`、`test_v15_int03_fusion.py::test_productionCitationRefIsPageLevel` | **技术 PASS**（引用定位）；正式复跑 BLOCKED | 正式 40×4 需 A-01 业务批准 0/40 + A-11 模型凭据；责任人 A03/A04/D01 |
| **O-10** 换版定位（旧版本失效） | v2 检索带版本；`citation_target_service`/`/source?versionId=` 已有；知识证据缺版本维度 | `KnowledgeEvidenceSourceRef` 加性 `versionId/parseRunId/blockIds`（v1=None=未知不回落最新）；换版后旧证据仍指旧版、旧 locator 仍旧页（`test_c03_citation_anchor_contract`）；既有 `test_citation_version_anchor*.py` / `test_p103_v13_a03_citation_target.py` / `test_v14_a03_citation_export_and_revoke.py` 回归 | 同上 + `deliverables/citation-version-contract.md` | **技术 PASS**（版本/定位契约）；同名册复跑 BLOCKED | 需 A-01 批准 + 真实运行环境；责任人 C03→A03/A04 |
| **R17-N1** 015～020 锚点/事实/授权 | `#clause-N` 不在 golden；`contract_002.pdf` 1 页七条：015/017/019/020 事实缺失、016/018 错条款；L2 ∉ 默认 `L0/L1`；`DOC-EVAL-002` 未播种目录 | `verify_anchors.py` 复核 R17 `anchors.csv` 8/8 状态一致（2 `verified_anchor_truth_pending` / 6 `blocked_anchor_unverifiable`）；**不补造页码/条款锚点**；授权项写入 `business-authorization-blockers.csv`（A-04） | `deliverables/r17-anchors-recheck.csv`、`r17-anchors-recheck.json`、`case-anchor-map.csv`、`business-authorization-blockers.csv` | **BLOCKED**（A-04） | 法务/合同负责人（Q9）+ 业务/文档提供方提供含条款锚点的授权原件与 ≥L2 身份授权；C03 收到后按同题号复测 |
| **O-13** 真实向量召回（联 B02） | R17 沿用确定性替身；B02 检索接口未交付 | 未运行真实 Milvus 召回（无已授权语料/接口）；本轮用确定性 hit 形态验证引用定位；`test_search_cutover.py` v2 批次指针回归 | `verification.md`（回归命令与结果） | **NOT_RUN**（联 B02） | B02（身份/基础检索）+ C03；三库对账/真实召回复跑同名册；D01 隔离 Milvus `qa_d01` 可用但非业务授权数据 |
| **O-14** 建模漏报分母（真值集 vs 授权快照） | 真值集仅采购三表固定清单；漏报恒 0 对 RELATION/RULE/METRIC_LINK | 交付 `d03-modeling-source-list.csv`（来源清单：文档 id/锚点/密级/哈希）与 `d03-handoff.md`；未改真值集、不伪造覆盖 | `deliverables/d03-modeling-source-list.csv`、`d03-handoff.md` | **BLOCKED**（业务建模 + 授权快照） | 业务建模人员 + C4/D03：真值集扩为覆盖快照全列+外键+规则/指标版本化名册 |
| **O-15** 驳回零真实证据（decided=0） | 两次真跑 `decided=0` | 未伪造 `decided/adopted`；既有口径回归 `test_adoption_rate_is_none_when_nothing_decided`（无决定 ⇒ `None`，不为 0） | `verification.md`（`test_v15_ont08_modeling.py` 回归） | **BLOCKED**（真实模型 + 业务人工处置） | 真实模型（A-11）+ 业务建模人员对真实候选做人工处置并回填 `decided/adopted` |

## 补充：本包新增/更新的 BLOCKED 明细（责任与待办）

| 审批 ID | 阻塞项 | 现状 | 责任人 | 待办 |
|---|---|---|---|---|
| A-04 | PDF 锚点与条款真值 | 2/8 已核（013/014，真值仍待 Q9/A04 量纲裁定）；6/8 不可核（015～020） | C 线 + 法务/合同负责人（Q9）+ A04 | 法务确认 013～015 真值与量纲；业务提供 015～020 含条款锚点的授权原件；不补造 |
| A-05 | Excel/表格锚点授权 | 0 授权样本（仓内 `spreadsheet_*.xlsx` / `excel_*.docx` 仅技术夹具） | C 线 + 业务/文档提供方 | 提供授权 Excel 样本及目录/版本/可见范围；C03 按同口径建立映射 |
| A-11 | 真实模型凭据（v4 真实来源发现） | D01 隔离库 `llm_config=0`；`127.0.0.1:8888` 返回 401 | 环境方 / A 线 | 提供获准模型端点与凭据（环境变量注入）后重跑真实 v4 建模 |
