#!/usr/bin/env bash
# 1207-docpipe01 Phase 1 —— 回滚锚点（pre tag ×2 + pg_dump + PRE_VER；三者齐备才准切换）
set -euo pipefail

DOCKER_DIR=/opt/qa-system/docker
ENV_FILE=$DOCKER_DIR/.env
COMPOSE=$DOCKER_DIR/docker-compose.centos7.yml
BACKUP_DIR=/opt/qa-system/backups
TAG=1207-docpipe01
EXPECTED_PRE_VER=0174

qa_compose() {
  docker-compose -p qa-system --env-file "$ENV_FILE" -f "$COMPOSE" "$@"
}

mkdir -p "$BACKUP_DIR"

# ① 镜像锚 tag（引用名自带 tag；parse-engine 为新增容器无 pre 锚，回滚 = stop）
docker tag qa-backend:offline   qa-backend:pre-$TAG
docker tag qa-system_frontend   qa-system_frontend:pre-$TAG
echo "[anchor] ① pre 锚就位：qa-backend:pre-$TAG / qa-system_frontend:pre-$TAG"

# ② pg_dump（本区间含存量回填迁移 ⇒ 必做；0 字节 ⇒ exit 1）
TS=$(date +%Y%m%d_%H%M)
DUMP=$BACKUP_DIR/pg_pre_${TAG}_${TS}.sql
docker exec qa-postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$DUMP"
SIZE=$(stat -c%s "$DUMP" 2>/dev/null || stat -f%z "$DUMP")
[ "$SIZE" -gt 1000 ] || { echo "[anchor] ⛔ pg_dump 0 字节，重跑本脚本"; exit 1; }
echo "[anchor] ② pg_dump 就位：$DUMP（${SIZE} 字节）"

# ③ PRE_VER 复核（锚点后最后确认一次，防期间有人动库）
VER=$(docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -t -A -c "select version_num from alembic_version"')
[ "$VER" = "$EXPECTED_PRE_VER" ] || { echo "[anchor] ⛔ alembic 已变成 $VER（预期 $EXPECTED_PRE_VER），停下对账"; exit 1; }
echo "[anchor] ③ PRE_VER=$VER"

echo "[anchor] ✅ 三锚齐备（pre tag + pg_dump + PRE_VER=$VER），可以执行 load_images_1207_docpipe01.sh"
