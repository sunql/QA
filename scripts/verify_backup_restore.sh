#!/usr/bin/env bash
# 备份 → 恢复 → 对账（V1.3 §3 P0-06 行：「补实际备份恢复、业务数量和索引指针对账」）。
#
# 为什么要有这个：此前只验过 **alembic 版本**（0205→0216 连续升级 + 往返可逆），
# 但「版本对得上」≠「数据对得上」。本脚本做四件事：
#   ① **实际备份**：pg_dump 本地库（真实 dump 文件，不是版本号）；
#   ② **实际恢复**：恢复到空库 ⇒ 核对 alembic 版本；
#   ③ **对账**：业务表**逐表行数** + **索引/版本指针表**逐行校验和 +
#      **会话归属** + **证据链** + **发布指针**；
#   ④ **向量可检索性**：恢复库里的发布指针是否还指向**活的**向量。
#
# 用法（仓库根目录）：
#   ./scripts/verify_backup_restore.sh [源库URL] [目标库名] [对账CSV输出路径]
# 默认源库取 backend/.env 的 DATABASE_URL；目标库默认 qa_metadata_test_restore；
# CSV 默认写到 stdout 不落盘（给了第 3 个参数才落盘）。
#
# ⚠️ 只针对**本地开发库**；生产恢复演练另按发版流程走。
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC_URL="${1:-$(sed -n 's/^DATABASE_URL=//p' "$REPO_ROOT/backend/.env")}"
TARGET_DB="${2:-qa_metadata_test_restore}"
CSV_OUT="${3:-}"
DUMP_FILE="$(mktemp -t qa_backup_restore_XXXXXX.sql)"

if [ -z "$SRC_URL" ]; then
  echo "❌ 取不到源库 URL（backend/.env 的 DATABASE_URL）" >&2
  exit 2
fi

# 从 URL 里拆出主机/端口/用户/库名（URL 形如 postgresql+asyncpg://user:pw@host:5433/db）
clean_url="${SRC_URL/postgresql+asyncpg:/postgresql:}"
host_port="$(printf '%s' "$clean_url" | sed -E 's#^postgresql://[^@]*@##; s#/.*$##')"
db_name="$(printf '%s' "$clean_url" | sed -E 's#.*/##')"
PGHOST="${host_port%%:*}"
PGPORT="${host_port##*:}"
[ "$PGPORT" = "$PGHOST" ] && PGPORT=5432
# ⚠️ 必须带用户/口令：psql 默认用 OS 用户（本机没有同名角色 ⇒ 建库会失败）
credentials="$(printf '%s' "$clean_url" | sed -E 's#^postgresql://([^@]*)@.*#\1#')"
PGUSER="${credentials%%:*}"
PGPASSWORD="${credentials#*:}"
[ "$PGPASSWORD" = "$PGUSER" ] && PGPASSWORD=""
export PGHOST PGPORT PGUSER PGPASSWORD

# 目标库 URL（恢复库侧）：用同一套凭据连目标库。
target_url="postgresql://${PGUSER}:${PGPASSWORD}@${PGHOST}:${PGPORT}/${TARGET_DB}"

log() { echo "[$(date '+%H:%M:%S')] $*"; }

cleanup() {
  rm -f "$DUMP_FILE"
}
trap cleanup EXIT

# ---------------------------------------------------------------------------
# 对账结果收集（供 CSV 落盘）
# ---------------------------------------------------------------------------
CSV_HEADER="check_id,category,item,expected,source,restored,verdict,notes"
CSV_ROWS=""
row_count=0
sanitizeCsvValue() {
  # 值里的逗号会把 CSV 列冲掉 ⇒ 统一换成 `;`（保留可读性，不丢信息）。
  printf '%s' "$1" | tr ',' ';'
}

record() {
  # record <check_id> <category> <item> <expected> <source> <restored> <verdict> [notes]
  local line
  line="$(sanitizeCsvValue "$1"),$(sanitizeCsvValue "$2"),$(sanitizeCsvValue "$3"),$(sanitizeCsvValue "$4"),$(sanitizeCsvValue "$5"),$(sanitizeCsvValue "$6"),$(sanitizeCsvValue "$7"),$(sanitizeCsvValue "${8:-}")"
  CSV_ROWS="${CSV_ROWS}${line}"$'\n'
  row_count=$((row_count + 1))
}

log "源库：${PGHOST}:${PGPORT}/${db_name} → 目标库：${TARGET_DB}"
if [ "${SKIP_RESTORE:-0}" = "1" ]; then
  # ⚠️ 只跑对账（跳过备份 + 恢复）——用于**负例注入**：
  #    故意在恢复库上制造差异后，验证对账真的能判出来（防「对账恒绿」）。
  log "⏭  SKIP_RESTORE=1 ⇒ 跳过备份与恢复，只跑对账"
