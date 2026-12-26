#!/usr/bin/env bash
# B5 · INT-08 · C06/C08：恢复前后授权/元数据/索引对账（隔离测试库；只读比对，不改任一库）
# 用法：bash restore_auth_reconcile.sh <src_db> <target_db> [out_csv]
set -uo pipefail
SRC="${1:?src_db}"; TGT="${2:?target_db}"; OUT="${3:-}"
export PGHOST="${PGHOST:-127.0.0.1}" PGPORT="${PGPORT:-5434}" PGUSER="${PGUSER:-qa_user}"
: "${PGPASSWORD:?需要 PGPASSWORD 环境变量（不写入脚本）}"
Q() { psql -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" -d "$1" -tAc "$2" 2>/dev/null; }
rows=""; fails=0
rec() { # id category item expected src tgt verdict notes
  local s="$5" t="$6"; local v="${7:-}"
  if [ -z "$v" ]; then [ "$s" = "$t" ] && v=PASS || { v=FAIL; fails=$((fails+1)); }; fi
  rows="${rows}$1,$2,$3,$4,${s//,/;},${t//,/;},$v,${8:-}"$'\n'
}
# 元数据/迁移头
chk_pair() { # id cat item sql
  local out rowsA rowsB line
  local a b
  a="$(Q "$SRC" "$4")"; b="$(Q "$TGT" "$4")"
  if [ -n "$a" ] && [ "$a" = "$b" ]; then line="PASS"; else line="FAIL"; fails=$((fails+1)); fi
  printf '%-14s %-8s %s\n' "$1" "$line" "${a:-<empty>}"
  rows="${rows}$1,$2,$3,逐行一致,${a//,/;},${b//,/;},$line,source_vs_restored"$'\n'
}
echo "== 迁移头 / 元数据 / 授权 / 索引 对账：$SRC -> $TGT =="
chk_pair V-01 migration alembic_version "select version_num from alembic_version"
chk_pair A-01 role roles "select id,code,name from roles order by id"
chk_pair A-02 user_roles user_roles "select user_id,role_id from user_roles order by 1,2"
chk_pair A-03 permission_grant permission_grant "select id,subject_type,subject_id,menu_code from permission_grant order by 1"
chk_pair A-04 data_permission_grant data_permission_grant "select id,subject_type,subject_id,datasource_id,coalesce(table_name,'') from data_permission_grant order by 1"
chk_pair A-05 data_permission_asset_grant data_permission_asset_grant "select id,subject_type,subject_id,datasource_id,coalesce(asset_key,'') from data_permission_asset_grant order by 1"
chk_pair A-06 data_source data_source "select id,name,type from data_source order by id"
chk_pair A-07 menu_config menu_config "select id,code from menu_config order by id"
chk_pair A-08 revoke_audit "audit_log revoke rows" "select outbox_id,entity_id_str,action,actor,before_json::text from audit_log where outbox_id in (990501,990502) order by outbox_id"
chk_pair M-01 doc_catalog document_catalog "select id,document_id,coalesce(published_version_id::text,''),coalesce(published_index_run_id::text,'') from document_catalog order by id"
chk_pair M-02 index_run document_index_run "select id,version_id,run_no,state,written_count from document_index_run order by id"
chk_pair M-03 ownership session_ownership "select session_id,user_id,source,is_public,change_version from session_ownership order by 1"
chk_pair M-04 evidence_chain claim_evidence "select claim_id,evidence_id,role from claim_evidence order by 1,2"
# 旧权限不得重新授予：被撤销的授权在两库都必须不存在
revoked_src="$(Q "$SRC" "select count(*) from data_permission_asset_grant where asset_key='b5.asset.revoked'")$(Q "$SRC" "select count(*) from permission_grant where subject_type='ORGANIZATION' and menu_code='b5_restore_menu'")"
revoked_tgt="$(Q "$TGT" "select count(*) from data_permission_asset_grant where asset_key='b5.asset.revoked'")$(Q "$TGT" "select count(*) from permission_grant where subject_type='ORGANIZATION' and menu_code='b5_restore_menu'")"
if [ "$revoked_src" = "00" ] && [ "$revoked_tgt" = "00" ]; then v=PASS; else v=FAIL; fails=$((fails+1)); fi
printf '%-14s %-8s src=%s tgt=%s\n' "R-01" "$v" "$revoked_src" "$revoked_tgt"
rows="${rows}R-01,revocation,revoked_not_regranted,两库撤销授权行数均为 0,${revoked_src},${revoked_tgt},$v,旧权限不得被恢复重新授予"$'\n'
# 索引存在性（恢复库）
idx_expected=("permission_grant" "data_permission_grant" "data_permission_asset_grant" "audit_log" "document_catalog" "document_index_run" "session_ownership" "evidence" "wiki_page" "document_version")
idx_bad=0
for t in "${idx_expected[@]}"; do
  n="$(Q "$TGT" "select count(*) from pg_indexes where schemaname='public' and tablename='${t}'")"
  [ -n "$n" ] && [ "$n" -gt 0 ] || { idx_bad=$((idx_bad+1)); echo "  索引缺失: $t"; }
done
if [ "$idx_bad" = 0 ]; then v=PASS; else v=FAIL; fails=$((fails+1)); fi
printf '%-14s %-8s tables=%s missing=%s\n' "I-01" "$v" "${#idx_expected[@]}" "$idx_bad"
rows="${rows}I-01,index,indexes_present,目标表均有索引,expected=${#idx_expected[@]},missing=${idx_bad},$v,恢复库索引复查"$'\n'
if [ -n "$OUT" ]; then printf 'check_id,category,item,expected,source,restored,verdict,notes\n%s' "$rows" > "$OUT"; fi
[ "$fails" = 0 ] && { echo "AUTH_RECONCILE_OK"; exit 0; }
echo "AUTH_RECONCILE_FAIL fails=$fails"; exit 1
