# C03 · 任务清单（tasks）

| 编号 | 任务 | 状态 | 证据 / 备注 |
|---|---|---|---|
| C03.T00 | 读取总控/任务书/复用清单/交接/R17/R18 + D01/A02 产物，确认基线与缺口 | 完成 | `baseline.md` |
| C03.T01 | 建立 PDF/Excel/Word/PPT 锚点映射（页/段落/单元格/chunk target）并核对 R17 `anchors.csv` | 完成 | `deliverables/{case-anchor-map.csv,document-anchor-map.csv,r17-anchors-recheck.csv,anchor-map-summary.json}`；工具 `tools/verify_anchors.py` |
| C03.T02 | 复现 O-5（文档级替代页级）并最小更正生产引用定位为页级 | 完成 | `document_search.py` + `knowledge_schemas.py`；单测/集成见 `verification.md` |
| C03.T03 | 复现 O-10（旧版本引用）并补知识证据版本维度回归 | 完成 | `sourceRef.versionId/parseRunId/blockIds`；`test_c03_citation_anchor_contract.py` + 既有 `test_citation_version_anchor*.py` 回归 |
| C03.T04 | 复现 R17-N1（015～020 锚点不可核/错条款/L2 未授权/未播种）并核对 | 完成（BLOCKED 保持） | `r17-anchors-recheck.csv`：8/8 与 R17 状态一致（2 verified_anchor_truth_pending / 6 blocked_anchor_unverifiable）；**不补造** |
| C03.T05 | v4 来源发现/候选到模型对象/负例（普通用户不可访问、版本变更、删除撤权、解析失败、空文本） | 技术侧完成；真实模型 BLOCKED | `modeling_scope.py` 版本确定性+解析失败/空文本排除；新增负例测试；真实模型 v4 调用 A-11 BLOCKED |
| C03.T06 | 交 A03/B02/D03：引用/版本契约、D03 可用数据清单、阻塞项 | 完成 | `deliverables/citation-version-contract.md`、`d03-modeling-source-list.csv`、`business-authorization-blockers.csv` |
| C03.T07 | 真实 40×4 复跑 / 业务锚点授权 / 真实模型 / 真实 Milvus 召回 | BLOCKED / NOT_RUN | A-01/A-04/A-05/A-11；O-13 联 B02；O-14/O-15 业务建模 |
| C03.T08 | 提交独立分支（不合并、不开 PR） | 完成 | `feat/c03-citation-anchors`@`3714ed13` 已推送 origin；**未开 PR、未合并** |
