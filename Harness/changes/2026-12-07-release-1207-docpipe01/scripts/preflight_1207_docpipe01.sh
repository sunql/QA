#!/usr/bin/env bash
# 1207-docpipe01 Phase 0 —— 生产预检（只读；停下条件自动判定，exit 1 = 停）
set -uo pipefail

DOCKER_DIR=/opt/qa-system/docker
COMPOSE=$DOCKER_DIR/docker-compose.centos7.yml
ENV_FILE=$DOCKER_DIR/.env
EXPECTED_PRE_VER=0174
FAILED=0

qa_compose() {
  docker-compose -p qa-system --env-file "$ENV_FILE" -f "$COMPOSE" "$@"
}

say()  { echo "[preflight] $*"; }
stop() { echo "[preflight] ⛔ $*"; FAILED=1; }

# ① compose 配置 + env 插值
if qa_compose config --quiet 2>/dev/null; then say "① COMPOSE_OK"; else stop "compose config 失败（配置/env 插值错误）"; fi

# ② 镜像引用名（发版 tag 前的基线）
say "② 现役镜像引用名："
qa_compose config | grep 'image:' | sed 's/^/    /'

# ③ compose 入口 label 核对
LABEL_FILES=$(docker inspect qa-backend --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}' 2>/dev/null || echo '(inspect 失败)')
say "③ backend 容器 compose 入口 label：$LABEL_FILES"
case "$LABEL_FILES" in
  *docker-compose.centos7.yml) : ;;
  *) stop "label 与包装函数入口不一致 —— 以实测为准，先改本脚本 COMPOSE 再继续" ;;
esac

# ④ 迁移基线（必须 = 0174）
VER=$(docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -t -A -c "select version_num from alembic_version"' 2>/dev/null || echo '(查询失败)')
say "④ alembic_version = $VER（预期 $EXPECTED_PRE_VER）"
[ "$VER" = "$EXPECTED_PRE_VER" ] || stop "alembic 版本不是 $EXPECTED_PRE_VER —— 停下对账（0172=1127 未发版；≥0175=本批已部分发过）"

# ⑤ health + 磁盘
HC=$(curl -s -o /dev/null -w '%{http_code}' http://localhost:8000/api/v1/health 2>/dev/null || echo 000)
say "⑤ backend health HTTP $HC"
[ "$HC" = "200" ] || stop "health 非 200"

DISK_FREE_G=$(df -PG /opt | tail -1 | awk '{print $4}' | tr -d G)
say "⑤ /opt 可用 ${DISK_FREE_G}G（三镜像加载 + pg_dump + 迁移需余量；parse-engine tar 2.4G）"
[ "${DISK_FREE_G:-0}" -ge 20 ] 2>/dev/null || stop "磁盘可用 < 20G"

# ⑥ 现役容器基线
say "⑥ 现役容器："
docker ps --format '{{.Names}}\t{{.Image}}\t{{.Status}}' | sed 's/^/    /'

# ⑦ 确认 compose 尚无两个新服务（已存在 = 可能本批已执行过）
if grep -q '^  document-worker:' "$COMPOSE" 2>/dev/null; then
  stop "compose 已含 document-worker 段 —— 疑似本批已执行过 setup 脚本，勿重复"
fi
if grep -q '^  parse-engine:' "$COMPOSE" 2>/dev/null; then
  stop "compose 已含 parse-engine 段 —— 疑似本批已执行过 setup 脚本，勿重复"
fi

# ⑧ .env 关键键存在性（MINIO 三键是 document-worker 硬依赖）
for k in MINIO_ROOT_USER MINIO_ROOT_PASSWORD; do
  grep -q "^${k}=" "$ENV_FILE" || stop ".env 缺 ${k}（document-worker 硬依赖）"
done
say "⑦⑧ .env MINIO 键检查完成"

if [ "$FAILED" -ne 0 ]; then
  echo "[preflight] ⛔ 存在停下条件，禁止进入 Phase 1"
  exit 1
fi
echo "[preflight] ✅ 全部通过，PRE_VER=$EXPECTED_PRE_VER；可以执行 anchor_1207_docpipe01.sh"
