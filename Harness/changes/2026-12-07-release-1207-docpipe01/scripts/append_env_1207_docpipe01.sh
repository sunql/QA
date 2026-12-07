#!/usr/bin/env bash
# 1207-docpipe01 —— 生产 .env 追加两键（幂等；只追加，不改既有行）
# ⚠️ 先改 .env 后 recreate（顺序反了 = 改了没生效）；禁改 SECRET_KEY/口令类。
set -euo pipefail

ENV_FILE=/opt/qa-system/docker/.env
TS=$(date +%Y%m%d_%H%M)

cp "$ENV_FILE" "$ENV_FILE.bak_$TS"
echo "[env] 备份：$ENV_FILE.bak_$TS"

if ! grep -q '^DOCUMENT_ASYNC_ENABLED=' "$ENV_FILE"; then
  printf '\n# ===== 1207-docpipe01：文档异步管线 =====\nDOCUMENT_ASYNC_ENABLED=true\n' >> "$ENV_FILE"
  echo "[env] 追加 DOCUMENT_ASYNC_ENABLED=true"
else
  echo "[env] DOCUMENT_ASYNC_ENABLED 已存在：$(grep '^DOCUMENT_ASYNC_ENABLED=' "$ENV_FILE" | tail -1)（须为 =true）"
fi

if ! grep -q '^PARSE_ENGINE_URL=' "$ENV_FILE"; then
  echo 'PARSE_ENGINE_URL=http://parse-engine:8100' >> "$ENV_FILE"
  echo "[env] 追加 PARSE_ENGINE_URL=http://parse-engine:8100"
else
  echo "[env] PARSE_ENGINE_URL 已存在：$(grep '^PARSE_ENGINE_URL=' "$ENV_FILE" | tail -1)"
fi

# 守卫：本批口径 = 保持 v1（不设该键）；已存在则人工核对
if grep -q '^DOCUMENT_VECTOR_COLLECTION=' "$ENV_FILE"; then
  echo "[env] ⚠️ 已有 DOCUMENT_VECTOR_COLLECTION（本批口径 = 不设/保持 v1）——人工核对："
  grep '^DOCUMENT_VECTOR_COLLECTION=' "$ENV_FILE"
fi

echo "[env] 完成。后续 recreate backend/document-worker 时才会生效。"
