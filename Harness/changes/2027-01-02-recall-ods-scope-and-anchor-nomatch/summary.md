# 类召回降级处置（A 排除 ODS 作用域 + B 锚定未命中留痕）— 2027-01-02

> 触发：生产前端提示「数据表智能召回暂不可用，本次已按数仓分层顺序选取数据表（张数受召回窗口上限约束），回答准确性可能受影响。」
> 生产实测（2027-01-01，ai-server）：
> - `docker logs qa-backend` 24h 内 1 条：`本体类回退降级 reason=ods_only_hits total=214 kept=30 odsFiltered=157 truncated=True`
> - 无 `scene=anchor_rescue_unscoped` / `scene=anchor_rescue_weak` 日志
> - Milvus 健康（`create channel task` 0 / `channelTaskNum=0`）；本体三集合及 v2 存在
> - `ontology_class`：249 行，其中 ODS 业务表（`ODS_%` 且非 `ODS_DIM%`）**158**（活跃口径 214 个里 157 = **73%**）

## 根因

不是「向量不可用」（`reason≠search_error`），是 **`ods_only_hits` 分支**：

1. 向量 topK 命中解析到的本体类**全是 `ODS_*` 贴源表**（ODS 业务表占活跃类 73%，作用域又包含它们 ⇒ topK 名额被吃光）；
2. ODS 闸门（`_isOdsBusinessTable`）把非显式点名 ODS 的命中全部滤掉 ⇒ `relevant` 空 ⇒ `allResolvedOdsOnly`；
3. 走 `_anchorRescueRecall(reason="ods_only_hits")` —— **关键词锚定未命中**（问句片段与任何 `class_name`/`class_alias` 均无包含匹配；该分支此前静默，无任何日志）⇒ 落 `_fallbackRecall`；
4. `_fallbackRecall` 按数仓分层顺序取非 ODS 类、截断到 `CLASS_FILTER_MAX_CLASSES=30`（`total=214 kept=30 odsFiltered=157`）⇒ `mode="fallback"` ⇒ 前端提示。

## 改动

| # | 项 | 文件 |
|---|---|---|
| **A** | 向量检索的 `classOntologyIds` 作用域**排除 ODS 业务表**（问句显式点名 ODS 表 `_isExplicitOdsRequest` 时保留 —— 与 ODS 闸门同口径；`ODS_DIM_*` 仍保留）⇒ topK 名额落在非 ODS 候选上 | `backend/app/services/chat_recall.py`（`_selectRelevantClasses` 构造 `scopeIds` 处）|
| **B** | `_anchorRescueRecall` 的 `if not matches:` 分支补 `logger.warning("... scene=anchor_rescue_nomatch")`（不用 `reason=` ⇒ 不污染回退率聚合）⇒ 以后能区分「锚定没命中」与「被闸门挡下（`anchor_rescue_unscoped` / `anchor_rescue_weak`）」 | 同上 |

说明：
- 作用域排除只在 `isDatasourceScoped and view is None` 的既有作用域路径生效（`view is not None` 的钉住发布路径本来就不施加作用域 —— 合成 id 空间，保持不变）；
- 候选集全为 ODS（且未显式点名）时作用域为空集（deny-all）⇒ 既有 `class_scope_bypass` 无作用域重试路径接管，行为与改前一致；
- 其它判据（ODS 闸门 / 锚定 / ADS 加权 / 截断）不变。

## 测试

`backend/app/tests/unit/test_recall_anchor_wiring.py` 新增 `TestRecallOdsScopeAndAnchorNomatch`（4 例；TDD 先红 3 例，第 4 例显式 ODS 保持原行为）：

1. `test_scope_excludes_ods_business_tables` — 作用域不含 ODS 业务表、`ODS_DIM_*` 保留
2. `test_scope_keeps_ods_tables_when_question_explicitly_names_ods` — 显式点名 ODS ⇒ 保留
3. `test_scope_all_ods_stays_empty_not_unlimited` — 全 ODS ⇒ 空集（deny-all）
4. `test_anchor_nomatch_logs_scene_marker` — `scene=anchor_rescue_nomatch` 留痕

## 回退

`git revert <本提交>`（单文件 + 测试文件）。
