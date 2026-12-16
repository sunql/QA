#!/usr/bin/env bash
# 备份 → 恢复 → 对账（V1.3 §3 P0-06 行：「补实际备份恢复、业务数量和索引指针对账」）。
#
# 为什么要有这个：此前只验过 **alembic 版本**（0205→0216 连续升级 + 往返可逆），
# 但「版本对得上」≠「数据对得上」。本脚本做三件事：
#   ① **实际备份**：pg_dump 本地库（真实 dump 文件，不是版本号）；
#   ② **实际恢复**：恢复到空库 ⇒ 核对 alembic 版本；
#   ③ **对账**：业务表**逐表行数** + **索引/版本指针表**逐行校验和。
#
# 用法（仓库根目录）：
#   ./scripts/verify_backup_restore.sh [源库URL] [目标库名]
# 默认源库取 backend/.env 的 DATABASE_URL；目标库默认 qa_metadata_test_restore。
#
# ⚠️ 只针对**本地开发库**；生产恢复演练另按发版流程走。
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC_URL="${1:-$(sed -n 's/^DATABASE_URL=//p' "$REPO_ROOT/backend/.env")}"
TARGET_DB="${2:-qa_metadata_test_restore}"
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

log() { echo "[$(date '+%H:%M:%S')] $*"; }

cleanup() {
  rm -f "$DUMP_FILE"
}
trap cleanup EXIT

log "源库：${PGHOST}:${PGPORT}/${db_name} → 目标库：${TARGET_DB}"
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

log "③ 对账：alembic 版本 + 业务表行数 + 索引/版本指针校验和…"

# 3.1 版本
src_ver="$(psql -d "$db_name" -tAc "select version_num from alembic_version" 2>/dev/null | tr -d ' ')"
tgt_ver="$(psql -d "$TARGET_DB" -tAc "select version_num from alembic_version" 2>/dev/null | tr -d ' ')"
ver_ok=1
if [ "$src_ver" != "$tgt_ver" ]; then
  ver_ok=0
fi
echo "版本：源=${src_ver:-（无）} 目标=${tgt_ver:-（无）} ⇒ $([ "$ver_ok" = 1 ] && echo 一致 || echo '❌ 不一致')"

# 3.2 业务表行数（覆盖本体、菜单、权限、会话、文档、索引指针等）
TABLES="menu_config permission_grant ontology_class ontology_property ontology_metric ontology_join ontology_relation business_object business_object_domain business_object_kpi data_source data_permission_grant session_message session_query_state document_catalog document_version document_index_run semantic_release kpi_catalog llm_config system_config organizations users"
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
  else
    printf "%-34s %10s %10s %s\n" "$t" "$s_count" "$t_count" "❌"
    row_mismatch=1
  fi
done

# 3.3 索引/版本指针：**内容**校验和（不只是行数）
pointer_mismatch=0
echo
echo "索引/版本指针内容校验和："
for q in \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from document_index_run) t" \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from document_version) t" \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from semantic_release) t" \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from session_query_state) t" \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from ontology_class) t" \
  "select coalesce(sum(hashtext(t::text)),0) from (select * from organizations) t"
do
  s_sum="$(psql -d "$db_name" -tAc "$q" 2>/dev/null | tr -d ' ')"
  t_sum="$(psql -d "$TARGET_DB" -tAc "$q" 2>/dev/null | tr -d ' ')"
  label="$(printf '%s' "$q" | sed -E 's/.*from \(select \* from ([a-z_]+).*/\1/')"
  if [ "$s_sum" = "$t_sum" ] && [ -n "$s_sum" ]; then
    echo "  ${label}: ✅ ${s_sum}"
  else
    echo "  ${label}: ❌ 源=${s_sum:-无} 恢复=${t_sum:-无}"
    pointer_mismatch=1
  fi
done

echo
if [ "$ver_ok" = 1 ] && [ "$row_mismatch" = 0 ] && [ "$pointer_mismatch" = 0 ]; then
  echo "✅ 备份恢复对账通过（版本 + 业务数量 + 索引指针）"
  exit 0
fi
echo "❌ 备份恢复对账存在差异（见上）"
exit 1
