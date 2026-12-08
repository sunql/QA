#!/usr/bin/env bash
# 1208-docpipe01 —— 生产文档批量删除（走应用层 DELETE，触发完整清理链）
#
# ⚠️ 前置：Phase 1 pg_dump 锚点已就位（本脚本删的是真数据）。
# 清理链（document_service.deleteDocument）：DB 行+CASCADE + Milvus v1 chunk
# + v2 影子（含哨兵 run）+ 文档-实体关联 + Neo4j 合同孤儿 + 抽取候选行。
#
# 用法：
#   bash delete_all_documents_1208_docpipe01.sh                 # dry-run：只打印将删清单
#   ADMIN_USER=admin ADMIN_PASS=xxx \
#     bash delete_all_documents_1208_docpipe01.sh --apply       # 真删
#   选项 --include-wiki    连 DOC-WIKI-*（wiki 同步生成的 4 篇）一起删（默认排除）
#   选项 --sleep <秒>      删除间隔（默认 1s；Milvus flush 配额 0.1qps 防护）
set -euo pipefail

API=http://localhost:8000/api/v1
INCLUDE_WIKI=0
APPLY=0
SLEEP=1
while [ $# -gt 0 ]; do
  case "$1" in
    --apply) APPLY=1 ;;
    --include-wiki) INCLUDE_WIKI=1 ;;
    --sleep) SLEEP="$2"; shift ;;
    *) echo "未知参数 $1"; exit 2 ;;
  esac
  shift
done

# ① 取目标清单（默认排除 wiki 同步文档）
WHERE="document_id NOT LIKE 'DOC-WIKI%'"
[ "$INCLUDE_WIKI" -eq 1 ] && WHERE="1=1"
docker exec qa-postgres sh -c "psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -t -A -F'|' -c \
  \"select id, document_id, coalesce(document_name,'') from document_catalog where $WHERE order by id\"" > /tmp/delete-targets.txt

TOTAL=$(wc -l < /tmp/delete-targets.txt | tr -d ' ')
echo "[delete] 目标 $TOTAL 篇（排除 wiki=$([ "$INCLUDE_WIKI" -eq 0 ] && echo yes || echo no)）"
column -t -s'|' /tmp/delete-targets.txt | head -20
[ "$TOTAL" -gt 20 ] && echo "  …（完整清单在 /tmp/delete-targets.txt）"

if [ "$APPLY" -ne 1 ]; then
  echo "[delete] DRY-RUN 结束（未删任何数据）。确认无误后："
  echo "  ADMIN_USER=<管理员> ADMIN_PASS=<口令> bash $0 --apply"
  exit 0
fi

# ② 登录取 token
: "${ADMIN_USER:?需要 ADMIN_USER}"; : "${ADMIN_PASS:?需要 ADMIN_PASS}"
TOKEN=$(curl -s -X POST "$API/auth/login" \
  -H 'Content-Type: application/json' \
  -d "{\"username\":\"$ADMIN_USER\",\"password\":\"$ADMIN_PASS\"}" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["accessToken"])')
[ -n "$TOKEN" ] && [ "$TOKEN" != "null" ] || { echo "[delete] ⛔ 登录失败"; exit 1; }
echo "[delete] 登录成功，开始删除（间隔 ${SLEEP}s）"

# ③ 逐条 DELETE（204=成功）
OK=0; FAIL=0; FAILED_IDS=""
while IFS='|' read -r ID DOCID TITLE; do
  [ -n "$ID" ] || continue
  CODE=$(curl -s -o /dev/null -w '%{http_code}' -X DELETE "$API/documents/$ID" \
    -H "Authorization: Bearer $TOKEN")
  if [ "$CODE" = "204" ]; then
    OK=$((OK+1)); echo "  ✅ id=$ID $DOCID"
  else
    FAIL=$((FAIL+1)); FAILED_IDS="$FAILED_IDS $ID"; echo "  ⛔ id=$ID $DOCID HTTP $CODE"
  fi
  sleep "$SLEEP"
done < /tmp/delete-targets.txt

echo "[delete] 完成：成功 $OK / 失败 $FAIL"
[ -n "$FAILED_IDS" ] && echo "[delete] 失败清单（id）：$FAILED_IDS —— 残留用 scripts/purge_orphan_document_vectors.py 对账"

# ④ 事后核验
echo "[delete] ④ 事后核验："
docker exec qa-postgres sh -c "psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -t -A -c \
  \"select count(*) from document_catalog\"" | sed 's/^/  剩余 catalog 行数 = /'
docker exec qa-backend python -c "
from pymilvus import connections, Collection
connections.connect(host='milvus-standalone', port='19530')
c = Collection('document_embeddings'); c.flush()
print('  v1 num_entities =', c.num_entities)" 2>/dev/null || \
  echo "  （v1 行数核验失败，可手工跑 Collection('document_embeddings').flush() 后看 num_entities）"
