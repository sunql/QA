#!/usr/bin/env bash
# 1209-onto01 —— 生产文档关联抽取冒烟（可选，不阻塞发版）
#
# 做什么：
#   1) 登录拿 admin token（口令只从环境变量来，脚本里不落任何凭据）
#   2) 挑一篇「已发布 + ai_context_enabled + 有块」的文档
#   3) 手动跑一次抽取（POST /api/v1/document-relations-review/extract）
#   4) 打印生效关联与待复核候选
#
# ⚠️ 抽取会调 LLM（实测单篇 ≈17865 prompt tokens，cost_source=measured）⇒
#    生产文档多时**不要**批量跑，本脚本只跑 1 篇。
#
# 用法：
#   ADMIN_USER=admin ADMIN_PASSWORD='<口令>' bash probe_relation_extraction_1209_onto01.sh
#
# 前置：Phase 3 已完成（迁移 0200 + 新镜像已生效）。
set -euo pipefail

ADMIN_USER="${ADMIN_USER:-admin}"
: "${ADMIN_PASSWORD:?需要 ADMIN_PASSWORD（生产 admin 口令）}"

BASE_URL="${BASE_URL:-http://localhost:8000}"
PG_CONTAINER="${PG_CONTAINER:-qa-postgres}"

echo "== 1. 登录 =="
TOKEN=$(curl -s -X POST "$BASE_URL/api/v1/auth/login" \
  -H 'Content-Type: application/json' \
  -d "{\"username\":\"$ADMIN_USER\",\"password\":\"$ADMIN_PASSWORD\"}" \
  | python3 -c 'import sys,json; d=json.load(sys.stdin); print(d.get("data",{}).get("accessToken") or d.get("accessToken") or "")')
if [[ -z "$TOKEN" ]]; then
  echo "登录失败（口令错或 must_change_password 未清）" >&2
  exit 1
fi
echo "token 已取得"

echo
echo "== 2. 挑一篇可抽取的文档 =="
CATALOG_ID=$(docker exec "$PG_CONTAINER" sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "
select c.id
from document_catalog c
where c.published_version_id is not null
  and c.ai_context_enabled
  and exists (select 1 from document_block b where b.parse_run_id = c.published_index_run_id)
order by c.id limit 1"')
CATALOG_ID="$(echo "$CATALOG_ID" | tr -d '[:space:]')"
if [[ -z "$CATALOG_ID" ]]; then
  echo "没有满足条件的文档（已发布 + ai_context_enabled + 有块）⇒ 跳过抽取冒烟" >&2
  exit 2
fi
echo "catalogId=$CATALOG_ID"

echo
echo "== 3. 手动抽取一次 =="
curl -s -X POST "$BASE_URL/api/v1/document-relations-review/extract?catalogId=$CATALOG_ID" \
  -H "Authorization: Bearer $TOKEN"
echo
echo "（auto=高置信直接生效 / pending=低置信进待复核 / skipped=被白名单丢弃）"

echo
echo "== 4. 生效关联 =="
docker exec "$PG_CONTAINER" sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
select document_id, entity_type, entity_key, relation_type
from document_entity_relation order by id desc limit 10"'

echo "== 5. 待复核候选 =="
docker exec "$PG_CONTAINER" sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
select id, entity_type, entity_key, round(confidence::numeric,2) as conf, status
from document_entity_relation_candidate order by id desc limit 10"'

echo
echo "复核页：http://<生产地址>:5173/admin/document-relations-review"