else
  log "① 实际备份（pg_dump）…"
  if ! pg_dump --no-owner --no-privileges -d "$clean_url" -f "$DUMP_FILE"; then
    echo "❌ pg_dump 失败" >&2
    exit 1
  fi
  DUMP_BYTES=$(wc -c < "$DUMP_FILE" | tr -d ' ')
  log "   备份完成：${DUMP_FILE}（${DUMP_BYTES} 字节）"
  if [ "$DUMP_BYTES" -lt 1000 ]; then
    echo "❌ 备份文件过小（${DUMP_BYTES} 字节）⇒ 视为空备份，停止" >&2
    exit 1
  fi

  log "② 实际恢复（重建目标库 + psql 恢复）…"
  psql -d postgres -c "DROP DATABASE IF EXISTS ${TARGET_DB} WITH (FORCE)" >/dev/null 2>&1
  psql -d postgres -c "CREATE DATABASE ${TARGET_DB}" >/dev/null 2>&1 || {
    echo "❌ 建目标库失败" >&2; exit 1;
  }
  if ! psql -d "$TARGET_DB" -v ON_ERROR_STOP=1 -q -f "$DUMP_FILE" >/dev/null 2>&1; then
    echo "❌ 恢复失败" >&2
    exit 1
  fi
  log "   恢复完成"
fi

log "③ 对账：alembic 版本 + 业务表行数 + 会话归属 + 证据 + 索引/版本指针…"

# 3.1 版本
src_ver="$(psql -d "$db_name" -tAc "select version_num from alembic_version" 2>/dev/null | tr -d ' ')"
tgt_ver="$(psql -d "$TARGET_DB" -tAc "select version_num from alembic_version" 2>/dev/null | tr -d ' ')"
ver_ok=1
if [ "$src_ver" != "$tgt_ver" ]; then
  ver_ok=0
fi
echo "版本：源=${src_ver:-（无）} 目标=${tgt_ver:-（无）} ⇒ $([ "$ver_ok" = 1 ] && echo 一致 || echo '❌ 不一致')"
if [ "$ver_ok" = 1 ]; then
  record "V-01" "迁移头" "alembic_version" "源=${src_ver}" "${src_ver}" "${tgt_ver}" "PASS" "恢复库迁移头必须与源库一致"
else
  record "V-01" "迁移头" "alembic_version" "源=${src_ver}" "${src_ver}" "${tgt_ver}" "FAIL" "恢复库迁移头与源库不一致"
fi

# 3.2 业务表行数（覆盖本体、菜单、权限、会话、文档、索引指针等）
TABLES="menu_config permission_grant ontology_class ontology_property ontology_metric ontology_join ontology_relation business_object business_object_domain business_object_kpi data_source data_permission_grant data_permission_asset_grant session_message session_query_state document_catalog document_version document_index_run semantic_release kpi_catalog llm_config system_config organizations users user_sessions user_roles user_organizations session_ownership session_ownership_backfill_batch session_ownership_backfill_item wiki_page knowledge_claim evidence claim_evidence graphic_evidence document_block document_parse_run document_processing_job document_image_object document_entity_relation"
row_mismatch=0
printf "%-34s %10s %10s %s\n" "表" "源行数" "恢复行数" "结论"
for t in $TABLES; do
  s_count="$(psql -d "$db_name" -tAc "select count(*) from ${t}" 2>/dev/null | tr -d ' ')"
  t_count="$(psql -d "$TARGET_DB" -tAc "select count(*) from ${t}" 2>/dev/null | tr -d ' ')"
  if [ -z "$s_count" ] || [ -z "$t_count" ]; then
    printf "%-34s %10s %10s %s\n" "$t" "-" "-" "（表不存在，跳过）"
    continue
  fi
  if [ "$s_count" = "$t_count" ]; then
    printf "%-34s %10s %10s %s\n" "$t" "$s_count" "$t_count" "✅"
    record "C-${t}" "表计数" "$t" "行数一致" "$s_count" "$t_count" "PASS" ""
  else
    printf "%-34s %10s %10s %s\n" "$t" "$s_count" "$t_count" "❌"
    record "C-${t}" "表计数" "$t" "行数一致" "$s_count" "$t_count" "FAIL" "恢复后行数不一致"
    row_mismatch=1
  fi
done

