# V1.5.2 C2 · ONT-07 回退与恢复

## 1. 影响面（无迁移 / 无新开关）

- **迁移**：零（head 仍 `0233`）⇒ 无需 `alembic downgrade`。
- **开关**：未新增 `ENABLE_*`；写面仍由既有 `ENABLE_KNOWLEDGE_DRAFT`（产品默认 `false`）控制。
- **数据**：本包不新增表 / 列；画布草稿写入的是既有 `knowledge_draft_change`（C1 契约）。
- **前端本地状态**：布局偏好存浏览器 `localStorage`，键 `ont07.canvas.layout.v1:<userId>`（可清除）。

## 2. 回退操作

1. **代码回退**：`git revert <本包 feat 提交>`（或回退到基线 `a625768c` 后重放 C1）。
   - 后端仅改 `ontology_canvas*.py` / `schema` / 测试与 helper；无迁移。
   - 前端仅改 `api/ontologyCanvas.ts`、`types/ontologyCanvas.ts`、`CanvasTab.tsx`、新增
     `CanvasEditPanel.tsx` / `CanvasGraphView.tsx` / `utils/canvasLayout.ts` / i18n / 测试 / e2e。
2. **只关闭画布编辑（不撤代码）**：确保 `ENABLE_KNOWLEDGE_DRAFT=false`（默认值即可）
   - `POST /api/v1/ontology/canvas/drafts` ⇒ `409` `details.code=ONT07_DRAFT_DISABLED`，零草稿行；
   - 读面（画布 / 列表 / 卡片 / 层级树 / 详情）与 `POST /validate`（零写入）保持可用；
   - 本机布局偏好独立于该开关，仍可按用户读写（**不写本体定义 / 不写后端**）；
   - UI 上「提交草稿 / 添加关系草稿 / 撤销连线 / 撤销重做」对 admin 仍可见但提交被 409 拦截；
     如需彻底隐藏入口，回退前端提交。
3. **清理某用户布局偏好**（浏览器控制台 / 前端资产重置）：
   `localStorage.removeItem("ont07.canvas.layout.v1:<userId>")`（页面内也可点「重置布局」）。
4. **已建草稿清理**（如需）：走 C1 既有端点 `POST /api/v1/knowledge-drafts/{draftKey}/revoke`
   （按批次置 `REVOKED`，保留行与审计；**不删历史**；已发布草稿不可撤销 ⇒ 409）。

## 3. 恢复后复跑清单（正反例）

```bash
cd backend
export APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688'
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c2'
.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_ont_07_canvas.py \
  app/tests/integration/test_v152_ont_07_canvas.py \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/unit/test_feature_flags_two_state.py \
  app/tests/integration/test_ontology_class_grouping.py \
  app/tests/integration/test_v15_ont_09_template_preview.py \
  app/tests/integration/test_v15_int02_draft.py \
  app/tests/integration/test_v152_int02_semantic_draft.py
```

| 必跑正反例 | 判据 |
|---|---|
| 只读直调保存 | `POST /canvas/drafts` ⇒ 403 + `KnowledgeDraftChange` 计数 0 |
| 开关关闭写面 | ⇒ 409 `ONT07_DRAFT_DISABLED` + 零草稿 / 零生效写入；读面 / 校验 200 |
| 新增语义关系草稿 | 201 + 重开结构一致 + 生效 `ontology_relation` 计数 0 + 未批准发布 409 `DRAFT_NOT_APPROVED` |
| 撤销连线草稿 | 201 `SEMANTIC_RELATION/DELETE` + 生效关系仍在、其他关系不被误删 |
| 过期修订 / 拒绝样例 | `STALE_REVISION` / `SELF_RELATION` / `INVALID_RELATION_TYPE` / `DUPLICATE_CODE` / `TARGET_NOT_FOUND` |
| 局部展开 | `focus` + `depth` 只返回邻域；未知聚焦 409 |
| 前端定向 | `vitest run` 画布 5 文件 + `tsc -b` + `npm run build`；e2e（如可跑）4 用例 |

## 4. 越权 / 泄露 / 业务写入时的停止路径

- 发现越权或业务写入：立即将 `ENABLE_KNOWLEDGE_DRAFT=false`（写面结构上 409），并回退本包提交；
- 发现受限业务对象泄露：先关闭画布入口 / 回退前端，再核对 `business_object_scope`（P0-01）范围规则；
- 所有拒绝路径保持「未知不当作成功」：断言零草稿行 / 生效表计数不变。
