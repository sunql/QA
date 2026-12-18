# V34 实际行为 · 源码定位 · 回归结果（给 D10 的交接）

> V1.4 C01 → D10（FIX-07）· 2026-12-18 · commit `84502886`

## V34 判据（D10-C04）

「预览重定向保留请求版本，有行为测试」。

## 实际行为

`POST/GET /api/v1/documents/{documentKey}/preview?versionId=<id>`：

- **PDF / 图片**预览走原件直出（浏览器原生查看器）⇒ 返回 **302** 到
  `/api/v1/documents/{documentKey}/source`；**显式 `versionId` 会原样保留**
  在重定向 URL 的 query（`?versionId=<id>`）；缺省（当前版）时不带 query。
- TEXT / MARKDOWN / HTML 服务端渲染 200；OFFICE 先转 PDF（同样可 302）。
- 越权 / 版本不存在：404（versionId 明确给出且不属于该文档）/ 403（密级闸先行）。

## 源码定位

- 行为实现：`backend/app/api/v1/documents.py` `previewDocument`（PDF/图片分支：
  `target = f"/api/v1/documents/{documentKey}/source"`；`if versionId is not None: target += f"?versionId={versionId}"`；
  `RedirectResponse(url=target, status_code=302)`，约 L326–L331）。
- 行为测试：`backend/app/tests/integration/test_document_source_api.py`
  - `test_preview_pdf_redirect_preserves_version_id`（L358：302 且带 versionId）
  - `test_preview_redirects_pdf_to_source`（L542：302 指到 /source）

## 回归结果（本轮实跑）

```bash
cd backend && TEST_DATABASE_URL=... TEST_NEO4J_URI=bolt://localhost:7688 \
  NEO4J_URI=bolt://localhost:7688 MILVUS_DB_NAME=qa_v14c01 MILVUS_TEST_DB_NAME=qa_v14c01 \
  APP_ENV=test python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  "app/tests/integration/test_document_source_api.py::test_preview_pdf_redirect_preserves_version_id" \
  "app/tests/integration/test_document_source_api.py::test_preview_redirects_pdf_to_source"
# ⇒ 2 passed（退出码 0）
```

## 备注

历史坑（已修）：`/preview` 302 曾丢 query ⇒ 历史引用必须直调
`/source?versionId=`（见记忆 citation-version-anchor 批次）。本轮行为测试
已锁「保留 versionId」，该坑有回归防线。