# 3.3 索引/版本指针 + 会话归属 + 证据链：**内容**校验和（不只是行数）
pointer_mismatch=0
echo
echo "内容校验和（会话归属 / 证据 / 索引指针）："
for q in \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from document_index_run) t" \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from document_version) t" \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from semantic_release) t" \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from session_query_state) t" \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from ontology_class) t" \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from organizations) t" \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from session_ownership) t" \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from session_message) t" \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from evidence) t" \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from claim_evidence) t" \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from knowledge_claim) t" \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from document_catalog) t"
do
  s_sum="$(psql -d "$db_name" -tAc "$q" 2>/dev/null | tr -d ' ')"
  t_sum="$(psql -d "$TARGET_DB" -tAc "$q" 2>/dev/null | tr -d ' ')"
  label="$(printf '%s' "$q" | sed -E 's/.*from \(select \* from ([a-z_]+).*/\1/')"
  if [ "$s_sum" = "$t_sum" ] && [ -n "$s_sum" ]; then
    echo "  ${label}: ✅ ${s_sum}"
    record "H-${label}" "内容校验和" "$label" "校验和一致" "$s_sum" "$t_sum" "PASS" ""
  else
    echo "  ${label}: ❌ 源=${s_sum:-无} 恢复=${t_sum:-无}"
    record "H-${label}" "内容校验和" "$label" "校验和一致" "${s_sum:-无}" "${t_sum:-无}" "FAIL" "内容校验和不一致"
    pointer_mismatch=1
  fi
done

# 3.4 发布指针**逐行**核对（document_catalog.published_index_run_id → index_run）
echo
echo "发布指针（document_catalog → document_index_run）逐行核对："
pointer_query="select c.document_id, c.published_index_run_id, r.state, r.written_count
from document_catalog c
left join document_index_run r on r.id = c.published_index_run_id
where c.published_index_run_id is not null
order by c.document_id"
src_pointers="$(psql -d "$db_name" -tAc "$pointer_query" 2>/dev/null)"
tgt_pointers="$(psql -d "$TARGET_DB" -tAc "$pointer_query" 2>/dev/null)"
if [ "$src_pointers" = "$tgt_pointers" ] && [ -n "$src_pointers" ]; then
  echo "  ✅ 发布指针逐行一致（$(printf '%s\n' "$src_pointers" | grep -c . ) 行）"
  record "P-01" "发布指针" "document_catalog→document_index_run" "逐行一致" \
    "$(printf '%s' "$src_pointers" | tr '\n' ';')" "$(printf '%s' "$tgt_pointers" | tr '\n' ';')" "PASS" ""
else
  echo "  ❌ 发布指针不一致"
  echo "     源=${src_pointers:-无}"
  echo "     恢复=${tgt_pointers:-无}"
  record "P-01" "发布指针" "document_catalog→document_index_run" "逐行一致" \
    "$(printf '%s' "$src_pointers" | tr '\n' ';')" "$(printf '%s' "$tgt_pointers" | tr '\n' ';')" "FAIL" "发布指针不一致"
  pointer_mismatch=1
fi

# 3.5 会话归属**逐行**核对（归属登记表：会话 → 属主）
echo
echo "会话归属（session_ownership）逐行核对："
ownership_query="select session_id, user_id, source, is_public, change_version from session_ownership order by session_id"
src_owner="$(psql -d "$db_name" -tAc "$ownership_query" 2>/dev/null)"
tgt_owner="$(psql -d "$TARGET_DB" -tAc "$ownership_query" 2>/dev/null)"
if [ "$src_owner" = "$tgt_owner" ] && [ -n "$src_owner" ]; then
  echo "  ✅ 会话归属逐行一致（$(printf '%s\n' "$src_owner" | grep -c . ) 行）"
  record "O-01" "会话归属" "session_ownership" "逐行一致" \
    "$(printf '%s' "$src_owner" | tr '\n' ';')" "$(printf '%s' "$tgt_owner" | tr '\n' ';')" "PASS" ""
elif [ -z "$src_owner" ] && [ -z "$tgt_owner" ]; then
  echo "  ➖ 两库都没有会话归属行（不构成判据）"
  record "O-01" "会话归属" "session_ownership" "逐行一致" "（空）" "（空）" "SKIP" "源库无会话归属行，无法取证"
else
  echo "  ❌ 会话归属不一致"
  record "O-01" "会话归属" "session_ownership" "逐行一致" \
    "$(printf '%s' "$src_owner" | tr '\n' ';')" "$(printf '%s' "$tgt_owner" | tr '\n' ';')" "FAIL" "会话归属不一致"
  pointer_mismatch=1
fi

# 3.6 证据链（结论 ↔ 证据 多对多绑定）逐行核对
echo
echo "证据链（claim_evidence）逐行核对："
evidence_query="select ce.claim_id, ce.evidence_id, ce.role, e.source_type, e.source_id, e.session_id
from claim_evidence ce join evidence e on e.id = ce.evidence_id
order by ce.claim_id, ce.evidence_id"
src_ev="$(psql -d "$db_name" -tAc "$evidence_query" 2>/dev/null)"
tgt_ev="$(psql -d "$TARGET_DB" -tAc "$evidence_query" 2>/dev/null)"
if [ "$src_ev" = "$tgt_ev" ] && [ -n "$src_ev" ]; then
  echo "  ✅ 证据链逐行一致（$(printf '%s\n' "$src_ev" | grep -c . ) 行）"
  record "E-01" "证据" "claim_evidence↔evidence" "逐行一致" \
    "$(printf '%s' "$src_ev" | tr '\n' ';')" "$(printf '%s' "$tgt_ev" | tr '\n' ';')" "PASS" ""
elif [ -z "$src_ev" ] && [ -z "$tgt_ev" ]; then
  echo "  ➖ 两库都没有证据链行（不构成判据）"
  record "E-01" "证据" "claim_evidence↔evidence" "逐行一致" "（空）" "（空）" "SKIP" "源库无证据链行，无法取证"
else
  echo "  ❌ 证据链不一致"
  record "E-01" "证据" "claim_evidence↔evidence" "逐行一致" \
    "$(printf '%s' "$src_ev" | tr '\n' ';')" "$(printf '%s' "$tgt_ev" | tr '\n' ';')" "FAIL" "证据链不一致"
  pointer_mismatch=1
fi

# 3.7 向量可检索性：恢复库的发布指针是否还指向**活的**向量
echo
echo "向量可检索性（恢复库发布指针 → Milvus）："
PY_BIN="${PY_BIN:-$REPO_ROOT/backend/.venv/bin/python}"
if [ ! -x "$PY_BIN" ]; then
  PY_BIN="$(command -v python3)"
fi
export QA_BACKEND_DIR="$REPO_ROOT/backend"
export PYTHONWARNINGS="ignore"
VEC_OUT="$("$PY_BIN" - "$target_url" <<'PY' 2>&1
import asyncio
import json
import os
import sys

targetUrl = sys.argv[1]
backendDir = os.environ.get("QA_BACKEND_DIR", "backend")
sys.path.insert(0, os.path.abspath(backendDir))

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

import app.infrastructure.milvus_client  # noqa: F401  —— 打破循环导入（先导它）
from app.infrastructure.milvus_document_search import (
    searchDocumentChunks,
)

async def main() -> int:
    engine = create_async_engine(targetUrl.replace("postgresql://", "postgresql+asyncpg://"))
    try:
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        "select c.document_id, c.published_index_run_id, r.written_count"
                        " from document_catalog c"
                        " join document_index_run r on r.id = c.published_index_run_id"
                        " order by c.document_id"
                    )
                )
            ).all()
    finally:
        await engine.dispose()
    if not rows:
        print(json.dumps({"status": "SKIP", "reason": "恢复库没有已发布文档（无发布指针）"}, ensure_ascii=False))
        return 0
    results = []
    for documentId, runId, writtenCount in rows:
        probe = [0.01 * (i + 1) for i in range(1024)]
        hits = searchDocumentChunks(
            probe,
            topK=5,
            documentIds=[documentId],
            consistencyLevel="Strong",
        )
        results.append(
            {
                "documentId": documentId,
                "indexRunId": runId,
                "writtenCount": int(writtenCount or 0),
                "retrieved": len(hits),
                "ok": len(hits) > 0,
            }
        )
    payload = {"status": "OK", "results": results, "allOk": all(r["ok"] for r in results)}
    print(json.dumps(payload, ensure_ascii=False))
    return 0

sys.exit(asyncio.run(main()))
PY
)"
vec_status="UNKNOWN"
vec_detail="$VEC_OUT"
if printf '%s' "$VEC_OUT" | grep -q '"allOk": true'; then
  vec_status="PASS"
elif printf '%s' "$VEC_OUT" | grep -q '"status": "SKIP"'; then
  vec_status="SKIP"
else
  vec_status="FAIL"
fi
echo "  向量可检索性：${vec_status} — ${vec_detail}"
record "V-02" "向量可检索性" "恢复库发布指针→Milvus" "发布文档可检索" "（Milvus 共享库；不在 pg_dump 范围内）" "${vec_detail}" "${vec_status}" \
  "向量在 Milvus（不在 pg_dump 内）⇒ 验的是恢复库的指针仍指向活的向量"
if [ "$vec_status" = "FAIL" ]; then
  pointer_mismatch=1
fi

echo
if [ -n "$CSV_OUT" ]; then
  mkdir -p "$(dirname "$CSV_OUT")"
  { printf '%s\n' "$CSV_HEADER"; printf '%s' "$CSV_ROWS"; } > "$CSV_OUT"
  log "   对账明细已写入 ${CSV_OUT}（${row_count} 行）"
fi

if [ "$ver_ok" = 1 ] && [ "$row_mismatch" = 0 ] && [ "$pointer_mismatch" = 0 ]; then
  echo "✅ 备份恢复对账通过（版本 + 业务数量 + 索引指针 + 会话归属 + 证据 + 向量可检索性）"
  exit 0
fi
echo "❌ 备份恢复对账存在差异（见上）"
exit 1
